import os
import tempfile
import threading
import time
import unittest

from api.preview_folder import remove_previews, writing_previews


class TestPreviewFolder(unittest.TestCase):
    def test_a_deletion_waits_for_the_exports_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = os.path.join(temp, 'resources')
            os.makedirs(folder)
            order = []
            with writing_previews():
                with writing_previews():
                    deletion = threading.Thread(target=lambda: (remove_previews(folder), order.append('deleted')))
                    deletion.start()
                    time.sleep(0.1)
                    self.assertTrue(os.path.isdir(folder))
                order.append('written')
            deletion.join(5)
            self.assertEqual(order, ['written', 'deleted'])
            self.assertFalse(os.path.exists(folder))
