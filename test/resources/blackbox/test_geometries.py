import os
import unittest

from library import require_file
from serializers.bitmaps import nfsu_texture_pack_textures, nfsu_texture_to_image
from serializers.geometries import bin_hash, find_nfsu_car_textures, nfsmw_car_runtime_texture, nfsu_geometry_meshes

VERTICES_CHUNK_ID = 0x00_13_4B_01


def _vertices_chunks(data):
    for c in data['chunks']:
        if c['data']['chunk_id'] != 0x80_13_40_10:
            continue
        for sc in c['data']['sub_chunks']:
            if sc['data']['chunk_id'] != 0x80_13_41_00:
                continue
            for x in sc['data']['sub_chunks']:
                if x['data']['chunk_id'] == VERTICES_CHUNK_ID:
                    yield x['data']


class TestNfsuGeometry(unittest.TestCase):
    def test_geometry_should_remain_the_same(self):
        (name, block, data) = require_file('test/samples/GEOMETRY.BIN')
        output = block.pack(data, name=name)
        with open('test/samples/GEOMETRY.BIN', 'rb') as bdata:
            original = bdata.read()
        self.assertEqual(original, output)
        self.assertTrue(all(c['vertices']['choice_index'] == 0 for c in _vertices_chunks(data)))

    def test_mesh_locations_follow_the_meshes_moved_by_an_edit(self):
        import copy
        import struct
        from io import BytesIO

        from library.context import ReadContext
        from resources.blackbox.chunks import walk_chunks

        (name, block, data) = require_file('test/samples/GEOMETRY.BIN', lazy=False)
        data = copy.deepcopy(data)
        # a padding chunk 128 bytes longer (the meshes' alignment) before the first mesh moves every mesh and the chunks
        # after the pack
        first_mesh = next(i for i, c in enumerate(data['chunks']) if c['data']['chunk_id'] == 0x80_13_40_10)
        padding = data['chunks'][first_mesh - 1]['data']
        padding['payload'] = padding['payload'] + bytes(128)
        output = block.pack(data, name=name)
        read = block.unpack(ReadContext(BytesIO(output)), name=name, read_bytes_amount=len(output))
        buffer = BytesIO(output)
        pack_end = 8 + read['data_length']
        chunks = {h.offset - 8: h for h in walk_chunks(buffer, 8, pack_end)}
        info = next(c['data'] for c in read['chunks'] if c['data']['chunk_id'] == 0x80_13_40_01)
        locations = next(x['data']['locations'] for x in info['sub_chunks'] if 'locations' in x['data'])
        self.assertTrue(locations)
        for location in locations:
            chunk = chunks[location['offset']]
            self.assertEqual((chunk.id, chunk.length + 8), (0x80_13_40_10, location['size']))
            header = output[chunk.offset : chunk.offset + 256]
            self.assertIn(struct.pack('<I', location['mesh_id']), header)
        pack_header = next(x['data'] for x in info['sub_chunks'] if 'unk_4' in x['data'])
        self.assertEqual(struct.unpack_from('<I', output, pack_header['unk_4'])[0], 0x80_03_40_20)

    def test_export_should_read_the_low_byte_of_a_texture_index(self):
        import copy

        (name, block, data) = require_file('test/samples/GEOMETRY.BIN', lazy=False)
        textures = [[texture for texture, _ in mesh.parts] for mesh in nfsu_geometry_meshes(data)]
        data = copy.deepcopy(data)

        def high_bytes(value):
            # every material's texture index with a byte above its low one set, which NFSU does not read
            if isinstance(value, dict):
                if 'texture_index' in value and 'indices_offset' in value:
                    value['texture_index'] |= 0x100
                for x in value.values():
                    high_bytes(x)
            elif isinstance(value, list):
                for x in value:
                    high_bytes(x)

        high_bytes(data)
        self.assertEqual([[texture for texture, _ in mesh.parts] for mesh in nfsu_geometry_meshes(data)], textures)

    def test_a_mesh_held_twice_keeps_a_location_per_copy(self):
        # NFSMW COPSUVL and RX8SPEEDT hold their KIT00_DRIVER_A twice: the n-th location of a mesh id is its n-th chunk
        import copy
        from io import BytesIO

        from library.context import ReadContext
        from resources.blackbox.chunks import walk_chunks

        (name, block, data) = require_file('test/samples/GEOMETRY.BIN', lazy=False)
        data = copy.deepcopy(data)
        # the second mesh replaced by a copy of the first, its location given the first one's id
        first, second = [i for i, c in enumerate(data['chunks']) if c['data']['chunk_id'] == 0x80_13_40_10][:2]
        ids = [
            next(x['data']['mesh_id'] for x in data['chunks'][i]['data']['sub_chunks'] if 'mesh_id' in x['data'])
            for i in (first, second)
        ]
        data['chunks'][second] = copy.deepcopy(data['chunks'][first])
        # the padding chunk after it keeps the next mesh on the meshes' alignment (0x80)
        with open('test/samples/GEOMETRY.BIN', 'rb') as f:
            original = f.read()
        length = next(h.length + 8 for h in walk_chunks(BytesIO(original), 8, len(original)) if h.id == 0x80_13_40_10)
        data['chunks'][second + 1]['data']['payload'] = bytes((-length - 8) % 0x80)
        info = next(c['data'] for c in data['chunks'] if c['data']['chunk_id'] == 0x80_13_40_01)
        locations = next(x['data']['locations'] for x in info['sub_chunks'] if 'locations' in x['data'])
        next(x for x in locations if x['mesh_id'] == ids[1])['mesh_id'] = ids[0]
        mesh_id = ids[0]

        output = block.pack(data, name=name)
        read = block.unpack(ReadContext(BytesIO(output)), name=name, read_bytes_amount=len(output))
        chunks = [
            h.offset - 8 for h in walk_chunks(BytesIO(output), 8, 8 + read['data_length']) if h.id == 0x80_13_40_10
        ]
        info = next(c['data'] for c in read['chunks'] if c['data']['chunk_id'] == 0x80_13_40_01)
        locations = next(x['data']['locations'] for x in info['sub_chunks'] if 'locations' in x['data'])
        self.assertEqual([x['offset'] for x in locations if x['mesh_id'] == mesh_id], chunks[:2])
        self.assertEqual(output, block.pack(read, name=name))

    def test_world_meshes_with_24_byte_vertices_should_be_read_and_remain_the_same(self):
        # a streamed section of NFSU world (STREAML1RA.BUN): its geometry pack has 24-byte vertices without normal
        (name, block, data) = require_file('test/samples/NFSU_B36.BUN', lazy=False)
        with open('test/samples/NFSU_B36.BUN', 'rb') as bdata:
            original = bdata.read()
        self.assertEqual(original, block.pack(data, name=name))
        geometry = next(c['data'] for c in data['chunks'] if c['data'].get('header') == 0x80_13_40_00)
        chunks = list(_vertices_chunks(geometry))
        self.assertTrue(chunks)
        self.assertTrue(all(c['vertices']['choice_index'] == 1 for c in chunks))
        for c in chunks:
            # alignment filler makes vertices start at an offset aligned to 128 bytes
            self.assertEqual(c['elevens'], b'\x11' * len(c['elevens']))
            self.assertLess(len(c['elevens']), 128)

    def test_car_export_should_have_the_vertex_colors(self):
        import tempfile

        from serializers import NfsuBinGeometrySerializer

        (name, block, data) = require_file('test/samples/GEOMETRY.BIN')
        serializer = NfsuBinGeometrySerializer()
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        with tempfile.TemporaryDirectory() as out:
            serializer.serialize(data, out, id=name, block=block)
            with open(os.path.join(out, 'geometry.obj')) as f:
                vertex_lines = [line.split() for line in f if line.startswith('v ')]
        # every vertex coloured, the stored ARGB as RGB / 255
        stored = [v['color'] for c in _vertices_chunks(data) for v in c['vertices']['data']]
        self.assertTrue(vertex_lines and all(len(line) == 7 for line in vertex_lines))
        exported = {tuple(round(float(x) * 255) for x in line[4:]) for line in vertex_lines}
        self.assertEqual(exported, {(c >> 16 & 0xFF, c >> 8 & 0xFF, c & 0xFF) for c in stored})

    def test_car_markers_should_be_dummies_of_their_parts(self):
        import copy

        from library.spatial_edit import data_at_path

        (_, block, data) = require_file('test/samples/GEOMETRY.BIN')
        self.assertIn('dummy', [k['kind'] for k in block.schema['spatial_edit']])
        handles = block.dummy_handles(data)
        mirror = next(h for h in handles if h['label'] == 'LEFT_SIDE_MIRROR of MIATA_BASE_A')
        self.assertEqual(mirror['part'], 'MIATA_BASE_A')
        marker = data_at_path(data, mirror['data_path'])
        self.assertEqual(mirror['position'], marker['matrix'][12:15])
        # a move writes the position row of the matrix, the axes kept
        values = block.spatial_move(data, 'dummy', mirror['id'], [0.25, 1.5, 0.75], None)
        self.assertEqual(list(values), [f'{mirror["data_path"]}/matrix'])
        matrix = values[f'{mirror["data_path"]}/matrix']
        self.assertEqual(matrix[12:15], [0.25, 1.5, 0.75])
        self.assertEqual(matrix[:12] + matrix[15:], marker['matrix'][:12] + marker['matrix'][15:])
        moved = copy.deepcopy(data)
        data_at_path(moved, mirror['data_path'])['matrix'] = matrix
        self.assertEqual(block.spatial_handle(moved, 'dummy', mirror['id'])['position'], [0.25, 1.5, 0.75])


