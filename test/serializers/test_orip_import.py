import os
import shutil
import tempfile
import unittest
from collections import Counter

from PIL import Image

from library import require_file, require_resource
from library.exceptions import DataIntegrityException
from serializers import OripGeometrySerializer
from serializers.geometries import ORIP_DRAWN_PARTITIONS, orip_polygon_partitions

ORIP_ID = '{}__children/{}/item/data'


def canonical_polygons(data: dict) -> Counter:
    """Polygons as the game draws them, whatever their order and the order of the vertices and tables: type, texture
    coordinates, winding (a flipped polygon is its reverse), material, labels and partition"""
    vertices = data['vertices']['data']
    partitions = orip_polygon_partitions(data)
    result = Counter()
    for pi, polygon in enumerate(data['polygons']):
        n = polygon['polygon_type'] & 7
        mapping = polygon['mapping']
        positions = [tuple(vertices[data['vmap'][polygon['offset_3d'] + k]].values()) for k in range(n)]
        if mapping['use_uv']:
            uvs = [tuple(data['vertex_uvs'][data['vmap'][polygon['offset_2d'] + k]].values()) for k in range(n)]
            cycle = list(zip(positions, uvs))
            if mapping['flip_normal']:
                cycle = cycle[::-1]

            def rotated(c):
                return min(tuple(c[j:] + c[:j]) for j in range(len(c)))

            geometry = min(rotated(cycle), rotated(cycle[::-1])) if mapping['two_sided'] else rotated(cycle)
        else:
            # without UVs the texture corners follow the vertex order
            geometry = (tuple(positions), mapping['two_sided'] or mapping['flip_normal'])
        material = data['materials'][polygon['material_index']]
        labels = tuple(sorted(x['name'] for x in data['labels'] if x['index'] == pi))
        result[
            (
                polygon['polygon_type'],
                mapping['two_sided'],
                geometry,
                material['name'],
                material['file_name'],
                material['color'],
                labels,
                partitions[pi],
            )
        ] += 1
    return result


def drawn_polygons(data: dict) -> tuple:
    """What the game's painters read, in order: each polygon's corners and texture coordinates in their order, type,
    flags and material, and the lists of the drawn partitions (the game draws polygons of equal depth in list order).
    `flip_normal` of a two-sided polygon is left out: the game culls no side of it"""
    vertices = data['vertices']['data']
    polygons = []
    for polygon in data['polygons']:
        n = polygon['polygon_type'] & 7
        mapping = polygon['mapping']
        material = data['materials'][polygon['material_index']]
        polygons.append(
            (
                polygon['polygon_type'],
                tuple(tuple(vertices[data['vmap'][polygon['offset_3d'] + k]].values()) for k in range(n)),
                tuple(tuple(data['vertex_uvs'][data['vmap'][polygon['offset_2d'] + k]].values()) for k in range(n))
                if mapping['use_uv']
                else None,
                mapping['two_sided'],
                mapping['flip_normal'] and not mapping['two_sided'],
                material['file_name'],
                material['color'],
            )
        )
    lists = {
        p['name']: [data['vmap'][p['polygons_start'] + k] for k in range(p['num_polygons'])]
        for p in data['partitions']
        if p['name'].lower() in ORIP_DRAWN_PARTITIONS
    }
    return polygons, lists


def named_points(data: dict) -> list:
    vertices = data['vertices']['data']
    return sorted((x['name'], tuple(vertices[x['index']].values())) for x in data['fx_polys'])


def morph_deltas(data: dict) -> dict:
    vertices = data['vertices']['data']
    return {
        m['name']: sorted(
            (
                tuple(vertices[data['vmap'][m['vmap_offset'] + i]].values()),
                tuple(vertices[m['first_delta'] + i].values()),
            )
            for i in range(m['num_vertices'])
        )
        for m in data['morphs']
    }


def export_and_import(file_path: str, index: int):
    """(ORIP data, ORIP imported from its own export, import report)"""
    file_id, _, _ = require_file(file_path)
    orip_id = ORIP_ID.format(file_id, index)
    (_, block, data), _ = require_resource(orip_id)
    serializer = OripGeometrySerializer()
    serializer.patch_settings(serializer.ui_serialization()['reversible_settings_patch'])
    with tempfile.TemporaryDirectory() as tmp:
        serializer.serialize(data, tmp + '/', orip_id, block)
        imported = serializer.deserialize([tmp], orip_id, block)
    return data, imported, serializer.deserialize_report


