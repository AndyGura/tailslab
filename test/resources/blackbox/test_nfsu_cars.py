import json
import os
import struct
import tempfile
import unittest
from typing import List, Tuple

import numpy as np

from library import require_file
from library.loader import clear_file_cache
from resources.blackbox.maps.nfsu import NfsuChunkBundle
from resources.blackbox.nfsu_cars import NFSU_CAR_PART_SLOTS
from serializers.geometries import bin_hash
from serializers.misc.nfsu_car import (
    NFSU2_SKIN_SWATCHES,
    NFSU2_TEXTURE_ENDINGS,
    NfsuCarData,
    nfsu2_light_textures,
    nfsu2_part_mesh_names,
    nfsu2_slot_parts,
    nfsu_texture_full_names,
    nfsu_car_parts,
    nfsu_car_skin,
    nfsu_envmap_mode,
    nfsu_light_material_params,
    nfsu_light_slots,
    nfsu_render_order,
)


def _chunk(chunk_id: int, payload: bytes) -> bytes:
    return struct.pack('<II', chunk_id, len(payload)) + payload


def _light_material(name: str, floats) -> bytes:
    name_bytes = name.encode().ljust(28, b'\0')
    return _chunk(
        0x00135200, struct.pack('<IIIII', 0x4114C5, 3, 3, bin_hash(name), 3) + name_bytes + struct.pack('<28f', *floats)
    )


def _part_database(records, attributes, names: bytes) -> bytes:
    header = struct.pack('<8I', 0, 0, 5, 0, len(records), 0, len(attributes), 0)
    return _chunk(
        0x80034602,
        _chunk(0x34603, header)
        + _chunk(0x34606, names)
        + _chunk(0x34605, b''.join(struct.pack('<II', *x) for x in attributes))
        + _chunk(0x34604, b''.join(records)),
    )


# CHROME of NFSU's GLOBALB (28 floats from +0x30): diffuse 0, specular 1, environment map 1.9 / 1.8 x 1
CHROME = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1, 2, 1.9, 1, 1, 1, 1.8, 1, 1, 1]


class TestNfsuCarData(unittest.TestCase):
    def _bundle(self) -> bytes:
        names = b'STOCK\0SNYPER\0PAINT\0'
        car = bin_hash('350Z')
        parts = [
            # name offset, car, part, brand, slot, level, index, attributes index and count (and of the second ones),
            # meshes of levels of detail A, B
            (
                0,
                car,
                bin_hash('350Z_KIT00_FRONT_BUMPER'),
                0,
                1,
                0,
                0,
                0,
                0,
                0,
                0,
                bin_hash('350Z_KIT00_FRONT_BUMPER_A'),
                0,
            ),
            (
                6,
                car,
                bin_hash('350Z_KIT01_FRONT_BUMPER'),
                0,
                1,
                1,
                1,
                0,
                0,
                0,
                0,
                bin_hash('350Z_KIT01_FRONT_BUMPER_A'),
                0,
            ),
            (13, 0, 0x12345678, bin_hash('GLOSS'), 30, 1, 0, 0, 0, 4, 0, 0, 0),
        ]
        records = []
        for (
            name_offset,
            car_hash,
            part,
            brand,
            slot,
            level,
            index,
            first,
            first2,
            count,
            count2,
            mesh_a,
            mesh_b,
        ) in parts:
            records.append(
                struct.pack(
                    '<IIIIBBBBIIHH4I',
                    name_offset,
                    car_hash,
                    part,
                    brand,
                    slot,
                    level,
                    index,
                    0,
                    first,
                    first2,
                    count,
                    count2,
                    mesh_a,
                    mesh_b,
                    0,
                    0,
                )
            )
        attributes = [(bin_hash('RED'), 200), (bin_hash('GREEN'), 10), (bin_hash('BLUE'), 20), (bin_hash('GLOSS'), 128)]
        return _light_material('CHROME', CHROME) + _part_database(records, attributes, names)

    def test_light_materials_and_parts_should_be_read_and_written_back(self):
        data = self._bundle()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'GLOBALB.BUN')
            with open(path, 'wb') as f:
                f.write(data)
            (name, block, read) = require_file(path, lazy=False)
            self.assertIsInstance(block, NfsuChunkBundle)
            self.assertEqual(block.pack(read, name=name), data)
            car_data = NfsuCarData(read)
        material = car_data.light_materials[bin_hash('CHROME')]
        self.assertEqual(material['name'], 'CHROME')
        self.assertEqual(material['specular_power'], 4)
        self.assertEqual([x['name'] for x in car_data.parts], ['STOCK', 'SNYPER', 'PAINT'])
        self.assertEqual(NFSU_CAR_PART_SLOTS[car_data.parts[1]['slot']], 'FRONT_BUMPER')
        self.assertEqual(car_data.parts[2]['attributes'], {'RED': 200, 'GREEN': 10, 'BLUE': 20, 'GLOSS': 128})
        self.assertEqual(car_data.parts[0]['meshes'][0], bin_hash('350Z_KIT00_FRONT_BUMPER_A'))

    def test_car_data_should_follow_the_unsaved_edits_of_globalb(self):
        # GLOBALB open in a tab: the car export and the skin preview read its paints as edited there, before a save
        from library.changes_service import ChangeExecutor
        from library.loader import clear_file_cache
        from library.utils.id import join_id
        from serializers.misc.nfsu_car import nfsu_car_data

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'GLOBALB.BUN')
            with open(path, 'wb') as f:
                f.write(self._bundle())
            try:
                self.assertEqual(nfsu_car_data(path).parts[2]['attributes']['RED'], 200)
                (name, _, _) = require_file(path)
                red = join_id(name, 'chunks/1/data/sub_chunks/2/data/attributes/0/value')
                change = {'op': 'set', 'id': red, 'oldValue': 200, 'newValue': 50}
                ChangeExecutor.apply_change(change)
                self.assertEqual(nfsu_car_data(path).parts[2]['attributes']['RED'], 50)
                ChangeExecutor.revert_change(change)
                self.assertEqual(nfsu_car_data(path).parts[2]['attributes']['RED'], 200)
            finally:
                clear_file_cache(path)

    def test_light_material_params_should_be_the_car_effect_ones(self):
        # Speed1.exe 0x40fae0, CHROME as the game sets it
        names = [
            'diffuse_min_scale',
            'diffuse_min',
            'diffuse_max_scale',
            'diffuse_max',
            'diffuse_min_alpha',
            'diffuse_max_alpha',
            'specular_power',
            'specular_min_scale',
            'specular_min',
            'specular_max_scale',
            'specular_max',
            'envmap_power',
            'envmap_min_scale',
            'envmap_min',
            'envmap_max_scale',
            'envmap_max',
        ]
        values, i = {}, 0
        for key in names:
            width = (
                3
                if key in ('diffuse_min', 'diffuse_max', 'specular_min', 'specular_max', 'envmap_min', 'envmap_max')
                else 1
            )
            values[key] = CHROME[i : i + width] if width == 3 else CHROME[i]
            i += width
        material = {**values, 'name_hash': bin_hash('CHROME')}
        params = nfsu_light_material_params(material, 0x180)
        self.assertEqual(params['diffuse_min'], [0, 0, 0, 1])
        self.assertEqual(params['specular_min'], [1, 1, 1])
        self.assertEqual(params['envmap_min'], [0.95, 0.95, 0.95])
        self.assertEqual(params['envmap_range'], [-0.05, -0.05, -0.05])
        self.assertEqual(params['specular_power'], 4.4)
        self.assertEqual(params['envmap_power'], 2)
        self.assertEqual(nfsu_light_material_params(material, 0x80)['envmap_min'], [0, 0, 0])
        self.assertEqual(nfsu_light_material_params(material, 0x100)['specular_min'], [0, 0, 0])
        self.assertEqual([nfsu_envmap_mode(x) for x in (0x180, 0x80, 0x100)], ['both', 'none', 'only'])


