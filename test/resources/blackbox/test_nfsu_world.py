import json
import math
import os
import struct
import tempfile
import unittest
from io import BytesIO
from unittest.mock import patch

from library import require_file, require_resource
from library.changes_service import ChangesService
from library.loader import clear_file_cache
from library.spatial_edit import apply_spatial_moves
from library.utils.id import join_id
from resources.blackbox.maps.nfsu import NfsuTrackBundle
from resources.eac.compressions.jdlz import JdlzCompression
from serializers.misc.world_props import prop_written
from serializers import get_serializer
from serializers.blackbox_world import BLACKBOX_WORLD_FORMAT_VERSION
from serializers.maps import NFSU_TRACK_STREAM
from serializers.misc.blackbox_world import NFSU_WORLD, blackbox_world, instance_matrix

SAMPLES = os.path.join(os.path.dirname(__file__), '..', '..', 'samples')
# section B36 of NFSU TRACKS/STREAML1RA.BUN: its scenery (22 objects, int16 boxes, a cull tree), the geometry pack of
# their meshes and a texture pack
SECTION_SAMPLE = os.path.join(SAMPLES, 'NFSU_B36.BUN')

B1 = 201
B36 = 236
X99 = 2499
# where the stream file's second copy of B36 starts (X99, holding it)
X99_OFFSET = 0x5000


def _chunk(chunk_id: int, payload: bytes) -> bytes:
    return struct.pack('<II', chunk_id, len(payload)) + payload


def _section(name: str, number: int, offset: int, size: int) -> bytes:
    """A record of the streaming sections table 0x34107 (`NfsuStreamingSection`): file 1, the stream file"""
    return name.encode().ljust(8, b'\0') + struct.pack('<IIIIIII', number, 0, 1, offset, size, size, 0) + bytes(20)


