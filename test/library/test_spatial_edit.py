import json
import unittest

from library.changes_service import BytesEdits
from library.spatial_edit import BytesAt, _ValueChanges
from serializers.misc.json_utils import convert_bytes


class TestValueChanges(unittest.TestCase):
    def test_bytes_values_are_binary_deltas(self):
        data = {'raw': b'abcdefgh', 'items': [1]}
        with _ValueChanges('res', data) as changes:
            changes.apply({'raw': [BytesAt(2, b'XY'), BytesAt(6, b'Z')]})
            # the same range again: one change from its first old bytes to its last new ones; an empty list is a value
            changes.apply({'raw': BytesAt(2, b'QR'), 'items': []})
        # bytes, as read: the GUI gets them
        self.assertIs(type(data['raw']), bytes)
        self.assertEqual(data['raw'], b'abQRefZh')
        self.assertEqual(data['items'], [])
        self.assertEqual(
            [{k: v for k, v in c.items() if k != 'timestamp'} for c in changes.list()],
            [
                {'id': 'res__raw', 'op': 'binary_delta', 'index': 2, 'oldPart': list(b'cd'), 'newPart': list(b'QR')},
                {'id': 'res__raw', 'op': 'binary_delta', 'index': 6, 'oldPart': list(b'g'), 'newPart': list(b'Z')},
                {'id': 'res__items', 'op': 'set', 'oldValue': [1], 'newValue': []},
            ],
        )
        json.dumps(convert_bytes(data))
        # undone
        with BytesEdits() as edits:
            for change in reversed(changes.list()[:2]):
                edits.replace(data, 'raw', change['index'], change['newPart'], change['oldPart'])
        self.assertIs(type(data['raw']), bytes)
        self.assertEqual(data['raw'], b'abcdefgh')

    def test_a_field_set_after_its_bytes_changed_keeps_bytes(self):
        # a floor's grid resized by a later move of the same change: its whole item set after `BytesAt`s of it
        data = {'raw': b'abcd'}
        with _ValueChanges('res', data) as changes:
            changes.apply({'raw': BytesAt(1, b'XY')})
            changes.apply({'raw': bytearray(b'aXYde')})
        self.assertIs(type(data['raw']), bytes)
        listed = changes.list()
        self.assertEqual([c['op'] for c in listed], ['binary_delta', 'set'])
        self.assertIs(type(listed[1]['oldValue']), bytes)
        self.assertIs(type(listed[1]['newValue']), bytes)
        self.assertEqual((listed[1]['oldValue'], listed[1]['newValue']), (b'aXYd', b'aXYde'))
        json.dumps(convert_bytes(listed))

    def test_bytes_are_kept_when_a_move_fails(self):
        data = {'raw': b'abcd'}
        with self.assertRaises(ValueError):
            with _ValueChanges('res', data) as changes:
                changes.apply({'raw': BytesAt(1, b'XY')})
                raise ValueError('a later move failed')
        self.assertIs(type(data['raw']), bytes)

    def test_unchanged_bytes_make_no_change(self):
        data = {'raw': b'abcd'}
        with _ValueChanges('res', data) as changes:
            changes.apply({'raw': BytesAt(1, b'XY')})
            changes.apply({'raw': BytesAt(1, b'bc')})
        self.assertEqual(changes.list(), [])


class TestConvertBytes(unittest.TestCase):
    def test_every_bytes_type_is_sent_as_bytes(self):
        for value in (b'ab', bytearray(b'ab'), memoryview(b'ab')):
            self.assertEqual(convert_bytes({'raw': value}), {'raw': {'$bytes': [97, 98]}})