def import_obj(obj: str, mtl: str = '', files: dict = None, index: int = 0, with_serializer=False):
    """ORIP imported from the OBJ text over ORIP `index` of TSUPRA.CFM, with the report (and the serializer)"""
    file_id, _, _ = require_file('test/samples/TSUPRA.CFM')
    orip_id = ORIP_ID.format(file_id, index)
    (_, block, _), _ = require_resource(orip_id)
    serializer = OripGeometrySerializer()
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, 'model.obj'), 'w') as f:
            f.write(('mtllib model.mtl\n' if mtl else '') + obj)
        if mtl:
            with open(os.path.join(tmp, 'model.mtl'), 'w') as f:
                f.write(mtl)
        for name, image in (files or {}).items():
            image.save(os.path.join(tmp, name))
        imported = serializer.deserialize([tmp], orip_id, block)
    if with_serializer:
        return imported, serializer.deserialize_report, serializer
    return imported, serializer.deserialize_report


def quad(v0, v1, v2, v3, with_uvs=True):
    """OBJ lines of a quad face, in ORIP axes (x, y up, z forward), written in OBJ axes (y and z swapped) as the
    export does"""
    lines = [f'v {x} {z} {y}' for x, y, z in (v0, v1, v2, v3)]
    if with_uvs:
        lines += ['vt 0.25 0.75', 'vt 0.5 0.75', 'vt 0.5 0.5', 'vt 0.25 0.5']
        lines.append('f -4/-4 -3/-3 -2/-2 -1/-1')
    else:
        lines.append('f -4 -3 -2 -1')
    return '\n'.join(lines) + '\n'


def wheel(label, x, z):
    return f'o lbl__{label}\n' + quad((x, 0.7, z + 0.35), (x, 0.7, z - 0.35), (x, 0, z - 0.35), (x, 0, z + 0.35), False)


class TestOripImportRoundTrip(unittest.TestCase):
    def test_car_model_export_imports_back(self):
        for index in (0, 2):
            with self.subTest(index=index):
                data, imported, report = export_and_import('test/samples/TSUPRA.CFM', index)
                self.assertEqual(canonical_polygons(imported), canonical_polygons(data))
                self.assertEqual(drawn_polygons(imported), drawn_polygons(data))
                self.assertEqual(named_points(imported), named_points(data))
                self.assertEqual(morph_deltas(imported), morph_deltas(data))
                self.assertEqual(len(imported['vertex_uvs']), len(data['vertex_uvs']))
                self.assertEqual([p['name'] for p in imported['partitions']], [p['name'] for p in data['partitions']])
                self.assertNotIn('textures not in the FSH', report)
                # the textures of the export are the ones of the SHPI: it stays as it is
                self.assertNotIn('Textures', report)

    def test_export_lists_every_file_it_writes(self):
        file_id, _, _ = require_file('test/samples/TSUPRA.CFM')
        orip_id = ORIP_ID.format(file_id, 0)
        (_, block, data), _ = require_resource(orip_id)
        serializer = OripGeometrySerializer()
        serializer.patch_settings(serializer.ui_serialization()['reversible_settings_patch'])
        with tempfile.TemporaryDirectory() as tmp:
            files = serializer.serialize(data, tmp + '/', orip_id, block)
            written = {os.path.join(d, f) for d, _, names in os.walk(tmp) for f in names}
        # the textures of the SHPI and its car_colors.json in "assets/" too
        self.assertEqual({os.path.normpath(x) for x in files}, {os.path.normpath(x) for x in written})

    def test_lookup_only_materials_are_kept(self):
        data, imported, _ = export_and_import('test/samples/TSUPRA.CFM', 0)
        names = {m['name'].rstrip(b'\0') for m in imported['materials']}
        self.assertTrue({b'tire1', b'tire2', b'tire3', b'tire4', b'pal', b'frntires', b'rertires'} <= names)

    def test_imported_model_is_saved_and_read_back(self):
        file_id, block, data = require_file('test/samples/TSUPRA.CFM', lazy=False)
        _, imported, _ = export_and_import('test/samples/TSUPRA.CFM', 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'TSUPRA.CFM')
            children = list(data['children'])
            children[0] = {**children[0], 'item': {**children[0]['item'], 'data': imported}}
            with open(path, 'wb') as f:
                f.write(block.pack({**data, 'children': children}, name='TSUPRA.CFM'))
            _, _, read = require_file(path, lazy=False)
            self.assertEqual(canonical_polygons(read['children'][0]['item']['data']), canonical_polygons(imported))
            self.assertEqual(read['children'][1], data['children'][1])

    def test_track_prop_vertices_are_32_4(self):
        # a FAM holds props with the vertex format of every ORIP but a CFM's: the file name decides
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'PROPS.FAM')
            shutil.copy('test/samples/TSUPRA.CFM', path)
            data, imported, _ = export_and_import(path, 2)
            self.assertEqual(imported['vertices']['choice_index'], 1)
            self.assertEqual(canonical_polygons(imported), canonical_polygons(data))
            self.assertTrue(all((v['x'] * 16).is_integer() for v in imported['vertices']['data']))


