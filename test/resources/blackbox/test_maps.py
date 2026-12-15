import os
import struct
import unittest
from io import BytesIO
from types import SimpleNamespace

from library import require_file
from resources.blackbox.archives import NfsuJdlzCompressedBlock
from resources.blackbox.chunks import UnknownChunk
from resources.blackbox.maps.nfsu import (
    Nfsu2WorldLightSection,
    NfsuChunkBundle,
    NfsuModelBundle,
    NfsuStreamBundle,
    NfsuTrackBundle,
)
from resources.eac.compressions.jdlz import JdlzCompression
from serializers.bitmaps import nfsu_texture_pack_textures, nfsu_texture_to_image
from serializers.geometries import nfsu_geometry_meshes
from serializers.maps import (
    BlackBoxRoad,
    NfsuWorld,
    find_nfsu_stream_file,
    nfsu2_roads,
    nfsu2_routes_path,
    nfsu_ground_heights,
    nfsu_heights_from_roads,
    nfsu_section_ranges,
    nfsu_streaming_sections,
    nfsu_track_paths,
)

SECTION = 'test/samples/NFSU_B36.BUN'


def _filler(length: int) -> bytes:
    """A filler chunk (id 0) of a payload of `length` zeros"""
    return struct.pack('<II', 0, length) + bytes(length)


def _chunk(data, key, value):
    return next(c['data'] for c in data['chunks'] if c['data'].get(key) == value)


class TestNfsuChunkBundle(unittest.TestCase):
    def test_section_should_be_read_and_remain_the_same(self):
        (name, block, data) = require_file(SECTION, lazy=False)
        # a bundle with sceneries: a stream file
        self.assertIsInstance(block, NfsuStreamBundle)
        with open(SECTION, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))

    def test_scenery_instances_should_reference_meshes_of_the_section(self):
        (_, _, data) = require_file(SECTION)
        world = NfsuWorld()
        world.collect(data)
        self.assertEqual(len(world.sceneries), 1)
        section_number, infos, instances = world.sceneries[0]
        self.assertEqual(section_number, 236)
        self.assertTrue(instances)
        for instance in instances:
            # rotation with scale
            self.assertTrue(all(-4 < x < 4 for x in instance['rotation']))
            self.assertLess(instance['info_index'], len(infos))
        # other objects use meshes of other sections (shared ones)
        self.assertTrue(any(infos[x['info_index']]['mesh_ids'][0] in world.meshes for x in instances))
        parts = world.scenery_parts(infos, instances)
        self.assertTrue(parts)
        self.assertTrue(any(texture_id in world.textures for texture_id in parts))
        for texture_id, (vertices, uvs, triangles) in parts.items():
            self.assertEqual(len(vertices), len(uvs))
            self.assertLess(triangles.max(), len(vertices))

    def test_mesh_materials_should_cover_all_triangles(self):
        (_, _, data) = require_file(SECTION)
        geometry = _chunk(data, 'header', 0x80134000)
        meshes = nfsu_geometry_meshes(geometry)
        self.assertTrue(meshes)
        for mesh in meshes:
            for _, triangles in mesh.parts:
                self.assertTrue(all(0 <= i < len(mesh.vertices) for t in triangles for i in t))

    def test_meshes_should_have_vertex_colors(self):
        (_, _, data) = require_file(SECTION)
        geometry = _chunk(data, 'header', 0x80134000)
        meshes = nfsu_geometry_meshes(geometry)
        vertices = [
            v
            for c in geometry['chunks']
            if c['data'].get('chunk_id') == 0x80134010
            for x in c['data']['sub_chunks']
            if x['data'].get('chunk_id') == 0x80134100
            for y in x['data']['sub_chunks']
            if y['data'].get('chunk_id') == 0x00134B01
            for v in y['data']['vertices']['data']
        ]
        self.assertEqual(sum(len(m.colors) for m in meshes), len(vertices))
        for mesh in meshes:
            self.assertEqual(len(mesh.colors), len(mesh.vertices))
        # ARGB stored, RGBA read: the baked lighting of the world
        argb = vertices[0]['color']
        self.assertEqual(meshes[0].colors[0], (argb & 0xFFFFFF) << 8 | argb >> 24)
        self.assertGreater(len({int(c) for m in meshes for c in m.colors}), 10)

    def test_texture_should_be_decoded(self):
        (_, _, data) = require_file(SECTION)
        textures = nfsu_texture_pack_textures(_chunk(data, 'chunk_id', 0xB3300000))
        self.assertEqual([t[0]['name'] for t in textures], ['ARC_BUILD_135'])
        info, d3d_format, image_data = textures[0]
        self.assertEqual(d3d_format, int.from_bytes(b'DXT1', 'little'))
        image = nfsu_texture_to_image(info, d3d_format, image_data)
        self.assertEqual(image.size, (128, 128))
        # a building facade: not a flat color
        self.assertGreater(len(set(image.getdata())), 100)


