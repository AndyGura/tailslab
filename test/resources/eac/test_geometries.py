import math
import os
import re
import struct
import unittest
from io import BytesIO
from os.path import getsize

from library.context import ReadContext
from resources.eac.compressions.ref_pack import RefPackCompression
from resources.eac.geometries.nfs5 import CrpGeometry, determine_triangle_info_row_type


class TestCrpGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open('test/samples/356b.crp', 'rb') as f:
            cls.uncompressed = RefPackCompression().uncompress(f, getsize('test/samples/356b.crp'))

    def _read(self, raw: bytes):
        return CrpGeometry().unpack(ReadContext(BytesIO(raw), read_bytes_amount=len(raw)), read_bytes_amount=len(raw))

    def test_crp_should_remain_the_same(self):
        data = self._read(self.uncompressed)
        output = CrpGeometry().pack(data)
        self.assertEqual(len(output), 3346432)
        self.assertEqual(output, self.uncompressed)

    def test_parts_end_with_the_last_part_of_an_article(self):
        data = self._read(self.uncompressed)
        first_part = 1 + len(data['articles']) + len(data['common_parts'])
        ends = [1 + i + a['local_offset'] + a['num_parts'] - first_part for i, a in enumerate(data['articles'])]
        self.assertEqual(len(data['parts']), max(ends))

    def test_parts_are_written_from_the_articles(self):
        # an article's name part removed: the parts after it, the articles' counts and offsets follow
        data = self._read(self.uncompressed)
        removed = data['articles'][3]['parts'].pop(
            next(j for j, p in enumerate(data['articles'][3]['parts']) if p['data']['identifier'] == 'emaN')
        )
        again = self._read(CrpGeometry().pack(data))
        self.assertEqual(len(again['parts']), len(data['parts']) - 1)
        self.assertEqual(again['articles'][3]['num_parts'], len(data['articles'][3]['parts']))
        for old, new in zip(data['articles'], again['articles']):
            self.assertEqual([p['data']['data'] for p in old['parts']], [p['data']['data'] for p in new['parts']])
        self.assertNotIn(removed['data']['data'], [p['data']['data'] for p in again['articles'][3]['parts']])

    def test_edited_parts_are_laid_out_again(self):
        block = CrpGeometry()
        data = self._read(self.uncompressed)
        vertices = next(p for p in data['parts'] if p['data']['identifier'] == 'tv')['data']
        vertices['data'].append(dict(vertices['data'][0]))
        name = next(p for p in data['parts'] if p['data']['identifier'] == 'emaN')['data']
        name['data'] = name['data'] + '_with_a_longer_name'
        output = block.pack(data)
        self.assertEqual(len(output) % 0x1000, 0)
        again = self._read(output)
        self.assertEqual([p['data']['data'] for p in again['parts']], [p['data']['data'] for p in data['parts']])
        self.assertEqual(
            [p['data']['data'] for p in again['common_parts']], [p['data']['data'] for p in data['common_parts']]
        )
        chunk = 1 + len(again['articles'])
        spans = []
        for part in again['common_parts'] + again['parts']:
            start = 16 * chunk + part['data']['offset']
            self.assertEqual(start % 16, 0)
            spans.append((start, start + part['data']['len']))
            chunk += 1
        spans.sort()
        self.assertGreaterEqual(spans[0][0], 16 * chunk)
        for (_, end), (start, _) in zip(spans, spans[1:]):
            self.assertLessEqual(end, start)
        self.assertEqual(
            next(p for p in again['parts'] if p['data']['identifier'] == 'tv')['data']['num_vertices'],
            len(vertices['data']),
        )


class TestCrpSpatialEdits(unittest.TestCase):
    """The mesh of the car sample: article 0 ("Legs1") is turned by its `rt` (x, y, z negated, moved)"""

    @classmethod
    def setUpClass(cls):
        with open('test/samples/356b.crp', 'rb') as f:
            cls.uncompressed = RefPackCompression().uncompress(f, getsize('test/samples/356b.crp'))

    def setUp(self):
        # a copy of its own: the edits change it
        self.block = CrpGeometry()
        self.data = self.block.unpack(
            ReadContext(BytesIO(self.uncompressed), read_bytes_amount=len(self.uncompressed)),
            read_bytes_amount=len(self.uncompressed),
        )

    def _exported_mesh(self, article: int, lod: int, frame: int):
        """Positions and normals of the export's meshes of an article's level and frame (export axes)"""
        from serializers.geometries import CrpGeometrySerializer

        positions, normals = [], []
        for i, _, info, sub_mesh, _, _ in CrpGeometrySerializer()._build_article_meshes(
            self.data, self.block, lambda m: None, article_index_in_names=True, car=True
        ):
            if (i, info['lod'], info['animation_index'], info['damage']) == (article, lod, frame, 0):
                positions += [[v[0], v[2], v[1]] for v in sub_mesh.vertices]
                normals += [[n[0], n[2], n[1]] for n in sub_mesh.vertex_normals]
        return positions, normals

    def test_vertices_are_the_exported_ones(self):
        handles = [h for h in self.block.spatial_handles(self.data, 'vertex') if h['part'] == '0/1/0']
        positions, normals = self._exported_mesh(0, 1, 0)

        def rounded(vectors):
            return {tuple(round(c, 5) for c in v) for v in vectors}

        self.assertEqual(rounded(h['position'] for h in handles), rounded(positions))
        self.assertEqual(
            rounded(h['position'] + h['normal'] for h in handles),
            rounded(p + n for p, n in zip(positions, normals)),
        )
        self.assertEqual(handles[0]['label'], 'Vertex 0 of Legs1 #0 LOD1')
        self.assertRegex(handles[0]['data_path'], r'^articles/0/parts/\d+/data/data/0$')
        # the other frames have the first frame's normals
        frame = next(h for h in self.block.spatial_handles(self.data, 'vertex') if h['part'].endswith('/1'))
        self.assertIsNone(frame['normal'])

    def test_vertex_moves_are_stored_through_the_transformation(self):
        from library.spatial_edit import apply_spatial_moves

        handle = self.block.spatial_handle(self.data, 'vertex', '0')
        target = [handle['position'][0] + 0.1, handle['position'][1] + 0.2, handle['position'][2] - 0.3]
        changes, handles = apply_spatial_moves(
            'car.crp__data', self.block, self.data, 'vertex', [{'id': '0', 'position': target, 'rotation': None}]
        )
        self.assertRegex(changes[0]['id'], r'^car\.crp__data/articles/0/parts/\d+/data/data/0/position$')
        # the planes of the triangles on the vertex follow (the `n$` part of the level): through the vertex moved
        old, new = changes[0]['oldValue'], changes[0]['newValue']
        planes = [c['newValue'] for c in changes[1:] if re.search(r'/parts/\d+/data/data/\d+$', c['id'])]
        self.assertTrue(planes)
        for plane in planes:
            normal = plane['normal']
            self.assertAlmostEqual(math.hypot(*normal.values()), 1, 5)
            self.assertAlmostEqual(sum(normal[k] * new[k] for k in 'xyz'), plane['threshold'], 5)
        # the transformation negates x, y and z: the stored vertex moves the other way
        self.assertAlmostEqual(new['x'] - old['x'], -0.1, places=5)
        self.assertAlmostEqual(new['z'] - old['z'], -0.2, places=5)
        self.assertAlmostEqual(new['y'] - old['y'], 0.3, places=5)
        for got, wanted in zip(handles[0]['position'], target):
            self.assertAlmostEqual(got, wanted, places=5)

    def test_glares_are_dummies(self):
        from library.spatial_edit import apply_spatial_moves
        from resources.eac.geometries.nfs5 import crp_transform_point

        # the model's kinds, then a track's (`Nfs5TrackSpatialEditable`: the GUI gives each editor its own)
        self.assertEqual(
            [k['kind'] for k in self.block.schema['spatial_edit']][:4], ['vertex', 'polygon', 'dummy', 'prop']
        )
        handles = self.block.spatial_handles(self.data, 'dummy')
        self.assertEqual(len(handles), 22)
        handle = handles[0]
        self.assertEqual(handle['id'], '117/0')
        self.assertEqual(handle['label'], 'Glare 0 of GlareHeadLight #117 and its mirrored copy')
        self.assertRegex(handle['data_path'], r'^articles/117/parts/\d+/data/data$')
        # the glare's position through its article's `rt` of level 1 (the headlight's has none, the mirror's part 3),
        # axes x, z, y
        for article, handle_id in [(117, '117/0'), (121, '121/0')]:
            glare_handle = next(h for h in handles if h['id'] == handle_id)
            parts = self.data['articles'][article]['parts']
            p = [parts[int(glare_handle['data_path'].split('/')[3])]['data']['data']['position'][k] for k in 'xyz']
            if article == 121:
                p = crp_transform_point(parts[3]['data']['data'], p)
            for got, wanted in zip(glare_handle['position'], [p[0], p[2], p[1]]):
                self.assertAlmostEqual(got, wanted, places=5)
        target = [handle['position'][0] + 0.1, handle['position'][1] - 0.2, handle['position'][2]]
        changes, moved = apply_spatial_moves(
            'car.crp__data', self.block, self.data, 'dummy', [{'id': '117/0', 'position': target, 'rotation': None}]
        )
        self.assertEqual([c['id'] for c in changes], [f'car.crp__data/{handle["data_path"]}/position'])
        for got, wanted in zip(moved[0]['position'], target):
            self.assertAlmostEqual(got, wanted, places=5)

    def test_normals_are_stored_through_the_transformation(self):
        from library.spatial_edit import apply_mesh_normals

        changes, handles = apply_mesh_normals('car.crp__data', self.block, self.data, {0: [0, 0, 2]})
        self.assertRegex(changes[0]['id'], r'/articles/0/parts/\d+/data/data/0/normal$')
        # up in the export (z) is the CRP's y, negated by the transformation
        self.assertEqual(changes[0]['newValue'], {'x': 0.0, 'y': -1.0, 'z': 0.0})
        self.assertEqual(handles[0]['normal'], [0.0, 0.0, 1.0])

    def test_triangles_follow_triangle_parts_changed_in_place(self):
        """An undone import changes a level's `pr` parts in place (index tables, counts): the triangles follow, a vertex
        move keeps the layout"""
        from library.changes_service import ChangeExecutor
        from library.spatial_edit import apply_spatial_moves
        from resources.eac.geometries.nfs5 import _CrpMeshLayout

        layout = self.block._layout(self.data)
        handle = self.block.spatial_handle(self.data, 'vertex', '0')
        apply_spatial_moves(
            'car.crp__data',
            self.block,
            self.data,
            'vertex',
            [{'id': '0', 'position': [c + 0.1 for c in handle['position']], 'rotation': None}],
        )
        ChangeExecutor.revision += 1
        self.assertIs(self.block._layout(self.data), layout)
        first = self.block.spatial_handles(self.data, 'polygon')[0]
        part = self.data['articles'][0]['parts'][int(first['data_path'].split('/')[3])]['data']
        table = part['data']['index_table']
        table[1], table[2] = table[2], table[1]
        part['num_data'] -= 3
        ChangeExecutor.revision += 1
        self.assertEqual(
            [p['vertices'] for p in self.block.mesh_polygons(self.data)],
            [vertices for _, _, _, vertices, _ in _CrpMeshLayout(self.block, self.data).polygons],
        )

    def test_triangles_and_their_texture_coordinates(self):
        polygons = self.block.spatial_handles(self.data, 'polygon')
        first = polygons[0]
        self.assertEqual(first['part'], '0/1/0')
        self.assertRegex(first['data_path'], r'^articles/0/parts/\d+/data$')
        self.assertTrue(first['label'].startswith('Triangle 0 of Legs1 #0 LOD1, part '))
        self.assertEqual(len(first['uvs']), 3)
        for uv in first['uvs']:
            item = self.data
            for key in uv['path'].split('/'):
                item = item[int(key)] if isinstance(item, list) else item[key]
            self.assertEqual(set(item), {'u', 'v'})
        # the corners of the export's faces
        vertices = {h['id']: h['position'] for h in self.block.spatial_handles(self.data, 'vertex')}
        self.assertEqual(first['corners'], [vertices[v] for v in first['vertices']])