class TestNfsuCarTypes(unittest.TestCase):
    # GLOBALB.BUN's car types chunk (0x34600: 35 records of 0xc90 bytes), as the game has it
    SAMPLE = 'test/samples/NFSU_GLOBALB_CAR_TYPES.BUN'

    def _car_types(self):
        from resources.blackbox.chunks import find_chunk

        clear_file_cache(self.SAMPLE)
        (name, block, data) = require_file(self.SAMPLE, lazy=False)
        with open(self.SAMPLE, 'rb') as f:
            self.assertEqual(block.pack(data, name=name), f.read())
        return find_chunk(data['chunks'], 0x34600)['car_types']

    def test_physics_should_be_read_where_speed1_reads_it(self):
        car_types = self._car_types()
        self.assertEqual(len(car_types), 35)
        self.assertEqual([x['car_type_index'] for x in car_types], list(range(35)))
        self.assertEqual([x['kind'] for x in car_types], [0] * 20 + [2] * 15)
        z = next(x for x in car_types if x['name'] == '350Z')
        self.assertEqual([w['index'] for w in z['wheels']], [0, 1, 2, 3])
        self.assertAlmostEqual(z['center_of_gravity'][2], 0.25)
        self.assertEqual(z['tires'][0]['max_slip_angle'], 12)
        self.assertAlmostEqual(z['tires'][0]['lateral_grip'], 1.8)
        rigid_body = z['rigid_body']
        self.assertAlmostEqual(rigid_body['mass'], 1.45)
        mass, (length, width, height) = rigid_body['mass'], rigid_body['dimensions']
        # the box's diagonal, not doubled for the yaw (NFS Hot Pursuit 2 doubles it)
        self.assertAlmostEqual(rigid_body['inertia_tensor'][10], mass / 12 * (length**2 + width**2), places=5)
        self.assertEqual(rigid_body['yaw_inertia_scale'], 2)
        self.assertAlmostEqual(z['suspensions'][0]['stiffness'], 50)
        self.assertEqual(z['drive_train']['num_gears'], 6)
        self.assertEqual(z['drive_train']['rear_torque_split'], 1)
        self.assertAlmostEqual(z['engine']['redline_rpm'], 7000)
        self.assertEqual(z['engine']['turbo_torque_curve'], [0] * 9)
        self.assertAlmostEqual(z['aero']['drag'], 0.00042)
        self.assertAlmostEqual(z['controls']['brake_balance'], 0.5)
        self.assertEqual(z['nitrous'], {'tank_seconds': 0, 'shots': 0, 'unused_8': 0, 'torque_factor': 0})
        # the nitrous upgrade rows: 2, 4, 6 s
        self.assertEqual([(x['tank_seconds'], x['shots']) for x in z['nitrous_upgrades']], [(2, 2), (4, 4), (6, 6)])
        self.assertEqual([x['num_gears'] for x in z['transmission_upgrades']], [6, 6, 6])
        self.assertAlmostEqual(z['weight_upgrades'][2]['mass_scale'], 0.85)
        self.assertEqual([x['redline_rpm'] for x in z['ecu_upgrades']], [500, 500, 1000])
        self.assertAlmostEqual(z['brake_upgrades'][2]['brake_torque'], 0.8)
        self.assertAlmostEqual(z['suspension_upgrades'][2]['lowering'], 0.1)
        self.assertAlmostEqual(z['tire_upgrades'][2]['rear']['lateral_grip'], 2.5)
        self.assertAlmostEqual(z['unique_upgrades']['rear_torque_split'], 0.801)
        self.assertAlmostEqual(z['unique_upgrades']['turbo_torque_curve'][8], 0.012)
        # every racer's and traffic car's gears are the non-zero ratios from the first gear
        for car_type in car_types:
            ratios = car_type['drive_train']['gear_ratios'][2:]
            self.assertEqual(car_type['drive_train']['num_gears'], (ratios + [0]).index(0), car_type['name'])
        self.assertEqual(
            [x['name'] for x in car_types if any(x['engine']['turbo_torque_curve'])], ['ECLIPSE', 'RX7', 'SKYLINE']
        )

    def test_sounds_cameras_gauges_and_front_end_values_should_be_read_where_speed1_reads_them(self):
        car_types = self._car_types()
        z = next(x for x in car_types if x['name'] == '350Z')
        # four engine sound blocks, one per ENGINE / TURBO upgrade level
        self.assertEqual(len(z['engine_sounds']), 4)
        stock = z['engine_sounds'][0]
        self.assertEqual((stock['layer_a_volume'], stock['layer_b_volume']), (20000, 32000))
        self.assertEqual((stock['layer_balance'], stock['mode_2_layer_balance']), (200, 850))
        self.assertEqual((stock['shift_up_rpm_drop'], stock['shift_up_drop_time']), (600, 400))
        self.assertAlmostEqual(stock['shift_down_settle_rate'], 0.85)
        self.assertEqual(stock['turbo_spool_max'], 44)
        self.assertEqual(stock['pitch_offset'], -1000)
        self.assertEqual(stock['unused'], bytes(16))
        # the views: types 0..4, the bumper's and the high chase view's pitch, the split screen ones further back
        camera = z['camera']
        self.assertEqual((camera['num_views'], camera['num_split_screen_views']), (5, 5))
        self.assertEqual([v['type'] for v in camera['views']], [0, 1, 2, 3, 4])
        self.assertEqual([v['pitch'] for v in camera['views']], [0, 0, 500, 0, 3040])
        self.assertAlmostEqual(camera['views'][0]['distance'], -5.8, places=5)
        self.assertAlmostEqual(camera['views'][3]['side'], -0.44, places=5)
        self.assertAlmostEqual(camera['split_screen_views'][0]['distance'], -8.2, places=5)
        # the drag race tachometer needle sweeps -43..43 degrees
        self.assertEqual((z['gauges']['tach_min_angle'], z['gauges']['tach_max_angle']), (-43, 43))
        self.assertEqual(z['tyre_size'], 26)
        self.assertEqual((z['num_skins'], z['skins'][0]), (1, 1))
        self.assertEqual(z['price'], 35000)
        self.assertEqual(z['default_status'], 4)
        self.assertEqual(z['traffic_weights'], [1] * 5)
        # the starting cars are in the car lists from the start; the traffic cars pick from up to 8 paints
        self.assertEqual(
            [x['name'] for x in car_types if x['default_status'] == 0],
            ['GOLF', 'MIATA', 'NEON', 'CIVIC', 'PEUGOT', 'CELICA', 'ECLIPSE', 'RX7'],
        )
        traffic = car_types[20:]
        self.assertEqual([x['num_skins'] for x in traffic], [1, 8, 1, 1, 6, 8, 1, 2, 8, 8, 3, 8, 8, 5, 8])
        for car_type in traffic:
            self.assertEqual(car_type['skins'][: car_type['num_skins']], list(range(1, car_type['num_skins'] + 1)))
            self.assertEqual(car_type['price'], 1)
        # what Speed1.exe never reads keeps its values
        self.assertEqual({x['unused_d4'] for x in car_types}, {1.9199999570846558})
        self.assertEqual({x['unused_80'] for x in car_types}, {bytes(0x40)})

    @staticmethod
    def _skins_chunk(records) -> bytes:
        payload = b''.join(
            struct.pack('<ii32sIII12s', car, number, name.encode(), color, 0x93C0EAF6, 0xC2FA99BC, bytes(12))
            for car, number, name, color in records
        )
        return _chunk(0x34601, payload)

    def test_paints_should_be_read_from_nfsu_chunks_only_and_written_back(self):
        from resources.blackbox.chunks import find_chunk
        from resources.blackbox.nfsu_cars import NfsuCarSkins

        nfsu = self._skins_chunk([(0, 1, 'Silver', 0x20), (21, 8, 'Metal', 0x2000)])
        # NFSU2's chunk 0x34601 has the same records with no colour bits; NFS Hot Pursuit 2's has 64 car types
        nfsu2 = self._skins_chunk([(0, 1, 'Silver', 0)])
        hp2 = self._skins_chunk([(40, 1, 'Silver', 0x20)])
        for chunk, expected in ((nfsu, True), (nfsu2, False), (hp2, False)):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, 'GLOBALB.BUN')
                with open(path, 'wb') as f:
                    f.write(chunk)
                clear_file_cache(path)
                (name, block, data) = require_file(path, lazy=False)
                self.assertEqual(block.pack(data, name=name), chunk)
                possible = block.field_blocks_map['chunks'].child.possible_blocks
                self.assertEqual(isinstance(possible[data['chunks'][0]['choice_index']], NfsuCarSkins), expected)
                if expected:
                    skins = find_chunk(data['chunks'], 0x34601)['skins']
                    self.assertEqual(
                        [(x['car_type_index'], x['skin_number'], x['unused_name']) for x in skins],
                        [(0, 1, 'Silver'), (21, 8, 'Metal')],
                    )
                clear_file_cache(path)


