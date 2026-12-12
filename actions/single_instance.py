"""
One GUI window per user: a GUI launch with a file while TailsLab runs hands the file to the running GUI, which opens it
in a new tab, and exits.

The running GUI listens on a local TCP port (127.0.0.1 only) with a random key, both written to
``~/.nfs-resources-converter/gui_instance.json`` (``gui_instance_dev.json`` for ``run.py --dev``: a development window
and an installed one stay apart). A launch reads it, connects and sends the file's absolute path; when the file is
missing, stale or nobody answers, it starts a window of its own. A launch without a file always does (a second window).
macOS also routes Finder's "open document" events to the running app (``actions/gui_editor_macos.py``).
"""

import json
import logging
import os
import secrets
import threading
from multiprocessing.connection import Client, Listener
from typing import Callable, List, Optional

_FOLDER = os.path.join(os.path.expanduser('~'), '.nfs-resources-converter')
_TIMEOUT_SECONDS = 2


def _instance_file(dev: bool) -> str:
    return os.path.join(_FOLDER, 'gui_instance_dev.json' if dev else 'gui_instance.json')


def hand_over_to_running_gui(path: str, dev: bool = False) -> bool:
    """Sends `path` to a running GUI, which opens it in a tab: True when one took it"""
    try:
        with open(_instance_file(dev), encoding='utf-8') as f:
            info = json.load(f)
        address = ('127.0.0.1', int(info['port']))
        authkey = bytes.fromhex(info['key'])
    except OSError, ValueError, KeyError:
        return False
    result = {}

    def send():
        try:
            with Client(address, authkey=authkey) as conn:
                conn.send({'open': [os.path.abspath(path)]})
                result['ok'] = conn.recv() == 'ok'
        except Exception as ex:
            logging.info('No running GUI took the file: %s', ex)

    # a port taken by another program may never answer the handshake
    thread = threading.Thread(target=send, daemon=True)
    thread.start()
    thread.join(_TIMEOUT_SECONDS)
    return bool(result.get('ok'))


def serve_gui_instance(open_paths: Callable[[List[str]], None], dev: bool = False) -> Optional[Callable[[], None]]:
    """Takes the files later launches hand over (`open_paths` called with their paths, on a background thread) until
    the returned function stops it. None when it cannot listen"""
    key = secrets.token_bytes(32)
    try:
        listener = Listener(('127.0.0.1', 0), authkey=key)
    except OSError as ex:
        logging.warning('Not taking files from other launches: %s', ex)
        return None
    path = _instance_file(dev)
    os.makedirs(_FOLDER, exist_ok=True)
    # readable by the user only: the key lets a process open files in the GUI
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump({'port': listener.address[1], 'key': key.hex(), 'pid': os.getpid()}, f)
    stopped = threading.Event()

    def serve():
        while not stopped.is_set():
            try:
                conn = listener.accept()
            except Exception:
                # a connection without the key, or the listener closed
                if stopped.is_set():
                    return
                continue
            try:
                message = conn.recv()
                paths = [str(p) for p in message.get('open', [])] if isinstance(message, dict) else []
                conn.send('ok')
                if paths:
                    open_paths(paths)
            except Exception:
                logging.exception('Could not take a file from another launch')
            finally:
                conn.close()

    threading.Thread(target=serve, daemon=True, name='gui-instance').start()

    def stop():
        stopped.set()
        try:
            listener.close()
        except Exception:
            pass
        try:
            with open(path, encoding='utf-8') as f:
                if json.load(f).get('pid') == os.getpid():
                    os.remove(path)
        except OSError, ValueError:
            pass

    return stop