class TestOripImportFromEditor(unittest.TestCase):
    WHEELS = (
        wheel('lt_frnt', -0.9, 1.3)
        + wheel('rt_frnt', 0.9, 1.3)
        + wheel('lt_rear', -0.9, -1.3)
        + wheel('rt_rear', 0.9, -1.3)
        + 'o circ\nusemtl circ\n'
        + quad((-0.6, 0.7, 1.65), (-0.6, 0.7, 0.95), (-0.6, 0, 0.95), (-0.6, 0, 1.65), False)
        + quad((0.6, 0.7, 1.65), (0.6, 0.7, 0.95), (0.6, 0, 0.95), (0.6, 0, 1.65), False)
    )
    BODY = 'o body\nusemtl topv\n' + quad((-0.8, 1, 2), (0.8, 1, 2), (0.8, 1, -2), (-0.8, 1, -2))
    MTL = 'newmtl topv\nmap_Kd assets/topv.png\n\nnewmtl circ\nmap_Kd assets/circ.png\n'

    def test_quads_labels_and_partitions(self):
        data, report = import_obj(self.WHEELS + self.BODY, self.MTL)
        self.assertEqual(len(data['polygons']), 7)
        self.assertTrue(all(p['polygon_type'] & 7 == 4 for p in data['polygons']))
        self.assertEqual(sorted(x['name'] for x in data['labels']), ['lt_frnt', 'lt_rear', 'rt_frnt', 'rt_rear'])
        partitions = {p['name']: p['num_polygons'] for p in data['partitions']}
        # wheel quads outside, the body (unknown mesh name) on the surface, circ like the current circ quads
        self.assertEqual(partitions, {'NON-SORT': 0, 'inside': 2, 'surface': 1, 'outside': 4})
        wheel_material = data['materials'][data['polygons'][0]['material_index']]
        self.assertEqual(wheel_material['name'].rstrip(b'\0'), b'frntires')
        self.assertEqual(data['polygons'][0]['polygon_type'], 0x8C)
        self.assertNotIn('textures not in the FSH', report)

    def test_texture_coordinates_in_texels_of_the_fsh_bitmap(self):
        data, _ = import_obj(self.BODY, self.MTL)
        body = data['polygons'][0]
        self.assertTrue(body['mapping']['use_uv'])
        uvs = [data['vertex_uvs'][data['vmap'][body['offset_2d'] + k]] for k in range(4)]
        file_id, _, _ = require_file('test/samples/TSUPRA.CFM')
        (_, _, topv), _ = require_resource(f'{file_id}__children/1/item/data')
        size = next(c['item']['data'] for c in topv['children'] if c['alias'] == 'topv')
        width, height = size['width'], size['height']
        self.assertEqual(uvs[0], {'u': round(width / 4), 'v': round(height / 4)})
        self.assertEqual(uvs[2], {'u': round(width / 2), 'v': round(height / 2)})

    def test_triangle_pairs_are_quads_only_in_a_triangulated_obj(self):
        corners = [(-0.8, 1, 2), (0.8, 1, 2), (0.8, 1, -2), (-0.8, 1, -2)]
        pair = 'o topv\nusemtl topv\n' + ''.join(f'v {x} {z} {y}\n' for x, y, z in corners)
        pair += 'vt 0.25 0.75\nvt 0.5 0.75\nvt 0.5 0.5\nvt 0.25 0.5\nf -4/-4 -3/-3 -2/-2\nf -4/-4 -2/-2 -1/-1\n'
        data, _ = import_obj(pair, self.MTL)
        self.assertEqual([p['polygon_type'] & 7 for p in data['polygons']], [4])
        # with a quad face in the OBJ (as the export writes them), triangles are triangles of the model
        data, _ = import_obj(pair + self.BODY.replace('o body', 'o body2'), self.MTL)
        self.assertEqual(sorted(p['polygon_type'] & 7 for p in data['polygons']), [3, 3, 4])

    def test_exported_flat_colour_material(self):
        # the export's name of a polygon the game fills with one colour: no texture, no textured bit
        obj = 'o flat_00ff00\nusemtl flat_00ff00\n' + quad((-0.8, 1, 2), (0.8, 1, 2), (0.8, 1, -2), (-0.8, 1, -2))
        data, report = import_obj(obj, 'newmtl flat_00ff00\nKd 0.000000 1.000000 0.000000\n')
        polygon = data['polygons'][0]
        self.assertEqual(polygon['polygon_type'], 0x04)
        material = data['materials'][polygon['material_index']]
        self.assertEqual((material['file_name'], material['color']), ('', 0x00FF00))
        self.assertNotIn('textures not in the FSH', report)

    def test_colour_key_from_the_material_name(self):
        obj = (
            'o topv__opaque\nusemtl topv__opaque\n'
            + quad((-0.8, 1, 2), (0.8, 1, 2), (0.8, 1, -2), (-0.8, 1, -2))
            + 'o topv__cutout\nusemtl topv__cutout\n'
            + quad((-0.8, 1.5, 2), (0.8, 1.5, 2), (0.8, 1.5, -2), (-0.8, 1.5, -2))
        )
        mtl = 'newmtl topv__opaque\nmap_Kd assets/topv.png\n\nnewmtl topv__cutout\nmap_Kd assets/topv.png\n'
        data, _ = import_obj(obj, mtl)
        self.assertEqual([p['polygon_type'] for p in data['polygons']], [0x84, 0x8C])
        self.assertEqual({data['materials'][p['material_index']]['file_name'] for p in data['polygons']}, {'topv'})

    def test_wheel_points_follow_the_wheels(self):
        data, _ = import_obj(self.WHEELS + self.BODY, self.MTL)
        points = dict(named_points(data))
        self.assertEqual(points['FL0'], (-0.8984375, 0.0, 1.6484375))
        self.assertEqual(points['FL1'], (-0.8984375, 0.0, 0.953125))
        self.assertEqual(points['RR1'], (0.8984375, 0.0, -1.6484375))
        # not on the geometry: stays where it is in the current model, as a vertex of its own
        (_, _, current), _ = require_resource(ORIP_ID.format(require_file('test/samples/TSUPRA.CFM')[0], 0))
        self.assertEqual(points['smok'], dict(named_points(current))['smok'])

    def test_wheel_morphs_are_made_for_moved_wheels(self):
        data, report = import_obj(self.WHEELS + self.BODY, self.MTL)
        self.assertIn('morph left_tur made again', report)
        morphs = morph_deltas(data)
        self.assertEqual(len(morphs['left_tur']), 8)
        self.assertEqual(len(morphs['right_tu']), 8)
        # the front edge of the left wheel quad goes left (-x) when the wheel turns left
        front = [d for v, d in morphs['left_tur'] if v[0] < -0.8 and v[2] > 1.5]
        self.assertTrue(front and all(d[0] < 0 for d in front))
        self.assertTrue(all(d[1] == 0 for _, deltas in morphs.items() for _, d in deltas))

    def test_flat_colour_material(self):
        data, _ = import_obj(
            'usemtl red\n' + quad((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)), 'newmtl red\nKd 1 0 0\n'
        )
        polygon = data['polygons'][0]
        self.assertEqual(polygon['polygon_type'], 0x04)
        self.assertEqual(data['materials'][polygon['material_index']]['color'], 0xFF0000)

    def test_new_texture_takes_the_size_of_its_image(self):
        image = Image.new('RGBA', (8, 4), (255, 0, 0, 0))
        data, report, serializer = import_obj(
            'usemtl new_one\n' + quad((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)),
            'newmtl new_one\nmap_Kd door.png\n',
            {'door.png': image},
            with_serializer=True,
        )
        polygon = data['polygons'][0]
        self.assertEqual(data['materials'][polygon['material_index']]['file_name'], 'door')
        # transparent texels: colour-keyed
        self.assertEqual(polygon['polygon_type'], 0x8C)
        self.assertEqual(data['vertex_uvs'][data['vmap'][polygon['offset_2d']]], {'u': 2, 'v': 1})
        # the texture goes to the SHPI of the model (a CFM's is made again with it)
        self.assertIn('Textures: door.png imported', report)
        self.assertNotIn('textures not in the FSH', report)
        [shpi] = serializer.deserialize_related.values()
        door = next(c['item']['data'] for c in shpi['children'] if c['alias'] == 'door')
        self.assertEqual((door['width'], door['height']), (8, 4))
        self.assertTrue({'topv', 'circ', 'tyr1', '!PAL', '!xxx'} <= {c['alias'] for c in shpi['children']})

    def test_triangles_of_a_quad_and_two_sided_faces(self):
        obj = (
            'usemtl topv\n'
            'v 0 0 0\nv 1 0 0\nv 1 0 1\nv 0 0 1\nvt 0 0\nvt 0.5 0\nvt 0.5 0.5\nvt 0 0.5\n'
            'f 1/1 2/2 3/3\nf 1/1 3/3 4/4\nf 1/1 3/3 2/2\nf 1/1 4/4 3/3\n'
        )
        data, _ = import_obj(obj, self.MTL)
        self.assertEqual(len(data['polygons']), 1)
        self.assertEqual(data['polygons'][0]['polygon_type'] & 7, 4)
        self.assertTrue(data['polygons'][0]['mapping']['two_sided'])

    def test_bigger_faces_are_split_into_triangles(self):
        obj = 'v 0 0 0\nv 1 0 0\nv 2 0 1\nv 1 0 2\nv 0 0 1\nf 1 2 3 4 5\n'
        data, _ = import_obj(obj)
        self.assertEqual([p['polygon_type'] & 7 for p in data['polygons']], [3, 3, 3])

    def test_materials_must_be_named_after_bitmaps(self):
        with self.assertRaises(DataIntegrityException):
            import_obj(
                'usemtl Material.001\n' + quad((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)), 'newmtl Material.001\n'
            )


