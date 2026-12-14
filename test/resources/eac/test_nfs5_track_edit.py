import json
import math
import os
import shutil
import struct
import tempfile
import unittest
from collections import Counter
from unittest import mock

from api.endpoints.file_api import FileAPI
from library import require_resource
from library.changes_service import ChangesService
from library.exceptions import DataIntegrityException
from library.loader import clear_file_cache, require_resource_as
from library.spatial_edit import apply_spatial_moves
from library.utils.id import join_id, path_to_name
from resources.eac.geometries.nfs5 import CrpGeometry
from resources.eac.maps.nfs5 import Nfs5TrackScene
from resources.eac.maps.nfs5_spatial import nfs5_light_flare, nfs5_track_lights, nfs5_track_props
from serializers import get_serializer
from serializers.misc.nfs5_track_chunks import (
    nfs5_article_base,
    nfs5_article_transform,
    nfs5_parts,
    nfs5_track_chunks,
    nfs5_track_spline,
)

SAMPLES = os.path.join(os.path.dirname(__file__), '..', '..', 'samples')
TRACK_SAMPLES = os.path.join(SAMPLES, 'nfs5_track')


def _read_json(path):
    with open(path) as f:
        return json.load(f)


def _xyz(d):
    return [d['x'], d['y'], d['z']]


def _triangle(points):
    """A triangle's corners (rounded to a millimetre) from its least one on, in their order: its facing kept"""
    corners = [tuple(round(c, 3) for c in p) for p in points]
    first = corners.index(min(corners))
    return tuple(corners[first:] + corners[:first])


def _at(data, path):
    for key in path.split('/'):
        data = data[int(key) if isinstance(data, list) else key]
    return data


