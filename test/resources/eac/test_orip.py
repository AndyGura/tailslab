import os
import tempfile
import unittest
from copy import deepcopy
from io import BytesIO

from library import require_file, require_resource
from library.context import ReadContext
from library.exceptions import DataIntegrityException
from library.loader import clear_file_cache
from library.spatial_edit import apply_spatial_moves
from resources.eac.geometries.tnfs import NamedIndex

GOLDEN_CORPUS = os.path.join(os.path.dirname(__file__), '..', '..', 'golden_corpus')


class TestOripNames(unittest.TestCase):
    def test_garbage_name_is_written_back_as_read(self):
        # a DVIPER fx_polys entry: name bytes 80 02, not UTF-8
        raw = b'\x80\x02\x00\x00\x00\x00\x00\x00' + (84).to_bytes(4, 'little')
        block = NamedIndex()
        data = block.unpack(ReadContext(BytesIO(raw)))
        self.assertEqual(block.estimate_packed_size(data), 12)
        self.assertEqual(block.pack(data), raw)

    def test_renamed_entry_keeps_12_bytes(self):
        block = NamedIndex()
        data = block.unpack(ReadContext(BytesIO(b'lt_frnt\x00' + (3).to_bytes(4, 'little'))))
        data['name'] = 'lt'
        self.assertEqual(block.estimate_packed_size(data), 12)
        self.assertEqual(block.pack(data), b'lt\x00\x00\x00\x00\x00\x00' + (3).to_bytes(4, 'little'))
        data['name'] = 'too_long'
        with self.assertRaisesRegex(DataIntegrityException, 'longer than 7 bytes'):
            block.pack(data)

    def test_block_size_follows_renamed_labels(self):
        path = os.path.join(GOLDEN_CORPUS, 'JEEP.CFM')
        name, block, data = require_file(path, lazy=False)
        model = data['children'][0]['item']['data']
        model['labels'][0]['name'] = 'b'
        with tempfile.TemporaryDirectory() as tmp:
            saved = os.path.join(tmp, 'JEEP.CFM')
            with open(saved, 'wb') as f:
                f.write(block.pack(data, name=name))
            _, _, reread = require_file(saved, lazy=False)
            clear_file_cache(saved)
        model = reread['children'][0]['item']['data']
        self.assertEqual(model['resource_id'], 'ORIP')
        self.assertEqual(model['labels'][0]['name'], 'b')
        clear_file_cache(path)


