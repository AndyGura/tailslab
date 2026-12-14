import glob
import logging
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import traceback

import eel

from actions.single_instance import serve_gui_instance
from api.api import API
from api.bridge import bridge
from library.utils.logging_setup import setup_logging

# Port Eel listens on in development mode. It matches the ``target`` in
# ``frontend/src/proxy.conf.json`` so the Angular dev server (``ng serve``, on
# :4200) can proxy ``/eel`` (the ``eel.js`` client + websocket bridge) and
# ``/resources`` (serialized resource previews) to it. Note we use a fixed
# ``8000`` here instead of ``0`` (random port), which is what the production
# window uses, precisely so the dev server's proxy has a stable target.
_DEV_SERVER_PORT = 8000

# The Chrome / Chromium profile of the app window: its processes are found by it
_CHROME_PROFILE = 'eel_chrome_profile'


def _run(*args: str) -> str:
    return subprocess.run(args, capture_output=True, text=True, timeout=5).stdout


def raise_app_window() -> bool:
    """Brings the app window (Chrome / Chromium with the app's profile) to the front: on X11 with `xdotool` or `wmctrl`
    installed, the window of a process of the profile. Wayland lets no program raise another's window. True when a
    window was raised"""
    try:
        pids = _run('pgrep', '-f', _CHROME_PROFILE).split()
        if not pids:
            return False
        if shutil.which('xdotool'):
            for pid in pids:
                windows = _run('xdotool', 'search', '--onlyvisible', '--pid', pid).split()
                if windows:
                    _run('xdotool', 'windowactivate', windows[-1])
                    return True
        if shutil.which('wmctrl'):
            # window id, desktop, pid, host, title
            for line in _run('wmctrl', '-lp').splitlines():
                parts = line.split(None, 4)
                if len(parts) > 2 and parts[2] in pids:
                    _run('wmctrl', '-i', '-a', parts[0])
                    return True
    except (OSError, subprocess.SubprocessError) as ex:
        logging.info('Could not bring the window to the front: %s', ex)
    return False


def _get_frontend_dist_path():
    """Return path to frontend/dist/gui, works both normally and when bundled by PyInstaller."""
    if getattr(sys, 'frozen', False):
        base = sys._MEIPASS
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, 'frontend', 'dist', 'gui')


def run_gui_editor(file_path=None, dev_server_url=None):
    """
    Run the GUI editor on Linux using Eel (a Chrome/Chromium application window).

    Unlike macOS and Windows (which embed the frontend in a native web view),
    Linux keeps driving the GUI through Eel, exactly as the project did
    historically. Eel serves the compiled Angular build and the serialized
    resources over HTTP and bridges JS <-> Python over a websocket.

    Args:
        file_path: Optional path to a file to open.
        dev_server_url: When provided, run in development mode.

    Debugging on Linux works differently from the native-window platforms.
    There is no window worth inspecting: in development mode we do NOT open the
    Eel/Chrome window at all (``mode=None``). Eel merely acts as the backend web
    server, listening on :data:`_DEV_SERVER_PORT` (8000) so the Angular dev
    server's proxy can reach ``/eel`` and ``/resources``. To debug, ignore Eel's
    own window entirely and open the app in a regular browser tab at the dev
    server URL (``http://localhost:4200``), where you get full DevTools together
    with live reload and source maps.
    """
    # Directory holding all files served to the GUI. Serialized resources are
    # written here by the backend in both modes.
    static_dir = tempfile.TemporaryDirectory()
    static_path = static_dir.name
    dev_mode = bool(dev_server_url)

    if not dev_mode:
        setup_logging(redirect_stdout=True)

    src = _get_frontend_dist_path()
    if dev_mode:
        # eel.init() below learns which JS function names it may push to
        # (``eel.<name>(...)`` from Python) by statically scanning .js files
        # under static_path for literal ``eel.expose(...)`` text at call time
        # -- it has no runtime handshake with the browser for this. In dev
        # mode the real compiled JS (which contains the actual `eel.expose()`
        # calls registered by ``api-delegate-impl.service.ts``) is served
        # in-memory by the Angular dev server and never touches disk here, so
        # there is nothing under static_path for the scan to find. Write a
        # synthetic file pre-registering the same names instead: this only
        # needs to satisfy Eel's static scan, since the real name -> JS
        # function mapping is wired up separately, at runtime, in the
        # browser's own copy of eel.js.
        with open(os.path.join(static_path, '_eel_exposed.js'), 'w') as f:
            f.write(
                "eel.expose(null, 'open_arg_file');\n"
                "eel.expose(null, 'update_conversion_progress');\n"
                "eel.expose(null, 'on_append_changes');\n"
            )
    else:
        # Copy only the chunk(s) containing eel.expose(...) calls first, so
        # eel.init()'s static scan below stays fast -- it parses every .js
        # file under static_path, and doing that against the whole production
        # build (megabytes of bundled JS) instead of this one small chunk
        # adds ~10s to startup. The rest of the build is copied further down,
        # right before eel.start(). This chunk used to be reliably named
        # "eel.*.js" via a webpack magic comment; the esbuild-based build
        # system doesn't support naming lazy chunks that way, so it no longer
        # has a predictable filename -- find it by content instead.
        for f in glob.glob(os.path.join(src, '*.js')):
            with open(f, encoding='utf-8', errors='ignore') as fh:
                if 'eel.expose(' in fh.read():
                    shutil.copy2(f, static_path)

    api = API(static_path, file_path)
    # On Linux the shared backend bridge is driven by Eel: this registers every
    # endpoint exposed via ``bridge.expose`` with ``eel.expose`` and routes all
    # Python -> JS calls (``bridge.some_js_func(...)``) through Eel.
    bridge.enable_eel_backend()

    # files later launches hand over, from the OS thread serving them: Eel (gevent) pushes to the GUI from a greenlet
    # only, `_open_handed_over` takes them from here
    handed_over = queue.SimpleQueue()

    def _open_handed_over():
        # files later launches hand over open in new tabs, the app window brought to the front (development mode has
        # none: the browser tab of the dev server)
        while True:
            try:
                paths = handed_over.get_nowait()
            except queue.Empty:
                eel.sleep(0.2)
                continue
            try:
                api.open_paths(paths)
                if not dev_mode:
                    raise_app_window()
            except Exception:
                traceback.print_exc()

    stop_serving = serve_gui_instance(handed_over.put, dev=dev_mode)
    eel.spawn(_open_handed_over)

    eel.init(static_path)

    if dev_mode:
        # Development mode: the UI is served with live reload by the Angular dev
        # server, so we neither copy the production build nor open a window. Eel
        # only needs to be the backend the dev server proxies to, on a fixed
        # port. Debug in a browser tab at ``dev_server_url`` (see docstring).
        eel.start(port=_DEV_SERVER_PORT, mode=None, block=True)
    else:
        # Production mode: serve the whole frontend build through Eel and open
        # it in a dedicated Chrome/Chromium app window.
        shutil.copytree(src, static_path, dirs_exist_ok=True)

        def on_close(page, sockets):
            if stop_serving:
                stop_serving()
            os.system(f"pkill -f '{_CHROME_PROFILE}'")
            sys.exit(0)

        user_data_dir = os.path.join(tempfile.gettempdir(), _CHROME_PROFILE)
        eel.start(
            'index.html',
            port=0,
            close_callback=on_close,
            cmdline_args=[
                f'--user-data-dir={user_data_dir}',
                '--no-first-run',
            ],
        )

    if stop_serving:
        stop_serving()
    static_dir.cleanup()
