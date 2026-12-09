import json
import os
import struct
import tempfile
import unittest
from typing import List, Tuple

import numpy as np

from library import require_file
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
            bumper['meshes'][:4],
            [bin_hash(f'SKYLINE_KIT00_FRONT_BUMPER_{x}') for x in 'ABC'] + [0],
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
            slots[bin_hash('350Z_KIT00_HEADLIGHT_LEFT')][:2], ('350Z_KIT00_HEADLIGHT_ON', '350Z_KIT00_HEADLIGHT_OFF')
        )
        self.assertEqual(
            slots[bin_hash('350Z_STYLE01_BRAKELIGHT_GLASS_RIGHT')],
            ('350Z_STYLE01_BRAKELIGHT_GLASS_OFF', '350Z_STYLE01_BRAKELIGHT_GLASS_ON', 'brakelight'),
        )
        self.assertNotIn(bin_hash('350Z_KIT00_BODY_LEFT'), slots)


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
