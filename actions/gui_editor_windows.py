import ctypes
import functools
import http.server
import logging
import mimetypes
import os
import socketserver
import sys
import tempfile
import threading
import shutil
import webbrowser

import webview

from actions.file_drops import enable_file_drops
from actions.single_instance import serve_gui_instance
from api.api import API
from api.bridge import bridge
from library.changes_service import ChangesService
from library.utils.logging_setup import setup_logging

# Port of the auxiliary static HTTP server used only in development mode (see
# ``run_gui_editor``). It matches the ``target`` in ``frontend/src/proxy.conf.json``
# so the Angular dev server can proxy ``/eel.js`` and ``/resources`` to it.
_DEV_STATIC_SERVER_PORT = 8000


class _StaticFilesHandler(http.server.SimpleHTTPRequestHandler):
    """Quiet static handler with permissive CORS and disabled caching.

    Used in development mode to serve the ``eel.js`` shim and the serialized
    resource files (``/resources/...``) that the GUI requests, so the Angular
    dev server's proxy has something to forward to now that the production
    web view no longer runs an HTTP backend.
    """

    def end_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def log_message(self, *args):
        # Keep the console clean; this server is a dev-only helper.
        pass


class _ThreadingHTTPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _start_static_server(root, port):
    """Start a background static file server rooted at ``root`` on ``port``."""
    handler = functools.partial(_StaticFilesHandler, directory=root)
    httpd = _ThreadingHTTPServer(('127.0.0.1', port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


_WEBVIEW2_DOWNLOAD_URL = 'https://developer.microsoft.com/microsoft-edge/webview2/'


def _check_web_engine():
    """Return False (after telling the user) when pywebview would render the GUI with MSHTML.

    pywebview uses Edge Chromium only when the WebView2 Runtime and .NET Framework 4.6.2+ are
    installed, and otherwise falls back to MSHTML (Internet Explorer 11) with just a log warning.
    IE11 can't run the Angular frontend, so the window would stay white.
    """
    from webview.platforms import winforms

    if winforms.renderer != 'mshtml':
        return True
    logging.error('Edge WebView2 Runtime or .NET Framework 4.6.2+ is missing, cannot show the GUI')
    MB_YESNO, MB_ICONERROR, IDYES = 0x04, 0x10, 6
    answer = ctypes.windll.user32.MessageBoxW(
        None,
        'TailsLab needs Microsoft Edge WebView2 Runtime and .NET Framework 4.6.2 or newer '
        'to show its window, and one of them is not installed.\n\n'
        'Open the WebView2 Runtime download page? Install the "Evergreen Bootstrapper" there, '
        'then start the application again.',
        'TailsLab',
        MB_YESNO | MB_ICONERROR,
    )
    if answer == IDYES:
        webbrowser.open(_WEBVIEW2_DOWNLOAD_URL)
    return False


def _center_window(window):
    """Centre the window of normal size on the screen under the mouse pointer, fitting its size into that screen.

    pywebview asks WinForms to centre the window (``CenterScreen``) only after it has created the native window, too
    late: the window would stay where Windows cascades new windows, another place every launch. Runs on the GUI thread
    before the window shows (the ``before_show`` event), in WinForms' pixels (no DPI conversion); a maximized window
    takes this size and place when it is restored.
    """
    from webview.platforms.winforms import Point, Size, WinForms

    form = window.native
    area = WinForms.Screen.FromPoint(WinForms.Cursor.Position).WorkingArea
    form.StartPosition = WinForms.FormStartPosition.Manual
    form.Size = Size(min(form.Width, area.Width), min(form.Height, area.Height))
    form.Location = Point(
        area.X + max(0, (area.Width - form.Width) // 2), area.Y + max(0, (area.Height - form.Height) // 2)
    )


def _fix_mime_types():
    """Serve the frontend files with their standard Content-Type.

    Python's mimetypes (used by pywebview's HTTP server and the dev static server) reads file types
    from the Windows registry, where installed programs often set ".js" to "text/plain". The web view
    refuses to run module scripts (the Angular bundle) with a non-JavaScript type: the window stays white.
    """
    mimetypes.add_type('text/javascript', '.js')
    mimetypes.add_type('text/javascript', '.mjs')
    mimetypes.add_type('text/css', '.css')


def _get_frontend_dist_path():
    """Return path to frontend/dist/gui, works both normally and when bundled by PyInstaller."""
    if getattr(sys, 'frozen', False):
        base = sys._MEIPASS
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, 'frontend', 'dist', 'gui')


# Compatibility shim served as ``/eel.js``.
#
# The compiled Angular frontend was built against the Eel client and references
# a global ``eel`` object (``eel.expose``, ``eel['py_func'](args)()``,
# ``eel._websocket``). Instead of rebuilding the frontend, we ship this small
# shim that implements the very same ``eel`` surface on top of the native
# ``window.pywebview.api`` bridge, so the existing frontend keeps working inside
# a native web view.
_EEL_SHIM_JS = r"""
(function () {
  'use strict';

  // JS functions exposed to Python (Python -> JS direction).
  window._eel_exposed_functions = window._eel_exposed_functions || {};

  // Invoked from Python through window.evaluate_js to call an exposed JS function.
  window.__eel_call_exposed = function (name, args) {
    var fn = window._eel_exposed_functions[name];
    if (typeof fn === 'function') {
      try {
        return fn.apply(null, args || []);
      } catch (e) {
        console.error('Error in exposed JS function "' + name + '"', e);
      }
    } else {
      console.warn('No exposed JS function named "' + name + '"');
    }
  };

  // Resolve once the native pywebview bridge is available. pywebview injects `api` as an empty object and fills in
  // the endpoints (all at once) just before firing `pywebviewready`: an empty `api` isn't ready yet.
  function whenReady() {
    return new Promise(function (resolve) {
      if (window.pywebview && window.pywebview.api && Object.keys(window.pywebview.api).length > 0) {
        resolve();
      } else {
        window.addEventListener('pywebviewready', function () { resolve(); }, { once: true });
      }
    });
  }

  // Mirror document.title onto the native window title. In a browser/Chrome-app
  // the tab/window title tracks document.title automatically, but a native web
  // view does not, so we observe changes and forward them to Python.
  function syncTitle() {
    var last = null;
    function push() {
      var t = document.title;
      if (t === last) {
        return;
      }
      last = t;
      whenReady().then(function () {
        window.pywebview.api.set_window_title(t);
      });
    }
    push();
    var titleEl = document.querySelector('title');
    if (titleEl) {
      new MutationObserver(push).observe(titleEl, { childList: true });
    }
    // Fallback: in case the <title> element is replaced wholesale.
    new MutationObserver(function () {
      var el = document.querySelector('title');
      if (el && el !== titleEl) {
        titleEl = el;
        new MutationObserver(push).observe(titleEl, { childList: true });
      }
      push();
    }).observe(document.head || document.documentElement, { childList: true, subtree: true });
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', syncTitle);
  } else {
    syncTitle();
  }

  var bridgeTarget = {
    // eel.expose(fn, name): register a JS function callable from Python.
    expose: function (fn, name) {
      var key = name || fn.name;
      window._eel_exposed_functions[key] = fn;
    },
    // Dummy websocket: native window lifecycle is handled by pywebview, so the
    // frontend's close-detection loop just needs a truthy object to latch onto.
    _websocket: {},
  };

  // Proxy implementing eel['py_func'](args)() -> Promise semantics.
  window.eel = new Proxy(bridgeTarget, {
    get: function (target, prop) {
      if (prop in target) {
        return target[prop];
      }
      if (typeof prop !== 'string') {
        return undefined;
      }
      return function () {
        var callArgs = Array.prototype.slice.call(arguments);
        return function () {
          return whenReady().then(function () {
            var api = window.pywebview.api;
            return api[prop].apply(api, callArgs);
          });
        };
      };
    },
  });
})();
"""


def run_gui_editor(file_path=None, dev_server_url=None):
    """
    Run the GUI editor inside a native web view (pywebview).

    Args:
        file_path: Optional path to a file to open
        dev_server_url: When provided, run in development mode: instead of the
            bundled production build, the native window loads this Angular dev
            server URL (``ng serve``, typically ``http://localhost:4200``) with
            developer tools enabled, so the frontend can be edited with live
            reload and debugged directly inside the web view.
    """
    # Suppress all logging to stdout/stderr to prevent 'charmap' codec errors
    # in the windowed (frozen) application on Windows, while keeping them in the log file.
    if not dev_server_url:
        setup_logging(redirect_stdout=True)

    if not _check_web_engine():
        return
    _fix_mime_types()

    # Directory holding files needed by the GUI: in production the frontend
    # build; in development just the eel.js shim and serialized resources. In
    # both cases serialized resources are written here by the backend.
    static_dir = tempfile.TemporaryDirectory()
    static_path = static_dir.name
    dev_mode = bool(dev_server_url)
    httpd = None

    if dev_mode:
        # Development mode. The UI itself is served (with live reload and source
        # maps) by the Angular dev server, so we don't copy the production
        # build. We still must serve two things the frontend asks for over
        # HTTP: the `/breelidge.js` shim and the serialized `/resources/...` files.
        # A tiny static server on _DEV_STATIC_SERVER_PORT does that, and the
        # dev server's proxy.conf.json forwards `/eel` and `/resources` to it.
        with open(os.path.join(static_path, 'eel.js'), 'w', encoding='utf-8') as f:
            f.write(_EEL_SHIM_JS)
        httpd = _start_static_server(static_path, _DEV_STATIC_SERVER_PORT)
        window_url = dev_server_url
    else:
        # Production mode: copy the frontend build and drop the shim alongside.
        src = _get_frontend_dist_path()
        shutil.copytree(src, static_path, dirs_exist_ok=True)
        # The frontend's index.html loads `/eel.js`; provide our shim under that name.
        with open(os.path.join(static_path, 'eel.js'), 'w', encoding='utf-8') as f:
            f.write(_EEL_SHIM_JS)
        window_url = os.path.join(static_path, 'index.html')

    api = API(static_path, file_path)

    window = webview.create_window(
        'TailsLab',
        url=window_url,
        width=1280,
        height=800,
        min_size=(800, 600),
        maximized=True,
        localization={'global.quitConfirmation': 'Some open files have unsaved changes. Quit without saving them?'},
    )
    window.events.before_show += _center_window
    # closing the window asks first while a file open in a tab has unsaved changes
    ChangesService.unsaved_listener = lambda unsaved: setattr(window, 'confirm_close', bool(unsaved))

    # Allow the frontend to drive the native window title (it updates
    # ``document.title`` whenever the opened file/tab changes). The eel.js shim
    # observes ``document.title`` and calls this through ``window.pywebview.api``.
    def set_window_title(title):
        window.set_title(title)

    # Wire the bridge to the window (Python -> JS) and expose backend endpoints
    # (JS -> Python) collected during API initialization.
    bridge.set_window(window)
    window.expose(set_window_title, *bridge.get_exposed_functions())

    def open_in_tabs(paths):
        # files later launches hand over open in new tabs, the window brought to the front
        api.open_paths(paths)
        try:
            # a minimized window comes back as it was (maximized or not); pywebview's restore() would un-maximize it
            hwnd = ctypes.c_void_p(window.native.Handle.ToInt64())
            if ctypes.windll.user32.IsIconic(hwnd):
                SW_RESTORE = 9
                ctypes.windll.user32.ShowWindow(hwnd, SW_RESTORE)
            window.show()
            # the foreground lock lets a window come forward from another process only this way
            window.on_top = True
            window.on_top = False
        except Exception:
            logging.exception('Could not bring the window to the front')

    stop_serving = serve_gui_instance(open_in_tabs, dev=dev_mode)
    # so do files dropped on the window
    enable_file_drops(window, api.open_paths)

    try:
        # Developer tools in dev mode open on demand only (right click -> Inspect).
        webview.settings['OPEN_DEVTOOLS_IN_DEBUG'] = False
        webview.start(debug=dev_mode)
    finally:
        if stop_serving:
            stop_serving()
        if httpd is not None:
            httpd.shutdown()
        static_dir.cleanup()
