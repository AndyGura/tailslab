import json
import math
import os
import shutil
import struct
import tempfile
import unittest
from collections import Counter, defaultdict
from io import BytesIO
from typing import List

import numpy as np
from PIL import Image

from library import require_resource, require_resource_as
from library.context import ReadContext
from library.lazy import tree_edit
from library.loader import clear_file_cache
from library.utils.id import path_to_name
from resources.blackbox.chunks import find_chunk, walk_chunks
from resources.blackbox.geometries.nfsu import NfsuBinGeometry, nfsu_car_markers, nfsu_car_mesh_names
from serializers import NfsuBinGeometrySerializer
from serializers.common.three_d.obj_reader import read_obj
from serializers.geometries import OBJ_EXPORT_SETTINGS
from serializers.misc.nfsu_car_import import editor_faces, object_keys

HOOD = 'MIATA_KIT00_HOOD_A'
# a texture of the test's TEXTURES.BIN (the 240SX's of test/samples/NFSU_CAR_TEXTURES.BIN)
TEXTURE = '240SX_STYLE02_HEADLIGHT'
# a mesh of the NFSU2 car sample and a texture of its test TEXTURES.BIN (test/samples/NFSU2_CAR_TEXTURES.BIN)
NFSU2_BODY = '4DR_SEDAN02_BODY_A'
NFSU2_TEXTURE = '240SX_BADGING'
# a mesh of the NFSMW car sample (two materials, seam smoothing records) and its textures
NFSMW_BODY = 'TRAFCAMPER_KIT00_BODY_A'
NFSMW_TEXTURES = ('TRAFCAMPER_MISC', 'TRAFCAMPER_BADGING')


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


def triangles(obj_objects) -> Counter:
    """The triangles of OBJ objects (n-gons as fans) as corner positions (5 decimals), whatever corner they start at"""
    result = Counter()
    for o in obj_objects:
        for face in o.faces:
            corners = [tuple(round(c, 5) for c in v) for v in face.vertices]
            for t in range(1, len(corners) - 1):
                triangle = [corners[0], corners[t], corners[t + 1]]
                start = min(range(3), key=lambda k: triangle[k:] + triangle[:k])
                result[tuple(triangle[start:] + triangle[:start])] += 1
    return result


def mesh_chunk(data: dict, name: str) -> int:
    names = nfsu_car_mesh_names(data)
    return next(
        i
        for i, chunk in enumerate(data['chunks'])
        if chunk['data'].get('chunk_id') == 0x80134010
        and names.get(find_chunk(chunk['data']['sub_chunks'], 0x00134011)['mesh_id']) == name
    )


