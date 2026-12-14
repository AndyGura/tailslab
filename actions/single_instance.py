"""
One GUI window per user: a GUI launch with a file while TailsLab runs hands the file to the running GUI, which opens it
in a new tab, and exits.

The running GUI listens on a local TCP port (127.0.0.1 only) with a random key, both written to
``~/.nfs-resources-converter/gui_instance.json`` (``gui_instance_dev.json`` for ``run.py --dev``: a development window
and an installed one stay apart). A launch reads it, connects and sends the file's absolute path; when the file is
missing, stale or nobody answers, it starts a window of its own. A launch without a file always does (a second window,
which leaves the file of a running one as it is). The hand-over is a send of the paths, the GUI's "ok" and the
launcher's "ack": the GUI opens the files only after the ack, which a launcher that gave up waiting never sends (it
opens the file in a window of its own). Each connection is served on a thread of its own: one that never finishes its
handshake does not keep the others waiting.
macOS also routes Finder's "open document" events to the running app (``actions/gui_editor_macos.py``).
"""

import json
import logging
import os
import secrets
import socket
import threading
from multiprocessing.connection import Client, Listener, answer_challenge, deliver_challenge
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
    lock = threading.Lock()
    gave_up = threading.Event()

    def send():
        try:
            with Client(address, authkey=authkey) as conn:
                conn.send({'open': [os.path.abspath(path)]})
                if conn.recv() != 'ok':
                    return
                with lock:
                    # too late: this launch opens the file itself, the GUI must not
                    if gave_up.is_set():
                        return
                    conn.send('ack')
                    result['ok'] = True
        except Exception as ex:
            logging.info('No running GUI took the file: %s', ex)

    # a port taken by another program may never answer the handshake
    thread = threading.Thread(target=send, daemon=True)
    thread.start()
    thread.join(_TIMEOUT_SECONDS)
    with lock:
        gave_up.set()
        return bool(result.get('ok'))


def _instance_running(path: str) -> bool:
    """Whether the instance file names a GUI that listens (another window of this user)"""
    try:
        with open(path, encoding='utf-8') as f:
            port = int(json.load(f)['port'])
        with socket.create_connection(('127.0.0.1', port), timeout=0.5):
            return True
    except OSError, ValueError, KeyError:
        return False


def serve_gui_instance(open_paths: Callable[[List[str]], None], dev: bool = False) -> Optional[Callable[[], None]]:
    """Takes the files later launches hand over (`open_paths` called with their paths, on a background thread) until
    the returned function stops it. None when it cannot listen"""
    path = _instance_file(dev)
    if _instance_running(path):
        # another window takes the files: its file stays as it is
        return None
    key = secrets.token_bytes(32)
    try:
        # the key is checked on each connection's own thread (`take`)
        listener = Listener(('127.0.0.1', 0))
    except OSError as ex:
        logging.warning('Not taking files from other launches: %s', ex)
        return None
    os.makedirs(_FOLDER, exist_ok=True)
    # readable by the user only: the key lets a process open files in the GUI
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump({'port': listener.address[1], 'key': key.hex(), 'pid': os.getpid()}, f)
    stopped = threading.Event()

    def take(conn):
        try:
            deliver_challenge(conn, key)
            answer_challenge(conn, key)
            message = conn.recv()
            paths = [str(p) for p in message.get('open', [])] if isinstance(message, dict) else []
            conn.send('ok')
            # the launcher's ack: it did not give up waiting and start a window of its own
            if paths and conn.poll(_TIMEOUT_SECONDS) and conn.recv() == 'ack':
                open_paths(paths)
        except Exception as ex:
            # a connection without the key, or one that went away
            logging.info('Did not take a file from another launch: %s', ex)
        finally:
            conn.close()

    def serve():
        while not stopped.is_set():
            try:
                conn = listener.accept()
            except Exception:
                if stopped.is_set():
                    return
                continue
            threading.Thread(target=take, args=(conn,), daemon=True, name='gui-instance-connection').start()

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