def _names4(*texts: str) -> Tuple[bytes, List[int]]:
    """NFSU2's names chunk (texts 4-byte aligned) and the offsets / 4 of the texts"""
    data, offsets = b'', []
    for text in texts:
        offsets.append(len(data) // 4)
        data += text.encode() + b'\0'
        data += b'\0' * (-len(data) % 4)
    return data, offsets


class TestNfsu2CarData(unittest.TestCase):
    def _bundle(self) -> bytes:
        names, (stock, kit00, bumper, paint) = _names4('STOCK', '_KIT00', '_FRONT_BUMPER', 'GLOSS_L1_COLOR01')
        cars = sorted([bin_hash('SKYLINE'), bin_hash('PAINT')])
        car, paints = cars.index(bin_hash('SKYLINE')), cars.index(bin_hash('PAINT'))
        attributes = [(bin_hash('RED'), 200), (bin_hash('GREEN'), 10), (bin_hash('BLUE'), 20)]
        # count, then the attribute indices
        lists = [3, 0, 1, 2]
        # templated: the car's name, `_KIT00`, `_FRONT_BUMPER` and a level of detail letter
        models = [struct.pack('<BBH8I', 1, 0, kit00, bumper, bumper, bumper, *[0xFFFFFFFF] * 5)]
        parts = [
            # part hash, slot, upgrade level x 32 + group, templated, car, name, attribute list, model
            struct.pack('<IBBBBHHH', 0x12345678, 1, 0, 1, car, stock, 0xFFFF, 0),
            struct.pack('<IBBBBHHH', 0x9ABCDEF0, 48, 0x21, 0, paints, paint, 0, 0xFFFF),
        ]
        header = struct.pack(
            '<15I', 0, 0, 6, 0, 0, 0, 0, 0, len(attributes), 0, len(cars), 0, len(models), 0, len(parts)
        )
        parts_data = b''.join(parts)
        return _chunk(
            0x80034602,
            _chunk(0x34603, header)
            + _chunk(0x34606, names)
            + _chunk(0x3460C, struct.pack(f'<{len(lists)}H', *lists))
            + _chunk(0x34605, b''.join(struct.pack('<II', *x) for x in attributes))
            + _chunk(0x3460A, b''.join(models))
            + _chunk(0x3460B, struct.pack(f'<{len(cars)}I', *cars))
            + _chunk(0x34604, parts_data + b'\0' * (-len(parts_data) % 4)),
        )

    def test_parts_should_be_read_written_back_and_get_their_meshes(self):
        data = self._bundle()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'GLOBALB.BUN')
            with open(path, 'wb') as f:
                f.write(data)
            (name, block, read) = require_file(path, lazy=False)
            self.assertEqual(block.pack(read, name=name), data)
            car_data = NfsuCarData(read)
        self.assertEqual(car_data.game, 'nfsu2')
        # no car types: the car named by the export
        [bumper] = nfsu_car_parts(car_data, 'SKYLINE')
        paint = car_data.parts[1]
        self.assertEqual((bumper['name'], bumper['car_name'], bumper['level']), ('STOCK', 'SKYLINE', 0))
        self.assertEqual(
            nfsu2_part_mesh_names(car_data, bumper, {})[:4],
            [f'SKYLINE_KIT00_FRONT_BUMPER_{x}' for x in 'ABC'] + [None],
        )
        self.assertEqual((paint['name'], paint['level'], paint['index']), ('GLOSS_L1_COLOR01', 1, 1))
        self.assertEqual(paint['attributes'], {'RED': 200, 'GREEN': 10, 'BLUE': 20})

    def test_slots_should_offer_the_parts_of_their_groups(self):
        # SPOILER (car slot 12): the car's own (0xFFFFFFFF), then the shared SPOILER group's (chunk 0x34607,
        # speed2.exe 0x61b980); a part of the car marked EXCLUDE_UG1 is not offered on a car of NFSU's (SKYLINE)
        names, (stock, kitw, spoiler, style) = _names4('STOCK', 'KIT', '_SPOILER', '_STYLE01')
        cars = sorted([bin_hash('SKYLINE'), bin_hash('SPOILER')])
        car, shared = cars.index(bin_hash('SKYLINE')), cars.index(bin_hash('SPOILER'))
        attributes = [(bin_hash('EXCLUDE_UG1'), 1)]
        lists = [1, 0]
        models = [
            struct.pack('<BBH8I', 1, 0, 0xFFFF, spoiler, *[0xFFFFFFFF] * 7),
            struct.pack('<BBH8I', 1, 0, style, spoiler, *[0xFFFFFFFF] * 7),
        ]
        parts = [
            struct.pack('<IBBBBHHH', 1, 12, 0, 1, car, stock, 0xFFFF, 0),
            struct.pack('<IBBBBHHH', 2, 12, 0x21, 1, car, kitw, 0, 0),
            struct.pack('<IBBBBHHH', 3, 12, 0x21, 1, shared, stock, 0xFFFF, 1),
        ]
        header = struct.pack(
            '<15I', 0, 0, 6, 0, 0, 0, 0, 0, len(attributes), 0, len(cars), 0, len(models), 0, len(parts)
        )
        groups = [[0xFFFFFFFF, 0]] * 170
        groups[12] = [0xFFFFFFFF, bin_hash('SPOILER')]
        parts_data = b''.join(parts)
        bundle = _chunk(0x34607, b''.join(struct.pack('<II', *x) for x in groups)) + _chunk(
            0x80034602,
            _chunk(0x34603, header)
            + _chunk(0x34606, names)
            + _chunk(0x3460C, struct.pack(f'<{len(lists)}H', *lists))
            + _chunk(0x34605, b''.join(struct.pack('<II', *x) for x in attributes))
            + _chunk(0x3460A, b''.join(models))
            + _chunk(0x3460B, struct.pack(f'<{len(cars)}I', *cars))
            + _chunk(0x34604, parts_data + b'\0' * (-len(parts_data) % 4)),
        )
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'GLOBALB.BUN')
            with open(path, 'wb') as f:
                f.write(bundle)
            (name, block, read) = require_file(path, lazy=False)
            self.assertEqual(block.pack(read, name=name), bundle)
            car_data = NfsuCarData(read)
        offered = nfsu2_slot_parts(car_data, 'SKYLINE', 'SPOILER')
        self.assertEqual([x['part'] for x in offered], [1, 3])
        self.assertEqual(nfsu2_part_mesh_names(car_data, offered[1], {})[:2], ['SPOILER_STYLE01_SPOILER_A', None])

    def test_rims_should_be_named_by_their_brand(self):
        # a rim's templated mesh names start with its BRAND_NAME (`templated` 2: the WHEEL_MANUFACTURER part's name);
        # the version 6 parts keep no mesh ids of their own: `nfsu2_part_mesh_names` gives the meshes
        from resources.blackbox.nfsu_cars import NFSU2_CAR_PART_SLOTS

        names, (bbs, rim, style, size) = _names4('BBS', 'STYLE01', '_STYLE01', '_15_23')
        cars = [bin_hash('WHEELS')]
        attributes = [(bin_hash('BRAND_NAME'), bin_hash('BBS'))]
        lists = [1, 0]
        models = [struct.pack('<BBH8I', 1, 0, style, size, *[0xFFFFFFFF] * 7)]
        wheel, manufacturer = NFSU2_CAR_PART_SLOTS.index('WHEEL'), NFSU2_CAR_PART_SLOTS.index('WHEEL_MANUFACTURER')
        parts = [
            struct.pack('<IBBBBHHH', 1, manufacturer, 0, 0, 0, bbs, 0xFFFF, 0xFFFF),
            struct.pack('<IBBBBHHH', 2, wheel, 0, 2, 0, rim, 0, 0),
        ]
        header = struct.pack(
            '<15I', 0, 0, 6, 0, 0, 0, 0, 0, len(attributes), 0, len(cars), 0, len(models), 0, len(parts)
        )
        parts_data = b''.join(parts)
        bundle = _chunk(
            0x80034602,
            _chunk(0x34603, header)
            + _chunk(0x34606, names)
            + _chunk(0x3460C, struct.pack(f'<{len(lists)}H', *lists))
            + _chunk(0x34605, b''.join(struct.pack('<II', *x) for x in attributes))
            + _chunk(0x3460A, b''.join(models))
            + _chunk(0x3460B, struct.pack('<I', *cars))
            + _chunk(0x34604, parts_data + b'\0' * (-len(parts_data) % 4)),
        )
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'GLOBALB.BUN')
            with open(path, 'wb') as f:
                f.write(bundle)
            (_, _, read) = require_file(path, lazy=False)
            car_data = NfsuCarData(read)
        rim_part = car_data.parts[1]
        self.assertEqual(rim_part['car_name'], 'WHEELS')
        self.assertEqual(nfsu2_part_mesh_names(car_data, rim_part, {})[:2], ['BBS_STYLE01_15_23_A', None])
        self.assertTrue(all('meshes' not in x for x in car_data.parts))

    def test_light_slots_should_show_the_textures_of_the_light_parts(self):
        # speed2.exe 0x631e20: `<TEXTURE_NAME>_OFF` / `_GLASS_OFF`, the centre brake light the car's
        part = {'meshes': ['T_STYLE01_HEADLIGHT_LEFT_A'], 'texture_name': bin_hash('T_STYLE01_HEADLIGHT')}
        stock = {'meshes': ['T_KIT00_HEADLIGHT_LEFT_A'], 'texture_name': bin_hash('T_KIT00_HEADLIGHT')}
        textures = nfsu2_light_textures('T', [{'slot': 'HEADLIGHT', 'stock': 0, 'parts': [stock, part]}])
        own = textures['T_STYLE01_HEADLIGHT_LEFT_A']
        self.assertEqual(own[bin_hash('HEADLIGHT_LEFT')], bin_hash('T_STYLE01_HEADLIGHT_OFF'))
        self.assertEqual(own[bin_hash('HEADLIGHT_GLASS_RIGHT')], bin_hash('T_STYLE01_HEADLIGHT_GLASS_OFF'))
        other = textures[None]
        self.assertEqual(other[bin_hash('HEADLIGHT_LEFT')], bin_hash('T_KIT00_HEADLIGHT_OFF'))
        self.assertEqual(other[bin_hash('BRAKELIGHT_LEFT')], bin_hash('BRAKELIGHT_OFF'))
        self.assertEqual(other[bin_hash('BRAKELIGHT_CENTRE')], bin_hash('T_CENTRE_BRAKELIGHT_OFF'))

    def test_cut_names_should_be_completed(self):
        from resources.blackbox.geometries.nfsu import _nfsu_car_name_tails

        # mesh names cut to 27 characters, texture names to 23
        name = 'SKYLINE_KIT00_HEADLIGHT_LEFT_A'
        tails = _nfsu_car_name_tails()
        cut = name[:27]
        self.assertIn(name, [cut + rest for j in range(len(cut)) for rest in tails.get(cut[len(cut) - j :], [])])
        texture = 'SKYLINE_KIT00_HEADLIGHT_GLASS_OFF'
        names = nfsu_texture_full_names({bin_hash(texture): ({'name': texture[:23]},)}, NFSU2_TEXTURE_ENDINGS)
        self.assertEqual(names, {bin_hash(texture): texture})