# the track paths and roads chunks of TRACKB1301.lzc (a drift race)
PATHS = 'test/samples/NFSU_TRACKB1301_PATHS.BUN'


class TestNfsuRacePaths(unittest.TestCase):
    def test_paths_and_roads_should_be_read_and_remain_the_same(self):
        (name, block, data) = require_file(PATHS, lazy=False)
        with open(PATHS, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))
        roads = _chunk(data, 'chunk_id', 0x00034121)['roads']
        self.assertEqual([(x['road_id'], len(x['nodes'])) for x in roads], [(1, 36), (2, 27)])
        for road in roads:
            for node in road['nodes']:
                self.assertEqual(node['road_id'], road['road_id'])
                self.assertAlmostEqual(abs(complex(node['forward']['x'], node['forward']['y'])), 1, places=3)

    def test_route_should_get_heights_of_roads(self):
        (_, _, data) = require_file(PATHS)
        route, roads = nfsu_track_paths(data)
        self.assertEqual((len(route.points), route.closed), (11, True))
        self.assertEqual([len(x.points) for x in roads], [36, 27])
        # a flat parking lot
        self.assertTrue(all(z is not None and abs(z - 0.07) < 0.01 for _, _, z in route.points))

    def test_heights_should_follow_the_road_nearest_in_height(self):
        lower = BlackBoxRoad([(0, 0, 0), (100, 0, 0)], False)
        bridge = BlackBoxRoad([(50, -50, 10), (50, 50, 10)], False)
        self.assertEqual(nfsu_heights_from_roads([(10, 1), (50, 0), (90, 0)], [lower, bridge]), [0, 0, 0])
        self.assertEqual(nfsu_heights_from_roads([(50, -40), (50, 0)], [lower, bridge]), [10, 10])
        self.assertEqual(nfsu_heights_from_roads([(0, 0)], []), [None])


# the world lights and light flares chunks of TRACKB1099.lzc (the test track): NFSU's layouts, not NFSU2's
NFSU_LIGHTS = 'test/samples/NFSU_TRACKB1099_LIGHTS.BUN'


def _aligned_chunk(chunk_id: int, payload: bytes, at: int) -> bytes:
    """A chunk written at offset `at` with the 0x11 filler aligning its payload to 16 bytes"""
    filler = -(at + 8) % 16
    return struct.pack('<II', chunk_id, filler + len(payload)) + b'\x11' * filler + payload


