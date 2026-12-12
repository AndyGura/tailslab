import os
import shutil
import tempfile
import unittest

from api.endpoints.resource_api import ResourceAPI
from library import require_resource
from library.texture_refs import ModelRef, TextureRef, archive_textures, exported_resource, unique_textures
from library.utils.id import join_id, path_to_name
from serializers.blackbox_textures import blackbox_texture_packs, blackbox_texture_refs
from serializers.misc.pack_textures import texture_pack_entries

SAMPLES = os.path.join(os.path.dirname(__file__), '..', 'samples')


def _sample_id(name: str) -> str:
    return path_to_name(os.path.normpath(os.path.join(SAMPLES, name)))


class TestExportedResource(unittest.TestCase):
    def test_image_of_a_compressed_shpi(self):
        # TNFS AL1.QFS: a SHPI in a QFS, its images exported as "<alias>.png"
        qfs = _sample_id('AL1.QFS')
        (_, _, data), _ = require_resource(qfs)
        aliases = [c['alias'] for c in data['data']['children']]
        k = next(i for i, alias in enumerate(aliases) if not alias.startswith('!'))
        expected = join_id(qfs, 'data', 'children', str(k), 'item', 'data')
        self.assertEqual(expected, exported_resource(qfs, aliases[k]))
        # the export's names ignore case (Windows and macOS file systems)
        self.assertEqual(expected, exported_resource(qfs, aliases[k].swapcase()))
        self.assertIsNone(exported_resource(qfs, 'no such image'))
        self.assertEqual(join_id(qfs, 'data'), exported_resource(qfs, ''))

    def test_folders_of_a_tnfs_car(self):
        # a CFM's WWWW names its items' folders: the images of the high-poly model's SHPI are in "high-poly-assets"
        cfm = _sample_id('TSUPRA.CFM')
        (_, _, data), _ = require_resource(cfm)
        shpi = data['children'][1]['item']['data']
        k = next(i for i, c in enumerate(shpi['children']) if not c['alias'].startswith('!'))
        self.assertEqual(
            join_id(cfm, 'children', '1', 'item', 'data', 'children', str(k), 'item', 'data'),
            exported_resource(cfm, f'high-poly-assets/{shpi["children"][k]["alias"]}'),
        )
        self.assertIsNone(exported_resource(cfm, 'no-such-folder/topv'))

    def test_archive_textures(self):
        qfs = _sample_id('AL1.QFS')
        (_, _, data), _ = require_resource(qfs)
        alias = next(c['alias'] for c in data['data']['children'] if not c['alias'].startswith('!'))
        refs = archive_textures(qfs, [alias, None, 'nope', alias], 'the QFS')
        self.assertEqual([alias, 'nope'], [r.name for r in refs])
        self.assertIsNotNone(refs[0].resource_id)
        self.assertEqual('Not in the QFS', refs[1].missing)
        missing = archive_textures(None, ['a'], "the track's QFS")
        self.assertEqual([TextureRef('a', missing="The track's QFS is not found")], missing)
        self.assertEqual(
            {'name': 'a', 'resource_id': 'x', 'missing': None, 'watch_id': 'x'}, TextureRef('a', 'x').as_dict()
        )
        self.assertEqual(
            [TextureRef('a'), TextureRef('b')], unique_textures([TextureRef('a'), TextureRef('b'), TextureRef('a')])
        )


