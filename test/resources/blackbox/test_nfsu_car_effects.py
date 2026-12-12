import os
import struct
import tempfile
import unittest

import numpy as np

from library import require_file
from serializers.geometries import bin_hash
from serializers.misc.nfsu_car import (
    nfsmw_damage_zones,
    nfsmw_emitter_json,
    nfsu_damage_zones,
    nfsu_emitter_json,
    nfsu_emitter_library,
)


def _chunk(chunk_id: int, data: bytes, start: int) -> bytes:
    """A chunk at `start` of the file: its data after 0x11 filler up to 16 bytes from the beginning of the file"""
    filler = b'\x11' * (-(start + 8) % 16)
    return struct.pack('<II', chunk_id, len(filler) + len(data)) + filler + data


def _definition(nfsu2: bool) -> bytes:
    """XES_NOS_FlameA: the nitrous flames, 2x2 atlas, rate 8, life 0.2 (fraction 0.8), exhausts (position kind 10)"""
    record = bytearray(0x220)
    struct.pack_into('<3I', record, 8, bin_hash('XES_NOS_FlameA'), bin_hash('SFX_FIREB'), bin_hash('CARFX_NITRO'))
    record[0x19:0x1F] = bytes([1, 1, 0, 1, 0, 1])
    # NFSU2 has 4 bytes more before the phases: its values from the rate on 4 bytes further
    shift = 4 if nfsu2 else 0
    struct.pack_into('<8f', record, 0x30 + shift, 8, 0, 0.2, 0.8, 6, 0.6, 15, 0)
    struct.pack_into('<2f', record, 0x50 + shift, 1, 0)
    struct.pack_into('<I', record, 0x58 + shift, 10)
    struct.pack_into('<3f', record, 0x60, 0, 0, 0.024)
    struct.pack_into('<3f', record, 0x70, 0.05, 0.05, 0)
    struct.pack_into('<4f', record, 0x90, 0, 1, 2, 3)
    keys = [(130, 130, 135, 40), (140, 140, 150, 150), (150, 150, 160, 80), (125, 125, 125, 0)]
    struct.pack_into('<16f', record, 0xA0, *[x for key in keys for x in key])
    times = np.vander(np.array([0, 1, 2, 3]) / 3, 4)
    struct.pack_into('<16f', record, 0x100, *np.linalg.solve(times, np.array(keys, dtype=float)).reshape(-1))
    struct.pack_into('<f', record, 0x140 + 0x30, 0.35)
    record[0x180:0x18E] = b'XES_NOS_FlameA'
    record[0x1C0:0x1C9] = b'SFX_FIREB'
    record[0x1F0:0x1FB] = b'CARFX_NITRO'
    return bytes(record)


def _instance(nfsu2: bool) -> bytes:
    """Its instance: the emitter's Z axis the car's -X (backwards)"""
    record = bytearray(0xD0 if nfsu2 else 0xC0)
    struct.pack_into('<2I', record, 8, bin_hash('XES_NOS_FlameA'), bin_hash('XES_NOS_FlameA') if nfsu2 else 0)
    struct.pack_into('<I', record, 0x10, 3)
    struct.pack_into('<16f', record, 0x40 if nfsu2 else 0x30, 0, 0, 1, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 0, 1)
    record[(0x90 if nfsu2 else 0x80) :][:14] = b'XES_NOS_FlameA'
    return bytes(record)


def _emitter_library(nfsu2: bool) -> bytes:
    definitions = _chunk(0x35021, struct.pack('<4I', 0, 0, 4, 1) + _definition(nfsu2), 0)
    instances = _chunk(0x35020, struct.pack('<4I', 0, 0, 6 if nfsu2 else 5, 1) + _instance(nfsu2), len(definitions))
    return definitions + instances


class TestNfsuEmitterLibrary(unittest.TestCase):
    def test_emitters_should_be_read_by_the_layout_of_their_game_and_written_back(self):
        # NFSU and NFSU2 store the definitions with the same version and size: the instances' version tells them apart
        for nfsu2 in (False, True):
            with self.subTest(nfsu2=nfsu2):
                bundle = _emitter_library(nfsu2)
                with tempfile.TemporaryDirectory() as folder:
                    path = os.path.join(folder, 'GLOBALB.BUN')
                    with open(path, 'wb') as f:
                        f.write(bundle)
                    (name, block, data) = require_file(path, lazy=False)
                    self.assertEqual(block.pack(data, name=name), bundle)
                    [emitter] = nfsu_emitter_library(path)
                definition = emitter['definition']
                self.assertEqual((definition['rate'], definition['position_kind']), (8, 10))
                self.assertEqual(definition['tail']['name'], 'XES_NOS_FlameA')
                info = {'name': 'SFX_FIREB', 'alpha_blend_type': 2}
                result = nfsu_emitter_json(emitter, {bin_hash('SFX_FIREB'): (info, None, None)})
                self.assertEqual(result['blend'], 'additive')
                self.assertEqual(result['atlas'], [2, 2])
                self.assertEqual([round(x, 3) for x in result['life']], [0.04, 0.2])
                self.assertEqual(result['axes'], [0, 0, 1, 0, 1, 0, -1, 0, 0])
                # NFSU's world.efx doubles the colour, NFSU2's draw does not and skips alpha <= 20
                self.assertEqual((result['color_scale'], result['min_alpha']), ([1, 1], 21) if nfsu2 else ([2, 1], 1))
                self.assertIsNone(result['alpha_test'])
                # NFSU's glass texture (`alpha_usage_type` 1, no blending): drawn where its alpha exceeds 0xAA
                glass = {'name': 'SFX_FIREB', 'alpha_usage_type': 1, 'alpha_blend_type': 0}
                result = nfsu_emitter_json(emitter, {bin_hash('SFX_FIREB'): (glass, None, None)})
                self.assertEqual((result['blend'], result['alpha_test']), ('none', 0x5F if nfsu2 else 0xAA))

    def test_nos_purge_colours_should_shift_the_keys_hue(self):
        # speed2.exe 0x48b920: the colour keys' hue + 0.33 (RED: the grey-blue smoke turns red), the cubic made through
        # the keys again
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'GLOBALB.BUN')
            with open(path, 'wb') as f:
                f.write(_emitter_library(True))
            [emitter] = nfsu_emitter_library(path)
        result = nfsu_emitter_json(emitter, {}, recolor=(0.33, 0.0, 0.0))
        cubic = np.array(result['color']).reshape(4, 4)
        first = np.array([0, 0, 0, 1]) @ cubic
        self.assertGreater(first[0], first[2])
        self.assertAlmostEqual(first[3], 40, 3)
        last = np.array([1, 1, 1, 1]) @ cubic
        self.assertEqual([round(x) for x in last], [125, 125, 125, 0])