def _nfsmw_globalb(car: str, light_materials: List[str]) -> bytes:
    """An NFSMW GLOBALB: the light materials `light_materials` (NFSU's and two more values, 168 bytes) and a part
    database of one part of `car` (model entries of 5 levels of detail)"""
    names, (stock, kit, body) = _names4('STOCK', '_KIT00', '_BODY')
    models = [struct.pack('<BBH5I', 1, 0, kit, body, body, body, body, 0xFFFFFFFF)]
    parts = struct.pack('<IBBBBHHH', 1, 23, 0, 1, 0, stock, 0xFFFF, 0) + b'\0\0'
    header = struct.pack('<15I', 0, 0, 6, 0, 0, 0, 0, 0, 0, 0, 1, 0, 1, 0, 1)
    database = _chunk(
        0x80034602,
        _chunk(0x34603, header)
        + _chunk(0x34606, names)
        + _chunk(0x3460C, b'')
        + _chunk(0x34605, b'')
        + _chunk(0x3460A, b''.join(models))
        + _chunk(0x3460B, struct.pack('<I', bin_hash(car)))
        + _chunk(0x34604, parts),
    )
    materials = b''.join(
        _light_material(x, CHROME)[:4] + struct.pack('<I', 168) + _light_material(x, CHROME)[8:] + b'\0' * 8
        for x in light_materials
    )
    return materials + database


