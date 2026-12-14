import unittest

from actions.file_drops import dropped_paths, enable_file_drops


class _Event:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self


class _Window:
    """A pywebview window as `enable_file_drops` uses it: its loaded event and the document's drop event"""

    def __init__(self):
        self.events = type('Events', (), {'loaded': _Event()})()
        drop = _Event()
        self.dom = type(
            'Dom', (), {'document': type('Document', (), {'events': type('Events', (), {'drop': drop})()})()}
        )()

    @property
    def drop_handlers(self):
        return self.dom.document.events.drop.handlers


class TestFileDrops(unittest.TestCase):
    def test_paths_of_the_dropped_files_pywebview_found(self):
        event = {
            'dataTransfer': {
                'files': [
                    {'name': 'AL1.TRI', 'pywebviewFullPath': '/games/AL1.TRI'},
                    {'name': 'note.txt'},
                    {'name': 'C.FSH', 'pywebviewFullPath': '/games/C.FSH'},
                ]
            }
        }
        self.assertEqual(['/games/AL1.TRI', '/games/C.FSH'], dropped_paths(event))
        self.assertEqual([], dropped_paths({'dataTransfer': None}))
        self.assertEqual([], dropped_paths({}))

    def test_a_drop_opens_its_files_after_every_page_load(self):
        window = _Window()
        opened = []
        enable_file_drops(window, opened.append)
        self.assertEqual([], window.drop_handlers)
        for bind in window.events.loaded.handlers:
            bind()
        self.assertEqual(1, len(window.drop_handlers))
        handler = window.drop_handlers[0]
        self.assertTrue(handler.prevent_default)
        handler.callback({'dataTransfer': {'files': [{'name': 'x', 'pywebviewFullPath': '/x'}]}})
        handler.callback({'dataTransfer': {'files': [{'name': 'y'}]}})
        self.assertEqual([['/x']], opened)


if __name__ == '__main__':
    unittest.main()