class TestCrpTriangleInfoRows(unittest.TestCase):
    def _choice(self, row_type: bytes):
        from types import SimpleNamespace

        # 4 bytes before the row; the row: unk0, offset, length_used (10 bytes), row type, level, index stream
        buffer = BytesIO(b'\x00' * 4 + bytes(range(1, 11)) + row_type + b'\x00' * 4)
        buffer.seek(4)
        choice = determine_triangle_info_row_type(SimpleNamespace(buffer=buffer))
        # the buffer stays at the row
        self.assertEqual(buffer.tell(), 4)
        return choice

    def test_row_block_is_picked_by_row_type(self):
        # CullingInfoRow, NormalInfoRow, UVInfoRow, VertexInfoRow, VertexColorInfoRow, TriangleInfoRowBase
        self.assertEqual(self._choice(b'n$'), 0)
        self.assertEqual(self._choice(struct.pack('<H', 0)), 3)
        self.assertEqual(self._choice(struct.pack('<H', 1)), 1)
        self.assertEqual(self._choice(struct.pack('<H', 2)), 2)
        self.assertEqual(self._choice(struct.pack('<H', 3)), 4)
        self.assertEqual(self._choice(struct.pack('<H', 5)), 5)

    def test_car_sample_rows_match_their_types(self):
        from library import require_resource
        from library.utils.id import join_id

        (_, block, data), _ = require_resource(join_id('test/samples/356b.crp', 'data'))
        parts_choice = block.field_blocks_map['parts'].child
        triangle_choice = parts_choice.get_choice_index_by_class_name('TrianglePart')
        rows_choice = (
            parts_choice.possible_blocks[triangle_choice].field_blocks_map['data'].field_blocks_map['info_rows']
        )
        names = {'n$': 'CullingInfoRow', 0: 'VertexInfoRow', 1: 'NormalInfoRow', 2: 'UVInfoRow'}
        checked = 0
        for part in data['parts']:
            if part['choice_index'] != triangle_choice:
                continue
            part_data = part['data']['data']
            for row in part_data['info_rows']:
                row_type = row['data'].get('row_type', row['data'].get('identifier'))
                self.assertEqual(
                    rows_choice.child.possible_blocks[row['choice_index']].__class__.__name__, names[row_type]
                )
                checked += 1
            # one index table per index row
            self.assertEqual(len(part_data['index_table']), part['data']['num_data'] if part_data['index_rows'] else 0)
            self.assertEqual(
                len(part_data['uv_index_table']), part['data']['num_data'] if len(part_data['index_rows']) > 1 else 0
            )
        self.assertGreater(checked, 0)


def build_fce3_data():
    """Minimal FCE3 model: part 0 is a quad (2 triangles), part 1 is a semi-transparent double-sided triangle,
    one dummy"""
    from resources.eac.geometries.nfs3 import Fce3Geometry

    block = Fce3Geometry()
    data = block.new_data()
    data['num_parts'] = 2
    data['part_names'][0] = ':HB'
    data['part_names'][1] = ':HLFW'
    data['part_positions'][1] = {'x': 1.0, 'y': 2.0, 'z': 3.0}
    data['part_first_vertex'][:2] = [0, 4]
    data['part_num_vertices'][:2] = [4, 3]
    data['part_first_triangle'][:2] = [0, 2]
    data['part_num_triangles'][:2] = [2, 1]
    data['num_dummies'] = 1
    data['dummy_names'][0] = 'HFLO'
    data['dummy_positions'][0] = {'x': 0.5, 'y': 0.25, 'z': 2.0}
    data['num_arts'] = 1
    vertices = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 0), (1, 0, 0), (0, 0, 1)]
    data['vertices'] = [{'x': x, 'y': y, 'z': z} for x, y, z in vertices]
    data['normals'] = [{'x': 0.0, 'y': 1.0, 'z': 0.0} for _ in vertices]
    data['triangles'] = []
    for vertex_indices, semi_transparent in [([0, 1, 2], False), ([0, 2, 3], False), ([0, 1, 2], True)]:
        triangle = block.field_blocks_map['triangles'].child.new_data()
        triangle['vertex_indices'] = vertex_indices
        triangle['unk0'] = [0xFF00, 0xFF00, 0xFF00]
        triangle['flags']['semi_transparent'] = semi_transparent
        triangle['flags']['no_cull'] = semi_transparent
        triangle['u'] = [0.0, 0.5, 1.0]
        triangle['v'] = [0.25, 0.5, 0.75]
        data['triangles'].append(triangle)
    data['reserve1'] = bytes(32 * len(vertices))
    data['reserve2'] = bytes(12 * len(vertices))
    data['reserve3'] = bytes(12 * len(vertices))
    return block, data