class TestBlackBoxLights(unittest.TestCase):
    def test_nfsu_lights_should_stay_raw_and_remain_the_same(self):
        (name, block, data) = require_file(NFSU_LIGHTS, lazy=False)
        with open(NFSU_LIGHTS, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))
        chunk_blocks = block.field_blocks_map['chunks'].child.possible_blocks
        self.assertEqual(
            [(c['data']['chunk_id'], type(chunk_blocks[c['choice_index']])) for c in data['chunks']],
            [(0x80135000, UnknownChunk), (0x80135100, UnknownChunk)],
        )

    def test_nfsu2_world_lights_should_be_read_and_remain_the_same(self):
        header = struct.pack('<IIHHI3II', 0, 0, 4, 0, 1413, 0, 0, 0, 1)
        light = struct.pack(
            '<I4BII3ff3f4fH', 0x1234, 2, 2, 2, 1, 0, 0xFFC08040, 1, 2, 3, 30, 0, 0, -1, 1, 10, 30, 0, 1433
        )
        light += b'EL_XO_StreetLightC_08'.ljust(34, b'\0')
        sub_chunks = _aligned_chunk(0x135001, header, 8)
        sub_chunks += _aligned_chunk(0x135002, bytes(16), 8 + len(sub_chunks))
        sub_chunks += _aligned_chunk(0x135003, light, 8 + len(sub_chunks))
        raw = struct.pack('<II', 0x80135000, len(sub_chunks)) + sub_chunks
        block = NfsuChunkBundle()
        data = block.unpack_from_bytes(raw, name='lights.BUN')
        self.assertEqual(raw, block.pack(data))
        (chunk,) = data['chunks']
        self.assertIsInstance(
            block.field_blocks_map['chunks'].child.possible_blocks[chunk['choice_index']], Nfsu2WorldLightSection
        )
        sub = {x['data']['chunk_id']: x['data'] for x in chunk['data']['sub_chunks']}
        self.assertEqual((sub[0x135001]['version'], sub[0x135001]['num_lights']), (4, 1))
        self.assertEqual([x['name'] for x in sub[0x135003]['lights']], ['EL_XO_StreetLightC_08'])


class TestBlackBoxSceneryGroups(unittest.TestCase):
    """The scenery groups of the location bundles (0x34108 NFSU2, 0x34109 NFSMW): records padded to 4 bytes after
    their overrides, the padding following the overrides' count"""

    def check_padding_follows_overrides(self, block, header):
        def group(overrides):
            body = header(len(overrides)) + struct.pack(f'<{len(overrides)}H', *overrides)
            return body + bytes(-len(body) % 4)

        payload = group([0, 1]) + group([2])
        raw = struct.pack('<II', block.CHUNK_ID, len(payload)) + payload
        data = block.unpack_from_bytes(raw)
        self.assertEqual(block.pack(data), raw)
        # an override added to each: the first gets padding, the second loses it
        data['groups'][0]['overrides'].append(5)
        data['groups'][1]['overrides'].append(7)
        packed = block.pack(data)
        self.assertEqual(packed[8:], group([0, 1, 5]) + group([2, 7]))
        self.assertEqual([g['overrides'] for g in block.unpack_from_bytes(packed)['groups']], [[0, 1, 5], [2, 7]])

    def test_nfsu2_group_padding_should_follow_its_overrides(self):
        from resources.blackbox.maps.nfsu import Nfsu2SceneryGroups

        self.check_padding_follows_overrides(
            Nfsu2SceneryGroups(), lambda n: bytes(8) + b'A'.ljust(32, b'\0') + struct.pack('<III', 0x1234, 0, n)
        )

    def test_nfsmw_group_padding_should_follow_its_overrides(self):
        from resources.blackbox.maps.nfsu import NfsmwSceneryGroups

        self.check_padding_follows_overrides(
            NfsmwSceneryGroups(), lambda n: bytes(8) + struct.pack('<IHHBBH', 0x1234, 0, n, 1, 0, 0)
        )


# TRACKS/ROUTESL4RB/Routes4201F.bin of NFSU2: roads of a race, one with leftover bytes after its name
NFSU2_ROUTES = 'test/samples/NFSU2_ROUTES4201F.BIN'


def _quad_mesh(name: str, x0: float, y0: float, x1: float, y1: float, z: float, facing_down: bool = False):
    import numpy as np

    triangles = [(0, 2, 1), (0, 3, 2)] if facing_down else [(0, 1, 2), (0, 2, 3)]
    return SimpleNamespace(
        name=name,
        vertices=np.array([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], dtype=np.float64),
        uvs=np.zeros((4, 2)),
        parts=[(None, np.array(triangles))],
    )


