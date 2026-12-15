import json
import os
import struct
import tempfile
import unittest
from io import BytesIO

from PIL import Image

from library import require_file
from resources.blackbox.archives import Nfs6Ps2CompressedBlock
from resources.blackbox.maps.nfs6_ps2 import (
    Nfs6Ps2CarGeometry,
    Nfs6Ps2ChunkBundle,
    Nfs6Ps2ModelBundle,
    Nfs6Ps2TrackBundle,
)
from resources.eac.compressions.comp import CompCompression
from serializers.bitmaps import nfs6_ps2_texture_pack_textures, nfs6_ps2_texture_to_image
from serializers.geometries import (
    Nfs6Ps2CarSerializer,
    bin_hash,
    nfs6_ps2_car_parts,
    nfs6_ps2_lighting_vectors,
    nfs6_ps2_mesh,
    nfs6_ps2_solid_pack_meshes,
    nfs6_ps2_strip_skips,
    nfs6_ps2_texture_by_name,
)
from serializers.nfs6_ps2_car_specs import Nfs6Ps2ChunkBundleSerializer
from serializers.maps import (
    BlackBoxRoad,
    Nfs6Ps2TrackBundleSerializer,
    Nfs6Ps2World,
    blackbox_route,
    blackbox_track_paths,
    nfs6_ps2_roads,
)

# one mesh of TRACKB11.LZC, its textures and TRACK11_MAP, a scenery with two instances of the mesh, 6 route points
BUNDLE = 'test/samples/NFS6PS2_TRACKB99.BUN'
# GLOBAL/PRERACEANIM.LZC of the game
COMPRESSED = 'test/samples/NFS6PS2_PRERACEANIM.LZC'
# the game's folders with CARS/COUPE/GEOMETRY.LZC, the COUPE textures of CARS/TEXTURES.BIN and GLOBAL/GLOBALB.BUN with the
# lighting materials, the car type COUPE (index 0 here), the shared textures of the model and the paints of COUPE
CAR = 'test/samples/nfs6_ps2_cars/CARS/COUPE/GEOMETRY.LZC'
GLOBALB = 'test/samples/nfs6_ps2_cars/GLOBAL/GLOBALB.BUN'
# GLOBAL/GLOBALB.BUN's car type 0 (CORVETTE, chunk 0x34600) and its five paints (chunk 0x34601)
CAR_TYPE = 'test/samples/NFS6PS2_CARTYPE_CORVETTE.BUN'
# GLOBAL/GLOBALB.BUN's body types, driver characters, track settings and difficulty settings (chunks 0x34301, 0x34300,
# 0x34201, 0x34b00)
GLOBALB_AI = 'test/samples/NFS6PS2_GLOBALB_AI.BUN'
# a scenery of TRACKS/TRACKB11.LZC (section 299: two definitions, one with a level of detail, six instances, a cull tree
# of two nodes) and the animated textures chunk of GLOBAL/INGAMEB.BUN (BULB, SMOKE, TRACK_BARRIER_NEON): chunks read with
# `Nfs6Ps2ChunkBundle` (no mesh or texture pack, the loader would take them for an NFSU bundle: no game file extension)
SCENERY_TEXTURE_ANIMS = 'test/samples/NFS6PS2_SCENERY_TEXTURE_ANIMS.chunks'


def _chunk(data, chunk_id):
    return next(c['data'] for c in data['chunks'] if c['data'].get('chunk_id') == chunk_id)


def _sub_chunk(chunk_id: int, payload: bytes) -> bytes:
    return struct.pack('<II', chunk_id, len(payload)) + payload


def _texture_anim_pack(animations) -> bytes:
    """An animated textures chunk (`TextureAnimPack`, 0xB0300100) of animations (name, frames per second, the name
    hashes of its frames)"""
    records = b''.join(
        name.encode().ljust(24, b'\0') + struct.pack('<4I3I', bin_hash(name), len(frames), fps, 0, 0, 0, 0)
        for name, fps, frames in animations
    )
    entries = b''.join(struct.pack('<4I', x, 0, 0, 0) for _, _, frames in animations for x in frames)
    return _sub_chunk(
        0xB0300100,
        _sub_chunk(0x30300101, struct.pack('<4I', 1, 0, 0, 0))
        + _sub_chunk(0x30300102, records)
        + _sub_chunk(0x30300103, entries),
    )


class TestCompCompression(unittest.TestCase):
    def test_game_file_should_be_compressed_again_to_the_same_bytes(self):
        with open(COMPRESSED, 'rb') as f:
            raw = f.read()
        uncompressed = CompCompression().uncompress(BytesIO(raw), len(raw))
        self.assertEqual(len(uncompressed), int.from_bytes(raw[8:12], 'little'))
        self.assertEqual(raw, CompCompression().compress(BytesIO(uncompressed), len(uncompressed)))

    def test_data_should_round_trip(self):
        for data in [b'', b'abc', bytes(range(256)) * 40, b'abcabcabcabcabcd' * 300 + b'xyz' * 7]:
            compressed = CompCompression().compress(BytesIO(data), len(data))
            self.assertEqual(compressed[:4], b'COMP')
            self.assertEqual(int.from_bytes(compressed[12:16], 'little'), len(compressed))
            self.assertEqual(data, CompCompression().uncompress(BytesIO(compressed), len(compressed)))

    def test_incompressible_data_should_be_stored(self):
        data = b'0123456789'
        compressed = CompCompression().compress(BytesIO(data), len(data))
        self.assertEqual(compressed[6:8], b'\x01\x00')
        self.assertEqual(compressed[16:], data)

    def test_compressed_file_should_be_read_and_remain_the_same(self):
        (name, block, data) = require_file(COMPRESSED, lazy=False)
        self.assertIsInstance(block, Nfs6Ps2CompressedBlock)
        with open(COMPRESSED, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))

    def test_compressed_plain_bundle_should_be_no_track(self):
        # the loader's class itself, not the first possible block subclassing it (Nfs6Ps2TrackBundle)
        with open(GLOBALB, 'rb') as f:
            raw = f.read()
        block = Nfs6Ps2CompressedBlock()
        data = block.unpack_from_bytes(CompCompression().compress(BytesIO(raw), len(raw)), name='GLOBALB.LZC')
        self.assertIs(type(block.possible_blocks[data['choice_index']]), Nfs6Ps2ChunkBundle)


