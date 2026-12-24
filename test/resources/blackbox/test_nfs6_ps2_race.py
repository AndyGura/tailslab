import json
import math
import os
import struct
import tempfile
import unittest
from io import BytesIO

from library import require_file, require_resource
from library.loader import clear_file_cache, pin_file, unpin_file
from library.spatial_edit import apply_spatial_action, apply_spatial_moves
from library.utils.id import join_id
from resources.blackbox.maps import nfs6_ps2_race as race
from resources.blackbox.maps.nfs6_ps2 import Nfs6Ps2TrackBundle, Nfs6Ps2VisibleZones
from resources.blackbox.maps.nfsu_race import RouteSpline, top_chunk
from resources.eac.compressions.comp import CompCompression
from serializers.misc.world_props import read_prop_obj
from serializers import get_serializer

SAMPLES = os.path.join(os.path.dirname(__file__), '..', '..', 'samples')
# one mesh of TRACKB11.LZC, its textures, a scenery with two instances of the mesh and a track path (replaced here)
BUNDLE_SAMPLE = os.path.join(SAMPLES, 'NFS6PS2_TRACKB99.BUN')
# GLOBAL/GLOBALB.BUN's track settings (0x34201) with the car sample's GLOBALB (a texture pack: the loader takes it for
# a PS2 bundle)
GLOBALB_AI_SAMPLE = os.path.join(SAMPLES, 'NFS6PS2_GLOBALB_AI.BUN')
GLOBALB_SAMPLE = os.path.join(SAMPLES, 'nfs6_ps2_cars', 'GLOBAL', 'GLOBALB.BUN')

CENTRE = (0.0, -800.0)
RADIUS = 300.0
# the route's points (a point every 52 m)
POINTS = 36


def textures_bundle(name: str) -> bytes:
    """A track's textures file: a chunk bundle of one texture pack chunk, holding its name"""
    return struct.pack('<II', 0xB0300001, len(name)) + name.encode()


def _chunk(chunk_id: int, payload: bytes) -> bytes:
    return struct.pack('<II', chunk_id, len(payload)) + payload


def _top_chunks(raw: bytes):
    """(id, offset, end) of the top-level chunks of a bundle"""
    res, p = [], 0
    while p + 8 <= len(raw):
        chunk_id, length = struct.unpack_from('<II', raw, p)
        res.append((chunk_id, p, p + 8 + length))
        p += 8 + length
    return res


def _circle(radius: float, count: int, start_angle: float = 0.0, clockwise: bool = False):
    sign = -1 if clockwise else 1
    return [
        [
            CENTRE[0] + radius * math.cos(start_angle + sign * 2 * math.pi * i / count),
            CENTRE[1] + radius * math.sin(start_angle + sign * 2 * math.pi * i / count),
        ]
        for i in range(count)
    ]


def _track_paths(route, branch) -> bytes:
    """Path 0 (a loop: its closing point, a copy of its first one) and an open branch (`branch` points; start and end
    distances from the files' rules)"""
    spline = race.route_spline(route, True)
    branch_spline = race.route_spline(branch, False)
    start = float(spline.project([branch[0]])[0][0])
    end = float(spline.project([branch[-1]])[0][0])
    scale = (end - start) / branch_spline.length
    records = struct.pack(
        '<BBHHHfff2f2fI', 0, 1, 0, len(route), len(route), 0.0, spline.length, 1.0, *route[0], *route[-1], 0
    ) + struct.pack(
        '<BBHHHfff2f2fI',
        1,
        0,
        len(route) + 1,
        len(route) + 1 + len(branch),
        len(branch),
        start,
        end,
        scale,
        *branch[0],
        *branch[-1],
        0,
    )
    points = b''.join(struct.pack('<ffH3hf', *p, 0, -1, -1, -1, d) for p, d in zip(route, spline.distances))
    points += struct.pack('<ffH3hf', *route[0], 0, -1, -1, -1, 0.0)
    points += b''.join(
        struct.pack('<ffH3hf', *p, 1, -1, -1, -1, start + d * scale) for p, d in zip(branch, branch_spline.distances)
    )
    return _chunk(0x80034147, _chunk(0x34148, records) + _chunk(0x34149, points))