def _world(meshes) -> NfsuWorld:
    world = NfsuWorld()
    world.meshes = dict(enumerate(meshes))
    infos = [{'mesh_ids': [i]} for i in range(len(meshes))]
    identity = [1, 0, 0, 0, 1, 0, 0, 0, 1]
    instances = [
        {'info_index': i, 'rotation': identity, 'position': {'x': 0, 'y': 0, 'z': 0}} for i in range(len(meshes))
    ]
    world.sceneries = [(0, infos, instances)]
    return world


class TestNfsu2Roads(unittest.TestCase):
    def test_roads_should_be_read_and_remain_the_same(self):
        (name, block, data) = require_file(NFSU2_ROUTES, lazy=False)
        with open(NFSU2_ROUTES, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))
        roads = _chunk(data, 'chunk_id', 0x00034121)['roads']
        self.assertEqual([x['road_id'] for x in roads], [1, 2, 3, 4, 100, 101, 102, 103])
        self.assertEqual({x['name'] for x in roads}, {f'TrackRoutesA1{i}' for i in range(5)})
        self.assertEqual(roads[4]['name_padding'][:2], b'\x03\x00')
        for road in roads:
            points = [(n['position']['x'], n['position']['y']) for n in road['nodes']]
            length = sum(abs(complex(*b) - complex(*a)) for a, b in zip(points, points[1:]))
            self.assertAlmostEqual(road['length'], length, delta=0.1)
            for node in road['nodes']:
                self.assertAlmostEqual(abs(complex(node['direction']['x'], node['direction']['y'])), 32767, delta=4)

    def test_location_roads_should_be_found_next_to_bundle(self):
        import shutil
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            os.makedirs(os.path.join(directory, 'ROUTESL4RB'))
            shutil.copy(NFSU2_ROUTES, os.path.join(directory, 'ROUTESL4RB', 'RoutesAll.bin'))
            roads = nfsu2_roads(nfsu2_routes_path(os.path.join(directory, 'L4RB.BUN')))
            self.assertEqual([len(x.points) for x in roads], [28, 22, 22, 8, 30, 25, 25, 10])
            self.assertTrue(all(z is None for road in roads for _, _, z in road.points))
            self.assertIsNone(nfsu2_routes_path(os.path.join(directory, 'L4RC.BUN')))

    def test_ground_heights_should_follow_the_roads(self):
        world = _world(
            [
                _quad_mesh('TRN_CN_ROADA_CHOP_A1', 0, -5, 200, 5, 0),
                _quad_mesh('TRN_CN_ROADA_CHOP_A2', 95, -100, 105, 100, 10),
                _quad_mesh('TRN_CN_TERRAINA_CHOP_A1', -50, -150, 250, 150, -5),
                _quad_mesh('XT_TREE_1A', 40, -10, 60, 10, 20),
                _quad_mesh('TRN_CN_CEILINGSA_CHOP_A1', 150, -10, 170, 10, 8, facing_down=True),
            ]
        )
        # the lower road under the bridge, the tree and the tunnel ceiling
        self.assertEqual(nfsu_ground_heights(world, [(x, 0) for x in range(0, 201, 25)]), [0] * 9)
        # the bridge over the lower road
        self.assertEqual(nfsu_ground_heights(world, [(100, y) for y in range(-100, 101, 25)]), [10] * 9)
        # the terrain off the roads
        self.assertEqual(nfsu_ground_heights(world, [(30, 100), (30, 2)]), [-5, 0])