class TestNfs6Ps2TrackBundle(unittest.TestCase):
    def test_bundle_should_be_read_and_remain_the_same(self):
        (name, block, data) = require_file(BUNDLE, lazy=False)
        self.assertIsInstance(block, Nfs6Ps2TrackBundle)
        self.assertIsInstance(block, Nfs6Ps2ChunkBundle)
        with open(BUNDLE, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))

    def test_mesh_should_decode_draw_groups(self):
        (_, _, data) = require_file(BUNDLE)
        mesh_chunk = next(
            c['data'] for c in _chunk(data, 0x80034000)['sub_chunks'] if c['data'].get('chunk_id') == 0x80034002
        )
        mesh = nfs6_ps2_mesh(mesh_chunk)
        self.assertEqual(mesh.name, 'XS_15FT_S1_00')
        self.assertEqual(mesh.mesh_id, bin_hash(mesh.name))
        groups = next(
            c['data']['draw_groups'] for c in mesh_chunk['sub_chunks'] if c['data'].get('chunk_id') == 0x00034004
        )
        self.assertEqual(len(mesh.vertices), sum(g['num_vertices'] for g in groups))
        self.assertEqual(sum(len(t) for _, t in mesh.parts), sum(g['num_triangles'] for g in groups))
        header = next(c['data'] for c in mesh_chunk['sub_chunks'] if c['data'].get('chunk_id') == 0x00034003)
        for k in 'xyz':
            values = [v['xyz'.index(k)] for v in mesh.vertices]
            # the box is a bit bigger
            self.assertAlmostEqual(min(values), header['bounding_box_min'][k], delta=0.05)
            self.assertAlmostEqual(max(values), header['bounding_box_max'][k], delta=0.05)
            self.assertLessEqual(header['bounding_box_min'][k], min(values))
            self.assertGreaterEqual(header['bounding_box_max'][k], max(values))
        self.assertEqual(len(mesh.uvs), len(mesh.vertices))
        self.assertEqual(len(mesh.colors), len(mesh.vertices))

    def test_strip_skips_should_follow_the_microprogram(self):
        # one strip
        self.assertEqual(nfs6_ps2_strip_skips(4, [0x6000, 0, 0, 0]), [True, True, False, False])
        # 7 strips of 4: field x up to vertex 14, field w from vertex 15
        skips = nfs6_ps2_strip_skips(28, [0x00286666, 0, 0, 0x00433330])
        self.assertEqual([k for k in range(28) if skips[k]], [k for k in range(28) if k % 4 < 2])
        # 5 strips (TRACK_HELICOPTER): w from vertex 7
        skips = nfs6_ps2_strip_skips(19, [0x001066D8, 0, 0, 0x00036C60])
        self.assertEqual([k for k in range(19) if skips[k]], [0, 1, 4, 5, 7, 8, 10, 11, 15, 16])

    def test_textures_should_decode(self):
        (_, _, data) = require_file(BUNDLE)
        textures = {
            info['name']: (info, image_data)
            for info, image_data in nfs6_ps2_texture_pack_textures(_chunk(data, 0xB0300001))
        }
        self.assertEqual(len(textures), 4)
        for info, image_data in textures.values():
            self.assertEqual(info['name_hash'], bin_hash(info['name']))
            image = nfs6_ps2_texture_to_image(info, image_data).convert('RGBA')
            self.assertEqual(image.size, (info['width'], info['height']))
        # 4-bit, swizzled: the track map is a white line on black, corners black
        info, image_data = textures['TRACK11_MAP']
        self.assertEqual((info['bits_per_pixel'], info['levels'][0]['swizzled']), (4, 1))
        image = nfs6_ps2_texture_to_image(info, image_data).convert('RGB')
        self.assertEqual(image.getpixel((0, 0)), (0, 0, 0))
        self.assertEqual(image.getpixel((255, 255)), (0, 0, 0))
        pixels = image.tobytes()
        self.assertGreater(sum(1 for i in range(0, len(pixels), 3) if pixels[i : i + 3] == b'\xff\xff\xff'), 1000)

    def test_world_should_place_instances_and_route(self):
        (_, _, data) = require_file(BUNDLE)
        world = Nfs6Ps2World()
        world.collect(data)
        self.assertEqual(len(world.sceneries), 1)
        section_number, infos, instances = world.sceneries[0]
        self.assertEqual((section_number, len(instances)), (7, 2))
        parts = world.scenery_parts(infos, instances)
        # keys: (texture id, whether the mesh is of the road surface)
        self.assertEqual({k[0] for k in parts}, {x[0] for x in world.meshes[infos[0]['mesh_ids'][0]].parts})
        points, closed = blackbox_route(data)
        self.assertEqual((len(points), closed), (6, False))

    def test_race_direction_instances_should_be_apart_from_the_world(self):
        (_, _, data) = require_file(BUNDLE)
        world = Nfs6Ps2World()
        world.collect(data)
        _, infos, instances = world.sceneries[0]
        # the second instance drawn in forward races only (SetupSceneryCullInfo 0x10f858: flag 0x4)
        instances = [instances[0], {**instances[1], 'flags': instances[1]['flags'] | 0x4}]
        count = lambda parts: sum(len(p[2]) for p in parts.values())
        whole = count(world.scenery_parts(infos, [instances[0], {**instances[1], 'flags': 0}]))
        world_part = count(world.scenery_parts(infos, instances))
        self.assertEqual(world_part, whole // 2)

    def test_serializer_should_export_the_sections_props_textures_and_route(self):
        (name, block, data) = require_file(BUNDLE)
        serializer = Nfs6Ps2TrackBundleSerializer()
        serializer.patch_settings(
            {
                'geometry__save_obj': True,
                'geometry__save_blend': False,
                'geometry__export_to_gg_web_engine': False,
                'maps__save_spherical_skybox_texture': True,
                'maps__add_props_to_obj': False,
            }
        )
        with tempfile.TemporaryDirectory() as path:
            files = [os.path.relpath(x, path) for x in serializer.serialize(data, path, id=name, block=block)]
            for file_name in ('world.json', 'world_layout.json', 'sections/Section_7.json', 'track_route.json'):
                self.assertIn(file_name, files)
            # no sky dome in the sample
            self.assertNotIn('spherical.png', files)
            with open(os.path.join(path, 'world_layout.json')) as f:
                layout = json.load(f)
            # the geometry in the same folder
            self.assertEqual(layout['geometry'], '')
            self.assertEqual([c['file'] for c in layout['chunks']], ['sections/Section_7.json'])
            with open(os.path.join(path, 'sections', 'Section_7.json')) as f:
                section = json.load(f)
            # the scenery's two instances of one mesh: one prop
            self.assertEqual([o['props'] for o in section['objects']], [['XS_15FT_S1_00', None, None]] * 2)
            self.assertEqual(section['props']['XS_15FT_S1_00']['key'], '0d33644b')
            with open(os.path.join(path, 'props', 'XS_15FT_S1_00', 'geometry.obj')) as f:
                obj = f.read()
            self.assertNotIn('usemtl untextured', obj)
            # the vertex colours as OBJ vertex colours
            self.assertEqual(
                len(obj.splitlines()[next(i for i, x in enumerate(obj.splitlines()) if x.startswith('v '))].split()), 7
            )
            with open(os.path.join(path, 'props', 'XS_15FT_S1_00', 'model.json')) as f:
                model = json.load(f)
            # the GS's 1.0 (0x80) of every vertex's alpha
            self.assertEqual((model['game'], model['vertex_alpha']), ('nfs6_ps2', 128))
            self.assertEqual(len(os.listdir(os.path.join(path, 'textures'))), 3)
            # the render settings of every texture written, keyed as its PNG (`<name_hash:08x>`)
            self.assertIn('textures.json', files)
            with open(os.path.join(path, 'textures.json')) as f:
                settings = json.load(f)
            self.assertEqual(set(settings), {x[:-4] for x in os.listdir(os.path.join(path, 'textures'))})
            self.assertEqual(
                settings['d1cb9bb2'],
                {
                    'name': 'ST_BACKLARGESIGN',
                    'alpha_blend': 0x0A,
                    'alpha_fix': 0,
                    'alpha_test': True,
                    'vertex_lit_env': False,
                    'repeat': [True, True],
                },
            )
            infos = {
                f'{info["name_hash"]:08x}': info for info, _ in nfs6_ps2_texture_pack_textures(_chunk(data, 0xB0300001))
            }
            for key, value in settings.items():
                info = infos[key]
                self.assertEqual(
                    value,
                    {
                        'name': info['name'],
                        'alpha_blend': info['alpha_blend'],
                        'alpha_fix': info['alpha_fix'],
                        'alpha_test': not info['vertex_lit_env'] and not info['no_alpha_test'],
                        'vertex_lit_env': bool(info['vertex_lit_env']),
                        'repeat': [bool(info['repeat'] & 1), bool(info['repeat'] & 2)],
                    },
                )
            with open(os.path.join(path, 'track_route.json')) as f:
                route = json.load(f)
            self.assertEqual(len(route['points']), 6)
            self.assertFalse(route['closed'])
            self.assertEqual(route['roads'], [])

    def test_chunk_export_should_draw_a_linked_texture_pack_as_its_tab_has_it(self):
        from library.changes_service import ChangeExecutor, ChangesService
        from library.utils.id import join_id, path_to_name

        with open(BUNDLE, 'rb') as f:
            raw = f.read()
        start = 0
        while struct.unpack_from('<I', raw, start)[0] != 0xB0300001:
            start += 8 + struct.unpack_from('<I', raw, start + 4)[0]
        end = start + 8 + struct.unpack_from('<I', raw, start + 4)[0]
        with tempfile.TemporaryDirectory() as folder:
            tracks = os.path.join(folder, 'TRACKS')
            os.makedirs(tracks)
            bundle_path, pack_path = os.path.join(tracks, 'TRACKB99.BUN'), os.path.join(tracks, 'TEX99LOCATION.BIN')
            # the bundle's texture pack moved to the location's
            with open(bundle_path, 'wb') as f:
                f.write(raw[:start] + raw[end:])
            with open(pack_path, 'wb') as f:
                f.write(raw[start:end])
            (name, _, data) = require_file(bundle_path)
            serializer = Nfs6Ps2TrackBundleSerializer()
            out = os.path.join(folder, 'out')
            png = os.path.join(out, 'textures', 'd1cb9bb2.png')
            serializer.serialize_chunks(data, out, id=name, chunks=[0])
            with open(png, 'rb') as f:
                before = f.read()
            # the pack's texels inverted in memory (a texture imported in its tab, not saved)
            (_, _, pack) = require_file(pack_path)
            texels = pack['chunks'][0]['data']['sub_chunks'][2]['data']['data']
            change = {
                'op': 'set',
                'id': join_id(path_to_name(pack_path), 'chunks/0/data/sub_chunks/2/data/data'),
                'newValue': bytes(255 - x for x in texels),
                'oldValue': texels,
            }
            ChangeExecutor.apply_change(change)
            ChangesService.changes.append(change)
            ChangesService.local_revision += 1
            try:
                serializer.serialize_chunks(data, out, id=name, chunks=[0])
                with open(png, 'rb') as f:
                    self.assertNotEqual(f.read(), before)
            finally:
                ChangeExecutor.revert_change(change)
                ChangesService.clear()

    def _serialize_race_objects(self, path, placed):
        """Exports the sample with its second instance drawn in forward races only and a ground polygon under the
        scenery (`placed`: with "map.obj"); returns the files' names"""
        import copy

        (name, block, data) = require_file(BUNDLE, lazy=False)
        data = copy.deepcopy(data)
        scenery = next(c['data'] for c in data['chunks'] if c['data'].get('chunk_id') == 0x80034100)
        instances = next(c['data'] for c in scenery['sub_chunks'] if c['data'].get('chunk_id') == 0x34103)
        # SetupSceneryCullInfo 0x10f858: flag 0x4
        instances['instances'][1]['flags'] |= 4
        world = Nfs6Ps2World()
        world.collect(data)
        vertices = next(iter(world.scenery_parts(*world.sceneries[0][1:]).values()))[0]
        (x0, y0, z0), (x1, y1, _) = vertices.min(axis=0), vertices.max(axis=0)
        ground = {
            'terrain': 'ROAD',
            'flags': {'quad': True, 'wall': False, 'heights_x4': False, 'ceiling': False, 'not_last_ground': False},
            'z_base': float(z0),
            'x': [float(x0), float(x1), float(x1), float(x0)],
            'y': [float(y0), float(y0), float(y1), float(y1)],
            'z': [0, 0, 0, 0],
        }
        data = {**data, 'chunks': data['chunks'] + [{'data': {'chunk_id': 0x34132, 'polygons': [ground]}}]}
        serializer = Nfs6Ps2TrackBundleSerializer()
        serializer.patch_settings(
            {
                'geometry__save_obj': True,
                'geometry__save_blend': False,
                'geometry__export_to_gg_web_engine': False,
                'maps__save_spherical_skybox_texture': False,
                'maps__add_props_to_obj': placed,
            }
        )
        return [os.path.relpath(x, path) for x in serializer.serialize(data, path, id=name, block=block)]

    @staticmethod
    def _obj_vertices(path):
        with open(path) as f:
            return [[float(x) for x in line.split()[1:4]] for line in f if line.startswith('v ')]

    def test_serializer_should_write_the_animated_textures_settings(self):
        (_, _, data) = require_file(BUNDLE, lazy=False)
        hashes = [info['name_hash'] for info, _ in nfs6_ps2_texture_pack_textures(_chunk(data, 0xB0300001))]
        drawn = 0xD1CB9BB2
        frame = next(x for x in hashes if x != drawn)
        with open(BUNDLE, 'rb') as f:
            raw = f.read() + _texture_anim_pack([('ST_BACKLARGESIGN', 4, [drawn, frame])])
        with tempfile.TemporaryDirectory() as folder:
            bundle_path = os.path.join(folder, 'TRACKB99.BUN')
            with open(bundle_path, 'wb') as f:
                f.write(raw)
            (name, block, data) = require_file(bundle_path, lazy=False)
            serializer = Nfs6Ps2TrackBundleSerializer()
            serializer.patch_settings(
                {
                    'geometry__save_obj': True,
                    'geometry__save_blend': False,
                    'geometry__export_to_gg_web_engine': False,
                    'maps__save_as_chunked': True,
                    'maps__add_props_to_obj': False,
                }
            )
            path = os.path.join(folder, 'out')
            serializer.serialize(data, path, id=name, block=block)
            with open(os.path.join(path, 'textures.json')) as f:
                settings = json.load(f)
            # the frames from the drawn texture on, the frame no mesh draws written too, with its own rotation
            self.assertEqual(settings['d1cb9bb2']['animation'], {'fps': 4, 'frames': ['d1cb9bb2', f'{frame:08x}']})
            self.assertEqual(settings[f'{frame:08x}']['animation']['frames'], [f'{frame:08x}', 'd1cb9bb2'])
            self.assertTrue(os.path.isfile(os.path.join(path, 'textures', f'{frame:08x}.png')))

    def test_serializer_should_export_race_objects_as_dummies_of_their_direction(self):
        with tempfile.TemporaryDirectory() as path:
            files = self._serialize_race_objects(path, placed=False)
            with open(os.path.join(path, 'race_objects.json')) as f:
                layout = json.load(f)
            self.assertEqual(layout['format_version'], 1)
            self.assertIsNone(layout['backward'])
            self.assertEqual(len(layout['forward']['objects']), 1)
            self.assertEqual(set(layout['forward']['objects'][0]), {'mesh', 'section', 'position'})
            # both instances dummies of the section, the race's with its direction's flag
            with open(os.path.join(path, 'sections', 'Section_7.json')) as f:
                section = json.load(f)
            self.assertEqual([o['flags'] & 0xC for o in section['objects']], [0, 4])
            self.assertNotIn('map.obj', files)
            # the topology polygons with the section drawn over them
            self.assertIn('sections/Section_7.collision.json', files)
            with open(os.path.join(path, 'sections', 'Section_7.collision.json')) as f:
                collision = json.load(f)
            self.assertEqual((len(collision['polygons']), collision['terrain'], collision['flags']), (4, [1], [0x10]))

    def test_placed_props_obj_should_have_every_object_in_place(self):
        with tempfile.TemporaryDirectory() as path:
            files = self._serialize_race_objects(path, placed=True)
            self.assertIn('map.obj', files)
            whole = self._obj_vertices(os.path.join(path, 'map.obj'))
            prop = self._obj_vertices(os.path.join(path, 'props', 'XS_15FT_S1_00', 'geometry.obj'))
            # both instances, the race's too
            self.assertEqual(len(whole), 2 * len(prop))
            with open(os.path.join(path, 'race_objects.json')) as f:
                position = json.load(f)['forward']['objects'][0]['position']
            second = whole[len(prop) :]
            centre = [sum(v[k] for v in second) / len(second) for k in range(3)]
            self.assertLess(max(abs(centre[k] - position[k]) for k in range(3)), 100)

    def test_roads_should_join_branches_to_near_points(self):
        def point(x, y, near=(-1, -1, -1)):
            return {'x': x, 'y': y, 'near_points': list(near)}

        paths = [
            {'path_index': 0, 'is_closed': 1, 'first_point': 0, 'end_point': 4},
            {'path_index': 1, 'is_closed': 0, 'first_point': 5, 'end_point': 7},
        ]
        # route 0..3 (4 = its closing point), the branch 5..6 from near point 1 to near point 3
        points = [point(0, 0), point(10, 0), point(10, 10), point(0, 10), point(0, 0)]
        points += [point(12, 2, (0, 1, 6)), point(12, 8, (2, 3, 5))]
        data = {
            'chunks': [
                {
                    'data': {
                        'chunk_id': 0x80034147,
                        'sub_chunks': [
                            {'data': {'chunk_id': 0x34148, 'paths': paths}},
                            {'data': {'chunk_id': 0x34149, 'points': points}},
                        ],
                    }
                }
            ]
        }
        self.assertEqual(blackbox_route(data), ([(0, 0), (10, 0), (10, 10), (0, 10)], True))
        self.assertEqual(
            nfs6_ps2_roads(data),
            [BlackBoxRoad([(10, 0, None), (12, 2, None), (12, 8, None), (10, 10, None)], False)],
        )


def _aligned_chunk(chunk_id: int, offset: int, data: bytes) -> bytes:
    """A chunk at `offset` of the file, its data at the first 16-byte boundary of the payload"""
    elevens = b'\x11' * (-(offset + 8) % 16)
    return struct.pack('<II', chunk_id, len(elevens) + len(data)) + elevens + data


def _bundle(chunks) -> bytes:
    res = b''
    for chunk_id, data, aligned in chunks:
        res += _aligned_chunk(chunk_id, len(res), data) if aligned else struct.pack('<II', chunk_id, len(data)) + data
    return res


class TestNfs6Ps2SceneryAndTextureAnims(unittest.TestCase):
    def setUp(self):
        with open(SCENERY_TEXTURE_ANIMS, 'rb') as f:
            self.raw = f.read()
        self.block = Nfs6Ps2ChunkBundle()
        self.data = self.block.unpack_from_bytes(self.raw)

    def test_bundle_should_be_read_and_remain_the_same(self):
        self.assertEqual(self.block.pack(self.data), self.raw)

    def test_definitions_should_have_levels_of_detail(self):
        from resources.blackbox.chunks import find_chunk

        infos = find_chunk(_chunk(self.data, 0x80034100)['sub_chunks'], 0x00034102)['infos']
        self.assertEqual([x['min_pixel_sizes'] for x in infos], [[60, 16, 0], [20, 0, 0]])
        self.assertEqual([[bool(m) for m in x['mesh_ids']] for x in infos], [[True, True, False], [True, False, False]])
        self.assertEqual([x['facades'] for x in infos], [[0, 0, 0], [0, 0, 0]])

    def test_cull_tree_should_reach_every_instance_once(self):
        from resources.blackbox.chunks import find_chunk

        scenery = _chunk(self.data, 0x80034100)['sub_chunks']
        nodes = find_chunk(scenery, 0x00034104)['nodes']
        instances = find_chunk(scenery, 0x00034103)['instances']
        reached, stack = [], [0]
        while stack:
            node = nodes[stack.pop()]
            for child in node['children'][: node['children_amount']]:
                if child < 0:
                    stack.append(-child)
                else:
                    reached.append(child)
                    box = instances[child]
                    for k in 'xyz':
                        self.assertLessEqual(node['bounding_box_min'][k], box['bounding_box_min'][k])
                        self.assertGreaterEqual(node['bounding_box_max'][k], box['bounding_box_max'][k])
        self.assertEqual(sorted(reached), list(range(len(instances))))

    def test_sceneries_should_be_named_by_their_section_before_they_are_loaded(self):
        from serializers.misc.json_utils import convert_bytes

        (_, _, data) = require_file(BUNDLE, lazy=True)
        labels = [convert_bytes(c['data']).get('__label__') for c in data['chunks'] if isinstance(c['data'], dict)]
        self.assertEqual(labels[:3], ['eLabScenery0', 'TRACK', 'Section 7'])

    def test_animations_should_give_the_frames_from_each_one_on(self):
        from serializers.bitmaps import texture_anim_pack_frames

        animations = _chunk(self.data, 0xB0300100)['sub_chunks'][1]['data']['animations']
        self.assertEqual(
            [(x['name'], x['num_frames'], x['frames_per_second']) for x in animations],
            [('BULB', 4, 7), ('SMOKE', 8, 0), ('TRACK_BARRIER_NEON', 4, 4)],
        )
        frames = texture_anim_pack_frames(_chunk(self.data, 0xB0300100))
        bulb = frames[bin_hash('BULB')]
        self.assertEqual(bulb[0], 7)
        self.assertEqual(len(bulb[1]), 4)
        # a mesh drawing the second frame's texture shows the frames from that one on
        self.assertEqual(frames[bulb[1][1]], (7, bulb[1][1:] + bulb[1][:1]))
        # SMOKE (0 frames per second) is never animated
        self.assertEqual(len(frames), 8)


class TestNfs6Ps2TrackPhysicsChunks(unittest.TestCase):
    def test_topology_and_routes_should_be_read_and_remain_the_same(self):
        nodes = struct.pack('<8H', 1, 0, 0, 0, 0, 1, 0, 0)
        squares = struct.pack('<ffHh', 999999, 999999, 0, 0) + struct.pack('<ffHh', 16, -16, 0, 1)
        # a ground quad: x, y in 1/8 m, heights in 1/256 m over z_base
        polygon = struct.pack(
            '<BBBBhh4h4h4h', 0, 0b10_11_00_01, 1, 0x10, 5, 7, 0, 80, 80, 0, 0, 0, 80, 80, 0, 256, 512, 0
        )
        indexes = struct.pack('<2H', 0, 0)
        marker = struct.pack('<IIIiff', 1, 2, 0x8E55C895, 3, 10.5, -20.25)
        signpost = struct.pack('<BBHfI', 2, 0x15, 7, 0, 1)
        route = (
            struct.pack('<IIhhiiiIiff', 1, 2, 1, 50, 1, 1, 1, 1, 0, 0, 0)
            + bytes(0x3F0)
            + struct.pack('<4f', 0, 1, 2, 3)
        )
        point = (
            struct.pack('<6f', 1, 2, 3, 0, 1, 0.5)
            + struct.pack('<2f', 4, 5)
            + bytes(8)
            + struct.pack('<fI', 100, 0x4000FF)
        )
        route += point + struct.pack('<21h', -512, *range(1, 21)) + bytes(range(60, 80)) + bytes([0, 50])
        raw = _bundle(
            [
                (0x00034130, nodes, True),
                (0x00034131, squares, True),
                (0x00034132, polygon, False),
                (0x00034133, indexes, False),
                (0x00034146, marker, False),
                (0x00034121, route, False),
                (0x00034122, signpost, False),
            ]
        )
        block = Nfs6Ps2ChunkBundle()
        data = block.unpack_from_bytes(raw)
        self.assertEqual(block.pack(data), raw)
        chunks = {c['data']['chunk_id']: c['data'] for c in data['chunks']}
        self.assertEqual(len(chunks[0x00034130]['elevens']), 8)
        self.assertEqual(chunks[0x00034130]['nodes'][0]['children'], [1, 0, 0, 0])
        self.assertEqual(
            chunks[0x00034131]['squares'][1], {'centre': {'x': 16, 'y': -16}, 'first_index': 0, 'num_indexes': 1}
        )
        polygon = chunks[0x00034132]['polygons'][0]
        self.assertEqual(polygon['terrain'], 'ROAD')
        self.assertTrue(polygon['flags']['quad'])
        self.assertFalse(polygon['flags']['wall'])
        self.assertEqual((polygon['z_base'], polygon['slot']), (5, 7))
        self.assertEqual(polygon['x'], [0, 10, 10, 0])
        self.assertEqual(polygon['z'], [0, 1, 2, 0])
        self.assertEqual(chunks[0x00034133]['indexes'], [0, 0])
        marker = chunks[0x00034146]['markers'][0]
        self.assertEqual(
            (marker['name_hash'], marker['index'], marker['position']), (0x8E55C895, 3, {'x': 10.5, 'y': -20.25})
        )
        route = chunks[0x00034121]['routes'][0]
        self.assertEqual((route['number'], route['route_type'], route['num_points']), (50, 1, 1))
        self.assertEqual(route['bbox_max'], {'x': 2, 'y': 3})
        self.assertEqual(route['points'][0]['position'], {'x': 1, 'y': 2, 'z': 3})
        self.assertEqual((route['points'][0]['distance'], route['points'][0]['route_number']), (100, 50))
        self.assertEqual(route['points'][0]['next_distance'], 0.5)
        # driving line offsets in 1/256 m, speeds in m/s
        self.assertEqual(route['points'][0]['line_offsets'][:2], [-2.0, 1 / 256])
        self.assertEqual(route['points'][0]['line_speeds'][0], 60)
        self.assertEqual(len(route['driving_lines']), 21)
        signpost = chunks[0x00034122]['signposts'][0]
        self.assertEqual((signpost['point'], signpost['speed_after_turn']), (7, 1))

    def test_global_ai_chunks_should_be_read_and_remain_the_same(self):
        # GLOBALB's chunks without its texture pack: read as a bundle of GLOBALB
        with open(GLOBALB_AI, 'rb') as f:
            raw = f.read()
        block = Nfs6Ps2ChunkBundle()
        data = block.unpack_from_bytes(raw)
        self.assertEqual(block.pack(data), raw)
        body_types = _chunk(data, 0x00034301)['body_types']
        self.assertEqual([x['name'] for x in body_types], ['Male', 'Female', 'Cop', 'Cop3'])
        characters = _chunk(data, 0x00034300)['characters']
        self.assertEqual(
            (characters[9]['number'], characters[9]['name'], characters[9]['body_type']), (9, 'FatCop', 'Cop3')
        )
        tracks = _chunk(data, 0x00034201)['tracks']
        # record track - 1
        self.assertEqual(len(tracks), 66)
        self.assertEqual(tracks[0]['name'], '')
        self.assertEqual(
            (tracks[13]['name'], tracks[13]['track_number'], tracks[13]['high_scores_track']),
            ('Coastal Overcast T14', 14, 11),
        )
        self.assertEqual((tracks[12]['point_to_point'], tracks[12]['location']), (1, 'Parkland'))
        self.assertEqual(tracks[10]['cop_character_hash'], bin_hash('FatCop'))
        self.assertEqual(tracks[20]['cop_character_hash'], bin_hash('Cop'))
        difficulty = _chunk(data, 0x00034B00)
        self.assertEqual(
            difficulty['distance_boost_low'][0], {'x': -1000, 'y': difficulty['distance_boost_low'][0]['y']}
        )
        self.assertEqual(len(difficulty['skills']), 10)
        self.assertEqual(
            (difficulty['skills'][0]['avoid_chance'], difficulty['skills'][0]['route_offset_range']), (1, 10)
        )
        self.assertEqual(len(difficulty['skill_chances']), 60)
        self.assertEqual((difficulty['route_offset_interval'], difficulty['catchup_max_distance']), (5, 100000))

    def test_track_path_records_should_have_route_distances(self):
        (_, _, data) = require_file(BUNDLE)
        paths, _ = blackbox_track_paths(data)
        route = next(x for x in paths if x['path_index'] == 0)
        self.assertEqual((route['start_distance'], route['scale'], route['spline']), (0, 1, 0))
        self.assertGreater(route['end_distance'], 0)

    def test_collision_volume_should_be_read_and_remain_the_same(self):
        name = b'BOX_CV'
        name_hash = 0xFFFFFFFF
        for c in name:
            name_hash = (name_hash * 33 + c) & 0xFFFFFFFF
        polyhedron = struct.pack('<IIiI8h4II', 3, 3, 1, 0, 1, 1, 1, 3, 200, 400, 100, 2400, 0, 0, 0, 0, name_hash)
        polyhedron += name.ljust(32, b'\0') + struct.pack('<i', 0) + bytes(8)
        vertex = struct.pack('<bbhfffi', 0, 1, 0, 1.5, -0.5, 0.25, 0)
        edge = struct.pack('<bb3hi', 1, 4, 8192, 0, -8192, 1)
        face = struct.pack('<bbhffffi', 2, 3, 0, 0, 0, 1, 0.5, 5)
        plane = struct.pack('<IffffI', 0, 0, 0, 1, 0, (2 << 4) | 1)
        container = b''
        # offsets of the sub-chunks in the file: the container's header comes first
        for chunk_id, element in [(0x34021, polyhedron), (0x34024, vertex), (0x34023, edge), (0x34022, face)]:
            container += _aligned_chunk(chunk_id, 8 + len(container), element)
        container += _aligned_chunk(0x34025, 8 + len(container), plane * 3)
        raw = struct.pack('<II', 0x80034020, len(container)) + container
        block = Nfs6Ps2ChunkBundle()
        data = block.unpack_from_bytes(raw)
        self.assertEqual(block.pack(data), raw)
        sub_chunks = [x['data'] for x in data['chunks'][0]['data']['sub_chunks']]
        self.assertEqual(sub_chunks[0]['name'], 'BOX_CV')
        self.assertEqual(sub_chunks[0]['name_hash'], bin_hash('BOX_CV'))
        self.assertEqual(sub_chunks[1]['vertices'][0]['position'], {'x': 1.5, 'y': -0.5, 'z': 0.25})
        self.assertEqual(sub_chunks[2]['edges'][0]['direction'], {'x': 1, 'y': 0, 'z': -1})
        self.assertEqual(sub_chunks[3]['faces'][0]['d'], 0.5)
        self.assertEqual(len(sub_chunks[4]['planes']), 3)
        self.assertEqual(sub_chunks[4]['planes'][0]['neighbor'], 0x21)


class TestNfs6Ps2Car(unittest.TestCase):
    def _car(self):
        (name, block, data) = require_file(CAR)
        return name, block.possible_blocks[data['choice_index']], data['data']

    def test_car_should_be_read_and_remain_the_same(self):
        (name, block, data) = require_file(CAR, lazy=False)
        self.assertIsInstance(block.possible_blocks[data['choice_index']], Nfs6Ps2CarGeometry)
        with open(CAR, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))
        (name, block, data) = require_file(GLOBALB, lazy=False)
        with open(GLOBALB, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))

    def test_position_markers_should_be_decoded(self):
        (_, _, data) = self._car()
        markers = _chunk(data, 0x00034013)['markers']
        self.assertEqual(len(markers), 4)
        # the left brake light (name hash 0x7efcf06f) of the model "COUPE", X forward, Y left, shining backwards
        self.assertEqual((markers[0]['name_hash'], markers[0]['owner_hash']), (0x7EFCF06F, bin_hash('COUPE')))
        self.assertLess(markers[0]['position']['x'], -2)
        self.assertGreater(markers[0]['position']['y'], 0)
        self.assertEqual((markers[0]['kind'], markers[0]['direction']), (1, 1))

    def test_position_markers_are_dummies(self):
        import copy

        from library.spatial_edit import apply_spatial_moves
        from serializers.geometries import nfs6_ps2_car_flares

        (_, block, cached) = self._car()
        # a copy of its own: the edits change it
        data = copy.deepcopy(cached)
        self.assertEqual([k['kind'] for k in block.schema['spatial_edit']], ['dummy'])
        handles = block.spatial_handles(data, 'dummy')
        self.assertEqual(
            [h['label'] for h in handles][:2], ['Marker 0 (brakelight_left)', 'Marker 1 (brakelight_right)']
        )
        self.assertEqual(handles[0]['data_path'], 'chunks/0/data/markers/0')
        # at the flares (the body's translation taken off), which name their marker
        flares = nfs6_ps2_car_flares(data)
        self.assertEqual([f['marker'] for f in flares], [0, 1, 2, 3])
        self.assertEqual([h['position'] for h in handles], [f['position'] for f in flares])
        target = [handles[0]['position'][0] - 0.1, handles[0]['position'][1] + 0.2, handles[0]['position'][2] + 0.3]
        changes, moved = apply_spatial_moves(
            'GEOMETRY.LZC__data', block, data, 'dummy', [{'id': '0', 'position': target, 'rotation': None}]
        )
        self.assertEqual([c['id'] for c in changes], ['GEOMETRY.LZC__data/chunks/0/data/markers/0/position'])
        # X right, Y forward of the export: the marker's X forward, Y left
        old, new = changes[0]['oldValue'], changes[0]['newValue']
        self.assertAlmostEqual(new['x'] - old['x'], 0.2, places=5)
        self.assertAlmostEqual(new['y'] - old['y'], 0.1, places=5)
        self.assertAlmostEqual(new['z'] - old['z'], 0.3, places=5)
        for got, wanted in zip(moved[0]['position'], target):
            self.assertAlmostEqual(got, wanted, places=5)

    def test_car_type_should_have_wheels(self):
        (_, _, data) = require_file(GLOBALB)
        car_type = _chunk(data, 0x00034600)['car_types'][0]
        self.assertEqual((car_type['name'], car_type['model_name'], car_type['usage_type']), ('COUPE', 'COUPE', 2))
        self.assertEqual(car_type['geometry_path'], 'CARS\\COUPE\\GEOMETRY.BIN')
        wheels = {w['index']: w['position'] for w in car_type['wheels']}
        # front left, front right, rear right, rear left; X forward, Y left
        self.assertGreater(wheels[0]['x'], 0)
        self.assertGreater(wheels[0]['y'], 0)
        self.assertLess(wheels[1]['y'], 0)
        self.assertLess(wheels[2]['x'], 0)

    def test_car_type_should_have_physics_values(self):
        (_, _, data) = require_file(GLOBALB)
        car_type = _chunk(data, 0x00034600)['car_types'][0]
        self.assertEqual(car_type['is_hp'], 0)
        self.assertAlmostEqual(car_type['center_of_gravity']['z'], 0.3, places=6)
        self.assertAlmostEqual(car_type['wheels'][0]['width'], 0.275, places=6)
        self.assertEqual(car_type['tires'][0]['max_slip_angle'], 12)
        self.assertEqual(car_type['rigid_body']['mass'], 1.25)
        # the inertia tensor is the box formula of the dimensions (yaw doubled)
        dims, tensor = car_type['rigid_body']['dimensions'], car_type['rigid_body']['inertia_tensor']
        self.assertAlmostEqual(tensor[0], 1.25 / 12 * (dims['y'] ** 2 + dims['z'] ** 2), places=5)
        self.assertAlmostEqual(tensor[10], 2 * 1.25 / 12 * (dims['x'] ** 2 + dims['y'] ** 2), places=5)
        self.assertAlmostEqual(car_type['suspensions'][0]['max_height'], 0.15, places=6)
        self.assertEqual(car_type['drive_train']['num_gears'], 5)
        self.assertEqual(car_type['drive_train']['gear_ratios'][:3], [-4, 0, 4])
        self.assertEqual((car_type['engine']['idle_rpm'], car_type['engine']['max_rpm']), (1000, 7000))
        self.assertEqual(len(car_type['engine']['torque_curve']), 9)
        # traffic has no speed limiter
        self.assertEqual(car_type['controls']['speed_limiter'], 0)

    def test_parts_should_be_named_by_mesh_id(self):
        (_, _, data) = self._car()
        meshes = nfs6_ps2_solid_pack_meshes(_chunk(data, 0x80034000))
        (_, _, globalb) = require_file(GLOBALB)
        wheels = _chunk(globalb, 0x00034600)['car_types'][0]['wheels']
        names = sorted(name for name, _, _ in nfs6_ps2_car_parts('COUPE', meshes, wheels))
        self.assertIn('hp_body', names)
        self.assertIn('mp_body', names)
        self.assertEqual(
            [x for x in names if 'tire' in x and x.startswith('hp_')],
            [f'hp_tire_{w}' for w in ('fl', 'fr', 'rl', 'rr')],
        )

    def test_lighting_materials_should_turn_into_vu_vectors(self):
        (_, _, data) = require_file(GLOBALB)
        materials = {x['name']: x for x in _chunk(data, 0x0003401E)['materials']}
        self.assertEqual(len(materials), 49)
        red = materials['RegPaintRed']['frontend']
        self.assertAlmostEqual(red['env_facing'], 0.26, places=6)
        # float32 math of SLUS_203.62 0x116828; the bias: float(bits(2.07)) - 3.32 * float(bits(1.0))
        self.assertEqual(
            nfs6_ps2_lighting_vectors(red),
            [
                3.319999933242798,
                -2462937088.0,
                0.10000000149011612,
                0.003921568859368563,
                1.0299999713897705,
                1.0299999713897705,
                1.0199999809265137,
                71.04000091552734,
                0.9900000095367432,
                1.0099999904632568,
                1.0199999809265137,
                -37.76000213623047,
                10.0,
                -9573079040.0,
                20.0,
                108.0,
            ],
        )
        # no specular scale: no specular
        self.assertEqual(nfs6_ps2_lighting_vectors(materials['Driver']['frontend'])[:2], [0.0, 0.0])
        skins = _chunk(data, 0x00034601)['skins']
        self.assertEqual([(x['car_type_index'], x['skin_number']) for x in skins[:2]], [(0, 1), (0, 2)])
        self.assertIn(skins[0]['lighting_material_hash'], {x['name_hash'] for x in materials.values()})

    def test_mesh_should_have_normals_and_lighting_materials(self):
        (_, _, data) = self._car()
        meshes = nfs6_ps2_solid_pack_meshes(_chunk(data, 0x80034000))
        body = next(m for m in meshes if m.name == 'COUPE_A')
        self.assertEqual(len(body.normals), len(body.vertices))
        self.assertEqual(len(body.vertex_groups), len(body.vertices))
        lit = [i for i, g in enumerate(body.vertex_groups) if body.draw_groups[g]['vu_flags'] & 0x4000]
        self.assertTrue(lit)
        for i in lit:
            self.assertAlmostEqual(sum(c * c for c in body.normals[i]) ** 0.5, 127, delta=2)
        self.assertIn(bin_hash('CARSKIN'), {g['material_hash'] for g in body.draw_groups})

    def test_texture_by_name_should_find_textures_with_cut_names(self):
        on = ({'name': 'MURCIELAGO_BRAKELIGHT_O'}, b'on')
        off = ({'name': 'MURCIELAGO_BRAKELIGHT'}, b'off')
        textures = {bin_hash('MURCIELAGO_BRAKELIGHT_ON'): on, 1: off}
        self.assertIs(nfs6_ps2_texture_by_name(textures, 'MURCIELAGO_BRAKELIGHT_ON'), on)
        # by the stored name when the hash is not the name's
        self.assertIs(nfs6_ps2_texture_by_name(textures, 'MURCIELAGO_BRAKELIGHT'), off)
        self.assertIsNone(nfs6_ps2_texture_by_name(textures, 'MURCIELAGO_BRAKELIGHT_DAMAGE0'))

    def test_serializer_should_export_parts_skins_and_wheels(self):
        (name, block, data) = self._car()
        serializer = Nfs6Ps2CarSerializer()
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        with tempfile.TemporaryDirectory() as path:
            serializer.serialize(data, path, id=name, block=block)
            with open(os.path.join(path, 'geometry.obj')) as f:
                objects = [x[2:] for x in f.read().splitlines() if x.startswith('o ')]
            self.assertIn('hp_body__skin', objects)
            # traffic cars have their own window texture, not the window slots
            self.assertIn('hp_body__WINDOW_TRAFFIC', objects)
            self.assertFalse([x for x in objects if x.endswith('__untextured')])
            self.assertEqual(len([x for x in objects if x.startswith('hp_tire_fl__')]), 2)
            with open(os.path.join(path, 'skins.json')) as f:
                skins = json.load(f)
            self.assertEqual([x['name'] for x in skins], [f'SKIN{n}' for n in range(1, 9)])
            # the complete values of the model's car types, as GLOBALB's car_types.json
            with open(os.path.join(path, 'car_types.json')) as f:
                car_types = json.load(f)['car_types']
            self.assertEqual([x['name'] for x in car_types], ['COUPE'])
            self.assertEqual(car_types[0]['rigid_body']['mass'], 1.25)
            self.assertEqual(car_types[0]['unused_e8'], {'$bytes': [0] * 8})
            for skin in skins:
                self.assertTrue(os.path.exists(os.path.join(path, skin['texture'])))
            with open(os.path.join(path, 'car.json')) as f:
                car = json.load(f)
            self.assertEqual((car['model'], car['car_type']), ('COUPE', 'COUPE'))
            wheels = {w['name']: w['position'] for w in car['wheels']}
            # X right, Y forward: the front left wheel is left and forward
            self.assertLess(wheels['fl'][0], 0)
            self.assertGreater(wheels['fl'][1], 0)
            self.assertGreater(wheels['fr'][0], 0)
            # lighting of every object, the paint's for "CARSKIN"
            self.assertEqual(set(car['meshes']), set(objects))
            body = [v for k, v in car['meshes'].items() if k.startswith('hp_body__skin')]
            self.assertIn('CARSKIN', [x['lighting_material'] for x in body])
            self.assertTrue(all(x['paint_name'] == 'Metal' for x in skins))
            self.assertIn(skins[0]['lighting_material'], car['lighting_materials'])
            names = {x['lighting_material'] for x in car['meshes'].values()} - {'CARSKIN'}
            self.assertTrue(names <= set(car['lighting_materials']))
            self.assertEqual(len(car['lighting_materials']['Default']['frontend']), 16)
            self.assertEqual(car['textures']['skin']['alpha_blend'], 0x0A)
            self.assertTrue(car['textures']['skin']['vertex_lit_env'])
            self.assertEqual(car['textures']['WINDOW_TRAFFIC']['alpha_blend'], 0x44)
            # the light flares of the position markers, X right, Y forward: the brake lights behind, shining back;
            # the body's translation taken off (COUPE_A's z 0.024)
            flares = {x['light']: x for x in car['flares']}
            self.assertEqual(
                sorted(flares), ['brakelight_left', 'brakelight_right', 'headlight_left', 'headlight_right']
            )
            self.assertEqual(
                (flares['brakelight_left']['type'], flares['brakelight_left']['direction']), (1, [0, -1, 0])
            )
            self.assertLess(flares['brakelight_left']['position'][0], 0)
            self.assertLess(flares['brakelight_left']['position'][1], -2)
            self.assertAlmostEqual(flares['brakelight_left']['position'][2], 0.5728 - 0.0242, places=3)
            self.assertEqual(flares['headlight_right']['direction'], [0, 1, 0])
            # the sample's GLOBALB has no HEADLIGHTFLAREINNER
            self.assertIsNone(car['flare_texture'])
            with open(os.path.join(path, 'geometry.obj')) as f:
                self.assertIn('\nvn ', f.read())
            # textures as stored: the GS draws texture * vertex colour / 0x80
            (_, _, textures) = require_file('test/samples/nfs6_ps2_cars/CARS/TEXTURES.BIN')
            pack = _chunk(textures, 0xB0300001)
            info, raw = next(x for x in nfs6_ps2_texture_pack_textures(pack) if x[0]['name'] == 'COUPE_SKIN1')
            with Image.open(os.path.join(path, skins[0]['texture'])) as image:
                self.assertEqual(
                    image.convert('RGBA').tobytes(),
                    nfs6_ps2_texture_to_image(info, raw).convert('RGBA').tobytes(),
                )


