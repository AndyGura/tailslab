import json
import math
import os
import shutil
import tempfile
import unittest
from collections import Counter

from library import require_file, require_resource
from library.loader import clear_file_cache
from library.utils.id import path_to_name
from library.spatial_edit import apply_spatial_moves
from serializers import get_serializer

# NFS3 Hometown and its COL (the golden corpus TR00.COL is NFS2's)
FRD = 'test/golden_corpus/TR00.FRD'
COL = 'test/samples/NFS3_TR00.COL'


def _read(path=FRD):
    # a fresh tree each time: the moves of a test must not reach the next one
    clear_file_cache(path)
    return require_file(path, lazy=False)


# TR00 has 959 slices
SLICES = 959


def _track_folder(test: unittest.TestCase, slices: int = SLICES) -> str:
    """A folder with the FRD, its COL as the game names them (`TR00.COL` next to `TR00.FRD`) and a SPEEDSF.BIN of
    `slices` slices: 50 m/s, lane 7 everywhere"""
    folder = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, folder, True)
    shutil.copy(FRD, os.path.join(folder, 'TR00.FRD'))
    shutil.copy(COL, os.path.join(folder, 'TR00.COL'))
    with open(os.path.join(folder, 'SPEEDSF.BIN'), 'wb') as f:
        f.write(bytes([50] * (slices // 2 + 1) + [0x70] * slices))
    for name in ('TR00.FRD', 'TR00.COL', 'SPEEDSF.BIN'):
        test.addCleanup(clear_file_cache, os.path.join(folder, name))
    return folder


def _length(v):
    return math.sqrt(sum(v[c] ** 2 for c in 'xyz'))


class TestNfs3TrackSpatialEdits(unittest.TestCase):
    def test_kinds(self):
        _, block, _ = _read()
        self.assertEqual(
            [k['kind'] for k in block.schema['spatial_edit']],
            ['prop', 'terrain_vertex', 'terrain_polygon', 'road_point', 'ai_line', 'col_prop', 'light', 'sound'],
        )
        icons = {k['kind']: k.get('icon') for k in block.schema['spatial_edit']}
        self.assertEqual((icons['light'], icons['sound']), ('lightbulb', 'volume_up'))

    def test_a_static_object_moves_with_its_references_and_turns_its_vertices(self):
        name, block, data = _read()
        xobj = data['extraobject_blocks'][0][0]
        handle = block.spatial_handle(data, 'prop', '0/0')
        self.assertEqual(handle['match'], {'xobj': '0/0'})
        x, y, z = handle['position']
        # a quarter turn around the vertical axis
        turn = [0.0, 0.0, math.sin(math.pi / 4), math.cos(math.pi / 4)]
        vertex = dict(xobj['vertices'][0])
        facing = xobj['facing']
        changes, handles = apply_spatial_moves(
            name, block, data, 'prop', [{'id': '0/0', 'position': [x + 2, y + 1, z], 'rotation': turn}]
        )
        paths = {c['id'].split('__')[1] for c in changes}
        self.assertIn('extraobject_blocks/0/0/data/data/pt_ref', paths)
        self.assertIn(f'blocks/0/xobj/{xobj["cross_no"]}/position', paths)
        self.assertAlmostEqual(handles[0]['position'][0], x + 2, places=3)
        self.assertEqual(data['blocks'][0]['xobj'][xobj['cross_no']]['position'], xobj['data']['data']['pt_ref'])
        # export (x, y) = game (x, z): a quarter turn takes game x to game z
        turned = xobj['vertices'][0]
        self.assertAlmostEqual(turned['x'], -vertex['z'], places=3)
        self.assertAlmostEqual(turned['z'], vertex['x'], places=3)
        # its facing (1/256 turns, the knocked object lies down with RotY(-facing)) a quarter turn less
        self.assertEqual(xobj['facing'], (facing - 64 + 128) % 256 - 128)

    def test_a_terrain_vertex_takes_its_copies_in_the_neighbour_blocks_along(self):
        name, block, data = _read()
        handles = block.spatial_handles(data, 'terrain_vertex', [1])
        b1 = data['blocks'][1]
        # the block objects' and the terrain's vertices, each with the levels of detail whose polygons use it
        self.assertEqual(len(handles), b1['num_vertices_high'])
        lods = {int(h['id'].split('/')[1]): h['lods'] for h in handles}
        self.assertIsNone(lods[0])
        self.assertEqual(lods[b1['num_vertices_obj']], [0, 1, 2])
        self.assertEqual(lods[b1['num_vertices_low']], [0, 1])
        self.assertEqual(lods[b1['num_vertices_high'] - 1], [0])
        # a high-res vertex with a copy in block 2
        copies = [
            (v, w)
            for v in range(b1['num_vertices_med'], b1['num_vertices_high'])
            for w, other in enumerate(data['blocks'][2]['vertices'])
            if all(abs(other[c] - b1['vertices'][v][c]) < 1e-3 for c in 'xyz')
        ]
        self.assertTrue(copies)
        v, w = copies[0]
        position = block.spatial_handle(data, 'terrain_vertex', f'1/{v}')['position']
        apply_spatial_moves(
            name,
            block,
            data,
            'terrain_vertex',
            [{'id': f'1/{v}', 'position': [position[0], position[1], position[2] + 1], 'rotation': None}],
        )
        self.assertEqual(data['blocks'][2]['vertices'][w], data['blocks'][1]['vertices'][v])
        self.assertAlmostEqual(data['blocks'][1]['vertices'][v]['y'], position[2] + 1, places=4)

    def test_terrain_vertices_swapped_in_one_change_keep_their_copies_apart(self):
        # a turn of a symmetric selection: two vertices of block 1, each with a copy in block 2, change places. The
        # copies are found where the vertices were before the change, not where an earlier move of it put them
        name, block, data = _read()
        b1, b2 = data['blocks'][1]['vertices'], data['blocks'][2]['vertices']
        pairs = [
            (v, w)
            for v in range(data['blocks'][1]['num_vertices_obj'], data['blocks'][1]['num_vertices_high'])
            for w, other in enumerate(b2)
            if all(abs(other[c] - b1[v][c]) < 1e-3 for c in 'xyz')
        ]
        (a, a_copy), (b, b_copy) = pairs[0], next(p for p in pairs if b1[p[0]] != b1[pairs[0][0]])
        place_a = block.spatial_handle(data, 'terrain_vertex', f'1/{a}')['position']
        place_b = block.spatial_handle(data, 'terrain_vertex', f'1/{b}')['position']
        apply_spatial_moves(
            name,
            block,
            data,
            'terrain_vertex',
            [
                {'id': f'1/{a}', 'position': place_b, 'rotation': None},
                {'id': f'1/{b}', 'position': place_a, 'rotation': None},
            ],
        )
        self.assertEqual(block.spatial_handle(data, 'terrain_vertex', f'1/{a}')['position'], place_b)
        self.assertEqual(block.spatial_handle(data, 'terrain_vertex', f'1/{b}')['position'], place_a)
        self.assertEqual(b2[a_copy], b1[a])
        self.assertEqual(b2[b_copy], b1[b])

    def test_a_terrain_vertex_takes_its_copies_across_the_start_and_in_the_blocks_drawn_with_it_along(self):
        name, block, data = _read()
        blocks = data['blocks']
        # vertex 0 of block 0 is vertices 6 and 147 of the last block (119); vertex 64 of block 70 is vertex 256 of
        # block 69 and vertex 88 of block 68
        for handle_id, copies in (('0/0', ['119/6', '119/147']), ('70/64', ['68/88', '69/256'])):
            position = block.spatial_handle(data, 'terrain_vertex', handle_id)['position']
            changes, _ = apply_spatial_moves(
                name,
                block,
                data,
                'terrain_vertex',
                [{'id': handle_id, 'position': [position[0], position[1], position[2] + 1], 'rotation': None}],
            )
            self.assertEqual(
                sorted(c['id'].split('__')[-1] for c in changes),
                sorted(f'blocks/{b}/vertices/{v}' for b, v in (i.split('/') for i in [handle_id] + copies)),
            )
            b, v = (int(x) for x in handle_id.split('/'))
            for copy in copies:
                cb, cv = (int(x) for x in copy.split('/'))
                self.assertEqual(blocks[cb]['vertices'][cv], blocks[b]['vertices'][v])

    def test_terrain_polygons_are_the_quads_the_export_draws_at_the_vertex_handles(self):
        import config
        from library.spatial_edit import polygon_unit_normal
        from serializers.maps import FrdMapSerializer

        name, block, data = _read()
        vertices = {h['id']: h for h in block.spatial_handles(data, 'terrain_vertex')}
        polygons = block.spatial_handles(data, 'terrain_polygon')
        # every polygon of the terrain chunks 0..5 (the lanes' vertices are no handles) and of the block objects
        self.assertEqual(len(polygons), 21678 + 4105)
        self.assertEqual(len(block.spatial_handles(data, 'terrain_polygon', [3])), 232)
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
        # corners, the same side to the front, a two-sided polygon's both sides
        serializer = FrdMapSerializer()
        serializer.settings = config.conversion_config({'maps__save_all_lods': True})
        painter = serializer._painter(data, name)
        point = lambda p: tuple(round(x, 4) for x in p)

        def fan(group, corners, two_sided=False):
            for j in range(1, len(corners) - 1):
                triangle = (corners[0], corners[j], corners[j + 1])
                for t in (triangle, triangle[::-1]) if two_sided else (triangle,):
                    if len(set(t)) == 3:
                        start = t.index(min(t))
                        yield group, t[start:] + t[:start]

        for b in range(len(data['blocks'])):
            drawn = Counter()
            for mesh in serializer._block_meshes(data, b, painter):
                if '_lanes' not in mesh.name:
                    group = 'objects' if mesh.name.startswith(f'block_{b}_objects') else mesh.name.split('_')[2]
                    for quad in mesh.polygons:
                        drawn.update(fan(group, [point(mesh.vertices[i][k] for k in (0, 2, 1)) for i in quad]))
            handles = Counter()
            for polygon in (p for p in polygons if p['chunk'] == b):
                group = 'objects' if polygon['lods'] is None else f'lod{polygon["lods"][0]}'
                handles.update(fan(group, [point(c) for c in polygon['corners']], polygon['two_sided']))
            self.assertEqual(handles, drawn, b)
        # the high-res track (the road, its kerbs and walls) faces up
        road = [p for p in polygons if p['id'].split('/')[1] == '4']
        up = sum(1 for p in road if (polygon_unit_normal(p['corners']) or [0, 0, 0])[2] > 0)
        self.assertGreater(up, len(road) * 0.9)

    def test_a_terrain_polygon_is_its_record_and_draws_its_texture_block_entry(self):
        from serializers.maps import FrdMapSerializer

        name, block, data = _read()
        polygons = block.spatial_handles(data, 'terrain_polygon', [0])
        two_sided = next(p for p in polygons if p['two_sided'])
        record = data
        for key in two_sided['data_path'].split('/'):
            record = record[int(key) if isinstance(record, list) else key]
        self.assertTrue(record['flags'] & 0x10)
        self.assertEqual(block.spatial_handle(data, 'terrain_polygon', two_sided['id']), two_sided)
        # a block object's polygon: drawn at every level
        polyobj = next(p for p in polygons if '/p' in p['id'])
        self.assertIsNone(polyobj['lods'])
        self.assertIn('/polyobj/', polyobj['data_path'])
        # its texture: the image of its `texture_blocks` entry
        names = FrdMapSerializer()._qfs_texture_names(lambda: FrdMapSerializer._texture_archive(name))
        texture_id = data['texture_blocks'][record['tex_id']]['texture_id']
        self.assertEqual(
            FrdMapSerializer().texture_names(data, name, 'terrain_polygon', [two_sided['id']]), [names[texture_id]]
        )
        with self.assertRaises(ValueError):
            block.spatial_move(data, 'terrain_polygon', two_sided['id'], two_sided['position'], None)

    def test_the_polygon_textures_are_the_texture_block_entries_by_their_image(self):
        from serializers.maps import FrdMapSerializer

        name, block, data = _read()
        serializer = FrdMapSerializer()
        names = serializer._qfs_texture_names(lambda: serializer._texture_archive(name))
        textures = serializer.area_textures(data, block, name)['texture_blocks']
        entries = data['texture_blocks']
        # the lane markings' entries draw images of SFX.FSH; 219..222 images past the QFS's 176 (and no texture
        # coordinates: leftovers)
        self.assertEqual(len(names), 176)
        self.assertEqual(
            sorted(textures),
            [i for i, t in enumerate(entries) if t['is_lane'] != 'lane' and t['texture_id'] < len(names)],
        )
        self.assertNotIn(219, textures)
        self.assertTrue(all(textures[i] == names[entries[i]['texture_id']] for i in textures))

    def test_a_polygon_s_texture_or_flags_change_the_chunk_of_its_block(self):
        from serializers.maps import FrdMapSerializer

        name, block, data = _read()
        serializer = FrdMapSerializer()
        before = serializer.chunk_fingerprints(data, name)
        polygon = data['polygon_blocks'][3]['polygons'][4]['data']['data'][0]
        polygon['tex_id'] += 1
        after_texture = serializer.chunk_fingerprints(data, name)
        polygon['flags'] ^= 0x10
        after_flags = serializer.chunk_fingerprints(data, name)
        for after in (after_texture, after_flags):
            self.assertEqual([i for i, (x, y) in enumerate(zip(before, after)) if x != y], [3])
        self.assertNotEqual(after_texture[3], after_flags[3])
        # the texture coordinates of an entry: every block
        data['texture_blocks'][0]['corners'][0] += 0.5
        self.assertTrue(all(x != y for x, y in zip(after_flags, serializer.chunk_fingerprints(data, name))))

    def test_lights_and_sounds_are_the_blocks_sources(self):
        name, block, data = _read()
        lights = block.spatial_handles(data, 'light')
        self.assertEqual(len(lights), sum(len(b['lightsrc']) for b in data['blocks']))
        b, k = (int(x) for x in lights[0]['id'].split('/'))
        x, y, z = lights[0]['position']
        apply_spatial_moves(
            name, block, data, 'light', [{'id': lights[0]['id'], 'position': [x, y, z + 2], 'rotation': None}]
        )
        self.assertAlmostEqual(data['blocks'][b]['lightsrc'][k]['position']['y'], z + 2, places=4)
        self.assertEqual(len(block.spatial_handles(data, 'sound')), sum(len(b['soundsrc']) for b in data['blocks']))
        # the light types of the table in nfs3.exe, the sound halves of the record
        self.assertEqual(data['blocks'][b]['lightsrc'][k]['type'], 'white_dim')
        self.assertIn('random', block.spatial_handle(data, 'sound', '9/0')['label'])
        self.assertEqual(data['blocks'][9]['soundsrc'][0]['sound'], 7)

    def test_the_col_props_are_copies_of_the_global_extra_objects(self):
        name, block, data = _read()
        _, col_block, col = _read(COL)
        descriptions = next(e for e in col['extrablocks'] if e['type'] == 'prop_descriptions')['data_records']['data']
        props = next(e for e in col['extrablocks'] if e['type'] == 'props_7')['data_records']['data']
        xobj = data['extraobject_blocks'][-1][0]
        model = descriptions[props[0]['prop_descr_idx']]
        self.assertEqual([v['position'] for v in model['vertices']], xobj['vertices'])
        self.assertEqual([v['shading'] for v in model['vertices']], xobj['vertex_shading'])
        self.assertEqual([p['vertices'] for p in model['polygons']], [p['vertices'] for p in xobj['polygons']])
        frames = props[0]['position']['data']['frames']
        self.assertEqual([f['position'] for f in frames], [f['pt'] for f in xobj['data']['data']['animdata']])

    def test_a_col_prop_moves_with_all_its_keyframes(self):
        folder = _track_folder(self)
        name, block, data = require_file(os.path.join(folder, 'TR00.FRD'))
        col_id = block.spatial_edit_resource(name, 'col_prop')
        (_, col_block, col), _ = require_resource(col_id)
        handle = col_block.spatial_handles(col, 'col_prop')[0]
        frames = next(e for e in col['extrablocks'] if e['type'] == 'props_7')['data_records']['data'][0]
        frames = frames['position']['data']['frames']
        before = [dict(f['position']) for f in frames]
        x, y, z = handle['position']
        apply_spatial_moves(
            col_id, col_block, col, 'col_prop', [{'id': '0', 'position': [x + 4, y, z], 'rotation': None}]
        )
        self.assertTrue(all(abs(f['position']['x'] - b['x'] - 4) < 1e-3 for f, b in zip(frames, before)))
        self.assertEqual([f['position']['z'] for f in frames], [b['z'] for b in before])

    def test_a_record_whose_type_changed_alone_has_no_handle(self):
        # its data is still of its old type until it is filled in again: no handle, the others still there
        name, block, data = _read()
        handles = block.spatial_handles(data, 'prop')
        data['extraobject_blocks'][0][0]['cross_type'] = 3  # a static object's data has no keyframes
        self.assertEqual(len(block.spatial_handles(data, 'prop')), len(handles) - 1)
        _, col_block, col = _read(COL)
        props = next(e for e in col['extrablocks'] if e['type'] == 'props_7')['data_records']['data']
        col_handles = col_block.spatial_handles(col, 'col_prop')
        props[0]['type'] = 'special_prop'
        self.assertEqual(len(col_block.spatial_handles(col, 'col_prop')), len(col_handles) - 1)

    def test_the_col_props_draw_no_texture_of_their_own(self):
        # the FRD draws their models (the global extra objects): "Edit texture" of a COL prop offers nothing
        folder = _track_folder(self)
        name, block, data = require_file(os.path.join(folder, 'TR00.FRD'))
        col_id = block.spatial_edit_resource(name, 'col_prop')
        (_, col_block, col), _ = require_resource(col_id)
        self.assertEqual(col_block.spatial_textures(col, 'col_prop', ['0', '1'], col_id), [])

    def test_road_points_are_the_slices_of_the_col_file_next_to_the_track(self):
        folder = _track_folder(self)
        name, block, data = require_file(os.path.join(folder, 'TR00.FRD'))
        col_id = block.spatial_edit_resource(name, 'road_point')
        self.assertTrue(col_id.endswith('TR00.COL'))
        (_, col_block, col), _ = require_resource(col_id)
        handles = col_block.spatial_handles(col, 'road_point', [1])
        self.assertEqual([h['id'] for h in handles], [str(s) for s in range(8, 16)])
        # a moved slice: the vectors of it and of the one before look along the road again
        x, y, z = handles[2]['position']
        changes, moved = apply_spatial_moves(
            col_id, col_block, col, 'road_point', [{'id': '10', 'position': [x + 3, y, z], 'rotation': None}]
        )
        self.assertTrue(all(c['id'].startswith(col_id) for c in changes))
        slices = next(e['data_records']['data'] for e in col['extrablocks'] if e['type'] == 'collision_data')
        for s in (9, 10):
            a, b = slices[s]['position'], slices[s + 1]['position']
            to_next = {c: b[c] - a[c] for c in 'xyz'}
            forward = slices[s]['forward']
            self.assertGreater(sum(forward[c] * to_next[c] for c in 'xyz') / _length(to_next) / _length(forward), 0.99)
            # right is across the road, the normal up
            self.assertLess(abs(sum(forward[c] * slices[s]['right'][c] for c in 'xyz')), 0.05)
            self.assertGreater(slices[s]['normal']['y'], 0.9)
        self.assertAlmostEqual(moved[0]['position'][0], x + 3, places=3)


class TestNfs3TrackAiLine(unittest.TestCase):
    def _speeds(self, slices: int = SLICES):
        folder = _track_folder(self, slices)
        name, block, data = require_file(os.path.join(folder, 'TR00.FRD'))
        speeds_id = block.spatial_edit_resource(name, 'ai_line')
        self.assertTrue(speeds_id.endswith('SPEEDSF.BIN'))
        (_, speeds_block, speeds), _ = require_resource(speeds_id)
        return speeds_id, speeds_block, speeds

    def test_a_point_moved_across_the_road_takes_the_nearest_lane(self):
        from serializers.maps import nfs3_lane_offset

        speeds_id, speeds_block, speeds = self._speeds()
        handles = speeds_block.spatial_handles(speeds, 'ai_line', [1])
        self.assertEqual([h['id'] for h in handles], [str(s) for s in range(8, 16)])
        col = require_file(COL)[2]
        record = next(e for e in col['extrablocks'] if e['type'] == 'collision_data')['data_records']['data'][10]
        right = record['right']
        length = _length(right)
        # 1.2 x the right lane width to the right of the slice centre: the middle of lane 8 is the nearest
        offset = 1.2 * record['right_lane_width']
        target = {c: record['position'][c] + right[c] / length * offset for c in 'xyz'}
        changes, moved = apply_spatial_moves(
            speeds_id,
            speeds_block,
            speeds,
            'ai_line',
            [{'id': '10', 'position': [target['x'], target['z'], target['y']], 'rotation': None}],
        )
        self.assertEqual(speeds['lanes'][10]['lane'], 8)
        self.assertEqual([c['id'].split('__')[-1] for c in changes], ['lanes/10/lane'])
        # the handle in the middle of lane 8
        middle = nfs3_lane_offset(record, 8, against_edges=True)
        self.assertAlmostEqual(moved[0]['position'][0], record['position']['x'] + right['x'] / length * middle, 3)

    def test_an_even_slice_count_has_the_lanes_one_byte_early(self):
        from resources.eac.maps.nfs3_spatial import nfs3_lane_place

        self.assertEqual(nfs3_lane_place(959, 0), ('lanes', 0))
        self.assertEqual(nfs3_lane_place(958, 0), ('speeds', 479))
        self.assertEqual(nfs3_lane_place(958, 5), ('lanes', 4))
        # a file of another slice count than the COL's: no handles
        speeds_id, speeds_block, speeds = self._speeds(958)
        self.assertEqual(speeds_block.spatial_handles(speeds, 'ai_line'), [])


class TestNfs3TrackChunkExport(unittest.TestCase):
    def test_chunks_are_written_when_out_of_date_with_the_track_files(self):
        folder = _track_folder(self)
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out, True)
        name, block, data = require_file(os.path.join(folder, 'TR00.FRD'), lazy=False)
        result = get_serializer(block, data).serialize_chunks(data, out, name, block, [0, 1])
        self.assertEqual(result['chunk_count'], len(data['blocks']))
        self.assertTrue(os.path.isfile(os.path.join(out, 'terrain_chunk_0.obj')))
        # no HRZ, SKY.FSH or SFX.FSH next to it: no sky, no lane textures
        self.assertEqual(
            sorted(os.path.basename(f) for f in result['files']),
            ['collision.json', 'track_ai.json', 'track_route.json', 'track_shading.json'],
        )
        # the animated texture of TR00's block objects (4 frames of 3 sim ticks), its own material
        with open(os.path.join(out, 'track_shading.json')) as f:
            shading = json.load(f)
        self.assertEqual(
            shading['animations'], {'0168@a4x3': {'fps': 64 / 3, 'frames': ['0168', '0169', '0170', '0171']}}
        )
        self.assertIsNone(shading['fog'])
        self.assertIsNone(shading['sky'])
        with open(os.path.join(out, 'track_route.json')) as f:
            route = json.load(f)
        # the slices of the COL, with what the area draws
        self.assertEqual(len(route['points']), sum(len(b['positions']) for b in data['blocks']))
        self.assertIn('right_border', route['points'][0])
        # the props of a block are dummies with the `xobj` the GUI finds them by
        with open(os.path.join(out, 'terrain_chunk_0_extra.json')) as f:
            dummies = json.load(f)['dummies']
        self.assertIn('0/0', [d['properties'].get('xobj') for d in dummies])
        # the light sources are dummies with their type's settings, the animated texture a material of its block
        get_serializer(block, data).serialize_chunks(data, out, name, block, [22, 69])
        with open(os.path.join(out, 'terrain_chunk_69_extra.json')) as f:
            lights = [d['properties'] for d in json.load(f)['dummies'] if d['properties'].get('type') == 'light']
        self.assertEqual(len(lights), len(data['blocks'][69]['lightsrc']))
        self.assertIn(
            {'is_prop': True, 'type': 'light', 'light_type': 'bright_red_blinking', 'color': '#ff0000', 'alpha': 1.0}
            | {'size': 3.125, 'blink_bit': 6, 'blink_phase': 0},
            lights,
        )
        with open(os.path.join(out, 'terrain_chunk_22.obj')) as f:
            self.assertIn('usemtl 0168@a4x3', f.read())
        # an edit of block 1 makes block 1's file out of date only
        fingerprints = {i: c['fingerprint'] for i, c in result['chunks'].items()}
        data['blocks'][1]['vertices'][0]['y'] += 1
        again = get_serializer(block, data).serialize_chunks(data, out, name, block, [0, 1])
        self.assertEqual([i for i in (0, 1) if again['chunks'][i]['fingerprint'] != fingerprints[i]], [1])

    def test_the_track_shading_has_the_textures_fog_slices_and_sky_of_the_game(self):
        folder = _track_folder(self)
        shutil.copy('test/golden_corpus/TR000.QFS', os.path.join(folder, 'TR000.QFS'))
        shutil.copy('test/samples/NFS3_3TR00.HRZ', os.path.join(folder, '3TR00.HRZ'))
        for name in ('TR000.QFS', '3TR00.HRZ'):
            self.addCleanup(clear_file_cache, os.path.join(folder, name))
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out, True)
        name, block, data = require_file(os.path.join(folder, 'TR00.FRD'), lazy=False)
        result = get_serializer(block, data).serialize_chunks(data, out, name, block, [10])
        with open(next(f for f in result['files'] if f.endswith('track_shading.json'))) as f:
            shading = json.load(f)
        self.assertEqual((shading['format_version'], shading['scale']), (1, 1))
        # by the flags of the texture blocks: 2 the <additive> images, 4 drawn back to front after the opaque ones
        self.assertEqual(shading['textures']['0021'], 'additive')
        self.assertEqual(shading['textures']['0031'], 'translucent')
        self.assertNotIn('0077', shading['textures'])
        # the HRZ's fog and its regions, any region holding the slice counts (Hrz_FogAtSlice 0x478e10)
        fog = shading['fog']
        self.assertEqual((fog['color'], fog['density'], fog['horizon']), ([134, 134, 140], 5, 0.7))
        self.assertEqual(
            fog['regions'][1],
            {'start': 200, 'center': 250, 'end': 300, 'start_color': [183, 184, 190], 'center_color': [183, 184, 190]}
            | {'end_color': [134, 134, 140], 'start_density': 70, 'center_density': 40, 'end_density': 5},
        )
        self.assertTrue(fog['every_region'])
        # the COL slices
        self.assertEqual(len(shading['slices']), SLICES)
        # the sky by day: its layers of the HRZ and the QFS's strips (no SKY.FSH: no clouds, no sun)
        sky = shading['sky']
        self.assertEqual((sky['radius'], sky['clear_color']), (1500, [120, 182, 239]))
        self.assertEqual(sky['cloud'], {'mode': 'add', 'fog': True, 'offset': -100, 'height': 750})
        for image in sky['images'].values():
            self.assertTrue(os.path.isfile(os.path.join(out, image)))
        # the lanes with the highest level, their textures lin<n> of SFX.FSH
        with open(os.path.join(out, 'terrain_chunk_10.obj')) as f:
            names = [line[2:].strip() for line in f if line.startswith('o ')]
        lanes = data['polygon_blocks'][10]['polygons'][6]['data']['data']
        self.assertGreater(len(lanes), 0)
        self.assertTrue(any(n.startswith('block_10_lod0_lanes__lin') and n.endswith('@l') for n in names))
        self.assertFalse(any('_lod1_lanes' in n for n in names))

    def test_the_track_shading_is_written_again_only_after_a_change(self):
        from library.changes_service import ChangeExecutor

        folder = _track_folder(self)
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out, True)
        name, block, data = require_file(os.path.join(folder, 'TR00.FRD'), lazy=False)
        serializer = get_serializer(block, data)
        serializer.serialize_chunks(data, out, name, block, [0])
        shading_path = os.path.join(out, 'track_shading.json')
        with open(shading_path, 'w') as f:
            f.write('{}')
        serializer.serialize_chunks(data, out, name, block, [1])
        with open(shading_path) as f:
            self.assertEqual(json.load(f), {})
        ChangeExecutor.revision += 1
        serializer.serialize_chunks(data, out, name, block, [1])
        with open(shading_path) as f:
            self.assertEqual(len(json.load(f)['slices']), SLICES)

    def test_the_track_shading_is_written_again_after_another_linked_file_is_picked(self):
        from serializers.maps import NFS3_TRACK_COL

        folder = _track_folder(self)
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out, True)
        name, block, data = require_file(os.path.join(folder, 'TR00.FRD'), lazy=False)
        serializer = get_serializer(block, data)
        serializer.serialize_chunks(data, out, name, block, [0])
        shading_path = os.path.join(out, 'track_shading.json')
        with open(shading_path, 'w') as f:
            f.write('{}')
        NFS3_TRACK_COL.pick(name, '')
        self.addCleanup(NFS3_TRACK_COL.pick, name, None)
        serializer.serialize_chunks(data, out, name, block, [1])
        with open(shading_path) as f:
            self.assertIn('fog', json.load(f))

    def test_texture_kinds_and_lane_textures_follow_the_texture_blocks(self):
        from serializers.maps import nfs3_lane_texture_name, nfs3_texture_kind

        self.assertIsNone(nfs3_texture_kind({'flags': 0}))
        self.assertEqual(nfs3_texture_kind({'flags': 4}), 'translucent')
        # nfs3.exe 0x4c7790 tests the additive bit first
        self.assertEqual(nfs3_texture_kind({'flags': 6}), 'additive')
        self.assertEqual(nfs3_lane_texture_name({'is_lane': 'lane', 'texture_id': 5}), 'lin5')
        self.assertIsNone(nfs3_lane_texture_name({'is_lane': 'default', 'texture_id': 5}))

    def test_the_ai_drives_the_middles_of_the_lanes(self):
        from serializers.maps import nfs3_lane_offset, nfs3_track_ai

        record = {
            'position': {'x': 0, 'y': 0, 'z': 0},
            'right': {'x': 1, 'y': 0, 'z': 0},
            'lanes': {'left': 1, 'right': 2},
            'left_lane_width': 4.0,
            'right_lane_width': 3.0,
            'left_border': 6.0,
            'right_border': 7.0,
        }
        # lanes 6 (left), 7 and 8 (right); 5 and 9 the edges
        self.assertEqual(nfs3_lane_offset(record, 6), -2.0)
        self.assertEqual(nfs3_lane_offset(record, 8), 4.5)
        self.assertEqual(nfs3_lane_offset(record, 9, against_edges=True), 6.0)
        self.assertEqual(nfs3_lane_offset(record, 5, against_edges=True), -4.0)
        self.assertEqual(nfs3_lane_offset(record, 13), 7.0)
        col = {'extrablocks': [{'type': 'collision_data', 'data_records': {'data': [record, record, record]}}]}
        # 3 slices: two speed bytes, the lanes from byte 2 on
        ai = nfs3_track_ai(col, {'speeds': [40, 50], 'lanes': [{'lane': 8}, {'lane': 7}, {'lane': 9}]})
        self.assertEqual(ai['speeds'], [40, 40, 50])
        self.assertEqual([p['x'] for p in ai['line']['points']], [4.5, 1.5, 6.0])
        self.assertEqual(len(ai['lanes']), 3)
        self.assertTrue(all(lane['closed'] for lane in ai['lanes']))
        # without SPEEDSF.BIN: lane 7, 64 m/s
        self.assertEqual(nfs3_track_ai(col, None)['speeds'], [64, 64, 64])