class TestNfsuCollisionHull(unittest.TestCase):
    # the 350Z's collision hull (chunk 0x80034020 of CARS/350Z/GEOMETRY.BIN)
    SAMPLE = 'test/samples/NFSU_350Z_HULL.BUN'

    def test_hull_should_be_read_and_written_back(self):
        from library.loader import clear_file_cache

        clear_file_cache(self.SAMPLE)
        (name, block, data) = require_file(self.SAMPLE, lazy=False)
        with open(self.SAMPLE, 'rb') as f:
            self.assertEqual(block.pack(data, name=name), f.read())
        header, vertices, adjacency = [x['data'] for x in data['chunks'][0]['data']['sub_chunks']]
        self.assertEqual(header['name'], '350Z_CV')
        self.assertEqual(header['name_hash'], bin_hash('350Z_CV'))
        self.assertEqual(header['shape_type'], 1)
        self.assertEqual(header['num_vertices'], len(vertices['vertices']))
        self.assertEqual(header['num_adjacency'], len(adjacency['neighbours']))
        neighbours = adjacency['neighbours']
        for i, vertex in enumerate(vertices['vertices']):
            if vertex['num_neighbours']:
                self.assertEqual(vertex['index'], i)
            for j in neighbours[vertex['first_neighbour'] : vertex['first_neighbour'] + vertex['num_neighbours']]:
                other = vertices['vertices'][j]
                self.assertIn(
                    i, neighbours[other['first_neighbour'] : other['first_neighbour'] + other['num_neighbours']]
                )
        self.assertAlmostEqual(vertices['vertices'][0]['position']['x'], -2.097, places=3)


