import json
import unittest

from library.changes_service import BytesEdits
from library.spatial_edit import (
    BytesAt,
    _ValueChanges,
    apply_mesh_normals,
    apply_spatial_action,
    apply_spatial_moves,
)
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
        self.assertEqual(data['raw'], b'abcd')

    def test_unchanged_bytes_make_no_change(self):
        data = {'raw': b'abcd'}
        with _ValueChanges('res', data) as changes:
            changes.apply({'raw': BytesAt(1, b'XY')})
            changes.apply({'raw': BytesAt(1, b'bc')})
        self.assertEqual(changes.list(), [])

    def test_overlapping_ranges_are_one_change(self):
        data = {'raw': b'abcdefgh'}
        with _ValueChanges('res', data) as changes:
            changes.apply({'raw': BytesAt(1, b'XYZ')})
            changes.apply({'raw': BytesAt(3, b'PQ')})
            changes.apply({'raw': BytesAt(1, b'MN')})
        self.assertEqual(data['raw'], b'aMNPQfgh')
        listed = [{k: v for k, v in c.items() if k != 'timestamp'} for c in changes.list()]
        self.assertEqual(
            listed,
            [{'id': 'res__raw', 'op': 'binary_delta', 'index': 1, 'oldPart': list(b'bcde'), 'newPart': list(b'MNPQ')}],
        )


class _PointsBlock:
    """Moves of points `points/<id>` (and of byte `id` of `raw`); `fail_move` / `fail_handle`: the id whose move or
    read-back raises"""

    def __init__(self, fail_move=None, fail_handle=None):
        self.fail_move = fail_move
        self.fail_handle = fail_handle

    def spatial_move(self, data, kind, id, position, rotation=None):
        if id == self.fail_move:
            raise ValueError('this move fails')
        return {f'points/{id}': position[0], 'raw': BytesAt(int(id), b'X'), 'group': {'moved': id}}

    def spatial_handle(self, data, kind, id):
        if id == self.fail_handle:
            raise ValueError('this handle fails')
        return {'id': id, 'position': [data['points'][int(id)], 0, 0]}

    def spatial_action(self, data, kind, action, args):
        # the second value's path is not in the data
        return {'points/0': 9.0, 'missing/0': 1}, {'ids': []}

    def mesh_normal_values(self, data, index, normal):
        if str(index) == self.fail_move:
            raise ValueError('this normal fails')
        return {f'points/{index}': normal[0]}


def _points_data():
    return {'points': [1.0, 2.0, 3.0], 'raw': b'abc', 'group': {'moved': None}}


class TestFailedEditsLeaveTheData(unittest.TestCase):
    def _moves(self, *ids):
        return [{'id': id, 'position': [10.0 + int(id), 0, 0]} for id in ids]

    def test_moves_before_a_failing_move_are_undone(self):
        data = _points_data()
        with self.assertRaises(ValueError):
            apply_spatial_moves('res', _PointsBlock(fail_move='2'), data, 'point', self._moves('0', '1', '2'))
        self.assertEqual(data, _points_data())
        self.assertIs(type(data['raw']), bytes)

    def test_moves_are_undone_when_a_handle_cannot_be_read_back(self):
        data = _points_data()
        with self.assertRaises(ValueError):
            apply_spatial_moves('res', _PointsBlock(fail_handle='1'), data, 'point', self._moves('0', '1'))
        self.assertEqual(data, _points_data())
        self.assertIs(type(data['raw']), bytes)

    def test_normals_before_a_failing_normal_are_undone(self):
        data = _points_data()
        with self.assertRaises(ValueError):
            apply_mesh_normals('res', _PointsBlock(fail_move='1'), data, {0: [0, 0, 1], 1: [0, 1, 0]})
        self.assertEqual(data, _points_data())

    def test_an_action_failing_halfway_is_undone(self):
        data = _points_data()
        with self.assertRaises(KeyError):
            apply_spatial_action('res', _PointsBlock(), data, 'point', 'insert', {})
        self.assertEqual(data, _points_data())

    def test_a_value_set_again_through_its_parent_is_undone(self):
        data = {'a': {'b': 1}, 'c': b'xy'}
        original = data['a']
        with self.assertRaises(ValueError):
            with _ValueChanges('res', data) as changes:
                changes.apply({'a/b': 2, 'c': BytesAt(0, b'Q')})
                changes.apply({'a': {'b': 3, 'd': 4}, 'c': BytesAt(1, b'R')})
                changes.apply({'a/b': 5, 'c': BytesAt(0, b'S')})
                raise ValueError('a later move failed')
        self.assertEqual(data, {'a': {'b': 1}, 'c': b'xy'})
        # the data's own objects, not copies
        self.assertIs(data['a'], original)

    def test_moves_that_succeed_are_kept(self):
        data = _points_data()
        changes, handles = apply_spatial_moves('res', _PointsBlock(), data, 'point', self._moves('0', '1'))
        self.assertEqual(data['points'], [10.0, 11.0, 3.0])
        self.assertEqual(data['raw'], b'XXc')
        self.assertEqual([h['position'][0] for h in handles], [10.0, 11.0])
        self.assertEqual(len(changes), 5)