def nfsmw_mesh_problems(container: list) -> list:
    """What NFSMW could not draw of a mesh's data of one vertex buffer: mesh info counts other than its chunks', the
    materials' runs not filling the buffer one after another, a material's faces outside its run, a first index other
    than the earlier materials' indices, a name chunk missing or more"""
    info = find_chunk(container, 0x00134900)
    materials = find_chunk(container, 0x00134B02)['materials']
    faces = find_chunk(container, 0x00134B03)['faces']
    buffers = [x['data']['vertices']['data'] for x in container if x['data'].get('chunk_id') == 0x00134B01]
    names = [x for x in container if x['data'].get('chunk_id') == 0x00134C02]
    problems = []
    if (info['materials_amount'], info['vertex_buffers_amount'], info['indices_amount']) != (
        len(materials),
        len(buffers),
        3 * len(faces),
    ):
        problems.append('mesh info counts')
    if len(names) != len(materials):
        problems.append('material names')
    if sum(m['vertex_amount'] for m in materials) != sum(len(b) for b in buffers):
        problems.append('material runs')
    run = first = 0
    for material in materials:
        if (
            struct.unpack_from('<I', material['unk2'])[0] != first
            or material['indices_amount'] != 3 * material['faces_amount']
        ):
            problems.append('material ranges')
        for face in faces[first // 3 : first // 3 + material['faces_amount']]:
            if any(not run <= i < run + material['vertex_amount'] for i in face):
                problems.append('faces outside their material')
                break
        run += material['vertex_amount']
        first += material['indices_amount']
    return problems


def layout_problems(raw: bytes) -> list:
    """What the game could not load of a car GEOMETRY.BIN: mesh descriptors not 0x80-aligned, vertices not
    0x80-aligned, mesh locations other than the descriptors' places (NFSU's records and NFSU2's / NFSMW's stream
    entries), faces past the vertices, seam records past them, a location of the collision hulls after the pack other
    than theirs, NFSMW's mesh data (`nfsmw_mesh_problems`)"""
    block = NfsuBinGeometry()
    data = block.unpack(ReadContext(BytesIO(raw), read_bytes_amount=len(raw)), read_bytes_amount=len(raw))
    problems = []
    pack_end = 8 + int.from_bytes(raw[4:8], 'little')
    headers = walk_chunks(BytesIO(raw), 8, pack_end)
    # the places of the descriptors of each mesh id, in order: a car can hold a mesh twice, its n-th location the n-th
    places = defaultdict(list)
    for header, chunk in zip(headers, data['chunks']):
        if header.id != 0x80134010:
            continue
        if (header.offset - 8) % 0x80:
            problems.append(f'descriptor at {header.offset - 8:#x}')
        sub_chunks = chunk['data']['sub_chunks']
        places[find_chunk(sub_chunks, 0x00134011)['mesh_id']].append((header.offset - 8, header.length + 8))
        container = find_chunk(sub_chunks, 0x80134100)['sub_chunks']
        vertices = find_chunk(container, 0x00134B01)
        # NFSMW: a mesh without materials has no vertex buffer
        count = len(vertices['vertices']['data']) if vertices else 0
        info = find_chunk(container, 0x00134900)
        if 'vertex_buffers_amount' in info:
            problems.extend(nfsmw_mesh_problems(container))
        elif info['vertex_amount'] != count:
            problems.append('vertex amount')
        if any(i >= count for face in find_chunk(container, 0x00134B03)['faces'] for i in face):
            problems.append('faces past the vertices')
        for item in sub_chunks:
            if item['data'].get('index') == 0x19:
                payload = item['data']['payload']
                if any(struct.unpack_from('<I', payload, k + 8)[0] >= count for k in range(0, len(payload), 12)):
                    problems.append('seam records past the vertices')
    # the vertices' payloads start 0x80-aligned in the file
    for offset in range(0, len(raw) - 8, 4):
        if raw[offset : offset + 4] == b'\x01\x4b\x13\x00':
            start = offset + 8
            while raw[start] == 0x11:
                start += 1
            if start % 0x80:
                problems.append(f'vertices at {start:#x}')
    info = find_chunk(data['chunks'], 0x80134001)
    for location in find_chunk(info['sub_chunks'], 0x00134004)['locations']:
        mesh_id = location.get('mesh_id', location.get('name_hash'))
        size = location.get('compressed_size', location['size'])
        place = places[mesh_id].pop(0) if places[mesh_id] else None
        if place != (location['offset'], location['size']) or size != location['size']:
            problems.append(f'location of {mesh_id:#x}')
    file_info = find_chunk(info['sub_chunks'], 0x00134002)
    hulls = next(
        ((h.offset - 8, h.length + 8) for h in walk_chunks(BytesIO(raw), pack_end, len(raw)) if h.id == 0x80034020),
        None,
    )
    if file_info['unk_5'] and (file_info['unk_4'], file_info['unk_5']) != hulls:
        problems.append('location of the collision hulls')
    return problems


def car_folder(root: str) -> List[str]:
    """The car sample (MIATA) in `root`/Cars/MIATA with a TEXTURES.BIN of two 240SX textures: its files' paths"""
    folder = os.path.join(root, 'Cars', 'MIATA')
    os.makedirs(folder)
    shutil.copy('test/samples/GEOMETRY.BIN', folder)
    shutil.copy('test/samples/NFSU_CAR_TEXTURES.BIN', os.path.join(folder, 'TEXTURES.BIN'))
    return [os.path.join(folder, name) for name in ('GEOMETRY.BIN', 'TEXTURES.BIN')]


def nfsu2_car_folder(root: str) -> List[str]:
    """The NFSU2 car sample (the traffic car 4DR_SEDAN02: its textures are in CARS/TEXTURES.BIN, not here) in
    `root`/CARS/4DR_SEDAN02 with a TEXTURES.BIN of two NFSU2 240SX textures: its files' paths"""
    folder = os.path.join(root, 'CARS', '4DR_SEDAN02')
    os.makedirs(folder)
    shutil.copy('test/samples/NFSU2_4DR_SEDAN02_GEOMETRY.BIN', os.path.join(folder, 'GEOMETRY.BIN'))
    shutil.copy('test/samples/NFSU2_CAR_TEXTURES.BIN', os.path.join(folder, 'TEXTURES.BIN'))
    return [os.path.join(folder, name) for name in ('GEOMETRY.BIN', 'TEXTURES.BIN')]


def nfsmw_car_folder(root: str) -> List[str]:
    """The NFSMW car sample (the traffic car TRAFCAMPER) with its TEXTURES.BIN in `root`/CARS/TRAFCAMPER: its files'
    paths"""
    folder = os.path.join(root, 'CARS', 'TRAFCAMPER')
    os.makedirs(folder)
    shutil.copy('test/samples/NFSMW_TRAFCAMPER_GEOMETRY.BIN', os.path.join(folder, 'GEOMETRY.BIN'))
    shutil.copy('test/samples/NFSMW_TRAFCAMPER_TEXTURES.BIN', os.path.join(folder, 'TEXTURES.BIN'))
    return [os.path.join(folder, name) for name in ('GEOMETRY.BIN', 'TEXTURES.BIN')]


def seam_records(data: dict, chunk: int) -> Counter:
    """The seam smoothing records 0x00134019 of a mesh descriptor as (position hash, bit mask, the position of their
    vertex)"""
    sub_chunks = data['chunks'][chunk]['data']['sub_chunks']
    container = find_chunk(sub_chunks, 0x80134100)['sub_chunks']
    vertices = find_chunk(container, 0x00134B01)['vertices']['data']
    payload = next(x['data']['payload'] for x in sub_chunks if x['data'].get('index') == 0x19)
    result = Counter()
    for offset in range(0, len(payload), 12):
        name_hash, mask, vertex = struct.unpack_from('<III', payload, offset)
        position = vertices[vertex]['position']
        result[name_hash, mask, position['x'], position['y'], position['z']] += 1
    return result


class CarImportCase(unittest.TestCase):
    """The import of a car sample's export (`folder`: the sample's files in a folder of the game's layout), edited: the
    export made once, each test edits a copy of it"""

    folder = staticmethod(car_folder)

    @classmethod
    def setUpClass(cls):
        cls.exported = tempfile.TemporaryDirectory()
        paths = cls.folder(cls.exported.name)
        id, block, data = require_resource_as(path_to_name(paths[0]), NfsuBinGeometry)
        serializer = NfsuBinGeometrySerializer()
        settings = dict(serializer.settings)
        serializer.settings.update(OBJ_EXPORT_SETTINGS)
        serializer.serialize(data, os.path.join(cls.exported.name, 'export'), id, block)
        serializer.settings.clear()
        serializer.settings.update(settings)
        for path in paths:
            clear_file_cache(path)

    @classmethod
    def tearDownClass(cls):
        cls.exported.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.paths = self.folder(self.tmp.name)
        self.id, self.block, self.data = require_resource_as(path_to_name(self.paths[0]), NfsuBinGeometry)
        self.original = self.block.pack(self.data)
        self.serializer = NfsuBinGeometrySerializer()
        self.settings = dict(self.serializer.settings)
        self.serializer.settings.update(OBJ_EXPORT_SETTINGS)
        self.export = os.path.join(self.tmp.name, 'export')
        shutil.copytree(os.path.join(self.exported.name, 'export'), self.export)
        self.obj = os.path.join(self.export, 'geometry.obj')

    def tearDown(self):
        self.serializer.settings.clear()
        self.serializer.settings.update(self.settings)
        for path in self.paths:
            clear_file_cache(path)
        self.tmp.cleanup()

    def run_import(self) -> dict:
        return self.serializer.deserialize([self.export], self.id, self.block)

    def apply(self, new: dict):
        """The import's data and other files' data put in place of the loaded ones, as the GUI does"""
        with tree_edit():
            for id, data in [(self.id, new), *self.serializer.deserialize_related.items()]:
                (_, _, resource), _ = require_resource(id)
                resource.clear()
                resource.update(data)

    def export_again(self) -> str:
        path = os.path.join(self.tmp.name, 'again')
        shutil.rmtree(path, ignore_errors=True)
        self.serializer.serialize(self.data, path, self.id, self.block)
        return path

    def blender_round_trip(self):
        """The OBJ as Blender's OBJ import and export write it again: 6 decimals, normals with 4, a face on the vertex
        set of an earlier face of its object dropped (the back of a double-sided face)"""
        items = objects(self.obj)
        for name, lines in items[1:]:
            seen = set()
            kept = []
            for line in lines:
                parts = line.split()
                if parts and parts[0] in ('v', 'vt', 'vn'):
                    decimals = 4 if parts[0] == 'vn' else 6
                    line = parts[0] + ' ' + ' '.join(f'{float(x):.{decimals}f}' for x in parts[1:])
                elif parts and parts[0] == 'f':
                    key = tuple(sorted(int(x.split('/')[0]) for x in parts[1:]))
                    if key in seen:
                        continue
                    seen.add(key)
                kept.append(line)
            lines[:] = kept
        write_objects(self.obj, items)


class TestNfsuCarImport(CarImportCase):
    """The import of the NFSU car sample's export, edited"""

    def test_unchanged_export_changes_nothing(self):
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')
        self.assertEqual(self.serializer.deserialize_related, {})
        self.assertEqual(self.block.pack(new), self.original)

    def test_3d_editor_rounding_changes_nothing(self):
        # as Blender writes an OBJ: 6 decimals, normals with 4, objects of a repeated name with ".001"
        lines = []
        with open(self.obj) as f:
            for line in f.read().split('\n'):
                parts = line.split()
                if parts and parts[0] in ('v', 'vt', 'vn'):
                    decimals = 4 if parts[0] == 'vn' else 6
                    line = parts[0] + ' ' + ' '.join(f'{float(x):.{decimals}f}' for x in parts[1:])
                elif parts and parts[0] == 'o' and parts[1].startswith(HOOD):
                    line += '.001'
                lines.append(line)
        with open(self.obj, 'w') as f:
            f.write('\n'.join(lines))
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')
        self.assertEqual(self.block.pack(new), self.original)

    def test_blender_round_trip_changes_nothing(self):
        self.blender_round_trip()
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')
        self.assertEqual(self.block.pack(new), self.original)

    def test_faces_blender_drops_are_put_back_in_a_mesh_made_again(self):
        # the rear bumper's back of a double-sided face, dropped by Blender, and a face deleted in it
        mesh = 'MIATA_KIT13_REAR_BUMPER_A'
        self.blender_round_trip()
        items = objects(self.obj)
        lines = next(lines for name, lines in items if name == f'{mesh}__untextured__CARSKIN')
        del lines[next(i for i, line in enumerate(lines) if line.startswith('f '))]
        write_objects(self.obj, items)
        new = self.run_import()
        self.assertTrue(self.serializer.deserialize_report.startswith(f'{mesh}: made again'))
        self.assertEqual(layout_problems(self.block.pack(new)), [])
        chunk = mesh_chunk(self.data, mesh)
        faces = [
            find_chunk(find_chunk(x['chunks'][chunk]['data']['sub_chunks'], 0x80134100)['sub_chunks'], 0x00134B03)[
                'faces'
            ]
            for x in (self.data, new)
        ]
        # one face less: the double-sided face keeps its back
        self.assertEqual(len(faces[1]), len(faces[0]) - 1)

    def test_moved_vertex_changes_its_mesh_in_place(self):
        items = objects(self.obj)
        name, lines = next(x for x in items if x[0] and x[0].startswith(f'{HOOD}__'))
        k = next(i for i, line in enumerate(lines) if line.startswith('v '))
        x, y, z, *color = lines[k].split()[1:]
        lines[k] = f'v {x} {y} {float(z) + 0.5} ' + ' '.join(color)
        write_objects(self.obj, items)
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, f'{HOOD}: 1 vertices changed in place')
        raw = self.block.pack(new)
        self.assertEqual(len(raw), len(self.original))
        chunk = mesh_chunk(self.data, HOOD)
        self.assertEqual(
            [i for i, (a, b) in enumerate(zip(new['chunks'], self.data['chunks'])) if a != b],
            [chunk],
        )
        # the mesh header's box grows with the vertex
        old_header = find_chunk(self.data['chunks'][chunk]['data']['sub_chunks'], 0x00134011)
        new_header = find_chunk(new['chunks'][chunk]['data']['sub_chunks'], 0x00134011)
        top = max(old_header['bounding_box_max']['vector']['z'], float(z) + 0.5 + 0.01)
        self.assertAlmostEqual(new_header['bounding_box_max']['vector']['z'], top, 5)
        self.apply(new)
        again = {o.name: o for o in read_obj(os.path.join(self.export_again(), 'geometry.obj'))[0]}
        moved = again[name].faces
        self.assertTrue(any(abs(v[2] - float(z) - 0.5) < 1e-6 for f in moved for v in f.vertices))

    def test_changed_faces_make_the_mesh_again(self):
        # the first face of each object of the hood deleted, the second one made a quad of its corners and a corner
        # of the third one
        items = objects(self.obj)
        for name, lines in items:
            if name and name.startswith(f'{HOOD}__'):
                faces = [i for i, line in enumerate(lines) if line.startswith('f ')]
                corners = lines[faces[1]].split()[1:]
                lines[faces[1]] = 'f ' + ' '.join(corners + lines[faces[2]].split()[1:2])
                del lines[faces[0]]
        write_objects(self.obj, items)
        expected = triangles(o for o in read_obj(self.obj)[0] if o.name.startswith(f'{HOOD}__'))
        new = self.run_import()
        self.assertIn(f'{HOOD}: made again', self.serializer.deserialize_report)
        raw = self.block.pack(new)
        self.assertEqual(layout_problems(raw), [])
        self.apply(new)
        again = read_obj(os.path.join(self.export_again(), 'geometry.obj'))[0]
        self.assertEqual(triangles(o for o in again if o.name.startswith(f'{HOOD}__')), expected)
        # the other meshes as they were
        before = triangles(o for o in read_obj(os.path.join(self.export, 'geometry.obj'))[0] if HOOD not in o.name)
        self.assertEqual(triangles(o for o in again if HOOD not in o.name), before)

    def test_faces_of_another_texture_and_new_objects_take_their_materials(self):
        items = objects(self.obj)
        hood = next(lines for name, lines in items if name == f'{HOOD}__untextured__CARSKIN')
        k = next(i for i, line in enumerate(hood) if line.startswith('f '))
        hood[k:k] = [f'usemtl {TEXTURE}']
        # the faces of the hood's second object as an object of a new name: CARSKIN, no environment map
        name, lines = next(x for x in items if x[0] == f'{HOOD}__untextured__DEFAULT__none')
        lines[0] = f'o {HOOD}__untextured__CARSKIN__none'
        write_objects(self.obj, items)
        new = self.run_import()
        self.assertIn(f'{HOOD}: made again', self.serializer.deserialize_report)
        self.assertNotIn('Not imported', self.serializer.deserialize_report)
        self.assertEqual(layout_problems(self.block.pack(new)), [])
        self.apply(new)
        again = os.path.join(self.export_again(), 'geometry.obj')
        counts = {o.name: len(o.faces) for o in read_obj(again)[0] if o.name.startswith(f'{HOOD}__')}
        self.assertEqual(
            counts,
            {
                f'{HOOD}__{TEXTURE}__CARSKIN': 182,
                f'{HOOD}__untextured__CARSKIN__none': 18,
            },
        )
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, 'again', 'assets', f'{TEXTURE}.png')))

    def test_edited_texture_goes_into_its_pack(self):
        # the hood drawn with a texture of the car's TEXTURES.BIN, its image then painted half red
        items = objects(self.obj)
        hood = next(lines for name, lines in items if name == f'{HOOD}__untextured__CARSKIN')
        hood.insert(next(i for i, line in enumerate(hood) if line.startswith('f ')), f'usemtl {TEXTURE}')
        write_objects(self.obj, items)
        self.apply(self.run_import())
        self.export = self.export_again()
        png = os.path.join(self.export, 'assets', f'{TEXTURE}.png')
        pixels = np.array(Image.open(png).convert('RGBA'))
        pixels[: pixels.shape[0] // 2, :, :] = [255, 0, 0, 255]
        Image.fromarray(pixels).save(png)
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report.split('. ')[0], f'1 textures changed ({TEXTURE})')
        self.assertEqual(list(self.serializer.deserialize_related), [f'{path_to_name(self.paths[1])}__chunks/0/data'])
        self.apply(new)
        again = np.array(Image.open(os.path.join(self.export_again(), 'assets', f'{TEXTURE}.png')).convert('RGBA'))
        top = again[: again.shape[0] // 2].reshape(-1, 4).mean(axis=0)
        self.assertGreater(top[0], 200)
        self.assertLess(top[1], 60)

    def test_markers_of_car_json_are_imported(self):
        path = os.path.join(self.export, 'car.json')
        with open(path) as f:
            info = json.load(f)
        info['markers'][3]['matrix'][12] += 0.25
        with open(path, 'w') as f:
            json.dump(info, f)
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, '1 markers changed')
        markers = nfsu_car_markers(new)
        self.assertAlmostEqual(markers[3][2]['matrix'][12], info['markers'][3]['matrix'][12], 6)
        self.assertEqual([m for _, _, m in markers[:3]], [m for _, _, m in nfsu_car_markers(self.data)[:3]])
        self.assertEqual(len(self.block.pack(new)), len(self.original))

    def test_object_of_no_mesh_is_reported(self):
        items = objects(self.obj)
        items[1][1][0] = 'o SOMETHING_ELSE'
        write_objects(self.obj, items)
        self.run_import()
        self.assertIn('Not imported: objects of no mesh (SOMETHING_ELSE)', self.serializer.deserialize_report)