NFSU2_CAR_DIR = 'test/samples/claude_tmp/nfsu2/CARS/SUPRA'


class TestNfsuChunkNames(unittest.TestCase):
    def test_chunks_of_a_stream_section_should_be_named_after_it_before_they_are_loaded(self):
        from library.loader import clear_file_cache
        from serializers.misc.json_utils import convert_bytes

        clear_file_cache('test/samples/NFSU_B36.BUN')
        try:
            (_, _, data) = require_file('test/samples/NFSU_B36.BUN', lazy=True)
            labels = [c['data'].get('__label__') for c in convert_bytes(data)['chunks']]
            # the meshes of the geometry pack: their names in their headers
            mesh_labels = [convert_bytes(c['data']).get('__label__') for c in data['chunks'][3]['data']['chunks']]
        finally:
            clear_file_cache('test/samples/NFSU_B36.BUN')
        # the scenery's section number 236, then the geometry pack and texture pack of the section
        self.assertEqual([x for x in labels if x], ['B36', 'B36', 'B36'])
        self.assertEqual([x for x in mesh_labels if x][:2], ['XB_CT_2STORYB_2B_00', 'XO_GARBAGEBINA_1B_00_DEINST'])


@unittest.skipUnless(os.path.exists(f'{NFSU2_CAR_DIR}/GEOMETRY.BIN'), f'needs NFSU2 car samples in {NFSU2_CAR_DIR}')
class TestNfsu2CarGeometry(unittest.TestCase):
    def test_geometry_should_remain_the_same(self):
        path = f'{NFSU2_CAR_DIR}/GEOMETRY.BIN'
        (name, block, data) = require_file(path, lazy=False)
        with open(path, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))
        meshes = nfsu_geometry_meshes(data)
        self.assertIn('SUPRA_KIT00_BODY_A', [m.name for m in meshes])
        for mesh in meshes:
            for _, triangles in mesh.parts:
                self.assertTrue(all(0 <= i < len(mesh.vertices) for t in triangles for i in t))

    def test_compressed_textures_should_be_decoded(self):
        # car TEXTURES.BIN holds JDLZ- and HUFF-compressed textures; CARS/TEXTURES.BIN and GLOBALB.LZC are shared
        textures = find_nfsu_car_textures(f'{NFSU2_CAR_DIR}/GEOMETRY.BIN')
        names = {info['name'] for info, _, _ in textures.values()}
        self.assertIn('SUPRA_BADGING', names)
        self.assertIn('SUPRA_TIRE', names)
        self.assertIn('CHROME', names)
        (_, _, data) = require_file(f'{NFSU2_CAR_DIR}/TEXTURES.BIN')
        tpk = next(c['data'] for c in data['chunks'] if c['data'].get('chunk_id') == 0xB3300000)
        car_textures = nfsu_texture_pack_textures(tpk)
        self.assertEqual(len(car_textures), 71)
        for info, d3d_format, image_data in car_textures:
            image = nfsu_texture_to_image(info, d3d_format, image_data)
            self.assertEqual(image.size, (info['width'], info['height']))


