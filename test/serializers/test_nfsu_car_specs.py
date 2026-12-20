import json
import os
import tempfile
import unittest

from library.loader import clear_file_cache, require_file
from resources.blackbox.chunks import find_chunk
from resources.blackbox.nfsu_cars import NfsuCarTypeInfos
from serializers.blackbox_world import NfsuModelBundleSerializer
from serializers.json import read_json_file
from serializers.nfsu_car_specs import CAR_TYPES_JSON, NfsuCarSpecsSerializer, write_nfsu_car_type_json


class TestNfsuCarSpecs(unittest.TestCase):
    # GLOBALB.BUN's car types chunk (0x34600: 35 records), as the game has it
    SAMPLE = 'test/samples/NFSU_GLOBALB_CAR_TYPES.BUN'

    def _bundle(self):
        clear_file_cache(self.SAMPLE)
        name, block, data = require_file(self.SAMPLE, lazy=False)
        with open(self.SAMPLE, 'rb') as f:
            raw = f.read()
        return block, data, raw

    def test_globalb_conversion_should_write_every_car_type(self):
        _, data, _ = self._bundle()
        with tempfile.TemporaryDirectory() as path:
            written = NfsuModelBundleSerializer().serialize(data, path)
            self.assertIn(os.path.join(path, CAR_TYPES_JSON), [os.path.normpath(x) for x in written])
            with open(os.path.join(path, CAR_TYPES_JSON)) as f:
                car_types = json.load(f)['car_types']
        self.assertEqual(len(car_types), 35)
        z = car_types[16]
        self.assertEqual(z['name'], '350Z')
        self.assertAlmostEqual(z['rigid_body']['mass'], 1.45, places=5)
        self.assertEqual(len(z['engine']['torque_curve']), 9)
        self.assertEqual(len(z['transmission_upgrades']), 3)

    def test_chunk_json_should_import_back_byte_exact_and_take_edits(self):
        block, data, raw = self._bundle()
        chunk = find_chunk(data['chunks'], 0x34600)
        chunk_block = NfsuCarTypeInfos()
        serializer = NfsuCarSpecsSerializer()
        with tempfile.TemporaryDirectory() as path:
            out = serializer.serialize(chunk, os.path.join(path, 'car_types'), block=chunk_block)
            value = read_json_file(out)
            self.assertEqual(list(value), ['car_types'])
            imported = serializer.json_to_data(chunk_block, value, chunk)
            self.assertEqual(chunk_block.pack(imported), chunk_block.pack(chunk))
            # an edited value, the other fields kept
            with open(out[0]) as f:
                edited = json.load(f)
            edited['car_types'][16]['rigid_body']['mass'] = 1.5
            del edited['car_types'][16]['engine']
            with open(out[0], 'w') as f:
                json.dump(edited, f)
            changed = serializer.json_to_data(chunk_block, read_json_file(out), chunk)
        self.assertAlmostEqual(changed['car_types'][16]['rigid_body']['mass'], 1.5)
        self.assertEqual(changed['car_types'][16]['engine'], chunk['car_types'][16]['engine'])
        packed = chunk_block.pack(changed)
        original = chunk_block.pack(chunk)
        self.assertEqual(len(packed), len(original))
        # only the 4 bytes of the mass differ
        diffs = [i for i, (a, b) in enumerate(zip(packed, original)) if a != b]
        self.assertTrue(diffs and diffs[-1] - diffs[0] < 4)
        whole = block.pack(
            {**data, 'chunks': [{**x, 'data': changed} if x['data'] is chunk else x for x in data['chunks']]}
        )
        self.assertEqual(len(whole), len(raw))

    def test_car_export_should_write_its_car_type(self):
        _, data, _ = self._bundle()
        car_types = {x['name']: x for x in find_chunk(data['chunks'], 0x34600)['car_types']}
        with tempfile.TemporaryDirectory() as path:
            out = write_nfsu_car_type_json(car_types, 'miata', path)
            with open(out) as f:
                self.assertEqual([x['name'] for x in json.load(f)['car_types']], ['MIATA'])
            self.assertIsNone(write_nfsu_car_type_json(car_types, 'SPOILER', path))
