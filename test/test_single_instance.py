import os
import tempfile
import threading
import unittest
from unittest import mock

import actions.single_instance as single_instance


class TestSingleInstance(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        patcher = mock.patch.object(single_instance, '_FOLDER', self.folder.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_launch_hands_its_file_to_the_running_gui(self):
        received = []
        done = threading.Event()

        def open_paths(paths):
            received.extend(paths)
            done.set()

        stop = single_instance.serve_gui_instance(open_paths)
        self.assertIsNotNone(stop)
        try:
            self.assertTrue(single_instance.hand_over_to_running_gui('some/file.FSH'))
            self.assertTrue(done.wait(5))
            self.assertEqual(received, [os.path.abspath('some/file.FSH')])
            # a development window and an installed one stay apart
            self.assertFalse(single_instance.hand_over_to_running_gui('some/file.FSH', dev=True))
        finally:
            stop()
        # stopped: the next launch opens a window of its own
        self.assertFalse(os.path.exists(os.path.join(self.folder.name, 'gui_instance.json')))
        self.assertFalse(single_instance.hand_over_to_running_gui('some/file.FSH'))

    def test_a_stale_instance_file_starts_a_window(self):
        with open(os.path.join(self.folder.name, 'gui_instance.json'), 'w') as f:
            f.write('{"port": 9, "key": "00", "pid": 1}')
        self.assertFalse(single_instance.hand_over_to_running_gui('some/file.FSH'))


if __name__ == '__main__':
    unittest.main()
