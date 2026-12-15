import json
import math
import os
import shutil
import struct
import tempfile
import unittest

from library import require_file
from library.changes_service import ChangesService
from library.loader import clear_file_cache
from library.spatial_edit import apply_spatial_moves
from resources.blackbox.maps.nfsu import Nfsu2LocationBundle
from serializers import get_serializer
from serializers.geometries import nfsu_geometry_meshes
from serializers.maps import BlackBoxRoad
from serializers.misc.blackbox_world import NFSU2_WORLD, blackbox_world, instance_matrix, mapped_file, stream_index
from serializers.misc.blackbox_world_floor import raw_mesh_triangles, world_floor_heights
from serializers.misc.world_props import read_prop_obj

SAMPLES = os.path.join(os.path.dirname(__file__), '..', '..', 'samples')
# section N33 of NFSU2 TRACKS/STREAML4RA.BUN: its geometry pack (a terrain mesh in world coordinates), its scenery (that
# mesh) and the props scenery N13 (10 objects of meshes in the X sections), its ground topology
SECTION_SAMPLE = os.path.join(SAMPLES, 'NFSU2_N33.BUN')

N33 = 1433
# its props scenery, boundary and visible list are numbered without the drivable offset (20)
N13 = 1413


def _chunk(chunk_id: int, payload: bytes) -> bytes:
    return struct.pack('<II', chunk_id, len(payload)) + payload


def _xyz(d):
    return [d['x'], d['y'], d['z']]