class TestNfsu2CarImport(CarImportCase):
    """The import of the NFSU2 car sample's export, edited: NFSU2's mesh headers (the volume of their box and the
    triangles per unit of it), mesh locations (stream entries) and texture packs"""

    folder = staticmethod(nfsu2_car_folder)

    def header(self, data: dict) -> dict:
        """The mesh header of `NFSU2_BODY` in the data"""
        chunk = mesh_chunk(self.data, NFSU2_BODY)
        return find_chunk(data['chunks'][chunk]['data']['sub_chunks'], 0x00134011)

    def assert_volume_and_density(self, header: dict):
        """The header's volume and density as the game's files have them: the volume of its box, its triangles / it"""
        low, high = header['bounding_box_min']['vector'], header['bounding_box_max']['vector']
        volume = math.prod(high[c] - low[c] for c in 'xyz')
        self.assertAlmostEqual(header['nfsu2_volume_density'][0], volume, delta=volume * 1e-6)
        self.assertAlmostEqual(header['nfsu2_volume_density'][1], header['unk7'] / volume, delta=1e-6 * header['unk7'])

    def body_object(self, items: list) -> list:
        """The lines of the body's object of its main material"""
        return next(lines for name, lines in items if name == f'{NFSU2_BODY}__untextured__DEFAULT')

    def test_unchanged_export_changes_nothing(self):
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')
        self.assertEqual(self.serializer.deserialize_related, {})
        self.assertEqual(self.block.pack(new), self.original)

    def test_blender_round_trip_changes_nothing(self):
        self.blender_round_trip()
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')
        self.assertEqual(self.block.pack(new), self.original)

    def test_moved_vertex_changes_its_mesh_in_place(self):
        self.assert_volume_and_density(self.header(self.data))
        items = objects(self.obj)
        lines = self.body_object(items)
        k = next(i for i, line in enumerate(lines) if line.startswith('v '))
        x, y, z, *color = lines[k].split()[1:]
        # above the car's roof
        lines[k] = f'v {x} {y} {float(z) + 2} ' + ' '.join(color)
        write_objects(self.obj, items)
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, f'{NFSU2_BODY}: 1 vertices changed in place')
        self.assertEqual(len(self.block.pack(new)), len(self.original))
        chunk = mesh_chunk(self.data, NFSU2_BODY)
        self.assertEqual([i for i, (a, b) in enumerate(zip(new['chunks'], self.data['chunks'])) if a != b], [chunk])
        header = self.header(new)
        self.assertAlmostEqual(header['bounding_box_max']['vector']['z'], float(z) + 2 + 0.01, 5)
        self.assertGreater(header['nfsu2_volume_density'][0], self.header(self.data)['nfsu2_volume_density'][0])
        self.assert_volume_and_density(header)

    def test_changed_faces_make_the_mesh_again(self):
        # the first face of each object of the body deleted, the second one made a quad of its corners and a corner
        # of the third one
        items = objects(self.obj)
        for name, lines in items:
            if name and name.startswith(f'{NFSU2_BODY}__'):
                faces = [i for i, line in enumerate(lines) if line.startswith('f ')]
                corners = lines[faces[1]].split()[1:]
                lines[faces[1]] = 'f ' + ' '.join(corners + lines[faces[2]].split()[1:2])
                del lines[faces[0]]
        write_objects(self.obj, items)
        expected = triangles(o for o in read_obj(self.obj)[0] if o.name.startswith(f'{NFSU2_BODY}__'))
        new = self.run_import()
        self.assertTrue(self.serializer.deserialize_report.startswith(f'{NFSU2_BODY}: made again'))
        raw = self.block.pack(new)
        self.assertEqual(layout_problems(raw), [])
        self.assert_volume_and_density(self.header(new))
        self.apply(new)
        self.export = self.export_again()
        again = read_obj(os.path.join(self.export, 'geometry.obj'))[0]
        self.assertEqual(triangles(o for o in again if o.name.startswith(f'{NFSU2_BODY}__')), expected)
        # the edited car's export changes nothing
        self.assertEqual(self.block.pack(self.run_import()), raw)
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')

    def test_new_object_of_another_texture_moves_the_collision_hulls(self):
        # the body's faces drawn again with a texture of the car's TEXTURES.BIN, as an object of a new name: the pack
        # grows past its padding, the collision hulls after it move
        items = objects(self.obj)
        faces = [line for line in self.body_object(items) if line.startswith('f ')]
        name = f'{NFSU2_BODY}__{NFSU2_TEXTURE}__DEFAULT'
        items.append((name, [f'o {name}', f'usemtl {NFSU2_TEXTURE}', *faces]))
        write_objects(self.obj, items)
        new = self.run_import()
        self.assertTrue(self.serializer.deserialize_report.startswith(f'{NFSU2_BODY}: made again'))
        self.assertNotIn('Not imported', self.serializer.deserialize_report)
        raw = self.block.pack(new)
        self.assertGreater(len(raw), len(self.original))
        self.assertEqual(layout_problems(raw), [])
        self.apply(new)
        self.export = self.export_again()
        counts = {o.name: len(o.faces) for o in read_obj(os.path.join(self.export, 'geometry.obj'))[0]}
        self.assertEqual(counts[name], len(faces))
        self.assertTrue(os.path.isfile(os.path.join(self.export, 'assets', f'{NFSU2_TEXTURE}.png')))
        self.assertEqual(self.block.pack(self.run_import()), raw)
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')

    def test_edited_texture_goes_into_its_pack(self):
        # the body drawn with a texture of the car's TEXTURES.BIN, its image then painted half red
        items = objects(self.obj)
        lines = self.body_object(items)
        lines.insert(next(i for i, line in enumerate(lines) if line.startswith('f ')), f'usemtl {NFSU2_TEXTURE}')
        write_objects(self.obj, items)
        self.apply(self.run_import())
        self.export = self.export_again()
        png = os.path.join(self.export, 'assets', f'{NFSU2_TEXTURE}.png')
        pixels = np.array(Image.open(png).convert('RGBA'))
        pixels[: pixels.shape[0] // 2, :, :] = [255, 0, 0, 255]
        Image.fromarray(pixels).save(png)
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report.split('. ')[0], f'1 textures changed ({NFSU2_TEXTURE})')
        self.assertEqual(list(self.serializer.deserialize_related), [f'{path_to_name(self.paths[1])}__chunks/0/data'])
        self.apply(new)
        again = np.array(
            Image.open(os.path.join(self.export_again(), 'assets', f'{NFSU2_TEXTURE}.png')).convert('RGBA')
        )
        top = again[: again.shape[0] // 2].reshape(-1, 4).mean(axis=0)
        self.assertGreater(top[0], 200)
        self.assertLess(top[1], 60)

    def test_markers_of_car_json_are_imported(self):
        path = os.path.join(self.export, 'car.json')
        with open(path) as f:
            info = json.load(f)
        info['markers'][3]['matrix'][12] += 0.25
        with open(path, 'w') as f:
            json.dump(info, f)
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, '1 markers changed')
        markers = nfsu_car_markers(new)
        self.assertAlmostEqual(markers[3][2]['matrix'][12], info['markers'][3]['matrix'][12], 6)
        self.assertEqual(len(self.block.pack(new)), len(self.original))