def _route(number: int, xy, z: float = 5.0, signpost_at: int = -1) -> bytes:
    """A route of 0x34121 through the points `xy`: lines 0..19 on an AI racer's route (offsets i x 0.5 m, speeds
    20 + i), none on a traffic route"""
    n = len(xy)
    header = struct.pack('<2IhhIIIIIff', 0, 0, 1, number, int(number >= 50), n, n, 1, 0, 0.0, 0.0)
    lines = b''.join(struct.pack('<If', 1 if number < 50 and i < 20 else 0, 999.0) + bytes(0x28) for i in range(21))
    xs, ys = [p[0] for p in xy], [p[1] for p in xy]
    record = header + lines + struct.pack('<4f', min(xs), min(ys), max(xs), max(ys))
    points = b''
    for i, (x, y) in enumerate(xy):
        nx, ny = xy[(i + 1) % n]
        gap = math.hypot(nx - x, ny - y)
        flags = (i if i == signpost_at else 0xFF) | 0x8000
        offsets = [round(i * 0.5 * 256) if number < 50 else 0 for i in range(20)] + [0]
        speeds = [20 + i if number < 50 else 60 for i in range(20)]
        points += struct.pack(
            '<3f2f6fI', x, y, z, (nx - x) / gap, (ny - y) / gap, gap, 10.0, -10.0, 0.0, 0.0, 0.0, flags
        )
        points += struct.pack('<21h20BBB', *offsets, *speeds, 0, number)
    return record + points


def _marker(name_hash: int, index: int, x: float, y: float) -> bytes:
    return struct.pack('<2IIi2f', 0, 0, name_hash, index, x, y)


def _ground_polygon(xs, ys, z: float) -> bytes:
    return (
        struct.pack('<BBBBhh', 0, 0xE4, 1, 0x10, int(z), -1)
        + struct.pack('<4h', *(round(x * 8) for x in xs))
        + struct.pack('<4h', *(round(y * 8) for y in ys))
        + struct.pack('<4h', *[0] * 4)
    )


def _track_info(record: bytes) -> bytes:
    return _chunk(0x34200, record)


def _visible_zone(number: int, sections, points) -> bytes:
    """A 0x120-byte `Nfs6Ps2VisibleZone`: run time links and debug slot as the files have them, `sections` and the
    polygon `points` ((x, y)), the rest 0"""
    return (
        struct.pack('<IIiffI', 0x899400, 0x12F47C, number, 1.5, 2.5, 55)
        + struct.pack('<I64h', len(sections), *sections, *[0] * (64 - len(sections)))
        + struct.pack('<I', len(points))
        + b''.join(struct.pack('<ff', x, y) for x, y in points)
        + bytes(8 * (16 - len(points)))
    )


