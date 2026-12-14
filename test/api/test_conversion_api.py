import os
import shutil
import tempfile
import unittest
from unittest import mock

from api.api import API
from api.bridge import bridge


class TestConvertFiles(unittest.TestCase):
    """The GUI converter (Tools → Converter to common formats) converts a folder in a pool of processes"""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.input_path = os.path.join(self.folder.name, 'in').replace('\\', '/')
        self.output_path = os.path.join(self.folder.name, 'out').replace('\\', '/')
        os.makedirs(self.input_path)
        shutil.copy('test/samples/GTITLE.FSH', self.input_path)
        # a file no format reads: the error comes back from its process, listed in skipped.txt
        with open(os.path.join(self.input_path, 'BROKEN.FSH'), 'wb') as f:
            f.write(b'SHPI')
        self.progress = []
        patcher = mock.patch.object(
            bridge, 'update_conversion_progress', create=True, side_effect=lambda *a: self.progress.append(a)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_converts_the_files_in_worker_processes(self):
        # the app's API, with everything the GUI holds (the conversion processes get none of it)
        api = API(self.folder.name)
        result = api.conversion_api.convert_files(
            self.input_path, self.output_path, {'multiprocess_processes_count': 2}
        )
        self.assertEqual({'success': True, 'output_path': self.output_path}, result)
        self.assertEqual((2, 2), self.progress[-1])
        self.assertTrue(os.listdir(os.path.join(self.output_path, 'GTITLE.FSH')))
        with open(os.path.join(self.output_path, 'skipped.txt')) as f:
            skipped = f.read().splitlines()
        self.assertEqual(['BROKEN.FSH'], [line.split('\t')[0] for line in skipped])


if __name__ == '__main__':
    unittest.main()
