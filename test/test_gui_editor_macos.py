import threading
import unittest
from unittest import mock

try:
    import actions.gui_editor_macos as gui_editor_macos
except ImportError:  # pywebview missing
    gui_editor_macos = None


@unittest.skipIf(gui_editor_macos is None, 'pywebview is not installed')
class TestMacosOpenDocument(unittest.TestCase):
    """Finder's "open document" event arrives on the AppKit main thread, where pywebview's `evaluate_js` waits for
    work it posts to that very thread: the files open from another thread"""

    def test_files_open_off_the_calling_thread_in_order(self):
        calls = []
        done = threading.Event()

        class Api:
            def open_paths(self, paths):
                calls.append((threading.current_thread(), list(paths)))
                if len(calls) == 3:
                    done.set()

        with (
            mock.patch.object(gui_editor_macos, '_current_api', Api()),
            mock.patch.object(gui_editor_macos.bridge.frontend_ready, 'is_set', return_value=False),
        ):
            for name in ('A.FSH', 'B.TRI', 'C.QFS'):
                gui_editor_macos._open_in_tabs([name])
            self.assertTrue(done.wait(5))
        self.assertEqual([['A.FSH'], ['B.TRI'], ['C.QFS']], [paths for _, paths in calls])
        self.assertTrue(all(thread is not threading.current_thread() for thread, _ in calls))


if __name__ == '__main__':
    unittest.main()