class TestNfsmwCarData(unittest.TestCase):
    def test_parts_should_have_five_levels_of_detail(self):
        # NFSMW's model entries (24 bytes): one mesh of levels of detail A..E, templated as NFSU2's
        names, (stock, kit, body) = _names4('STOCK', '_KIT00', '_BODY')
        cars = [bin_hash('RX8')]
        models = [struct.pack('<BBH5I', 1, 0, kit, body, body, body, body, 0xFFFFFFFF)]
        parts = [struct.pack('<IBBBBHHH', 1, 23, 0, 1, 0, stock, 0xFFFF, 0)]
        header = struct.pack('<15I', 0, 0, 6, 0, 0, 0, 0, 0, 0, 0, len(cars), 0, len(models), 0, len(parts))
        parts_data = b''.join(parts)
        bundle = _chunk(
            0x80034602,
            _chunk(0x34603, header)
            + _chunk(0x34606, names)
            + _chunk(0x3460C, b'')
            + _chunk(0x34605, b'')
            + _chunk(0x3460A, b''.join(models))
            + _chunk(0x3460B, struct.pack('<I', *cars))
            + _chunk(0x34604, parts_data + b'\0' * (-len(parts_data) % 4)),
        )
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'GLOBALB.BUN')
            with open(path, 'wb') as f:
                f.write(bundle)
            (name, block, read) = require_file(path, lazy=False)
            self.assertEqual(block.pack(read, name=name), bundle)
            car_data = NfsuCarData(read)
        self.assertEqual(car_data.game, 'nfsmw')
        [part] = nfsu_car_parts(car_data, 'RX8')
        self.assertEqual(nfsu2_part_mesh_names(car_data, part, {}), [f'RX8_KIT00_BODY_{x}' for x in 'ABCD'] + [None])

    def test_roof_scoops_should_be_offered_with_their_marker_only(self):
        # ROOF (car and part slot 62): "NO ROOF SCOOP" (level 0, no model) and a scoop of level 1, drawn at the BASE
        # marker ROOF_SCOOP; a car without it (BMWM3GTRE46) keeps the stock part, not offered
        from serializers.misc.nfsu_car import nfsu2_car_slots

        names, (stock, scoop, kit, roof) = _names4('NO ROOF SCOOP', 'SCOOP', '_KIT00', '_ROOF')
        cars = [bin_hash('RX8')]
        models = [struct.pack('<BBH5I', 1, 0, kit, roof, *[0xFFFFFFFF] * 4)]
        parts = [
            struct.pack('<IBBBBHHH', 1, 62, 0, 1, 0, stock, 0xFFFF, 0xFFFF),
            struct.pack('<IBBBBHHH', 2, 62, 0x20, 1, 0, scoop, 0xFFFF, 0),
        ]
        header = struct.pack('<15I', 0, 0, 6, 0, 0, 0, 0, 0, 0, 0, len(cars), 0, len(models), 0, len(parts))
        parts_data = b''.join(parts)
        bundle = _chunk(
            0x80034602,
            _chunk(0x34603, header)
            + _chunk(0x34606, names)
            + _chunk(0x3460C, b'')
            + _chunk(0x34605, b'')
            + _chunk(0x3460A, b''.join(models))
            + _chunk(0x3460B, struct.pack('<I', *cars))
            + _chunk(0x34604, parts_data + b'\0' * (-len(parts_data) % 4)),
        )
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'GLOBALB.BUN')
            with open(path, 'wb') as f:
                f.write(bundle)
            (name, block, read) = require_file(path, lazy=False)
            car_data = NfsuCarData(read)
            meshes = {1: 'RX8_KIT00_ROOF_A'}
            [placed] = [
                x for x in nfsu2_car_slots(car_data, 'RX8', meshes, folder, {'ROOF_SCOOP'}) if x['slot'] == 'ROOF'
            ]
            [unplaced] = [x for x in nfsu2_car_slots(car_data, 'RX8', meshes, folder, set()) if x['slot'] == 'ROOF']
        self.assertEqual(([x['name'] for x in placed['parts']], placed['offered']), (['NO ROOF SCOOP', 'SCOOP'], True))
        self.assertEqual(([x['name'] for x in unplaced['parts']], unplaced['offered']), (['NO ROOF SCOOP'], False))

    def test_attributes_should_give_the_wheels(self):
        from serializers.misc.nfsmw_attributes import NfsmwVault, nfsmw_car_wheels, vlt_hash

        # a VPAK: the vlt part (+0x20) with an export of an `ecar` collection whose layout pointer (+0x1c, fixed by
        # PtrN to the bin part at 0x80 + target) leads to its fields
        layout = bytearray(0x120)
        for k in range(4):
            struct.pack_into(
                '<4f', layout, 0x10 + 16 * k, 1.5 if k < 2 else -1.2, 0.9 if k in (0, 3) else -0.9, 0, 0.33
            )
        struct.pack_into('<7f', layout, 0x58, *[1.0] * 7)
        struct.pack_into('<4f', layout, 0xDC, 0.27, 0.27, 0.31, 0.31)
        struct.pack_into('<f', layout, 0xF0, 0.35)
        layout[0x116:0x11C] = bytes([0, 40, 0, 0, 0, 0])
        record = struct.pack('<8I', vlt_hash('rx8'), vlt_hash('ecar'), 0, 0, 0, 0, 0, 0)

        def chunk(tag: str, payload: bytes) -> bytes:
            return tag[::-1].encode() + struct.pack('<I', 8 + len(payload)) + payload

        # ExpN, then the record in DatN (offsets from the vlt part), then PtrN fixing its layout pointer
        exports_length = 8 + 4 + 20
        exports = chunk('ExpN', struct.pack('<I5I', 1, 0, 0x8E112EB7, 0, len(record), exports_length + 8))
        pointers = chunk('PtrN', struct.pack('<3I', exports_length + 8 + 0x1C, 0x10003, 0))
        vlt = exports + chunk('DatN', record) + pointers
        header = bytearray(0x80)
        struct.pack_into('<I', header, 0x20, 0x80 + len(layout))
        wheels = nfsmw_car_wheels(NfsmwVault(bytes(header) + bytes(layout) + vlt), 'RX8')
        self.assertEqual([round(x, 3) for x in wheels['offsets'][0]], [1.5, 0.9, 0, 0.33])
        self.assertEqual([round(x, 3) for x in wheels['skid_widths']], [0.27, 0.27, 0.31, 0.31])
        self.assertEqual(wheels['front_track_mm'][1], 40)
        self.assertAlmostEqual(wheels['camber'][0], 0.35, 6)

    def test_wheels_should_rest_under_their_arches(self):
        from serializers.misc.nfsu_car import NFSMW_ARCH_GAP, nfsmw_wheels

        attributes = {
            'offsets': [[1.5, 0.9, 0, 0.33], [1.5, -0.9, 0, 0.33], [-1.2, -0.9, 0, 0.33], [-1.2, 0.9, 0, 0.33]],
            'skid_widths': [0.27] * 4,
            'kit_width_scales': [[1, 1]] * 7,
            'camber': [0, 0],
            'front_track_mm': [0] * 6,
            'rear_track_mm': [0] * 6,
            'mirror_left': False,
            'physics_radius': [0.34, 0.34],
        }
        # the body's arch tops 0.6 over the front wheels, 0.62 over the rear ones
        body = [(x, y, z) for x, z in ((1.5, 0.6), (-1.2, 0.62)) for y in (0.85, -0.85)]
        wheels, rig = nfsmw_wheels(attributes, body)
        self.assertAlmostEqual(wheels[0]['position'][2], 0.6 - 0.33 - NFSMW_ARCH_GAP, 4)
        self.assertAlmostEqual(wheels[3]['position'][2], 0.62 - 0.33 - NFSMW_ARCH_GAP, 4)
        self.assertEqual(rig['front_track_mm'], [0] * 6)

    def test_light_material_params_should_be_the_nfsmw_effect_ones(self):
        from serializers.misc.nfsu_car import nfsmw_light_material_params, nfsu_light_material_params

        names = [
            'diffuse_min_scale',
            'diffuse_min',
            'diffuse_max_scale',
            'diffuse_max',
            'diffuse_min_alpha',
            'diffuse_max_alpha',
            'specular_power',
            'specular_min_scale',
            'specular_min',
            'specular_max_scale',
            'specular_max',
            'envmap_power',
            'envmap_min_scale',
            'envmap_min',
            'envmap_max_scale',
            'envmap_max',
        ]
        values, i = {}, 0
        for key in names:
            width = 3 if key.endswith(('_min', '_max')) else 1
            values[key] = CHROME[i : i + width] if width == 3 else CHROME[i]
            i += width
        material = {**values, 'name_hash': 0, 'diffuse_max_alpha': 0.5}
        nfsu = nfsu_light_material_params(material, 0x180)
        nfsmw = nfsmw_light_material_params(material)
        # speed.exe 0x6c76e0: the environment map x 1 (NFSU x 0.5), the specular power x 1 (x 1.1), alpha range / 4
        self.assertEqual(nfsmw['envmap_min'], [x * 2 for x in nfsu['envmap_min']])
        self.assertEqual(nfsmw['specular_power'], 4)
        self.assertAlmostEqual(nfsmw['diffuse_range'][3], -0.5 / 4, 6)

    def test_shared_part_should_take_the_nfsmw_light_material_params(self):
        # part.json's light materials replace car.json's in the viewer: a shared part of NFSMW (CARS/PLATES, its plate
        # drawn with LICENSEPLATE) gives NFSMW's, as car.json does
        from serializers import NfsuBinGeometrySerializer
        from serializers.misc.nfsu_car import nfsmw_light_material_params, nfsu2_shared_part_export

        serializer = NfsuBinGeometrySerializer()
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        with tempfile.TemporaryDirectory() as folder:
            globalb = os.path.join(folder, 'GLOBAL', 'GLOBALB.BUN')
            os.makedirs(os.path.dirname(globalb))
            with open(globalb, 'wb') as f:
                f.write(_nfsmw_globalb('CARRERAGT', ['LICENSEPLATE', 'DEFAULT']))
            os.makedirs(os.path.join(folder, 'CARS', 'PLATES'))
            with (
                open('test/samples/NFSMW_PLATES_GEOMETRY.BIN', 'rb') as f,
                open(os.path.join(folder, 'CARS', 'PLATES', 'GEOMETRY.BIN'), 'wb') as out,
            ):
                out.write(f.read())
            car_data = NfsuCarData(require_file(globalb, lazy=False)[2])
            out = os.path.join(folder, 'out')
            os.makedirs(out)
            nfsu2_shared_part_export(
                'CARRERAGT',
                os.path.join(folder, 'CARS'),
                'PLATES/GEOMETRY.BIN',
                ['LICENSE_PLATE_STYLE01_A'],
                out,
                serializer.settings,
                {'global': globalb},
            )
            with open(os.path.join(out, 'part.json')) as f:
                part = json.load(f)
        self.assertEqual(car_data.game, 'nfsmw')
        self.assertEqual(sorted(part['light_materials']), ['DEFAULT', 'LICENSEPLATE'])
        material = car_data.light_materials[bin_hash('LICENSEPLATE')]
        self.assertEqual(
            part['light_materials']['LICENSEPLATE'], json.loads(json.dumps(nfsmw_light_material_params(material)))
        )

    def test_shared_part_file_should_be_found_in_any_letter_case(self):
        # a case-sensitive file system with the game's folders in lower case: CARS/PLATES/GEOMETRY.BIN is
        # cars/plates/geometry.bin there
        from unittest.mock import patch

        from serializers.misc.nfsu_car import nfsu_file_mesh_names

        isfile = os.path.isfile

        def case_sensitive_isfile(path):
            directory, name = os.path.split(path)
            return isfile(path) and name in os.listdir(directory or '.')

        with tempfile.TemporaryDirectory() as folder:
            os.makedirs(os.path.join(folder, 'cars', 'plates'))
            with (
                open('test/samples/NFSMW_PLATES_GEOMETRY.BIN', 'rb') as f,
                open(os.path.join(folder, 'cars', 'plates', 'geometry.bin'), 'wb') as out,
            ):
                out.write(f.read())
            with patch('os.path.isfile', case_sensitive_isfile):
                names = nfsu_file_mesh_names(os.path.join(folder, 'cars', 'PLATES', 'GEOMETRY.BIN'))
            clear_file_cache(os.path.join(folder, 'cars', 'plates', 'geometry.bin'))
        self.assertIn('LICENSE_PLATE_STYLE01_A', names.values())

    def test_window_slots_should_keep_their_names_to_crack_by_their_zones(self):
        # speed.exe draws every window slot WINDOW_<side> with WINDOW_FRONT: the exported objects keep the slot's name
        # (`<mesh>__WINDOW_REAR`), so each takes the damage textures of its zone (`nfsmw_damage_zones`)
        from serializers.misc.nfsu_car import NFSMW_WINDOW_SLOTS, NfsuCarRendering

        front = ({'name_hash': bin_hash('WINDOW_FRONT')}, 0, b'')
        textures = {bin_hash('WINDOW_FRONT'): front}
        with tempfile.TemporaryDirectory() as folder:
            globalb = os.path.join(folder, 'GLOBALB.BUN')
            with open(globalb, 'wb') as f:
                f.write(_nfsmw_globalb('BMWM3GTR', ['DEFAULT']))
            rendering = NfsuCarRendering('BMWM3GTR', [], {'global': globalb}, textures)
        self.assertEqual(rendering.game, 'nfsmw')
        for slot in NFSMW_WINDOW_SLOTS:
            self.assertIs(textures[bin_hash(slot)], front)
            self.assertEqual(rendering.runtime_texture(bin_hash(slot), None), bin_hash(slot))
            if slot != 'WINDOW_FRONT':
                self.assertEqual(rendering.window_names[bin_hash(slot)], slot)

    def test_driver_slot_should_show_the_driver_cutout(self):
        # the DRIVER_A meshes draw the run time slot DRIVER_PLAYER, which no car pack holds
        from serializers.misc.nfsu_car import NfsuCarRendering

        cutout = ({'name_hash': bin_hash('DRIVER_CUTOUT')}, 0, b'')
        with tempfile.TemporaryDirectory() as folder:
            globalb = os.path.join(folder, 'GLOBALB.BUN')
            with open(globalb, 'wb') as f:
                f.write(_nfsmw_globalb('BMWM3GTR', ['DEFAULT']))
            rendering = NfsuCarRendering('BMWM3GTR', [], {'global': globalb}, {bin_hash('DRIVER_CUTOUT'): cutout})
        self.assertEqual(rendering.runtime_texture(bin_hash('DRIVER_PLAYER'), None), bin_hash('DRIVER_CUTOUT'))