class TestJdlz(unittest.TestCase):
    def test_compressed_data_should_be_uncompressed_back(self):
        compression = JdlzCompression()
        for raw in [b'', b'a', b'abc' * 1000, bytes(range(256)) * 20, open(SECTION, 'rb').read()]:
            compressed = compression.compress(BytesIO(raw), len(raw))
            self.assertEqual(compressed[:4], b'JDLZ')
            self.assertEqual(int.from_bytes(compressed[12:16], 'little'), len(compressed))
            self.assertEqual(compression.uncompress(BytesIO(compressed), len(compressed)), raw)

    def test_compressed_bundle_should_be_read(self):
        with open(SECTION, 'rb') as f:
            raw = f.read()
        compressed = JdlzCompression().compress(BytesIO(raw), len(raw))
        block = NfsuJdlzCompressedBlock()
        data = block.unpack_from_bytes(compressed, name='test.lzc')
        self.assertIsInstance(block.possible_blocks[data['choice_index']], NfsuStreamBundle)
        packed = block.pack(data)
        self.assertEqual(JdlzCompression().uncompress(BytesIO(packed), len(packed)), raw)

    def test_compressed_bundle_of_models_should_be_no_race(self):
        # FRONTEND/FrontB.lzc, GLOBAL/InGameB.lzc: the loader's class itself, not the first subclass of NfsuChunkBundle
        with open('test/samples/GEOMETRY.BIN', 'rb') as f:
            raw = f.read()
        with open('test/samples/NFSU_CAR_TEXTURES.BIN', 'rb') as f:
            raw += f.read()
        compressed = JdlzCompression().compress(BytesIO(raw), len(raw))
        block = NfsuJdlzCompressedBlock()
        data = block.unpack_from_bytes(compressed, name='FrontB.lzc')
        self.assertIs(type(block.possible_blocks[data['choice_index']]), NfsuModelBundle)


class TestNfsuModelBundle(unittest.TestCase):
    """A bundle of models as GLOBAL/INGAMEB.BUN: section B36's chunks, its scenery made filler (the chunks after it keep
    their places: their alignment is the file's)"""

    def test_every_mesh_should_be_a_prop_with_the_textures_of_the_bundle(self):
        import json
        import tempfile
        from library.loader import clear_file_cache
        from library.utils.id import path_to_name
        from serializers import NfsuModelBundleSerializer, get_serializer
        from serializers.misc.world_props import read_prop_obj

        with open(SECTION, 'rb') as f:
            raw = f.read()
        chunks, start = [], 0
        while start < len(raw):
            chunk_id, length = struct.unpack_from('<II', raw, start)
            chunks.append(raw[start : start + 8 + length] if chunk_id != 0x80034100 else _filler(length))
            start += 8 + length
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'GLOBAL', 'INGAMEB.BUN')
            os.makedirs(os.path.dirname(path))
            with open(path, 'wb') as f:
                f.write(b''.join(chunks))
            try:
                (name, block, data) = require_file(path)
                self.assertIsInstance(block, NfsuModelBundle)
                serializer = get_serializer(block, data)
                self.assertIsInstance(serializer, NfsuModelBundleSerializer)
                # the game's texture packs, shown in the GUI's linked files panel: not the in-game one, the bundle
                # itself (whatever letter case it is opened with)
                self.assertEqual(
                    [x.key for x in serializer.linked_files],
                    ['nfsu_model_bundle_ingame_textures', 'nfsu_model_bundle_global_textures'],
                )
                ingame, global_textures = serializer.linked_files
                self.assertEqual((ingame.is_used_by(name), global_textures.is_used_by(name)), (False, True))
                other_case = os.path.join(folder, 'global', 'ingameb.bun')
                if os.path.isfile(other_case):
                    self.assertFalse(ingame.is_used_by(path_to_name(other_case)))
                # a platform of FRONTEND/PLATFORMS: the game's packs of the folder two up
                platform = os.path.join(folder, 'FRONTEND', 'PLATFORMS', 'Crib01.BIN')
                os.makedirs(os.path.dirname(platform))
                open(platform, 'wb').close()
                self.assertTrue(ingame.is_used_by(path_to_name(platform)))
                self.assertTrue(os.path.samefile(ingame.path(path_to_name(platform)), path))
                out = os.path.join(folder, 'out')
                serializer.serialize(data, out, id=name, block=block)
                # the packs parsed for the export unloaded again
                from library.lazy import is_loaded

                self.assertFalse(any(is_loaded(c['data']) for c in data['chunks'] if hasattr(c['data'], 'is_loaded')))
            finally:
                clear_file_cache(path)
            world = NfsuWorld()
            world.collect(require_file(SECTION)[2])
            props = os.listdir(os.path.join(out, 'props'))
            self.assertEqual(len(props), len(world.meshes))
            textured = 0
            for prop in props:
                folder_path = os.path.join(out, 'props', prop)
                with open(os.path.join(folder_path, 'model.json')) as f:
                    model = json.load(f)
                self.assertEqual(model['game'], 'nfsu')
                positions, _, _, _, parts = read_prop_obj(os.path.join(folder_path, 'geometry.obj'))
                self.assertEqual(len(positions), model['vertices'])
                self.assertEqual([p[0] for p in parts], [p['object'] for p in model['parts']])
                for part in model['parts']:
                    if part['texture']:
                        textured += 1
                        self.assertTrue(os.path.isfile(os.path.join(out, 'textures', f'{part["texture"]}.png')))
            # the texture pack's textures drawn
            self.assertGreater(textured, 0)