class TestNfsmwCarImport(CarImportCase):
    """The import of the NFSMW car sample's export, edited: NFSMW's mesh data (one vertex buffer, a run of records per
    material, the materials' ranges, texture slots and names), mesh headers (volume and density) and texture packs"""

    folder = staticmethod(nfsmw_car_folder)

    def descriptor(self, data: dict) -> list:
        """The sub-chunks of `NFSMW_BODY`'s descriptor in the data"""
        return data['chunks'][mesh_chunk(self.data, NFSMW_BODY)]['data']['sub_chunks']

    def materials(self, data: dict) -> list:
        return find_chunk(find_chunk(self.descriptor(data), 0x80134100)['sub_chunks'], 0x00134B02)['materials']

    def material_names(self, data: dict) -> List[str]:
        container = find_chunk(self.descriptor(data), 0x80134100)['sub_chunks']
        return [x['data']['name'] for x in container if x['data'].get('chunk_id') == 0x00134C02]

    def assert_volume_and_density(self, header: dict):
        """The header's volume and density as the game's files have them: the volume of its box, its triangles / it"""
        low, high = header['bounding_box_min']['vector'], header['bounding_box_max']['vector']
        volume = math.prod(high[c] - low[c] for c in 'xyz')
        triangles = header['faces_amount']
        self.assertAlmostEqual(header['volume_density'][0], volume, delta=volume * 1e-6)
        self.assertAlmostEqual(header['volume_density'][1], triangles / volume, delta=1e-6 * triangles)

    def test_unchanged_export_changes_nothing(self):
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')
        self.assertEqual(self.serializer.deserialize_related, {})
        self.assertEqual(self.block.pack(new), self.original)

    def test_blender_round_trip_changes_nothing(self):
        self.blender_round_trip()
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')
        self.assertEqual(self.block.pack(new), self.original)

    def test_moved_vertex_changes_its_mesh_in_place(self):
        header = find_chunk(self.descriptor(self.data), 0x00134011)
        self.assert_volume_and_density(header)
        items = objects(self.obj)
        lines = next(lines for name, lines in items if name == f'{NFSMW_BODY}__{NFSMW_TEXTURES[0]}__DEFAULT')
        k = next(i for i, line in enumerate(lines) if line.startswith('v '))
        x, y, z, *color = lines[k].split()[1:]
        # above the car's roof
        lines[k] = f'v {x} {y} {float(z) + 5} ' + ' '.join(color)
        write_objects(self.obj, items)
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report, f'{NFSMW_BODY}: 1 vertices changed in place')
        self.assertEqual(len(self.block.pack(new)), len(self.original))
        new_header = find_chunk(self.descriptor(new), 0x00134011)
        self.assertAlmostEqual(new_header['bounding_box_max']['vector']['z'], float(z) + 5 + 0.01, 5)
        self.assertGreater(new_header['volume_density'][0], header['volume_density'][0])
        self.assert_volume_and_density(new_header)

    def test_changed_faces_make_the_mesh_again(self):
        # the first face of each object of the body deleted, the second one made a quad of its corners and a corner
        # of the third one
        items = objects(self.obj)
        for name, lines in items:
            if name and name.startswith(f'{NFSMW_BODY}__'):
                faces = [i for i, line in enumerate(lines) if line.startswith('f ')]
                corners = lines[faces[1]].split()[1:]
                lines[faces[1]] = 'f ' + ' '.join(corners + lines[faces[2]].split()[1:2])
                del lines[faces[0]]
        write_objects(self.obj, items)
        expected = triangles(o for o in read_obj(self.obj)[0] if o.name.startswith(f'{NFSMW_BODY}__'))
        new = self.run_import()
        self.assertTrue(self.serializer.deserialize_report.startswith(f'{NFSMW_BODY}: made again'))
        raw = self.block.pack(new)
        self.assertEqual(layout_problems(raw), [])
        self.assert_volume_and_density(find_chunk(self.descriptor(new), 0x00134011))
        # the materials keep their names; the seam smoothing records stay with their vertices (those of the deleted
        # faces alone lose theirs, no other vertex at their places takes them)
        names = self.material_names(new)
        self.assertEqual(names, ['BODY_DULL_PLASTIC', 'BADGING'])
        chunk = mesh_chunk(self.data, NFSMW_BODY)
        self.assertLess(seam_records(new, chunk), seam_records(self.data, chunk))
        self.apply(new)
        self.export = self.export_again()
        again = read_obj(os.path.join(self.export, 'geometry.obj'))[0]
        self.assertEqual(triangles(o for o in again if o.name.startswith(f'{NFSMW_BODY}__')), expected)
        # the edited car's export changes nothing
        self.assertEqual(self.block.pack(self.run_import()), raw)
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')

    def test_object_of_a_new_shading_takes_a_new_material(self):
        # the badging drawn with the paint's light material: a material copying the first one (the only one of the
        # light material's flags), its texture slots showing the badging
        items = objects(self.obj)
        name, lines = next(x for x in items if x[0] == f'{NFSMW_BODY}__{NFSMW_TEXTURES[1]}__DEFAULT')
        new_name = f'{NFSMW_BODY}__{NFSMW_TEXTURES[1]}__CARSKIN'
        lines[0] = f'o {new_name}'
        write_objects(self.obj, items)
        new = self.run_import()
        self.assertTrue(self.serializer.deserialize_report.startswith(f'{NFSMW_BODY}: made again'))
        self.assertNotIn('Not imported', self.serializer.deserialize_report)
        self.assertEqual(layout_problems(self.block.pack(new)), [])
        materials = self.materials(new)
        self.assertEqual(len(materials), 2)
        slots = ('texture_index', 'normal_texture_index', 'height_texture_index', 'specular_texture_index')
        self.assertEqual({materials[1][slot] for slot in slots + ('opacity_texture_index',)}, {1})
        names = self.material_names(new)
        self.assertEqual(names, ['BODY_DULL_PLASTIC', 'BODY_DULL_PLASTIC'])
        self.apply(new)
        self.export = self.export_again()
        counts = {o.name: len(o.faces) for o in read_obj(os.path.join(self.export, 'geometry.obj'))[0]}
        self.assertEqual(counts[new_name], 106)
        self.assertNotIn(name, counts)
        self.run_import()
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')

    def test_edited_texture_goes_into_its_pack(self):
        png = os.path.join(self.export, 'assets', f'{NFSMW_TEXTURES[0]}.png')
        pixels = np.array(Image.open(png).convert('RGBA'))
        pixels[: pixels.shape[0] // 2, :, :] = [255, 0, 0, 255]
        Image.fromarray(pixels).save(png)
        new = self.run_import()
        self.assertEqual(self.serializer.deserialize_report.split('. ')[0], f'1 textures changed ({NFSMW_TEXTURES[0]})')
        self.assertEqual(list(self.serializer.deserialize_related), [f'{path_to_name(self.paths[1])}__chunks/0/data'])
        self.apply(new)
        path = os.path.join(self.export_again(), 'assets', f'{NFSMW_TEXTURES[0]}.png')
        again = np.array(Image.open(path).convert('RGBA'))
        top = again[: again.shape[0] // 2].reshape(-1, 4).mean(axis=0)
        self.assertGreater(top[0], 200)
        self.assertLess(top[1], 60)


class TestEditorRules(unittest.TestCase):
    """What a 3D editor keeps of the export (`editor_faces`) and the objects of a mesh a file holds twice"""

    def test_a_face_on_the_vertices_of_an_earlier_one_is_dropped(self):
        kept, unkept = editor_faces([(0, 1, 2), (2, 1, 0), (1, 2, 3)], [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)])
        self.assertEqual(kept, [(0, 1, 2), (1, 2, 3)])
        self.assertEqual(unkept, {0, 1, 2})

    def test_a_back_face_sharing_vertices_with_its_front_keeps_their_normals(self):
        # NFSMW's folds: the back of a face on its first two vertices and a vertex of its own at the third's place
        kept, unkept = editor_faces([(0, 1, 2), (1, 0, 3)], [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 1, 0)])
        self.assertEqual(kept, [(0, 1, 2), (1, 0, 3)])
        self.assertEqual(unkept, {0, 1})

    def test_flat_faces_keep_the_normals_of_their_corners(self):
        # NFSMW A4's slivers: corners on a line, 3e-9 m2; a thin face of a real surface is no sliver
        kept, unkept = editor_faces(
            [(0, 1, 2), (3, 4, 5)],
            [(0, 0, 0), (0, 0.0055, 0), (0, 1.76, 1e-8), (0, 0, 1), (1, 0, 1), (0.5, 0.001, 1)],
        )
        self.assertEqual(kept, [(0, 1, 2), (3, 4, 5)])
        self.assertEqual(unkept, {0, 1, 2})

    def test_objects_of_a_mesh_held_twice_go_to_its_copies_in_order(self):
        exported = {'A__T': None, 'A__T#2': None, 'B__T': None}
        self.assertEqual(object_keys(['A__T', 'B__T', 'A__T'], exported), ['A__T', 'B__T', 'A__T#2'])
        # Blender's OBJ import names the second ".001", whatever order it writes them in; a name repeated once more
        # goes to the last copy, another name's ".001" to its object
        self.assertEqual(
            object_keys(['A__T.001', 'B__T.001', 'A__T', 'A__T.002', 'B__T'], exported),
            ['A__T#2', 'B__T', 'A__T', 'A__T#2', 'B__T'],
        )


