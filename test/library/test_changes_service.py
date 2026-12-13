import unittest
from unittest import mock

from library.changes_service import ChangesService
from library.utils.id import split_id


class TestRefusedChanges(unittest.TestCase):
    def setUp(self):
        # the files' data by file id, as the file cache would give it
        self.files = {'f': {'a': 1, 'b': [1, 2]}}

        def require_resource(id):
            file, path = split_id(id)
            data = self.files[file]
            for key in [x for x in path.split('/') if x]:
                data = data[int(key)] if isinstance(data, list) else data[key]
            return (id, None, data), None

        patcher = mock.patch('library.changes_service.require_resource', require_resource)
        patcher.start()
        self.addCleanup(patcher.stop)
        ChangesService.clear()
        self.addCleanup(ChangesService.clear)

    def update(self, *changes):
        ChangesService.on_fe_update(
            {
                'newLocalRevision': ChangesService.local_revision + len(changes),
                'newChanges': list(changes),
                'poppedChanges': 0,
            }
        )

    def test_a_refused_change_is_undone_and_dropped_with_the_rest_of_its_bundle(self):
        self.update({'id': 'f__a', 'op': 'set', 'oldValue': 1, 'newValue': 2})
        bundle = {
            'id': '',
            'op': 'bundle',
            'changes': [
                {'id': 'f__a', 'op': 'set', 'oldValue': 2, 'newValue': 3},
                {'id': 'f__b', 'op': 'array_insert', 'index': 2, 'value': 3},
                # a file not in the cache: the bundle refused
                {'id': 'g__c', 'op': 'set', 'oldValue': 0, 'newValue': 1},
            ],
        }
        with self.assertRaises(KeyError):
            self.update(bundle)
        self.assertEqual(self.files['f'], {'a': 2, 'b': [1, 2]})
        self.assertEqual((len(ChangesService.changes), ChangesService.local_revision), (1, 1))
        # the next change follows the one kept, as in the GUI's history
        self.update({'id': 'f__a', 'op': 'set', 'oldValue': 2, 'newValue': 4})
        self.assertEqual(self.files['f']['a'], 4)
        self.assertEqual((len(ChangesService.changes), ChangesService.local_revision), (2, 2))