class TestNfs6Ps2Race(unittest.TestCase):
    """An NFS Hot Pursuit 2 PS2 track TRACKS/TRACKB11.LZC (COMP) made of the TRACKB99 sample's mesh and scenery (an
    instance drawn in forward races only), a loop route of 12 points around a circle with a branch, an AI racer's route
    with a signpost and two traffic lanes along it, start grids, timing lines and a ground polygon under the west half;
    its route edited (`Nfs6Ps2TrackBundle`'s `route_point` kind, resources/blackbox/maps/nfs6_ps2_race.py) and saved as
    track 12"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        tracks = os.path.join(self.temp_dir.name, 'TRACKS')
        global_dir = os.path.join(self.temp_dir.name, 'GLOBAL')
        os.makedirs(tracks)
        os.makedirs(global_dir)
        with open(GLOBALB_AI_SAMPLE, 'rb') as f:
            ai = f.read()
        infos = next(ai[start:end] for chunk_id, start, end in _top_chunks(ai) if chunk_id == 0x34201)
        with open(GLOBALB_SAMPLE, 'rb') as f:
            globalb = f.read()
        with open(os.path.join(global_dir, 'GLOBALB.BUN'), 'wb') as f:
            f.write(globalb + infos)
        self.infos = infos

        with open(BUNDLE_SAMPLE, 'rb') as f:
            sample = f.read()
        kept = b''.join(sample[start:end] for chunk_id, start, end in _top_chunks(sample) if chunk_id != 0x80034147)
        self.route = _circle(RADIUS, POINTS)
        self.branch = _circle(220.0, 20, math.radians(30))[:5]
        ai_line = _circle(RADIUS - 4, 94)
        # the backward start line 70 m before the forward one
        backward = _circle(RADIUS, 1, 2 * math.pi * 2 / POINTS - 70.0 / RADIUS)[0]
        markers = [
            _marker(race.FORWARD_START_LINE, 0, *self.route[2]),
            _marker(race.BACKWARD_START_LINE, 0, *backward),
            _marker(race.SPLIT_TIME_BOUNDARY_1, 0, *self.route[12]),
            _marker(race.SPLIT_TIME_BOUNDARY_2, 0, *self.route[24]),
            *[_marker(race.FORWARD_STARTING_POSITION, i, *self.route[0]) for i in range(8)],
            *[_marker(race.BACKWARD_STARTING_POSITION, i, *self.route[0]) for i in range(8)],
            _marker(0x12345678, 0, 0.0, 0.0),
        ]
        # the track's settings: record 11 of GLOBALB
        record_11 = infos[8 + 10 * 0xA4 : 8 + 11 * 0xA4]
        bundle = (
            kept
            + _track_paths(self.route, self.branch)
            + _chunk(0x34146, b''.join(markers))
            + _chunk(
                0x34121,
                _route(1, ai_line, signpost_at=10)
                + _route(50, _circle(RADIUS + 4, 94))
                + _route(60, _circle(RADIUS + 8, 94, clockwise=True)),
            )
            + _chunk(0x34122, struct.pack('<BBHfI', 1, 2, 3, 0.0, 0))
            + _chunk(
                0x34132,
                _ground_polygon([-400.0, 10.0, 10.0, -400.0], [-1200.0, -1200.0, -400.0, -400.0], 2.0),
            )
            + _track_info(record_11)
            # the visible zone of section 7 (the sample's scenery) around the origin, another one far away listing none
            + _chunk(
                0x34106,
                _visible_zone(7, [7, 120], [(-50.0, -50.0), (50.0, -50.0), (50.0, 50.0), (-50.0, 50.0)])
                + _visible_zone(8, [], [(1000.0, 1000.0), (1100.0, 1000.0), (1100.0, 1100.0)]),
            )
        )
        self.bundle_raw = bundle
        compressed = CompCompression().compress(BytesIO(bundle), len(bundle))
        self.path = os.path.join(tracks, 'TRACKB11.LZC')
        with open(self.path, 'wb') as f:
            f.write(compressed)
        self.file_id, _, _ = require_file(self.path)
        self.bundle_id = join_id(self.file_id, 'data')
        (_, self.block, self.data), _ = require_resource(self.bundle_id)
        # the scenery's first instance drawn in forward races only
        scenery = next(c['data'] for c in self.data['chunks'] if c['data'].get('chunk_id') == 0x80034100)
        instances = next(s['data'] for s in scenery['sub_chunks'] if s['data'].get('chunk_id') == 0x34103)
        instances['instances'][0]['flags'] |= race.FORWARD_ONLY

    def tearDown(self):
        clear_file_cache(self.path)
        self.temp_dir.cleanup()

    def chunk(self, chunk_id: int) -> dict:
        return self.data['chunks'][top_chunk(self.data, chunk_id)]['data']

    def paths(self):
        paths = self.chunk(race.TRACK_PATHS_CHUNK)
        return paths['sub_chunks'][0]['data']['paths'], paths['sub_chunks'][1]['data']['points']

    def markers(self, name_hash: int):
        return [m for m in self.chunk(race.POSITION_MARKERS_CHUNK)['markers'] if m['name_hash'] == name_hash]

    def test_track_should_be_read_as_a_route_editable_track_bundle(self):
        self.assertIsInstance(self.block, Nfs6Ps2TrackBundle)
        self.assertIn('route_point', [k['kind'] for k in self.block.schema['spatial_edit']])
        points, closed = race.nfs6_ps2_route(self.data)
        self.assertTrue(closed)
        self.assertEqual(len(points), POINTS)
        self.assertEqual(race.track_number(self.data), 11)
        handles = self.block.spatial_handles(self.data, 'route_point')
        self.assertEqual([h['id'] for h in handles], [str(i) for i in range(POINTS)])
        # over the ground polygon (2 m) on the west half, the AI routes' height (5 m) on the east one
        self.assertAlmostEqual(handles[18]['position'][2], 2.5, delta=0.01)
        self.assertAlmostEqual(handles[0]['position'][2], 5.5, delta=0.01)

    def test_quick_spline_should_give_the_route_distance_of_a_position(self):
        paths = race.TrackPaths(*self.paths())
        spline = RouteSpline(self.route, True, ends='extrapolated', steps=race.SPLINE_STEPS)
        self.assertAlmostEqual(paths.splines[0].length, spline.length, delta=1e-3)
        coordinate = race.Coordinate(paths)
        # a point 3 m outside a route point: its arc length
        angle = 2 * math.pi * 20 / POINTS
        distance = coordinate.update((CENTRE[0] + 303 * math.cos(angle), CENTRE[1] + 303 * math.sin(angle)))
        self.assertAlmostEqual(distance, spline.distances[20], delta=0.1)

    def test_route_values_should_make_again_what_the_files_derive_from_the_route(self):
        points, closed = race.nfs6_ps2_route(self.data)
        values, records, path_points = race.track_path_values(self.data, points, closed)
        spline = race.route_spline(points, closed)
        self.assertEqual([p['distance'] for p in path_points[:POINTS]], [race.float32(d) for d in spline.distances])
        self.assertAlmostEqual(records[0]['end_distance'], spline.length, delta=0.01)
        # the closing point: a copy of the first one
        self.assertEqual(path_points[POINTS]['x'], path_points[0]['x'])
        self.assertEqual(path_points[POINTS]['distance'], 0.0)
        # the branch unchanged: its start, end, scale and point distances as stored
        old_records, old_points = self.paths()
        for key in ('start_distance', 'end_distance', 'scale', 'first_point', 'end_point'):
            self.assertAlmostEqual(records[1][key], old_records[1][key], delta=0.01)
        first = POINTS + 1
        for new, old in zip(path_points[first:], old_points[first:]):
            self.assertAlmostEqual(new['distance'], old['distance'], delta=0.01)
        # near points: the three nearest points of the other path
        nearest_branch = sorted(
            range(first, first + 5), key=lambda k: math.dist(points[2], [path_points[k]['x'], path_points[k]['y']])
        )[:3]
        self.assertEqual(path_points[2]['near_points'], nearest_branch)
        self.assertTrue(all(0 <= n < POINTS for n in path_points[first]['near_points']))
        self.assertEqual(path_points[POINTS]['near_points'], path_points[0]['near_points'])
        # the routes' distances: the coordinate walked along them, increasing along the AI's route (from the route's
        # first point around the loop), the files' kept
        routes = self.chunk(race.ROUTES_CHUNK)['routes']
        ai = race.route_point_distances(routes, records, path_points)[0]
        self.assertTrue(all(b > a for a, b in zip(ai, ai[1:])))

    def test_moved_route_point_should_make_the_race_again_as_one_change(self):
        records, points = self.paths()
        old_branch = dict(records[1])
        line = self.markers(race.FORWARD_START_LINE)[0]['position']
        handle = self.block.spatial_handle(self.data, 'route_point', '7')
        target = [handle['position'][0] - 30.0, handle['position'][1] + 10.0, handle['position'][2]]
        changes, moved = apply_spatial_moves(
            self.bundle_id, self.block, self.data, 'route_point', [{'id': '7', 'position': target}]
        )
        self.assertTrue(changes)
        self.assertAlmostEqual(moved[0]['position'][0], target[0], delta=0.01)
        route, _ = race.nfs6_ps2_route(self.data)
        self.assertAlmostEqual(route[7][0], target[0], delta=0.01)
        records, points = self.paths()
        spline = race.route_spline(route, True)
        self.assertAlmostEqual(records[0]['end_distance'], spline.length, delta=0.01)
        # the branch's start (before the moved point) where it was, its end moved with the route
        self.assertAlmostEqual(records[1]['start_distance'], old_branch['start_distance'], delta=0.5)
        # the AI's route distances walked again
        routes = self.chunk(race.ROUTES_CHUNK)['routes']
        expected = race.route_point_distances(routes, records, points)
        self.assertEqual([p['distance'] for p in routes[0]['points']], [race.float32(d) for d in expected[0]])
        # the grids made again behind the start line, kept where it was; the splits kept; other markers kept
        self.assertEqual(sorted(m['index'] for m in self.markers(race.FORWARD_STARTING_POSITION)), list(range(8)))
        self.assertEqual(len(self.markers(race.BACKWARD_STARTING_POSITION)), 8)
        new_line = self.markers(race.FORWARD_START_LINE)[0]['position']
        self.assertLess(math.dist([line['x'], line['y']], [new_line['x'], new_line['y']]), 1.0)
        split = self.markers(race.SPLIT_TIME_BOUNDARY_1)[0]['position']
        self.assertLess(math.dist(self.route[12], [split['x'], split['y']]), 1.0)
        self.assertEqual(len(self.markers(0x12345678)), 1)
        # the backward start line kept where it was: 70 m before the forward one
        lines = race.route_lines(self.data)
        self.assertAlmostEqual((lines.start - lines.backward_start) % spline.length, 70.0, delta=1.0)
        grid = self.markers(race.FORWARD_STARTING_POSITION)
        arcs, gaps = spline.project([[m['position']['x'], m['position']['y']] for m in grid])
        behind = sorted((lines.start - a) % spline.length for a in arcs)
        self.assertAlmostEqual(behind[0], race.GRID_FIRST, delta=0.5)
        self.assertAlmostEqual(behind[-1], race.GRID_FIRST + race.GRID_SPACING * 7, delta=0.5)
        self.assertTrue(all(abs(g - race.GRID_SIDE) < 0.5 for g in gaps))

    def test_route_actions_should_add_delete_close_and_start(self):
        _, result = apply_spatial_action(
            self.bundle_id, self.block, self.data, 'route_point', 'insert', {'after': 2, 'position': [250.0, -600.0, 0]}
        )
        self.assertEqual(result['ids'], ['3'])
        self.assertEqual(len(race.nfs6_ps2_route(self.data)[0]), POINTS + 1)
        apply_spatial_action(self.bundle_id, self.block, self.data, 'route_point', 'delete', {'ids': ['3', '4']})
        self.assertEqual(len(race.nfs6_ps2_route(self.data)[0]), POINTS - 1)
        apply_spatial_action(self.bundle_id, self.block, self.data, 'route_point', 'close', {'closed': False})
        records, points = self.paths()
        self.assertEqual(records[0]['is_closed'], 0)
        # no closing point: the branch right after the route's points
        self.assertEqual(records[1]['first_point'], POINTS - 1)
        self.assertEqual(len(self.markers(race.FORWARD_FINISH_LINE)), 1)
        self.assertEqual(len(self.markers(race.BACKWARD_FINISH_LINE)), 1)
        lines = race.route_lines(self.data)
        self.assertGreaterEqual(lines.start, race.LINE_RULES.min_open_start - 0.5)
        apply_spatial_action(self.bundle_id, self.block, self.data, 'route_point', 'start', {'id': '4'})
        distances = race.route_spline(*race.nfs6_ps2_route(self.data)).distances
        self.assertAlmostEqual(race.route_lines(self.data).start, distances[4], delta=0.5)

    def test_reverse_should_make_the_backward_race_the_forward_one(self):
        old_route, _ = race.nfs6_ps2_route(self.data)
        old_ai = [dict(p) for p in self.chunk(race.ROUTES_CHUNK)['routes'][0]['points']]
        old_backward_line = self.markers(race.BACKWARD_START_LINE)[0]['position']
        apply_spatial_action(self.bundle_id, self.block, self.data, 'route_point', 'reverse', {})
        route, closed = race.nfs6_ps2_route(self.data)
        self.assertEqual(route, [old_route[0], *old_route[:0:-1]])
        routes = self.chunk(race.ROUTES_CHUNK)['routes']
        ai = routes[0]['points']
        # the AI's route turned around, its points at the ends of their segments, the line halves swapped
        n = len(ai)
        self.assertAlmostEqual(ai[0]['position']['x'], old_ai[0]['position']['x'], delta=0.01)
        self.assertAlmostEqual(ai[1]['position']['x'], old_ai[n - 1]['position']['x'], delta=0.01)
        self.assertAlmostEqual(ai[1]['direction']['x'], -old_ai[n - 2]['direction']['x'], delta=1e-6)
        self.assertEqual(ai[0]['line_offsets'][:10], old_ai[0]['line_offsets'][10:20])
        self.assertEqual(routes[0]['flags'], 3)
        # the traffic's lanes kept
        self.assertEqual(
            routes[1]['points'][0]['position'], self.chunk(race.ROUTES_CHUNK)['routes'][1]['points'][0]['position']
        )
        distances = [p['distance'] for p in ai]
        self.assertTrue(all(b > a for a, b in zip(distances, distances[1:])))
        # the signpost onto the AI's route at its turned point, for the other direction
        signpost = self.chunk(race.SIGNPOSTS_CHUNK)['signposts'][0]
        self.assertEqual((signpost['point'], signpost['kind']), (n - 1 - 3, 2 | 0x08))
        # the forward start line where the backward one was; the objects of the forward race drawn in the backward one
        line = self.markers(race.FORWARD_START_LINE)[0]['position']
        self.assertLess(math.dist([line['x'], line['y']], [old_backward_line['x'], old_backward_line['y']]), 2.0)
        scenery = next(c['data'] for c in self.data['chunks'] if c['data'].get('chunk_id') == 0x80034100)
        instances = next(s['data'] for s in scenery['sub_chunks'] if s['data'].get('chunk_id') == 0x34103)
        self.assertEqual(instances['instances'][0]['flags'] & 0xC, race.BACKWARD_ONLY)

    def test_route_file_should_tell_the_points_off_the_ground_and_the_lanes(self):
        route = race.nfs6_ps2_route_json(self.data)
        self.assertEqual(route['race'], 11)
        self.assertTrue(route['closed'])
        # the east half (x > 0) off the ground polygon
        self.assertEqual(route['off_ground'], [i for i, p in enumerate(self.route) if p[0] > 10.0])
        self.assertEqual([lane['number'] for lane in route['lanes']], [1, 50, 60])
        self.assertEqual([lane['traffic'] for lane in route['lanes']], [False, True, True])
        names = {m['name'] for m in route['markers']}
        self.assertIn('ForwardStartingPosition', names)
        self.assertEqual(len(route['spline'][0]), 3)

    def test_track_should_be_saved_as_another_track_of_its_location(self):
        for name in ('TEX11TRACK.BIN', 'TEX11LOCATION.BIN'):
            with open(os.path.join(os.path.dirname(self.path), name), 'wb') as f:
                f.write(textures_bundle(name))
        slots = self.block.track_slots(self.data, self.bundle_id)
        # the circuits of location 1 (GLOBALB: 13 and 16 are point to point)
        self.assertEqual([s['race'] for s in slots], [11, 12, 14, 15])
        self.assertEqual(slots[1]['name'], 'National Forest T12')
        self.assertTrue(slots[0]['current'])
        self.assertFalse(slots[1]['exists'])
        handle = self.block.spatial_handle(self.data, 'route_point', '7')
        apply_spatial_moves(
            self.bundle_id,
            self.block,
            self.data,
            'route_point',
            [{'id': '7', 'position': [handle['position'][0] - 30.0, handle['position'][1], 0.0]}],
        )
        files = self.block.save_track(self.data, self.bundle_id, 12)
        self.assertEqual(
            sorted(os.path.basename(f) for f in files), ['TEX12LOCATION.BIN', 'TEX12TRACK.BIN', 'TRACKB12.LZC']
        )
        with self.assertRaises(ValueError):
            self.block.save_track(self.data, self.bundle_id, 11)
        saved_path = os.path.join(os.path.dirname(self.path), 'TRACKB12.LZC')
        with open(saved_path, 'rb') as f:
            self.assertEqual(f.read(4), b'COMP')
        _, block, data = require_file(saved_path)
        saved = data['data']
        self.assertEqual(race.nfs6_ps2_route(saved), race.nfs6_ps2_route(self.data))
        self.assertEqual(race.track_number(saved), 12)
        info = saved['chunks'][top_chunk(saved, race.THIS_TRACK_INFO_CHUNK)]['data']['track']
        self.assertEqual(info['name'], 'National Forest T12')
        # the opened track's textures as the track's
        with open(os.path.join(os.path.dirname(self.path), 'TEX12TRACK.BIN'), 'rb') as f:
            self.assertEqual(f.read(), textures_bundle('TEX11TRACK.BIN'))
        clear_file_cache(saved_path)

    def test_track_with_its_textures_open_in_a_tab_should_be_written_none(self):
        folder = os.path.dirname(self.path)
        for name in ('TEX11TRACK.BIN', 'TEX11LOCATION.BIN', 'TEX12LOCATION.BIN'):
            with open(os.path.join(folder, name), 'wb') as f:
                f.write(textures_bundle(name))
        textures = os.path.join(folder, 'TEX12LOCATION.BIN')
        pin_file(textures)
        try:
            with self.assertRaisesRegex(Exception, 'open in a tab'):
                self.block.save_track(self.data, self.bundle_id, 12)
        finally:
            unpin_file(textures)
        self.assertFalse(os.path.exists(os.path.join(folder, 'TRACKB12.LZC')))
        self.assertFalse(os.path.exists(os.path.join(folder, 'TEX12TRACK.BIN')))

    def test_viewer_export_should_write_no_chunk_again_after_a_route_edit(self):
        serializer = get_serializer(self.block, self.data)
        out = os.path.join(self.temp_dir.name, 'out')
        result = serializer.serialize_chunks(self.data, out, self.bundle_id, self.block, [0])
        self.assertEqual(result['chunk_count'], 1)
        names = [os.path.basename(f) for f in result['files']]
        for name in (
            'world_layout.json',
            'race_objects.json',
            'race_route.json',
            'track_route.json',
            'race_ground.json',
        ):
            self.assertIn(name, names)
        fingerprint = result['chunks'][0]['fingerprint']
        obj = next(f for f in result['chunks'][0]['files'] if f.endswith(os.path.join('sections', 'Section_7.json')))
        written = os.path.getmtime(obj)
        # the layout and route files are written again only when the data changed: the viewer asks for chunks and
        # meshes a few at a time
        route_file = next(f for f in result['files'] if f.endswith('race_route.json'))
        route_written = os.stat(route_file).st_mtime_ns
        serializer.serialize_chunks(self.data, out, self.bundle_id, self.block, [0])
        serializer.serialize_preview_asset(self.data, out, self.bundle_id, self.block, 'meshes', {'keys': []})
        self.assertEqual(os.stat(route_file).st_mtime_ns, route_written)
        handle = self.block.spatial_handle(self.data, 'route_point', '7')
        apply_spatial_moves(
            self.bundle_id,
            self.block,
            self.data,
            'route_point',
            [{'id': '7', 'position': [handle['position'][0] - 30.0, handle['position'][1], 0.0]}],
        )
        result = serializer.serialize_chunks(self.data, out, self.bundle_id, self.block, [0])
        self.assertEqual(result['chunks'][0]['fingerprint'], fingerprint)
        self.assertEqual(os.path.getmtime(obj), written)
        with open(next(f for f in result['files'] if f.endswith('race_route.json'))) as f:
            route = json.load(f)
        self.assertAlmostEqual(route['points'][7][0], handle['position'][0] - 30.0, delta=0.01)

    def test_visible_zones_should_be_read_and_written_back(self):
        chunk = next(c['data'] for c in self.data['chunks'] if c['data'].get('chunk_id') == 0x34106)
        zones = chunk['zones']
        self.assertEqual([z['number'] for z in zones], [7, 8])
        self.assertEqual(zones[0]['sections'][: zones[0]['num_sections']], [7, 120])
        self.assertEqual(zones[1]['num_points'], 3)
        raw = next(
            self.bundle_raw[start:end] for chunk_id, start, end in _top_chunks(self.bundle_raw) if chunk_id == 0x34106
        )
        self.assertEqual(Nfs6Ps2VisibleZones().pack(chunk), raw)

    def test_viewer_export_should_be_the_worlds_format_with_the_zones_levels_and_facades(self):
        serializer = get_serializer(self.block, self.data)
        out = os.path.join(self.temp_dir.name, 'out')
        result = serializer.serialize_chunks(self.data, out, self.bundle_id, self.block, [0])
        with open(os.path.join(out, 'world_layout.json')) as f:
            layout = json.load(f)
        self.assertEqual(layout['game'], 'nfs6_ps2')
        self.assertEqual([c['name'] for c in layout['chunks']], ['Section 7'])
        # the zone of section 7 lists its chunk (section 120 has none), the other one none; section 7 is drawn outside
        # every zone (below 100), none in every zone (90..99)
        self.assertEqual(
            [(z['number'], z['visible'], len(z['boundary'])) for z in layout['zones']], [(7, [0], 4), (8, [], 3)]
        )
        self.assertEqual((layout['outside'], layout['always']), ([0], []))
        with open(result['chunks'][0]['files'][0]) as f:
            section = json.load(f)
        objects = section['objects']
        self.assertEqual([o['props'] for o in objects], [['XS_15FT_S1_00', None, None]] * 2)
        self.assertEqual(objects[0]['pixels'], [16, 0, 0])
        self.assertEqual(objects[0]['facades'], [0, 0, 0])
        # the first instance drawn in forward races only, the race objects' directions
        self.assertEqual([o['flags'] & race.FORWARD_ONLY for o in objects], [race.FORWARD_ONLY, 0])
        with open(os.path.join(out, 'race_objects.json')) as f:
            directions = json.load(f)
        self.assertEqual(len(directions['forward']['objects']), 1)
        self.assertIsNone(directions['backward'])
        # the instances 5 m apart, relative to the chunk's centre
        self.assertAlmostEqual(objects[1]['position'][0] - objects[0]['position'][0], 5.0)
        # the prop of the mesh, its key the mesh id
        prop = section['props']['XS_15FT_S1_00']
        self.assertEqual((prop['key'], prop['name']), ('0d33644b', 'XS_15FT_S1_00'))
        files = serializer.serialize_preview_asset(
            self.data, out, self.bundle_id, self.block, 'meshes', {'keys': ['XS_15FT_S1_00', 'nothing']}
        )
        self.assertEqual(sorted(os.path.basename(f) for f in files), ['geometry.obj', 'material.mtl', 'model.json'])
        with open(next(f for f in files if f.endswith('model.json'))) as f:
            mesh = json.load(f)
        self.assertEqual((mesh['game'], mesh['key']), ('nfs6_ps2', '0d33644b'))
        self.assertTrue(mesh['parts'])
        for part in mesh['parts']:
            self.assertEqual(part['effect'], 'world')
            self.assertIn(part['blend'], ('none', 'alpha', 'additive'))
        positions, colors, uvs, normals, parts = read_prop_obj(next(f for f in files if f.endswith('geometry.obj')))
        # no VU1 pass: no normals
        self.assertEqual((len(positions), len(colors), len(uvs), normals), (mesh['vertices'],) * 3 + (None,))
        self.assertEqual([p[0] for p in parts], [p['object'] for p in mesh['parts']])
        self.assertEqual(sum(len(p[2]) for p in parts), mesh['triangles'])


class TestNfs6Ps2Splits(unittest.TestCase):
    def test_loop_splits_should_be_at_thirds_of_the_lap_from_the_start_line(self):
        points = [[100 * math.cos(a * math.pi / 6), 100 * math.sin(a * math.pi / 6)] for a in range(12)]
        spline = race.route_spline(points, True)
        start = spline.length / 2
        lines = race.RouteLines(spline, start, None, start - 72.5)
        splits = race.default_splits(spline, lines)
        self.assertAlmostEqual(splits[0], start + spline.length / 3, places=3)
        self.assertAlmostEqual(splits[1], start + spline.length * 2 / 3, places=3)


if __name__ == '__main__':
    unittest.main()