class TestNfs3TrackSave(unittest.TestCase):
    def test_saving_writes_the_col_changed_with_the_track(self):
        from api.endpoints.file_api import FileAPI
        from api.endpoints.resource_api import ResourceAPI
        from library.changes_service import ChangesService

        class Socket:
            def on_append_changes(self, changes):
                pass

        folder = _track_folder(self)
        frd_path, col_path = os.path.join(folder, 'TR00.FRD'), os.path.join(folder, 'TR00.COL')
        with open(frd_path, 'rb') as f:
            frd_bytes = f.read()
        with open(col_path, 'rb') as f:
            col_bytes = f.read()
        socket, ChangesService.ws_instance = ChangesService.ws_instance, Socket()
        self.addCleanup(setattr, ChangesService, 'ws_instance', socket)
        self.addCleanup(ChangesService.clear)
        files = FileAPI(api=None)
        name = files.open_file(frd_path, update_recent_files=False)['name']
        resources = ResourceAPI(None)
        handle = resources.spatial_handles(name, 'road_point', [0])[0]
        x, y, z = handle['position']
        resources.spatial_move(name, 'road_point', [{'id': handle['id'], 'position': [x, y, z + 1], 'rotation': None}])
        # and the AI line of SPEEDSF.BIN: slice 3 to the left road edge
        point = resources.spatial_handles(name, 'ai_line', [0])[3]
        resources.spatial_move(name, 'ai_line', [{'id': '3', 'position': [-1e4, -1e4, 0], 'rotation': None}])
        self.assertNotEqual(resources.spatial_handles(name, 'ai_line', [0])[3]['position'], point['position'])
        files.save_file(frd_path)
        with open(frd_path, 'rb') as f:
            self.assertEqual(f.read(), frd_bytes)
        # the COL and SPEEDSF.BIN changed: each saved from its own tab only
        speeds_path = os.path.join(folder, 'SPEEDSF.BIN')
        with open(speeds_path, 'rb') as f:
            speeds_bytes = f.read()
        with open(col_path, 'rb') as f:
            self.assertEqual(f.read(), col_bytes)
        self.assertEqual(ChangesService.unsaved_files(), {path_to_name(col_path), path_to_name(speeds_path)})
        for path in (col_path, speeds_path):
            files.open_file(path, update_recent_files=False)
            files.save_file(path)
        self.assertEqual(ChangesService.unsaved_files(), set())
        with open(speeds_path, 'rb') as f:
            self.assertNotEqual(f.read(), speeds_bytes)
        with open(col_path, 'rb') as f:
            saved = f.read()
        self.assertEqual(len(saved), len(col_bytes))
        self.assertNotEqual(saved, col_bytes)
        clear_file_cache(col_path)
        (_, _, col) = require_file(col_path)
        slices = next(e['data_records']['data'] for e in col['extrablocks'] if e['type'] == 'collision_data')
        self.assertAlmostEqual(slices[int(handle['id'])]['position']['y'], z + 1, places=3)
        with open(os.path.join(folder, 'SPEEDSF.BIN'), 'rb') as f:
            lanes = f.read()[SLICES // 2 + 1 :]
        self.assertNotEqual(lanes[3], 0x70)
        self.assertEqual(lanes[:3] + lanes[4:], bytes([0x70] * (SLICES - 1)))