class TestConvertBytes(unittest.TestCase):
    def test_every_bytes_type_is_sent_as_bytes(self):
        for value in (b'ab', bytearray(b'ab'), memoryview(b'ab')):
            self.assertEqual(convert_bytes({'raw': value}), {'raw': {'$bytes': [97, 98]}})


class TestVertexRecordLayouts(unittest.TestCase):
    def test_layout_should_be_kept_across_moves_and_made_again_after_other_changes(self):
        from library.changes_service import ChangeExecutor
        from library.spatial_edit import VertexRecordLayout, VertexRecordSpatialEditable

        class Block(VertexRecordSpatialEditable):
            made = 0

            def record_layout(self, read_data):
                Block.made += 1
                positions = [tuple(p) for p in read_data['positions']]
                return VertexRecordLayout([(positions, None, [(0, 1, 2)])])

        block, data = Block(), {'positions': [[0, 0, 0], [1, 0, 0], [0, 1, 0]]}
        first = block._layout(data)
        # a vertex move changes values only: its revision, not the structure's
        ChangeExecutor.revision += 1
        self.assertIs(block._layout(data), first)
        # a Data tab edit, an import or an undo applied through the executor may change the records in place
        data['positions'].append([0, 0, 1])
        ChangeExecutor.apply_change({'op': 'bundle', 'changes': []})
        self.assertIsNot(block._layout(data), first)
        self.assertEqual(Block.made, 2)


class TestPerCallValues(unittest.TestCase):
    def test_value_should_be_the_one_its_own_thread_set(self):
        import threading

        from library.spatial_edit import PerCallValue

        class Block:
            resource_id = PerCallValue()

        block, seen = Block(), {}
        block.resource_id = 'main'

        def call(name):
            block.resource_id = name
            seen[name] = block.resource_id

        threads = [threading.Thread(target=call, args=(f'call {i}',)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(seen, {f'call {i}': f'call {i}' for i in range(4)})
        self.assertEqual(block.resource_id, 'main')


class _Socket:
    def on_append_changes(self, changes):
        pass


def _record_in_history(test: unittest.TestCase):
    """The history of the GUI (`ChangesService`) with a socket that takes every change, emptied after the test"""
    from library.changes_service import ChangesService

    socket, ChangesService.ws_instance = ChangesService.ws_instance, _Socket()
    test.addCleanup(setattr, ChangesService, 'ws_instance', socket)
    test.addCleanup(ChangesService.clear)


class TestSpatialEditsInTheHistory(unittest.TestCase):
    def test_a_file_with_no_tab_stays_pinned_after_its_move(self):
        from api.endpoints.resource_api import ResourceAPI
        from library.loader import pinned_files, unpin_file

        _record_in_history(self)
        self.addCleanup(unpin_file, 'nfs-test-unpinned-file')
        self.assertNotIn('nfs-test-unpinned-file', pinned_files)
        apply_spatial_moves(
            'nfs-test-unpinned-file',
            _PointsBlock(),
            _points_data(),
            'point',
            [{'id': '0', 'position': [10.0, 0, 0]}],
            ResourceAPI._append_bundle,
        )
        # it has unsaved changes: the file cache keeps its tree until it is saved or its tab closed
        self.assertIn('nfs-test-unpinned-file', pinned_files)

    def test_an_import_makes_vertex_record_layouts_again_a_move_does_not(self):
        from api.endpoints.resource_api import ResourceAPI
        from library.changes_service import ChangesService
        from library.spatial_edit import VertexRecordLayout, VertexRecordSpatialEditable

        class Block(VertexRecordSpatialEditable):
            def record_layout(self, read_data):
                positions = [tuple(p) for p in read_data['positions']]
                return VertexRecordLayout([(positions, None, [(0, 1, 2)])])

        _record_in_history(self)
        block, data = Block(), {'positions': [[0, 0, 0], [1, 0, 0], [0, 1, 0]]}
        first = block._layout(data)
        change = {'id': 'res__positions/0/0', 'op': 'set', 'oldValue': 0, 'newValue': 1}
        ResourceAPI._append_bundle([change])
        self.assertIs(block._layout(data), first)
        # an import replaces the data in place (SerializationAPI._apply_deserialized), then adds its changes
        data['positions'].append([0, 0, 1])
        ChangesService.append_changes([{'id': '', 'op': 'bundle', 'changes': [change]}])
        self.assertIsNot(block._layout(data), first)