class TestFce3Geometry(unittest.TestCase):
    def test_round_trip(self):
        block, data = build_fce3_data()
        packed = block.pack(data)
        self.assertEqual(len(packed), 0x1F04 + 7 * (12 + 12 + 32 + 12 + 12) + 3 * 56)
        read = block.unpack_from_bytes(packed)
        self.assertEqual(read['num_vertices'], 7)
        self.assertEqual(read['num_triangles'], 3)
        self.assertEqual(read['triangles_offset'], 7 * 24)
        self.assertEqual(read['reserve3_offset'], 7 * 68 + 3 * 56)
        self.assertEqual(read['part_names'][1], ':HLFW')
        self.assertEqual(read['dummy_names'][0], 'HFLO')
        self.assertEqual(read['triangles'][2]['vertex_indices'], [0, 1, 2])
        self.assertTrue(read['triangles'][2]['flags']['semi_transparent'])
        self.assertEqual(block.pack(read), packed)

    def test_detected_by_extension(self):
        from library.loader import probe_block_class
        from resources.eac.geometries import Fce3Geometry

        block, data = build_fce3_data()
        packed = block.pack(data)
        self.assertEqual(probe_block_class(BytesIO(packed), 'CAR.FCE', len(packed)), Fce3Geometry)

    def test_fce4_is_not_detected_as_fce3(self):
        from library.loader import probe_block_class
        from resources.eac.geometries import Fce4Geometry

        block, data = build_fce4_data()
        packed = block.pack(data)
        self.assertEqual(probe_block_class(BytesIO(packed), 'car.fce', len(packed)), Fce4Geometry)


class TestFceArtTextures(unittest.TestCase):
    ART = struct.pack('<II', 2, 1) + bytes(range(8)) + struct.pack('<II', 0, 0)

    def test_round_trip(self):
        from resources.eac.geometries import FceArtTextures

        block = FceArtTextures()
        data = block.unpack_from_bytes(self.ART)
        self.assertEqual(
            [(p['width'], p['height'], p['texels']) for p in data['pages']], [(2, 1, bytes(range(8))), (0, 0, b'')]
        )
        self.assertEqual(block.pack(data), self.ART)

    def test_detected_by_extension_and_layout(self):
        from library.loader import probe_block_class
        from resources.eac.geometries import FceArtTextures

        self.assertEqual(probe_block_class(BytesIO(self.ART), 'COP0.ART', len(self.ART)), FceArtTextures)
        # pages not filling the file
        with self.assertRaises(NotImplementedError):
            probe_block_class(BytesIO(self.ART + b'x'), 'COP0.ART', len(self.ART) + 1)


class TestFce3SpatialEdits(unittest.TestCase):
    def test_handles_are_the_exported_mesh(self):
        block, data = build_fce3_data()
        vertices = block.spatial_handles(data, 'vertex')
        self.assertEqual(len(vertices), 7)
        # part 1 at (1, 2, 3): its vertex 2 (0, 0, 1) in the export's axes x, z, y
        self.assertEqual(vertices[6]['position'], [1.0, 4.0, 2.0])
        self.assertEqual(vertices[6]['label'], 'Vertex 2 of part 1 (:HLFW)')
        self.assertEqual(vertices[6]['data_path'], 'vertices/6')
        self.assertEqual([v['part'] for v in vertices], ['0'] * 4 + ['1'] * 3)
        polygons = block.spatial_handles(data, 'polygon')
        # corners in stored order, numbered on from the part's first vertex; `no_cull` drawn from both sides
        self.assertEqual([p['vertices'] for p in polygons], [['0', '1', '2'], ['0', '2', '3'], ['4', '5', '6']])
        self.assertEqual([p['two_sided'] for p in polygons], [False, False, True])
        self.assertEqual(polygons[2]['label'], 'Triangle 0 of part 1 (:HLFW)')
        self.assertEqual(polygons[2]['data_path'], 'triangles/2')
        self.assertEqual([p['part'] for p in polygons], ['0', '0', '1'])

    def test_vertex_moves_are_stored_relative_to_the_part(self):
        from library.spatial_edit import apply_spatial_moves

        block, data = build_fce3_data()
        moves = [{'id': '6', 'position': [1.5, 4.25, 2.1], 'rotation': None}]
        changes, handles = apply_spatial_moves('CONE.FCE', block, data, 'vertex', moves)
        self.assertEqual([c['id'] for c in changes], ['CONE.FCE__vertices/6'])
        # float32, as the file holds it
        self.assertEqual(
            data['vertices'][6], {'x': 0.5, 'y': struct.unpack('<f', struct.pack('<f', 0.1))[0], 'z': 1.25}
        )
        self.assertAlmostEqual(handles[0]['position'][2], 2.1, places=6)
        self.assertEqual(block.unpack_from_bytes(block.pack(data))['vertices'][6], data['vertices'][6])

    def test_dummies_move_in_the_export_axes(self):
        from library.spatial_edit import apply_spatial_moves

        block, data = build_fce3_data()
        kind = next(k for k in block.schema['spatial_edit'] if k['kind'] == 'dummy')
        # points inside the model, moved without rotation
        self.assertEqual((kind['translate_axes'], kind['rotate_axes'], kind['see_through']), ('xyz', '', True))
        # (0.5, 0.25, 2.0) in the export's axes x, z, y, as the export's dummies
        self.assertEqual(
            block.spatial_handles(data, 'dummy'),
            [
                {
                    'id': '0',
                    'chunk': 0,
                    'position': [0.5, 2.0, 0.25],
                    'rotation': None,
                    'label': 'Dummy 0 (HFLO)',
                    'data_path': 'dummy_positions/0',
                }
            ],
        )
        moves = [{'id': '0', 'position': [0.6, 2.5, 0.3], 'rotation': None}]
        changes, handles = apply_spatial_moves('car.fce', block, data, 'dummy', moves)
        self.assertEqual([c['id'] for c in changes], ['car.fce__dummy_positions/0'])
        # float32, as the file holds it
        f32 = lambda v: struct.unpack('<f', struct.pack('<f', v))[0]
        self.assertEqual(data['dummy_positions'][0], {'x': f32(0.6), 'y': f32(0.3), 'z': 2.5})
        self.assertEqual(handles[0]['position'], [f32(0.6), 2.5, f32(0.3)])
        self.assertEqual(block.unpack_from_bytes(block.pack(data))['dummy_positions'][0], data['dummy_positions'][0])

    def test_normals_are_in_the_export_axes(self):
        from library.spatial_edit import apply_mesh_normals

        block, data = build_fce3_data()
        kinds = {kind['kind']: kind for kind in block.schema['spatial_edit']}
        self.assertTrue(kinds['vertex']['normals'] and kinds['polygon']['normals'])
        self.assertNotIn('normals', kinds['dummy'])
        # the normals (0, 1, 0): up, the export's z
        self.assertEqual(block.spatial_handles(data, 'vertex')[0]['normal'], [0.0, 0.0, 1.0])
        changes, handles = apply_mesh_normals('CONE.FCE', block, data, {1: [0, 2, 0]})
        self.assertEqual([c['id'] for c in changes], ['CONE.FCE__normals/1'])
        self.assertEqual(data['normals'][1], {'x': 0.0, 'y': 0.0, 'z': 1.0})
        self.assertEqual(handles[0]['normal'], [0.0, 1.0, 0.0])

    def test_auto_normals_average_the_drawn_sides_of_the_triangles(self):
        from library.spatial_edit import apply_mesh_normals

        block, data = build_fce3_data()
        # the quad of part 0 lies in the game's x / y plane, drawn towards -z: the export's -y
        self.assertEqual(block.mesh_auto_normals(data, [0]), {0: [0.0, -1.0, 0.0]})
        normals = block.mesh_auto_normals(data)
        self.assertEqual(sorted(normals), [0, 1, 2, 3, 4, 5, 6])
        # part 1's triangle (0, 0, 0), (1, 0, 0), (0, 0, 1) of the game: in the x / z plane, drawn towards +y
        self.assertEqual(normals[6], [0.0, 0.0, 1.0])
        apply_mesh_normals('CONE.FCE', block, data, normals)
        self.assertEqual(data['normals'][0], {'x': 0.0, 'y': 0.0, 'z': -1.0})
        self.assertEqual(data['normals'][6], {'x': 0.0, 'y': 1.0, 'z': 0.0})