class TestNfsuCarSkin(unittest.TestCase):
    def test_layers_should_be_put_blended_and_remapped_as_the_game(self):
        dummy = np.zeros((1, 5, 4), dtype=np.uint8)
        # a swatch of the spoiler's paint (ARGB 0xbf00ff00)
        dummy[0, 4] = (0, 255, 0, 0xBF)
        paint = {'color': [100, 100, 100], 'gloss': 128}
        colour = np.zeros((1, 5, 4), dtype=np.uint8)
        mask = np.zeros((1, 5, 4), dtype=np.uint8)
        # texel 1: put (mask blue >= 128); texel 2: blended at 64 / 128; texel 3: remapped (red weight 1)
        colour[0, 1] = (10, 20, 30, 40)
        mask[0, 1, 2] = 200
        colour[0, 2] = (200, 0, 0, 0)
        mask[0, 2, 2] = 64
        colour[0, 3] = (255, 0, 0, 255)
        mask[0, 3, 2] = 255
        red_paint = {'color': [250, 5, 6], 'gloss': 100}
        skin = nfsu_car_skin(dummy, paint, [(colour, mask, False, [])], {})
        self.assertEqual(skin[0, 0].tolist(), [100, 100, 100, 128])
        self.assertEqual(skin[0, 1].tolist(), [10, 20, 30, 40])
        self.assertEqual(skin[0, 2].tolist(), [150, 50, 50, 64])
        remapped = nfsu_car_skin(dummy[:, 3:4], paint, [(colour[:, 3:4], mask[:, 3:4], True, [red_paint])], {})
        self.assertEqual(remapped[0, 0].tolist(), [250, 5, 6, 100])
        # the swatch takes its paint, else the body's
        self.assertEqual(skin[0, 4].tolist(), [100, 100, 100, 128])
        swatch = nfsu_car_skin(dummy, paint, [], {'PAINT_SPOILER': red_paint})
        self.assertEqual(swatch[0, 4].tolist(), [250, 5, 6, 100])

    def test_nfsu2_skin_should_take_the_masks_green_and_its_swatches(self):
        # speed2.exe 0x611f10: the mask's green (a yellow mask, blue 0, puts the texel), the roof's cyan swatch
        dummy = np.zeros((1, 2, 4), dtype=np.uint8)
        dummy[0, 1] = (255, 255, 0, 0xBF)
        paint = {'color': [100, 100, 100], 'gloss': 128}
        colour = np.full((1, 2, 4), 7, dtype=np.uint8)
        mask = np.zeros((1, 2, 4), dtype=np.uint8)
        mask[0, 0] = (255, 255, 0, 255)
        roof = {'color': [1, 2, 3], 'gloss': 4}
        skin = nfsu_car_skin(
            dummy,
            paint,
            [(colour, mask, False, [])],
            {'PAINT_ROOF': roof},
            mask_channel=1,
            swatches=NFSU2_SKIN_SWATCHES,
        )
        self.assertEqual(skin[0].tolist(), [[7, 7, 7, 7], [1, 2, 3, 4]])

    def test_textures_with_alpha_sorting_should_be_drawn_after_the_others(self):
        # the driver's silhouette (DRIVER) before the windows over it (WINDOW2), Speed1.exe 0x40f0f0
        self.assertEqual(nfsu_render_order({'rendering_order': 5, 'apply_alpha_sorting': 0}), 5)
        self.assertEqual(nfsu_render_order({'rendering_order': 5, 'apply_alpha_sorting': 1}), 13)
        self.assertEqual(nfsu_render_order(None), 0)

    def test_light_slots_should_show_the_on_or_off_textures(self):
        slots = nfsu_light_slots(['350Z_KIT00_HEADLIGHT_A', '350Z_STYLE01_BRAKELIGHT_B', '350Z_KIT00_BODY_A'])
        self.assertEqual(
            slots[bin_hash('350Z_KIT00_HEADLIGHT_LEFT')],
            ('350Z_KIT00_HEADLIGHT_LEFT', '350Z_KIT00_HEADLIGHT_ON', None, 'headlight'),
        )
        self.assertEqual(
            slots[bin_hash('350Z_STYLE01_BRAKELIGHT_GLASS_RIGHT')],
            (
                '350Z_STYLE01_BRAKELIGHT_GLASS_RIGHT',
                '350Z_STYLE01_BRAKELIGHT_GLASS_OFF',
                '350Z_STYLE01_BRAKELIGHT_GLASS_ON',
                'brakelight',
            ),
        )
        self.assertNotIn(bin_hash('350Z_KIT00_BODY_LEFT'), slots)

    def test_centre_brake_light_should_stay_off(self):
        # Speed1.exe 0x56cae0: the CENTRE slots show `_OFF` braking or not; no headlight CENTRE slot
        slots = nfsu_light_slots(['350Z_KIT00_BRAKELIGHT_A', '350Z_KIT00_HEADLIGHT_A'])
        self.assertEqual(slots[bin_hash('350Z_KIT00_BRAKELIGHT_CENTRE')][1:3], ('350Z_KIT00_BRAKELIGHT_OFF', None))
        self.assertEqual(slots[bin_hash('350Z_KIT00_BRAKELIGHT_GLASS_CENTRE')][2], None)
        self.assertNotIn(bin_hash('350Z_KIT00_HEADLIGHT_CENTRE'), slots)


