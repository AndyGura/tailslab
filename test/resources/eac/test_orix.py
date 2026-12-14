import os
import unittest
from copy import deepcopy
from io import BytesIO

from library import require_file, require_resource
from library.context import ReadContext
from library.spatial_edit import apply_spatial_moves
from resources.eac.geometries import OrixGeometry
from resources.eac.psx import psx_crc16
from serializers.geometries import orix_polygon_textures

SAMPLES = os.path.join(os.path.dirname(__file__), '..', '..', 'samples')


class TestOrixGeometry(unittest.TestCase):
    def test_car_archive_models(self):
        path = os.path.join(SAMPLES, 'ZTSUPRA.VSM')
        name, block, data = require_file(path, lazy=False)
        children = {x['alias']: x['item'] for x in data['children']}
        for alias in ('tsupra.por', 'tsupral.por'):
            item = children[alias]
            self.assertIsInstance(block.item_block.possible_blocks[item['choice_index']], OrixGeometry)
        model = children['tsupra.por']['data']
        self.assertEqual(model['version'], 800)
        self.assertEqual(model['name'].rstrip('\0'), '_SUPRA')
        self.assertEqual((model['num_vrtx'], model['num_shape_vrtx'], len(model['polygons'])), (118, 102, 65))
        self.assertEqual(len(model['polygon_textures']), 55)
        self.assertEqual(model['polygon_textures'][0], {'polygon_index': 0, 'file_name': 'J000'})
        self.assertEqual({x['draw_type'] for x in model['polygons']}, {12})
        # 32:7 fixed point, as the PC car models: the car is 1.89 m wide and 4.55 m long
        self.assertEqual(model['vertices']['choice_index'], 0)
        shape = model['vertices']['data'][: model['num_shape_vrtx']]
        self.assertAlmostEqual(max(v['x'] for v in shape) - min(v['x'] for v in shape), 242 / 128)
        self.assertAlmostEqual(max(v['z'] for v in shape) - min(v['z'] for v in shape), 582 / 128)
        material = model['materials'][0]
        self.assertEqual(
            material['textures'],
            {
                'unknown': 1,
                'num_polygon_textures': 10,
                'first_polygon_texture': 0,
                'per_polygon_textures': True,
                'unknown_bit_0': True,
            },
        )
        self.assertFalse(model['materials'][5]['textures']['per_polygon_textures'])
        self.assertEqual(model['materials'][5]['name'], b'rertires')
        self.assertEqual([x['name'] for x in model['morphs']], ['left_tur', 'right_tu'])
        self.assertEqual([x['name'] for x in model['partitions']], ['NON-SORT', 'inside', 'surface', 'outside'])
        # every item of a car archive ends with its own CRC footer
        self.assertIsNotNone(model['crc_footer'])
        with open(path, 'rb') as f:
            original = f.read()
        self.assertEqual(block.pack(data), original)

    def test_changed_model_gets_new_size_and_crc(self):
        name, block, data = require_file(os.path.join(SAMPLES, 'ZTSUPRA.VSM'), lazy=False)
        item = next(x['item'] for x in data['children'] if x['alias'] == 'tsupra.por')
        orix = block.item_block.possible_blocks[item['choice_index']]
        model = item['data']
        original = orix.pack(model)
        model['labels'].append({'name': 'test', 'offset': [0, 0, 0], 'index': 1})
        packed = orix.pack(model)
        self.assertEqual(len(packed), len(original) + 12)
        self.assertEqual(int.from_bytes(packed[4:8], 'little'), len(packed) - 12)
        self.assertEqual(packed[-12:-8], b'CRCF')
        self.assertEqual(int.from_bytes(packed[-4:], 'little'), psx_crc16(packed[:-12]))
        # the vertex format follows the file name
        buffer = BytesIO(packed)
        buffer.name = 'tsupra.por'
        again = orix.unpack(ReadContext(buffer), read_bytes_amount=len(packed))
        self.assertEqual(again['vertices'], model['vertices'])
        self.assertEqual(again['num_lbl'], 7)
        self.assertEqual(again['labels'][-1]['name'], 'test')
        self.assertEqual(again['vmap'], model['vmap'])
        self.assertEqual(again['lbl_ptr'] + 7 * 12, again['vrtx_ptr'])

    def test_track_props(self):
        path = os.path.join(SAMPLES, 'ZAL1_POR.FAM')
        name, block, data = require_file(path, lazy=False)
        item = data['children'][0]['item']
        self.assertIsInstance(block.item_block.possible_blocks[item['choice_index']], OrixGeometry)
        model = item['data']
        self.assertEqual(model['name'].rstrip('\0'), '_TRESTLE')
        # 32:4 fixed point, as the PC props; the footer after it is the one of the FAM
        self.assertEqual(model['vertices']['choice_index'], 1)
        self.assertIsNone(model['crc_footer'])
        with open(path, 'rb') as f:
            original = f.read()
        self.assertEqual(block.pack(data), original)