class TestOripImportWithTextures(unittest.TestCase):
    """OBJ import in the GUI: the model and its textures change in one undoable change"""

    def setUp(self):
        from types import SimpleNamespace
        from unittest import mock

        from api.endpoints.resource_api import ResourceAPI
        from api.endpoints.serialization_api import SerializationAPI
        from library.changes_service import ChangesService

        self.temp_dir = tempfile.TemporaryDirectory()
        self.changes = ChangesService
        self.original_ws_instance = ChangesService.ws_instance
        ChangesService.ws_instance = mock.Mock()
        ChangesService.clear()
        self.api = SerializationAPI(SimpleNamespace(resource_api=ResourceAPI(api=None), static_path=self.temp_dir.name))

    def tearDown(self):
        self.changes.clear()
        self.changes.ws_instance = self.original_ws_instance
        self.temp_dir.cleanup()

    def test_bigger_texture_scales_the_texture_coordinates(self):
        path = os.path.join(self.temp_dir.name, 'TSUPRA.CFM')
        shutil.copy('test/samples/TSUPRA.CFM', path)
        file_id, block, data = require_file(path, lazy=False)
        orip_id = ORIP_ID.format(file_id, 0)
        (_, orip_block, orip), _ = require_resource(orip_id)
        topv_size = next(
            c['item']['data'] for c in data['children'][1]['item']['data']['children'] if c['alias'] == 'topv'
        )
        width, height = topv_size['width'], topv_size['height']
        before = canonical_polygons(orip)

        export = os.path.join(self.temp_dir.name, 'export')
        serializer = OripGeometrySerializer()
        serializer.patch_settings(serializer.ui_serialization()['reversible_settings_patch'])
        serializer.serialize(orip, export + '/', orip_id, orip_block)
        texture = os.path.join(export, 'assets', 'topv.png')
        with Image.open(texture) as image:
            image.resize((width * 2, height * 2), Image.Resampling.NEAREST).save(texture)
        result = self.api.deserialize_resource(orip_id, [export])

        self.assertIn('Textures: topv.png imported', result['report'])
        topv = next(c['item']['data'] for c in data['children'][1]['item']['data']['children'] if c['alias'] == 'topv')
        self.assertEqual((topv['width'], topv['height']), (width * 2, height * 2))
        # the same model, with texel coordinates twice as big on topv
        doubled = Counter()
        for key, count in before.items():
            if key[4] == 'topv' and not isinstance(key[2][1], bool):
                key = (*key[:2], tuple((p, (uv[0] * 2, uv[1] * 2)) for p, uv in key[2]), *key[3:])
            doubled[key] += count
        new_orip = data['children'][0]['item']['data']
        self.assertEqual(canonical_polygons(new_orip), doubled)
        self.assertEqual(len([c for c in self.changes.changes if c.get('op') == 'bundle']), 1)
        # the file saves and reads back
        packed = block.pack(data, name='TSUPRA.CFM')
        with open(path, 'wb') as f:
            f.write(packed)
        from library.loader import clear_file_cache

        clear_file_cache(path)
        _, _, read = require_file(path, lazy=False)
        self.assertEqual(canonical_polygons(read['children'][0]['item']['data']), doubled)