NFSU2_DIR = 'test/samples/claude_tmp/nfsu2'


@unittest.skipUnless(os.path.exists(f'{NFSU2_DIR}/L4RA.BUN'), f'needs NFSU2 samples in {NFSU2_DIR}')
class TestNfsu2LocationBundle(unittest.TestCase):
    def test_location_bundle_should_be_read_and_remain_the_same(self):
        path = f'{NFSU2_DIR}/L4RA.BUN'
        (name, block, data) = require_file(path, lazy=False)
        self.assertIsInstance(block, NfsuTrackBundle)
        with open(path, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))

    def test_streaming_sections_should_be_listed(self):
        (_, _, data) = require_file(f'{NFSU2_DIR}/L4RA.BUN')
        sections = nfsu_streaming_sections(data)
        ranges = nfsu_section_ranges(sections)
        self.assertEqual(len(ranges), 392)
        self.assertNotIn('--', [s['name'] for s in ranges])
        stream_end = max(s['offset'] + s['size'] for s in ranges)
        stream_path = f'{NFSU2_DIR}/STREAML4RA.BUN'
        if os.path.exists(stream_path):
            self.assertEqual(find_nfsu_stream_file(f'{NFSU2_DIR}/L4RA.BUN', sections), stream_path)
            self.assertGreaterEqual(os.path.getsize(stream_path), stream_end)

    @unittest.skipUnless(os.path.exists(f'{NFSU2_DIR}/STREAML4RA.BUN'), 'needs NFSU2 STREAML4RA.BUN')
    def test_streamed_section_should_be_read_and_remain_the_same(self):
        (_, _, data) = require_file(f'{NFSU2_DIR}/L4RA.BUN')
        section = next(s for s in nfsu_section_ranges(nfsu_streaming_sections(data)) if s['name'] == 'C22')
        with open(f'{NFSU2_DIR}/STREAML4RA.BUN', 'rb') as f:
            f.seek(section['offset'])
            raw = f.read(section['size'])
        block = NfsuChunkBundle()
        section_data = block.unpack_from_bytes(raw, name='section.BUN')
        self.assertEqual(raw, block.pack(section_data))
        world = NfsuWorld()
        world.collect(section_data)
        # NFSU2 scenery layout: named infos, instances with float bounding box
        self.assertEqual(len(world.sceneries), 2)
        for _, infos, instances in world.sceneries:
            self.assertTrue(all(i['name'] for i in infos))
            self.assertTrue(all(0 <= x['info_index'] < len(infos) for x in instances))


NFSU2_SECTION = 'test/samples/NFSU2_B42.BUN'


