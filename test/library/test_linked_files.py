import importlib
import os
import pkgutil
import shutil
import tempfile
import unittest
from unittest import mock

from api.endpoints.resource_api import ResourceAPI
from api.endpoints.serialization_api import SerializationAPI
from library.exceptions import DataIntegrityException
from library.linked_files import LINKED_FILES, LinkedFile, file_format, forget_picked_files, linked_file
from library.read_blocks import DataBlock
from library.utils.id import join_id, path_to_name
from serializers.base import ResourceSerializer
from serializers.geometries import OBJ_EXPORT_SETTINGS, OrixGeometrySerializer


class TestLinkedFile(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        for name in ['MODEL.DAT', 'TEX.FSH', 'OTHER.FSH', 'MORE.FSH']:
            open(os.path.join(self.tmp_dir, name), 'wb').close()
        self.model_id = path_to_name(os.path.join(self.tmp_dir, 'MODEL.DAT'))
        self.linked = LinkedFile(
            'test_linked_file',
            'Textures',
            'test',
            lambda id: [os.path.join(self.tmp_dir, 'MISSING.FSH'), os.path.join(self.tmp_dir, 'TEX.FSH')],
            applies=lambda id: 'children/1/' not in id,
            offer=lambda id: [os.path.join(self.tmp_dir, x) for x in ['TEX.FSH', 'OTHER.FSH', 'MORE.FSH']],
        )

    def tearDown(self):
        forget_picked_files()
        del LINKED_FILES['test_linked_file']
        shutil.rmtree(self.tmp_dir)

    def _path(self, name: str) -> str:
        return os.path.join(self.tmp_dir, name).replace('\\', '/')

    def test_found(self):
        # the existing files only, the first one read
        self.assertEqual(self.linked.candidates(self.model_id), [self._path('TEX.FSH')])
        self.assertEqual(self.linked.path(self.model_id), self._path('TEX.FSH'))
        self.assertEqual(
            self.linked.options(self.model_id), [self._path(x) for x in ['TEX.FSH', 'OTHER.FSH', 'MORE.FSH']]
        )
        self.assertIsNone(self.linked.picked(self.model_id))
        self.assertIs(linked_file('test_linked_file'), self.linked)
        with self.assertRaises(AssertionError):
            LinkedFile('test_linked_file', 'Again', '', lambda id: None)

    def test_picked_for_every_resource_of_the_file(self):
        item_id = join_id(self.model_id, 'children', '0', 'item', 'data')
        self.linked.pick(item_id, self._path('OTHER.FSH'))
        # another resource of the same file reads it too
        self.assertEqual(self.linked.path(self.model_id), self._path('OTHER.FSH'))
        self.assertEqual(self.linked.picked(item_id), self._path('OTHER.FSH'))
        # another file still reads the one found next to it
        other_id = path_to_name(self._path('OTHER.DAT'))
        self.assertIsNone(self.linked.picked(other_id))
        self.linked.pick(item_id, '')
        self.assertIsNone(self.linked.path(item_id))
        self.assertEqual(self.linked.picked(item_id), '')
        self.linked.pick(item_id, None)
        self.assertEqual(self.linked.path(item_id), self._path('TEX.FSH'))

    def test_applies(self):
        self.assertTrue(self.linked.is_used_by(join_id(self.model_id, 'children', '0', 'item', 'data')))
        self.assertFalse(self.linked.is_used_by(join_id(self.model_id, 'children', '1', 'item', 'data')))
        self.assertFalse(self.linked.is_used_by(None))

    def test_optional(self):
        optional = LinkedFile(
            'test_optional_file',
            'Location',
            'test',
            lambda id: None,
            offer=lambda id: [os.path.join(self.tmp_dir, 'OTHER.FSH')],
            optional=True,
        )
        try:
            info = optional.info(self.model_id)
            # none read automatically, the files offered to pick
            self.assertEqual((info['optional'], info['found'], info['path']), (True, None, None))
            self.assertEqual(info['options'], [self._path('OTHER.FSH')])
            optional.pick(self.model_id, self._path('OTHER.FSH'))
            self.assertEqual(optional.path(self.model_id), self._path('OTHER.FSH'))
            self.assertFalse(self.linked.info(self.model_id)['optional'])
        finally:
            del LINKED_FILES['test_optional_file']


class TestLinkedFileFormats(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        # NFS2's COL where NFS3's is looked for, NFS3's offered
        shutil.copy('test/golden_corpus/TR00.COL', os.path.join(self.tmp_dir, 'TR00.COL'))
        shutil.copy('test/samples/NFS3_TR00.COL', os.path.join(self.tmp_dir, 'NFS3.COL'))
        self.track_id = path_to_name(os.path.join(self.tmp_dir, 'TR00.FRD'))
        self.linked = LinkedFile(
            'test_formats_file',
            'Props and road',
            'test',
            lambda id: os.path.join(self.tmp_dir, 'TR00.COL'),
            offer=lambda id: [os.path.join(self.tmp_dir, x) for x in ['TR00.COL', 'NFS3.COL']],
            formats=('Nfs3MapColFile',),
        )

    def tearDown(self):
        forget_picked_files()
        del LINKED_FILES['test_formats_file']
        shutil.rmtree(self.tmp_dir)

    def _path(self, name: str) -> str:
        return os.path.join(self.tmp_dir, name).replace('\\', '/')

    def test_a_file_of_another_format_is_not_read(self):
        self.assertEqual(file_format(self._path('TR00.COL')), 'MapColFile')
        self.assertEqual(self.linked.candidates(self.track_id), [])
        self.assertIsNone(self.linked.path(self.track_id))
        # offered: the file of the format only; the other one named as rejected in the panel
        info = self.linked.info(self.track_id)
        self.assertEqual((info['found'], info['options']), (None, [self._path('NFS3.COL')]))
        self.assertEqual(
            info['rejected'], [{'path': self._path('TR00.COL'), 'format': 'MapColFile, not Nfs3MapColFile'}]
        )
        with self.assertRaises(ValueError):
            self.linked.pick(self.track_id, self._path('TR00.COL'))
        self.linked.pick(self.track_id, self._path('NFS3.COL'))
        self.assertEqual(self.linked.path(self.track_id), self._path('NFS3.COL'))

    def test_the_golden_corpus_frd_reads_no_col(self):
        from serializers.maps import NFS3_TRACK_COL

        frd_id = path_to_name(os.path.abspath('test/golden_corpus/TR00.FRD'))
        self.assertIsNone(NFS3_TRACK_COL.path(frd_id))
        self.assertEqual([os.path.basename(x['path']) for x in NFS3_TRACK_COL.info(frd_id)['rejected']], ['TR00.COL'])

    def test_every_linked_file_names_the_formats_it_reads(self):
        # a linked file without them would take another game's file of the same name: each one declares the block
        # classes of the loader it may be (or its reader's check), every name a block class
        for name in ('library', 'resources', 'serializers'):
            package = importlib.import_module(name)
            for module in pkgutil.walk_packages(package.__path__, name + '.'):
                importlib.import_module(module.name)

        def subclasses(cls):
            for sub in cls.__subclasses__():
                yield sub
                yield from subclasses(sub)

        classes = {cls.__name__ for cls in subclasses(DataBlock)}
        for key, linked in LINKED_FILES.items():
            if linked.folder or key.startswith('test_'):
                continue
            with self.subTest(key):
                self.assertTrue(linked.formats or linked.accepts, 'no formats')
                self.assertEqual([x for x in linked.formats if x not in classes], [])


class TestLinkedFileFormatsOutOfTheGameFolders(unittest.TestCase):
    """Files the loader recognises in their game's folders only, copied elsewhere with their track or car"""

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()

    def tearDown(self):
        forget_picked_files()
        for key in [k for k in LINKED_FILES if k.startswith('test_')]:
            del LINKED_FILES[key]
        shutil.rmtree(self.tmp_dir)

    def _path_of(self, name: str) -> str:
        return os.path.join(self.tmp_dir, name).replace('\\', '/')

    def _write(self, name: str, data: bytes) -> str:
        path = self._path_of(name)
        with open(path, 'wb') as f:
            f.write(data)
        return path

    def test_read_as_in_the_game_folder(self):
        files = {
            'Tr.ini': (b'[sky]\r\n', 'Nfs4TrackIni'),
            'heights.sim': (bytes(8), 'Nfs4HeightsSim'),
            # 4 slices; its first byte an image's id: read as an EacImage at its path
            'spdFA.bin': (b'\x7b' + bytes(21), 'Nfs4SpeedFile'),
            'Monaco.bin': (b'\x07\0\0\0' + bytes(28), 'Nfs5SkyBin'),
            'Boxster.sim': (bytes(328), 'Nfs5CarPhysics'),
            'drvpath.ini': (b'[general]\r\n', 'Nfs6DrvPathIni'),
            'level.dat': (bytes(16), 'Nfs6LevelData'),
            'vehicle.ini': (b'[skins]\r\n', 'Nfs6VehicleIni'),
        }
        for name, (data, block_name) in files.items():
            with self.subTest(name):
                path = self._write(name, data)
                self.assertNotEqual(file_format(path), block_name)
                self.assertEqual(file_format(path, (block_name,)), block_name)
        self.assertEqual(file_format(self._path_of('spdFA.bin')), 'EacImage')

    def test_an_nfs4_track_copied_out_of_data_tracks_reads_its_files(self):
        from serializers.maps import NFS4_TRACK_HEIGHTS, NFS4_TRACK_INI, NFS4_TRACK_SPEEDS

        self._write('Tr.ini', b'[sky]\r\n')
        self._write('heights.sim', bytes(8))
        self._write('spdFA.bin', b'\x7b' + bytes(21))
        track_id = path_to_name(self._path_of('Tr.frd'))
        for linked, name in (
            (NFS4_TRACK_INI, 'Tr.ini'),
            (NFS4_TRACK_HEIGHTS, 'heights.sim'),
            (NFS4_TRACK_SPEEDS, 'spdFA.bin'),
        ):
            with self.subTest(linked.key):
                self.assertEqual(linked.path(track_id), self._path_of(name))
                self.assertEqual(linked.rejected(track_id), [])

    def test_an_empty_file_is_taken(self):
        # the placeholders of NFSU2's and NFSMW's cars without textures of their own
        self._write('TEXTURES.BIN', b'')
        linked = LinkedFile(
            'test_empty_file',
            'Textures',
            'test',
            lambda id: self._path_of('TEXTURES.BIN'),
            formats=('NfsuChunkBundle',),
        )
        info = linked.info(path_to_name(self._path_of('GEOMETRY.BIN')))
        self.assertEqual((info['found'], info['path'], info['rejected']), (self._path_of('TEXTURES.BIN'),) * 2 + ([],))

    def test_a_file_that_cannot_be_opened_is_probed_again(self):
        path = self._path_of('TR00.COL')
        shutil.copy('test/golden_corpus/TR00.COL', path)
        with mock.patch('library.loader.probe_block_class', side_effect=PermissionError):
            self.assertIsNone(file_format(path))
        self.assertEqual(file_format(path), 'MapColFile')

    def test_a_file_that_is_no_attrib_database_is_parsed_once(self):
        from serializers.geometries import NFSMW_CAR_ATTRIBUTES
        from serializers.misc import nfsmw_attributes

        path = self._write('attributes.bin', bytes(64))
        with mock.patch.object(nfsmw_attributes, 'NfsmwVault', side_effect=IndexError) as vault:
            for _ in range(3):
                self.assertFalse(NFSMW_CAR_ATTRIBUTES.accepted(path))
        self.assertEqual(vault.call_count, 1)

    def test_a_resource_reads_its_own_game_format(self):
        # NFS2 SE and NFS3 both name their sky settings 3TR<nn>.HRZ: an NFS3 one next to an NFS2 SE archive is no
        # sky settings of it, named in the panel, not picked
        from library.utils.eac_horizon_to_spherical import EAC_SKY_SETTINGS

        os.makedirs(os.path.join(self.tmp_dir, 'GAMEDATA', 'TRACKS', 'SE'))
        archive_id = path_to_name(self._path_of('GAMEDATA/TRACKS/SE/TR030.QFS'))
        hrz = self._write('GAMEDATA/TRACKS/SE/3TR03.HRZ', b'/* fog colour */\r\n')
        self.assertIsNone(EAC_SKY_SETTINGS.path(archive_id))
        info = EAC_SKY_SETTINGS.info(archive_id)
        self.assertEqual(info['rejected'], [{'path': hrz, 'format': 'Nfs3HorizonInfo, not Nfs2SeHorizonInfo'}])
        with self.assertRaises(ValueError):
            EAC_SKY_SETTINGS.pick(archive_id, hrz)
        self._write('GAMEDATA/TRACKS/SE/3TR03.HRZ', b'/* cloud dome */\r\n\r\n')
        self.assertEqual(EAC_SKY_SETTINGS.path(archive_id), hrz)

    def test_the_panel_looks_each_file_up_once(self):
        calls = {'find': 0, 'offer': 0}

        def counted(key, result):
            def lookup(id):
                calls[key] += 1
                return result

            return lookup

        self._write('A.FSH', b'SHPI' + bytes(12))
        linked = LinkedFile(
            'test_lookups',
            'Textures',
            'test',
            counted('find', self._path_of('A.FSH')),
            offer=counted('offer', [self._path_of('A.FSH')]),
            formats=('ShpiBlock',),
        )
        linked.info(path_to_name(self._path_of('MODEL.DAT')))
        self.assertEqual(calls, {'find': 1, 'offer': 1})


class TestLinkedFilesApi(unittest.TestCase):
    """The textures of TNFS PSX props (`Z<track>_PSH.FAM` next to `Z<track>_POR.FAM`) through the GUI's endpoints: the
    export reads the file picked in the GUI"""

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.resource_api = ResourceAPI(api=None)
        self.prop_id = join_id(path_to_name('test/samples/ZAL1_POR.FAM'), 'children', '0', 'item', 'data')
        # an export sets the settings the serializers share to the converter's selected preset: the next tests get
        # them back
        self.settings = dict(ResourceSerializer.settings)

    def tearDown(self):
        ResourceSerializer.settings.clear()
        ResourceSerializer.settings.update(self.settings)
        forget_picked_files()
        shutil.rmtree(self.tmp_dir)

    def test_linked_files(self):
        [textures] = self.resource_api.linked_files(self.prop_id)
        self.assertEqual(textures['key'], 'tnfs_psx_prop_textures')
        self.assertEqual(textures['found'], 'test/samples/ZAL1_PSH.FAM')
        self.assertEqual(textures['path'], 'test/samples/ZAL1_PSH.FAM')
        self.assertIsNone(textures['picked'])
        # the PSH of a car model is in the model's own archive: no linked file
        car_model_id = join_id(path_to_name('test/samples/ZKHGC.VSM'), 'children', '3', 'item', 'data')
        self.assertEqual(self.resource_api.linked_files(car_model_id), [])

    def test_export_reads_the_picked_file(self):
        copy = os.path.join(self.tmp_dir, 'COPY_PSH.FAM').replace('\\', '/')
        shutil.copy('test/samples/ZAL1_PSH.FAM', copy)
        self.resource_api.api = type('Api', (), {'static_path': self.tmp_dir})()
        [textures] = self.resource_api.pick_linked_file(self.prop_id, 'tnfs_psx_prop_textures', copy)
        self.assertEqual(textures['picked'], copy)
        self.assertEqual(textures['path'], copy)
        psh_id, _, _ = OrixGeometrySerializer().require_shpi(self.prop_id)
        self.assertTrue(psh_id.startswith(path_to_name(copy)))
        # as the GUI exports it: with the settings patch of the serializer's GUI entry
        settings = OrixGeometrySerializer.ui.settings_patch
        exported = SerializationAPI(api=None).serialize_resource(
            self.prop_id, os.path.join(self.tmp_dir, 'out'), settings
        )
        self.assertTrue(any(x.endswith('.obj') for x in exported))

        self.resource_api.pick_linked_file(self.prop_id, 'tnfs_psx_prop_textures', '')
        with self.assertRaises(DataIntegrityException):
            SerializationAPI(api=None).serialize_resource(self.prop_id, os.path.join(self.tmp_dir, 'none'), settings)

        [textures] = self.resource_api.pick_linked_file(self.prop_id, 'tnfs_psx_prop_textures', None)
        self.assertEqual(textures['path'], 'test/samples/ZAL1_PSH.FAM')

    def test_export_takes_the_conversion_settings_not_the_last_preview(self):
        from config import conversion_config, get_selected_conversion_preset

        api = SerializationAPI(api=type('Api', (), {'static_path': self.tmp_dir})())
        # the serializers of a thread share their settings: a preview patches them
        api.serialize_resource(self.prop_id, None, {'geometry__save_obj': True, 'maps__tnfs_chunks_per_file': 7})
        self.assertEqual(ResourceSerializer.settings['maps__tnfs_chunks_per_file'], 7)
        exported = api.serialize_resource(self.prop_id, os.path.join(self.tmp_dir, 'out'), OBJ_EXPORT_SETTINGS)
        self.assertTrue(any(x.endswith('.obj') for x in exported))
        expected = conversion_config(preset=get_selected_conversion_preset())
        self.assertEqual(
            ResourceSerializer.settings['maps__tnfs_chunks_per_file'], expected['maps__tnfs_chunks_per_file']
        )
        self.assertFalse(ResourceSerializer.settings['geometry__save_blend'])

    def test_preview_takes_the_defaults_not_the_last_export_and_threads_keep_their_own(self):
        import threading

        from config import conversion_config

        api = SerializationAPI(api=type('Api', (), {'static_path': self.tmp_dir})())
        api.serialize_resource(self.prop_id, os.path.join(self.tmp_dir, 'out'), {'maps__tnfs_chunks_per_file': 7})
        self.assertEqual(ResourceSerializer.settings['maps__tnfs_chunks_per_file'], 7)
        seen = {}
        thread = threading.Thread(
            target=lambda: seen.update(value=ResourceSerializer.settings['maps__tnfs_chunks_per_file'])
        )
        thread.start()
        thread.join()
        self.assertEqual(seen['value'], conversion_config()['maps__tnfs_chunks_per_file'])
        api.serialize_resource(self.prop_id, None, {'geometry__save_obj': True})
        self.assertEqual(
            ResourceSerializer.settings['maps__tnfs_chunks_per_file'], conversion_config()['maps__tnfs_chunks_per_file']
        )


if __name__ == '__main__':
    unittest.main()