def build_fce4_data():
    """Minimal FCE4 model: body (":HB") is a quad (2 triangles) with damaged position, front left wheel (":HLFW") is
    a triangle, one light dummy"""
    from resources.eac.geometries.nfs4 import Fce4Geometry

    block = Fce4Geometry()
    data = block.new_data()
    data['version'] = 0x00101014
    data['num_parts'] = 2
    data['part_names'][0] = ':HB'
    data['part_names'][1] = ':HLFW'
    data['part_positions'][1] = {'x': 1.0, 'y': 2.0, 'z': 3.0}
    data['part_first_vertex'][:2] = [0, 4]
    data['part_num_vertices'][:2] = [4, 3]
    data['part_first_triangle'][:2] = [0, 2]
    data['part_num_triangles'][:2] = [2, 1]
    data['num_dummies'] = 1
    data['dummy_names'][0] = 'HWYN5'
    data['num_colors'] = 1
    data['primary_colors'][0] = {'hue': 0, 'saturation': 255, 'brightness': 255, 'transparency': 0}
    data['num_arts'] = 1
    vertices = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 0), (1, 0, 0), (0, 0, 1)]
    data['vertices'] = [{'x': x, 'y': y, 'z': z} for x, y, z in vertices]
    data['normals'] = [{'x': 0.0, 'y': 1.0, 'z': 0.0} for _ in vertices]
    data['undamaged_vertices'] = [dict(v) for v in data['vertices']]
    data['undamaged_normals'] = [dict(v) for v in data['normals']]
    data['damaged_vertices'] = [dict(v) for v in data['vertices']]
    data['damaged_vertices'][2] = {'x': 0.75, 'y': 0.75, 'z': -0.5}
    data['damaged_normals'] = [dict(v) for v in data['normals']]
    data['triangles'] = []
    for vertex_indices in [[0, 1, 2], [0, 2, 3], [0, 1, 2]]:
        triangle = block.field_blocks_map['triangles'].child.new_data()
        triangle['vertex_indices'] = vertex_indices
        triangle['unk0'] = [0xFF00FF00, 0xFF00FF00, 0xFF00FF00]
        triangle['u'] = [0.0, 0.5, 1.0]
        triangle['v'] = [0.25, 0.5, 0.75]
        data['triangles'].append(triangle)
    data['triangles'][0]['flags']['window'] = True
    data['triangles'][0]['flags']['broken_window'] = True
    data['reserve1'] = bytes(32 * len(vertices))
    data['reserve2'] = bytes(12 * len(vertices))
    data['reserve3'] = bytes(12 * len(vertices))
    data['reserve4'] = bytes(4 * len(vertices))
    data['animation_flags'] = [0, 0, 0, 0, 4, 4, 4]
    data['reserve5'] = bytes(4 * len(vertices))
    data['reserve6'] = bytes(12 * 3)
    return block, data


class TestFce4Geometry(unittest.TestCase):
    def test_round_trip(self):
        block, data = build_fce4_data()
        packed = block.pack(data)
        self.assertEqual(len(packed), 0x2038 + 7 * (12 * 8 + 32 + 4 * 3) + 3 * (56 + 12))
        self.assertEqual(packed[:4], b'\x14\x10\x10\x00')
        read = block.unpack_from_bytes(packed)
        self.assertEqual(read['num_vertices'], 7)
        self.assertEqual(read['num_triangles'], 3)
        self.assertEqual(read['triangles_offset'], 7 * 24)
        self.assertEqual(read['damaged_vertices_offset'], 7 * (24 + 32 + 24 + 24) + 3 * 56)
        self.assertEqual(read['reserve6_offset'], 7 * (12 * 8 + 32 + 4 * 3) + 3 * 56)
        self.assertEqual(read['part_names'][1], ':HLFW')
        self.assertEqual(read['dummy_names'][0], 'HWYN5')
        self.assertEqual(read['primary_colors'][0], {'hue': 0, 'saturation': 255, 'brightness': 255, 'transparency': 0})
        self.assertEqual(read['damaged_vertices'][2], {'x': 0.75, 'y': 0.75, 'z': -0.5})
        self.assertEqual(read['animation_flags'], [0, 0, 0, 0, 4, 4, 4])
        self.assertTrue(read['triangles'][0]['flags']['broken_window'])
        self.assertEqual(block.pack(read), packed)

    def test_fce4m_has_longer_reserve6(self):
        block, data = build_fce4_data()
        data['version'] = 0x00101015
        data['reserve6'] = bytes(12 * 3 + 7)
        packed = block.pack(data)
        read = block.unpack_from_bytes(packed)
        self.assertEqual(len(read['reserve6']), 12 * 3 + 7)
        self.assertEqual(block.pack(read), packed)


class TestFce4SpatialEdits(unittest.TestCase):
    def test_handles_are_the_exported_mesh(self):
        block, data = build_fce4_data()
        vertices = block.spatial_handles(data, 'vertex')
        self.assertEqual(vertices[6]['position'], [1.0, 4.0, 2.0])
        self.assertEqual(vertices[6]['label'], 'Vertex 2 of part 1 (:HLFW)')
        self.assertEqual([v['part'] for v in vertices], ['0'] * 4 + ['1'] * 3)
        polygons = block.spatial_handles(data, 'polygon')
        self.assertEqual([p['vertices'] for p in polygons], [['0', '1', '2'], ['0', '2', '3'], ['4', '5', '6']])
        self.assertTrue(all(kind['normals'] for kind in block.schema['spatial_edit'] if kind['kind'] != 'dummy'))

    def test_dummies_move(self):
        from library.spatial_edit import apply_spatial_moves

        block, data = build_fce4_data()
        self.assertEqual([h['label'] for h in block.spatial_handles(data, 'dummy')], ['Dummy 0 (HWYN5)'])
        changes, _ = apply_spatial_moves('car.fce', block, data, 'dummy', [{'id': '0', 'position': [1, 2, 3]}])
        self.assertEqual([c['id'] for c in changes], ['car.fce__dummy_positions/0'])
        self.assertEqual(data['dummy_positions'][0], {'x': 1.0, 'y': 3.0, 'z': 2.0})

    def test_vertex_moves_take_the_copies_along(self):
        from library.spatial_edit import apply_spatial_moves

        block, data = build_fce4_data()
        # vertex 2 has a damaged position (0.75, 0.75, -0.5), vertex 1 none
        moves = [
            {'id': '1', 'position': [1.5, 0.0, 0.0], 'rotation': None},
            {'id': '2', 'position': [1.0, 0.0, 1.25], 'rotation': None},
        ]
        changes, _ = apply_spatial_moves('car.fce', block, data, 'vertex', moves)
        self.assertEqual(
            sorted(c['id'] for c in changes),
            [
                f'car.fce__{table}/{i}'
                for table in ('damaged_vertices', 'undamaged_vertices', 'vertices')
                for i in (1, 2)
            ],
        )
        self.assertEqual(data['vertices'][1], {'x': 1.5, 'y': 0.0, 'z': 0.0})
        self.assertEqual(data['undamaged_vertices'][1], data['vertices'][1])
        self.assertEqual(data['damaged_vertices'][1], data['vertices'][1])
        # the dent moves with the vertex
        self.assertEqual(data['undamaged_vertices'][2], {'x': 1.0, 'y': 1.25, 'z': 0.0})
        self.assertEqual(data['damaged_vertices'][2], {'x': 0.75, 'y': 1.0, 'z': -0.5})

    def test_normals_take_the_run_time_copy_along(self):
        from library.spatial_edit import apply_mesh_normals

        block, data = build_fce4_data()
        data['damaged_normals'][1] = {'x': 1.0, 'y': 0.0, 'z': 0.0}
        changes, _ = apply_mesh_normals('car.fce', block, data, {1: [0, 2, 0], 3: [0, 0, 1]})
        # normal 3 is (0, 1, 0) already
        self.assertEqual([c['id'] for c in changes], ['car.fce__normals/1', 'car.fce__undamaged_normals/1'])
        self.assertEqual(data['undamaged_normals'][1], {'x': 0.0, 'y': 0.0, 'z': 1.0})
        self.assertEqual(data['damaged_normals'][1], {'x': 1.0, 'y': 0.0, 'z': 0.0})