class TestNfsmwWorldGeometry(unittest.TestCase):
    def test_world_section_should_be_read_and_remain_the_same(self):
        # a streamed section of NFSMW world (STREAML2RA.BUN): meshes with several vertex buffers (one per effect),
        # 36- and 60-byte vertices, null-terminated mesh names
        path = 'test/samples/NFSMW_C52.BUN'
        (name, block, data) = require_file(path, lazy=False)
        with open(path, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))
        geometry = next(c['data'] for c in data['chunks'] if c['data'].get('header') == 0x80_13_40_00)
        self.assertEqual(sorted(c['vertices']['choice_index'] for c in _vertices_chunks(geometry)), [0, 2, 2, 2, 2, 2])
        meshes = nfsu_geometry_meshes(geometry)
        self.assertTrue(meshes)
        for mesh in meshes:
            self.assertTrue(mesh.name)
            for _, triangles in mesh.parts:
                self.assertTrue(all(0 <= i < len(mesh.vertices) for t in triangles for i in t))


NFSMW_CAR_DIR = 'test/samples/claude_tmp/nfsmw/Cars/BMWM3GTR'


@unittest.skipUnless(os.path.exists(f'{NFSMW_CAR_DIR}/GEOMETRY.BIN'), f'needs NFSMW car samples in {NFSMW_CAR_DIR}')
class TestNfsmwCarGeometry(unittest.TestCase):
    def test_geometry_should_remain_the_same(self):
        path = f'{NFSMW_CAR_DIR}/GEOMETRY.BIN'
        (name, block, data) = require_file(path, lazy=False)
        with open(path, 'rb') as f:
            self.assertEqual(f.read(), block.pack(data, name=name))
        meshes = nfsu_geometry_meshes(data)
        self.assertEqual(len(meshes), 97)
        self.assertIn('BMWM3GTR_KIT00_BODY_A', [m.name for m in meshes])

    def test_every_texture_should_be_found(self):
        # light, window and driver textures are run time slots, shown as the car's textures in the default state
        path = f'{NFSMW_CAR_DIR}/GEOMETRY.BIN'
        (_, _, data) = require_file(path)
        textures = find_nfsu_car_textures(path)
        missing = set()
        for mesh in nfsu_geometry_meshes(data):
            for texture_id, _ in mesh.parts:
                if nfsmw_car_runtime_texture(texture_id, mesh.name, textures) not in textures:
                    missing.add(texture_id)
        # body paint (BMWM3GTR_SKIN1) is made by the game
        self.assertEqual(missing, {bin_hash('BMWM3GTR_SKIN1')})
        light = nfsmw_car_runtime_texture(bin_hash('BRAKELIGHT_LEFT'), 'BMWM3GTR_KIT00_LEFT_BRAKELIGHT_A', textures)
        self.assertEqual(light, bin_hash('BMWM3GTR_KIT00_BRAKELIGHT_OFF'))