class TestNfsuWorld(unittest.TestCase):
    """An NFSU race's world of two sections: `TRACKS/STREAML1RA.BUN` holding section B36 twice (once renumbered as the
    drivable section B1, once held by X99 for its own number, as the game's X99 holds the props of 85 sections) and
    `TRACKS/TRACKB1001.lzc` made for it (JDLZ: the streaming sections table, B1's boundary and visible list, the
    race's lists), edited (resources/blackbox/maps/blackbox_world_spatial.py) and exported (`NfsuWorldSerializer`)"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        tracks = os.path.join(self.temp_dir.name, 'TRACKS')
        os.makedirs(tracks)
        with open(SECTION_SAMPLE, 'rb') as f:
            section = f.read()
        # the scenery header's number (after the header's 0x11 filler to 16 bytes and 12 run time bytes)
        renumbered = bytearray(section)
        struct.pack_into('<i', renumbered, 124, B1)
        filler = X99_OFFSET - len(section)
        stream = bytes(renumbered) + _chunk(0, bytes(filler - 8)) + section
        self.stream_path = os.path.join(tracks, 'STREAML1RA.BUN')
        with open(self.stream_path, 'wb') as f:
            f.write(stream)
        table = _section('B1', B1 | 0x10000, 0, len(section)) + _section('X99', X99, X99_OFFSET, len(section))
        # B1's boundary: a square of 400 m around the objects
        self.square = [(900.0, -1600.0), (1300.0, -1600.0), (1300.0, -1200.0), (900.0, -1200.0)]
        boundary = struct.pack('<IIhh', 11, 11, B1, len(self.square))
        boundary += b''.join(struct.pack('<2f', *p) for p in self.square) + bytes(8 * (16 - len(self.square)))
        # its visible list: itself, B36 and a section no table has (X3)
        sections = [B1, B36, 2403]
        visible_list = struct.pack('<IIhHIi', 11, 11, B1, 0, 0, len(sections))
        visible_list += struct.pack('<64h', *sections, *[0] * (64 - len(sections)))
        race_list = struct.pack('<IIii', 11, 11, 1001, 1) + struct.pack('<128h', B1, *[0] * 127)
        race_loaded = struct.pack('<IIii', 11, 11, 1001, 1) + struct.pack('<8h', 2601, *[0] * 7)
        visible = _chunk(
            0x80034150,
            _chunk(0x34151, boundary)
            + _chunk(0x34152, visible_list)
            + _chunk(0x34153, race_list)
            + _chunk(0x34154, race_loaded),
        )
        self.bundle_bytes = _chunk(0x34107, table) + visible
        self.write_bundle()

    def write_bundle(self, extra: bytes = b''):
        """The race bundle (`extra` chunks after its own), compressed"""
        tracks = os.path.join(self.temp_dir.name, 'TRACKS')
        self.bundle_bytes += extra
        self.bundle_path = os.path.join(tracks, 'TRACKB1001.lzc')
        with open(self.bundle_path, 'wb') as f:
            f.write(JdlzCompression().compress(BytesIO(self.bundle_bytes), len(self.bundle_bytes)))
        self.file_id, _, _ = require_file(self.bundle_path)
        self.bundle_id = join_id(self.file_id, 'data')
        (_, self.block, self.data), _ = require_resource(self.bundle_id)

    def tearDown(self):
        ChangesService.clear()
        for path in (self.bundle_path, self.stream_path):
            clear_file_cache(path)
        self.temp_dir.cleanup()

    def world(self):
        return blackbox_world(self.data, self.stream_path, NFSU_WORLD)

    def handles(self, kind):
        self.block.spatial_edit_resource(self.bundle_id, kind)
        return self.block.spatial_handles(self.data, kind)

    def move(self, kind, handle, position, rotation=None):
        self.block.spatial_edit_resource(self.bundle_id, kind)
        changes, handles = apply_spatial_moves(
            self.bundle_id,
            self.block,
            self.data,
            kind,
            [{'id': handle['id'], 'position': position, 'rotation': rotation}],
        )
        return changes, handles[0]

    def test_race_bundle_should_be_read_with_its_visible_sections_and_remain_the_same(self):
        self.assertIsInstance(self.block, NfsuTrackBundle)
        visible = next(c['data'] for c in self.data['chunks'] if c['data'].get('chunk_id') == 0x80034150)
        sub = {x['data']['chunk_id']: x['data'] for x in visible['sub_chunks']}
        boundary = sub[0x34151]['boundaries'][0]
        self.assertEqual((boundary['section_number'], boundary['num_points']), (B1, 4))
        self.assertEqual(len(boundary['points']), 16)
        visible_list = sub[0x34152]['lists'][0]
        self.assertEqual(visible_list['sections'][: visible_list['num_sections']], [B1, B36, 2403])
        self.assertEqual(sub[0x34153]['lists'][0]['race'], 1001)
        self.assertEqual(sub[0x34154]['lists'][0]['sections'][0], 2601)
        self.assertEqual(self.block.pack(self.data), self.bundle_bytes)

    def test_world_should_split_the_scenery_x99_holds_for_another_number(self):
        world = self.world()
        self.assertEqual([(c.name, c.number) for c in world.chunks], [('B1', B1), ('B36', B36)])
        self.assertEqual(world.sections[world.chunks[1].section]['name'], 'X99')
        self.assertTrue(world.is_drivable_section(B1))
        self.assertFalse(world.is_drivable_section(B36))
        for k in range(2):
            objects = list(world.chunk_objects(k))
            self.assertEqual(len(objects), 22)
            # each chunk draws the copy of the meshes in its own section
            meshes = [m for _, _, _, info in objects for m in world.object_meshes(info, k) if m]
            self.assertTrue(meshes)
            self.assertTrue(all(world.section_of_chunk[m.pack] == world.chunks[k].section for m in meshes))
            # NFSU's definitions have no name: their first mesh's
            named = [world.definition_name(info, k) for _, _, _, info in objects if any(world.object_meshes(info, k))]
            self.assertTrue(named and all(named))
        _, boundaries, lists = world.visible_sections()
        self.assertEqual(list(boundaries), [B1])
        self.assertEqual(len(world.boundary_points(boundaries[B1])), 4)
        # the table has no centre: the objects' boxes
        position = world.chunk_position(1)
        self.assertTrue(900 < position[0] < 1300 and -1600 < position[1] < -1200)

    def test_chunk_export_should_write_the_layout_with_the_visible_list_and_the_race(self):
        serializer = get_serializer(self.block, self.data)
        with tempfile.TemporaryDirectory() as out:
            result = serializer.serialize_chunks(self.data, out, self.bundle_id, self.block, [0, 1])
            self.assertEqual(result['chunk_count'], 2)
            with open(next(f for f in result['files'] if f.endswith('world_layout.json'))) as f:
                layout = json.load(f)
            self.assertEqual(layout['game'], 'nfsu')
            b1, b36 = layout['chunks']
            self.assertEqual((b1['name'], b1['drivable'], b1['visible'], len(b1['boundary'])), ('B1', True, [1], 4))
            self.assertEqual((b36['name'], b36['holder'], b36['drivable']), ('B36', 'X99', False))
            self.assertIsNone(b1['holder'])
            self.assertEqual(layout['always'], [])
            with open(next(f for f in result['files'] if f.endswith('world_roads.json'))) as f:
                self.assertEqual(json.load(f), {'format_version': BLACKBOX_WORLD_FORMAT_VERSION, 'roads': []})
            # a bundle without track paths has no route to edit
            self.assertFalse(any(f.endswith('world_route.json') for f in result['files']))
            with open(result['chunks'][1]['files'][0]) as f:
                section = json.load(f)
            self.assertEqual(len(section['objects']), 22)
            self.assertTrue(all(len(o['pixels']) == 6 and len(o['props']) == 6 for o in section['objects']))
            names = sorted({k for o in section['objects'] for k in o['props'] if k})
            files = serializer.serialize_preview_asset(
                self.data, out, self.bundle_id, self.block, 'meshes', {'keys': names}
            )
            self.assertEqual(len(files), 3 * len(names))
            with open(os.path.join(out, 'props', names[0], 'model.json')) as f:
                model = json.load(f)
            self.assertEqual(model['game'], 'nfsu')
            self.assertTrue(all({'object', 'texture', 'effect', 'blend'} <= set(p) for p in model['parts']))

    def test_moved_object_should_keep_its_int16_box_outward_and_its_cull_tree_holding_it(self):
        handles = [h for h in self.handles('object') if h['chunk'] == 1]
        self.assertEqual(len(handles), 22)
        handle = handles[0]
        self.assertEqual(handle['details']['slots'][:4], ['Full detail', 'Detail 1', 'Detail 2', 'Detail 3'])
        world = self.world()
        (top, i, instance, _) = list(world.chunk_objects(1))[0]
        old_box = [instance['bounding_box_min'][k] for k in 'xyz'] + [instance['bounding_box_max'][k] for k in 'xyz']
        changes, back = self.move('object', handle, [handle['position'][0] + 10.4, *handle['position'][1:]])
        self.assertEqual({c['id'].split('__')[0] for c in changes}, {world.stream_id})
        self.assertAlmostEqual(back['position'][0], handle['position'][0] + 10.4, places=3)
        # the box shifted by 10.4, rounded outward to whole metres
        self.assertEqual(instance['bounding_box_min']['x'], math.floor(old_box[0] + 10.4))
        self.assertEqual(instance['bounding_box_max']['x'], math.ceil(old_box[3] + 10.4))
        self.assertIsInstance(instance['bounding_box_min']['x'], int)
        scenery = world.scenery(top)
        nodes = next(x['data']['nodes'] for x in scenery['sub_chunks'] if x['data'].get('chunk_id') == 0x34104)
        self.assertLessEqual(nodes[0]['bounding_box_min']['x'], instance['bounding_box_min']['x'])
        self.assertGreaterEqual(nodes[0]['bounding_box_max']['x'], instance['bounding_box_max']['x'])
        # the copy in B1 stays
        (_, _, other, _) = list(world.chunk_objects(0))[0]
        self.assertEqual(other['bounding_box_min']['x'], old_box[0])

    def test_moves_should_refit_the_cull_trees_in_whole_metres_and_the_stream_file_be_written(self):
        world = self.world()

        def tree(top):
            _, instances, _, tree_index = world.scenery_parts(top)
            return instances, world.scenery(top)['sub_chunks'][tree_index]['data']['nodes']

        # an object moved out of its scenery's root box, a section moved by less than a metre
        top, i, _, _ = list(world.chunk_objects(1))[0]
        handle = next(h for h in self.handles('object') if h['id'] == f'{top}/{i}')
        self.move('object', handle, [handle['position'][0] + 500.4, *handle['position'][1:]])
        section = self.handles('section')[0]
        self.move(
            'section', section, [section['position'][0] + 0.3, section['position'][1] - 0.6, section['position'][2]]
        )
        tops = sorted({t for chunk in (0, 1) for t, _, _, _ in world.chunk_objects(chunk)})
        stored = {}
        for top in tops:
            instances, nodes = tree(top)
            # the root holds every instance exactly, every node box int16 as SceneryTreeNode stores it
            for corner, pick in (('bounding_box_min', min), ('bounding_box_max', max)):
                self.assertEqual(
                    nodes[0][corner], {key: pick(instance[corner][key] for instance in instances) for key in 'xyz'}
                )
            for node in nodes:
                for corner in ('bounding_box_min', 'bounding_box_max'):
                    for key in 'xyz':
                        self.assertIsInstance(node[corner][key], int)
            stored[top] = [{c: dict(node[c]) for c in ('bounding_box_min', 'bounding_box_max')} for node in nodes]
        # the stream file written and read back with the refitted trees
        (name, file_block, file_data) = require_file(self.stream_path)
        written = file_block.pack(file_data, name=name)
        ChangesService.clear()
        clear_file_cache(self.stream_path)
        with open(self.stream_path, 'wb') as f:
            f.write(written)
        world = self.world()
        for top in tops:
            _, nodes = tree(top)
            self.assertEqual(
                [{c: node[c] for c in ('bounding_box_min', 'bounding_box_max')} for node in nodes], stored[top]
            )

    def test_moved_drivable_section_should_move_its_boundary_and_the_held_one_not(self):
        world = self.world()
        handles = self.handles('section')
        changes, back = self.move('section', handles[0], [handles[0]['position'][0] + 10, *handles[0]['position'][1:]])
        self.assertEqual({c['id'].split('__')[0] for c in changes}, {self.file_id, world.stream_id})
        _, boundaries, _ = world.visible_sections()
        points = world.boundary_points(boundaries[B1])
        self.assertEqual([(p['x'], p['y']) for p in points], [(x + 10, y) for x, y in self.square])
        # the places after the used points stay zero
        self.assertEqual(boundaries[B1]['points'][4], {'x': 0.0, 'y': 0.0})
        # the race bundle written compressed again, with the boundary moved
        (name, file_block, file_data) = require_file(self.bundle_path)
        written = file_block.pack(file_data, name=name)
        raw = JdlzCompression().uncompress(BytesIO(written), len(written))
        at = raw.index(struct.pack('<IIhh', 11, 11, B1, 4)) + 12
        self.assertEqual(struct.unpack_from('<2f', raw, at), (self.square[0][0] + 10, self.square[0][1]))
        changes, _ = self.move('section', handles[1], [handles[1]['position'][0] + 10, *handles[1]['position'][1:]])
        self.assertEqual({c['id'].split('__')[0] for c in changes}, {world.stream_id})

    def test_warnings_should_list_the_race_ground_a_moved_object_or_section_leaves(self):
        from library.edit_warnings import edit_warnings

        world = self.world()
        top, i, instance, _ = next(world.chunk_objects(0))
        low, high = instance['bounding_box_min'], instance['bounding_box_max']
        cx, cy, z = (low['x'] + high['x']) / 2, (low['y'] + high['y']) / 2, int(low['z'])
        # a quad of the race's ground inside the object's box
        xs = [round((cx + d) * 8) for d in (-0.5, 0.5, 0.5, -0.5)]
        ys = [round((cy + d) * 8) for d in (-0.5, -0.5, 0.5, 0.5)]
        polygon = struct.pack('<BBBBhh', 0, 0, 0, 0x10, z, -1) + struct.pack('<12h', *xs, *ys, *[0] * 4)
        ChangesService.clear()
        clear_file_cache(self.bundle_path)
        clear_file_cache(self.stream_path)
        self.write_bundle(_chunk(0x34132, polygon))
        world = self.world()
        self.assertEqual(edit_warnings(self.bundle_id), [])
        handle = next(h for h in self.handles('object') if h['id'] == f'{top}/{i}')
        self.move('object', handle, [handle['position'][0] + 10, *handle['position'][1:]])
        warnings = edit_warnings(self.bundle_id)
        self.assertEqual(len(warnings), 1)
        self.assertIn('1 polygon of the ground and walls inside the old boxes', warnings[0]['detail'])
        handle = self.handles('section')[0]
        self.move('section', handle, [handle['position'][0] + 10, *handle['position'][1:]])
        self.assertIn("the race's ground", edit_warnings(self.bundle_id)[0]['detail'])

    def test_turned_object_of_a_mesh_in_world_coordinates_should_get_a_matrix(self):
        world = self.world()
        objects = list(world.chunk_objects(1))
        k = next(k for k, (_, _, instance, _) in enumerate(objects) if instance['exclude_flags'] & 0x200)
        handle = next(h for h in self.handles('object') if h['id'] == f'{objects[k][0]}/{objects[k][1]}')
        turn = [0.0, 0.0, math.sin(math.pi / 8), math.cos(math.pi / 8)]
        _, back = self.move('object', handle, handle['position'], turn)
        instance = objects[k][2]
        self.assertFalse(instance['exclude_flags'] & 0x200)
        for axis in range(3):
            self.assertAlmostEqual(back['position'][axis], handle['position'][axis], places=2)
        rows, _ = instance_matrix(instance, NFSU_WORLD)
        self.assertAlmostEqual(rows[0][0], math.cos(math.pi / 4), places=3)

    def test_slot_of_a_mesh_no_file_holds_should_be_named_missing(self):
        # the games' scenery references meshes no file of theirs holds (NFSMW 491 references): drawn by no one, listed
        world = self.world()
        top, i, _, info = next(world.chunk_objects(0))
        mesh_ids = info['mesh_ids']
        slot = next(k for k, mesh_id in enumerate(mesh_ids) if not mesh_id)
        mesh_ids[slot] = 0x12345678
        self.assertIn(0x12345678, world.missing_mesh_ids(info))
        self.block.spatial_edit_resource(self.bundle_id, 'object')
        handle = next(h for h in self.block.spatial_handles(self.data, 'object') if h['id'] == f'{top}/{i}')
        self.assertEqual('12345678 (in no file of the game)', handle['details']['meshes'][slot])
        refs = self.block.spatial_models(self.data, 'object', [f'{top}/{i}'], self.bundle_id)
        missing = {r.name: r for r in refs if r.resource_id is None}
        self.assertIn('12345678', missing)
        self.assertTrue(missing['12345678'].missing)

    # the export's files of the stream file it reads

    MESH_NAME = b'XB_CT_2STORYB_2B_00'
    RENAMED = b'XB_CT_2STORYB_2B_99'

    def renamed_stream(self, path: str):
        """The stream file with B1's copy of the mesh MESH_NAME (key 3_2) named RENAMED, written to `path`"""
        with open(self.stream_path, 'rb') as f:
            stream = f.read()
        with open(path, 'wb') as f:
            f.write(stream.replace(self.MESH_NAME, self.RENAMED, 1))

    def export(self, out: str) -> dict:
        """The world editor's export of both chunks and the props of B1's objects: the layout, the names of B1's objects
        in "world_objects.json", the name in "model.json" of the prop of mesh 3_2 and its OBJ's bytes"""
        serializer = get_serializer(self.block, self.data)
        result = serializer.serialize_chunks(self.data, out, self.bundle_id, self.block, [0, 1])
        with open(result['chunks'][0]['files'][0]) as f:
            section = json.load(f)
        names = sorted({k for o in section['objects'] for k in o['props'] if k})
        serializer.serialize_preview_asset(self.data, out, self.bundle_id, self.block, 'meshes', {'keys': names})

        def read(name: str):
            with open(next(f for f in result['files'] if f.endswith(name))) as f:
                return json.load(f)

        name = next(name for name, prop in section['props'].items() if prop['key'] == '3_2')
        with open(os.path.join(out, 'props', name, 'model.json')) as f:
            mesh = json.load(f)
        with open(os.path.join(out, 'props', name, 'geometry.obj'), 'rb') as f:
            vertices = f.read()
        return {
            'layout': read('world_layout.json'),
            'objects': {name for _, name in read('world_objects.json')['chunks'][0]},
            'mesh': mesh['name'],
            'vertices': vertices,
        }

    def test_chunk_export_should_write_the_meshes_and_objects_of_another_stream_file_picked(self):
        other_path = os.path.join(self.temp_dir.name, 'TRACKS', 'STREAML1RB.BUN')
        self.renamed_stream(other_path)
        with tempfile.TemporaryDirectory() as out:
            before = self.export(out)
            self.assertEqual(before['mesh'], self.MESH_NAME.decode())
            self.assertIn(self.MESH_NAME.decode(), before['objects'])
            NFSU_TRACK_STREAM.pick(self.bundle_id, other_path)
            try:
                after = self.export(out)
            finally:
                NFSU_TRACK_STREAM.pick(self.bundle_id, None)
                clear_file_cache(other_path)
            # the same key is another file's mesh: written again, as the objects, which the GUI fetches again
            self.assertEqual(after['mesh'], self.RENAMED.decode())
            self.assertIn(self.RENAMED.decode(), after['objects'])
            self.assertNotIn(self.MESH_NAME.decode(), after['objects'])
            self.assertNotEqual(before['layout']['files_version'], after['layout']['files_version'])

    def test_object_pivot_should_follow_its_mesh_edited_in_the_stream_files_tab(self):
        from library.utils.id import path_to_name

        world = self.world()
        (top, i, instance, info) = next(o for o in world.chunk_objects(1) if world.pivot_mesh(o[3], 1) is not None)
        mesh = world.pivot_mesh(info, 1)
        handle = next(h for h in self.handles('object') if h['chunk'] == 1 and h['resource_id'].endswith(f'/{i}'))
        # the mesh edited in the stream file's tab ("Edit model"): its highest vertex 6 m up
        mesh_id = join_id(path_to_name(self.stream_path), f'chunks/{mesh.pack}/data/chunks/{mesh.index}/data')
        (_, block, data), _ = require_resource(mesh_id)
        vertex = max(block.spatial_handles(data, 'vertex'), key=lambda h: h['position'][2])
        target = [vertex['position'][0], vertex['position'][1], vertex['position'][2] + 6]
        apply_spatial_moves(mesh_id, block, data, 'vertex', [{'id': vertex['id'], 'position': target}])
        header = next(c['data'] for c in data['sub_chunks'] if c['data'].get('chunk_id') == 0x00134011)
        edited = world.pivot_mesh(info, 1)
        self.assertEqual(edited.box_max, tuple(header['bounding_box_max']['vector'][k] for k in 'xyz'))
        self.assertAlmostEqual(edited.box_max[2], mesh.box_max[2] + 6, places=2)
        # the object's handle: the centre of the edited box placed by the instance
        rows, _ = world.instance_matrix(instance)
        moved = next(h for h in self.handles('object') if h['id'] == handle['id'])
        expected = [handle['position'][axis] + 3 * rows[2][axis] for axis in range(3)]
        for axis in range(3):
            self.assertAlmostEqual(moved['position'][axis], expected[axis], places=2)

    def test_warnings_should_list_the_objects_whose_boxes_an_edited_mesh_outgrew(self):
        from library.edit_warnings import edit_warnings
        from library.utils.id import path_to_name

        world = self.world()
        (top, i, _, info) = next(o for o in world.chunk_objects(1) if world.pivot_mesh(o[3], 1) is not None)
        mesh = world.pivot_mesh(info, 1)
        mesh_id = join_id(path_to_name(self.stream_path), f'chunks/{mesh.pack}/data/chunks/{mesh.index}/data')
        (_, block, data), _ = require_resource(mesh_id)
        vertices = block.spatial_handles(data, 'vertex')
        # a vertex moved inside the mesh's box: every object's box still holds the mesh
        vertex = vertices[0]
        centre = [(a + b) / 2 for a, b in zip(mesh.box_min, mesh.box_max)]
        inside = [p + (c - p) / 2 for p, c in zip(vertex['position'], centre)]
        apply_spatial_moves(mesh_id, block, data, 'vertex', [{'id': vertex['id'], 'position': inside}])
        self.assertEqual(edit_warnings(self.bundle_id), [])
        # its highest vertex 6 m up: the object of B36 drawing this copy sticks out of its box, B1's draws the other copy
        vertex = max(vertices, key=lambda h: h['position'][2])
        target = [vertex['position'][0], vertex['position'][1], vertex['position'][2] + 6]
        apply_spatial_moves(mesh_id, block, data, 'vertex', [{'id': vertex['id'], 'position': target}])
        warnings = edit_warnings(self.bundle_id)
        self.assertEqual([w['title'] for w in warnings], [f'{mesh.name} edited: 1 object outside its box'])
        self.assertTrue(warnings[0]['detail'].startswith(f'B36: {mesh.name} (instance {i}).'))
        self.assertEqual(warnings[0]['file'], self.stream_path)
        # turned, the object's box is made again from the mesh
        handle = next(h for h in self.handles('object') if h['id'] == f'{top}/{i}')
        self.move('object', handle, handle['position'], [0.0, 0.0, math.sin(math.pi / 8), math.cos(math.pi / 8)])
        self.assertEqual(edit_warnings(self.bundle_id), [])

    def test_mesh_files_should_follow_the_stream_file_read_again(self):
        from library.utils.id import path_to_name

        with tempfile.TemporaryDirectory() as out:
            before = self.export(out)
            # mesh 3_2 edited in the stream file's tab ("Edit model"): its file follows the edit
            mesh_id = join_id(path_to_name(self.stream_path), 'chunks/3/data/chunks/2/data')
            (_, block, data), _ = require_resource(mesh_id)
            top = max(block.spatial_handles(data, 'vertex'), key=lambda h: h['position'][2])
            target = [top['position'][0], top['position'][1], top['position'][2] + 5]
            apply_spatial_moves(mesh_id, block, data, 'vertex', [{'id': top['id'], 'position': target}])
            self.assertNotEqual(self.export(out)['vertices'], before['vertices'])
            # the edit discarded: the stream file read again from the disk, the mesh's file as the file has it
            clear_file_cache(self.stream_path)
            self.assertEqual(self.export(out)['vertices'], before['vertices'])
            # the stream file changed on the disk (saved elsewhere): its meshes and objects written again
            self.renamed_stream(self.stream_path + '.new')
            os.replace(self.stream_path + '.new', self.stream_path)
            clear_file_cache(self.stream_path)
            after = self.export(out)
            self.assertEqual(after['mesh'], self.RENAMED.decode())
            self.assertIn(self.RENAMED.decode(), after['objects'])

    def test_whole_export_should_write_the_sky_domes_mesh(self):
        from serializers.geometries import bin_hash

        # MESH_NAME made the sky dome SKYDOME: the scenery gives it no model (the sky code draws it), the layout's
        # `sky` names its mesh
        with open(self.stream_path, 'rb') as f:
            stream = f.read()
        mesh_id = struct.pack('<I', bin_hash(self.MESH_NAME.decode()))
        with open(self.stream_path, 'wb') as f:
            f.write(stream.replace(mesh_id, struct.pack('<I', NFSU_WORLD.sky.mesh_id)))
        clear_file_cache(self.stream_path)
        self.assertIsNotNone(self.world().sky())
        serializer = get_serializer(self.block, self.data)
        stream_id, stream_block, stream_data = require_file(self.stream_path)
        with tempfile.TemporaryDirectory() as out:
            race, stream = os.path.join(out, 'TRACKB1001.lzc'), os.path.join(out, 'STREAML1RA.BUN')
            serializer.serialize(self.data, race, self.bundle_id, self.block)
            get_serializer(stream_block, stream_data).serialize(stream_data, stream, stream_id, stream_block)
            with open(os.path.join(race, 'world_layout.json')) as f:
                layout = json.load(f)
            self.assertEqual(layout['geometry'], '../STREAML1RA.BUN/')
            sky = layout['sky']
            # the stream file's export: the dome's prop, no object of its sections drawing it
            with open(os.path.join(stream, 'world.json')) as f:
                sections = json.load(f)['sections']
            self.assertEqual([x['file'] for x in sections], [c['file'] for c in layout['chunks']])
            for entry in sections:
                with open(os.path.join(stream, entry['file'])) as f:
                    self.assertFalse(any(sky['mesh'] in o['props'] for o in json.load(f)['objects']))
            self.assertTrue(prop_written(stream, sky['mesh']))
            self.assertFalse(os.path.exists(os.path.join(race, 'props')))

    def test_conversion_should_name_and_write_the_textures_of_the_races_own_packs(self):
        import shutil
        from serializers.blackbox_world import BlackBoxWorldSerializer

        # the race's TRACKS/TEX1001TRACK.BIN: its own textures, written by its export
        shutil.copy(
            'test/samples/NFSU_CAR_TEXTURES.BIN', os.path.join(os.path.dirname(self.bundle_path), 'TEX1001TRACK.BIN')
        )
        serializer = get_serializer(self.block, self.data)
        stream_id, stream_block, stream_data = require_file(self.stream_path)
        with tempfile.TemporaryDirectory() as out:
            race, stream = os.path.join(out, 'TRACKB1001.lzc'), os.path.join(out, 'STREAML1RA.BUN')
            serializer.serialize(self.data, race, self.bundle_id, self.block)
            with open(os.path.join(race, 'world_layout.json')) as f:
                own = json.load(f)['textures']
            self.assertEqual(len(own), 2)
            self.assertEqual(sorted(os.listdir(os.path.join(race, 'textures'))), sorted(f'{x}.png' for x in own))
            # no pack the stream file's export reads holds the textures (as a drag race's own ones): named all the
            # same, materials without an image
            with patch.object(BlackBoxWorldSerializer, '_textures', lambda *args, **kwargs: {}):
                get_serializer(stream_block, stream_data).serialize(stream_data, stream, stream_id, stream_block)
            with open(os.path.join(stream, 'world.json')) as f:
                self.assertEqual(json.load(f)['textures'], [])
            named = 0
            for name in os.listdir(os.path.join(stream, 'props')):
                with open(os.path.join(stream, 'props', name, 'model.json')) as f:
                    model = json.load(f)
                with open(os.path.join(stream, 'props', name, 'material.mtl')) as f:
                    mtl = f.read()
                for part in model['parts']:
                    if part['texture']:
                        named += 1
                        self.assertIn(f'newmtl {part["texture"]}', mtl)
                self.assertNotIn('map_Kd', mtl)
            self.assertGreater(named, 0)

    def test_stream_files_race_should_be_found_once_per_state_of_the_files(self):
        import library.loader
        from library.utils.id import path_to_name
        from serializers import blackbox_world

        parsed = []
        require = library.loader.require_resource_as

        def count(*args):
            parsed.append(args)
            return require(*args)

        stream_id = path_to_name(self.stream_path)
        with patch.object(library.loader, 'require_resource_as', count):
            first = blackbox_world._stream_location_path(stream_id)
            second = blackbox_world._stream_location_path(stream_id)
        self.assertEqual(os.path.basename(first), 'TRACKB1001.lzc')
        self.assertEqual((second, len(parsed)), (first, 1))

    def test_mesh_edited_while_the_export_parses_its_pack_should_keep_the_edit(self):
        from library.utils.id import path_to_name
        from serializers.blackbox_world import BlackBoxWorldSerializer

        serializer = get_serializer(self.block, self.data)
        mesh_id = join_id(path_to_name(self.stream_path), 'chunks/3/data/chunks/2/data')
        moved = {}
        write_mesh = BlackBoxWorldSerializer._write_prop

        def edit_meanwhile(this, *args, **kwargs):
            # "Edit model" in the stream file's tab moves a vertex of the pack the export parsed (another GUI call's
            # thread) while the export writes its meshes
            if not moved:
                (_, block, data), _ = require_resource(mesh_id)
                top = max(block.spatial_handles(data, 'vertex'), key=lambda h: h['position'][2])
                moved['position'] = [top['position'][0], top['position'][1], top['position'][2] + 5]
                moved['id'] = top['id']
                apply_spatial_moves(mesh_id, block, data, 'vertex', [{'id': top['id'], 'position': moved['position']}])
            return write_mesh(this, *args, **kwargs)

        name = self.world().index.prop_names()['3_2']
        with tempfile.TemporaryDirectory() as out, patch.object(BlackBoxWorldSerializer, '_write_prop', edit_meanwhile):
            serializer.serialize_preview_asset(self.data, out, self.bundle_id, self.block, 'meshes', {'keys': [name]})
        self.assertTrue(moved)
        (_, block, data), _ = require_resource(mesh_id)
        vertex = next(h for h in block.spatial_handles(data, 'vertex') if h['id'] == moved['id'])
        for axis in range(3):
            self.assertAlmostEqual(vertex['position'][axis], moved['position'][axis], places=3)


class TestWriteAtomically(unittest.TestCase):
    def test_file_open_without_delete_sharing_should_be_replaced_once_closed(self):
        from serializers import blackbox_world

        replace = os.replace
        attempts = []

        def replace_once_closed(source, destination):
            # Windows: the GUI's server sends the file meanwhile (open without FILE_SHARE_DELETE)
            attempts.append(destination)
            if len(attempts) < 3:
                raise PermissionError(13, 'The process cannot access the file', destination)
            replace(source, destination)

        with tempfile.TemporaryDirectory() as out:
            file_path = os.path.join(out, 'world_layout.json')
            with open(file_path, 'w') as f:
                f.write('old')
            with patch.object(blackbox_world.os, 'replace', replace_once_closed):
                blackbox_world._write_atomically(file_path, lambda temporary: open(temporary, 'w').write('new'))
            with open(file_path) as f:
                self.assertEqual(f.read(), 'new')
            self.assertEqual(os.listdir(out), ['world_layout.json'])


if __name__ == '__main__':
    unittest.main()
