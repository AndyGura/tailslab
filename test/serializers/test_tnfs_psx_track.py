import json
import os
import shutil
import tempfile
import unittest

from library import require_file
from library.utils.id import join_id, path_to_name
from resources.eac.maps import TnfsPsxTriMap, TriMap, TriMapWithCrcFooter
from resources.eac.psx import psx_crc16
from serializers import get_serializer
from serializers.misc.tnfs_psx_track import tnfs_psx_bitmap_index, tnfs_psx_track_textures

SAMPLES = os.path.join(os.path.dirname(__file__), '..', 'samples')


class TestTnfsPsxTrackTextures(unittest.TestCase):
    def test_textures_are_found_by_id_as_the_game_finds_them(self):
        found = tnfs_psx_track_textures([['01A0', '01B1', '0300', 'hrz0', '03C0']])
        self.assertEqual((0, '01A0'), found.terrain[3])
        # the second name the loader tries
        self.assertEqual((0, '01B1'), found.terrain[4])
        self.assertEqual((0, '03C0'), found.terrain[11])
        self.assertNotIn(5, found.terrain)
        self.assertEqual({3: (0, '0300')}, found.bitmaps)

    def test_the_rally_textures_take_their_places_first(self):
        found = tnfs_psx_track_textures([['01A0'], ['01A0', '01B0']])
        self.assertEqual((0, '01A0'), found.terrain[3])
        self.assertEqual((1, '01B0'), found.terrain[4])

    def test_ga_images_take_the_ids_after_the_last_texture(self):
        found = tnfs_psx_track_textures([['01A0', '18C0', 'ga00', 'ga01']])
        self.assertEqual(
            {57: (0, 'ga00'), 58: (0, 'ga00'), 59: (0, 'ga00')}, {k: found.terrain[k] for k in (57, 58, 59)}
        )
        self.assertEqual((0, 'ga01'), found.terrain[60])
        # no ga01 without ga00
        found = tnfs_psx_track_textures([['01A0', 'ga01']])
        self.assertEqual({3}, set(found.terrain))

    def test_bitmap_index_of_a_frame(self):
        self.assertEqual(5, tnfs_psx_bitmap_index(20))
        self.assertEqual(7, tnfs_psx_bitmap_index(20, 2))
        self.assertEqual(5, tnfs_psx_bitmap_index(22))