class TestNfsuDamageZones(unittest.TestCase):
    def test_windows_should_crack_by_their_zones(self):
        textures = {bin_hash(f'{w}_DAMAGE{n}'): None for w in ('WINDOW', 'WINDOW2') for n in range(3)}
        nfsu = {x['name']: x for x in nfsu_damage_zones('nfsu', textures)}
        nfsu2 = {x['name']: x for x in nfsu_damage_zones('nfsu2', textures)}
        # NFSU: the windows and WINDOW2 slots at 0.25 / 0.5 / 0.75, the mirrors and plate gone from level 2
        self.assertEqual(nfsu['FRONT_WINDOW']['thresholds'], [0.25, 0.5, 0.75])
        self.assertEqual(
            nfsu['REAR_WINDOW']['windows']['WINDOW2_REAR'],
            ['WINDOW2_REAR', 'WINDOW2_DAMAGE0', 'WINDOW2_DAMAGE1', 'WINDOW2_DAMAGE2'],
        )
        self.assertEqual(nfsu['LEFT_SIDE_MIRROR']['hides'], {'LEFT_SIDE_MIRROR': 2})
        # NFSU2: the windshield at 0.15 / 0.3 / 0.45, the others sooner; the rear defroster cracks with the rear window
        self.assertEqual(nfsu2['FRONT_WINDOW']['thresholds'], [0.15, 0.3, 0.45])
        self.assertEqual(nfsu2['REAR_WINDOW']['thresholds'], [0.05, 0.1, 0.15])
        self.assertEqual(nfsu2['REAR_WINDOW']['windows']['REAR_DEFROSTER'][3], 'WINDOW_DAMAGE2')
        self.assertNotIn('hides', nfsu2['LEFT_SIDE_MIRROR'])

    def test_nfsmw_cops_should_take_their_damaged_parts(self):
        slots = [
            {'slot': 'DAMAGE_BODY', 'parts': [{}, {}]},
            {'slot': 'DAMAGE_TRUNK', 'parts': [{}]},
            {'slot': 'BODY', 'parts': [{}, {}]},
        ]
        [cop] = nfsmw_damage_zones(True, slots)
        self.assertEqual(cop['damaged_parts'], ['DAMAGE_BODY'])
        racer = {x['name']: x for x in nfsmw_damage_zones(False, slots)}
        # racers: the scratch meshes from level 1, the cracked windows from level 2
        self.assertEqual(racer['DZ_FRONT']['shows'], {'DAMAGE0_FRONT': 1})
        self.assertEqual(racer['DZ_REAR']['windows']['REAR_DEFROSTER'], ['REAR_DEFROSTER'] * 2 + ['WINDOW_DAMAGE0'] * 2)


class TestNfsmwEmitters(unittest.TestCase):
    def test_curves_should_pass_through_the_keys(self):
        # emcar_nos_fire (speed.exe 0x45ea70): the cubics through the keys at KeyPositions / 3
        emitter = {
            'key': 1,
            'texture': 2,
            'relative_angle': [0, 0, 0, 0],
            'size': [0.35, 0.45, 0.1, 0.0],
            'key_positions': [0, 1.8, 2.6, 3.0],
            'volume_extent': [0, 0, 0],
            'volume_center': [0, 0, -0.15],
            'angle_range': 15,
            'drag': 0.05,
            'color1': [0, 40, 80, 60],
            'color2': [15, 30, 130, 40],
            'color3': [100, 70, 40, 50],
            'color4': [150, 75, 60, 0],
            'life': 0.075,
            'life_variance': 0.8,
            'num_particles': 500,
            'num_particles_variance': 0,
            'motion_live': 1,
            'inherit_velocity': 1,
            'inherit_variance': 0,
            'speed': 6,
            'speed_variance': 0,
            'spread_angle': 0,
            'spread_as_disc': 0,
            'gravity': 0,
            'kill_alpha': 0,
        }
        result = nfsmw_emitter_json(emitter, {2: ({'name': 'FX_FIRE02_ADDITIVE', 'alpha_blend_type': 2}, None, None)})
        self.assertEqual(
            (result['texture'], result['blend'], result['per_second']), ('FX_FIRE02_ADDITIVE', 'additive', True)
        )
        # MotionLive: the particles take none of the car's velocity
        self.assertEqual(result['owner_velocity'], [0, 0])
        t = 0.6
        powers = np.array([t**3, t**2, t, 1])
        self.assertEqual([round(x) for x in powers @ np.array(result['color']).reshape(4, 4)], [15, 30, 130, 40])
        self.assertAlmostEqual(powers @ np.array(result['size']), 0.45, 4)