class TestNfsuCarExport(unittest.TestCase):
    def test_meshes_should_get_their_full_names(self):
        from resources.blackbox.geometries.nfsu import nfsu_car_mesh_names

        (_, _, data) = require_file('test/samples/GEOMETRY.BIN')
        names = nfsu_car_mesh_names(data)
        self.assertTrue(all(bin_hash(name) == mesh_id for mesh_id, name in names.items()))
        # stored cut to 27 characters: "MIATA_KIT00_LEFT_SIDE_MIRRO" for levels of detail A and B
        self.assertIn('MIATA_KIT00_LEFT_SIDE_MIRROR_A', names.values())
        self.assertIn('MIATA_KIT00_LEFT_SIDE_MIRROR_B', names.values())
        self.assertIn('MIATA_DECAL_RIGHT_QUARTER_RECT_MEDIUM_A', names.values())

    def test_car_should_export_car_json_without_the_global_files(self):
        from serializers import NfsuBinGeometrySerializer

        (name, block, data) = require_file('test/samples/GEOMETRY.BIN')
        serializer = NfsuBinGeometrySerializer()
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        with tempfile.TemporaryDirectory() as out:
            serializer.serialize(data, out, id=name, block=block)
            with open(os.path.join(out, 'car.json')) as f:
                info = json.load(f)
            with open(os.path.join(out, 'geometry.obj')) as f:
                objects = [line.split()[1] for line in f if line.startswith('o ')]
        self.assertEqual(info['car'], 'SAMPLES')
        # no GLOBALB: no parts, the light materials DEFAULT
        self.assertEqual(info['slots'], [])
        self.assertTrue(objects and all(x in info['objects'] for x in objects))
        self.assertIn('MIATA_KIT00_LEFT_SIDE_MIRROR_B__untextured__DEFAULT', info['objects'])
        self.assertEqual(len(info['markers']), 170)

    def test_car_objects_should_have_only_the_vertices_their_triangles_use(self):
        from serializers import NfsuBinGeometrySerializer

        (name, block, data) = require_file('test/samples/GEOMETRY.BIN')
        serializer = NfsuBinGeometrySerializer()
        serializer.patch_settings(
            {'geometry__save_obj': True, 'geometry__save_blend': False, 'geometry__export_to_gg_web_engine': False}
        )
        with tempfile.TemporaryDirectory() as out:
            serializer.serialize(data, out, id=name, block=block)
            with open(os.path.join(out, 'geometry.obj')) as f:
                lines = f.read().splitlines()
        vertices = sum(1 for line in lines if line.startswith('v '))
        used = {int(corner.split('/')[0]) for line in lines if line.startswith('f ') for corner in line.split()[1:]}
        self.assertEqual(used, set(range(1, vertices + 1)))