class TestTnfsPsxTrack(unittest.TestCase):
    """A PlayStation track made of the PC sample (`ZAL1.TRI`: the PC AL1.TRI with the footer, the same bytes as the
    disc's), a PSH of its textures made of the prop textures sample and the prop samples"""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp()
        with open(os.path.join(SAMPLES, 'AL1.TRI'), 'rb') as f:
            tri = f.read()
        cls.tri_bytes = tri + b'CRCF' + (12).to_bytes(4, 'little') + psx_crc16(tri).to_bytes(4, 'little')
        cls.tri_path = os.path.join(cls.folder, 'ZAL1.TRI')
        with open(cls.tri_path, 'wb') as f:
            f.write(cls.tri_bytes)
        for name in ('ZAL1_POR.FAM', 'ZAL1_PSH.FAM'):
            shutil.copy(os.path.join(SAMPLES, name), os.path.join(cls.folder, name))
        # the time of day's PSH: the images of the props' PSH named as a texture, a prop bitmap and a fence
        from resources.eac.archives import ShppBlock

        _, _, fam = require_file(os.path.join(SAMPLES, 'ZAL1_PSH.FAM'))
        psh = dict(fam['children'][0]['item']['data'])
        children = [dict(c) for c in psh['children']]
        for child, alias in zip(children, ['06A0', '0500', 'ga00', '06C1']):
            child['alias'] = alias
        psh['children'] = children
        psh_path = os.path.join(cls.folder, 'ZAL1A.PSH')
        with open(psh_path, 'wb') as f:
            f.write(ShppBlock().pack(psh))
        cls.id = path_to_name(cls.tri_path)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_footer_makes_it_a_playstation_track_written_back_byte_exact(self):
        _, block, data = require_file(self.tri_path)
        self.assertIsInstance(block, TnfsPsxTriMap)
        self.assertEqual(self.tri_bytes, block.pack(data))
        _, pc_block, _ = require_file(os.path.join(SAMPLES, 'AL1.TRI'))
        self.assertNotIsInstance(pc_block, TnfsPsxTriMap)
        self.assertIsInstance(pc_block, TriMap)

    def test_footer_of_a_track_not_named_z_keeps_the_pc_export(self):
        # TNFS SE's SIMDATA/MISC/AL22.TRI: the PC layout with the footer, its textures in the track's FAM
        path = os.path.join(self.folder, 'AL22.TRI')
        with open(path, 'wb') as f:
            f.write(self.tri_bytes)
        _, block, data = require_file(path)
        self.assertIsInstance(block, TriMapWithCrcFooter)
        self.assertNotIsInstance(block, TnfsPsxTriMap)
        self.assertEqual(self.tri_bytes, block.pack(data))
        self.assertEqual('TriMapSerializer', type(get_serializer(block, data)).__name__)

    def test_footer_crc_follows_an_edit(self):
        _, block, data = require_file(self.tri_path)
        edited = {**data, 'fence_texture_id': data['fence_texture_id'] + 1}
        packed = block.pack(edited)
        self.assertEqual(packed[-4:], psx_crc16(packed[:-12]).to_bytes(4, 'little'))
        self.assertNotEqual(packed[-4:], self.tri_bytes[-4:])

    def test_chunk_export_writes_the_textures_of_its_own_files(self):
        _, block, data = require_file(self.tri_path)
        out = tempfile.mkdtemp()
        try:
            serializer = get_serializer(block, data)
            prop_chunks = sorted({p['road_point_idx'] // 4 for p in data['props'] if p['road_point_idx'] >= 0})
            result = serializer.serialize_chunks(data, out, self.id, block, [0, *prop_chunks[:3]])
            textures = os.path.join(out, 'textures')
            self.assertTrue(os.path.isfile(os.path.join(textures, 'background', 'ZAL1A', '06A0.png')))
            self.assertTrue(os.path.isfile(os.path.join(textures, 'foreground', 'ZAL1A', '0500.png')))
            self.assertTrue(os.path.isfile(os.path.join(textures, 'props', '0', '0', 'geometry.obj')))
            self.assertEqual([], result['files'])
            with open(os.path.join(out, 'terrain_chunk_0.obj')) as f:
                objects = [line.split()[1] for line in f if line.startswith('o ')]
            # the textures of the PSH, the viewer's placeholder for an id without an image
            materials = {x.split('_')[-1] for x in objects}
            self.assertTrue(materials)
            self.assertTrue(all(x.startswith(('background/ZAL1A/', 'background/missing/')) for x in materials))
            dummies = []
            for k in prop_chunks[:3]:
                with open(os.path.join(out, f'terrain_chunk_{k}_extra.json')) as f:
                    dummies += json.load(f)['dummies']
            bitmaps = [d['properties']['texture'] for d in dummies if d['properties']['type'] == 'bitmap']
            self.assertIn('ZAL1A/0500', bitmaps)
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_whole_export_writes_the_textures_by_its_settings_and_lists_them(self):
        from unittest import mock

        from serializers import ShppArchiveSerializer
        from serializers.geometries import OrixGeometrySerializer

        _, block, data = require_file(self.tri_path)
        out = tempfile.mkdtemp()
        serializer = get_serializer(block, data)
        serializer.patch_settings(
            {
                'geometry__save_obj': True,
                'geometry__save_blend': False,
                'geometry__export_to_gg_web_engine': False,
                'maps__save_as_chunked': False,
                'maps__save_spherical_skybox_texture': False,
                'maps__add_props_to_obj': False,
            }
        )
        models_settings = []
        serialize_model = OrixGeometrySerializer.serialize

        def recorded(model_serializer, *args, **kwargs):
            models_settings.append(model_serializer.settings)
            return serialize_model(model_serializer, *args, **kwargs)

        try:
            with (
                mock.patch.object(OrixGeometrySerializer, 'serialize', recorded),
                mock.patch.object(ShppArchiveSerializer, 'serialize_sky', return_value=[]) as sky,
            ):
                files = [os.path.relpath(x, out) for x in serializer.serialize(data, out, id=self.id, block=block)]
            self.assertIn(os.path.join('textures', 'background', 'ZAL1A', '06A0.png'), files)
            self.assertIn(os.path.join('textures', 'props', '0', '0', 'geometry.obj'), files)
            # the props' models by the export's settings, no sky without `maps__save_spherical_skybox_texture`
            self.assertTrue(models_settings)
            self.assertTrue(all(x is serializer.settings for x in models_settings))
            sky.assert_not_called()
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_edit_texture_finds_the_images_in_their_files(self):
        _, block, data = require_file(self.tri_path)
        props = [k for k, p in enumerate(data['props']) if p['road_point_idx'] >= 0]
        by_type = {}
        for k in props:
            descr = data['prop_descr'][data['props'][k]['prop_descr_idx']]
            by_type.setdefault((descr['type'], descr['data']['data']['resource_id']), k)
        bitmap = block.spatial_textures(data, 'prop', [str(by_type[('bitmap', 20)])], self.id)
        self.assertEqual('foreground/ZAL1A/0500', bitmap[0].name)
        self.assertEqual(
            join_id(path_to_name(os.path.join(self.folder, 'ZAL1A.PSH')), 'children/1/item/data'), bitmap[0].resource_id
        )
        model = block.spatial_textures(data, 'prop', [str(by_type[('model', 0)])], self.id)
        psh_fam = path_to_name(os.path.join(self.folder, 'ZAL1_PSH.FAM'))
        self.assertTrue(
            model and all(x.resource_id.startswith(join_id(psh_fam, 'children/0/item/data/')) for x in model)
        )
        # the texture of a strip at the vertex: the image found, else why not
        chunk, strip = next(
            (i, j)
            for i, t in enumerate(data['terrain'])
            for j, tid in enumerate(t['texture_ids'])
            if tid == 18 and j < 5
        )
        terrain = block.spatial_textures(data, 'terrain_vertex', [f'{chunk}/0/{strip + 1}'], self.id)
        self.assertIn('background/ZAL1A/06A0', [x.name for x in terrain])
        found = next(x for x in terrain if x.name == 'background/ZAL1A/06A0')
        self.assertEqual(
            join_id(path_to_name(os.path.join(self.folder, 'ZAL1A.PSH')), 'children/0/item/data'), found.resource_id
        )
        self.assertTrue(all(x.resource_id or x.missing for x in terrain))

    def test_area_textures_are_the_images_of_the_ids(self):
        # the area panel's thumbnails: every id with an image, by the path the chunk export writes it at
        _, block, data = require_file(self.tri_path)
        textures = get_serializer(block, data).area_textures(data, block, self.id)
        self.assertEqual('background/ZAL1A/06A0', textures['terrain'][18])
        self.assertNotIn(0, textures['terrain'])
        # `ga00` takes the ids after the last texture found (here below the fences' 32..63)
        self.assertIn('background/ZAL1A/ga00', textures['terrain'].values())
        self.assertEqual({}, textures['fence'])
        # a PC track without its FAM: no images
        _, pc_block, pc_data = require_file(os.path.join(SAMPLES, 'AL1.TRI'))
        pc_id = path_to_name(os.path.join(SAMPLES, 'AL1.TRI'))
        self.assertEqual(
            {'terrain': {}, 'fence': {}}, get_serializer(pc_block, pc_data).area_textures(pc_data, pc_block, pc_id)
        )

    def test_edit_model_finds_the_models_of_the_props(self):
        from api.endpoints.resource_api import ResourceAPI

        _, block, data = require_file(self.tri_path)
        kinds = {}
        for k, prop in enumerate(data['props']):
            descr = data['prop_descr'][prop['prop_descr_idx']]
            kinds.setdefault((descr['type'], descr['data']['data']['resource_id']), k)
        model = block.spatial_models(data, 'prop', [str(kinds[('model', 0)]), str(kinds[('model', 0)])], self.id)
        por_fam = path_to_name(os.path.join(self.folder, 'ZAL1_POR.FAM'))
        self.assertEqual(1, len(model))
        self.assertEqual(join_id(por_fam, 'children/0/item/data'), model[0].resource_id)
        self.assertTrue(model[0].name.endswith('(Model 0)'))
        # a bitmap draws no model; one of an index past the models: why it is not found
        self.assertEqual([], block.spatial_models(data, 'prop', [str(kinds[('bitmap', 20)])], self.id))
        far = next((k for (t, r), k in kinds.items() if t == 'model' and r > 1), None)
        if far is not None:
            missing = block.spatial_models(data, 'prop', [str(far)], self.id)
            self.assertIsNone(missing[0].resource_id)
            self.assertIn('Z<track>_POR.FAM has no model', missing[0].missing)
        self.assertEqual([], block.spatial_models(data, 'terrain_vertex', ['0/0/0'], self.id))
        # through the endpoint
        api = ResourceAPI.__new__(ResourceAPI)
        self.assertEqual(
            [m.as_dict() for m in model], ResourceAPI.spatial_models(api, self.id, 'prop', [kinds[('model', 0)]])
        )
        # the viewer draws the models again when their file changes in its tab
        sources = get_serializer(block, data).asset_sources(data, block, self.id)
        self.assertIn(por_fam, sources)


if __name__ == '__main__':
    unittest.main()