class TestNfsu2World(unittest.TestCase):
    """An NFSU2 world of one section: `TRACKS/STREAML4RA.BUN` (section N33) and `TRACKS/L4RA.BUN` made for it (the
    streaming sections table with N33, its boundary and visible list), edited
    (resources/blackbox/maps/blackbox_world_spatial.py) and exported (`Nfsu2WorldSerializer`)"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.write_world()

    def write_world(self, extra: bytes = b'', location_extra: bytes = b'', props_section: bool = False):
        """The stream file (the sample and `extra` chunks of the section after it) and the location bundle (with the
        `location_extra` chunks at its end). `props_section`: the props scenery N13 and what follows it are a section
        of their own (not drivable: its number is the one N33's boundary and visible list have)"""
        tracks = os.path.join(self.temp_dir.name, 'TRACKS')
        os.makedirs(tracks, exist_ok=True)
        self.stream_path = os.path.join(tracks, 'STREAML4RA.BUN')
        shutil.copy(SECTION_SAMPLE, self.stream_path)
        with open(self.stream_path, 'ab') as f:
            f.write(extra)
        size = os.path.getsize(self.stream_path)
        self.centre = (134.4463348388672, -745.3037719726562)

        def section_record(name: bytes, number: int, offset: int, length: int, centre) -> bytes:
            return (
                name.ljust(8, b'\0')
                + struct.pack('<HBBIIIIII', number, 0, 0, 0, 1, offset, length, length, 10000 + number)
                + struct.pack('<2ffI', *centre, 102.67, 0)
                + bytes(28)
            )

        if props_section:
            # the sample's N13 scenery starts at 0xfa0 (the filler chunk before it)
            section = section_record(b'N33', N33, 0, 0xFA0, self.centre)
            section += section_record(b'N13', N13, 0xFA0, size - 0xFA0, (self.centre[0] + 50, self.centre[1]))
        else:
            section = section_record(b'N33', N33, 0, size, self.centre)
        # the boundary: a square of 400 m around the section's centre
        cx, cy = self.centre
        points = [(cx - 200, cy - 200), (cx + 200, cy - 200), (cx + 200, cy + 200), (cx - 200, cy + 200)]
        boundary = struct.pack('<IIhh', 11, 11, N13, len(points))
        boundary += struct.pack('<6f', cx - 200, cy - 200, cx + 200, cy + 200, cx, cy)
        boundary += b''.join(struct.pack('<2f', *p) for p in points)
        sections = [N13, N33]
        visible_list = struct.pack('<IIhHIi', 11, 11, N13, 0, 0, len(sections))
        visible_list += struct.pack('<72h', *sections, *[0] * (72 - len(sections)))
        visible = _chunk(
            0x80034150,
            _chunk(0x34151, struct.pack('<IIHH', 20, 1, N13, 0))
            + _chunk(0x34152, boundary)
            + _chunk(0x34153, visible_list),
        )
        self.location_path = os.path.join(tracks, 'L4RA.BUN')
        self.location_bytes = _chunk(0x34110, section) + visible + location_extra
        with open(self.location_path, 'wb') as f:
            f.write(self.location_bytes)
        self.location_id, self.block, self.data = require_file(self.location_path)

    def tearDown(self):
        ChangesService.clear()
        for path in (self.location_path, self.stream_path):
            clear_file_cache(path)
        self.temp_dir.cleanup()

    def world(self):
        return blackbox_world(self.data, self.stream_path, NFSU2_WORLD)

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
        self.assertIsInstance(self.block, Nfsu2LocationBundle)
        visible = next(c['data'] for c in self.data['chunks'] if c['data'].get('chunk_id') == 0x80034150)
        sub = {x['data']['chunk_id']: x['data'] for x in visible['sub_chunks']}
        self.assertEqual(sub[0x34151]['section_number_offset'], 20)
        self.assertEqual(sub[0x34152]['boundaries'][0]['section_number'], N13)
        self.assertEqual(len(sub[0x34152]['boundaries'][0]['points']), 4)
        visible_list = sub[0x34153]['lists'][0]
        self.assertEqual(visible_list['sections'][: visible_list['num_sections']], [N13, N33])
        (name, block, data) = require_file(self.location_path, lazy=False)
        self.assertEqual(block.pack(data, name=name), self.location_bytes)

    def test_stream_index_should_list_the_meshes_with_their_headers(self):
        index = stream_index(self.stream_path, NFSU2_WORLD)
        (_, _, stream) = require_file(self.stream_path)
        self.assertEqual(len(index.meshes), 1)
        for mesh_id, entries in index.meshes.items():
            for entry in entries:
                descriptor = stream['chunks'][entry.pack]['data']['chunks'][entry.index]['data']
                header = next(x['data'] for x in descriptor['sub_chunks'] if x['data'].get('chunk_id') == 0x134011)
                self.assertEqual(header['mesh_id'], mesh_id)
                self.assertEqual(header['mesh_name'], entry.name)
                self.assertEqual(header['unk7'], entry.triangles)
                self.assertAlmostEqual(header['nfsu2_volume_density'][0], entry.volume, places=1)
                self.assertAlmostEqual(header['nfsu2_volume_density'][1], entry.density, places=6)
                self.assertEqual(_xyz(header['bounding_box_min']['vector']), list(entry.box_min))

    def test_world_should_have_the_section_with_its_props_scenery_as_its_chunk(self):
        world = self.world()
        self.assertEqual([(c.name, c.number, sorted(c.sceneries)) for c in world.chunks], [('N33', N33, [N13, N33])])
        objects = list(world.chunk_objects(0))
        self.assertEqual(len(objects), 12)
        # the terrain: its own mesh, in world coordinates (flag 0x100); the props: meshes of the X sections, none here
        drawn = [world.object_meshes(info, 0) for _, _, _, info in objects]
        self.assertEqual([m[0] is not None for m in drawn], [True] + [False] * 11)
        self.assertEqual(len(drawn[0]), 3)
        self.assertTrue(objects[0][2]['flags'] & 0x100)
        self.assertEqual(world.boundary_number(0), N13)
        position = world.chunk_position(0)
        self.assertEqual(position[:2], [struct.unpack('<f', struct.pack('<f', x))[0] for x in self.centre])

    def test_sky_should_be_the_dome_mesh_with_the_textures_of_the_sky_codes_times(self):
        # the sample has no SKYDOME: its terrain mesh stands in for the dome (slot 0 of the first instance)
        from dataclasses import replace

        from serializers.blackbox_world import BlackBoxWorldSerializer
        from serializers.geometries import bin_hash
        from serializers.misc.blackbox_world import NFSU2_SKY

        mesh_id = next(iter(stream_index(self.stream_path, NFSU2_WORLD).meshes))
        game = replace(NFSU2_WORLD, sky=replace(NFSU2_SKY, mesh_id=mesh_id), undrawn_mesh_ids=frozenset({mesh_id}))
        world = blackbox_world(self.data, self.stream_path, game)
        mesh, _, _ = world.sky()
        sky = BlackBoxWorldSerializer._sky_json(world)
        hex_name = lambda name: f'{bin_hash(name):08x}'
        # the dome's prop, named by its mesh
        self.assertEqual(sky['mesh'], world.index.prop_names()[mesh.key])
        self.assertEqual(world.index.prop_entry(sky['mesh']), mesh)
        # centred on the camera: no place of its own
        self.assertIsNone(sky['matrix'])
        self.assertEqual(sky['replaced'], [hex_name('SKY_SUNRISE_A'), hex_name('SKY_SUNRISE_A_CAP')])
        self.assertEqual(sky['times']['night'], [hex_name('SKY_NIGHT_A'), hex_name('SKY_NIGHT_A_CAP')])
        self.assertEqual(list(sky['times']), ['sunrise', 'night', 'sunset'])
        self.assertEqual(sky['default'], 'sunrise')
        # the times' textures are written with the dome's mesh, no other mesh's
        self.assertEqual(len(BlackBoxWorldSerializer._sky_textures(world, [mesh.key])), 6)
        self.assertEqual(BlackBoxWorldSerializer._sky_textures(world, ['0_0']), set())

    def test_fog_data_maps_should_be_read_written_back_and_given_to_the_layout(self):
        from serializers.blackbox_world import BlackBoxWorldSerializer
        from serializers.geometries import bin_hash
        from serializers.misc.blackbox_world import data_map

        def fog_map(name, records):
            # a quad tree over (0, 0)..(100, 100): the root, its west half's leaf (record 1), the east one's (record 0)
            header = struct.pack('<I4f4I', bin_hash(name), 0, 0, 100, 100, 3, len(records), 32, 8)
            nodes = struct.pack('<12B', 1, 1, 2, 2, 0, 1, 0, 0, 0, 0, 0, 0)
            payload = (
                _chunk(0x3B602, header)
                + _chunk(0x3B603, struct.pack('<8I', *[0] * 8))
                + _chunk(0x3B604, struct.pack('<8I', *range(0, 32, 4)))
                + _chunk(0x3B605, b''.join(struct.pack('<8f', *r) for r in records))
                + _chunk(0x3B607, nodes)
            )
            return _chunk(0x8003B601, payload)

        day = [[0.5, 200, 128, 128, 128, 0.75, 0.1, 1.0], [0.25, 50, 98, 97.75, 125, 0.5, 0.1, 1.5]]
        night = [[0.5, 200, 128, 128, 128, 0.75, 0.1, 1.0], [0.75, 100, 10, 20, 30, 0.5, 0.1, 1.5]]
        maps = _chunk(0x8003B600, fog_map('Normal Fog', day) + fog_map('Night Normal Fog', night))
        clear_file_cache(self.stream_path)
        clear_file_cache(self.location_path)
        self.write_world(location_extra=maps)
        (name, block, data) = require_file(self.location_path, lazy=False)
        self.assertEqual(block.pack(data, name=name), self.location_bytes)
        fog = data_map(data, 'Normal Fog')
        self.assertEqual(fog['bounds'], [0, 0, 100, 100])
        self.assertEqual(fog['nodes'], [[1, 1, 2, 2], [0, 1, 0, 0], [0, 0, 0, 0]])
        self.assertEqual(fog['records'][1], [0.25, 50, 98, 97.75, 125, 0.5, 0.1, 1.5])
        self.assertIsNone(data_map(data, 'Rain'))
        layout = BlackBoxWorldSerializer._fog_json(self.world())
        self.assertEqual(layout['night']['records'][1][:2], [0.75, 100])

    def test_scenery_groups_should_list_the_instances_of_their_overrides(self):
        # an override of instance 3 of the props scenery N13 and one of a scenery the stream file lacks, the group
        # FREE_ROAM listing both
        overrides = struct.pack('<HHHBB', N13, 3, 0x10, 1, 0) + struct.pack('<HHHBB', 4242, 0, 0x10, 1, 0)
        name = b'FREE_ROAM'.ljust(32, b'\0')
        group = struct.pack('<II', 0, 0) + name + struct.pack('<III', 0x1234, 0, 2) + struct.pack('<HH', 0, 1)
        clear_file_cache(self.stream_path)
        clear_file_cache(self.location_path)
        self.write_world(location_extra=_chunk(0x34107, overrides) + _chunk(0x34108, group))
        world = self.world()
        top = next(t for t, n in world.number_of_scenery.items() if n == N13)
        self.assertEqual(world.scenery_groups(), {'FREE_ROAM': [f'{top}/3']})
        from serializers.blackbox_world import BlackBoxWorldSerializer

        self.assertEqual(
            BlackBoxWorldSerializer()._layout_json(world, self.location_id, '')['groups'], {'FREE_ROAM': [f'{top}/3']}
        )

    def test_empty_scenery_overrides_and_groups_should_be_read_written_back_and_exported(self):
        # TRACKS/L4RR.BUN: both chunks empty
        clear_file_cache(self.stream_path)
        clear_file_cache(self.location_path)
        self.write_world(location_extra=_chunk(0x34107, b'') + _chunk(0x34108, b''))
        (name, block, data) = require_file(self.location_path, lazy=False)
        chunks = {c['data']['chunk_id']: c['data'] for c in data['chunks']}
        self.assertEqual(chunks[0x34107]['overrides'], [])
        self.assertEqual(chunks[0x34108]['groups'], [])
        self.assertEqual(block.pack(data, name=name), self.location_bytes)
        self.assertEqual(self.world().scenery_groups(), {})
        serializer = get_serializer(self.block, self.data)
        with tempfile.TemporaryDirectory() as out:
            result = serializer.serialize_chunks(self.data, out, self.location_id, self.block, [0])
            with open(next(f for f in result['files'] if f.endswith('world_layout.json'))) as f:
                self.assertEqual(json.load(f)['groups'], {})

    def test_location_chunks_left_raw_should_read_as_none(self):
        from serializers.misc.blackbox_world import DATA_MAPS_CHUNK, BlackBoxWorld, data_map

        # a sections table or data maps chunk of a layout its block does not take (`matches_chunk`) stays raw
        raw = lambda chunk_id: {'data': {'chunk_id': chunk_id, 'chunk_length': 4, 'payload': b'\0' * 4}}
        location = {'chunks': [raw(NFSU2_WORLD.sections_chunk), raw(DATA_MAPS_CHUNK)]}
        self.assertEqual(BlackBoxWorld(location, self.stream_path, NFSU2_WORLD).sections, [])
        self.assertIsNone(data_map(location, 'Normal Fog'))

    def test_light_flares_should_be_read_written_back_and_exported_with_their_section(self):
        base = os.path.getsize(SECTION_SAMPLE)

        def aligned(chunk_id: int, payload: bytes, at: int) -> bytes:
            filler = -(at + 8) % 16
            return struct.pack('<II', chunk_id, filler + len(payload)) + b'\x11' * filler + payload

        header = struct.pack('<IIi', 3, 3, 3) + bytes(0x24)
        header += struct.pack('<4f4f', 100, 200, 30, 0, 101, 201, 31, 0) + struct.pack('<HHI', 1, 0, N13) + bytes(8)
        header_chunk = aligned(0x135101, header, base + 8)
        flare = struct.pack('<IIII3ff3fBBh', 0, 0, 0x1234, 0xFFFFFF, 100.5, 200.5, 30.5, 999.0, 0, 0, -1, 9, 2, N13)
        flares_chunk = aligned(0x135102, flare, base + 8 + len(header_chunk))
        clear_file_cache(self.stream_path)
        clear_file_cache(self.location_path)
        self.write_world(_chunk(0x80135100, header_chunk + flares_chunk))
        (name, block, stream) = require_file(self.stream_path, lazy=False)
        with open(self.stream_path, 'rb') as f:
            self.assertEqual(block.pack(stream, name=name), f.read())
        world = self.world()
        flares = world.flares(0)
        self.assertEqual(len(flares), 1)
        self.assertEqual((flares[0]['type'], flares[0]['flags']), (9, 2))
        self.assertEqual(_xyz(flares[0]['position']), [100.5, 200.5, 30.5])
        from serializers.blackbox_world import BlackBoxWorldSerializer

        serializer = BlackBoxWorldSerializer()
        section = serializer._section_json(world, 0)
        pivot = world.chunk_position(0)
        self.assertEqual(section['flares'][0][:3], [round(c - pivot[k], 3) for k, c in enumerate((100.5, 200.5, 30.5))])
        self.assertEqual(section['flares'][0][3:], [9, 2, 0.0, 0.0, -1.0])
        layers = serializer._flare_layers_json(world.game.flare_layers)
        self.assertEqual(layers['9'][0]['texture'], '3394fe62')
        self.assertEqual(layers['9'][0]['size'], [30, 30])

    def terrain(self, world):
        """The positions and triangles of the sample's terrain mesh read from the stream file's bytes, and the parsed
        mesh"""
        from resources.blackbox.chunks import iter_chunks

        (entry,) = next(iter(world.index.meshes.values()))
        data = mapped_file(self.stream_path)
        start = world.index.offsets[entry.pack]
        _, length = struct.unpack_from('<II', data, start)
        chunk = list(iter_chunks(data, start + 8, start + 8 + length))[entry.index]
        positions, triangles = raw_mesh_triangles(data, chunk.offset, chunk.end)
        descriptor = world.stream['chunks'][entry.pack]['data']['chunks'][entry.index]['data']
        (mesh,) = nfsu_geometry_meshes({'chunks': [{'data': descriptor}]})
        return positions, triangles, mesh

    def assert_road_on_the_floor(self, world, positions, triangles):
        # a road over a floor triangle gets its height there
        corners = positions[triangles]
        normals = [(b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) for a, b, c in corners.tolist()]
        floor = corners[max(range(len(normals)), key=lambda k: normals[k])]
        x, y, z = floor.mean(axis=0)
        (road,) = world_floor_heights(world, [BlackBoxRoad([(x, y, None)], False)])
        self.assertAlmostEqual(road.points[0][2], z, places=3)

    def test_terrain_should_be_read_from_the_bytes_as_the_mesh_parser_reads_it(self):
        world = self.world()
        positions, triangles, mesh = self.terrain(world)
        self.assertEqual(positions.tolist(), [list(v) for v in mesh.vertices])
        parsed = sorted(tuple(t) for _, part in mesh.parts for t in part)
        self.assertEqual(sorted(tuple(t) for t in triangles.tolist()), parsed)
        self.assert_road_on_the_floor(world, positions, triangles)

    def test_terrain_of_sections_that_are_not_drivable_should_be_ground_too(self):
        # L4RG keeps most of its terrain in props sections: its roads would find no ground there
        from unittest.mock import patch

        world = self.world()
        positions, triangles, _ = self.terrain(world)
        with patch.object(type(world), 'is_drivable_section', return_value=False):
            self.assert_road_on_the_floor(world, positions, triangles)

    def test_chunk_export_should_write_the_layout_and_the_section_and_the_meshes_when_asked_for(self):
        serializer = get_serializer(self.block, self.data)
        with tempfile.TemporaryDirectory() as out:
            result = serializer.serialize_chunks(self.data, out, self.location_id, self.block, [0])
            self.assertEqual(result['chunk_count'], 1)
            with open(next(f for f in result['files'] if f.endswith('world_layout.json'))) as f:
                layout = json.load(f)
            self.assertEqual(layout['game'], 'nfsu2')
            # the GUI's export: the geometry in the same folder
            self.assertEqual(layout['geometry'], '')
            chunk = layout['chunks'][0]
            self.assertEqual((chunk['name'], chunk['drivable'], chunk['objects']), ('N33', True, 12))
            self.assertEqual(chunk['file'], 'sections/N33.json')
            self.assertEqual(len(chunk['boundary']), 4)
            # its visible list: its props scenery and itself, both this chunk
            self.assertEqual(chunk['visible'], [])
            with open(next(f for f in result['files'] if f.endswith('world_roads.json'))) as f:
                # no ROUTESL4RA/RoutesAll.bin
                self.assertEqual(json.load(f)['roads'], [])
            self.assertEqual(result['chunks'][0]['files'], [os.path.join(out, 'sections', 'N33.json')])
            with open(result['chunks'][0]['files'][0]) as f:
                section = json.load(f)
            self.assertEqual(section['objects'][0]['flags'] & 0x100, 0x100)
            self.assertEqual(section['objects'][0]['matrix'], [1, 0, 0, 0, 1, 0, 0, 0, 1])
            names = sorted({k for o in section['objects'] for k in o['props'] if k})
            self.assertEqual(names, ['TRN_CS_PROPSA_NRND_CHOP_N13'])
            self.assertGreater(section['props'][names[0]]['volume'], 0)
            self.assertEqual(section['props'][names[0]]['key'], self.world().index.prop_entry(names[0]).key)
            files = serializer.serialize_preview_asset(
                self.data, out, self.location_id, self.block, 'meshes', {'keys': names}
            )
            folder = os.path.join(out, 'props', names[0])
            self.assertEqual(
                sorted(files), [os.path.join(folder, x) for x in ('geometry.obj', 'material.mtl', 'model.json')]
            )
            with open(os.path.join(folder, 'model.json')) as f:
                model = json.load(f)
            self.assertEqual((model['game'], model['key']), ('nfsu2', section['props'][names[0]]['key']))
            self.assertTrue(all({'object', 'texture', 'effect', 'blend'} <= set(p) for p in model['parts']))
            # the OBJ: every vertex with its colour, the texture coordinates, an object per part (no normals: world
            # effect vertices of 24 bytes have none)
            positions, colors, uvs, normals, parts = read_prop_obj(os.path.join(folder, 'geometry.obj'))
            self.assertEqual(len(positions), model['vertices'])
            self.assertEqual((colors is not None, len(uvs), normals), (True, len(positions), None))
            self.assertEqual([p[0] for p in parts], [p['object'] for p in model['parts']])
            self.assertEqual(sum(len(p[2]) for p in parts), model['triangles'])
            # every part's material in the MTL (the sample's packs hold no texture: untextured)
            with open(os.path.join(folder, 'material.mtl')) as f:
                materials = [line.split()[1] for line in f if line.startswith('newmtl')]
            self.assertEqual(set(materials), {p[1] for p in parts})
            self.assertEqual(materials, ['untextured'])

    def test_conversion_should_write_the_location_json_and_the_stream_files_geometry(self):
        location = get_serializer(self.block, self.data)
        stream_id, stream_block, stream_data = require_file(self.stream_path)
        stream = get_serializer(stream_block, stream_data)
        self.assertEqual(stream.__class__.__name__, 'BlackBoxStreamSerializer')
        stream.patch_settings({'maps__add_props_to_obj': True})
        with tempfile.TemporaryDirectory() as out:
            location_folder, stream_folder = os.path.join(out, 'L4RA.BUN'), os.path.join(out, 'STREAML4RA.BUN')
            location.serialize(self.data, location_folder, self.location_id, self.block)
            stream.serialize(stream_data, stream_folder, stream_id, stream_block)
            # the location: its JSON files only, the geometry in the stream file's folder
            with open(os.path.join(location_folder, 'world_layout.json')) as f:
                layout = json.load(f)
            self.assertEqual(layout['geometry'], '../STREAML4RA.BUN/')
            self.assertEqual(sorted(os.listdir(location_folder)), ['world_layout.json', 'world_roads.json'])
            # the stream file: the sections the layout names, every prop their objects draw
            with open(os.path.join(stream_folder, 'world.json')) as f:
                world = json.load(f)
            self.assertEqual([x['file'] for x in world['sections']], [c['file'] for c in layout['chunks']])
            names = set()
            for chunk in layout['chunks']:
                with open(os.path.join(stream_folder, chunk['file'])) as f:
                    section = json.load(f)
                self.assertEqual(section['name'], chunk['name'])
                names |= {k for o in section['objects'] for k in o['props'] if k}
            self.assertEqual(sorted(os.listdir(os.path.join(stream_folder, 'props'))), sorted(names))
            # every object's prop in place: the terrain's, in world coordinates
            positions, _, _, _, parts = read_prop_obj(os.path.join(stream_folder, 'map.obj'))
            prop_positions = read_prop_obj(os.path.join(stream_folder, 'props', sorted(names)[0], 'geometry.obj'))[0]
            self.assertEqual(len(positions), len(prop_positions))
            self.assertTrue(abs(positions - prop_positions).max() < 1e-3)

    def test_stream_files_export_should_be_its_own_when_the_location_reads_another(self):
        # the location's stream file picked in the GUI (another copy, its terrain mesh renamed): the stream file's
        # export is of the stream file exported, cut by the location's table
        from serializers.maps import NFSU_TRACK_STREAM

        other = os.path.join(os.path.dirname(self.stream_path), 'STREAML4RB.BUN')
        with open(self.stream_path, 'rb') as f:
            raw = f.read()
        with open(other, 'wb') as f:
            f.write(raw.replace(b'TRN_CS_PROPSA_NRND_CHOP_N13', b'TRN_CS_PROPSA_NRND_CHOP_X99'))
        stream_id, stream_block, stream_data = require_file(self.stream_path)
        NFSU_TRACK_STREAM.pick(self.location_id, other)
        try:
            with tempfile.TemporaryDirectory() as out:
                get_serializer(stream_block, stream_data).serialize(stream_data, out, stream_id, stream_block)
                props = os.listdir(os.path.join(out, 'props'))
        finally:
            NFSU_TRACK_STREAM.pick(self.location_id, None)
            clear_file_cache(other)
        self.assertEqual(props, ['TRN_CS_PROPSA_NRND_CHOP_N13'])

    def test_exports_from_several_threads_should_write_whole_files(self):
        import threading
        from PIL import Image

        serializer = get_serializer(self.block, self.data)
        with tempfile.TemporaryDirectory() as out:
            result = serializer.serialize_chunks(self.data, out, self.location_id, self.block, [0])
            with open(result['chunks'][0]['files'][0]) as f:
                keys = sorted({k for o in json.load(f)['objects'] for k in o['props'] if k})
            errors = []

            def export(asset: bool):
                try:
                    if asset:
                        serializer.serialize_preview_asset(
                            self.data, out, self.location_id, self.block, 'meshes', {'keys': keys}
                        )
                    else:
                        serializer.serialize_chunks(self.data, out, self.location_id, self.block, [0])
                except Exception as e:
                    errors.append(e)

            threads = [threading.Thread(target=export, args=(k % 2 == 0,)) for k in range(6)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(errors, [])
            files = [os.path.join(root, name) for root, _, names in os.walk(out) for name in names]
            self.assertFalse([f for f in files if f.endswith('.tmp')])
            for file_path in files:
                if file_path.endswith('.json'):
                    with open(file_path) as f:
                        json.load(f)
                elif file_path.endswith('.png'):
                    with Image.open(file_path) as image:
                        image.load()

    def test_turned_object_of_a_mesh_in_world_coordinates_should_get_a_matrix_keeping_its_pivot(self):
        handle = self.handles('object')[0]
        self.assertEqual(handle['details']['slots'], ['Full detail', 'Lower detail', 'Reflections'])
        (_, _, instance, _) = list(self.world().chunk_objects(0))[0]
        turn = [0.0, 0.0, math.sin(math.pi / 8), math.cos(math.pi / 8)]
        _, back = self.move('object', handle, handle['position'], turn)
        self.assertFalse(instance['flags'] & 0x100)
        for k in range(3):
            self.assertAlmostEqual(back['position'][k], handle['position'][k], places=2)
        rows, _ = instance_matrix(instance, NFSU2_WORLD)
        self.assertAlmostEqual(rows[0][0], math.cos(math.pi / 4), places=3)
        self.assertAlmostEqual(rows[0][1], math.sin(math.pi / 4), places=3)

    def test_turn_an_object_cannot_store_should_be_refused(self):
        # a long axis (4.24 along x, turned 45 degrees: rows of 2.13 fixed point within +-4) turned onto x would leave
        # the +-4 the file keeps: refused instead of stored squashed
        handle = next(h for h in self.handles('object') if h['id'] == '5/1')
        (_, _, instance, _) = list(self.world().chunk_objects(0))[2]
        side = 5793 / 8192
        instance['rotation'] = [3.0, 3.0, 0.0, -side, side, 0.0, 0.0, 0.0, 1.0]
        with self.assertRaises(ValueError):
            self.move('object', handle, handle['position'], [0.0, 0.0, 0.0, 1.0])
        self.assertEqual(instance['rotation'], [3.0, 3.0, 0.0, -side, side, 0.0, 0.0, 0.0, 1.0])
        # a turn keeping every value within it (to 60 degrees) is stored
        turn = [0.0, 0.0, math.sin(math.pi / 6), math.cos(math.pi / 6)]
        self.move('object', handle, handle['position'], turn)
        rows, _ = instance_matrix(instance, NFSU2_WORLD)
        self.assertAlmostEqual(math.hypot(*rows[0]), math.hypot(3.0, 3.0), places=3)

    def test_moved_section_should_move_both_sceneries_and_its_boundary(self):
        handle = self.handles('section')[0]
        world = self.world()
        boxes = [_xyz(i['bounding_box_min']) for _, _, i, _ in world.chunk_objects(0)]
        changes, back = self.move('section', handle, [handle['position'][0] + 10, *handle['position'][1:]])
        self.assertEqual({c['id'].split('__')[0] for c in changes}, {self.location_id, world.stream_id})
        self.assertAlmostEqual(back['position'][0], handle['position'][0] + 10, places=3)
        self.assertAlmostEqual(world.sections[0]['center']['x'], self.centre[0] + 10, places=3)
        _, boundaries, _ = world.visible_sections()
        self.assertAlmostEqual(boundaries[N13]['points'][0]['x'], self.centre[0] - 190, places=3)
        for box, (_, _, instance, _) in zip(boxes, world.chunk_objects(0)):
            self.assertAlmostEqual(instance['bounding_box_min']['x'], box[0] + 10, places=3)

    def test_moved_section_that_is_not_drivable_should_keep_the_drivable_sections_boundary(self):
        # a section that is not drivable has no boundary: the drivable section N33's boundary is numbered N13, the
        # number of the props section N13 itself
        clear_file_cache(self.stream_path)
        clear_file_cache(self.location_path)
        self.write_world(props_section=True)
        world = self.world()
        props = next(k for k, chunk in enumerate(world.chunks) if chunk.name == 'N13')
        self.assertFalse(world.is_drivable_section(world.chunks[props].number))
        handle = next(h for h in self.handles('section') if h['chunk'] == props)
        changes, _ = self.move('section', handle, [handle['position'][0] + 10, *handle['position'][1:]])
        self.assertTrue(changes)
        _, boundaries, _ = world.visible_sections()
        self.assertAlmostEqual(boundaries[N13]['points'][0]['x'], self.centre[0] - 200, places=3)
        self.assertNotIn('boundaries', json.dumps([c['id'] for c in changes]))
        serializer = get_serializer(self.block, self.data)
        with tempfile.TemporaryDirectory() as out:
            result = serializer.serialize_chunks(self.data, out, self.location_id, self.block, [props])
            with open(next(f for f in result['files'] if f.endswith('world_layout.json'))) as f:
                layout = {c['name']: c for c in json.load(f)['chunks']}
        self.assertEqual(len(layout['N33']['boundary']), 4)
        self.assertIsNone(layout['N13']['boundary'])

    def topology(self):
        world = self.world()
        top = next(t for t, chunk_id in enumerate(world.index.ids) if chunk_id == 0x80034130)
        return {s['data']['chunk_id']: s['data'] for s in world.stream['chunks'][top]['data']['sub_chunks']}

    def test_moved_section_should_move_its_ground_topology_by_whole_eighths(self):
        handle = self.handles('section')[0]
        topology = self.topology()
        polygons = [(list(p['x']), list(p['y']), list(p['z']), p['z_base']) for p in topology[0x34134]['polygons']]
        origin = dict(topology[0x34131]['origin'])
        self.move('section', handle, [handle['position'][0] + 10.3, handle['position'][1] - 5.2, handle['position'][2]])
        topology = self.topology()
        self.assertEqual(topology[0x34131]['origin'], {'x': origin['x'] + 10.25, 'y': origin['y'] - 5.25})
        for (xs, ys, zs, z_base), polygon in zip(polygons, topology[0x34134]['polygons']):
            self.assertEqual(polygon['x'], [x + 10.25 for x in xs])
            self.assertEqual(polygon['y'], [y - 5.25 for y in ys])
            self.assertEqual((polygon['z'], polygon['z_base']), (zs, z_base))
        # the cells keep their polygons: the grid moved with them
        self.assertEqual(len(topology[0x34137]['cells']), 80 // 4)

    def test_turned_section_should_keep_its_topology_and_the_warnings_should_say_so(self):
        from library.edit_warnings import edit_warnings

        handle = self.handles('section')[0]
        self.assertEqual(edit_warnings(self.location_id), [])
        before = [list(p['x']) for p in self.topology()[0x34134]['polygons']]
        turn = [0.0, 0.0, math.sin(math.pi / 8), math.cos(math.pi / 8)]
        self.move('section', handle, handle['position'], turn)
        self.assertEqual([list(p['x']) for p in self.topology()[0x34134]['polygons']], before)
        warnings = edit_warnings(self.location_id)
        self.assertEqual([w['title'] for w in warnings], ['Section N33 moved'])
        self.assertIn('ground and walls', warnings[0]['detail'])
        self.assertIn('streamer barriers', warnings[0]['detail'])

    def test_moved_object_should_take_the_empty_preculler_record(self):
        world = self.world()
        handle = next(
            h
            for h in self.handles('object')
            if world.scenery_parts(int(h['id'].split('/')[0]))[1][int(h['id'].split('/')[1])]['preculler_index'] > 0
        )
        top, i = (int(x) for x in handle['id'].split('/'))
        self.move('object', handle, [handle['position'][0] + 1, *handle['position'][1:]])
        self.assertEqual(world.scenery_parts(top)[1][i]['preculler_index'], 0)

    def test_smackables_should_move_and_turn_with_their_section(self):
        # a smackable of the section after the sample: 16-aligned header (the file ends 16-aligned), one record
        matrix = [0.0, 1.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 140.0, -740.0, 100.0, 1.0]
        record = struct.pack('<IhH4sI', 0x629B3B7D, 3, 0, bytes(4), 0)
        record += (
            struct.pack('<4f', 139, -741, 99, 0) + struct.pack('<4f', 141, -739, 101, 0) + struct.pack('<16f', *matrix)
        )
        payload = b'\x11' * 8 + struct.pack('<IIHHHBB', 11, 11, N13, 0, 1, 0, 0) + record
        clear_file_cache(self.stream_path)
        clear_file_cache(self.location_path)
        self.write_world(_chunk(0x34027, payload))
        with open(self.stream_path, 'rb') as f:
            stream_bytes = f.read()
        (name, block, data) = require_file(self.stream_path, lazy=False)
        self.assertEqual(block.pack(data, name=name), stream_bytes)
        handle = self.handles('section')[0]
        pivot = handle['position']
        turn = [0.0, 0.0, math.sin(math.pi / 4), math.cos(math.pi / 4)]
        self.move('section', handle, [pivot[0] + 5, pivot[1], pivot[2]], turn)
        world = self.world()
        top = next(t for t, chunk_id in enumerate(world.index.ids) if chunk_id == 0x34027)
        moved = world.stream['chunks'][top]['data']['smackables'][0]['matrix']
        # turned a quarter about z around the pivot: its x axis (0, 1) now (-1, 0), its position too
        self.assertEqual([round(v, 4) for v in moved[:3]], [-1.0, 0.0, 0.0])
        x, y = 140.0 - pivot[0], -740.0 - pivot[1]
        self.assertAlmostEqual(moved[12], pivot[0] + 5 - y, places=2)
        self.assertAlmostEqual(moved[13], pivot[1] + x, places=2)


if __name__ == '__main__':
    unittest.main()
