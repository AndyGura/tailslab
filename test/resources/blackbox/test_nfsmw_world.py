import json
import math
import os
import shutil
import struct
import tempfile
import unittest
from unittest import mock

from api.endpoints.file_api import FileAPI
from library import require_file, require_resource
from library.changes_service import ChangesService
from library.loader import clear_file_cache
from library.spatial_edit import apply_spatial_moves
from library.utils.id import path_to_name
from resources.blackbox.maps.nfsu import NfsmwLocationBundle, NfsuChunkBundle
from serializers import get_serializer
from serializers.misc.blackbox_world import NFSMW_WORLD, blackbox_world, instance_matrix, stream_index
from serializers.misc.world_props import read_prop_obj

SAMPLES = os.path.join(os.path.dirname(__file__), '..', '..', 'samples')
# section C52 of NFSMW TRACKS/STREAML2RA.BUN: its geometry pack (2 meshes in world coordinates), its scenery (4
# instances: those meshes, and a building and a flare whose meshes are in other sections), its sound triggers
SECTION_SAMPLE = os.path.join(SAMPLES, 'NFSMW_C52.BUN')
# the road network chunk of TRACKS/L2RA.BUN cut down to a junction
ROAD_NETWORK_SAMPLE = os.path.join(SAMPLES, 'NFSMW_L2RA_ROAD_NETWORK.BUN')

C52 = 352
# its boundary and visible list are numbered without the drivable offset (40)
C52_BOUNDARY = 312


def _chunk(chunk_id: int, payload: bytes) -> bytes:
    return struct.pack('<II', chunk_id, len(payload)) + payload


def _xyz(d):
    return [d['x'], d['y'], d['z']]


