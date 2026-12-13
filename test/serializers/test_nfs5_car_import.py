import difflib
import json
import math
import os
import shutil
import tempfile
import unittest
from collections import Counter, defaultdict
from io import BytesIO

import numpy as np
from PIL import Image

from config import conversion_config, get_selected_conversion_preset
from library import require_resource, require_resource_as
from library.context import ReadContext
from library.exceptions import SerializationException
from library.loader import clear_file_cache
from library.utils.id import path_to_name, split_id
from resources.eac.archives import ShpiBlock
from resources.eac.geometries.nfs5 import CrpGeometry, crp_stream_indices, crp_transform_point
from serializers import CrpGeometrySerializer
from serializers.common.three_d.obj_reader import read_obj
from serializers.geometries import OBJ_EXPORT_SETTINGS
from serializers.misc.nfs5_car_import import _Parts, part_id
from serializers.misc.nfs5_car_model import nfs5_damage_zones

BODY = 'Body_a30_LOD1_ai0'


def write_fsh(path: str, aliases):
    """An FSH of 8x8 grey 32-bit images"""
    from serializers.bitmaps import ImageSerializer

    block = ShpiBlock()
    data = block.new_data()
    entry_block = block.field_blocks_map['children'].child
    image_choice = block.item_block.get_choice_index_by_class_name('EacImage')
    with tempfile.TemporaryDirectory() as tmp:
        png = os.path.join(tmp, 'image.png')
        Image.new('RGBA', (8, 8), (100, 100, 100, 255)).save(png)
        for alias in aliases:
            entry = entry_block.new_data()
            entry['alias'] = alias
            entry['item'] = {
                'choice_index': image_choice,
                'data': ImageSerializer.new_image_data(png, block.item_block.possible_blocks[image_choice]),
            }
            data['children'].append(entry)
    with open(path, 'wb') as f:
        f.write(block.pack(data))


def objects(obj_path: str) -> list:
    """(name, lines) of the objects of an OBJ, the lines before the first one under None"""
    result = [(None, [])]
    with open(obj_path) as f:
        for line in f.read().split('\n'):
            if line.startswith('o '):
                result.append((line[2:], []))
            result[-1][1].append(line)
    return result


def write_objects(obj_path: str, items: list):
    with open(obj_path, 'w') as f:
        f.write('\n'.join(line for _, lines in items for line in lines))


def triangles(obj_object) -> Counter:
    """The triangles of an OBJ object (an n-gon as a fan, a triangle repeating a position left out) as corner positions
    (5 decimals), whatever corner they start at"""
    result = Counter()
    for face in obj_object.faces:
        corners = [tuple(round(c, 5) for c in v) for v in face.vertices]
        for t in range(1, len(corners) - 1):
            triangle = [corners[0], corners[t], corners[t + 1]]
            if len(set(triangle)) == 3:
                start = min(range(3), key=lambda k: triangle[k:] + triangle[:k])
                result[tuple(triangle[start:] + triangle[:start])] += 1
    return result


def article_values(articles: list) -> list:
    """The articles without the places of their parts' data (`offset`: laid out again when a part's size changes)"""
    return [
        [(p['choice_index'], {k: v for k, v in p['data'].items() if k != 'offset'}) for p in a['parts']]
        for a in articles
    ]