NFSU_SECTION = 'test/samples/NFSU_B36.BUN'
# NFSU2 TRACKS/STREAML4RB.BUN section B42 and its only mesh, TRN_HILLRIDGE_WORLD_LOD
NFSU2_SECTION = 'test/samples/NFSU2_B42.BUN'
NFSU2_SOLID = 'chunks/2/data/chunks/2/data'
# the 4th mesh of the section's geometry pack: two materials, the first drawn with ARC_BUILD_135 of the section's texture
# pack
NFSU_SOLID = 'chunks/3/data/chunks/5/data'


class TestNfsuSolids(unittest.TestCase):
    """A mesh descriptor of a stream section (`NfsuMeshDescriptorChunk`): its export and the model editor's edits"""

    def setUp(self):
        from library.utils.id import join_id, path_to_name
        from resources.blackbox.geometries.nfsu import NfsuMeshDescriptorChunk
        from resources.blackbox.maps.nfsu import NfsuChunkBundle

        self.id = join_id(path_to_name(NFSU_SECTION), NFSU_SOLID)
        # a copy of its own: the edits change it, not the cached file other tests read
        self.bundle_block = NfsuChunkBundle()
        with open(NFSU_SECTION, 'rb') as f:
            self.bundle = self.bundle_block.unpack_from_bytes(f.read())
        self.block = NfsuMeshDescriptorChunk()
        self.data = self.bundle['chunks'][3]['data']['chunks'][5]['data']

    def test_should_export_with_the_textures_of_its_bundle_and_its_shading(self):
        import json
        import tempfile

        from serializers import NfsuSolidSerializer

        serializer = NfsuSolidSerializer()
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        with tempfile.TemporaryDirectory() as out:
            paths = serializer.serialize(self.data, out, id=self.id, block=self.block)
            self.assertTrue(os.path.exists(os.path.join(out, 'textures', 'ARC_BUILD_135.png')))
            with open(next(p for p in paths if p.endswith('model.json'))) as f:
                model = json.load(f)
        # an NFSU mesh (header version 0x13); world effect, the texture's alpha_usage_type 0 and alpha_blend_type 0
        self.assertEqual(model['game'], 'nfsu')
        name = next(x for x in model['objects'] if x.endswith('__ARC_BUILD_135'))
        self.assertEqual(model['objects'][name], {'effect': 'world', 'alpha_test': False, 'blend': 'none'})
        self.assertEqual(model['texture_names'], {str(bin_hash('ARC_BUILD_135')): 'ARC_BUILD_135'})

    def test_nfsu2_mesh_should_export_as_nfsu2(self):
        import json
        import tempfile

        from library.utils.id import join_id, path_to_name
        from resources.blackbox.geometries.nfsu import NfsuMeshDescriptorChunk
        from serializers import NfsuSolidSerializer

        (_, _, bundle) = require_file(NFSU2_SECTION, lazy=False)
        serializer = NfsuSolidSerializer()
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        with tempfile.TemporaryDirectory() as out:
            paths = serializer.serialize(
                bundle['chunks'][2]['data']['chunks'][2]['data'],
                out,
                id=join_id(path_to_name(NFSU2_SECTION), NFSU2_SOLID),
                block=NfsuMeshDescriptorChunk(),
            )
            with open(next(p for p in paths if p.endswith('model.json'))) as f:
                model = json.load(f)
        self.assertEqual(model['game'], 'nfsu2')
        self.assertEqual({x['effect'] for x in model['objects'].values()}, {'world'})

    def test_nfsu2_runway_lights_and_scrolling_should_follow_the_game(self):
        from serializers.geometries import NfsuMesh, nfsu_object_effect, nfsu_texture_scroll

        mesh = NfsuMesh(0, 'XO_RUNWAYLIGHTA_1A_BK_00')
        mesh.game = 'nfsu2'
        mesh.parts = [(bin_hash('SFX_PULSEBLINKA_BK'), []), (bin_hash('XO_RUNWAYLIGHT'), [])]
        self.assertEqual(nfsu_object_effect(mesh, 0), 'runwaylight')
        self.assertEqual(nfsu_object_effect(mesh, 1), 'world')
        mesh.game = 'nfsu'
        self.assertEqual(nfsu_object_effect(mesh, 0), 'world')
        info = {'scroll_type': 1, 'scroll_speed_s': 1920, 'scroll_speed_t': 0, 'scroll_time_step': 256}
        info.update(offset_s=0, offset_t=0)
        self.assertEqual(nfsu_texture_scroll(info, 'nfsu2')['speed'], [1.875, 0.0])
        self.assertEqual(nfsu_texture_scroll(info)['speed'], [1920 / 32768, 0.0])

    def test_nfsmw_mesh_should_export_its_materials_effects(self):
        import json
        import tempfile

        from library.utils.id import join_id, path_to_name
        from resources.blackbox.geometries.nfsu import NfsuMeshDescriptorChunk
        from serializers import NfsuSolidSerializer
        from serializers.geometries import nfsu_object_effect

        # TRN_TC_CITYCENTERA01_CHOP_C12_0 of NFSMW STREAML2RA.BUN section C52: materials of the normal map, reflect
        # and world effects
        (_, _, bundle) = require_file('test/samples/NFSMW_C52.BUN', lazy=False)
        serializer = NfsuSolidSerializer()
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        with tempfile.TemporaryDirectory() as out:
            paths = serializer.serialize(
                bundle['chunks'][1]['data']['chunks'][2]['data'],
                out,
                id=join_id(path_to_name('test/samples/NFSMW_C52.BUN'), 'chunks/1/data/chunks/2/data'),
                block=NfsuMeshDescriptorChunk(),
            )
            with open(next(p for p in paths if p.endswith('model.json'))) as f:
                model = json.load(f)
        self.assertEqual(model['game'], 'nfsmw')
        # the sample has no texture pack: every part is "untextured", one object
        mesh = nfsu_geometry_meshes({'chunks': [{'data': bundle['chunks'][1]['data']['chunks'][2]['data']}]})[0]
        self.assertEqual(
            [nfsu_object_effect(mesh, k) for k in range(len(mesh.parts))],
            ['worldnormalmap', 'worldreflect', 'world', 'worldreflect'],
        )

    def test_move_should_write_every_record_and_the_bounding_boxes(self):
        from library.spatial_edit import apply_spatial_moves

        layout = self.block._layout(self.data)
        handles = self.block.spatial_handles(self.data, 'vertex')
        top = max(handles, key=lambda h: h['position'][2])
        records = layout.records(int(top['id']))
        header = data_at(self.data, layout.header_path)
        box = dict(header['bounding_box_max']['vector'])
        target = [top['position'][0], top['position'][1], top['position'][2] + 0.5]
        changes, back = apply_spatial_moves(
            'solid', self.block, self.data, 'vertex', [{'id': top['id'], 'position': target}]
        )
        self.assertEqual(back[0]['position'], target)
        self.assertEqual(
            {tuple(data_at(self.data, layout.record_paths[r])['position'].values()) for r in records}, {tuple(target)}
        )
        # the tops of the mesh's box and of the boxes of its materials move with it, nothing else of them
        self.assertAlmostEqual(header['bounding_box_max']['vector']['z'], box['z'] + 0.5, places=5)
        self.assertEqual(header['bounding_box_max']['vector']['x'], box['x'])
        ids = sorted(c['id'] for c in changes if c['op'] == 'set' and 'bounding_box' in c['id'])
        self.assertIn('solid__sub_chunks/0/data/bounding_box_max/vector/z', ids)
        self.assertTrue(any('/materials/' in x for x in ids))
        # written and read back byte for byte as the block writes it
        self.assertEqual(self.bundle_block.unpack_from_bytes(self.bundle_block.pack(self.bundle)), self.bundle)

    def test_triangles_should_have_their_records_texture_coordinates_and_material(self):
        layout = self.block._layout(self.data)
        vertices = [data_at(self.data, path) for path in layout.record_paths]
        for index, polygon in enumerate(layout.polygons):
            if polygon is None:
                continue
            uvs = self.block.mesh_polygon_uvs(self.data, index)
            self.assertEqual(
                [(uv['u'], uv['v']) for uv in uvs], [(vertices[r]['u'], vertices[r]['v']) for r in polygon[3]]
            )
            properties = self.block.mesh_polygon_properties(self.data, index)
            self.assertEqual(properties['effect'], 'world')
            self.assertIn(properties['texture_hash'], layout.textures)
        first = self.block.mesh_polygon_properties(self.data, 0)
        self.assertEqual((first['material'], first['texture_hash']), (0, bin_hash('ARC_BUILD_135')))
        # world meshes (24-byte vertices) have no normals
        self.assertTrue(all(h.get('normal') is None for h in self.block.spatial_handles(self.data, 'vertex')))

    def test_triangles_after_a_face_left_out_should_keep_their_material(self):
        from resources.blackbox.geometries.nfsu import _NfsuSolidLayout

        whole = _NfsuSolidLayout(self.data).triangle_materials
        self.assertGreater(len(set(whole)), 1)
        # the first face indexing past the vertices: left out, every later one keeps its own material
        container = next(x for x in self.data['sub_chunks'] if x['data'].get('chunk_id') == 0x80134100)
        faces = next(x for x in container['data']['sub_chunks'] if x['data'].get('chunk_id') == 0x00134B03)
        faces['data']['faces'][0] = [0xFFFF, 0, 1]
        self.assertEqual(_NfsuSolidLayout(self.data).triangle_materials, whole[1:])

    def _move_top_vertex(self, bundle_block, bundle, data, mesh_id: str):
        """Moves the highest vertex of a mesh up by 0.5: its records and the mesh's box follow, the file writes back
        the same"""
        from library.spatial_edit import apply_spatial_moves

        layout = self.block._layout(data)
        top = max(self.block.spatial_handles(data, 'vertex'), key=lambda h: h['position'][2])
        target = [top['position'][0], top['position'][1], top['position'][2] + 0.5]
        changes, back = apply_spatial_moves(
            mesh_id, self.block, data, 'vertex', [{'id': top['id'], 'position': target}]
        )
        self.assertEqual(back[0]['position'], target)
        records = layout.records(int(top['id']))
        self.assertEqual(
            {tuple(data_at(data, layout.record_paths[r])['position'].values()) for r in records}, {tuple(target)}
        )
        self.assertTrue(any('bounding_box_max' in c['id'] for c in changes))
        # written, read and written again to the same bytes (bytes: NFSMW tangents may be NaN, never equal)
        written = bundle_block.pack(bundle)
        self.assertEqual(bundle_block.pack(bundle_block.unpack_from_bytes(written)), written)
        return layout, records

    def test_nfsmw_mesh_should_be_edited_over_its_vertex_buffers_as_exported(self):
        import numpy as np

        from resources.blackbox.maps.nfsu import NfsuChunkBundle

        # TRN_TC_CITYCENTERA01_CHOP_C12_0 (see above): 4 materials of 3 effects, a vertex buffer each (a new one at
        # every change of effect)
        bundle_block = NfsuChunkBundle()
        with open('test/samples/NFSMW_C52.BUN', 'rb') as f:
            bundle = bundle_block.unpack_from_bytes(f.read())
        data = bundle['chunks'][1]['data']['chunks'][2]['data']
        layout = self.block._layout(data)
        mesh = nfsu_geometry_meshes({'chunks': [{'data': data}]})[0]
        # the records and triangles as the export numbers them
        self.assertTrue(np.allclose(np.array(mesh.vertices), layout.positions))
        self.assertEqual(
            [p[3] for p in layout.polygons if p], [tuple(t) for _, ts in mesh.parts for t in ts if len(set(t)) == 3]
        )
        self.assertEqual(len({p.rsplit('/data/vertices/', 1)[0] for p in layout.record_paths}), 4)
        self.assertEqual(self.block.mesh_polygon_properties(data, 0)['effect'], 'WorldNormalMap')
        self._move_top_vertex(bundle_block, bundle, data, 'mw_solid')

    def test_nfsu2_mesh_should_be_edited(self):
        from resources.blackbox.maps.nfsu import NfsuChunkBundle

        bundle_block = NfsuChunkBundle()
        with open(NFSU2_SECTION, 'rb') as f:
            bundle = bundle_block.unpack_from_bytes(f.read())
        data = bundle['chunks'][2]['data']['chunks'][2]['data']
        self._move_top_vertex(bundle_block, bundle, data, 'u2_solid')
        self.assertEqual(self.block.mesh_polygon_properties(data, 0)['effect'], 'world')