class TestNfsmwWorld(unittest.TestCase):
    """An NFSMW world of one section: `TRACKS/STREAML2RA.BUN` (section C52) and `TRACKS/L2RA.BUN` made for it (the
    road network sample, the streaming sections table with C52, its boundary and visible list), edited
    (resources/blackbox/maps/blackbox_world_spatial.py) and exported (`NfsmwWorldSerializer`)"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.write_world()

    def write_world(self, extra: bytes = b''):
        """The stream file (the sample and `extra` chunks of the section after it) and the location bundle"""
        tracks = os.path.join(self.temp_dir.name, 'TRACKS')
        os.makedirs(tracks, exist_ok=True)
        self.stream_path = os.path.join(tracks, 'STREAML2RA.BUN')
        shutil.copy(SECTION_SAMPLE, self.stream_path)
        with open(self.stream_path, 'ab') as f:
            f.write(extra)
        with open(SECTION_SAMPLE, 'rb') as f:
            stream = NfsuChunkBundle().unpack_from_bytes(f.read())
        scenery = next(c['data'] for c in stream['chunks'] if c['data'].get('chunk_id') == 0x80034100)
        instances = next(x['data'] for x in scenery['sub_chunks'] if x['data']['chunk_id'] == 0x34103)['instances']
        low = [min(i['bounding_box_min'][k] for i in instances) for k in 'xy']
        high = [max(i['bounding_box_max'][k] for i in instances) for k in 'xy']
        self.centre = [(a + b) / 2 for a, b in zip(low, high)]
        size = os.path.getsize(self.stream_path)
        section = (
            b'C52'.ljust(8, b'\0')
            + struct.pack('<HBBIIIIII', C52, 0, 0, 0, 1, 0, size, size, size)
            + struct.pack('<I2ffI', 10000 + C52, *self.centre, 300.0, 0)
            + bytes(36)
        )
        # the boundary: a square of 400 m around the section's centre
        cx, cy = self.centre
        points = [(cx - 200, cy - 200), (cx + 200, cy - 200), (cx + 200, cy + 200), (cx - 200, cy + 200)]
        boundary = struct.pack('<IIhBB', 11, 11, C52_BOUNDARY, len(points), 0)
        boundary += struct.pack('<6f', cx - 200, cy - 200, cx + 200, cy + 200, cx, cy)
        boundary += b''.join(struct.pack('<2f', *p) for p in points)
        visible_list = struct.pack('<IIIhBBh2hH', 11, 11, 0, C52_BOUNDARY, 2, 2, 2, C52_BOUNDARY, C52, 0)
        visible = _chunk(
            0x80034150,
            _chunk(0x34151, struct.pack('<IIHH', 40, 1, C52_BOUNDARY, 0))
            + _chunk(0x34152, boundary)
            + _chunk(0x34153, visible_list),
        )
        self.location_path = os.path.join(tracks, 'L2RA.BUN')
        with open(ROAD_NETWORK_SAMPLE, 'rb') as f:
            road_network = f.read()
        self.location_bytes = road_network + _chunk(0x34110, section) + visible
        with open(self.location_path, 'wb') as f:
            f.write(self.location_bytes)
        self.location_id, self.block, self.data = require_file(self.location_path)
        self.stream_id = path_to_name(self.stream_path)

    def tearDown(self):
        ChangesService.clear()
        for path in (self.location_path, self.stream_path):
            clear_file_cache(path)
        self.temp_dir.cleanup()

    def world(self):
        return blackbox_world(self.data, self.stream_path, NFSMW_WORLD)

    def handles(self, kind):
        self.block.spatial_edit_resource(self.location_id, kind)
        return self.block.spatial_handles(self.data, kind)

    def move(self, kind, handle, position, rotation=None):
        self.block.spatial_edit_resource(self.location_id, kind)
        changes, handles = apply_spatial_moves(
            self.location_id,
            self.block,
            self.data,
            kind,
            [{'id': handle['id'], 'position': position, 'rotation': rotation}],
        )
        return changes, handles[0]

    def test_location_bundle_should_be_read_with_its_visible_sections_and_remain_the_same(self):
        self.assertIsInstance(self.block, NfsmwLocationBundle)
        visible = next(c['data'] for c in self.data['chunks'] if c['data'].get('chunk_id') == 0x80034150)
        sub = {x['data']['chunk_id']: x['data'] for x in visible['sub_chunks']}
        self.assertEqual(sub[0x34151]['section_number_offset'], 40)
        self.assertEqual(sub[0x34152]['boundaries'][0]['section_number'], C52_BOUNDARY)
        self.assertEqual(len(sub[0x34152]['boundaries'][0]['points']), 4)
        visible_list = sub[0x34153]['lists'][0]
        self.assertEqual(visible_list['sections'][: visible_list['num_sections']], [C52_BOUNDARY, C52])
        (name, block, data) = require_file(self.location_path, lazy=False)
        self.assertEqual(block.pack(data, name=name), self.location_bytes)

    def test_stream_index_should_list_the_meshes_with_their_headers(self):
        index = stream_index(self.stream_path, NFSMW_WORLD)
        self.assertEqual(len(index.offsets), 5)
        (_, _, stream) = require_file(self.stream_path)
        for mesh_id, entries in index.meshes.items():
            for entry in entries:
                descriptor = stream['chunks'][entry.pack]['data']['chunks'][entry.index]['data']
                header = next(x['data'] for x in descriptor['sub_chunks'] if x['data'].get('chunk_id') == 0x134011)
                self.assertEqual(header['mesh_id'], mesh_id)
                self.assertEqual(header['mesh_name'], entry.name)
                self.assertEqual(header['faces_amount'], entry.triangles)
                # the volume of the header's box and the triangles per unit of it, as NFSU2's
                self.assertAlmostEqual(header['volume_density'][0], entry.volume, places=2)
                self.assertGreater(entry.volume, 0)
                self.assertAlmostEqual(header['volume_density'][1], entry.density, places=4)
                self.assertEqual(_xyz(header['bounding_box_min']['vector']), list(entry.box_min))
        self.assertEqual(len(index.meshes), 2)

    def test_world_should_have_the_section_as_its_chunk(self):
        world = self.world()
        self.assertEqual([(c.name, c.number, list(c.sceneries)) for c in world.chunks], [('C52', C52, [C52])])
        objects = list(world.chunk_objects(0))
        self.assertEqual(len(objects), 4)
        # the building and the flare: meshes of other sections, none here
        drawn = [world.object_meshes(info, 0)[0] for _, _, _, info in objects]
        self.assertEqual([m is not None for m in drawn], [True, True, False, False])
        position = world.chunk_position(0)
        self.assertEqual(position[:2], [struct.unpack('<f', struct.pack('<f', x))[0] for x in self.centre])

    def test_chunk_export_should_write_the_layout_and_the_section_and_the_meshes_when_asked_for(self):
        serializer = get_serializer(self.block, self.data)
        with tempfile.TemporaryDirectory() as out:
            result = serializer.serialize_chunks(self.data, out, self.location_id, self.block, [0])
            self.assertEqual(result['chunk_count'], 1)
            with open(next(f for f in result['files'] if f.endswith('world_layout.json'))) as f:
                layout = json.load(f)
            chunk = layout['chunks'][0]
            self.assertEqual((chunk['name'], chunk['drivable'], chunk['objects']), ('C52', True, 4))
            self.assertEqual(len(chunk['boundary']), 4)
            # its visible list lists only itself
            self.assertEqual(chunk['visible'], [])
            with open(next(f for f in result['files'] if f.endswith('world_roads.json'))) as f:
                self.assertTrue(json.load(f)['roads'])
            with open(result['chunks'][0]['files'][0]) as f:
                section = json.load(f)
            self.assertEqual(
                [o['name'] for o in section['objects']][2:], ['XB_CityModern19_2b_00', 'XO_FlareRed_1b_00']
            )
            names = sorted({k for o in section['objects'] for k in o['props'] if k})
            self.assertEqual(len(names), 2)
            self.assertTrue(all(section['props'][k]['triangles'] for k in names))
            # nothing written of the props until asked for
            self.assertFalse(os.path.exists(os.path.join(out, 'props')))
            files = serializer.serialize_preview_asset(
                self.data, out, self.location_id, self.block, 'meshes', {'keys': names}
            )
            self.assertEqual(len(files), 6)
            folder = os.path.join(out, 'props', names[0])
            with open(os.path.join(folder, 'model.json')) as f:
                model = json.load(f)
            self.assertEqual(model['game'], 'nfsmw')
            self.assertTrue(model['parts'])
            self.assertTrue(all({'object', 'texture', 'effect', 'blend'} <= set(p) for p in model['parts']))
            # the OBJ: positions with their colours, normals, texture coordinates; the parts' triangles
            positions, colors, uvs, normals, parts = read_prop_obj(os.path.join(folder, 'geometry.obj'))
            count = model['vertices']
            self.assertEqual((len(positions), len(colors), len(uvs), len(normals)), (count,) * 4)
            self.assertEqual([p[0] for p in parts], [p['object'] for p in model['parts']])
            self.assertTrue(all(len(p[2]) and (p[2] < count).all() for p in parts))
            # NFSMW's vertex alpha (a mask of 0, 127 or 255 on most meshes): in model.json, the OBJ has RGB only; one
            # value for every vertex of this terrain mesh
            self.assertEqual(model['vertex_alpha'], 127)
            # an object moved: its section written again
            handle = self.handles('object')[2]
            self.move('object', handle, [handle['position'][0] + 1, *handle['position'][1:]])
            again = serializer.serialize_chunks(self.data, out, self.location_id, self.block, [0])
            self.assertNotEqual(again['chunks'][0]['fingerprint'], result['chunks'][0]['fingerprint'])

    def test_layout_should_offer_the_marker_flares_and_the_scenery_groups(self):
        from serializers.geometries import bin_hash

        serializer = get_serializer(self.block, self.data)
        with tempfile.TemporaryDirectory() as out:
            result = serializer.serialize_chunks(self.data, out, self.location_id, self.block, [0])
            with open(next(f for f in result['files'] if f.endswith('world_layout.json'))) as f:
                layout = json.load(f)
        # marker type + 14 of speed.exe's table 0x8f2868: HEADLIGHTGLOW, types 3..5 weighted by the facing
        layers = layout['marker_flare_layers']
        self.assertEqual(sorted(layers, key=int), [str(t) for t in range(7)])
        self.assertEqual(layers['4'][0]['texture'], f'{bin_hash("HEADLIGHTGLOW"):08x}')
        self.assertEqual((layers['4'][0]['size'], layers['4'][0]['color']), ([30, 30], [110, 10, 0, 150]))
        self.assertEqual([layers[str(t)][0]['facing'] for t in range(7)], [False] * 3 + [True] * 3 + [False])
        self.assertEqual(
            (layout['group_choices'], layout['group_default']), (['SMOKEABLE', 'SCENERY_GROUP_DOOR'], 'SMOKEABLE')
        )
        # the sample's section has no SKYDOME_XENON
        self.assertIsNone(layout['sky'])

    def test_scenery_groups_should_be_named_by_their_hashes(self):
        from serializers.geometries import bin_hash
        from serializers.misc.blackbox_world import BlackBoxWorld

        world = self.world()
        top = next(iter(world.number_of_scenery))
        number = world.number_of_scenery[top]
        location = {
            **self.data,
            'chunks': [
                *self.data['chunks'],
                {
                    'data': {
                        'chunk_id': 0x34109,
                        'groups': [
                            {'name_hash': bin_hash('SMOKEABLE'), 'overrides': [1, 0]},
                            {'name_hash': 0x12345678, 'overrides': [0]},
                        ],
                    }
                },
                {
                    'data': {
                        'chunk_id': 0x34108,
                        'overrides': [
                            {'section_number': number, 'instance_index': 2, 'flags': 0x8000},
                            {'section_number': number, 'instance_index': 3, 'flags': 0x8000},
                        ],
                    }
                },
            ],
        }
        # the groups of no known name are left out
        self.assertEqual(
            BlackBoxWorld(location, self.stream_path, NFSMW_WORLD).scenery_groups(),
            {'SMOKEABLE': [f'{top}/3', f'{top}/2']},
        )

    def test_mesh_markers_should_be_in_the_vertices_frame(self):
        from serializers.geometries import _nfsmw_mesh_markers

        transform = [0.0] * 16
        transform[12:15] = [10.0, 20.0, 1.0]
        matrix = [0.0] * 16
        matrix[12:15] = [12.0, 21.0, 4.5]
        markers = _nfsmw_mesh_markers({'transform': transform}, {'markers': [{'type': 4, 'matrix': matrix}]})
        self.assertEqual(markers, [(4, (2.0, 1.0, 3.5))])
        self.assertEqual(_nfsmw_mesh_markers({'transform': transform}, None), [])

    def test_moved_object_should_keep_its_matrix_and_shift_its_box(self):
        handle = self.handles('object')[2]
        (_, _, instance, _) = list(self.world().chunk_objects(0))[2]
        before = (_xyz(instance['position']), list(instance['rotation']), _xyz(instance['bounding_box_min']))
        changes, back = self.move('object', handle, [handle['position'][0] + 2, handle['position'][1], 5.0])
        self.assertTrue(all(c['id'].startswith(self.stream_id) for c in changes))
        self.assertAlmostEqual(back['position'][0], handle['position'][0] + 2, places=3)
        self.assertAlmostEqual(back['position'][2], 5.0, places=3)
        self.assertEqual(instance['rotation'], before[1])
        delta = [2.0, 0.0, 5.0 - handle['position'][2]]
        for k, key in enumerate('xyz'):
            self.assertAlmostEqual(instance['position'][key], before[0][k] + delta[k], places=3)
            self.assertAlmostEqual(instance['bounding_box_min'][key], before[2][k] + delta[k], places=3)

    def test_turned_object_of_a_mesh_in_world_coordinates_should_get_a_matrix_keeping_its_pivot(self):
        handle = self.handles('object')[0]
        (_, _, instance, _) = list(self.world().chunk_objects(0))[0]
        self.assertTrue(instance['exclude_flags'] & 0x200)
        turn = [0.0, 0.0, math.sin(math.pi / 8), math.cos(math.pi / 8)]
        _, back = self.move('object', handle, handle['position'], turn)
        self.assertFalse(instance['exclude_flags'] & 0x200)
        for k in range(3):
            self.assertAlmostEqual(back['position'][k], handle['position'][k], places=2)
        for k in range(4):
            self.assertAlmostEqual(back['rotation'][k], turn[k], places=3)
        rows, _ = instance_matrix(instance, NFSMW_WORLD)
        self.assertAlmostEqual(rows[0][0], math.cos(math.pi / 4), places=3)
        self.assertAlmostEqual(rows[0][1], math.sin(math.pi / 4), places=3)

    def test_cull_tree_should_hold_a_moved_object(self):
        handle = self.handles('object')[3]
        self.move('object', handle, [handle['position'][0] + 500, *handle['position'][1:]])
        world = self.world()
        top = world.chunks[0].sceneries[C52]
        _, instances, _, tree_index = world.scenery_parts(top)
        nodes = world.scenery(top)['sub_chunks'][tree_index]['data']['nodes']
        moved = instances[3]
        holders = [n for n in nodes if 3 in n['children'][: n['children_amount']]] + [nodes[0]]
        for node in holders:
            for key in 'xyz':
                self.assertLessEqual(node['bounding_box_min'][key], moved['bounding_box_min'][key])
                self.assertGreaterEqual(node['bounding_box_max'][key], moved['bounding_box_max'][key])

    def test_moved_section_should_change_both_files(self):
        handle = self.handles('section')[0]
        world = self.world()
        objects = [(_xyz(i['bounding_box_min']), dict(i['position'])) for _, _, i, _ in world.chunk_objects(0)]
        changes, back = self.move('section', handle, [handle['position'][0] + 10, *handle['position'][1:]])
        files = {c['id'].split('__')[0] for c in changes}
        self.assertEqual(files, {self.location_id, self.stream_id})
        self.assertAlmostEqual(back['position'][0], handle['position'][0] + 10, places=3)
        section = world.sections[world.chunks[0].section]
        self.assertAlmostEqual(section['center']['x'], self.centre[0] + 10, places=3)
        _, boundaries, _ = world.visible_sections()
        self.assertAlmostEqual(boundaries[C52_BOUNDARY]['points'][0]['x'], self.centre[0] - 190, places=3)
        for (box_min, position), (_, _, instance, _) in zip(objects, world.chunk_objects(0)):
            self.assertAlmostEqual(instance['bounding_box_min']['x'], box_min[0] + 10, places=3)

    def test_moved_object_should_take_the_empty_preculler_record(self):
        world = self.world()
        handle = self.handles('object')[2]
        top, i = (int(x) for x in handle['id'].split('/'))
        instance = world.scenery_parts(top)[1][i]
        instance['preculler_info_index'] = 1
        self.move('object', handle, [handle['position'][0] + 1, *handle['position'][1:]])
        self.assertEqual(instance['preculler_info_index'], 0)

    def test_smackables_should_move_with_their_section_in_the_physics_frame(self):
        from library.edit_warnings import edit_warnings

        # a smackable of the section after the sample (the file ends 16-aligned): its position (-world y, world z,
        # world x)
        record = struct.pack('<4f', 0, 0, 0, 1) + struct.pack('<4f', -self.centre[1], 100.0, self.centre[0], 1)
        record += struct.pack('<2IIIIIII', 1, 1, 2, 3, 4, 5, 0, 0)
        payload = b'\x11' * 8 + struct.pack('<IIHHHBB', 11, 11, C52 - 40, 0, 1, 0, 0) + record
        ChangesService.clear()
        clear_file_cache(self.stream_path)
        clear_file_cache(self.location_path)
        self.write_world(_chunk(0x34027, payload))
        with open(self.stream_path, 'rb') as f:
            stream_bytes = f.read()
        (name, block, data) = require_file(self.stream_path, lazy=False)
        self.assertEqual(block.pack(data, name=name), stream_bytes)
        handle = self.handles('section')[0]
        self.move('section', handle, [handle['position'][0] + 10, handle['position'][1] + 4, handle['position'][2]])
        world = self.world()
        top = next(t for t, chunk_id in enumerate(world.index.ids) if chunk_id == 0x34027)
        position = world.stream['chunks'][top]['data']['smackables'][0]['position']
        self.assertAlmostEqual(position[0], -self.centre[1] - 4, places=3)
        self.assertAlmostEqual(position[2], self.centre[0] + 10, places=3)
        self.assertEqual(position[1], 100.0)
        warnings = edit_warnings(self.location_id)
        self.assertEqual([w['title'] for w in warnings], ['Section C52 moved'])
        self.assertIn('sound triggers', warnings[0]['detail'])
        self.assertIn('road network', warnings[0]['detail'])

    def test_the_stream_file_its_objects_changed_is_saved_from_its_own_tab(self):
        file_api = FileAPI(api=None)
        opened = file_api.open_file(self.location_path, update_recent_files=False)
        (_, block, data), _ = require_resource(opened['name'])
        block.spatial_edit_resource(opened['name'], 'object')
        handle = block.spatial_handles(data, 'object')[2]
        changes, _ = apply_spatial_moves(
            opened['name'],
            block,
            data,
            'object',
            [{'id': handle['id'], 'position': [handle['position'][0] + 3, *handle['position'][1:]], 'rotation': None}],
        )
        with mock.patch.object(ChangesService, 'ws_instance', mock.Mock()):
            ChangesService.append_changes(changes)
        with open(self.stream_path, 'rb') as f:
            stream_bytes = f.read()
        file_api.save_file(self.location_path)
        # saving the location writes the location only
        with open(self.stream_path, 'rb') as f:
            self.assertEqual(f.read(), stream_bytes)
        file_api.open_file(self.stream_path, update_recent_files=False)
        file_api.save_file(self.stream_path)
        with open(self.stream_path, 'rb') as f:
            stream = NfsuChunkBundle().unpack_from_bytes(f.read())
        scenery = next(c['data'] for c in stream['chunks'] if c['data'].get('chunk_id') == 0x80034100)
        saved = next(x['data'] for x in scenery['sub_chunks'] if x['data']['chunk_id'] == 0x34103)['instances'][2]
        with open(SECTION_SAMPLE, 'rb') as f:
            original = NfsuChunkBundle().unpack_from_bytes(f.read())
        scenery = next(c['data'] for c in original['chunks'] if c['data'].get('chunk_id') == 0x80034100)
        old = next(x['data'] for x in scenery['sub_chunks'] if x['data']['chunk_id'] == 0x34103)['instances'][2]
        self.assertAlmostEqual(saved['position']['x'], old['position']['x'] + 3, places=3)
        self.assertEqual(os.path.getsize(self.stream_path), os.path.getsize(SECTION_SAMPLE))


if __name__ == '__main__':
    unittest.main()