def build_eagl_model(index_padding=0xFFFF, car=False, states=None, scroll=None):
    """Minimal NFS6 EAGL model (MIPS ELF relocatable object): one render method with "ShadowTexture" shader (shadow
    map "0007", base texture "0042"), a quad of 4 vertices (FVF XYZ | DIFFUSE | TEX2) drawn as a triangle strip of 5
    indices, padded to 6 in the draw command. With `car`, it is a car model like car.o: "EASVehiclePaint" shader with
    texture "skin", vertex buffer declared by command 0x4B with FVF XYZB1 | NORMAL | DIFFUSE | TEX1, and model "car"
    with geometry names table. With `states` (names), the model has these states and a draw list of a group per
    state, the render method in the last one's; with `scroll` (x, y), the shader is "ScrollTexture" with its scroll
    parameter before "gTimeFactor" """
    import struct

    data = bytearray()
    relocations = []  # (offset in .data, symbol name, None for .data section symbol)
    symbols = []  # (name, value in .data or None for undefined)

    def align(n):
        while len(data) % n:
            data.append(0)

    # vertex buffer: position, [blend weight], diffuse BGRA, uv0 (base texture), [uv1 (shadow map)]
    vb = len(data)
    for x, z, u, v in [(0, 0, 0, 0), (1, 0, 2, 0), (0, 1, 0, 2), (1, 1, 2, 2)]:
        if car:
            data += (
                struct.pack('<4f', x, 5.0, z, 0)
                + struct.pack('<3f', 0, 0.6, 0.8)
                + bytes([0x30, 0x20, 0x10, 0xFF])
                + struct.pack('<2f', u, v)
            )
        else:
            data += struct.pack('<3f', x, 5.0, z) + bytes([0x30, 0x20, 0x10, 0xFF]) + struct.pack('<4f', u, v, 0.5, 0.5)
    ib = len(data)
    data += struct.pack('<6H', 0, 0, 1, 2, 3, index_padding)
    align(4)
    tars = {}
    for name in ['skin'] if car else ['0007', '0042']:
        tars[name] = len(data)
        symbols.append((f'__EAGL::TAR:::tar_{name}_1', len(data)))
        data += struct.pack('<I', 0) + name.encode() + bytes(40)
    geometry_name = len(data)
    data += b'ALPHA_OPAQUE_HOODShape\0'
    align(4)
    geoprim = len(data)
    symbols.append(('__geoprimdatabuffer_0_1', geoprim))
    data += struct.pack('<I', 0)
    commands = len(data)
    if car:
        data += struct.pack('<I', 0x4B << 16 | 12) + struct.pack(
            '<11I', 0, 40, 0x156, 0xFFFFFFFF, 0xFFFFFFFF, vb, 4, 0xFFFFFFFC, 0, 0, 0
        )
    else:
        data += struct.pack('<I', 0x04 << 16 | 12) + struct.pack(
            '<11I', 0, 32, 0x242, 0xFFFFFFFF, 0xFFFFFFFF, vb, 4, 0, 0, 0, 0
        )
    relocations.append((commands + 4 * 6, None))
    draw = len(data)
    data += struct.pack('<I', 0x07 << 16 | 6) + struct.pack('<5I', 2, 0xFFFFFFFF, 0xFFFFFFFF, ib, 6)
    relocations.append((draw + 4 * 4, None))
    data += struct.pack('<I', 0x11 << 16 | 1)
    scroll_vector = len(data)
    if scroll:
        data += struct.pack('<4f', *scroll, 0, 0)
    rm = len(data)
    model_name = 'car' if car else 'test'
    shader = (
        'EASVehiclePaint__EAGLMicroCode'
        if car
        else 'ScrollTexture__EAGLMicroCode'
        if scroll
        else 'ShadowTexture__EAGLMicroCode'
    )
    symbols.append((f'__RenderMethod:::__GPRenderMethod_{model_name}_0', rm))
    data += struct.pack('<12I', commands, 0, 0, 0, 0, 0, 0, 0, 0, geoprim, 0, 0xABCDEFEA)
    relocations.append((rm, None))
    relocations.append((rm + 4 * 9, None))
    relocations.append((rm + 8, shader))
    if scroll:
        # the scroll vector (c17) and the time (c18)
        relocations.append((len(data) + 4, None))
        data += struct.pack('<2I', 1, scroll_vector)
        relocations.append((len(data) + 4, '__COORD4:::gTimeFactor'))
        data += struct.pack('<2I', 1, 0)
        symbols.append(('__COORD4:::gTimeFactor', None))
    # (count, pointer) parameters: textures, vertex buffer, index buffer with the real index count
    for count, pointer in [(1, x) for x in tars.values()] + [(4, vb), (5, ib)]:
        relocations.append((len(data) + 4, None))
        data += struct.pack('<2I', count, pointer)
    names_table = len(data)
    data += struct.pack('<I', geometry_name)
    relocations.append((names_table, None))
    state_names = len(data)
    for i, name in enumerate(states or []):
        relocations.append((state_names + 4 * i, None))
        data += struct.pack('<I', 0)
    for i, name in enumerate(states or []):
        struct.pack_into('<I', data, state_names + 4 * i, len(data))
        data += name.encode() + b'\0'
    align(4)
    # the draw list: the list's own group, then a group per state, the render method in the last one
    draw_list = len(data)
    if states:
        groups = [struct.pack('<3I', 0xA0000001, 0, 0) for _ in states[:-1]]
        data += struct.pack('<3I', 0xA0000000, 0, 3 * len(states) + 2) + b''.join(groups)
        data += struct.pack('<3I', 0xA0000001, 0, 2) + struct.pack('<2I', 0xA000FFFF, rm + 0x30)
        relocations.append((len(data) - 4, None))
        data += bytes(12)
    model = len(data)
    symbols.append((f'__Model:::{model_name}', model))
    data += bytes(0xD0 if states else 0xA4)
    if car:
        # amount of geometries and pointer to the table of their names
        struct.pack_into('<2I', data, model + 0x9C, 1, names_table)
        relocations.append((model + 0xA0, None))
    elif states:
        # the states' names and the draw list
        struct.pack_into('<2I', data, model + 0x9C, len(states), state_names)
        relocations.append((model + 0xA0, None))
        struct.pack_into('<I', data, model + 0xCC, draw_list)
        relocations.append((model + 0xCC, None))
    symbols.append((shader, None))
    return _eagl_elf(bytes(data), symbols, relocations)


def _eagl_elf(data: bytes, symbols, relocations) -> bytes:
    """An EAGL model file (MIPS ELF relocatable object) of a ".data" section: `symbols` (name, value in .data or None
    for undefined), `relocations` (offset in .data, symbol name, None for the .data section symbol)"""
    import struct

    symbol_indices = {name: i + 2 for i, (name, _) in enumerate(symbols)}

    # string tables, symbol table (index 0 is null, index 1 is .data section symbol)
    shstrtab = b'\0.data\0.shstrtab\0.strtab\0.symtab\0.rel.data\0'
    strtab = b'\0'
    symtab = bytes(16) + struct.pack('<IIIBBH', 0, 0, 0, 3, 0, 1)
    for name, value in symbols:
        name_offset = len(strtab)
        strtab += name.encode() + b'\0'
        symtab += struct.pack(
            '<IIIBBH', name_offset, value or 0, 4 if value is not None else 0, 0x11, 0, 1 if value is not None else 0
        )
    reldata = b''.join(
        struct.pack('<II', offset, (symbol_indices[name] if name else 1) << 8 | 2) for offset, name in relocations
    )

    body = bytearray(bytes(12))  # .data is aligned to 16 bytes, header is 52 bytes long
    sections = []
    for name_offset, section_type, content, link, info, entry_size in [
        (1, 1, data, 0, 0, 0),
        (7, 3, shstrtab, 0, 0, 0),
        (17, 3, strtab, 0, 0, 0),
        (25, 2, symtab, 3, 2, 16),
        (33, 9, reldata, 4, 1, 8),
    ]:
        sections.append((name_offset, section_type, 52 + len(body), len(content), link, info, entry_size))
        body += content
        while len(body) % 4:
            body.append(0)
    header = (
        b'\x7fELF\x01\x01\x01\x00'
        + bytes(8)
        + struct.pack('<HHIIIIIHHHHHH', 1, 8, 1, 0, 0, 52 + len(body), 0, 52, 0, 0, 40, len(sections) + 1, 2)
    )
    section_headers = bytes(40) + b''.join(
        struct.pack('<10I', n, t, 0, 0, off, size, link, info, 4, es) for (n, t, off, size, link, info, es) in sections
    )
    return header + bytes(body) + section_headers


def build_eagl_skeleton(bones) -> bytes:
    """An NFS6 car skeleton.o: `bones` (name, parent, local translation, model space position) without rotations, the
    skeleton "__Skeleton:::Root" after the bone name symbols' 16 bytes each"""
    import struct

    data = bytearray(16 * len(bones))
    skeleton = len(data)
    data += struct.pack('<4I', 0, 0, len(bones), 0)
    for i, (_, parent, local, position) in enumerate(bones):
        inverse_bind = (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *[-x for x in position], 1)
        data += struct.pack('<3fi', 1, 1, 1, parent) + struct.pack('<4f', 0, 0, 0, 1)
        data += struct.pack('<3fI', *local, i) + struct.pack('<16f', *inverse_bind)
    symbols = [(f'__Bone:::Root.{name}', 16 * i) for i, (name, *_) in enumerate(bones)]
    return _eagl_elf(bytes(data), symbols + [('__Skeleton:::Root', skeleton)], [])


