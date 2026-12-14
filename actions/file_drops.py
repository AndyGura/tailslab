"""
Files dropped on the GUI window open in tabs. pywebview gives the full path of a dropped file (`pywebviewFullPath`) to
a Python handler of the drop event only (macOS, Windows): the page itself never sees it. The Linux window (Chrome
through Eel) and a browser tab give no path to anyone: there the frontend says to use File -> Open
(`frontend/src/app/utils/file-drop.ts`).
"""

import logging
from typing import Callable, List


def dropped_paths(event: dict) -> List[str]:
    """The full paths of the files of a drop event, those pywebview found"""
    files = (event.get('dataTransfer') or {}).get('files') or []
    return [f['pywebviewFullPath'] for f in files if isinstance(f, dict) and f.get('pywebviewFullPath')]


def enable_file_drops(window, open_paths: Callable[[List[str]], None]):
    """Files dropped on the pywebview `window` go to `open_paths`. The handler is bound on every page load: a load
    drops the page's handlers"""
    from webview.dom import DOMEventHandler

    def on_drop(event):
        paths = dropped_paths(event)
        if paths:
            open_paths(paths)

    def bind():
        try:
            window.dom.document.events.drop += DOMEventHandler(on_drop, prevent_default=True)
        except Exception:
            logging.exception('Files dropped on the window will not open')

    window.events.loaded += bind