class TestNfsmwSharedPartImport(unittest.TestCase):
    """An NFS Most Wanted shared part file (CARS/PLATES/GEOMETRY.BIN): its meshes change in place only"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        folder = os.path.join(self.tmp.name, 'CARS', 'PLATES')
        os.makedirs(folder)
        shutil.copy('test/samples/NFSMW_PLATES_GEOMETRY.BIN', os.path.join(folder, 'GEOMETRY.BIN'))
        self.path = os.path.join(folder, 'GEOMETRY.BIN')
        self.id, self.block, self.data = require_resource_as(path_to_name(self.path), NfsuBinGeometry)
        self.original = self.block.pack(self.data)
        self.serializer = NfsuBinGeometrySerializer()
        self.settings = dict(self.serializer.settings)
        self.serializer.settings.update(OBJ_EXPORT_SETTINGS)
        self.export = os.path.join(self.tmp.name, 'export')
        self.serializer.serialize(self.data, self.export, self.id, self.block)
        self.obj = os.path.join(self.export, 'geometry.obj')

    def tearDown(self):
        self.serializer.settings.clear()
        self.serializer.settings.update(self.settings)
        clear_file_cache(self.path)
        self.tmp.cleanup()

    def test_unchanged_export_changes_nothing(self):
        new = self.serializer.deserialize([self.export], self.id, self.block)
        self.assertEqual(self.serializer.deserialize_report, 'Nothing changed')
        self.assertEqual(self.block.pack(new), self.original)

    def test_vertices_move_in_place(self):
        items = objects(self.obj)
        lines = items[1][1]
        k = next(i for i, line in enumerate(lines) if line.startswith('v '))
        x, y, z, *color = lines[k].split()[1:]
        lines[k] = f'v {float(x) + 0.1} {y} {z} ' + ' '.join(color)
        write_objects(self.obj, items)
        new = self.serializer.deserialize([self.export], self.id, self.block)
        self.assertEqual(self.serializer.deserialize_report, 'LICENSE_PLATE_STYLE01_A: 1 vertices changed in place')
        self.assertEqual(len(self.block.pack(new)), len(self.original))
        self.assertNotEqual(self.block.pack(new), self.original)

    def test_changed_faces_make_the_mesh_again(self):
        # no zero chunk after the plate's mesh: its last material name takes the padding up to the end of the pack
        items = objects(self.obj)
        lines = items[1][1]
        del lines[next(i for i, line in enumerate(lines) if line.startswith('f '))]
        write_objects(self.obj, items)
        new = self.serializer.deserialize([self.export], self.id, self.block)
        self.assertTrue(self.serializer.deserialize_report.startswith('LICENSE_PLATE_STYLE01_A: made again'))
        self.assertEqual(layout_problems(self.block.pack(new)), [])

    def test_a_mesh_without_faces_is_kept(self):
        # every face collapsed onto an edge (corners merged in a 3D editor): no triangle left to make the mesh of
        items = objects(self.obj)
        lines = items[1][1]
        for i, line in enumerate(lines):
            if line.startswith('f '):
                corners = line.split()[1:]
                lines[i] = 'f ' + ' '.join([corners[0], corners[0], corners[1]])
        write_objects(self.obj, items)
        new = self.serializer.deserialize([self.export], self.id, self.block)
        self.assertEqual(
            self.serializer.deserialize_report, 'Not imported: LICENSE_PLATE_STYLE01_A: no faces left (kept as it is)'
        )
        self.assertEqual(self.block.pack(new), self.original)


if __name__ == '__main__':
    unittest.main()