class TestEaglModel(unittest.TestCase):
    def test_eagl_model_should_remain_the_same(self):
        from resources.eac.geometries.nfs6 import EaglModel

        model = build_eagl_model()
        block = EaglModel()
        data = block.unpack_from_bytes(model)
        self.assertEqual(data['machine'], 8)
        self.assertEqual(len(data['section_headers']), 6)
        self.assertEqual(block.pack(data), model)

    def test_eagl_meshes_should_be_read(self):
        from resources.eac.geometries.nfs6 import EaglModel, read_eagl_meshes, eagl_model_name

        data = EaglModel().unpack_from_bytes(build_eagl_model())
        self.assertEqual(eagl_model_name(data), 'test')
        meshes = read_eagl_meshes(data)
        self.assertEqual(len(meshes), 1)
        mesh = meshes[0]
        self.assertEqual(mesh.shader, 'ShadowTexture')
        self.assertListEqual(mesh.textures, ['0007', '0042'])
        # the first texture of shadow shaders is a shadow map, the base texture uses the first UV set
        self.assertEqual(mesh.main_texture, '0042')
        self.assertListEqual(mesh.main_uvs, [(0, 0), (2, 0), (0, 2), (2, 2)])
        self.assertListEqual(mesh.vertices, [(0, 5, 0), (1, 5, 0), (0, 5, 1), (1, 5, 1)])
        self.assertListEqual(mesh.colors, [0x102030FF] * 4)
        self.assertListEqual(mesh.normals, [])
        # strip 0 0 1 2 3: degenerate triangle skipped, odd triangles flipped; padding index not drawn even if valid
        self.assertListEqual(mesh.triangles, [(1, 0, 2), (1, 2, 3)])
        self.assertListEqual(
            read_eagl_meshes(EaglModel().unpack_from_bytes(build_eagl_model(index_padding=0)))[0].triangles,
            [(1, 0, 2), (1, 2, 3)],
        )

    def test_eagl_meshes_should_have_their_state_group_and_scroll(self):
        from resources.eac.geometries.nfs6 import EaglModel, read_eagl_meshes

        mesh = read_eagl_meshes(EaglModel().unpack_from_bytes(build_eagl_model(states=['opaque', 'alpha2'])))[0]
        # the draw list's k-th group header is the (k - 1)-th state's
        self.assertEqual((mesh.group, mesh.draw_order, mesh.scroll), ('alpha2', 0, None))
        mesh = read_eagl_meshes(EaglModel().unpack_from_bytes(build_eagl_model(scroll=(0.0, -0.75))))[0]
        self.assertEqual(
            (mesh.shader, mesh.group, mesh.draw_order, mesh.scroll), ('ScrollTexture', None, None, (0, -0.75))
        )

    def test_nfs6_track_meshes_should_be_written_with_every_texture(self):
        import json
        import tempfile
        from resources.eac.geometries.nfs6 import EaglModel, read_eagl_meshes
        from serializers.misc.nfs6_track import write_nfs6_meshes

        meshes = read_eagl_meshes(EaglModel().unpack_from_bytes(build_eagl_model(states=['opaque'])))
        with tempfile.TemporaryDirectory() as folder:
            files = write_nfs6_meshes(folder, 'chunk', meshes, {'0007': 't0007'}, {'compartment': 3}, 'comp03_')
            self.assertEqual([os.path.basename(f) for f in files], ['chunk.bin', 'chunk.json'])
            with open(files[1]) as f:
                info = json.load(f)
            with open(files[0], 'rb') as f:
                buffer = f.read()
        self.assertEqual((info['format_version'], info['compartment']), (1, 3))
        # the game's (x, y up, z) as (x, -z, y)
        self.assertEqual(info['box'], [0, -1, 5, 1, 0, 5])
        part = info['parts'][0]
        self.assertEqual(
            {k: part[k] for k in ('name', 'shader', 'group', 'order', 'vertices', 'textures')},
            {
                'name': 'comp03_0',
                'shader': 'ShadowTexture',
                'group': 'opaque',
                'order': 0,
                'vertices': 4,
                # every texture of the render method, null for one not exported
                'textures': ['t0007', None],
            },
        )

        def floats(name):
            offset, size = part['buffers'][name]
            return list(struct.unpack_from(f'<{4 * size}f', buffer, offset))

        self.assertEqual(floats('position')[3:6], [1, 0, 5])
        # texture i reads the coordinate set n - 1 - i, V from the bottom: the shadow map the second set (0.5, 0.5)
        self.assertEqual(floats('uv0')[:2], [0.5, 0.5])
        self.assertEqual(floats('uv1')[2:4], [2, 1])
        offset, _ = part['buffers']['color']
        self.assertEqual(list(buffer[offset : offset + 4]), [0x10, 0x20, 0x30, 0xFF])
        offset, count = part['indices']
        # the triangles (1, 0, 2), (1, 2, 3) in the export's corner order
        self.assertEqual(struct.unpack_from(f'<{count}I', buffer, offset), (2, 0, 1, 3, 2, 1))

    def test_a_track_compartment_should_be_exported_with_the_textures_of_its_location_s_persist_viv(self):
        import tempfile

        from library import require_file
        from serializers import get_serializer
        from serializers.base import ResourceSerializer

        # Mediterranean's comp11.o next to its location's "persist.viv", which holds "track.fsh" (only the six textures
        # comp11.o draws: the game's archive is 3.7 MB)
        name, block, data = require_file('test/samples/nfs6_tracks/Medit/comp11.o')
        settings = dict(ResourceSerializer.settings)
        try:
            serializer = get_serializer(block, data)
            serializer.patch_settings(
                {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
            )
            with tempfile.TemporaryDirectory() as folder:
                serializer.serialize(data, folder, id=name, block=block)
                with open(os.path.join(folder, 'material.mtl')) as f:
                    textures = sorted(re.findall(r'map_Kd (\S+)', f.read()))
                texture_folder = os.path.join(folder, 'textures')
                written = sorted(os.listdir(texture_folder)) if os.path.isdir(texture_folder) else []
        finally:
            ResourceSerializer.settings.clear()
            ResourceSerializer.settings.update(settings)
        names = [f'{x}.png' for x in ('0019', '0079', '0128', '0129', '0130', '0131')]
        self.assertEqual(textures, [f'textures/{x}' for x in names])
        self.assertEqual(written, names)

    def test_nfs6_node_fog_should_take_the_game_s_defaults(self):
        from serializers.misc.nfs6_track import nfs6_compartment_fogs, nfs6_node_fog

        drvpath = {
            'nodes': [{'compartmentId': 4}, {'compartmentId': 2}, {'compartmentId': 4}],
            'effects': [
                {'section': 'effects1', 'SunFogDensity': 0.32, 'SunFogColorR': 104},
                {'section': 'Effects2', 'SunFogDensity': 0.5},
            ],
        }
        self.assertEqual(nfs6_node_fog(drvpath, 1), {'density': 0.32, 'sky_density': 0.004, 'color': [104, 131, 123]})
        self.assertEqual(nfs6_node_fog(drvpath, 0), {'density': 0.07, 'sky_density': 0.004, 'color': [133, 131, 123]})
        # a compartment's fog is its first node's
        self.assertEqual({k: v['density'] for k, v in nfs6_compartment_fogs(drvpath).items()}, {4: 0.07, 2: 0.32})

    def test_eagl_car_meshes_should_be_read(self):
        from resources.eac.geometries.nfs6 import EaglModel, read_eagl_meshes

        model = build_eagl_model(car=True)
        block = EaglModel()
        data = block.unpack_from_bytes(model)
        self.assertEqual(block.pack(data), model)
        meshes = read_eagl_meshes(data)
        self.assertEqual(len(meshes), 1)
        mesh = meshes[0]
        self.assertEqual(mesh.shader, 'EASVehiclePaint')
        self.assertEqual(mesh.geometry_name, 'ALPHA_OPAQUE_HOODShape')
        self.assertEqual(mesh.main_texture, 'skin')
        # blend weight after position is skipped
        self.assertListEqual(mesh.vertices, [(0, 5, 0), (1, 5, 0), (0, 5, 1), (1, 5, 1)])
        self.assertEqual(len(mesh.normals), 4)
        for normal in mesh.normals:
            self.assertListEqual([round(c, 6) for c in normal], [0, 0.6, 0.8])
        self.assertListEqual(mesh.colors, [0x102030FF] * 4)
        self.assertListEqual(mesh.main_uvs, [(0, 0), (2, 0), (0, 2), (2, 2)])
        self.assertListEqual(mesh.triangles, [(1, 0, 2), (1, 2, 3)])

    def test_eagl_trailing_zeros_should_remain_the_same(self):
        from resources.eac.geometries.nfs6 import EaglModel

        # car skeleton.o has an empty section header slot after the table
        model = build_eagl_model() + bytes(40)
        block = EaglModel()
        data = block.unpack_from_bytes(model)
        self.assertEqual(data['trailing_bytes'], bytes(40))
        self.assertEqual(block.pack(data), model)


NFS6_ACTOR_SAMPLE = 'test/samples/nfs6_actors/actors/Camera/Model1/model.o'


class TestEaglSpatialEdits(unittest.TestCase):
    """The camera actor: one mesh of 184 vertex records at 64 places, a record per flat face of its hard edges"""

    def setUp(self):
        from resources.eac.geometries.nfs6 import EaglModel

        # a copy of its own: the edits change it
        with open(NFS6_ACTOR_SAMPLE, 'rb') as f:
            self.raw = f.read()
        self.block = EaglModel()
        self.data = self.block.unpack_from_bytes(self.raw)

    def _mesh(self):
        from resources.eac.geometries.nfs6 import read_eagl_meshes

        return read_eagl_meshes(self.data)[0]

    def test_vertices_are_places_of_a_mesh(self):
        mesh = self._mesh()
        handles = self.block.spatial_handles(self.data, 'vertex')
        self.assertEqual(len(mesh.vertices), 184)
        self.assertEqual(len(handles), 64)
        self.assertEqual({h['part'] for h in handles}, {'0'})
        # the export's axes: x, -z, y (`eagl_to_export`)
        self.assertEqual(
            sorted(tuple(h['position']) for h in handles), sorted({(x, -z, y) for x, y, z in mesh.vertices})
        )
        self.assertEqual(handles[0]['label'], 'Vertex 0 of mesh 0 (CameraMeshShape), 2 records')

    def test_split_normals_are_those_of_the_records(self):
        mesh = self._mesh()
        from resources.eac.geometries.nfs6 import eagl_from_export, eagl_to_export

        for handle in self.block.spatial_handles(self.data, 'vertex'):
            place = eagl_from_export(handle['position'])
            records = {tuple(eagl_to_export(n)) for (p, n) in zip(mesh.vertices, mesh.normals) if p == place}
            normals = handle.get('normals') or [handle['normal']]
            self.assertEqual(handle['normal'], normals[0])
            self.assertEqual(sorted(tuple(n) for n in normals), sorted(records))

    def test_move_writes_every_record(self):
        from library.changes_service import BytesEdits
        from library.spatial_edit import apply_spatial_moves
        from resources.eac.geometries.nfs6 import EaglModel, eagl_from_export, read_eagl_meshes

        old = self.block.spatial_handle(self.data, 'vertex', '0')
        x, y, z = old['position']
        records = [i for i, p in enumerate(self._mesh().vertices) if p == eagl_from_export(old['position'])]
        self.assertEqual(len(records), 2)
        changes, handles = apply_spatial_moves(
            'actor', self.block, self.data, 'vertex', [{'id': '0', 'position': [x + 1, y, z + 0.5], 'rotation': None}]
        )
        self.assertEqual([c['op'] for c in changes], ['binary_delta'] * 2)
        self.assertEqual({c['id'] for c in changes}, {'actor__sections_data'})
        # read back as stored: 32-bit floats
        stored = struct.unpack('<3f', struct.pack('<3f', x + 1, y, z + 0.5))
        self.assertEqual(handles[0]['position'], list(stored))
        # written to the file, nothing else changed
        moved = read_eagl_meshes(EaglModel().unpack_from_bytes(self.block.pack(self.data)))[0]
        for i, (position, before) in enumerate(zip(moved.vertices, self._mesh_before().vertices)):
            self.assertEqual(position, eagl_from_export(stored) if i in records else before)
        self.assertIs(type(self.data['sections_data']), bytes)
        # undone
        with BytesEdits() as edits:
            for change in reversed(changes):
                edits.replace(self.data, 'sections_data', change['index'], change['newPart'], change['oldPart'])
        self.assertEqual(self.block.pack(self.data), self.raw)

    def _mesh_before(self):
        from resources.eac.geometries.nfs6 import EaglModel, read_eagl_meshes

        return read_eagl_meshes(EaglModel().unpack_from_bytes(self.raw))[0]

    def test_auto_normals_keep_the_hard_edges(self):
        from library.spatial_edit import apply_mesh_normals

        handles = self.block.spatial_handles(self.data, 'vertex')
        auto = self.block.mesh_auto_normals(self.data)
        self.assertEqual(len(auto), 64)
        for handle in handles:
            normals = handle.get('normals') or [handle['normal']]
            for stored, computed in zip(normals, auto[int(handle['id'])]):
                self.assertAlmostEqual(sum(a * b for a, b in zip(stored, computed)), 1, places=4)
        # a normal of one group of records, the others kept
        index = next(int(h['id']) for h in handles if h.get('normals'))
        before = handles[index]['normals']
        changes, read_back = apply_mesh_normals(
            'actor', self.block, self.data, {index: [[0, 0, 2]] + [None] * (len(before) - 1)}
        )
        self.assertEqual(read_back[0]['normals'], [[0, 0, 1]] + before[1:])
        self.assertEqual(len(changes), 1)

    def test_triangles_with_their_texture_coordinates(self):
        mesh = self._mesh()
        polygons = self.block.spatial_handles(self.data, 'polygon')
        self.assertEqual(len(polygons), len(mesh.triangles))
        polygon = polygons[0]
        self.assertEqual(polygon['label'], 'Triangle 0 of mesh 0 (CameraMeshShape)')
        self.assertEqual(
            polygon['properties'],
            {
                'mesh': 0,
                'render_method': '__GPRenderMethod_temp3_0',
                'geometry': 'CameraMeshShape',
                'shader': 'EASTexture_Skin',
                'texture': '0000',
                'texture_file': '0000',
            },
        )
        # the corners in the export's order: the stored one reversed (`eagl_export_triangle`)
        self.assertEqual(
            [(uv['u'], uv['v']) for uv in polygon['uvs']], [mesh.main_uvs[r] for r in mesh.triangles[0][::-1]]
        )
        for uv in polygon['uvs']:
            self.assertEqual(struct.unpack_from('<2f', self.data['sections_data'], uv['offset']), (uv['u'], uv['v']))

    def test_car_model_axes(self):
        from library.spatial_edit import apply_spatial_moves
        from resources.eac.geometries.nfs6 import EaglModel

        block = EaglModel()
        data = block.unpack_from_bytes(build_eagl_model(car=True))
        handles = block.spatial_handles(data, 'vertex')
        # game (x, y, z) -> (x, -z, y), the winding reversed as the export's
        self.assertEqual([h['position'] for h in handles], [[0, 0, 5], [1, 0, 5], [0, -1, 5], [1, -1, 5]])
        self.assertEqual(
            [p['vertices'] for p in block.spatial_handles(data, 'polygon')], [['2', '0', '1'], ['3', '2', '1']]
        )
        self.assertEqual(handles[0]['normal'], [0, -0.800000011920929, 0.6000000238418579])
        changes, _ = apply_spatial_moves(
            'car', block, data, 'vertex', [{'id': '3', 'position': [1, -2, 6], 'rotation': None}]
        )
        self.assertEqual(struct.unpack('<3f', bytes(changes[0]['newPart'])), (1, 6, 2))


class TestEaglSkeleton(unittest.TestCase):
    def test_bone_positions(self):
        import struct

        from resources.eac.geometries.nfs6 import read_eagl_skeleton

        def bone(parent, index, inverse_translation, rotation=(1, 0, 0, 0, 1, 0, 0, 0, 1)):
            r = rotation
            matrix = (r[0], r[1], r[2], 0, r[3], r[4], r[5], 0, r[6], r[7], r[8], 0, *inverse_translation, 1)
            return (
                struct.pack('<3fi', 1, 1, 1, parent)
                + struct.pack('<4f', 0, 0, 0, 1)
                + struct.pack('<3fI', 0, 0, 0, index)
                + struct.pack('<16f', *matrix)
            )

        # skeleton is read from a fake ".data" section with bone symbols: "__Skeleton:::" at 32, two bones
        from resources.eac.geometries import nfs6

        skeleton_data = (
            bytes(32)
            + struct.pack('<4I', 0, 0, 2, 0)
            + bone(-1, 0, (0, 0, 0))
            + bone(0, 1, (-0.5, 0.25, -2), rotation=(0, 1, 0, -1, 0, 0, 0, 0, 1))
        )

        class FakeElf:
            data_index = 1
            symbols = [
                ('__Bone:::Root.Root', 0, 1),
                ('__Bone:::Root.LIGHT_TAIL_LEFT1', 16, 1),
                ('__Skeleton:::Root', 32, 1),
            ]

            def u32(self, offset):
                return struct.unpack_from('<I', skeleton_data, offset)[0]

        FakeElf.data = skeleton_data
        original = nfs6._EaglElf
        nfs6._EaglElf = lambda _: FakeElf()
        try:
            bones = read_eagl_skeleton({})
        finally:
            nfs6._EaglElf = original
        self.assertEqual([(b.name, b.parent) for b in bones], [('Root', -1), ('LIGHT_TAIL_LEFT1', 0)])
        self.assertEqual(bones[0].position, (0, 0, 0))
        # bone origin p: p * R + t = 0
        p = bones[1].position
        r = (0, 1, 0, -1, 0, 0, 0, 0, 1)
        t = (-0.5, 0.25, -2)
        for k in range(3):
            self.assertAlmostEqual(sum(p[j] * r[3 * j + k] for j in range(3)) + t[k], 0)


class TestEaglSkeletonDummies(unittest.TestCase):
    BONES = [
        ('Root', -1, (0, 0, 0), (0, 0, 0)),
        ('joint3', 0, (0, 0.5, 0), (0, 0.5, 0)),
        ('copjoint', 1, (0, 0.1, 0.2), (0, 0.6, 0.2)),
        ('LIGHT_COP_R', 2, (0.3, 0.1, 0), (0.3, 0.7, 0.2)),
        ('DAMAGE01', 1, (0, 0, 1), (0, 0.5, 1)),
    ]

    def _assert_close(self, got, wanted):
        for a, b in zip(got, wanted):
            self.assertAlmostEqual(a, b, places=5)

    def test_bones_are_dummies_moving_the_bones_under_them(self):
        import struct

        from library.spatial_edit import apply_spatial_moves
        from resources.eac.geometries.nfs6 import EaglModel, read_eagl_skeleton

        block = EaglModel()
        data = block.unpack_from_bytes(build_eagl_skeleton(self.BONES))
        self.assertEqual([k['kind'] for k in block.schema['spatial_edit']], ['vertex', 'polygon', 'dummy'])
        handles = block.spatial_handles(data, 'dummy')
        # by name, the export's dummies (no root, joints, damage anchors), in the car's export axes (x, -z, y)
        self.assertEqual([h['id'] for h in handles], ['copjoint', 'LIGHT_COP_R'])
        self._assert_close(handles[0]['position'], [0, -0.2, 0.6])
        self.assertNotIn('data_path', handles[0])
        changes, moved = apply_spatial_moves(
            'skeleton.o', block, data, 'dummy', [{'id': 'copjoint', 'position': [0.1, -0.4, 0.9], 'rotation': None}]
        )
        self.assertEqual({(c['id'], c['op']) for c in changes}, {('skeleton.o__sections_data', 'binary_delta')})
        self._assert_close(moved[0]['position'], [0.1, -0.4, 0.9])
        # the light under it moves along (game axes: x, y up, z backwards)
        bones = {b.name: b.position for b in read_eagl_skeleton(EaglModel().unpack_from_bytes(block.pack(data)))}
        self._assert_close(bones['copjoint'], [0.1, 0.9, 0.4])
        self._assert_close(bones['LIGHT_COP_R'], [0.4, 1.0, 0.4])
        self._assert_close(bones['DAMAGE01'], [0, 0.5, 1])
        # its local translation in its parent's axes too: ".data" from 12 of `sections_data`, the bone records after
        # the 5 bone name slots and the skeleton header
        offset = 12 + 16 * 5 + 16 + 0x70 * 2 + 0x20
        self._assert_close(struct.unpack_from('<3f', bytes(data['sections_data']), offset), [0.1, 0.4, 0.4])

    def test_a_car_model_takes_the_dummies_of_its_skeleton(self):
        import os
        import tempfile

        from library.utils.id import path_to_name
        from resources.eac.geometries.nfs6 import EaglModel

        block = EaglModel()
        self.assertEqual(block.dummy_handles(block.unpack_from_bytes(build_eagl_model(car=True))), [])
        with tempfile.TemporaryDirectory() as folder:
            for name, content in [
                ('car.o', build_eagl_model(car=True)),
                ('skeleton.o', build_eagl_skeleton(self.BONES)),
            ]:
                with open(os.path.join(folder, name), 'wb') as f:
                    f.write(content)
            car_id = path_to_name(os.path.join(folder, 'car.o'))
            self.assertEqual(
                block.spatial_edit_resource(car_id, 'dummy'), path_to_name(os.path.join(folder, 'skeleton.o'))
            )
            self.assertEqual(block.spatial_edit_resource(car_id, 'vertex'), car_id)


class _NamedBytesIO(BytesIO):
    """ORIP picks the vertex format by the file name (.CFM: 32:7 fixed point)"""

    def __init__(self, data: bytes, name: str):
        super().__init__(data)
        self.name = name


class TestOripGeometry(unittest.TestCase):
    @staticmethod
    def _orip_bytes(index: int) -> bytes:
        # TSUPRA.CFM is a wwww archive: item 0 the near ORIP, 2 the far one
        with open('test/samples/TSUPRA.CFM', 'rb') as f:
            cfm = f.read()
        offset = struct.unpack_from('<I', cfm, 8 + 4 * index)[0]
        return cfm[offset : offset + struct.unpack_from('<I', cfm, offset + 4)[0]]

    @staticmethod
    def _read(data: bytes):
        from library.context import ReadContext
        from resources.eac.geometries import OripGeometry

        block = OripGeometry()
        return block, block.unpack(ReadContext(_NamedBytesIO(data, 'TSUPRA.CFM')), read_bytes_amount=len(data))

    def test_header_morphs_and_partitions(self):
        _, data = self._read(self._orip_bytes(0))
        self.assertEqual(data['version'], 700)
        self.assertEqual(data['name'], '_SUPRA')
        self.assertEqual((data['num_vrtx'], data['num_shape_vrtx']), (118, 102))
        self.assertEqual((data['num_jld'], data['jld_ptr'], data['jld_runtime_ptr']), (0, 112, 0))
        self.assertEqual(data['morphs_ptr'], 0x744)
        self.assertEqual(
            data['morphs'],
            [
                {'name': 'left_tur', 'num_vertices': 8, 'vmap_offset': 468, 'first_delta': 102},
                {'name': 'right_tu', 'num_vertices': 8, 'vmap_offset': 476, 'first_delta': 110},
            ],
        )
        self.assertEqual(
            [(p['name'], p['unknown_0x0c'], p['polygons_start'], p['num_polygons']) for p in data['partitions']],
            [('NON-SORT', 0, 484, 0), ('inside', 1, 484, 10), ('surface', 0, 494, 51), ('outside', -1, 545, 4)],
        )
        self.assertEqual(data['materials'][0]['file_name'], 'topv')
        self.assertIn(b'frntires', [m['name'] for m in data['materials']])

    def test_writes_back_byte_exact(self):
        for index in (0, 2):
            original = self._orip_bytes(index)
            block, data = self._read(original)
            self.assertEqual(block.pack(data), original)

    def test_morph_table_overlapping_materials(self):
        # LDIABLO.CFM far model: morph and partition tables start 3 bytes before the end of the materials. Build it
        # from TSUPRA's far model (no morphs): drop the 3 bytes before the partitions, move the pointers after them
        original = self._orip_bytes(2)
        _, data = self._read(original)
        partitions_ptr = data['partitions_ptr']
        self.assertEqual(data['morphs_ptr'], partitions_ptr)
        patched = bytearray(original[: partitions_ptr - 3] + original[partitions_ptr:])
        for field_offset in (0x04, 0x18, 0x44, 0x4C, 0x50, 0x58, 0x60):
            value = struct.unpack_from('<I', patched, field_offset)[0]
            struct.pack_into('<I', patched, field_offset, value - 3)
        block, overlapped = self._read(bytes(patched))
        self.assertEqual(overlapped['partitions'], data['partitions'])
        self.assertEqual(overlapped['vmap'], data['vmap'])
        # written without the overlap, with consistent pointers
        rewritten = block.pack(overlapped)
        self.assertEqual(len(rewritten), len(patched) + 3)
        _, reread = self._read(rewritten)
        self.assertEqual(reread['partitions'], data['partitions'])
        self.assertEqual(reread['partitions_ptr'], partitions_ptr)