class TestNfs6Ps2ModelBundle(unittest.TestCase):
    """A bundle of models (as GLOBAL/INGAMEB.LZC): the COUPE's bundle without its first chunk 0x34013, in a copy of the
    game's folders with CARS/TEXTURES.BIN and GLOBAL/GLOBALB.BUN"""

    def setUp(self):
        import shutil

        with open(CAR, 'rb') as f:
            raw = f.read()
        car = CompCompression().uncompress(BytesIO(raw), len(raw))
        self.models = car[8 + struct.unpack_from('<I', car, 4)[0] :]
        self.root = tempfile.mkdtemp()
        for folder in ['GLOBAL', 'CARS']:
            os.makedirs(os.path.join(self.root, folder))
        shutil.copy(GLOBALB, os.path.join(self.root, 'GLOBAL'))
        shutil.copy('test/samples/nfs6_ps2_cars/CARS/TEXTURES.BIN', os.path.join(self.root, 'CARS'))
        self.path = os.path.join(self.root, 'GLOBAL', 'MODELS.BUN')
        with open(self.path, 'wb') as f:
            f.write(self.models)

    def tearDown(self):
        import shutil

        from library.linked_files import forget_picked_files
        from library.loader import clear_file_cache

        forget_picked_files()
        clear_file_cache(self.path)
        shutil.rmtree(self.root)

    def test_plain_bundle_with_meshes_should_be_a_bundle_of_models(self):
        (name, block, data) = require_file(self.path, lazy=False)
        self.assertIsInstance(block, Nfs6Ps2ModelBundle)
        self.assertEqual(block.pack(data, name=name), self.models)
        compressed = CompCompression().compress(BytesIO(self.models), len(self.models))
        file = os.path.join(self.root, 'GLOBAL', 'MODELS.LZC')
        with open(file, 'wb') as f:
            f.write(compressed)
        (name, block, data) = require_file(file, lazy=False)
        self.assertIs(type(block.possible_blocks[data['choice_index']]), Nfs6Ps2ModelBundle)

    def test_serializer_should_export_every_mesh(self):
        from serializers import Nfs6Ps2ModelBundleSerializer, get_serializer
        from serializers.geometries import NFS6_PS2_MODEL_TEXTURE_PACKS

        (name, block, data) = require_file(self.path, lazy=False)
        serializer = get_serializer(block, data)
        self.assertIsInstance(serializer, Nfs6Ps2ModelBundleSerializer)
        # the packs holding textures the bundle lacks (CARS/TEXTURES.BIN), GLOBALB for the lit meshes
        self.assertEqual(
            [x.key for x in NFS6_PS2_MODEL_TEXTURE_PACKS if x.is_used_by(name)],
            ['nfs6_ps2_globalb', 'nfs6_ps2_car_textures'],
        )
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        with tempfile.TemporaryDirectory() as path:
            serializer.serialize(data, path, id=name, block=block)
            # every mesh a prop, the textures shared
            props = sorted(os.listdir(os.path.join(path, 'props')))
            for prop in props:
                files = sorted(os.listdir(os.path.join(path, 'props', prop)))
                self.assertEqual(files, ['geometry.obj', 'material.mtl', 'model.json'])
            folder = os.path.join(path, 'props', 'COUPE_A')
            with open(os.path.join(folder, 'geometry.obj')) as f:
                obj = f.read()
            with open(os.path.join(folder, 'model.json')) as f:
                info = json.load(f)
            with open(os.path.join(folder, 'material.mtl')) as f:
                textures = [line.split()[1] for line in f if line.startswith('map_Kd')]
            self.assertTrue(textures)
            for texture in textures:
                self.assertTrue(texture.startswith('../../textures/'))
                self.assertTrue(os.path.isfile(os.path.join(folder, texture)))
        self.assertEqual(props, ['COUPE_A', 'COUPE_B', 'COUPE_C', 'COUPE_TIRE_FRONT_A', 'COUPE_TIRE_FRONT_B'])
        objects = [x[2:] for x in obj.splitlines() if x.startswith('o ')]
        # the mesh in its own axes, by material, lighting material and VU1 flags
        self.assertIn('COUPE_A__COUPE_SKIN1', objects)
        self.assertIn('COUPE_A__COUPE_SKIN1__2', objects)
        self.assertFalse([x for x in objects if not x.startswith('COUPE_A__') or x.endswith('__untextured')])
        self.assertIn('\nvn ', obj)
        self.assertEqual((info['model'], info['wheels'], info['lights']), ('COUPE_A', [], {}))
        self.assertEqual(set(info['meshes']), set(objects))
        self.assertIn('Default', info['lighting_materials'])
        # "CARSKIN": the paint's (Nfs6Ps2CarMeshController: "Default" without a paint)
        names = {x['lighting_material'] for x in info['meshes'].values()} - {'CARSKIN'}
        self.assertTrue(names <= set(info['lighting_materials']))

    def test_serializer_should_export_the_props_in_one_go_and_each_texture_once(self):
        from unittest.mock import patch
        from serializers import geometries, get_serializer

        (name, block, data) = require_file(self.path, lazy=False)
        serializer = get_serializer(block, data)
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        calls, exports = [], []
        export_scenes, model_export = geometries.export_scenes, geometries.Nfs6Ps2ModelExport

        def count_scenes(scenes, *args):
            calls.append(len(scenes))
            return export_scenes(scenes, *args)

        def count_exports(*args, **kwargs):
            exports.append(args)
            return model_export(*args, **kwargs)

        with (
            patch.object(geometries, 'export_scenes', count_scenes),
            patch.object(geometries, 'Nfs6Ps2ModelExport', count_exports),
            tempfile.TemporaryDirectory() as path,
        ):
            serializer.serialize(data, path, id=name, block=block)
        # Blender would start once: one call with a scene per prop; one export writing each texture once
        self.assertEqual((calls, len(exports)), ([5], 1))

    def test_meshes_of_one_name_should_keep_their_own_objects(self):
        from unittest.mock import patch
        from serializers import geometries, get_serializer

        (name, block, data) = require_file(self.path, lazy=False)
        serializer = get_serializer(block, data)
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        meshes = geometries.nfs6_ps2_solid_pack_meshes
        # every mesh twice: COUPE_A twice
        with (
            patch.object(geometries, 'nfs6_ps2_solid_pack_meshes', lambda pack: meshes(pack) * 2),
            tempfile.TemporaryDirectory() as path,
        ):
            serializer.serialize(data, path, id=name, block=block)
            props = sorted(x for x in os.listdir(os.path.join(path, 'props')) if x.startswith('COUPE_A'))
            infos = []
            for prop in props:
                with open(os.path.join(path, 'props', prop, 'model.json')) as f:
                    infos.append(json.load(f))
        self.assertEqual(props, ['COUPE_A__0', 'COUPE_A__5'])
        for prop, info in zip(props, infos):
            self.assertTrue(info['meshes'] and all(o.startswith(f'{prop}__') for o in info['meshes']))

    def test_serializer_should_write_the_animated_textures_settings(self):
        from serializers import get_serializer

        path = os.path.join(self.root, 'GLOBAL', 'ANIMATED.BUN')
        frames = [bin_hash('COUPE_SKIN1'), bin_hash('COUPE_SKIN2')]
        with open(path, 'wb') as f:
            f.write(self.models + _texture_anim_pack([('COUPE_SKIN1', 5, frames)]))
        (name, block, data) = require_file(path, lazy=False)
        self.assertEqual(block.pack(data, name=name), self.models + _texture_anim_pack([('COUPE_SKIN1', 5, frames)]))
        serializer = get_serializer(block, data)
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        with tempfile.TemporaryDirectory() as out:
            serializer.serialize(data, out, id=name, block=block)
            with open(os.path.join(out, 'props', 'COUPE_A', 'model.json')) as f:
                info = json.load(f)
            self.assertTrue(os.path.isfile(os.path.join(out, 'textures', 'COUPE_SKIN2.png')))
        self.assertEqual(
            info['textures']['COUPE_SKIN1']['animation'], {'fps': 5, 'frames': ['COUPE_SKIN1', 'COUPE_SKIN2']}
        )
        self.assertEqual(info['textures']['COUPE_SKIN2']['animation']['frames'], ['COUPE_SKIN2', 'COUPE_SKIN1'])

    def test_mesh_pack_should_export_with_the_textures_of_its_bundle(self):
        from library import require_resource
        from library.utils.id import join_id
        from serializers import Nfs6Ps2SolidPackSerializer, get_serializer
        from serializers.geometries import NFS6_PS2_MODEL_TEXTURE_PACKS, nfs6_ps2_pack_bundle

        (name, _, data) = require_file(self.path, lazy=False)
        index = next(i for i, c in enumerate(data['chunks']) if c['data'].get('chunk_id') == 0x80034000)
        (pack_id, block, pack) = require_resource(join_id(name, 'chunks', str(index), 'data'))[0]
        self.assertIs(nfs6_ps2_pack_bundle(pack_id), data)
        self.assertIsNone(nfs6_ps2_pack_bundle(name))
        serializer = get_serializer(block, pack)
        self.assertIsInstance(serializer, Nfs6Ps2SolidPackSerializer)
        self.assertEqual(
            [x.key for x in NFS6_PS2_MODEL_TEXTURE_PACKS if x.is_used_by(pack_id)],
            ['nfs6_ps2_globalb', 'nfs6_ps2_car_textures'],
        )
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        with tempfile.TemporaryDirectory() as path:
            serializer.serialize(pack, path, id=pack_id, block=block)
            with open(os.path.join(path, 'geometry.obj')) as f:
                objects = [x[2:] for x in f.read().splitlines() if x.startswith('o ')]
        self.assertIn('COUPE_A__COUPE_SKIN1', objects)
        self.assertFalse([x for x in objects if x.endswith('__untextured')])

    def test_chunks_should_be_named_before_they_are_loaded(self):
        from serializers.misc.json_utils import convert_bytes

        (_, _, data) = require_file(self.path, lazy=True)
        # the name in the header of a mesh pack (its path's file), of a mesh, read without parsing them
        rendered = convert_bytes(data)
        self.assertEqual(rendered['chunks'][0]['data']['__label__'], 'GEOMETRY')
        self.assertNotIn('__label__', rendered['chunks'][1]['data'])
        pack = data['chunks'][0]['data']
        pack.load()
        labels = [convert_bytes(c['data']).get('__label__') for c in pack['sub_chunks']]
        self.assertEqual(labels[:3], [None, 'COUPE_A', 'COUPE_TIRE_FRONT_A'])

    def test_mesh_should_export_alone_with_the_textures_of_its_bundle(self):
        from library import require_resource
        from library.utils.id import join_id
        from serializers import Nfs6Ps2MeshSerializer, get_serializer
        from serializers.geometries import NFS6_PS2_MODEL_TEXTURE_PACKS, nfs6_ps2_pack_bundle

        (name, _, data) = require_file(self.path, lazy=False)
        mesh_id = join_id(name, 'chunks', '0', 'data', 'sub_chunks', '2', 'data')
        (mesh_id, block, mesh) = require_resource(mesh_id)[0]
        self.assertIs(nfs6_ps2_pack_bundle(mesh_id), data)
        serializer = get_serializer(block, mesh)
        self.assertIsInstance(serializer, Nfs6Ps2MeshSerializer)
        # the tyre's textures (CARS/TEXTURES.BIN), GLOBALB for its lit draw groups
        self.assertEqual(
            [x.key for x in NFS6_PS2_MODEL_TEXTURE_PACKS if x.is_used_by(mesh_id)],
            ['nfs6_ps2_globalb', 'nfs6_ps2_car_textures'],
        )
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        with tempfile.TemporaryDirectory() as path:
            serializer.serialize(mesh, path, id=mesh_id, block=block)
            with open(os.path.join(path, 'geometry.obj')) as f:
                objects = [x[2:] for x in f.read().splitlines() if x.startswith('o ')]
            with open(os.path.join(path, 'model.json')) as f:
                info = json.load(f)
        self.assertTrue(objects)
        self.assertEqual({x.split('__')[0] for x in objects}, {'COUPE_TIRE_FRONT_A'})
        self.assertFalse([x for x in objects if x.endswith('__untextured')])
        self.assertEqual(set(info['meshes']), set(objects))

    def test_picked_texture_packs_should_stay_listed(self):
        from serializers.geometries import (
            NFS6_PS2_DRIVER_TEXTURES,
            NFS6_PS2_GLOBALB,
            NFS6_PS2_LOCATION_TEXTURES,
            NFS6_PS2_MODEL_TEXTURE_PACKS,
        )

        # without CARS/TEXTURES.BIN the car's textures are left for the race location's pack
        os.remove(os.path.join(self.root, 'CARS', 'TEXTURES.BIN'))
        (name, _, _) = require_file(self.path, lazy=False)

        def listed():
            return [x.key for x in NFS6_PS2_MODEL_TEXTURE_PACKS if x.is_used_by(name)]

        self.assertEqual(listed(), ['nfs6_ps2_globalb', 'nfs6_ps2_race_location_textures'])
        # a pack without the textures, or none: still listed, to pick another one
        NFS6_PS2_LOCATION_TEXTURES.pick(name, os.path.join(self.root, 'GLOBAL', 'GLOBALB.BUN'))
        self.assertEqual(listed(), ['nfs6_ps2_globalb', 'nfs6_ps2_race_location_textures'])
        NFS6_PS2_GLOBALB.pick(name, '')
        self.assertEqual(listed(), ['nfs6_ps2_globalb', 'nfs6_ps2_race_location_textures'])
        NFS6_PS2_DRIVER_TEXTURES.pick(name, '')
        self.assertIn('nfs6_ps2_driver_textures', listed())
        for linked in NFS6_PS2_MODEL_TEXTURE_PACKS:
            linked.pick(name, None)
        self.assertEqual(listed(), ['nfs6_ps2_globalb', 'nfs6_ps2_race_location_textures'])