class TestOrixSpatialEdits(unittest.TestCase):
    @staticmethod
    def _model(path, item_path):
        name, _, _ = require_file(path, lazy=False)
        (resource_id, block, data), _ = require_resource(name + item_path)
        return resource_id, block, deepcopy(data)

    def test_prop_handles_and_vertex_moves(self):
        # the AL1 trestle prop of the PSX: 14 vertices, 5 quads (32:4 vertices), as the PC one
        resource_id, block, data = self._model(os.path.join(SAMPLES, 'ZAL1_POR.FAM'), '__children/0/item/data')
        self.assertEqual([k['kind'] for k in block.schema['spatial_edit']], ['vertex', 'polygon'])
        vertices = block.spatial_handles(data, 'vertex')
        polygons = block.spatial_handles(data, 'polygon')
        self.assertEqual((len(vertices), len(polygons)), (14, 5))
        # export space: [x, z, y]
        v = data['vertices']['data'][3]
        self.assertEqual(vertices[3]['position'], [v['x'], v['z'], v['y']])
        # a `flip_normal` polygon's drawn side is reversed from the second corner, as the serializer writes it
        polygon = data['polygons'][0]
        self.assertTrue(polygon['mapping']['flip_normal'])
        corners = data['vmap'][polygon['offset_3d'] : polygon['offset_3d'] + 4]
        self.assertEqual(polygons[0]['vertices'], [str(corners[i]) for i in (1, 0, 3, 2)])
        self.assertEqual(polygons[0]['data_path'], 'polygons/0')

        a = vertices[3]['position']
        moves = [{'id': '3', 'position': [a[0] + 0.11, a[1], a[2] - 0.3]}]
        changes, stored = apply_spatial_moves(resource_id, block, data, 'vertex', moves)
        self.assertEqual([c['id'] for c in changes], [f'{resource_id}/vertices/data/3'])
        for stored_value, asked in zip(stored[0]['position'], moves[0]['position']):
            self.assertAlmostEqual(stored_value, asked, delta=1 / 32)
            self.assertEqual(stored_value * 16, round(stored_value * 16))
        # written in the FAM (no footer of its own) and read back
        buffer = BytesIO(block.pack(data))
        buffer.name = 'ZAL1_POR.FAM'
        written = block.unpack(ReadContext(buffer), read_bytes_amount=len(buffer.getvalue()))
        self.assertIsNone(written['crc_footer'])
        self.assertEqual(block.spatial_handle(written, 'vertex', '3'), stored[0])

    def test_car_vertex_moves_keep_the_footer(self):
        resource_id, block, data = self._model(os.path.join(SAMPLES, 'ZTSUPRA.VSM'), '__children/2/item/data')
        self.assertEqual(data['name'].rstrip('\0'), '_SUPRA')
        # the steering morph deltas have no handles
        vertices = block.spatial_handles(data, 'vertex')
        self.assertEqual(len(vertices), data['num_shape_vrtx'])
        a = vertices[5]['position']
        _, stored = apply_spatial_moves(
            resource_id, block, data, 'vertex', [{'id': '5', 'position': [a[0] + 0.5, *a[1:]]}]
        )
        # cars hold 32:7 fixed point coordinates
        self.assertAlmostEqual(stored[0]['position'][0], a[0] + 0.5, delta=1 / 256)
        packed = block.pack(data)
        self.assertEqual(packed[-12:-8], b'CRCF')
        self.assertEqual(int.from_bytes(packed[-4:], 'little'), psx_crc16(packed[:-12]))
        buffer = BytesIO(packed)
        buffer.name = 'tsupra.por'
        written = block.unpack(ReadContext(buffer), read_bytes_amount=len(packed))
        self.assertEqual(block.spatial_handle(written, 'vertex', '5'), stored[0])

    def test_own_image_added_to_a_material_is_written(self):
        # what the GUI does to give a polygon an image of its own: an item at the end of its material's
        # `polygon_textures`, the items of the materials after it moved up (the Supra's wing material 4 has items
        # 51..54, the materials after it none from 55 on)
        _, block, data = self._model(os.path.join(SAMPLES, 'ZTSUPRA.VSM'), '__children/2/item/data')
        before = orix_polygon_textures(data)
        self.assertEqual(before[54], 'shad')
        data['polygons'][54]['material_index'] = 4
        data['polygon_textures'].insert(55, {'polygon_index': 54, 'file_name': 'J000'})
        for i, material in enumerate(data['materials']):
            if i == 4:
                material['textures']['num_polygon_textures'] += 1
            elif i > 4:
                material['textures']['first_polygon_texture'] += 1
        buffer = BytesIO(block.pack(data))
        buffer.name = 'tsupra.por'
        written = block.unpack(ReadContext(buffer), read_bytes_amount=len(buffer.getvalue()))
        self.assertEqual(written['num_polygon_textures'], 56)
        self.assertEqual(written['polygons_ptr'], 120 + 56 * 8)
        self.assertEqual(orix_polygon_textures(written), before[:54] + ['J000'] + before[55:])