def structure_problems(block, data) -> list:
    """What the game could not read of a CRP car: parts out of id order, counts of the frames, dents, normals and
    zones other than the vertices', index tables past their parts or not of one byte, `n$` rows without a plane per
    triangle, spheres not holding the level's vertices"""
    choice = block.field_blocks_map['parts'].child
    problems = []
    for i, article in enumerate(data['articles']):
        ids = [part_id(choice, p) for p in article['parts']]
        if ids != sorted(ids) or len(set(ids)) != len(ids):
            problems.append(f'{i}: part ids')
        parts = _Parts(article, choice)
        for lod in sorted({p['part_info']['lod'] for p in parts.of('TrianglePart')}):
            vertices = [[v['position'][k] for k in 'xyz'] for v in parts.level('VertexPart', lod)['data']]
            n = len(vertices)
            others = [parts.level('VertexPart', lod, f)['data'] for f in parts.frames(lod)]
            others += [p['data'] for p in [parts.level('VertexPart', lod, 0, 8), parts.level('NormalPart', lod)] if p]
            if any(len(x) != n for x in others):
                problems.append(f'{i}/{lod}: frames, dents or normals')
            zones = parts.zones(lod)
            if zones and any(v >= n for v in zones['data']['vertex_indices']):
                problems.append(f'{i}/{lod}: zones')
            culling, uvs = parts.level('CullingPart', lod), parts.level('UVPart', lod)
            for part in parts.triangles(lod):
                table = part['data']['index_table'] + part['data']['uv_index_table']
                if any(x > 255 for x in table):
                    problems.append(f'{i}/{lod}: index bytes')
                tris = parts.part_triangles(part)
                if any(v >= n for t in tris for v in t):
                    problems.append(f'{i}/{lod}: vertices past the part')
                centre, radius = part['data']['unk_floats'][:3], part['data']['unk_floats'][3]
                if any(math.dist(centre, p) > radius for p in vertices):
                    problems.append(f'{i}/{lod}: sphere')
                rows = parts.rows(part)
                if 'n$' in rows:
                    first = rows['n$']['offset'] // 16
                    if rows['n$']['length_used'] // 16 != len(tris) or first + len(tris) > len(culling['data']):
                        problems.append(f'{i}/{lod}: planes')
                if 'uv' in rows:
                    indices = crp_stream_indices(part['data'], part['num_data'], rows['uv'], 8)
                    if max(indices) >= len(uvs['data']):
                        problems.append(f'{i}/{lod}: texture coordinates past the part')
    return problems