class TestNfs6Ps2MeshEdits(unittest.TestCase):
    """Vertex, triangle and normal edits of a mesh (`Nfs6Ps2MeshSpatialEditable`): COUPE_TIRE_FRONT_A of the COUPE's
    bundle (lit draw groups with normals and one without)"""

    def setUp(self):
        from resources.blackbox.maps.nfs6_ps2 import Nfs6Ps2ModelBundle

        with open(CAR, 'rb') as f:
            raw = f.read()
        car = CompCompression().uncompress(BytesIO(raw), len(raw))
        self.bundle_block = Nfs6Ps2ModelBundle()
        self.bundle = self.bundle_block.unpack_from_bytes(car[8 + struct.unpack_from('<I', car, 4)[0] :])
        from resources.blackbox.geometries.nfs6_ps2 import Nfs6Ps2Mesh

        pack = self.bundle['chunks'][0]
        self.block = Nfs6Ps2Mesh()
        self.data = pack['data']['sub_chunks'][2]['data']

    def mesh(self):
        return nfs6_ps2_mesh(self.data)

    def test_vertices_are_places_of_the_mesh(self):
        mesh = self.mesh()
        vertices = self.block.mesh_vertices(self.data)
        self.assertEqual(len(vertices), len(set(mesh.vertices)))
        self.assertLess(len(vertices), len(mesh.vertices))
        self.assertEqual({tuple(v) for v in vertices}, set(mesh.vertices))
        polygons = self.block.mesh_polygons(self.data)
        self.assertEqual(len(polygons), len(mesh.triangles))
        handle = self.block.spatial_handles(self.data, 'vertex')[0]
        self.assertIsNone(handle['part'])
        self.assertTrue(handle['label'].startswith('Vertex 0 of draw group'))

    def test_move_writes_every_record_and_the_bounding_boxes(self):
        from library.spatial_edit import apply_spatial_moves
        from resources.blackbox.chunks import find_chunk

        mesh = self.mesh()
        handles = self.block.spatial_handles(self.data, 'vertex')
        top = max(handles, key=lambda h: h['position'][2])
        records = [r for r, v in enumerate(mesh.vertices) if list(v) == top['position']]
        header = find_chunk(self.data['sub_chunks'], 0x34003)
        box = dict(header['bounding_box_max'])
        target = [top['position'][0], top['position'][1], top['position'][2] + 0.25]
        changes, back = apply_spatial_moves(
            'tire', self.block, self.data, 'vertex', [{'id': top['id'], 'position': target}]
        )
        moved = self.mesh()
        self.assertEqual([list(moved.vertices[r]) for r in records], [target] * len(records))
        self.assertEqual(back[0]['position'], target)
        # the top of the boxes moves with it, nothing else of them
        self.assertAlmostEqual(header['bounding_box_max']['z'], box['z'] + 0.25, places=5)
        self.assertEqual((header['bounding_box_max']['x'], header['bounding_box_max']['y']), (box['x'], box['y']))
        # the mesh header's and the draw group's
        self.assertEqual(
            sorted(c['id'] for c in changes if c['op'] == 'set'),
            ['tire__sub_chunks/0/data/bounding_box_max/z', 'tire__sub_chunks/3/data/draw_groups/1/bounding_box_max/z'],
        )
        # written and read back
        bundle = self.bundle_block.unpack_from_bytes(self.bundle_block.pack(self.bundle))
        reread = nfs6_ps2_mesh(bundle['chunks'][0]['data']['sub_chunks'][2]['data'])
        self.assertEqual([list(reread.vertices[r]) for r in records], [target] * len(records))

    def test_normals_are_the_signed_bytes_of_the_records(self):
        from library.spatial_edit import apply_mesh_normals

        mesh = self.mesh()
        handles = self.block.spatial_handles(self.data, 'vertex')
        with_normals = [h for h in handles if h.get('normal')]
        self.assertTrue(with_normals)
        # a draw group without vu_flags 0x4000 has none
        self.assertTrue(any(h.get('normal') is None for h in handles))
        index = int(with_normals[0]['id'])
        apply_mesh_normals('tire', self.block, self.data, {index: [0.0, 0.0, 1.0]})
        records = self.block._layout(self.data).records(index)
        self.assertEqual({self.mesh().normals[r] for r in records}, {(0, 0, 127)})
        self.assertNotEqual(mesh.normals[records[0]], (0, 0, 127))
        # auto normals: within a few degrees of the stored ones
        auto = self.block.mesh_auto_normals(self.data, [int(h['id']) for h in with_normals[1:]])
        stored = self.block.mesh_vertex_normals(self.data)
        close = [
            sum(a * b for a, b in zip(normals[0], stored[v])) / max(1e-9, sum(c * c for c in stored[v]) ** 0.5) > 0.95
            for v, normals in auto.items()
            if normals[0] is not None
        ]
        self.assertGreater(sum(close) / len(close), 0.9)

    def test_triangles_have_the_texture_coordinates_of_their_records(self):
        mesh = self.mesh()
        layout = self.block._layout(self.data)
        orders = set()
        for index, polygon in enumerate(layout.polygons[:40]):
            if polygon is None:
                continue
            uvs = self.block.mesh_polygon_uvs(self.data, index)
            self.assertEqual([(uv['u'], uv['v']) for uv in uvs], [mesh.uvs[r] for r in polygon[3]])
            orders |= {uv['order'] for uv in uvs}
            properties = self.block.mesh_polygon_properties(self.data, index)
            self.assertEqual(properties['draw_group'], mesh.vertex_groups[polygon[3][0]])
        # odd vertices of a packet hold v before u
        self.assertEqual(orders, {'uv', 'vu'})


