import os
import unittest
from copy import deepcopy
from io import BytesIO

from library import require_file, require_resource
from library.context import ReadContext
from library.spatial_edit import apply_spatial_moves
from library.utils.id import join_id

SAMPLES = os.path.join(os.path.dirname(__file__), '..', '..', 'samples')


class TestGeoSpatialEdits(unittest.TestCase):
    @staticmethod
    def _model(alias):
        # a GEO of NFS2 SE's CARDATA.VIV
        name, _, viv = require_file(os.path.join(SAMPLES, 'CARDATA.VIV'), lazy=False)
        index = next(i for i, c in enumerate(viv['children']) if c['alias'] == alias)
        (resource_id, block, data), _ = require_resource(join_id(name, 'children', str(index), 'item', 'data'))
        return resource_id, block, deepcopy(data)

    def test_handles_of_all_parts(self):
        # the Land Rover (traffic): medium and low poly parts only, as the NFS2 props, each with its pivot
        _, block, data = self._model('LAND.geo')
        self.assertEqual([k['kind'] for k in block.schema['spatial_edit']], ['vertex', 'polygon'])
        parts = data['parts']
        vertices = block.spatial_handles(data, 'vertex')
        polygons = block.spatial_handles(data, 'polygon')
        self.assertEqual(len(vertices), sum(p['num_vrtx'] for p in parts))
        self.assertEqual(len(polygons), sum(p['num_plgn'] for p in parts))
        # numbered on from part to part; export space [x, z, y] with the part's pos added
        first = sum(p['num_vrtx'] for p in parts[:22])
        v, pos = parts[22]['vertices'][3], parts[22]['pos']
        self.assertNotEqual(pos['y'], 0)
        handle = vertices[first + 3]
        self.assertEqual(handle['position'], [v['x'] + pos['x'], v['z'] + pos['z'], v['y'] + pos['y']])
        self.assertEqual(handle['data_path'], 'parts/22/vertices/3')
        self.assertEqual(handle['label'], 'Vertex 3 of part 22')
        # the drawn side as the serializer writes it: the stored order with `flip_normal`, else reversed; a triangle
        # has 3 corners (its 4th index repeats the 3rd)
        first_polygon = sum(p['num_plgn'] for p in parts[:21])
        for k, polygon in enumerate(parts[21]['polygons']):
            handle = polygons[first_polygon + k]
            mapping = polygon['mapping']
            indices = polygon['vertex_indices'][: 3 if mapping['is_triangle'] else 4]
            if not mapping['flip_normal']:
                indices = indices[::-1]
            first_vertex = sum(p['num_vrtx'] for p in parts[:21])
            self.assertEqual(handle['vertices'], [str(first_vertex + i) for i in indices])
            self.assertEqual(handle['two_sided'], mapping['double_sided'])
            self.assertEqual(handle['data_path'], f'parts/21/polygons/{k}')
        self.assertTrue(any(p['mapping']['is_triangle'] for p in parts[21]['polygons']))
        self.assertTrue(any(p['mapping']['flip_normal'] for p in parts[21]['polygons']))

    def test_vertex_moves_are_stored_relative_to_the_part(self):
        resource_id, block, data = self._model('LAND.geo')
        first = sum(p['num_vrtx'] for p in data['parts'][:22])
        handle_id = str(first + 3)
        a = block.spatial_handle(data, 'vertex', handle_id)['position']
        moves = [{'id': handle_id, 'position': [a[0] + 0.1, a[1] - 0.2, a[2] + 0.3]}]
        changes, stored = apply_spatial_moves(resource_id, block, data, 'vertex', moves)
        self.assertEqual([c['id'] for c in changes], [join_id(resource_id, 'parts', '22', 'vertices', '3')])
        # 8.8 fixed point coordinates
        for stored_value, asked in zip(stored[0]['position'], moves[0]['position']):
            self.assertAlmostEqual(stored_value, asked, delta=1 / 256)
        packed = block.pack(data)
        written = block.unpack(ReadContext(BytesIO(packed)), read_bytes_amount=len(packed))
        self.assertEqual(block.spatial_handle(written, 'vertex', handle_id), stored[0])
