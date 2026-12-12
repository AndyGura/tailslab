import os
import tempfile
import unittest
from unittest import mock

from api.api import API
from api.bridge import bridge
from library.utils.id import path_to_name


class TestReopenTabs(unittest.TestCase):
    """A page loaded again (the dev server's reload after a rebuild) gets the files of its tabs again"""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.opened = []
        # the paths opened as restored tabs (`open_arg_file(path, True)`): the page doesn't list them in Recent files
        self.restored = []

        def open_arg_file(path, restored=False):
            self.opened.append(path)
            if restored:
                self.restored.append(path)

        patcher = mock.patch.object(bridge, 'open_arg_file', create=True, side_effect=open_arg_file)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(bridge.frontend_ready.clear)
        bridge.frontend_ready.clear()

    def path(self, name: str) -> str:
        return os.path.join(self.folder.name, name)

    def test_the_initial_file_on_the_first_load(self):
        api = API(self.folder.name, self.path('A.FSH'))
        api.frontend_ready()
        self.assertEqual([self.path('A.FSH')], self.opened)

    def test_the_tabs_files_again_on_every_load_the_active_one_last(self):
        api = API(self.folder.name, self.path('A.FSH'))
        api.frontend_ready()
        for name in ('A.FSH', 'B.TRI', 'C.QFS'):
            api.file_api.open_files[path_to_name(self.path(name))] = self.path(name)
        api.file_api.set_active_file(self.path('B.TRI'))
        self.opened.clear()
        # the page loads again
        api.frontend_ready()
        self.assertEqual([self.path('A.FSH'), self.path('C.QFS'), self.path('B.TRI')], self.opened)

    def test_a_file_handed_to_a_page_that_loads_again_before_asking_for_it(self):
        api = API(self.folder.name, self.path('A.FSH'))
        api.frontend_ready()
        # the page reloads before it opened the file (no `open_file` call)
        self.opened.clear()
        api.frontend_ready()
        self.assertEqual([self.path('A.FSH')], self.opened)

    def test_a_page_without_tabs_keeps_the_active_one_known(self):
        api = API(self.folder.name)
        for name in ('A.FSH', 'B.TRI'):
            api.file_api.add_tab(self.path(name))
        api.file_api.set_active_file(self.path('A.FSH'))
        # a page loading again tells it has no active tab before it gets its tabs back
        api.file_api.set_active_file(None)
        api.frontend_ready()
        self.assertEqual([self.path('B.TRI'), self.path('A.FSH')], self.opened)

    def test_the_tabs_files_are_opened_as_restored_the_files_handed_over_not(self):
        api = API(self.folder.name, self.path('A.FSH'))
        api.frontend_ready()
        self.assertEqual([], self.restored)
        api.file_api.open_files[path_to_name(self.path('B.TRI'))] = self.path('B.TRI')
        api.open_paths([self.path('C.QFS')])
        self.assertEqual([], self.restored)
        # the page loads again: its tabs come back as they were
        api.frontend_ready()
        self.assertEqual({self.path('A.FSH'), self.path('B.TRI'), self.path('C.QFS')}, set(self.restored))

    def test_files_handed_over_before_the_load_after_the_tabs(self):
        api = API(self.folder.name)
        api.file_api.open_files[path_to_name(self.path('A.FSH'))] = self.path('A.FSH')
        api.open_paths([self.path('D.BUN'), self.path('A.FSH')])
        api.frontend_ready()
        self.assertEqual([self.path('A.FSH'), self.path('D.BUN')], self.opened)
        # a tab's file handed over again is opened as the user asked, listed in Recent files
        self.assertEqual([], self.restored)


if __name__ == '__main__':
    unittest.main()
