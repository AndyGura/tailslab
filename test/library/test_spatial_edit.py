import unittest

from library.changes_service import _replace_bytes
from library.spatial_edit import BytesAt, _ValueChanges


class TestValueChanges(unittest.TestCase):
    def test_bytes_values_are_binary_deltas(self):
        data = {'raw': b'abcdefgh', 'items': [1]}
        changes = _ValueChanges('res', data)
        changes.apply({'raw': [BytesAt(2, b'XY'), BytesAt(6, b'Z')]})
        # the same range again: one change from its first old bytes to its last new ones; an empty list is a value
        changes.apply({'raw': BytesAt(2, b'QR'), 'items': []})
        self.assertEqual(bytes(data['raw']), b'abQRefZh')
        self.assertEqual(data['items'], [])
        self.assertEqual(
            [{k: v for k, v in c.items() if k != 'timestamp'} for c in changes.list()],
            [
                {'id': 'res__raw', 'op': 'binary_delta', 'index': 2, 'oldPart': list(b'cd'), 'newPart': list(b'QR')},
                {'id': 'res__raw', 'op': 'binary_delta', 'index': 6, 'oldPart': list(b'g'), 'newPart': list(b'Z')},
                {'id': 'res__items', 'op': 'set', 'oldValue': [1], 'newValue': []},
            ],
        )
        # undone in place
        raw = data['raw']
        for change in reversed(changes.list()[:2]):
            _replace_bytes(data, 'raw', change['index'], change['newPart'], change['oldPart'])
        self.assertIs(data['raw'], raw)
        self.assertEqual(bytes(raw), b'abcdefgh')

    def test_unchanged_bytes_make_no_change(self):
        data = {'raw': b'abcd'}
        changes = _ValueChanges('res', data)
        changes.apply({'raw': BytesAt(1, b'XY')})
        changes.apply({'raw': BytesAt(1, b'bc')})
        self.assertEqual(changes.list(), [])
