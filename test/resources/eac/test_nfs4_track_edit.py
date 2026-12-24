import json
import math
import os
import shutil
import struct
import tempfile
import unittest
from collections import Counter
from unittest import mock

from api.endpoints.file_api import FileAPI
from library import require_file, require_resource
from library.changes_service import ChangesService
from library.loader import clear_file_cache
from library.spatial_edit import apply_spatial_moves
from library.utils.id import path_to_name
from resources.eac.maps.nfs4 import Nfs4LightSource, Nfs4SoundSource, parse_nfs4_track_glows
from resources.eac.maps.nfs4_spatial import NFS4_TRACK_SCALE, _road_cell, _road_vectors
from serializers import get_serializer
from serializers.maps import NFS4_TRACK_SOUNDS

SAMPLE = os.path.join(os.path.dirname(__file__), '..', '..', 'samples', 'GT1.FRD')
# its `Tr0.QFS`
SAMPLE_TEXTURES = os.path.join(os.path.dirname(__file__), '..', '..', 'golden_corpus', 'NFS4_GT10.QFS')


def _read_json(path):
    with open(path) as f:
        return json.load(f)


def _length(v):
    return math.sqrt(sum(v[c] ** 2 for c in 'xyz'))


class TestNfs4TrackEdits(unittest.TestCase):
    """The NFS4 track editor's spatial edits (resources/eac/maps/nfs4_spatial.py) and chunked export
    (`Nfs4FrdMapSerializer.serialize_chunks`) on the NFS4 sample GT1.FRD, as `Data/Tracks/GT1/Tr.frd` with a
    `spdFA.bin`, a `spdRA.bin` and a `Tr.ini` made for it"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        folder = os.path.join(self.temp_dir.name, 'Data', 'Tracks', 'GT1')
        os.makedirs(folder)
        self.track_path = os.path.join(folder, 'Tr.frd')
        shutil.copy(SAMPLE, self.track_path)
        self.name, self.block, self.data = require_file(self.track_path, lazy=False)
        # the AI line: ceil(n / 2) speeds, n lanes (lane 7), n offsets of 1.5 file units to the right
        n = len(self.data['vroad'])
        self.speeds_path = os.path.join(folder, 'spdFA.bin')
        with open(self.speeds_path, 'wb') as f:
            f.write(bytes([40] * ((n + 1) // 2)) + bytes([0x70] * n) + struct.pack(f'<{n}f', *([1.5] * n)))
        # the reversed race's: offsets of 2 file units to the left
        self.reverse_path = os.path.join(folder, 'spdRA.bin')
        with open(self.reverse_path, 'wb') as f:
            f.write(bytes([30] * ((n + 1) // 2)) + bytes([0x60] * n) + struct.pack(f'<{n}f', *([-2.0] * n)))
        # glow 0 of the GT1 lights: blue, blinking every second (bit 6 of the tick)
        with open(os.path.join(folder, 'Tr.ini'), 'w') as f:
            f.write('[light]\nAmbientRed=100\n\n[track glows]\nglow0=[128,10,20,250], 1, 6, 3, 2.50, (0, 0), T0\n')

    def tearDown(self):
        ChangesService.clear()
        for path in (self.track_path, self.speeds_path, self.reverse_path):
            clear_file_cache(path)
        self.temp_dir.cleanup()

    def move(self, kind, handle, delta=(0, 0, 0), rotation=None):
        position = [handle['position'][k] + delta[k] for k in range(3)]
        changes, handles = apply_spatial_moves(
            self.name, self.block, self.data, kind, [{'id': handle['id'], 'position': position, 'rotation': rotation}]
        )
        return {c['id'].split('__')[-1]: c['newValue'] for c in changes}, handles[0]

    def test_kinds_and_their_handles_by_block(self):
        kinds = [k['kind'] for k in self.block.schema['spatial_edit']]
        self.assertEqual(
            kinds,
            ['prop', 'terrain_vertex', 'terrain_polygon', 'road_point', 'light', 'sound', 'ai_line', 'ai_line_reverse'],
        )
        self.assertEqual({k['kind']: k.get('icon') for k in self.block.schema['spatial_edit']}['light'], 'lightbulb')
        slices = self.block.spatial_handles(self.data, 'road_point', [3])
        self.assertEqual([h['id'] for h in slices], [str(s) for s in range(24, 32)])
        # export space: [x, z, y] in metres
        ref = self.data['vroad'][24]['ref_point']
        self.assertEqual(slices[0]['position'], [ref['x'] * 1.3, ref['z'] * 1.3, ref['y'] * 1.3])
        vertices = self.block.spatial_handles(self.data, 'terrain_vertex', [3])
        header = self.data['blocks_headers'][3]
        self.assertEqual(len(vertices), header['num_vertices_high'])
        # the block objects' vertices drawn at every level of detail, the terrain's at the levels whose polygons use
        # them (nfs4.exe transforms the first `num_vertices_low` / `_med` / `_high` for a level)
        lods = {int(h['id'].split('/')[1]): h['lods'] for h in vertices}
        self.assertIsNone(lods[0])
        self.assertEqual(lods[header['num_vertices_obj']], [0, 1, 2])
        self.assertEqual(lods[header['num_vertices_low']], [0, 1])
        self.assertEqual(lods[header['num_vertices_high'] - 1], [0])
        lights = self.block.spatial_handles(self.data, 'light', None)
        self.assertEqual(len(lights), sum(len(b['lightsrc']) for b in self.data['blocks']))
        # the global physics props are in the chunk of their nearest block
        props = self.block.spatial_handles(self.data, 'prop', None)
        self.assertEqual(len(props), 350 + 95)
        physics = next(h for h in props if h['id'].startswith('g1/'))
        self.assertEqual(physics['match'], {'object_ref': physics['id']})
        self.assertIn(
            physics['id'], [h['id'] for h in self.block.spatial_handles(self.data, 'prop', [physics['chunk']])]
        )

    def test_a_moved_slice_turns_the_road_frame_of_it_and_the_slice_before(self):
        before = {k: dict(v) for k, v in self.data['vroad'][9].items() if isinstance(v, dict)}
        handle = self.block.spatial_handle(self.data, 'road_point', '10')
        changes, moved = self.move('road_point', handle, (2.6, 0, 0))
        self.assertAlmostEqual(moved['position'][0], handle['position'][0] + 2.6, places=4)
        self.assertEqual(
            sorted(changes),
            sorted(
                [f'vroad/{s}/{f}' for s in (9, 10) for f in ('forward', 'normal', 'right')] + ['vroad/10/ref_point']
            ),
        )
        v9, v10 = self.data['vroad'][9], self.data['vroad'][10]
        direction = {c: v10['ref_point'][c] - v9['ref_point'][c] for c in 'xyz'}
        forward = v9['forward']
        cos = sum(forward[c] * direction[c] for c in 'xyz') / _length(forward) / _length(direction)
        self.assertAlmostEqual(cos, 1, places=5)
        # the vectors keep their lengths; right = normal x forward, as in the files
        for key in ('forward', 'normal', 'right'):
            self.assertAlmostEqual(_length(v9[key]), _length(before[key]), places=5)
        n, f, r = v9['normal'], v9['forward'], v9['right']
        cross = {
            'x': n['y'] * f['z'] - n['z'] * f['y'],
            'y': n['z'] * f['x'] - n['x'] * f['z'],
            'z': n['x'] * f['y'] - n['y'] * f['x'],
        }
        self.assertGreater(sum(cross[c] * r[c] for c in 'xyz'), 0.9)

    def test_a_moved_vertex_takes_the_same_corner_of_the_neighbouring_block_along(self):
        # vertex 1 of block 5 is vertex 9 of block 6
        handle = self.block.spatial_handle(self.data, 'terrain_vertex', '5/1')
        changes, _ = self.move('terrain_vertex', handle, (0, 0, 1.3))
        self.assertEqual(sorted(changes), ['blocks/5/vertices/1', 'blocks/6/vertices/9'])
        self.assertEqual(self.data['blocks'][5]['vertices'][1], self.data['blocks'][6]['vertices'][9])

    def test_a_moved_vertex_takes_its_copies_in_its_own_block_along(self):
        # vertex 127 of block 4 is its vertex 130 (both terrain), its block object's vertex 17 and block 3's object
        # vertex 26
        handle = self.block.spatial_handle(self.data, 'terrain_vertex', '4/127')
        changes, _ = self.move('terrain_vertex', handle, (0, 0, 1.3))
        copies = ['blocks/3/vertices/26', 'blocks/4/vertices/17', 'blocks/4/vertices/127', 'blocks/4/vertices/130']
        self.assertEqual(sorted(c for c in changes if '/vertices/' in c), sorted(copies))
        for copy in copies:
            b, v = int(copy.split('/')[1]), int(copy.split('/')[3])
            self.assertEqual(self.data['blocks'][b]['vertices'][v], self.data['blocks'][4]['vertices'][127])

    def test_vertices_swapped_in_one_change_keep_their_copies_apart(self):
        # vertex 1 of block 5 is vertex 9 of block 6, and vertex 127 of block 4 its vertices 130 and 17 and block 3's
        # vertex 26: 5/1 and 4/127 change places in one change (a turn of a symmetric selection). The copies are found
        # where the vertices were before the change, not where an earlier move of it put them
        first = self.block.spatial_handle(self.data, 'terrain_vertex', '5/1')['position']
        second = self.block.spatial_handle(self.data, 'terrain_vertex', '4/127')['position']
        apply_spatial_moves(
            self.name,
            self.block,
            self.data,
            'terrain_vertex',
            [
                {'id': '5/1', 'position': second, 'rotation': None},
                {'id': '4/127', 'position': first, 'rotation': None},
            ],
        )
        blocks = self.data['blocks']
        self.assertEqual(blocks[6]['vertices'][9], blocks[5]['vertices'][1])
        for b, v in ((4, 130), (4, 17), (3, 26)):
            self.assertEqual(blocks[b]['vertices'][v], blocks[4]['vertices'][127])
        self.assertNotEqual(blocks[5]['vertices'][1], blocks[4]['vertices'][127])

    def _road_vertex(self, b):
        """The road polygon vertex of block `b` with the highest x (on the border of its box)"""
        block = self.data['blocks'][b]
        polygons = block['polygons_high_res_track']
        used = {v for r in block['polygon_vroad_data'] for v in polygons[r['polygon']]['vertices']}
        return max(used, key=lambda v: block['vertices'][v]['x'])

    def _assert_cells_hold_the_corners(self, b):
        header, block = self.data['blocks_headers'][b], self.data['blocks'][b]
        low, high = header['bounds_min'], header['bounds_max']
        for record in block['polygon_vroad_data']:
            for v in block['polygons_high_res_track'][record['polygon']]['vertices']:
                corner = block['vertices'][v]
                self.assertTrue(
                    record['cell_z_min'] <= _road_cell(corner['z'], low['z'], high['z']) <= record['cell_z_max']
                )
                self.assertTrue(
                    record['cell_x_min'] <= _road_cell(corner['x'], low['x'], high['x']) <= record['cell_x_max']
                )

    def test_a_moved_road_vertex_makes_the_road_records_and_the_block_bounds_again(self):
        v = self._road_vertex(5)
        block = self.data['blocks'][5]
        records = [
            r
            for r, x in enumerate(block['polygon_vroad_data'])
            if v in block['polygons_high_res_track'][x['polygon']]['vertices']
        ]
        # 5 file units along x, out of the box: its maximum follows, the cells of every record are made again
        changes, _ = self.move(
            'terrain_vertex', self.block.spatial_handle(self.data, 'terrain_vertex', f'5/{v}'), (6.5, 0, 0)
        )
        header = self.data['blocks_headers'][5]
        self.assertEqual(header['bounds_max']['x'], block['vertices'][v]['x'])
        self.assertIn('blocks_headers/5/bounds_max', changes)
        self._assert_cells_hold_the_corners(5)
        for r in records:
            self.assertIn(f'blocks/5/polygon_vroad_data/{r}/normal', changes)
            record = block['polygon_vroad_data'][r]
            corners = [block['vertices'][i] for i in block['polygons_high_res_track'][record['polygon']]['vertices']]
            # a unit normal square to the polygon's edges 0-1 and 0-3, a forward square to it
            for a, b in ((0, 1), (0, 3)):
                edge = {c: corners[b][c] - corners[a][c] for c in 'xyz'}
                self.assertAlmostEqual(sum(edge[c] * record['normal'][c] for c in 'xyz') / _length(edge), 0, places=3)
            self.assertAlmostEqual(_length(record['normal']), 1, places=3)
            self.assertAlmostEqual(sum(record['normal'][c] * record['forward'][c] for c in 'xyz'), 0, places=3)
        # the same corner of the neighbouring block moved along, its block's records made again too
        self._assert_cells_hold_the_corners(4)
        # moved back: the box is as it was
        before = dict(header['bounds_max'])
        self.move('terrain_vertex', self.block.spatial_handle(self.data, 'terrain_vertex', f'5/{v}'), (-6.5, 0, 0))
        self.assertLess(header['bounds_max']['x'], before['x'])

    def test_the_road_vectors_are_made_as_the_tracks_have_them(self):
        matching = total = 0
        for block in self.data['blocks']:
            for record in block['polygon_vroad_data']:
                corners = [
                    block['vertices'][i] for i in block['polygons_high_res_track'][record['polygon']]['vertices']
                ]
                values = _road_vectors(corners, record)
                total += 1
                matching += all(
                    key in values and _length({c: values[key][c] - record[key][c] for c in 'xyz'}) < 3e-3
                    for key in ('normal', 'forward')
                )
        self.assertGreater(matching / total, 0.85)

    def test_a_vertex_moved_out_of_the_block_rectangle_grows_it(self):
        v = self._road_vertex(5)
        changes, _ = self.move(
            'terrain_vertex', self.block.spatial_handle(self.data, 'terrain_vertex', f'5/{v}'), (200, 0, 0)
        )
        self.assertTrue(any(k.startswith('blocks_headers/5/bounds/') for k in changes))
        corners = self.data['blocks_headers'][5]['bounds']
        point = self.data['blocks'][5]['vertices'][v]
        # inside every side of the rectangle (the corners go around it)
        sides = [
            (corners[k]['x'] - point['x']) * (corners[(k + 1) % 4]['z'] - point['z'])
            - (corners[k]['z'] - point['z']) * (corners[(k + 1) % 4]['x'] - point['x'])
            for k in range(4)
        ]
        self.assertTrue(all(s >= -1e-3 for s in sides) or all(s <= 1e-3 for s in sides))

    def test_terrain_polygons_are_the_quads_the_export_draws_at_the_vertex_handles(self):
        import config
        from library.spatial_edit import polygon_unit_normal

        # GT1 has no two-sided polygon: two of block 3 made so
        for k in (0, 1):
            self.data['blocks'][3]['polygons_high_res_track'][k]['tex_flags']['two_sided'] = True
        vertices = {h['id']: h for h in self.block.spatial_handles(self.data, 'terrain_vertex')}
        polygons = self.block.spatial_handles(self.data, 'terrain_polygon')
        # every polygon of the terrain chunks 0..5 (the lanes' vertices are no handles) and of the block objects
        self.assertEqual(len(polygons), 23484 + 4235)
        self.assertEqual(
            [p['id'] for p in polygons if p['two_sided']], ['3/4/0', '3/4/1'], 'tex_flags.two_sided of the record'
        )
        for polygon in polygons:
            corners = [vertices[v] for v in polygon['vertices']]
            self.assertEqual([v['position'] for v in corners], polygon['corners'])
            # shown at the level of detail of its vertices (the block objects' at every level)
            for vertex in corners:
                if polygon['lods'] is None:
                    self.assertIsNone(vertex['lods'])
                else:
                    self.assertIn(polygon['lods'][0], vertex['lods'])
        # the export's triangles of each level of detail and of the block objects are the fans of the polygons'
        # corners, the same side to the front, a two-sided polygon's both sides (a quad of 3 vertices: one triangle)
        serializer = get_serializer(self.block, self.data)
        serializer.settings = config.conversion_config({'maps__save_all_lods': True})
        with mock.patch('traceback.print_exc'):
            painter = serializer._painter(self.name)
        point = lambda p: tuple(round(x, 4) for x in p)

        def fan(group, corners, two_sided=False):
            for j in range(1, len(corners) - 1):
                triangle = (corners[0], corners[j], corners[j + 1])
                for t in (triangle, triangle[::-1]) if two_sided else (triangle,):
                    if len(set(t)) == 3:
                        start = t.index(min(t))
                        yield group, t[start:] + t[:start]

        for b, trk_block in enumerate(self.data['blocks']):
            drawn = Counter()
            for mesh in serializer._block_meshes(trk_block, b, painter):
                if '_lanes' not in mesh.name:
                    group = 'objects' if mesh.name.startswith(f'block_{b}_objects') else mesh.name.split('_')[2]
                    for quad in mesh.polygons:
                        drawn.update(fan(group, [point(mesh.vertices[i][k] for k in (0, 2, 1)) for i in quad]))
            handles = Counter()
            for polygon in (p for p in polygons if p['chunk'] == b):
                group = 'objects' if polygon['lods'] is None else f'lod{polygon["lods"][0]}'
                handles.update(fan(group, [point(c) for c in polygon['corners']], polygon['two_sided']))
            self.assertEqual(handles, drawn, b)
        # the road faces up
        road = [p for p in polygons if p['id'].split('/')[1] == '4']
        up = sum(1 for p in road if (polygon_unit_normal(p['corners']) or [0, 0, 0])[2] > 0)
        self.assertGreater(up, len(road) * 0.9)

    def test_a_terrain_polygon_is_its_record_and_draws_its_texture_slot(self):
        polygon = self.block.spatial_handle(self.data, 'terrain_polygon', '3/4/5')
        self.assertEqual(polygon['data_path'], 'blocks/3/polygons_high_res_track/5')
        self.assertEqual(polygon['lods'], [0])
        self.assertEqual(
            polygon['vertices'], [f'3/{v}' for v in self.data['blocks'][3]['polygons_high_res_track'][5]['vertices']]
        )
        objects = self.block.spatial_handle(self.data, 'terrain_polygon', '3/7/0')
        self.assertEqual((objects['data_path'], objects['lods']), ('blocks/3/polygons_objects_0/0', None))
        self.assertEqual(self.block.spatial_handles(self.data, 'terrain_polygon', [3])[0]['id'], '3/4/0')
        # its texture: the image of its slot in the QFS (the mirrored copies not counted)
        shutil.copy(SAMPLE_TEXTURES, os.path.join(os.path.dirname(self.track_path), 'Tr0.QFS'))
        self.addCleanup(clear_file_cache, os.path.join(os.path.dirname(self.track_path), 'Tr0.QFS'))
        serializer = get_serializer(self.block, self.data)
        names = serializer._painter(self.name).texture_names
        slot = self.data['blocks'][3]['polygons_high_res_track'][5]['texture']
        self.assertEqual(serializer.texture_names(self.data, self.name, 'terrain_polygon', ['3/4/5']), [names[slot]])
        with self.assertRaises(ValueError):
            self.block.spatial_move(self.data, 'terrain_polygon', '3/4/5', polygon['position'], None)

    def test_the_polygon_textures_are_the_slots_of_the_qfs_the_game_loads(self):
        shutil.copy(SAMPLE_TEXTURES, os.path.join(os.path.dirname(self.track_path), 'Tr0.QFS'))
        self.addCleanup(clear_file_cache, os.path.join(os.path.dirname(self.track_path), 'Tr0.QFS'))
        serializer = get_serializer(self.block, self.data)
        textures = serializer.area_textures(self.data, self.block, self.name)['texture']
        names = serializer._painter(self.name).texture_names
        # slots 0..6 (1x1 placeholders, HZ01..HZ07) are not loaded by nfs4.exe
        self.assertEqual(len(names), 114)
        self.assertEqual(sorted(textures), list(range(7, 114)))
        self.assertEqual((textures[7], textures[9]), ('HZ08', 'AD01'))

    def test_a_polygon_s_texture_or_flags_change_the_chunk_of_its_block(self):
        serializer = get_serializer(self.block, self.data)
        fingerprints = lambda: serializer.chunk_fingerprints(self.data, self.name, [], (100, 100, 100))
        before = fingerprints()
        polygon = self.data['blocks'][3]['polygons_high_res_track'][0]
        polygon['texture'] += 1
        after_texture = fingerprints()
        polygon['tex_flags']['rotation'] = (polygon['tex_flags']['rotation'] + 1) % 4
        after_flags = fingerprints()
        for after in (after_texture, after_flags):
            self.assertEqual([i for i, (x, y) in enumerate(zip(before, after)) if x != y], [3])
        self.assertNotEqual(after_texture[3], after_flags[3])

    def test_a_physics_object_moves_with_its_location_and_turns_by_its_transform(self):
        handle = self.block.spatial_handle(self.data, 'prop', 'g1/0')
        header = self.data['global_objects_1']['object_headers'][0]
        special = self.data['global_objects_1']['objects'][0]['special_data']
        pt_x = header['pt']['x']
        changes, _ = self.move('prop', handle, (1.3, 0, 0))
        self.assertAlmostEqual(header['pt']['x'], pt_x + 1, places=4)
        self.assertEqual(special['location'], header['pt'])
        # a quarter turn around the vertical axis
        quarter = [0, 0, math.sin(math.pi / 4), math.cos(math.pi / 4)]
        current = self.block.spatial_handle(self.data, 'prop', 'g1/0')
        yaw = lambda q: math.atan2(2 * (q[0] * q[1] + q[3] * q[2]), 1 - 2 * (q[1] ** 2 + q[2] ** 2))
        changes, turned = self.move('prop', current, rotation=quarter)
        self.assertEqual(list(changes), ['global_objects_1/objects/0/special_data/transform'])
        self.assertAlmostEqual(math.remainder(yaw(turned['rotation']) - math.pi / 2, 2 * math.pi), 0, places=3)

    def test_a_billboard_moves_but_does_not_turn(self):
        handle = self.block.spatial_handle(self.data, 'prop', '3/2/0')
        changes, _ = self.move('prop', handle, rotation=[0, 0, math.sin(0.3), math.cos(0.3)])
        self.assertEqual(changes, {})
        changes, _ = self.move('prop', handle, (0, 1.3, 0))
        self.assertEqual(list(changes), ['blocks/3/extra_objects_2/object_headers/0/pt'])

    def test_a_knockable_object_moves_its_collision_reference_along_and_turns_its_vertices(self):
        block = next(
            b for b, x in enumerate(self.data['blocks']) if x['xobj'] and x['extra_objects_2']['object_headers']
        )
        header = self.data['blocks'][block]['extra_objects_2']['object_headers'][0]
        header['type'] = 4
        header['index'] = 0
        ref_x = self.data['blocks'][block]['xobj'][0]['pt']['x']
        handle = self.block.spatial_handle(self.data, 'prop', f'{block}/2/0')
        changes, _ = self.move('prop', handle, (2.6, 0, 0))
        self.assertAlmostEqual(self.data['blocks'][block]['xobj'][0]['pt']['x'], ref_x + 2, places=3)
        vertices = self.data['blocks'][block]['extra_objects_2']['objects'][0]['vertices']
        before = [dict(v) for v in vertices]
        changes, _ = self.move(
            'prop', self.block.spatial_handle(self.data, 'prop', f'{block}/2/0'), rotation=[0, 0, 1, 0]
        )
        # half a turn around the vertical axis: x and z negated, heights kept
        for v, b in zip(vertices, before):
            self.assertAlmostEqual(v['x'], -b['x'], places=3)
            self.assertAlmostEqual(v['z'], -b['z'], places=3)
            self.assertAlmostEqual(v['y'], b['y'], places=3)

    def test_a_global_knockable_object_moves_no_block_s_collision_reference(self):
        # a global object's index names no reference of its own: block 0's xobj of that index is another object's
        import copy

        header = self.data['global_objects_1']['object_headers'][0]
        header['type'] = 4
        header['index'] = 0
        if not self.data['blocks'][0]['xobj']:
            # a reference of another object in block 0
            other = next(x['xobj'] for x in self.data['blocks'] if x['xobj'])
            self.data['blocks'][0]['xobj'] = copy.deepcopy(other[:1])
        refs = [dict(x['pt']) for x in self.data['blocks'][0]['xobj']]
        changes, _ = self.move('prop', self.block.spatial_handle(self.data, 'prop', 'g1/0'), (2.6, 0, 0))
        self.assertIn('global_objects_1/object_headers/0/pt', changes)
        self.assertFalse([x for x in changes if '/xobj/' in x])
        self.assertEqual([x['pt'] for x in self.data['blocks'][0]['xobj']], refs)

    def test_a_turned_knockable_object_lies_turned_as_its_vertices(self):
        # the knocked object lies turned by RotY(-facing) of its vertices as stored: a turn of its vertices by `yaw`
        # turns its facing by -yaw (1/256 turns, a signed byte), as NFS3's extra objects
        block = next(
            b for b, x in enumerate(self.data['blocks']) if x['xobj'] and x['extra_objects_2']['object_headers']
        )
        header = self.data['blocks'][block]['extra_objects_2']['object_headers'][0]
        header['type'] = 4
        header['index'] = 0
        header['facing'] = -128
        handle = self.block.spatial_handle(self.data, 'prop', f'{block}/2/0')
        quarter = [0, 0, math.sin(math.pi / 4), math.cos(math.pi / 4)]
        changes, _ = self.move('prop', handle, rotation=quarter)
        self.assertEqual(changes[f'blocks/{block}/extra_objects_2/object_headers/0/facing'], 64)
        self.assertEqual(header['facing'], 64)
        # a static object's facing is not read: left as it is
        header['type'] = 1
        changes, _ = self.move('prop', self.block.spatial_handle(self.data, 'prop', f'{block}/2/0'), rotation=quarter)
        self.assertNotIn(f'blocks/{block}/extra_objects_2/object_headers/0/facing', changes)

    def test_a_light_has_a_glow_and_a_sound_source_a_sound_and_a_mode(self):
        light = next(b['lightsrc'][0] for b in self.data['blocks'] if b['lightsrc'])
        # GT1's 0x190000: glow 0, 0x19 not read
        self.assertEqual((light['glow'], light['unk']), (0, 0x19))
        light = Nfs4LightSource().unpack_from_bytes(bytes(12) + struct.pack('<HH', 10, 0xFFFF))
        self.assertEqual((light['glow'], light['unk']), (10, 0xFFFF))
        # Country's 0x10006: sound 6 played at random moments
        sound = Nfs4SoundSource().unpack_from_bytes(bytes(12) + struct.pack('<HH', 6, 1))
        self.assertEqual((sound['sound'], sound['mode']), (6, 1))

    def test_the_glows_are_the_ini_values_over_the_games(self):
        glows = parse_nfs4_track_glows(
            '[Track Glows]\nGlow1=[200, 1, 2, 3], 1, 5, 27, 4.5, (2, 3), T2\nglow2=[9,8,7,6], 1\nglow2=[0,0,0,0]\n'
        )
        self.assertEqual(len(glows), 32)
        self.assertEqual(
            glows[1],
            {
                'alpha': 200,
                'red': 1,
                'green': 2,
                'blue': 3,
                'blinks': 1,
                'blink_shift': 5,
                'blink_phase': 27,
                'size': 4.5,
                'on_seconds': 2,
                'off_seconds': 3,
                'start_stage': 2,
            },
        )
        # the first line of a key; sscanf stops at the first value missing: the others are the game's
        self.assertEqual([glows[2][k] for k in ('alpha', 'blue', 'blinks', 'blink_shift', 'size')], [9, 6, 1, 0, 5.0])
        self.assertEqual(glows[7]['red'], 255)
        # the first [track glows] section only
        glows = parse_nfs4_track_glows('[track glows]\nglow3=[1,2,3,4]\n[other]\n[Track Glows]\nglow4=[5,6,7,8]\n')
        self.assertEqual((glows[3]['alpha'], glows[4]), (1, parse_nfs4_track_glows('')[4]))

    def test_the_lights_are_dummies_of_their_chunk_with_their_glow(self):
        b = next(i for i, x in enumerate(self.data['blocks']) if x['lightsrc'])
        serializer = get_serializer(self.block, self.data)
        out = os.path.join(self.temp_dir.name, 'out')
        with mock.patch('traceback.print_exc'):
            result = serializer.serialize_chunks(self.data, out, self.name, self.block, [b])
        extra = next(f for f in result['chunks'][b]['files'] if f.endswith(f'terrain_chunk_{b}_extra.json'))
        lights = [d for d in _read_json((extra))['dummies'] if d['properties'].get('type') == 'light']
        self.assertEqual(len(lights), len(self.data['blocks'][b]['lightsrc']))
        properties = lights[0]['properties']
        self.assertEqual(
            {k: properties[k] for k in ('color', 'alpha', 'size', 'blink_bit', 'blink_phase', 'glow', 'start_stage')},
            {
                'color': '#0a14fa',
                'alpha': round(128 / 255, 4),
                'size': 2.5,
                'blink_bit': 6,
                'blink_phase': 3,
                'glow': 0,
                'start_stage': 0,
            },
        )
        position = self.data['blocks'][b]['lightsrc'][0]['position']
        pivot = self.data['blocks_headers'][b]['position']
        expected = [(position[c] - pivot[c]) * NFS4_TRACK_SCALE for c in 'xzy']
        for got, want in zip(lights[0]['position'], expected):
            self.assertAlmostEqual(got, want, places=3)

    def test_the_sound_bank_is_the_tracks_tram_bank_of_its_time_of_day(self):
        sfx = os.path.join(self.temp_dir.name, 'Data', 'Audio', 'SFX')
        os.makedirs(sfx)
        for name in ('TRAM17.BNK', 'tram17N.bnk', 'tram17W.bnk', 'tram01.bnk'):
            with open(os.path.join(sfx, name), 'wb') as f:
                # a BNKl sound bank (a file of another format is not read)
                f.write(b'BNKl' + bytes(12))
        self.assertEqual(os.path.basename(NFS4_TRACK_SOUNDS.path(self.name)), 'TRAM17.BNK')
        self.assertEqual(
            [os.path.basename(x) for x in NFS4_TRACK_SOUNDS.offer(self.name)], ['tram17N.bnk', 'tram17W.bnk']
        )
        night = path_to_name(os.path.join(os.path.dirname(self.track_path), 'Trn.frd'))
        self.assertEqual(os.path.basename(NFS4_TRACK_SOUNDS.path(night)), 'tram17N.bnk')

    def test_a_light_moves_in_16_16_file_units(self):
        handle = self.block.spatial_handles(self.data, 'light', None)[0]
        b, k = (int(x) for x in handle['id'].split('/'))
        changes, moved = self.move('light', handle, (0.1, 0, 0))
        x = self.data['blocks'][b]['lightsrc'][k]['position']['x']
        self.assertEqual(x * 65536, round(x * 65536))
        self.assertAlmostEqual(moved['position'][0], handle['position'][0] + 0.1, delta=1.3 / 65536)

    def test_the_ai_line_is_the_speed_files_offsets_across_the_slices(self):
        speeds_id = self.block.spatial_edit_resource(self.name, 'ai_line')
        self.assertEqual(speeds_id, path_to_name(self.speeds_path))
        (_, speeds_block, speeds), _ = require_resource(speeds_id)
        handles = speeds_block.spatial_handles(speeds, 'ai_line', [2])
        self.assertEqual([h['id'] for h in handles], [str(s) for s in range(16, 24)])
        v = self.data['vroad'][16]
        expected = {c: (v['ref_point'][c] + v['right'][c] * 1.5) * 1.3 for c in 'xyz'}
        for got, want in zip(handles[0]['position'], [expected['x'], expected['z'], expected['y']]):
            self.assertAlmostEqual(got, want, places=3)
        # a move keeps the part across the road: 1 m along the right vector, along the road ignored
        unit = {c: v['right'][c] / _length(v['right']) for c in 'xyz'}
        forward = {c: v['forward'][c] / _length(v['forward']) for c in 'xyz'}
        delta = [(unit[c] + 3 * forward[c]) * 1.3 for c in 'xzy']
        position = [handles[0]['position'][k] + delta[k] for k in range(3)]
        changes, _ = apply_spatial_moves(
            speeds_id, speeds_block, speeds, 'ai_line', [{'id': '16', 'position': position, 'rotation': None}]
        )
        self.assertEqual([c['id'] for c in changes], [f'{speeds_id}__line_offsets/16'])
        across = sum((unit[c] + 3 * forward[c]) * v['right'][c] for c in 'xyz') / _length(v['right']) ** 2
        self.assertAlmostEqual(speeds['line_offsets'][16], 1.5 + across, places=3)

    def test_the_reversed_ai_line_is_spdra(self):
        reverse_id = self.block.spatial_edit_resource(self.name, 'ai_line_reverse')
        self.assertEqual(reverse_id, path_to_name(self.reverse_path))
        (_, reverse_block, reverse), _ = require_resource(reverse_id)
        handle = reverse_block.spatial_handle(reverse, 'ai_line_reverse', '16')
        v = self.data['vroad'][16]
        expected = {c: (v['ref_point'][c] - v['right'][c] * 2) * 1.3 for c in 'xyz'}
        for got, want in zip(handle['position'], [expected['x'], expected['z'], expected['y']]):
            self.assertAlmostEqual(got, want, places=3)
        serializer = get_serializer(self.block, self.data)
        with mock.patch('traceback.print_exc'):
            result = serializer.serialize_chunks(
                self.data, os.path.join(self.temp_dir.name, 'out'), self.name, self.block, [0]
            )
        reverse_line = _read_json((next(f for f in result['files'] if f.endswith('ai_line_reverse.json'))))
        self.assertAlmostEqual(reverse_line['points'][16]['x'], expected['x'], places=3)
        self.assertEqual(reverse_line['speeds'][16], 30)

    def test_the_chunks_are_written_again_only_where_their_block_changed(self):
        serializer = get_serializer(self.block, self.data)
        out = os.path.join(self.temp_dir.name, 'out')
        with mock.patch('traceback.print_exc'):
            result = serializer.serialize_chunks(self.data, out, self.name, self.block, [3, 4])
            self.assertEqual(result['chunk_count'], len(self.data['blocks']))
            files = result['chunks'][3]['files']
            self.assertTrue(any(f.endswith('terrain_chunk_3.obj') for f in files))
            dummies = _read_json((next(f for f in files if f.endswith('terrain_chunk_3_extra.json'))))['dummies']
            self.assertEqual(dummies[0]['properties']['object_ref'], '3/2/0')
            ai_line = _read_json((result['files'][0]))
            self.assertEqual(len(ai_line['points']), len(self.data['vroad']))
            fingerprints = {i: c['fingerprint'] for i, c in result['chunks'].items()}
            self.move('terrain_vertex', self.block.spatial_handle(self.data, 'terrain_vertex', '4/0'), (0, 0, 1))
            again = serializer.serialize_chunks(self.data, out, self.name, self.block, [3, 4])
        self.assertEqual(again['chunks'][3]['fingerprint'], fingerprints[3])
        self.assertNotEqual(again['chunks'][4]['fingerprint'], fingerprints[4])

    def test_the_track_shading_has_the_inis_fog_and_the_slices(self):
        folder = os.path.dirname(self.track_path)
        with open(os.path.join(folder, 'Tr.ini'), 'a') as f:
            f.write(
                '\n[fog]\nfogColor=[150,150,200]\nfogDensity=30\nfogHorizon=0.75\nfogNumRegions=1\n\n'
                '[fog region 0]\nstartSlice=10\ns_color=[1,2,3]\ns_density=30\ncenterSlice=20\n'
                'c_color=[4,5,6]\nc_density=90\nendSlice=30\ne_color=[7,8,9]\ne_density=40\n'
            )
        serializer = get_serializer(self.block, self.data)
        out = os.path.join(self.temp_dir.name, 'out')
        with mock.patch('traceback.print_exc'):
            result = serializer.serialize_chunks(self.data, out, self.name, self.block, [3])
        shading = _read_json(next(f for f in result['files'] if f.endswith('track_shading.json')))
        self.assertEqual(shading['format_version'], 1)
        self.assertEqual(shading['scale'], NFS4_TRACK_SCALE)
        self.assertEqual(shading['fog']['color'], [150, 150, 200])
        self.assertEqual((shading['fog']['density'], shading['fog']['horizon']), (30, 0.75))
        self.assertEqual(
            shading['fog']['regions'][0],
            {
                'start': 10,
                'center': 20,
                'end': 30,
                'start_color': [1, 2, 3],
                'center_color': [4, 5, 6],
                'end_color': [7, 8, 9],
                'start_density': 30,
                'center_density': 90,
                'end_density': 40,
            },
        )
        self.assertEqual(len(shading['slices']), len(self.data['vroad']))
        ref = self.data['vroad'][7]['ref_point']
        self.assertEqual(shading['slices'][7], [round(ref[c] * NFS4_TRACK_SCALE, 2) for c in 'xyz'])
        # no sky.qfs next to the track, no texture archive
        self.assertIsNone(shading['sky'])
        self.assertEqual(shading['textures'], {})
        # the lanes are drawn with the highest level of detail, their texture lin<n> of SFX.FSH
        chunk = next(f for f in result['chunks'][3]['files'] if f.endswith('terrain_chunk_3.obj'))
        with open(chunk) as f:
            names = [line[2:].strip() for line in f if line.startswith('o ')]
        self.assertTrue(any(n.startswith('block_3_lod0_lanes__lin') for n in names))

    def test_the_track_shading_is_written_again_only_after_a_change(self):
        serializer = get_serializer(self.block, self.data)
        out = os.path.join(self.temp_dir.name, 'out')
        with mock.patch('traceback.print_exc'):
            serializer.serialize_chunks(self.data, out, self.name, self.block, [3])
            shading_path = os.path.join(out, 'track_shading.json')
            with open(shading_path, 'w') as f:
                f.write('{}')
            serializer.serialize_chunks(self.data, out, self.name, self.block, [4])
            self.assertEqual(_read_json(shading_path), {})
            self.move('road_point', self.block.spatial_handle(self.data, 'road_point', '10'), (1.3, 0, 0))
            serializer.serialize_chunks(self.data, out, self.name, self.block, [4])
        self.assertEqual(len(_read_json(shading_path)['slices']), len(self.data['vroad']))

    def test_the_speed_files_the_ai_lines_changed_are_saved_from_their_own_tabs(self):
        file_api = FileAPI(api=None)
        opened = file_api.open_file(self.track_path, update_recent_files=False)
        _, _, self.data = require_file(self.track_path)
        moved = {}
        for kind, path in (('ai_line', self.speeds_path), ('ai_line_reverse', self.reverse_path)):
            speeds_id = self.block.spatial_edit_resource(opened['name'], kind)
            (_, speeds_block, speeds), _ = require_resource(speeds_id)
            handle = speeds_block.spatial_handle(speeds, kind, '5')
            v = self.data['vroad'][5]
            position = [
                handle['position'][0] + v['right']['x'] * 1.3,
                handle['position'][1] + v['right']['z'] * 1.3,
                handle['position'][2],
            ]
            changes, _ = apply_spatial_moves(
                speeds_id, speeds_block, speeds, kind, [{'id': '5', 'position': position, 'rotation': None}]
            )
            with mock.patch.object(ChangesService, 'ws_instance', mock.Mock()):
                ChangesService.append_changes(changes)
            moved[path] = speeds['line_offsets'][5]
        speed_bytes = {}
        for path in moved:
            with open(path, 'rb') as f:
                speed_bytes[path] = f.read()
        file_api.save_file(self.track_path)
        # saving the track writes the track only
        for path in moved:
            with open(path, 'rb') as f:
                self.assertEqual(f.read(), speed_bytes[path])
            file_api.open_file(path, update_recent_files=False)
            file_api.save_file(path)
        n = len(self.data['vroad'])
        for path, (offset, before) in zip(moved, ((moved[self.speeds_path], 1.5), (moved[self.reverse_path], -2.0))):
            with open(path, 'rb') as f:
                offsets = struct.unpack(f'<{n}f', f.read()[(n + 1) // 2 + n :])
            self.assertAlmostEqual(offsets[5], offset, places=5)
            self.assertAlmostEqual(offsets[5], before + 1, places=2)

    def test_the_scale_is_the_serializers(self):
        from serializers.maps import NFS4_TRACK_SCALE as serializer_scale

        self.assertEqual(NFS4_TRACK_SCALE, serializer_scale)


if __name__ == '__main__':
    unittest.main()