class TestNfsuCarEditing(unittest.TestCase):
    def test_vertices_of_the_meshes_asked_for_should_be_edited_in_their_descriptor(self):
        from library.spatial_edit import data_at_path
        from resources.blackbox.geometries.nfsu import nfsu_car_mesh_names

        (_, block, data) = require_file('test/samples/GEOMETRY.BIN')
        self.assertEqual([k['kind'] for k in block.schema['spatial_edit']], ['vertex', 'polygon', 'dummy'])
        names = nfsu_car_mesh_names(data)
        hood = next(
            i
            for i, chunk in enumerate(data['chunks'])
            if chunk['data'].get('chunk_id') == 0x80134010
            and names.get(
                next(x['data'] for x in chunk['data']['sub_chunks'] if x['data'].get('chunk_id') == 0x134011)['mesh_id']
            )
            == 'MIATA_KIT00_HOOD_A'
        )
        handles = block.spatial_handles(data, 'vertex', [hood])
        self.assertTrue(handles and all(h['part'] == 'MIATA_KIT00_HOOD_A' for h in handles))
        self.assertEqual({h['part'] for h in block.spatial_handles(data, 'polygon', [hood])}, {'MIATA_KIT00_HOOD_A'})
        # the wheel is drawn at the car type's wheels: edited in its own mesh's editor
        self.assertFalse(any('_WHEEL_' in h['part'] for h in block.spatial_handles(data, 'vertex')))
        handle = handles[0]
        values = block.spatial_move(data, 'vertex', handle['id'], [1.0, 0.5, 2.0], None)
        position_path = f'{handle["data_path"]}/position'
        self.assertTrue(handle['data_path'].startswith(f'chunks/{hood}/data/'))
        self.assertEqual(values[position_path], {'x': 1.0, 'y': 0.5, 'z': 2.0})
        # the mesh header's bounding box grows to the moved vertex
        box = f'chunks/{hood}/data/sub_chunks/0/data/bounding_box_max/vector/z'
        self.assertGreater(values[box], 2.0)
        self.assertEqual(data_at_path(data, handle['data_path'])['position']['x'], handle['position'][0])


class TestNfsu2CarPartDatabase(unittest.TestCase):
    def test_parts_added_are_counted_and_padded_to_four_bytes(self):
        from io import BytesIO

        from library.context import ReadContext
        from resources.blackbox.nfsu_cars import Nfsu2CarPartDatabase

        def chunk(chunk_id, payload):
            return struct.pack('<II', chunk_id, len(payload)) + payload

        # one attribute, model, car hash and part, the part table padded with 2 zeros
        header = struct.pack('<2I I 4I 8I', 0, 0, 6, 0, 0, 0, 0, 0, 1, 0, 1, 0, 1, 0, 1)
        part = struct.pack('<IBBBBHHH', 0x1234, 1, 0, 0, 0, 0, 0xFFFF, 0)
        raw = chunk(
            0x80034602,
            chunk(0x34603, header)
            + chunk(0x34606, b'')
            + chunk(0x3460C, b'')
            + chunk(0x34605, bytes(8))
            + chunk(0x3460A, bytes(36))
            + chunk(0x3460B, bytes(4))
            + chunk(0x34604, part + bytes(2)),
        )
        block = Nfsu2CarPartDatabase()
        data = block.unpack(ReadContext(BytesIO(raw)), read_bytes_amount=len(raw))
        self.assertEqual(block.pack(data), raw)
        parts = data['sub_chunks'][6]['data']
        parts['parts'].append(dict(parts['parts'][0]))
        output = block.pack(data)
        read = block.unpack(ReadContext(BytesIO(output)), read_bytes_amount=len(output))
        self.assertEqual(read['sub_chunks'][0]['data']['num_parts'], 2)
        self.assertEqual(len(read['sub_chunks'][6]['data']['parts']), 2)
        self.assertEqual(read['sub_chunks'][6]['data']['padding'], b'')