class TestNfs5TrackEdits(unittest.TestCase):
    """The NFS5 track editor's spatial edits (resources/eac/maps/nfs5_spatial.py) and chunked export
    (`CrpGeometrySerializer.serialize_chunks`) on the skid pad sample, as `GameData/Track/skidpad.crp` with its
    `skidpad_audio.scn`, `animdefs.txt` and the racing lines `racer/work/skidpad0.lsp` (the game's) and
    `skidpad1.lsp` (made for it: 2 m left of the slices)"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        folder = os.path.join(self.temp_dir.name, 'GameData', 'Track')
        os.makedirs(os.path.join(folder, 'racer', 'work'))
        for name in ('skidpad.crp', 'skidpad.edg', 'animdefs.txt', 'skidpad_audio.scn'):
            shutil.copy(os.path.join(TRACK_SAMPLES, name), folder)
        self.track_path = os.path.join(folder, 'skidpad.crp')
        self.scene_path = os.path.join(folder, 'skidpad_audio.scn')
        self.line_path = os.path.join(folder, 'racer', 'work', 'skidpad0.lsp')
        shutil.copy(os.path.join(SAMPLES, 'nfs5', 'skidpad0.lsp'), self.line_path)
        os.makedirs(os.path.join(self.temp_dir.name, 'GameData', 'Render'))
        self.flares_path = os.path.join(self.temp_dir.name, 'GameData', 'Render', 'flare.dat')
        shutil.copy(os.path.join(SAMPLES, 'nfs5', 'flare.dat'), self.flares_path)
        self.name, self.block, self.data = require_resource_as(path_to_name(self.track_path), CrpGeometry)
        _, self.slices, _ = nfs5_track_spline(self.data)
        self.reverse_path = os.path.join(folder, 'racer', 'work', 'skidpad1.lsp')
        points = []
        for s in self.slices:
            right = s['right']
            points += [s['position']['x'] - 2 * right['x'], s['position']['z'] - 2 * right['z']]
        with open(self.reverse_path, 'wb') as f:
            f.write(struct.pack(f'<I{len(points)}f', 1, *points))

    def tearDown(self):
        ChangesService.clear()
        for path in (self.track_path, self.scene_path, self.line_path, self.reverse_path, self.flares_path):
            clear_file_cache(path)
        self.temp_dir.cleanup()

    def move(self, kind, handle, delta=(0, 0, 0), rotation=None, resource=None):
        name, block, data = resource or (self.name, self.block, self.data)
        position = [handle['position'][k] + delta[k] for k in range(3)]
        changes, handles = apply_spatial_moves(
            name, block, data, kind, [{'id': handle['id'], 'position': position, 'rotation': rotation}]
        )
        # change ids: the resource's id, then the path in its data
        return {c['id'][len(name) :].lstrip('_/'): c['newValue'] for c in changes}, handles[0]

    def linked(self, kind):
        """(id, block, data) of the file the handles of `kind` are of"""
        linked_id = self.block.spatial_edit_resource(self.name, kind)
        (_, block, data), _ = require_resource(linked_id)
        return linked_id, block, data

    def export_triangles(self, chunks) -> Counter:
        """The triangles the chunk export draws of the terrain (the articles but the objects) of `chunks`, export axes
        (`_triangle`)"""
        import config
        from serializers.geometries import OBJ_EXPORT_SETTINGS

        serializer = get_serializer(self.block, self.data)
        serializer.settings = config.conversion_config(
            {**OBJ_EXPORT_SETTINGS, 'maps__save_as_chunked': True, 'maps__save_all_lods': True}
        )
        layout = nfs5_track_chunks(self.data)
        material_texture = serializer._chunk_material_texture(serializer._materials(self.data, self.block))
        scenes, names = serializer._track_chunk_scenes(self.data, self.block, material_texture, layout, chunks, None)
        props = set(nfs5_track_props(self.data))
        triangles = Counter()
        for k, scene in zip(chunks, scenes):
            for mesh in scene.sub_meshes:
                if names[k][mesh.name]['article'] not in props:
                    triangles.update(_triangle([mesh.vertices[v] for v in polygon]) for polygon in mesh.polygons)
        return triangles

    def instance_with_lights(self) -> int:
        """A template with lights (a sawhorse) placed on the track as an instance: its Base flag 0x8000 cleared"""
        for i, article in enumerate(self.data['articles']):
            _, base = nfs5_article_base(article)
            lights = [p for _, p in nfs5_parts(article, 'fe') if p['data']['unk0'] == 2]
            if base and base['flags'] & 0x8000 and nfs5_article_transform(article)[1] is not None and len(lights) > 1:
                base['flags'] &= ~0x8000
                return i
        self.fail('No template with lights')

    def test_the_track_kinds_follow_the_models(self):
        kinds = [k['kind'] for k in self.block.schema['spatial_edit']]
        self.assertEqual(
            kinds,
            [
                'vertex',
                'polygon',
                'dummy',
                'prop',
                'terrain_vertex',
                'terrain_polygon',
                'road_point',
                'light',
                'sound',
                'trigger',
                'camera',
                'ai_line',
                'ai_line_reverse',
            ],
        )
        icons = {k['kind']: k.get('icon') for k in self.block.schema['spatial_edit']}
        self.assertEqual((icons['light'], icons['sound']), ('lightbulb', 'volume_up'))
        # the terrain's polygons are of its vertices, which turn too
        kinds = {k['kind']: k for k in self.block.schema['spatial_edit']}
        self.assertEqual(kinds['terrain_polygon']['polygons_of'], 'terrain_vertex')
        self.assertEqual(kinds['terrain_vertex']['rotate_axes'], 'xyz')

    def test_the_props_are_the_tagged_articles_but_the_templates(self):
        layout = nfs5_track_chunks(self.data)
        props = nfs5_track_props(self.data)
        self.assertEqual(len(props), 19)
        self.assertFalse(set(props) & set(layout.templates))
        handles = self.block.spatial_handles(self.data, 'prop', None)
        self.assertEqual([h['id'] for h in handles], [str(i) for i in props])
        self.assertEqual([h['chunk'] for h in handles], [layout.article_chunks[i] for i in props])
        self.assertEqual(handles[0]['label'], 'TIREWALL01 #1 (SBOX)')
        # a chunk's only
        chunk = handles[0]['chunk']
        self.assertTrue(all(h['chunk'] == chunk for h in self.block.spatial_handles(self.data, 'prop', [chunk])))

    def test_a_prop_moves_and_turns_its_vertices_and_box(self):
        i = nfs5_track_props(self.data)[0]
        handle = self.block.spatial_handle(self.data, 'prop', str(i))
        _, base = nfs5_article_base(self.data['articles'][i])
        # at the centre of its sphere, export axes
        self.assertEqual(handle['position'], [base['centre']['x'], base['centre']['z'], base['centre']['y']])
        vertices = [(j, part) for j, part in nfs5_parts(self.data['articles'][i], 'tv')]
        before = [_xyz(v['position']) for v in vertices[0][1]['data']]
        box_min = _xyz(base['box_min'])
        changes, moved = self.move('prop', handle, (2, -1, 0.5))
        after = [_xyz(v['position']) for v in vertices[0][1]['data']]
        for b, a in zip(before, after):
            for k, d in enumerate((2, 0.5, -1)):
                self.assertAlmostEqual(a[k], b[k] + d, places=3)
        for k, d in enumerate((2, 0.5, -1)):
            self.assertAlmostEqual(base['box_min'][('x', 'y', 'z')[k]], box_min[k] + d, places=3)
        self.assertAlmostEqual(moved['position'][0], handle['position'][0] + 2, places=3)
        # a quarter turn around the vertical axis through the sphere's centre: the box made again around it
        centre = _xyz(base['centre'])
        turn = [0.0, 0.0, math.sin(math.pi / 4), math.cos(math.pi / 4)]
        self.move('prop', moved, rotation=turn)
        turned = [_xyz(v['position']) for v in vertices[0][1]['data']]
        for a, t in zip(after, turned):
            # export (x, y) turns: the CRP's (x, z)
            self.assertAlmostEqual(t[0] - centre[0], -(a[2] - centre[2]), places=2)
            self.assertAlmostEqual(t[2] - centre[2], a[0] - centre[0], places=2)
            self.assertAlmostEqual(t[1], a[1], places=3)
        every = [_xyz(v['position']) for _, part in vertices if not part['part_info']['damage'] for v in part['data']]
        self.assertAlmostEqual(base['box_min']['x'], min(t[0] for t in every), places=3)
        self.assertEqual(self.block.spatial_handle(self.data, 'prop', str(i))['rotation'], [0.0, 0.0, 0.0, 1.0])

    def test_a_moved_prop_takes_the_spheres_of_its_triangle_parts_along(self):
        i = nfs5_track_props(self.data)[0]
        article = self.data['articles'][i]
        triangles = nfs5_parts(article, 'rp')
        self.assertTrue(triangles)
        before = [list(part['data']['unk_floats']) for _, part in triangles]
        handle = self.block.spatial_handle(self.data, 'prop', str(i))
        moved = self.move('prop', handle, (20, -10, 3))[1]
        self.move('prop', moved, rotation=[0.0, 0.0, math.sin(math.pi / 8), math.cos(math.pi / 8)])
        _, base = nfs5_article_base(article)
        centre = _xyz(base['centre'])
        levels = {}
        for _, part in nfs5_parts(article, 'tv'):
            info = part['part_info']
            if not info['damage'] and not info['animation_index']:
                levels.setdefault(info['lod'], []).extend(_xyz(v['position']) for v in part['data'])
        for (_, part), old in zip(triangles, before):
            sphere = part['data']['unk_floats']
            # moved by (20, 3, -10) in the CRP's axes, then turned an eighth about the vertical through the base centre
            self.assertAlmostEqual(sphere[3], old[3], places=4)
            moved_centre = [old[0] + 20, old[1] + 3, old[2] - 10]
            self.assertAlmostEqual(math.dist(sphere[:3], centre), math.dist(moved_centre, centre), places=3)
            for p in levels[part['part_info']['lod']]:
                self.assertLessEqual(math.dist(sphere[:3], p), sphere[3] + 1e-3)

    def test_an_instance_moves_and_turns_by_its_transforms_with_its_lights(self):
        i = self.instance_with_lights()
        self.assertIn(i, nfs5_track_props(self.data))
        handle = self.block.spatial_handle(self.data, 'prop', str(i))
        _, m = nfs5_article_transform(self.data['articles'][i])
        self.assertEqual(handle['position'], [m[12], m[14], m[13]])
        lights = [x for x in nfs5_track_lights(self.data) if x[0] == i]
        self.assertGreater(len(lights), 1)
        light = self.block.spatial_handle(self.data, 'light', f'{i}/0')
        effect = self.data['articles'][i]['parts'][lights[0][1]]['data']['data']
        local = _xyz(effect['position'])
        changes, moved = self.move('prop', handle, (1, 2, 0))
        # the transforms only: the vertices and the lights stay in the instance's frame
        self.assertTrue(changes)
        self.assertTrue(all(path.endswith('/data/data') and '/parts/' in path for path in changes))
        self.assertEqual(_xyz(effect['position']), local)
        moved_light = self.block.spatial_handle(self.data, 'light', f'{i}/0')
        for k, d in enumerate((1, 2, 0)):
            self.assertAlmostEqual(moved_light['position'][k], light['position'][k] + d, places=3)
        # a turn of the transform's rows: the light turns around the instance's origin
        turn = [0.0, 0.0, math.sin(math.pi / 4), math.cos(math.pi / 4)]
        _, turned = self.move('prop', moved, rotation=turn)
        self.assertAlmostEqual(abs(turned['rotation'][2]), math.sin(math.pi / 4), places=3)
        turned_light = self.block.spatial_handle(self.data, 'light', f'{i}/0')
        origin = turned['position']
        before = [moved_light['position'][k] - origin[k] for k in range(2)]
        after = [turned_light['position'][k] - origin[k] for k in range(2)]
        self.assertAlmostEqual(after[0], -before[1], places=2)
        self.assertAlmostEqual(after[1], before[0], places=2)

    def test_a_light_moves_in_its_articles_frame(self):
        i = self.instance_with_lights()
        handle = self.block.spatial_handle(self.data, 'light', f'{i}/1')
        _, article_part, _ = [x for x in nfs5_track_lights(self.data) if x[0] == i][1]
        effect = self.data['articles'][i]['parts'][article_part]['data']['data']
        self.assertIn(f'(flare {nfs5_light_flare(effect)})', handle['label'])
        self.assertEqual(len(nfs5_light_flare(effect)), 4)
        changes, moved = self.move('light', handle, (0, 0, 1.5))
        self.assertEqual(list(changes), [f'articles/{i}/parts/{article_part}/data/data/position'])
        self.assertAlmostEqual(moved['position'][2], handle['position'][2] + 1.5, places=3)

    def test_a_moved_slice_keeps_the_vectors_as_the_game_has_them(self):
        n = 10
        handle = self.block.spatial_handle(self.data, 'road_point', str(n))
        self.assertEqual(handle['position'], [self.slices[n]['position'][c] for c in 'xzy'])
        self.assertIn('section 0', handle['label'])
        self.move('road_point', handle, (1.5, -2, 0.3))

        def unit(v):
            length = math.sqrt(sum(x * x for x in v))
            return [x / length for x in v]

        for m in (n - 1, n):
            direction = unit([self.slices[m + 1]['position'][c] - self.slices[m]['position'][c] for c in 'xyz'])
            for k, c in enumerate('xyz'):
                self.assertAlmostEqual(self.slices[m]['forward'][c], direction[k], places=5)
        for m in (n - 1, n, n + 1):
            before, own = self.slices[m - 1]['forward'], self.slices[m]['forward']
            bisector = unit([before['x'] + own['x'], before['z'] + own['z']])
            right = self.slices[m]['right']
            self.assertAlmostEqual(right['x'], bisector[1], places=5)
            self.assertAlmostEqual(right['z'], -bisector[0], places=5)
            self.assertEqual(right['y'], 0)

    def test_a_moved_slice_of_a_loop_keeps_the_vectors_across_its_start(self):
        # the skid pad is one section of 234 slices, the last one's forward vector pointing at slice 0: a loop
        def unit(v):
            length = math.sqrt(sum(x * x for x in v))
            return [x / length for x in v]

        last = len(self.slices) - 1
        for n in (0, last):
            handle = self.block.spatial_handle(self.data, 'road_point', str(n))
            self.move('road_point', handle, (2, 0, 0))
            direction = unit([self.slices[0]['position'][c] - self.slices[last]['position'][c] for c in 'xyz'])
            for k, c in enumerate('xyz'):
                self.assertAlmostEqual(self.slices[last]['forward'][c], direction[k], places=5)
            before, own = self.slices[last]['forward'], self.slices[0]['forward']
            bisector = unit([before['x'] + own['x'], before['z'] + own['z']])
            self.assertAlmostEqual(self.slices[0]['right']['x'], bisector[1], places=5)
            self.assertAlmostEqual(self.slices[0]['right']['z'], -bisector[0], places=5)

    def test_a_moved_terrain_vertex_takes_the_same_corner_of_the_articles_next_to_it_along(self):
        layout = nfs5_track_chunks(self.data)
        handles = self.block.spatial_handles(self.data, 'terrain_vertex', [5])
        self.assertTrue(handles)
        self.assertTrue(all(h['chunk'] == 5 and h['lods'] for h in handles))
        mesh = self.block._layout(self.data)
        by_place = {}
        for h in handles:
            by_place.setdefault(tuple(round(c, 3) for c in h['position']), []).append(h)
        shared = next(
            hs
            for hs in by_place.values()
            if len({mesh.vertex(int(h['id']))[0] for h in hs}) > 1 and hs[0]['lods'] == [0]
        )
        changes, _ = self.move('terrain_vertex', shared[0], (0, 0, 3))
        for h in shared:
            moved = self.block.spatial_handle(self.data, 'terrain_vertex', h['id'])
            self.assertAlmostEqual(moved['position'][2], h['position'][2] + 3, places=3)
        # the boxes of the articles hold the vertex now
        for article in {mesh.vertex(int(h['id']))[0] for h in shared}:
            _, base = nfs5_article_base(self.data['articles'][article])
            self.assertGreaterEqual(base['box_max']['y'], shared[0]['position'][2] + 3 - 1e-3)
        self.assertTrue(any(path.endswith('/box_max') for path in changes))
        self.assertEqual(layout.article_chunks, nfs5_track_chunks(self.data).article_chunks)

    def test_a_moved_terrain_vertex_takes_the_wall_edges_at_it_along(self):
        # the ends of the wall edges of skidpad.edg lie on the collision vertices (the first level of detail)
        edges_id = path_to_name(os.path.join(os.path.dirname(self.track_path), 'skidpad.edg'))
        (_, _, edges), _ = require_resource(edges_id)
        ends = {
            tuple(round(c, 3) for c in _xyz(e[end])): (k, end)
            for k, e in enumerate(edges['edges'])
            for end in ('p0', 'p1')
        }
        self.block.spatial_edit_resource(self.name, 'terrain_vertex')
        handle = next(
            h
            for h in self.block.spatial_handles(self.data, 'terrain_vertex')
            if h['lods'] == [0] and tuple(round(h['position'][c], 3) for c in (0, 2, 1)) in ends
        )
        k, end = ends[tuple(round(handle['position'][c], 3) for c in (0, 2, 1))]
        before = _xyz(edges['edges'][k][end])
        changes, _ = apply_spatial_moves(
            self.name,
            self.block,
            self.data,
            'terrain_vertex',
            [
                {
                    'id': handle['id'],
                    'position': [handle['position'][0], handle['position'][1], handle['position'][2] + 3],
                    'rotation': None,
                }
            ],
        )
        after = _xyz(edges['edges'][k][end])
        self.assertAlmostEqual(after[1], before[1] + 3, places=3)
        # x and z as the vertex keeps them (through its rounding)
        self.assertAlmostEqual(after[0], before[0], places=3)
        self.assertAlmostEqual(after[2], before[2], places=3)
        # one change of both files: the edges' in the file of their own (its tab)
        self.assertTrue(any(c['id'].startswith(edges_id + '__edges/') for c in changes))
        self.assertTrue(any(c['id'].startswith(join_id(self.name, 'articles') + '/') for c in changes))
        # a vertex of another level moves no edge
        self.block.spatial_edit_resource(self.name, 'terrain_vertex')
        other = next(h for h in self.block.spatial_handles(self.data, 'terrain_vertex') if 0 not in h['lods'])
        changes, _ = apply_spatial_moves(
            self.name,
            self.block,
            self.data,
            'terrain_vertex',
            [
                {
                    'id': other['id'],
                    'position': [other['position'][0], other['position'][1], other['position'][2] + 3],
                    'rotation': None,
                }
            ],
        )
        self.assertFalse(any(c['id'].startswith(edges_id) for c in changes))

    def test_a_moved_prop_takes_only_its_own_wall_edges_along(self):
        # a bush's vertex on a terrain vertex at a wall edge's end (as on alps, forest, castle): the edge is the
        # terrain's, it stays; an end at the prop's vertex alone moves along
        edges_id = path_to_name(os.path.join(os.path.dirname(self.track_path), 'skidpad.edg'))
        (_, _, edges), _ = require_resource(edges_id)
        i = next(i for i in nfs5_track_props(self.data) if nfs5_article_transform(self.data['articles'][i])[1] is None)
        own = [
            v
            for _, part in nfs5_parts(self.data['articles'][i], 'tv')
            if (part['part_info']['lod'], part['part_info']['animation_index'], part['part_info']['damage'])
            == (0, 0, 0)
            for v in part['data']
        ]
        shared_edge, own_edge = edges['edges'][0], edges['edges'][1]
        own[0]['position'] = dict(shared_edge['p0'])
        own_edge['p0'] = dict(own[1]['position'])
        shared_before, own_before = _xyz(shared_edge['p0']), _xyz(own_edge['p0'])
        self.block.spatial_edit_resource(self.name, 'prop')
        changes, _ = self.move('prop', self.block.spatial_handle(self.data, 'prop', str(i)), (5, 0, 0))
        self.assertAlmostEqual(own[0]['position']['x'], shared_before[0] + 5, places=3)
        self.assertEqual(_xyz(shared_edge['p0']), shared_before)
        self.assertAlmostEqual(own_edge['p0']['x'], own_before[0] + 5, places=3)
        self.assertEqual([own_edge['p0'][c] for c in 'yz'], own_before[1:])

    def test_the_terrain_polygons_are_the_primitives_the_export_draws_at_the_vertex_handles(self):
        # the skid pad's triangle parts are lists: one of chunk 5 read as a quad list, another as a strip
        props = set(nfs5_track_props(self.data))
        layout = nfs5_track_chunks(self.data)
        parts = [
            (i, j, part)
            for i, article in enumerate(self.data['articles'])
            if layout.article_chunks[i] == 5 and i not in props
            for j, part in nfs5_parts(article, 'rp')
            if part['part_info']['lod'] == 0 and part['num_data'] >= 12
        ]
        (qi, qj, quad_part), (_, _, strip_part) = parts[:2]
        quad_part['data']['primitive_type'] = 4
        strip_part['data']['primitive_type'] = 1
        polygons = self.block.spatial_handles(self.data, 'terrain_polygon', [5])
        vertices = {h['id']: h for h in self.block.spatial_handles(self.data, 'terrain_vertex', [5])}
        for polygon in polygons:
            self.assertEqual(polygon['chunk'], 5)
            # every corner a vertex handle of the polygon's level of detail, where the handle is
            self.assertEqual([vertices[v]['position'] for v in polygon['vertices']], polygon['corners'])
            self.assertTrue(all(vertices[v]['lods'] == polygon['lods'] for v in polygon['vertices']))
        # the levels of detail of the viewer's choice
        self.assertEqual({p['lods'][0] for p in polygons}, {0, 1, 2, 3})
        self.assertEqual(len({p['id'] for p in polygons}), len(polygons))
        # the polygons of a part
        counts = Counter(p['data_path'] for p in polygons)
        self.assertTrue(all(p['properties']['part_polygons'] == counts[p['data_path']] for p in polygons))
        quads = [p for p in polygons if p['data_path'] == f'articles/{qi}/parts/{qj}/data']
        # its 12 positions: vertices 10 0 2 10 (one triangle repeats a vertex: a triangle left), 2 4 5 10, 4 5 4 11 (none)
        self.assertEqual([len(p['corners']) for p in quads], [3, 4])
        quad = quads[1]
        self.assertIn('Quad', quad['label'])
        # the export's triangles are the fans of the polygons' corners, the same side in front
        fans = Counter(
            _triangle([c[0], c[k], c[k + 1]]) for c in (p['corners'] for p in polygons) for k in range(1, len(c) - 1)
        )
        self.assertEqual(fans, self.export_triangles([5]))
        # one by its id, its first triangle's of the model; not by its second's
        self.assertEqual(self.block.spatial_handle(self.data, 'terrain_polygon', quad['id']), quad)
        with self.assertRaises(ValueError):
            self.block.spatial_handle(self.data, 'terrain_polygon', str(int(quad['id']) + 1))
        prop_triangle = next(
            k for k, polygon in enumerate(self.block._layout(self.data).polygons) if polygon[0] in props
        )
        with self.assertRaises(ValueError):
            self.block.spatial_handle(self.data, 'terrain_polygon', str(prop_triangle))

    def test_a_terrain_polygon_is_of_its_part_its_material_and_texture_coordinates(self):
        from serializers.geometries import CrpGeometrySerializer, _crp_texture_tag

        polygons = self.block.spatial_handles(self.data, 'terrain_polygon', [5])
        polygon = polygons[0]
        part = _at(self.data, polygon['data_path'])
        self.assertEqual(part['identifier'], 'rp')
        # a triangle: the model editor's polygon of the same id
        model = self.block.spatial_handle(self.data, 'polygon', polygon['id'])
        self.assertEqual(
            (model['corners'], model['vertices'], model['uvs']),
            (polygon['corners'], polygon['vertices'], polygon['uvs']),
        )
        # a texture coordinate other polygons use too is shared
        users = Counter(path for p in polygons for path in {u['path'] for u in p['uvs'] if u})
        for p in polygons:
            for uv in p['uvs']:
                self.assertEqual(uv['shared'], users[uv['path']] > 1)
                self.assertIn('u', _at(self.data, uv['path']))
        # drawn from both sides when its material culls none (300 of the skid pad's, none in chunk 5)
        shading = CrpGeometrySerializer.track_materials_shading(self.data, self.block)
        sides = Counter(
            (p['two_sided'], shading[str(_at(self.data, p['data_path'])['data']['material_index'])]['cull'])
            for p in self.block.spatial_handles(self.data, 'terrain_polygon', None)
        )
        self.assertEqual(set(sides), {(True, 0), (False, 1)})
        self.assertEqual(sides[(True, 0)], 300)
        # its texture: its part's material's
        materials = CrpGeometrySerializer._materials(self.data, self.block)
        textures = self.block.spatial_textures(self.data, 'terrain_polygon', [polygon['id']], self.name)
        self.assertEqual(
            [t.name for t in textures],
            [_crp_texture_tag(materials[part['data']['material_index']]['tex_page_index']).strip()],
        )
        # moved by its vertices
        with self.assertRaises(ValueError):
            self.block.spatial_move(self.data, 'terrain_polygon', polygon['id'], polygon['position'], None)

    def test_the_materials_images_and_a_chunk_drawn_again_after_a_material_or_uv_edit(self):
        from serializers.geometries import CrpGeometrySerializer

        # the track's FSH: a TNFS one, its image 0000 named by a material
        fsh_path = os.path.join(os.path.dirname(self.track_path), 'skidpad.fsh')
        shutil.copy(os.path.join(SAMPLES, 'AL1.FSH'), fsh_path)
        self.addCleanup(clear_file_cache, fsh_path)
        polygon = self.block.spatial_handles(self.data, 'terrain_polygon', [5])[0]
        part = _at(self.data, polygon['data_path'])
        material = part['data']['material_index']
        materials = CrpGeometrySerializer._materials(self.data, self.block)
        materials[material]['tex_page_index'] = struct.unpack('<i', b'0000')[0]
        serializer = get_serializer(self.block, self.data)
        self.assertEqual(serializer.area_textures(self.data, self.block, self.name), {'material': {material: '0000'}})
        out = os.path.join(self.temp_dir.name, 'out')
        with mock.patch('traceback.print_exc'):
            fingerprints = [
                serializer.serialize_chunks(self.data, out, self.name, self.block, [5])['chunks'][5]['fingerprint']
            ]
            part['data']['material_index'] = next(k for k in materials if k != material)
            fingerprints.append(
                serializer.serialize_chunks(self.data, out, self.name, self.block, [5])['chunks'][5]['fingerprint']
            )
            _at(self.data, polygon['uvs'][0]['path'])['u'] += 0.25
            fingerprints.append(
                serializer.serialize_chunks(self.data, out, self.name, self.block, [5])['chunks'][5]['fingerprint']
            )
        self.assertEqual(len(set(fingerprints)), 3)

    def test_a_moved_slice_takes_its_racing_line_points_along(self):
        self.block.spatial_edit_resource(self.name, 'road_point')
        handle = self.block.spatial_handle(self.data, 'road_point', '3')
        line_points = []
        for path in (self.line_path, self.reverse_path):
            (_, _, line), _ = require_resource(path_to_name(path))
            line_points.append((line, dict(line['points'][3])))
        changes, _ = apply_spatial_moves(
            self.name,
            self.block,
            self.data,
            'road_point',
            [
                {
                    'id': '3',
                    'position': [handle['position'][0] + 2, handle['position'][1] - 1, handle['position'][2]],
                    'rotation': None,
                }
            ],
        )
        for line, before in line_points:
            self.assertAlmostEqual(line['points'][3]['x'], before['x'] + 2, places=3)
            self.assertAlmostEqual(line['points'][3]['z'], before['z'] - 1, places=3)
        for path in (self.line_path, self.reverse_path):
            self.assertTrue(any(c['id'] == path_to_name(path) + '__points/3' for c in changes))

    def test_the_racing_lines_are_the_lsp_points_at_the_slices(self):
        line_id, line_block, line = self.linked('ai_line')
        self.assertEqual(line_id, path_to_name(self.line_path))
        handles = line_block.spatial_handles(line, 'ai_line', [3])
        self.assertTrue(handles)
        s = int(handles[0]['id'])
        self.assertEqual(
            handles[0]['position'], [line['points'][s]['x'], line['points'][s]['z'], self.slices[s]['position']['y']]
        )
        changes, moved = self.move('ai_line', handles[0], (1, -0.5, 4), resource=(line_id, line_block, line))
        self.assertEqual(list(changes), [f'points/{s}'])
        self.assertAlmostEqual(moved['position'][0], handles[0]['position'][0] + 1, places=4)
        # the height is the slice's
        self.assertEqual(moved['position'][2], self.slices[s]['position']['y'])
        reverse_id, reverse_block, reverse = self.linked('ai_line_reverse')
        self.assertEqual(reverse_id, path_to_name(self.reverse_path))
        handle = reverse_block.spatial_handle(reverse, 'ai_line_reverse', '7')
        right = self.slices[7]['right']
        self.assertAlmostEqual(handle['position'][0], self.slices[7]['position']['x'] - 2 * right['x'], places=4)

    def test_the_sound_sources_are_the_audio_elements_of_the_audio_scene(self):
        scene_id, scene_block, scene = self.linked('sound')
        self.assertEqual(scene_id, path_to_name(self.scene_path))
        self.assertIsInstance(scene_block, Nfs5TrackScene)
        handles = scene_block.spatial_handles(scene, 'sound', None)
        self.assertEqual(len(handles), len(scene['audio_elements']))
        element = scene['audio_elements'][0]
        self.assertEqual(handles[0]['position'], [element['position'][c] for c in 'xzy'])
        layout = nfs5_track_chunks(self.data)
        self.assertEqual(handles[0]['chunk'], layout.nearest(element['position']['x'], element['position']['z']))
        changes, moved = self.move('sound', handles[0], (1.25, 0, 0), resource=(scene_id, scene_block, scene))
        self.assertEqual(list(changes), ['audio_elements/0/position'])
        self.assertAlmostEqual(moved['position'][0], handles[0]['position'][0] + 1.25, places=5)
        # written over its words as `%f`, the rest of the text as read
        text = scene_block.write(scene).decode('latin-1')
        self.assertIn(f'{element["position"]["x"]:f} ', text)
        self.assertEqual(
            text.replace(f'{element["position"]["x"]:f}', 'X'),
            scene['source_text'].replace(f'{handles[0]["position"][0]:f}', 'X'),
        )

    def test_the_triggers_and_cameras_are_the_elements_of_the_start_and_cameras_files(self):
        # a start file and a cameras file as the game's (alps'), next to the track
        folder = os.path.dirname(self.track_path)
        start = (
            'TRIGGER_ELEMENT 5\n10.000000 1.000000 20.000000\n1.0 0.0 0.0\t0.0 1.0 0.0\t0.0 0.0 1.0\n'
            '2 1 1.000000 19.033834 0.250000 0.000000 200.000000 -1 -1 -1 -1 -1 -1 0 65535 0 0\n'
            '0.000000 1.000000 20.000000\t20.000000 1.000000 20.000000\n'
            '0 0.000000 0.000000 0.000000\t0 0.000000 0.000000 0.000000\nStart\n'
        )
        cameras = (
            'CAMERA_ELEMENT 4\n-5.000000 9.000000 3.000000\n1.0 0.0 0.0\t0.0 1.0 0.0\t0.0 0.0 1.0\n'
            '0 0.000000 1\n1 1 12 1 1 5.000000 0 45.000000 0.600000\n0.000000 0.000000 0.000000\nc1\n'
        )
        paths = {
            'trigger': os.path.join(folder, 'skidpad_fstart.scn'),
            'camera': os.path.join(folder, 'skidpad_cameras.scn'),
        }
        for kind, text in (('trigger', start), ('camera', cameras)):
            with open(paths[kind], 'wb') as f:
                f.write(text.encode('latin-1'))
        try:
            trigger_id, trigger_block, triggers = self.linked('trigger')
            self.assertEqual(trigger_id, path_to_name(paths['trigger']))
            self.assertEqual(triggers['trigger_elements'][0]['type'], 2)
            handles = trigger_block.spatial_handles(triggers, 'trigger', None)
            self.assertEqual([h['label'] for h in handles], ['Trigger 0 (start)'])
            changes, moved = self.move('trigger', handles[0], (2, 0, 0), resource=(trigger_id, trigger_block, triggers))
            # the ends of the line move with it
            self.assertEqual(
                sorted(changes),
                ['trigger_elements/0/line_end', 'trigger_elements/0/line_start', 'trigger_elements/0/position'],
            )
            self.assertEqual(changes['trigger_elements/0/line_start']['x'], 2.0)
            self.assertEqual(changes['trigger_elements/0/line_end']['x'], 22.0)
            text = trigger_block.write(triggers).decode('latin-1')
            self.assertEqual(
                text,
                start.replace('10.000000 1', '12.000000 1').replace(
                    '0.000000 1.000000 20.000000\t20', '2.000000 1.000000 20.000000\t22'
                ),
            )
            camera_id, camera_block, cameras_data = self.linked('camera')
            self.assertEqual(camera_id, path_to_name(paths['camera']))
            camera = cameras_data['camera_elements'][0]
            self.assertEqual((camera['field_of_view'], camera['unka0']), (45.0, 0.6))
            handle = camera_block.spatial_handles(cameras_data, 'camera', None)[0]
            self.assertEqual(handle['position'], [-5.0, 3.0, 9.0])
        finally:
            for path in paths.values():
                clear_file_cache(path)

    def test_the_sound_table_of_track_viv(self):
        # Porsche.exe 0x4affd0: atoi of a bank name's last 7 characters, a later bank of a number replacing an earlier
        from serializers.geometries import nfs5_track_sound_banks

        names = ['95riverdistant1a_299.bnk', 'crows1_006.bnk', 'other_006.bnk', 'bad.bnk', 'x_1234.bnk']
        self.assertEqual(nfs5_track_sound_banks(names), {299: 0, 6: 2, 0: 3, 234: 4})

    def test_the_scene_reads_its_audio_elements_and_writes_back_byte_exact(self):
        with open(self.scene_path, 'rb') as f:
            raw = f.read()
        block = Nfs5TrackScene()
        data = block.unpack_from_bytes(raw)
        self.assertEqual(block.write(data), raw)
        first = data['audio_elements'][0]
        self.assertEqual(first['version'], 4)
        self.assertEqual((first['sound'], first['distance'], first['inner_distance']), (256, 100.0, 50.0))
        first['interval'] = 120
        first['distance'] = 75.5
        written = block.write(data)
        self.assertIn(b' 75.500000 ', written)
        self.assertEqual(block.unpack_from_bytes(written)['audio_elements'][0]['interval'], 120)
        # 100.000000 -> 75.500000, 50 -> 120
        self.assertEqual(len(written), len(raw))

    def test_the_scene_reads_numbers_as_fscanf_and_goes_on_after_a_cut_element(self):
        from resources.eac.maps.nfs5 import _scn_elements

        good = b'AUDIO_ELEMENT 1 1.0 2.0 3.0 0 256 100.0 50.0 10 0 1 0 5 2\nline\nline\n'
        # a %d stops at the first character that is no digit: "256x" is 256, then "x" fails the next number
        cut = b'AUDIO_ELEMENT 1 1.0 2.0 3.0 0 256x\n'
        # "7.5" read with %d: 7, the ".5" the next %f
        glued = b'AUDIO_ELEMENT 1 1.0 2.0 3.0 0 7.5 50.0 10 0 1 0 5 2 3\nline\nline\n'
        elements = _scn_elements(cut + good + glued)['audio_elements']
        self.assertEqual([e[0]['sound'] for e in elements], [256, 7])
        self.assertEqual((elements[1][0]['distance'], elements[1][0]['inner_distance']), (0.5, 50.0))

    def test_an_edited_value_glued_to_another_is_written_apart_from_it(self):
        glued = b'AUDIO_ELEMENT 1 1.0 2.0 3.0 0 7.5 50.0 10 0 1 0 5 2 3\nline\nline\n'
        block = Nfs5TrackScene()
        data = block.unpack_from_bytes(glued)
        data['audio_elements'][0]['distance'] = 50.0
        written = block.write(data)
        self.assertIn(b' 7 50.000000 50.0 ', written)
        element = block.unpack_from_bytes(written)['audio_elements'][0]
        self.assertEqual((element['sound'], element['distance']), (7, 50.0))
        data = block.unpack_from_bytes(glued)
        data['audio_elements'][0]['sound'] = 70
        element = block.unpack_from_bytes(block.write(data))['audio_elements'][0]
        self.assertEqual((element['sound'], element['distance']), (70, 0.5))

    def test_the_scene_refuses_elements_added_or_removed(self):
        # the text keeps its elements: a value is written over the one of its element in file order, an element added
        # or removed would shift the values of the ones after it into another element's text
        with open(self.scene_path, 'rb') as f:
            raw = f.read()
        block = Nfs5TrackScene()
        data = block.unpack_from_bytes(raw)
        count = len(data['audio_elements'])
        removed = {**data, 'audio_elements': data['audio_elements'][1:]}
        with self.assertRaisesRegex(DataIntegrityException, f'{count - 1} AUDIO_ELEMENT.*{count}'):
            block.write(removed)
        added = {**data, 'audio_elements': data['audio_elements'] + [dict(data['audio_elements'][0])]}
        with self.assertRaises(DataIntegrityException):
            block.write(added)
        self.assertEqual(block.write(data), raw)
        # the GUI offers no add, remove or move of the elements
        fields = {f['name']: f['schema'] for f in block.schema['fields']}
        for key in ('audio_elements', 'geom_elements', 'trigger_elements', 'camera_elements'):
            self.assertTrue(fields[key].get('fixed_items'), key)

    def test_the_chunks_hold_the_lights_and_sound_sources_and_are_written_again_only_where_they_changed(self):
        i = self.instance_with_lights()
        layout = nfs5_track_chunks(self.data)
        chunk = layout.article_chunks[i]
        scene = require_resource(path_to_name(self.scene_path))[0][2]
        sound_chunk = layout.nearest(
            scene['audio_elements'][0]['position']['x'], scene['audio_elements'][0]['position']['z']
        )
        serializer = get_serializer(self.block, self.data)
        out = os.path.join(self.temp_dir.name, 'out')
        with mock.patch('traceback.print_exc'):
            result = serializer.serialize_chunks(self.data, out, self.name, self.block, [chunk, sound_chunk, 5])
            self.assertEqual(result['chunk_count'], len(layout.positions))
            extras = {}
            for k in {chunk, sound_chunk}:
                extra = next(f for f in result['chunks'][k]['files'] if f.endswith(f'terrain_chunk_{k}_extra.json'))
                extras[k] = _read_json(extra)['dummies']
            lights = [d for d in extras[chunk] if d['properties']['type'] == 'light']
            self.assertEqual({d['properties']['light_ref'] for d in lights} >= {f'{i}/0', f'{i}/1'}, True)
            self.assertEqual(len(lights[0]['properties']['flare']), 4)
            # the light's direction (its effect's `width` turned as the article), export axes
            self.assertEqual(len(lights[0]['properties']['direction']), 3)
            # the flares of `GameData/Render/flare.dat` the lights name
            flares = _read_json(next(f for f in result['files'] if f.endswith('flares.json')))
            self.assertIn(lights[0]['properties']['flare'], flares)
            sounds = [d for d in extras[sound_chunk] if d['properties']['type'] == 'sound']
            self.assertIn('0', {d['properties']['sound_ref'] for d in sounds})
            self.assertEqual(
                sounds[0]['properties']['distance'],
                scene['audio_elements'][int(sounds[0]['properties']['sound_ref'])]['distance'],
            )
            track_layout = _read_json(next(f for f in result['files'] if f.endswith('track_layout.json')))
            self.assertEqual({'position', 'orientation', 'slice', 'chunk'}, set(track_layout['route'][0]))
            self.assertEqual(len(track_layout['article_chunks']), len(self.data['articles']))
            ai_line = _read_json(next(f for f in result['files'] if f.endswith('/ai_line.json')))
            self.assertEqual(sum(len(line['points']) for line in ai_line['lines']), len(self.slices))
            fingerprints = {k: c['fingerprint'] for k, c in result['chunks'].items()}
            vertex = self.block.spatial_handles(self.data, 'terrain_vertex', [5])[0]
            self.move('terrain_vertex', vertex, (0, 0, 0.5))
            again = serializer.serialize_chunks(self.data, out, self.name, self.block, [chunk, sound_chunk, 5])
        self.assertNotEqual(again['chunks'][5]['fingerprint'], fingerprints[5])
        for k in {chunk, sound_chunk} - {5}:
            self.assertEqual(again['chunks'][k]['fingerprint'], fingerprints[k])

    def test_the_audio_scene_and_racing_line_its_sounds_and_lines_changed_are_saved_from_their_own_tabs(self):
        file_api = FileAPI(api=None)
        opened = file_api.open_file(self.track_path, update_recent_files=False)
        track_id = opened['name'] + '__data'
        for kind in ('sound', 'ai_line'):
            linked_id = self.block.spatial_edit_resource(track_id, kind)
            (_, block, data), _ = require_resource(linked_id)
            handle = block.spatial_handle(data, kind, '0')
            position = [handle['position'][0] + 1, handle['position'][1], handle['position'][2]]
            changes, _ = apply_spatial_moves(
                linked_id, block, data, kind, [{'id': '0', 'position': position, 'rotation': None}]
            )
            with mock.patch.object(ChangesService, 'ws_instance', mock.Mock()):
                ChangesService.append_changes(changes)
        with open(self.scene_path, 'rb') as f:
            scene_bytes = f.read()
        file_api.save_file(self.track_path)
        # saving the track writes the track only
        with open(self.scene_path, 'rb') as f:
            self.assertEqual(f.read(), scene_bytes)
        for path in (self.scene_path, self.line_path):
            file_api.open_file(path, update_recent_files=False)
            file_api.save_file(path)
        with open(self.scene_path, 'rb') as f:
            scene = Nfs5TrackScene().unpack_from_bytes(f.read())
        with open(os.path.join(TRACK_SAMPLES, 'skidpad_audio.scn'), 'rb') as f:
            original = Nfs5TrackScene().unpack_from_bytes(f.read())
        self.assertAlmostEqual(
            scene['audio_elements'][0]['position']['x'], original['audio_elements'][0]['position']['x'] + 1, places=5
        )
        with open(self.line_path, 'rb') as f:
            x = struct.unpack_from('<f', f.read(), 4)[0]
        with open(os.path.join(SAMPLES, 'nfs5', 'skidpad0.lsp'), 'rb') as f:
            self.assertAlmostEqual(x, struct.unpack_from('<f', f.read(), 4)[0] + 1, places=4)

    def test_the_race_objects_are_the_start_scenes_templates_placed_as_the_game_places_them(self):
        # the finish line FNSH of the game's point to point tracks, placed twice by a start scene of the forward race
        # (GEOM_ELEMENT version 1: position, rotation rows, the tag first of 6 ints), turned a quarter about y
        tag = struct.unpack('<i', b'FNSH')[0]
        places = [(10.0, 2.0, 30.0), (14.0, 2.0, 30.0)]
        quarter = '0 0 -1 0 1 0 1 0 0'
        with open(os.path.join(os.path.dirname(self.track_path), 'skidpad_fstart.scn'), 'w') as f:
            for x, y, z in places:
                f.write(f'GEOM_ELEMENT 1 {x} {y} {z} {quarter} {tag} 0 0 0 0 0\n')
        serializer = get_serializer(self.block, self.data)
        out = os.path.join(self.temp_dir.name, 'out')
        with mock.patch('traceback.print_exc'):
            result = serializer.serialize_chunks(self.data, out, self.name, self.block, [])
            layout = _read_json(next(f for f in result['files'] if f.endswith('race_objects.json')))
        self.assertIsNone(layout['backward'])
        forward = layout['forward']
        self.assertEqual(['FNSH', 'FNSH'], [o['tag'] for o in forward['objects']])
        self.assertEqual('template_FNSH', forward['objects'][0]['template'])
        self.assertEqual([list(p) for p in places], [o['position'] for o in forward['objects']])
        # the meshes of each place (export axes x, CRP z, CRP y, pivoted): the second the first moved by 4 m along x
        meshes = {}
        current = None
        with open(next(f for f in result['files'] if f.endswith('race_objects_forward.obj'))) as f:
            for line in f:
                if line.startswith('o '):
                    current = line.split()[1]
                    meshes[current] = []
                elif line.startswith('v '):
                    meshes[current].append([float(x) for x in line.split()[1:4]])
        names = list(meshes)
        half = len(names) // 2
        self.assertTrue(half > 0 and len(names) == 2 * half)
        for a, b in zip(names[:half], names[half:]):
            for first, second in zip(meshes[a], meshes[b]):
                self.assertAlmostEqual(second[0] - first[0], 4.0, places=3)
                self.assertAlmostEqual(second[1] - first[1], 0.0, places=3)
                self.assertAlmostEqual(second[2] - first[2], 0.0, places=3)
        # written once: again without building the collision worlds, again after the scene changed
        with mock.patch.object(type(serializer), '_track_collision_worlds', side_effect=AssertionError) as worlds:
            serializer.serialize_chunks(self.data, out, self.name, self.block, [])
            worlds.assert_not_called()
        with open(os.path.join(os.path.dirname(self.track_path), 'skidpad_fstart.scn'), 'a') as f:
            f.write('\n')
        with mock.patch.object(type(serializer), '_track_collision_worlds', return_value={}) as worlds:
            result = serializer.serialize_chunks(self.data, out, self.name, self.block, [])
            worlds.assert_called_once()
        layout = _read_json(next(f for f in result['files'] if f.endswith('race_objects.json')))
        self.assertIsNone(layout['forward'])


if __name__ == '__main__':
    unittest.main()