class TestOripSpatialEdits(unittest.TestCase):
    # the AL1 trestle prop: 14 vertices, 5 quads (32:4 vertices)
    PROP_ID = '__children/3/item/data/children/0/item/data/children/0/item/data'

    @staticmethod
    def _model(path, item_path):
        name, _, _ = require_file(path, lazy=False)
        (resource_id, block, data), _ = require_resource(name + item_path)
        return resource_id, block, deepcopy(data)

    @staticmethod
    def _written(block, data, extension):
        """The model as written and read back"""
        buffer = BytesIO(block.pack(data))
        buffer.name = f'ORIP.{extension}'
        return block.unpack(ReadContext(buffer), read_bytes_amount=len(buffer.getvalue()))

    def test_handles_are_the_shape_vertices_and_the_drawn_polygons(self):
        _, block, data = self._model(os.path.join(GOLDEN_CORPUS, 'AL1_001.FAM'), self.PROP_ID)
        self.assertEqual([k['kind'] for k in block.schema['spatial_edit']], ['vertex', 'polygon'])
        vertices = block.spatial_handles(data, 'vertex')
        polygons = block.spatial_handles(data, 'polygon')
        self.assertEqual(len(vertices), 14)
        self.assertEqual(len(polygons), 5)
        # export space: [x, z, y]
        v = data['vertices']['data'][3]
        self.assertEqual(vertices[3]['position'], [v['x'], v['z'], v['y']])
        # polygon 0 has `flip_normal`: its drawn side is reversed from the second corner, as the serializer writes it
        polygon = data['polygons'][0]
        self.assertTrue(polygon['mapping']['flip_normal'])
        corners = data['vmap'][polygon['offset_3d'] : polygon['offset_3d'] + 4]
        self.assertEqual(polygons[0]['vertices'], [str(corners[i]) for i in (1, 0, 3, 2)])
        self.assertEqual(polygons[0]['corners'], [vertices[int(i)]['position'] for i in polygons[0]['vertices']])
        self.assertEqual(polygons[0]['data_path'], 'polygons/0')

    def test_vertex_moves_keep_the_file_precision_in_one_change(self):
        resource_id, block, data = self._model(os.path.join(GOLDEN_CORPUS, 'AL1_001.FAM'), self.PROP_ID)
        a, b = block.spatial_handle(data, 'vertex', '3'), block.spatial_handle(data, 'vertex', '5')
        moves = [
            {'id': '3', 'position': [a['position'][0] + 0.11, a['position'][1], a['position'][2] - 0.3]},
            {'id': '5', 'position': [b['position'][0], b['position'][1] + 1, b['position'][2]]},
        ]
        changes, stored = apply_spatial_moves(resource_id, block, data, 'vertex', moves)
        self.assertEqual(
            [c['id'] for c in changes], [f'{resource_id}/vertices/data/3', f'{resource_id}/vertices/data/5']
        )
        # props hold 32:4 fixed point coordinates: 1/16 m
        for handle, move in zip(stored, moves):
            for stored_value, asked in zip(handle['position'], move['position']):
                self.assertAlmostEqual(stored_value, asked, delta=1 / 32)
                self.assertEqual(stored_value * 16, round(stored_value * 16))
        written = self._written(block, data, 'FAM')
        self.assertEqual(block.spatial_handle(written, 'vertex', '3'), stored[0])
        self.assertEqual(block.spatial_handle(written, 'vertex', '5'), stored[1])

    def test_car_morph_deltas_have_no_handles(self):
        _, block, data = self._model('test/samples/TSUPRA.CFM', '__children/0/item/data')
        vertices = block.spatial_handles(data, 'vertex')
        morphed = sum(m['num_vertices'] for m in data['morphs'])
        self.assertGreater(morphed, 0)
        self.assertEqual(len(vertices), len(data['vertices']['data']) - morphed)
        # every polygon corner is a handle
        ids = {v['id'] for v in vertices}
        for polygon in block.spatial_handles(data, 'polygon'):
            self.assertTrue(set(polygon['vertices']) <= ids)

    def test_texture_coordinates_added_at_the_end_are_written(self):
        # what the GUI does to give a polygon UVs: new entries at the end of `vertex_uvs` and of `vmap`
        _, block, data = self._model(os.path.join(GOLDEN_CORPUS, 'AL1_001.FAM'), self.PROP_ID)
        polygon = data['polygons'][2]
        uvs = [{'u': 1, 'v': 2}, {'u': 30, 'v': 2}, {'u': 30, 'v': 40}, {'u': 1, 'v': 40}]
        polygon['offset_2d'] = len(data['vmap'])
        data['vmap'] += [len(data['vertex_uvs']) + k for k in range(4)]
        data['vertex_uvs'] += uvs
        written = self._written(block, data, 'FAM')
        polygon = written['polygons'][2]
        self.assertEqual(
            [written['vertex_uvs'][written['vmap'][polygon['offset_2d'] + k]] for k in range(4)],
            uvs,
        )
        self.assertEqual(written['polygons'][:2], data['polygons'][:2])


class TestWwwwEmptyEntries(unittest.TestCase):
    def test_entry_without_data_is_written_with_offset_0(self):
        # TNFS FAM files mark an empty entry with offset 0 (NTRACKFM/CY3_M01.FAM)
        path = os.path.join(GOLDEN_CORPUS, 'JEEP.CFM')
        name, block, data = require_file(path, lazy=False)
        data['children'][3] = {'item': {'choice_index': block.bytes_choice, 'data': b''}, 'post_offset_payload': b''}
        packed = block.pack(data, name=name)
        self.assertEqual(int.from_bytes(packed[20:24], 'little'), 0)
        with tempfile.TemporaryDirectory() as tmp:
            saved = os.path.join(tmp, 'JEEP.CFM')
            with open(saved, 'wb') as f:
                f.write(packed)
            _, _, reread = require_file(saved, lazy=False)
            clear_file_cache(saved)
        self.assertEqual(reread['children'][3]['item']['data'], b'')
        self.assertEqual(reread['children'][2], data['children'][2])
        clear_file_cache(path)


if __name__ == '__main__':
    unittest.main()