class TestNfs6Ps2CarSpecs(unittest.TestCase):
    """The CORVETTE's record of the car types table (GLOBALB chunk 0x34600, car type 0) and its paints (0x34601)"""

    def _bundle(self):
        with open(CAR_TYPE, 'rb') as f:
            raw = f.read()
        block = Nfs6Ps2ChunkBundle()
        return raw, block, block.unpack_from_bytes(raw)

    def test_car_type_should_be_read_and_remain_the_same(self):
        raw, block, data = self._bundle()
        self.assertEqual(block.pack(data), raw)

    def test_car_type_should_have_front_end_values(self):
        _, _, data = self._bundle()
        t = _chunk(data, 0x00034600)['car_types'][0]
        self.assertEqual((t['name'], t['manufacturer'], t['dashboard_geometry_path']), ('CORVETTE', 'CHEVROLET', ''))
        self.assertEqual((t['is_hp'], t['num_skins'], t['car_class'], t['open_top']), (0, 5, 1, 0))
        self.assertEqual(t['skins'][:5], [5, 1, 2, 4, 3])
        self.assertEqual((t['default_skin'], t['car_type'], t['usage_type']), (4, 0, 0))
        self.assertEqual((t['default_status'], t['cop_default_status'], t['language_info']), (1, 3, 0))
        self.assertEqual(t['traffic_weights'], [1, 1, 1, 1, 1])
        # left hand drive: the driver sits on the left (Y left)
        self.assertGreater(t['driver_position']['y'], 0.3)

    def test_car_type_should_have_sound_camera_and_gauges(self):
        _, _, data = self._bundle()
        t = _chunk(data, 0x00034600)['car_types'][0]
        sound = t['engine_sound']
        self.assertEqual((sound['region'], sound['sample_prefix'], sound['ai_sample']), ('NewECam', 'Cam', 1))
        self.assertEqual(
            (sound['rpm_pitch'], sound['pitch_offset'], sound['exhaust_mix']), (1600, 125, [10, 80, 120, 120])
        )
        self.assertEqual(len(sound['sample_volumes']), 12)
        camera = t['camera']
        self.assertEqual((camera['num_views'], camera['num_split_screen_views']), (3, 3))
        self.assertEqual([v['type'] for v in camera['views']], ['bumper', 'chase', 'chase', 'bumper'])
        chase = camera['views'][1]
        self.assertAlmostEqual(chase['distance'], 5.8, places=5)
        self.assertEqual((chase['pitch'], chase['raised_pitch']), (600, 9158))
        gauges = t['gauges']
        self.assertEqual((gauges['own_overlay'], gauges['tach_scale_rpm'], gauges['kmh_max']), (1, 7000, 320))
        self.assertEqual(gauges['tach_center'], {'x': 71, 'y': 72})

    def test_paints_should_have_colours(self):
        _, _, data = self._bundle()
        skins = _chunk(data, 0x00034601)['skins']
        self.assertEqual(len(skins), 5)
        self.assertTrue(all(x['car_type_index'] == 0 for x in skins))
        # one colour bit each
        self.assertTrue(all(bin(x['color_bit']).count('1') == 1 for x in skins))

    def test_json_should_import_back_byte_exact(self):
        raw, block, data = self._bundle()
        with tempfile.TemporaryDirectory() as path:
            out = Nfs6Ps2ChunkBundleSerializer().serialize(data, os.path.join(path, 'GLOBALB.BUN'), block=block)
            self.assertEqual(sorted(os.path.basename(x) for x in out), ['car_skins.json', 'car_types.json'])
            self.assertEqual(block.pack(Nfs6Ps2ChunkBundleSerializer.apply_json(data, out)), raw)
            # an edited value lands in its bytes, the rest stays
            with open(out[0] if out[0].endswith('car_types.json') else out[1]) as f:
                values = json.load(f)
            values['car_types'][0]['rigid_body']['mass'] = 2.0
            edited = os.path.join(path, 'car_types.json')
            with open(edited, 'w') as f:
                json.dump(values, f)
            changed = block.pack(Nfs6Ps2ChunkBundleSerializer.apply_json(data, [edited]))
            self.assertEqual(struct.unpack_from('<f', changed, 0x10 + 0x1E0)[0], 2.0)
            self.assertEqual(
                changed[: 0x10 + 0x1E0] + changed[0x10 + 0x1E4 :], raw[: 0x10 + 0x1E0] + raw[0x10 + 0x1E4 :]
            )

    def test_compressed_plain_bundle_should_be_no_track(self):
        # GLOBAL/GLOBALB.LZC: a chunk bundle without sceneries reads as Nfs6Ps2ChunkBundle (car spec JSON), not a track
        with open(GLOBALB, 'rb') as f:
            raw = f.read()
        compressed = CompCompression().compress(BytesIO(raw), len(raw))
        with tempfile.TemporaryDirectory() as path:
            file = os.path.join(path, 'GLOBALB.LZC')
            with open(file, 'wb') as f:
                f.write(compressed)
            (name, block, data) = require_file(file, lazy=False)
            self.assertIsInstance(block, Nfs6Ps2CompressedBlock)
            self.assertIs(type(block.possible_blocks[data['choice_index']]), Nfs6Ps2ChunkBundle)
            self.assertEqual(block.pack(data, name=name), compressed)


if __name__ == '__main__':
    unittest.main()