class TestModelTextures(unittest.TestCase):
    def test_orip_polygons_and_vertices(self):
        # an ORIP model's polygons draw the images of the SHPI after it, by their materials' names
        cfm = _sample_id('TSUPRA.CFM')
        model_id = join_id(cfm, 'children', '0', 'item', 'data')
        (model_id, block, data), _ = require_resource(model_id)
        polygons = [p for p in block.mesh_polygons(data)]
        textured = next(
            i for i, p in enumerate(polygons) if p and block.spatial_textures(data, 'polygon', [str(i)], model_id)
        )
        refs = block.spatial_textures(data, 'polygon', [str(textured)], model_id)
        self.assertEqual(1, len(refs))
        (_, _, image), _ = require_resource(refs[0].resource_id)
        self.assertIn('width', image)
        self.assertTrue(refs[0].resource_id.startswith(join_id(cfm, 'children', '1', 'item', 'data', 'children')))
        # a vertex: the textures of the polygons at it
        vertex = polygons[textured]['vertices'][0]
        self.assertIn(refs[0], block.spatial_textures(data, 'vertex', [str(vertex)], model_id))
        # through the endpoint
        api = ResourceAPI.__new__(ResourceAPI)
        self.assertEqual(
            [r.as_dict() for r in refs], ResourceAPI.spatial_textures(api, model_id, 'polygon', [textured])
        )

    def test_tnfs_track_model_props_without_the_fam(self):
        # a model prop's model is the ORIP of the track's FAM, missing here; a bitmap prop has none
        tri = _sample_id('AL1.TRI')
        (tri, block, data), _ = require_resource(tri)
        types = [data['prop_descr'][p['prop_descr_idx']]['type'] for p in data['props']]
        model = block.spatial_models(data, 'prop', [str(types.index('model'))], tri)
        self.assertEqual(1, len(model))
        self.assertIsInstance(model[0], ModelRef)
        self.assertIsNone(model[0].resource_id)
        self.assertIn('FAM', model[0].missing)
        self.assertEqual([], block.spatial_models(data, 'prop', [str(types.index('bitmap'))], tri))

    def test_nfs2_track_without_its_qfs(self):
        # the textures of a block's polygons are named through the COL's texture map, the QFS missing here
        tmp = tempfile.mkdtemp()
        try:
            for name, target in [('NFS2_TR02_CUT.TRK', 'TR02.TRK'), ('NFS2_TR02_CUT.COL', 'TR02.COL')]:
                shutil.copy(os.path.join(SAMPLES, name), os.path.join(tmp, target))
            trk = path_to_name(os.path.join(tmp, 'TR02.TRK'))
            (trk, block, data), _ = require_resource(trk)
            handles = block.spatial_handles(data, 'terrain_vertex', [0])
            refs = block.spatial_textures(data, 'terrain_vertex', [h['id'] for h in handles[:20]], trk)
            self.assertTrue(refs)
            self.assertTrue(all(r.resource_id is None and r.missing == "The track's QFS is not found" for r in refs))
            self.assertEqual([], block.spatial_textures(data, 'road_point', ['0'], trk))
        finally:
            shutil.rmtree(tmp)


class TestBlackBoxTextures(unittest.TestCase):
    def test_by_name_hash(self):
        # NFSU car TEXTURES.BIN: a chunk bundle of a texture pack, the texture found by its hash in the pack's record
        file_id = _sample_id('NFSU_CAR_TEXTURES.BIN')
        pack_id = join_id(file_id, 'chunks/0/data')
        entry = texture_pack_entries(pack_id)[1]
        (_, _, record), _ = require_resource(join_id(pack_id, entry['path']))
        refs = blackbox_texture_refs([record['name_hash'], None, 0x1234, record['name_hash']], [None, file_id])
        self.assertEqual(2, len(refs))
        self.assertEqual(TextureRef(entry['name'], join_id(pack_id, entry['path']), watch_id=pack_id), refs[0])
        self.assertEqual('00001234', refs[1].name)
        self.assertIsNone(refs[1].resource_id)
        self.assertEqual(pack_id, refs[0].as_dict()['watch_id'])

    def test_texture_packs_of_a_file(self):
        # the packs a Black Box world's viewer watches (`asset_sources`): the watch ids of the textures found in them
        file_id = _sample_id('NFSU_CAR_TEXTURES.BIN')
        self.assertEqual([join_id(file_id, 'chunks/0/data')], blackbox_texture_packs(file_id))
        self.assertEqual([], blackbox_texture_packs(None))
        self.assertEqual([], blackbox_texture_packs(_sample_id('NO_SUCH_FILE.BIN')))


if __name__ == '__main__':
    unittest.main()