def data_at(data, path):
    from library.spatial_edit import data_at_path

    return data_at_path(data, path)


class TestNfsuSolidVolume(unittest.TestCase):
    """The volume of a mesh's box and its triangles per unit of it (NFSU2's and NFSMW's mesh headers: the scenery's
    level of detail) follow a vertex move"""

    def check_vertex_move(self, path: str, fields: str, triangles: str):
        from library.spatial_edit import apply_spatial_moves
        from resources.blackbox.geometries.nfsu import NfsuMeshDescriptorChunk
        from resources.blackbox.maps.nfsu import NfsuChunkBundle

        bundle_block = NfsuChunkBundle()
        with open(path, 'rb') as f:
            bundle = bundle_block.unpack_from_bytes(f.read())
        block = NfsuMeshDescriptorChunk()
        pack = next(c['data'] for c in bundle['chunks'] if c['data'].get('header') == 0x80_13_40_00)
        # the pack's first mesh descriptor
        data = next(c['data'] for c in pack['chunks'] if c['data'].get('chunk_id') == 0x80_13_40_10)
        layout = block._layout(data)
        header = data_at(data, layout.header_path)
        handles = block.spatial_handles(data, 'vertex')
        highest = max(handles, key=lambda h: h['position'][2])
        apply_spatial_moves(
            'solid',
            block,
            data,
            'vertex',
            [{'id': highest['id'], 'position': [*highest['position'][:2], highest['position'][2] + 5]}],
        )
        low, high = header['bounding_box_min']['vector'], header['bounding_box_max']['vector']
        volume = (high['x'] - low['x']) * (high['y'] - low['y']) * (high['z'] - low['z'])
        self.assertAlmostEqual(header[fields][0], volume, delta=volume * 1e-5)
        self.assertAlmostEqual(header[fields][1], header[triangles] / header[fields][0], delta=1e-6)
        # written and read back as edited (NFSMW's sample has NaN tangents: compared as bytes)
        packed = bundle_block.pack(bundle)
        self.assertEqual(bundle_block.pack(bundle_block.unpack_from_bytes(packed)), packed)

    def test_nfsu2_mesh(self):
        self.check_vertex_move('test/samples/NFSU2_N33.BUN', 'nfsu2_volume_density', 'unk7')

    def test_nfsmw_mesh(self):
        self.check_vertex_move('test/samples/NFSMW_C52.BUN', 'volume_density', 'faces_amount')