class TestNfsu2Section(unittest.TestCase):
    """Section B42 of NFSU2 TRACKS/STREAML4RB.BUN: a texture pack, a geometry pack (TRN_HILLRIDGE_WORLD_LOD) and its
    scenery"""

    def test_section_should_be_read_and_remain_the_same(self):
        (name, block, data) = require_file(NFSU2_SECTION, lazy=False)
        self.assertIsInstance(block, NfsuChunkBundle)
        with open(NFSU2_SECTION, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))

    def test_cull_tree_should_hold_every_instance_once(self):
        (_, _, data) = require_file(NFSU2_SECTION, lazy=False)
        scenery = _chunk(data, 'chunk_id', 0x80034100)
        sub = {x['data']['chunk_id']: x['data'] for x in scenery['sub_chunks']}
        instances, nodes = sub[0x00034103]['instances'], sub[0x00034104]['nodes']
        held = [c for n in nodes for c in n['children'][: n['children_amount']] if c >= 0]
        self.assertEqual(sorted(held), list(range(len(instances))))
        # one 32 x 32 bit grid per preculler index
        self.assertEqual(len(sub[0x00034106]['records']), max(i['preculler_index'] for i in instances) + 1)

    def test_mesh_header_should_have_its_volume_and_triangle_density(self):
        (_, _, data) = require_file(NFSU2_SECTION, lazy=False)
        pack = _chunk(data, 'header', 0x80134000)
        header = next(
            x['data']
            for m in pack['chunks']
            for x in m['data'].get('sub_chunks', [])
            if x['data'].get('chunk_id') == 0x00134011
        )
        box_min, box_max = header['bounding_box_min']['vector'], header['bounding_box_max']['vector']
        volume, density = header['nfsu2_volume_density']
        self.assertAlmostEqual(
            volume,
            (box_max['x'] - box_min['x']) * (box_max['y'] - box_min['y']) * (box_max['z'] - box_min['z']),
            delta=volume * 1e-5,
        )
        self.assertAlmostEqual(density, header['unk7'] / volume, delta=density * 1e-5)


NFSMW_DIR = 'test/samples/claude_tmp/nfsmw'


@unittest.skipUnless(os.path.exists(f'{NFSMW_DIR}/Tracks/L2RA.BUN'), f'needs NFSMW samples in {NFSMW_DIR}')
class TestNfsmwLocationBundle(unittest.TestCase):
    def test_location_bundle_should_be_read_and_remain_the_same(self):
        path = f'{NFSMW_DIR}/Tracks/L2RA.BUN'
        (name, block, data) = require_file(path, lazy=False)
        self.assertIsInstance(block, NfsuTrackBundle)
        with open(path, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))

    def test_streaming_sections_should_be_listed(self):
        (_, _, data) = require_file(f'{NFSMW_DIR}/Tracks/L2RA.BUN')
        sections = nfsu_streaming_sections(data)
        self.assertEqual(len(sections), 720)
        self.assertEqual(sections[0]['name'], 'X0')
        stream_path = f'{NFSMW_DIR}/Tracks/STREAML2RA.BUN'
        if os.path.exists(stream_path):
            self.assertEqual(find_nfsu_stream_file(f'{NFSMW_DIR}/Tracks/L2RA.BUN', sections), stream_path)


class TestNfsmwSection(unittest.TestCase):
    def test_scenery_should_be_read(self):
        # NFSMW scenery: instances before definitions, named definitions with 4 mesh ids
        (_, _, data) = require_file('test/samples/NFSMW_C52.BUN')
        world = NfsuWorld()
        world.collect(data)
        self.assertEqual(len(world.sceneries), 1)
        section_number, infos, instances = world.sceneries[0]
        self.assertEqual(section_number, 352)
        self.assertTrue(all(i['name'] for i in infos))
        self.assertTrue(all(0 <= x['info_index'] < len(infos) for x in instances))
        self.assertTrue(world.scenery_parts(infos, instances))

    def test_cull_tree_and_preculler_should_cover_the_instances(self):
        # NFSMW keeps NFSU2's cull tree, override hookups and preculler under 0x34105 / 0x34106 / 0x34107
        (name, block, data) = require_file('test/samples/NFSMW_C52.BUN', lazy=False)
        with open('test/samples/NFSMW_C52.BUN', 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))
        scenery = _chunk(data, 'chunk_id', 0x80034100)
        sub = {x['data']['chunk_id']: x['data'] for x in scenery['sub_chunks']}
        instances, nodes = sub[0x00034103]['instances'], sub[0x00034105]['nodes']
        held = [c for n in nodes for c in n['children'][: n['children_amount']] if c >= 0]
        self.assertEqual(sorted(held), list(range(len(instances))))
        self.assertEqual(len(sub[0x00034107]['records']), max(i['preculler_info_index'] for i in instances) + 1)