class TestNfs5CarImport(unittest.TestCase):
    """The import of the car sample's export (356b, with its .tpg, the game's packages.ini and a carcmn.fsh of the
    specular textures), edited"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        folder = os.path.join(self.tmp.name, 'GameData', 'CarModel')
        os.makedirs(folder)
        shutil.copy('test/samples/356b.crp', folder)
        shutil.copy('test/samples/nfs5/356b.tpg', folder)
        shutil.copy('test/samples/nfs5/packages.ini', folder)
        write_fsh(os.path.join(folder, 'carcmn.fsh'), ['SPC1', 'SPC2', 'SPC3'])
        self.paths = [os.path.join(folder, name) for name in ('356b.crp', '356b.tpg', 'packages.ini', 'carcmn.fsh')]
        self.id, self.block, self.data = require_resource_as(path_to_name(self.paths[0]), CrpGeometry)
        self.original = self.block.pack(self.data)
        self.serializer = CrpGeometrySerializer()
        self.settings = dict(self.serializer.settings)
        # as the GUI's export: the converter's preset, the OBJ the import reads
        self.serializer.settings.update(
            {**conversion_config(preset=get_selected_conversion_preset()), **OBJ_EXPORT_SETTINGS}
        )
        self.export = os.path.join(self.tmp.name, 'export')
        self.serializer.serialize(self.data, self.export, self.id, self.block)
        self.obj = os.path.join(self.export, 'geometry.obj')
        self.extra = os.path.join(self.export, 'geometry_extra.json')

    def tearDown(self):
        self.serializer.settings.clear()
        self.serializer.settings.update(self.settings)
        for path in self.paths:
            clear_file_cache(path)
        self.tmp.cleanup()

    def run_import(self) -> dict:
        return self.serializer.deserialize([self.export], self.id, self.block)

    def read_back(self, data: dict) -> dict:
        raw = self.block.pack(data)
        return self.block.unpack(ReadContext(BytesIO(raw), read_bytes_amount=len(raw)), read_bytes_amount=len(raw))

    def export_again(self, data: dict) -> str:
        path = os.path.join(self.tmp.name, 'again')
        shutil.rmtree(path, ignore_errors=True)
        self.serializer.serialize(data, path, self.id, self.block)
        return path

    def edit_extra(self, edit):
        with open(self.extra) as f:
            extra = json.load(f)
        edit(extra['nfs5Car'])
        with open(self.extra, 'w') as f:
            json.dump(extra, f)

    def test_unchanged_export_changes_nothing(self):
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')
        self.assertEqual(self.serializer.deserialize_related, {})
        self.assertEqual(self.block.pack(new), self.original)

    def test_3d_editor_rounding_changes_nothing(self):
        # as Blender writes an OBJ: 6 decimals, normals with 4
        lines = []
        with open(self.obj) as f:
            for line in f.read().split('\n'):
                parts = line.split()
                if parts and parts[0] in ('v', 'vt', 'vn'):
                    decimals = 4 if parts[0] == 'vn' else 6
                    line = parts[0] + ' ' + ' '.join(f'{float(x):.{decimals}f}' for x in parts[1:])
                lines.append(line)
        with open(self.obj, 'w') as f:
            f.write('\n'.join(lines))
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')
        self.assertEqual(self.block.pack(new), self.original)

    def test_moved_vertex_changes_its_level_in_place(self):
        items = objects(self.obj)
        name, lines = next(x for x in items if x[0] == f'{BODY}_page_0')
        k = next(i for i, line in enumerate(lines) if line.startswith('v '))
        x, y, z = map(float, lines[k].split()[1:4])
        lines[k] = f'v {x} {y + 0.1} {z}'
        write_objects(self.obj, items)
        new = self.run_import()
        self.assertIn('Body #30 LOD1', self.serializer.deserialize_report)
        self.assertIn('changed in place', self.serializer.deserialize_report)
        self.assertEqual(len(self.block.pack(new)), len(self.original))
        self.assertEqual(structure_problems(self.block, self.read_back(new)), [])
        # the other articles as they were, the vertex where the OBJ has it, its dent kept
        self.assertEqual(new['articles'][:30], self.data['articles'][:30])
        self.assertEqual(new['articles'][31:], self.data['articles'][31:])
        again = {o.name: o for o in read_obj(os.path.join(self.export_again(new), 'geometry.obj'))[0]}
        moved = next(v for f in again[name].faces for v in f.vertices if abs(v[0] - x) < 1e-6 and abs(v[2] - z) < 1e-6)
        self.assertAlmostEqual(moved[1], y + 0.1, 6)
        choice = self.block.field_blocks_map['parts'].child
        old_parts, new_parts = _Parts(self.data['articles'][30], choice), _Parts(new['articles'][30], choice)
        self.assertEqual(old_parts.level('VertexPart', 1, 0, 8), new_parts.level('VertexPart', 1, 0, 8))
        changed = [
            k
            for k, (a, b) in enumerate(
                zip(old_parts.level('VertexPart', 1)['data'], new_parts.level('VertexPart', 1)['data'])
            )
            if a != b
        ]
        self.assertEqual(len(changed), 1)
        # the planes of its triangles follow
        old_planes = old_parts.level('CullingPart', 1)['data']
        new_planes = new_parts.level('CullingPart', 1)['data']
        self.assertTrue(0 < sum(a != b for a, b in zip(old_planes, new_planes)) <= 12)

    def test_changed_faces_make_the_level_again(self):
        # the first face of each object of the body's first frame deleted, the second one made a quad of its corners
        # and the third corner again
        items = objects(self.obj)
        expected = {}
        for name, lines in items:
            if name and name.startswith(BODY) and not name.endswith('_damaged'):
                faces = [i for i, line in enumerate(lines) if line.startswith('f ')]
                corners = lines[faces[1]].split()[1:]
                lines[faces[1]] = 'f ' + ' '.join(corners + corners[2:3])
                del lines[faces[0]]
        write_objects(self.obj, items)
        for o in read_obj(self.obj)[0]:
            if o.name.startswith(BODY) and not o.name.endswith('_damaged'):
                expected[o.name] = o
        new = self.run_import()
        self.assertIn('Body #30 LOD1', self.serializer.deserialize_report)
        self.assertIn('made again', self.serializer.deserialize_report)
        read = self.read_back(new)
        self.assertEqual(structure_problems(self.block, read), [])
        self.assertEqual(article_values(read['articles'][:30]), article_values(self.data['articles'][:30]))
        self.assertEqual(article_values(read['articles'][31:]), article_values(self.data['articles'][31:]))
        again = {o.name: o for o in read_obj(os.path.join(self.export_again(read), 'geometry.obj'))[0]}
        for name, o in expected.items():
            self.assertEqual(triangles(again[name]), triangles(o), name)
        # every vertex of the level as it was in place keeps its dent and zone
        choice = self.block.field_blocks_map['parts'].child
        old_parts, new_parts = _Parts(self.data['articles'][30], choice), _Parts(read['articles'][30], choice)
        old_dents = {
            tuple(v['position'].values()): d['position']
            for v, d in zip(old_parts.level('VertexPart', 1)['data'], old_parts.level('VertexPart', 1, 0, 8)['data'])
        }
        old_zones = {
            tuple(old_parts.level('VertexPart', 1)['data'][v]['position'].values()): z
            for v, z in nfs5_damage_zones(old_parts.zones(1)['data']).items()
        }
        new_zones = nfs5_damage_zones(new_parts.zones(1)['data'])
        for k, (v, d) in enumerate(
            zip(new_parts.level('VertexPart', 1)['data'], new_parts.level('VertexPart', 1, 0, 8)['data'])
        ):
            self.assertEqual(old_dents[tuple(v['position'].values())], d['position'])
            self.assertEqual(old_zones.get(tuple(v['position'].values())), new_zones.get(k))

        # the other levels of the article as they were, their data where the layout puts it
        def placed(parts: list) -> list:
            return [{k: v for k, v in p.items() if k != 'offset'} for p in parts]

        for lod in (2, 3):
            self.assertEqual(placed([old_parts.level('VertexPart', lod)]), placed([new_parts.level('VertexPart', lod)]))
            self.assertEqual(placed(old_parts.triangles(lod)), placed(new_parts.triangles(lod)))

    def test_level_made_again_keeps_the_normals_of_its_animation_frames(self):
        # the cabrio top (article 13) has normals for its animation frames 1..3: a deleted face makes its first level
        # again
        choice = self.block.field_blocks_map['parts'].child
        old_parts = _Parts(self.data['articles'][13], choice)
        frames = [f for f in old_parts.frames(1) if f != 0 and old_parts.level('NormalPart', 1, f) is not None]
        self.assertTrue(frames)
        items = objects(self.obj)
        for name, lines in items:
            if name and name.startswith('Cabrio_a13_LOD1_ai0'):
                del lines[next(i for i, line in enumerate(lines) if line.startswith('f '))]
        write_objects(self.obj, items)
        read = self.read_back(self.run_import())
        self.assertEqual(structure_problems(self.block, read), [])
        new_parts = _Parts(read['articles'][13], choice)
        count = len(new_parts.level('VertexPart', 1)['data'])
        for frame in frames:
            normals = new_parts.level('NormalPart', 1, frame)
            self.assertIsNotNone(normals, frame)
            self.assertEqual(len(normals['data']), count)

    def test_level_made_again_with_a_new_pivot_matches_its_vertices_where_they_were(self):
        # Steer1 #74 LOD1: a face less and its pivot moved in one import; the meshes stay where they are
        steer = 'Steer1_a74_LOD1_ai0'
        items = objects(self.obj)
        for name, lines in items:
            if name and name.startswith(steer) and not name.endswith('_damaged'):
                del lines[next(i for i, line in enumerate(lines) if line.startswith('f '))]
        write_objects(self.obj, items)
        self.edit_extra(
            lambda car: next(a for a in car['articles'] if a['index'] == 74)['transforms']['1'].__setitem__(
                12, next(a for a in car['articles'] if a['index'] == 74)['transforms']['1'][12] + 0.25
            )
        )
        read = self.read_back(self.run_import())
        self.assertIn('Steer1 #74 LOD1', self.serializer.deserialize_report)
        choice = self.block.field_blocks_map['parts'].child
        old, new = _Parts(self.data['articles'][74], choice), _Parts(read['articles'][74], choice)

        def vertices(parts: _Parts) -> np.ndarray:
            matrix = parts.matrix(1)
            return np.array(
                [
                    crp_transform_point(matrix, list(v['position'].values()))
                    for v in parts.level('VertexPart', 1)['data']
                ]
            )

        def dents(parts: _Parts) -> list:
            return [tuple(d['position'].values()) for d in parts.level('VertexPart', 1, 0, 8)['data']]

        old_world, new_world = vertices(old), vertices(new)
        self.assertNotEqual(old.matrix(1), new.matrix(1))
        old_dents, new_dents = dents(old), dents(new)
        old_zones, new_zones = nfs5_damage_zones(old.zones(1)['data']), nfs5_damage_zones(new.zones(1)['data'])
        mismatched = []
        for v, p in enumerate(new_world):
            n = int(np.argmin(np.sum((old_world - p) ** 2, axis=1)))
            self.assertLess(float(np.sum((old_world[n] - p) ** 2)), 1e-6)
            if new_dents[v] != old_dents[n] or new_zones.get(v) != old_zones.get(n):
                mismatched.append(v)
        self.assertEqual(mismatched, [])

    def test_level_made_again_without_normals_has_one_normal_a_place(self):
        # a tube of 17 x 17 vertices without `vn` added to the body's first frame: its last triangles take vertices
        # numbered more than 256 before theirs, copied into their triangle part's window
        n = 17
        lines = [f'o {BODY}_page_0.001']
        tube = set()
        for i in range(n):
            for j in range(n):
                angle = 2 * math.pi * i / n
                x, y, z = round(0.3 * math.cos(angle), 4), round(1 + 0.3 * math.sin(angle), 4), round(j / (n - 1), 4)
                lines.append(f'v {x:.4f} {y:.4f} {z:.4f}')
                lines.append(f'vt {i / n:.4f} {z:.4f}')
                # in CRP axes (x, z, y)
                tube.add((x, z, y))
        for i in range(n):
            for j in range(n - 1):
                a, b = i * n + j - n * n, (i + 1) % n * n + j - n * n
                lines.append(f'f {a}/{a} {b}/{b} {b + 1}/{b + 1}')
                lines.append(f'f {a}/{a} {b + 1}/{b + 1} {a + 1}/{a + 1}')
        with open(self.obj, 'a') as f:
            f.write('\n' + '\n'.join(lines) + '\n')
        read = self.read_back(self.run_import())
        self.assertIn('Body #30 LOD1', self.serializer.deserialize_report)
        parts = _Parts(read['articles'][30], self.block.field_blocks_map['parts'].child)
        normals = defaultdict(set)
        positions = [tuple(round(x, 4) for x in v['position'].values()) for v in parts.level('VertexPart', 1)['data']]
        for position, normal in zip(positions, parts.level('NormalPart', 1)['data']):
            if position in tube:
                normals[position].add(tuple(round(x, 4) for x in normal['normal'].values()))
        self.assertEqual(len(normals), n * n)
        self.assertGreater(sum(p in tube for p in positions), n * n)
        self.assertEqual([p for p, found in normals.items() if len(found) > 1], [])

    def test_parts_made_again_have_the_level_in_their_info_byte(self):
        # material 43 is drawn on the body's level 3 only: level 1's new triangle part copies level 3's
        def edit(extra):
            materials = extra['nfs5Materials'][f'{BODY}_page_4_alpha']
            materials[:] = [None if m is None else 43 for m in materials]

        with open(self.extra) as f:
            extra = json.load(f)
        edit(extra)
        with open(self.extra, 'w') as f:
            json.dump(extra, f)
        read = self.read_back(self.run_import())
        self.assertIn('Body #30 LOD1', self.serializer.deserialize_report)
        choice = self.block.field_blocks_map['parts'].child
        info = {
            (p['data']['part_info']['lod'], p['data']['data'].get('material_index'), p['data']['unk0'] & 0x78)
            for p in read['articles'][30]['parts']
            if 'part_info' in p['data']
            and choice.possible_blocks[p['choice_index']].__class__.__name__ == 'TrianglePart'
        }
        self.assertIn((1, 43, 1 << 3), info)
        self.assertEqual({(lod, bits) for lod, _, bits in info if bits != lod << 3}, set())

    def test_data_at_4_kb_boundaries_stays_there(self):
        def aligned(data) -> set:
            """(article, part) of the article parts whose data starts at a 4 KB boundary"""
            return {
                (i, j)
                for i, article in enumerate(data['articles'])
                for j, part in enumerate(article['parts'])
                if (16 * (1 + i + article['local_offset'] + j) + part['data']['offset']) % 4096 == 0
            }

        def fewer_parts():
            """The body's level made again of fewer triangles"""
            items = objects(self.obj)
            for name, lines in items:
                if name and name.startswith(BODY) and not name.endswith('_damaged'):
                    for f in [i for i, line in enumerate(lines) if line.startswith('f ')][:60][::-1]:
                        del lines[f]
            write_objects(self.obj, items)

        def more_parts():
            """Glares added"""

            def edit(car):
                glares = next(a for a in car['articles'] if a.get('glares'))['glares']
                glares.extend({**glares[0], 'type': k + 1} for k in range(3))

            self.edit_extra(edit)

        old = aligned(self.data)
        self.assertGreater(len(old), 10)
        for edit in (fewer_parts, more_parts):
            with self.subTest(edit.__name__):
                self.serializer.serialize(self.data, self.export, self.id, self.block)
                edit()
                read = self.read_back(self.run_import())
                self.assertNotEqual(len(read['parts']), len(self.data['parts']))
                values, old_values = article_values(read['articles']), article_values(self.data['articles'])
                changed = {i for i, (a, b) in enumerate(zip(values, old_values)) if a != b}
                self.assertLess(len(changed), 3)
                self.assertEqual({x for x in old if x[0] not in changed} - aligned(read), set())

    def test_textures(self):
        assets = os.path.join(self.export, 'assets')
        # an image of the CRP's FSH part 0, a region of page 2 (an image of FSH part 1), a specular texture
        image_path = os.path.join(assets, '0', 'ext1.png')
        with Image.open(image_path) as image:
            texels = np.array(image.convert('RGBA'))
        texels[0:4, 0:4] = [255, 0, 0, 255]
        Image.fromarray(texels).save(image_path)
        page_path = os.path.join(assets, 'page_2.png')
        with Image.open(page_path) as image:
            texels = np.array(image.convert('RGBA'))
        texels[10:20, 10:20] = [0, 255, 0, 255]
        Image.fromarray(texels).save(page_path)
        specular_path = os.path.join(assets, 'specular', 'SPC1.png')
        Image.new('RGBA', (8, 8), (0, 0, 255, 255)).save(specular_path)
        # a file of no image: not imported
        Image.new('RGBA', (8, 8)).save(os.path.join(assets, '0', 'new.png'))
        new = self.run_import()
        report = self.serializer.deserialize_report
        self.assertIn('FSH part 0: ext1', report)
        self.assertIn('FSH part 1:', report)
        self.assertIn('carcmn.fsh: SPC1', report)
        self.assertIn('0/new.png', report)
        self.assertEqual(list(self.serializer.deserialize_related), [path_to_name(self.paths[3])])
        again = os.path.join(self.export_again(new), 'assets')
        with Image.open(os.path.join(again, '0', 'ext1.png')) as image:
            self.assertEqual(image.convert('RGBA').getpixel((1, 1)), (255, 0, 0, 255))
        with Image.open(os.path.join(again, 'page_2.png')) as image:
            self.assertTrue((np.array(image.convert('RGBA'))[10:20, 10:20] == [0, 255, 0, 255]).all())
        specular = self.serializer.deserialize_related[path_to_name(self.paths[3])]
        spc1 = next(c for c in specular['children'] if c['alias'] == 'SPC1')
        self.assertNotEqual(spc1, next(c for c in specular['children'] if c['alias'] == 'SPC2'))

    def test_page_saved_without_alpha_keeps_the_paint_bands(self):
        page_path = os.path.join(self.export, 'assets', 'page_0.png')
        with Image.open(page_path) as image:
            original = np.array(image.convert('RGBA'))
        self.assertTrue(((original[..., 3] != 255) & (original[..., 3] != 0)).any())
        texels = original.copy()
        texels[10:20, 10:20, :3] = [0, 255, 0]
        for mode, saved in (('RGB', texels[..., :3]), ('RGBA', np.dstack([texels[..., :3], np.full((256, 256), 255)]))):
            with self.subTest(mode):
                Image.fromarray(saved.astype(np.uint8), mode).save(page_path)
                new = self.run_import()
                with Image.open(os.path.join(self.export_again(new), 'assets', 'page_0.png')) as image:
                    again = np.array(image.convert('RGBA'))
                self.assertTrue((again[10:20, 10:20, :3] == [0, 255, 0]).all())
                self.assertEqual(int(np.count_nonzero(again[..., 3] != original[..., 3])), 0)

    def test_image_saved_without_alpha_keeps_the_paint_bands(self):
        image_path = os.path.join(self.export, 'assets', '0', 'fro .png')
        with Image.open(image_path) as image:
            original = np.array(image.convert('RGBA'))
        texels = original.copy()
        texels[0:4, 0:4, :3] = [255, 0, 0]
        Image.fromarray(texels[..., :3], 'RGB').save(image_path)
        new = self.run_import()
        with Image.open(os.path.join(self.export_again(new), 'assets', '0', 'fro .png')) as image:
            again = np.array(image.convert('RGBA'))
        self.assertTrue((again[0:4, 0:4, :3] == [255, 0, 0]).all())
        self.assertEqual(int(np.count_nonzero(again[..., 3] != original[..., 3])), 0)

    def test_model_values(self):
        def edit(car):
            car['articles'][0]['slot'] = 44
            glares = next(a for a in car['articles'] if a.get('glares'))
            glares['glares'][0]['position'][1] += 0.05
            glares['glares'].append({**glares['glares'][0], 'type': 3})
            car['materials'][1]['page'] = 2
            car['materials'][1]['specular']['param'] = 0.75
            door = next(a for a in car['articles'] if a['pivot'] == 6)
            door['transforms']['1'][12] += 0.1
            self.door = door['index']
            self.glares = glares['index']

        self.edit_extra(edit)
        before = {o.name: o for o in read_obj(self.obj)[0]}
        new = self.run_import()
        self.assertEqual(structure_problems(self.block, self.read_back(new)), [])
        again = self.export_again(new)
        with open(os.path.join(again, 'geometry_extra.json')) as f:
            car = json.load(f)['nfs5Car']
        self.assertEqual(car['articles'][0]['slot'], 44)
        glares = car['articles'][self.glares]['glares']
        self.assertEqual(len(glares), 2)
        self.assertEqual(glares[1]['type'], 3)
        self.assertEqual(car['materials'][1]['page'], 2)
        self.assertEqual(car['materials'][1]['specular']['param'], 0.75)
        # the pivot moved, the door's meshes stay where they were
        after = {o.name: o for o in read_obj(os.path.join(again, 'geometry.obj'))[0]}
        door = [name for name in before if f'_a{self.door}_LOD1_' in name]
        self.assertTrue(door)
        for name in door:
            self.assertEqual(triangles(before[name]), triangles(after[name]))

    def test_transforms_of_a_level_without_meshes(self):
        # the glare articles' levels have an `rt` and no triangles
        def edit(car):
            glare = next(a for a in car['articles'] if a['name'].strip() == 'GlareWheelF')
            glare['transforms']['1'][12] += 0.25
            self.glare = glare['index']
            self.moved = glare['transforms']['1']

        self.edit_extra(edit)
        new = self.run_import()
        self.assertIn(f'#{self.glare} (transforms)', self.serializer.deserialize_report)
        with open(os.path.join(self.export_again(new), 'geometry_extra.json')) as f:
            glare = json.load(f)['nfs5Car']['articles'][self.glare]
        self.assertAlmostEqual(glare['transforms']['1'][12], self.moved[12], places=5)

    def test_glares_added_to_an_article(self):
        def edit(car):
            glares = next(a for a in car['articles'] if a.get('glares'))
            for k in range(3):
                glares['glares'].append({**glares['glares'][0], 'type': k + 1})
            self.glares = glares['index']
            self.count = len(glares['glares'])

        self.edit_extra(edit)
        new = self.run_import()
        self.assertEqual(structure_problems(self.block, self.read_back(new)), [])
        again = self.export_again(new)
        with open(os.path.join(again, 'geometry_extra.json')) as f:
            glares = json.load(f)['nfs5Car']['articles'][self.glares]['glares']
        self.assertEqual(len(glares), self.count)
        self.assertEqual([g['type'] for g in glares[-3:]], [1, 2, 3])

    def test_a_layer_parameter_changes_that_layer_only(self):
        # every CarExtEnv material of the sample binds one value to its specular and sky map layers
        with open(self.extra) as f:
            materials = json.load(f)['nfs5Car']['materials']
        material = next(
            m
            for m in materials
            if m['specular'] and m['skyMap'] and m['specular']['param'] == m['skyMap']['param'] != 0
        )

        def edit(car):
            car['materials'][material['index']]['specular']['param'] = material['specular']['param'] + 0.25

        self.edit_extra(edit)
        new = self.run_import()
        again = self.export_again(new)
        with open(os.path.join(again, 'geometry_extra.json')) as f:
            after = json.load(f)['nfs5Car']['materials'][material['index']]
        self.assertEqual(after['specular']['param'], material['specular']['param'] + 0.25)
        self.assertEqual(after['skyMap'], material['skyMap'])

    def test_settings_of_other_files(self):
        def edit(car):
            car['header']['driverCamPos'][1] += 0.02
            car['header']['hoodExtent'] = 0.2
            car['styles'][1]['slots'].append([12, 2])
            car['pages'][4]['format'] = 4444
            car['packages'][1][7] = 2

        self.edit_extra(edit)
        new = self.run_import()
        self.assertEqual(self.block.pack(new), self.original)
        related = self.serializer.deserialize_related
        tpg_id, packages_id = path_to_name(self.paths[1]), path_to_name(self.paths[2])
        self.assertEqual(set(related), {tpg_id, packages_id})

        def changed_lines(id):
            """(lines added, lines removed) of the file's text"""
            (_, block, current), _ = require_resource(id)
            old = block.pack(current).decode('latin-1').splitlines()
            new_lines = block.pack(related[id]).decode('latin-1').splitlines()
            diff = list(difflib.unified_diff(old, new_lines, lineterm='', n=0))[2:]
            return sorted(x[1:] for x in diff if x.startswith('+')), sorted(x[1:] for x in diff if x.startswith('-'))

        added, removed = changed_lines(tpg_id)
        self.assertEqual(removed, ['bpp=32', 'count=13', 'drivercampos=-0.281251,0.367433,-0.297547'])
        self.assertEqual(
            added,
            [
                'bpp=4444',
                'count=14',
                'drivercampos=-0.281251,0.387433,-0.297547',
                'geometry14=12',
                'hoodextent=0.2',
                'type14=2',
            ],
        )
        self.assertEqual(changed_lines(packages_id), (['band7=2'], []))

    def exported_car(self) -> dict:
        with open(os.path.join(self.export_again(self.data), 'geometry_extra.json')) as f:
            return json.load(f)['nfs5Car']

    def test_other_files_are_read_with_their_unsaved_changes(self):
        self.edit_extra(lambda car: (car['header'].update(hoodExtent=0.2), car['packages'][1].__setitem__(7, 2)))
        self.run_import()
        # the GUI applies the import's changes of the .tpg and packages.ini to their trees, unsaved
        for id, new in self.serializer.deserialize_related.items():
            (_, _, current), _ = require_resource(id)
            current.clear()
            current.update(new)
        car = self.exported_car()
        self.assertEqual(car['header']['hoodExtent'], 0.2)
        self.assertEqual(car['packages'][1][7], 2)
        self.run_import()
        self.assertEqual(self.serializer.deserialize_related, {})
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')

    def test_tpg_and_packages_read_as_porsche_exe_reads_them(self):
        """Names are case-sensitive, the first key of a name wins, a packages.ini without a count has one package"""
        with open(self.paths[1], 'rb') as f:
            tpg = f.read()
        tpg = tpg.replace(
            b'\r\n[damagezones]', b'HoodExtent=0.5\r\ntrunkextent=-0.2\r\ntrunkextent=-0.4\r\n\r\n[damagezones]', 1
        )
        with open(self.paths[1], 'wb') as f:
            f.write(tpg)
        with open(self.paths[2], 'wb') as f:
            f.write(b'[header]\r\n\r\n[package1]\r\nband1=2\r\n')
        for path in self.paths[1:3]:
            clear_file_cache(path)
        car = self.exported_car()
        self.assertEqual(car['header']['hoodExtent'], 0.15)
        self.assertEqual(car['header']['trunkExtent'], -0.2)
        self.assertEqual(car['packages'], [[0, 2] + [0] * 12 + [3, 3, 0, 0]])

    def test_object_of_no_level_is_an_error(self):
        with open(self.obj, 'a') as f:
            f.write('\no Spoiler\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf -3 -2 -1\n')
        with self.assertRaises(SerializationException):
            self.run_import()

    def test_import_is_one_change_undone_whole(self):
        from types import SimpleNamespace
        from unittest import mock

        from api.endpoints.resource_api import ResourceAPI
        from api.endpoints.serialization_api import SerializationAPI
        from library.changes_service import ChangeExecutor, ChangesService

        items = objects(self.obj)
        lines = next(lines for name, lines in items if name == f'{BODY}_page_0')
        del lines[next(i for i, line in enumerate(lines) if line.startswith('f '))]
        write_objects(self.obj, items)
        self.edit_extra(lambda car: car['header'].update(hoodExtent=0.3))
        original_ws = ChangesService.ws_instance
        ChangesService.ws_instance = mock.Mock()
        ChangesService.clear()
        try:
            api = SerializationAPI(SimpleNamespace(resource_api=ResourceAPI(api=None), static_path=self.tmp.name))
            result = api.deserialize_resource(self.id, [self.export])
            self.assertIn('made again', result['report'])
            self.assertNotEqual(self.block.pack(self.data), self.original)
            [bundle] = ChangesService.changes
            ids = {split_id(c['id'])[0] for c in bundle['changes']}
            self.assertEqual(ids, {path_to_name(self.paths[0]), path_to_name(self.paths[1])})
            ChangeExecutor.revert_change(bundle)
            self.assertEqual(self.block.pack(self.data), self.original)
        finally:
            ChangesService.clear()
            ChangesService.ws_instance = original_ws


class TestNfs5TrackImport(unittest.TestCase):
    def test_track_is_not_imported(self):
        id, block, data = require_resource_as(path_to_name('test/samples/nfs5_track/skidpad.crp'), CrpGeometry)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SerializationException):
                CrpGeometrySerializer().deserialize([tmp], id, block)
