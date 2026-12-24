import json
import math
import os
import struct
import tempfile
import unittest
from io import BytesIO

from library import require_file, require_resource
from library.changes_service import ChangesService
from library.loader import clear_file_cache, pin_file, unpin_file
from library.spatial_edit import apply_spatial_action, apply_spatial_moves
from library.utils.id import join_id
from resources.blackbox.maps import nfsu_race
from resources.blackbox.maps.nfsu import NfsuChunkBundle, NfsuTrackBundle
from resources.eac.compressions.jdlz import JdlzCompression
from serializers import get_serializer

SAMPLES = os.path.join(os.path.dirname(__file__), '..', '..', 'samples')
# section B36 of NFSU TRACKS/STREAML1RA.BUN (a scenery with 22 objects, their meshes and textures)
SECTION_SAMPLE = os.path.join(SAMPLES, 'NFSU_B36.BUN')
# the track paths (0x80034147: the route of 11 points, a loop, and 10 zones) and the roads (0x34121) of TRACKB1301.lzc
PATHS_SAMPLE = os.path.join(SAMPLES, 'NFSU_TRACKB1301_PATHS.BUN')
# a race's textures file: a chunk bundle (a texture pack chunk), saved with the race as it is
RACE_TEXTURES = struct.pack('<II', 0xB3300000, 21) + b'textures of race 1001'

B1 = 201


def _chunk(chunk_id: int, payload: bytes) -> bytes:
    return struct.pack('<II', chunk_id, len(payload)) + payload


def _aligned(chunk_id: int, payload: bytes, offset: int) -> bytes:
    """A chunk at `offset` of the bundle whose payload starts 16-byte aligned after 0x11 filler"""
    return _chunk(chunk_id, b'\x11' * (-(offset + 8) % 16) + payload)


def _marker(name_hash: int, index: int, x: float, y: float, heading: int) -> bytes:
    return struct.pack('<IIIi3ffH', 11, 11, name_hash, index, x, y, 10.0, 0.0, heading) + bytes(14)


def _ground_polygon(xs, ys, z: float, flags: int = 0x10) -> bytes:
    """A ground polygon of 0x34132 (TrackPolygon): a quad, x / y in 1/8 m, heights in 1/256 m over its base"""
    return (
        struct.pack('<BBBBhh', 0, 0xE4, 1, flags, int(z), -1)
        + struct.pack('<4h', *(round(x * 8) for x in xs))
        + struct.pack('<4h', *(round(y * 8) for y in ys))
        + struct.pack('<4h', *[round((z - int(z)) * 256)] * 4)
    )


def _track_info(number: int, name: str) -> bytes:
    return (
        name.encode().ljust(32, b'\0')
        + f'Location1\\Track_{number}'.encode().ljust(76, b'\0')
        + struct.pack('<h', number)
        + bytes(0xFC - 0x6E)
    )


class TestNfsuRace(unittest.TestCase):
    """An NFSU race bundle TRACKS/TRACKB1001.lzc (JDLZ) made of TRACKB1301's track paths and roads, a streaming
    sections table of one section (B36 of the city, renumbered B1), B1's boundary and the race's lists, start grid
    markers and a ground polygon covering the route but its west end; the race's route edited
    (`BlackBoxWorldSpatialEditable`'s `route_point` kind, resources/blackbox/maps/nfsu_race.py) and saved as race 1002"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        tracks = os.path.join(self.temp_dir.name, 'TRACKS')
        global_dir = os.path.join(self.temp_dir.name, 'GLOBAL')
        os.makedirs(tracks)
        os.makedirs(global_dir)
        with open(SECTION_SAMPLE, 'rb') as f:
            section = bytearray(f.read())
        struct.pack_into('<i', section, 124, B1)
        self.stream_path = os.path.join(tracks, 'STREAML1RA.BUN')
        with open(self.stream_path, 'wb') as f:
            f.write(section)
        table = b'B1'.ljust(8, b'\0') + struct.pack('<IIIIIII', B1 | 0x10000, 0, 1, 0, len(section), len(section), 0)
        table += bytes(20)
        square = [(-200.0, -1450.0), (0.0, -1450.0), (0.0, -1350.0), (-200.0, -1350.0)]
        boundary = struct.pack('<IIhh', 11, 11, B1, 4) + b''.join(struct.pack('<2f', *p) for p in square) + bytes(96)
        visible_list = struct.pack('<IIhHIi', 11, 11, B1, 0, 0, 1) + struct.pack('<64h', B1, *[0] * 63)
        race_list = struct.pack('<IIii', 11, 11, 1001, 1) + struct.pack('<128h', B1, *[0] * 127)
        race_loaded = struct.pack('<IIii', 11, 11, 1001, 1) + struct.pack('<8h', 2601, *[0] * 7)
        visible = _chunk(
            0x80034150,
            _chunk(0x34151, boundary)
            + _chunk(0x34152, visible_list)
            + _chunk(0x34153, race_list)
            + _chunk(0x34154, race_loaded),
        )
        with open(PATHS_SAMPLE, 'rb') as f:
            paths = f.read()
        bundle = _chunk(0x34107, table) + visible + paths
        # the start line and grid at the route's first point, a marker of another name kept as it is
        markers = b''.join(
            [
                _marker(nfsu_race.FORWARD_START_LINE, 0, -150.0, -1430.0, 0),
                *[_marker(nfsu_race.FORWARD_STARTING_POSITION, i, -155.0, -1430.0, 0x4000) for i in range(8)],
                _marker(0x12345678, 0, -100.0, -1400.0, 0),
            ]
        )
        bundle += _aligned(0x34146, markers, len(bundle))
        # the ground: one quad over the route but its points west of x = -150
        self.ground = (-150.0, 0.0, -1450.0, -1350.0)
        bundle += _aligned(0x34130, bytes(8), len(bundle))
        bundle += _aligned(0x34131, struct.pack('<2f2i', 999999.0, 999999.0, 0, 1), len(bundle))
        bundle += _chunk(0x34132, _ground_polygon([-150, 0, 0, -150], [-1450, -1450, -1350, -1350], 10.0))
        bundle += _chunk(0x34133, struct.pack('<H', 0))
        # the bounds of the ground: x, y of the polygons, z -127..127 as in every race
        bundle += _aligned(0x34134, struct.pack('<8f', -150.0, -1450.0, -127.0, 0, 0.0, -1350.0, 127.0, 0), len(bundle))
        self.bundle_bytes = bundle
        self.bundle_path = os.path.join(tracks, 'TRACKB1001.lzc')
        with open(self.bundle_path, 'wb') as f:
            f.write(JdlzCompression().compress(BytesIO(bundle), len(bundle)))
        self.textures_path = os.path.join(tracks, 'TEX1001TRACK.BIN')
        with open(self.textures_path, 'wb') as f:
            f.write(RACE_TEXTURES)
        infos = b''.join(_track_info(n, name) for n, name in [(1001, 'CT1'), (1002, 'CT2'), (1101, 'SP1')])
        with open(os.path.join(global_dir, 'GLOBALB.BUN'), 'wb') as f:
            # and the race messages 0x34a07: a drift message, one of every race type
            messages = struct.pack('<I3BB5f4x', 1, 0, 0, 0, 4, 0, 0, 0, 0, 100) + struct.pack(
                '<I3BB5f4x', 2, 1, 1, 0, 15, 0, 0, 0, 0, 500
            )
            infos_chunk = _chunk(0x34201, infos)
            f.write(infos_chunk + _aligned(0x34A07, messages, len(infos_chunk)))
        self.file_id, _, _ = require_file(self.bundle_path)
        self.bundle_id = join_id(self.file_id, 'data')
        (_, self.block, self.data), _ = require_resource(self.bundle_id)
        self.block.spatial_edit_resource(self.bundle_id, 'route_point')

    def tearDown(self):
        ChangesService.clear()
        for name in os.listdir(os.path.join(self.temp_dir.name, 'TRACKS')):
            clear_file_cache(os.path.join(self.temp_dir.name, 'TRACKS', name))
        clear_file_cache(os.path.join(self.temp_dir.name, 'GLOBAL', 'GLOBALB.BUN'))
        self.temp_dir.cleanup()

    def route(self):
        return nfsu_race.nfsu_route(self.data)

    def chunk(self, chunk_id):
        return self.data['chunks'][nfsu_race.top_chunk(self.data, chunk_id)]['data']

    def stored_points(self):
        paths = self.chunk(nfsu_race.TRACK_PATHS_CHUNK)
        return paths['sub_chunks'][nfsu_race.sub_chunk(paths, nfsu_race.TRACK_PATH_POINTS_CHUNK)]['data']['points']

    def record(self):
        paths = self.chunk(nfsu_race.TRACK_PATHS_CHUNK)
        return paths['sub_chunks'][nfsu_race.sub_chunk(paths, nfsu_race.TRACK_PATH_RECORDS_CHUNK)]['data']['paths'][0]

    def markers(self, name_hash):
        return [m for m in self.chunk(nfsu_race.POSITION_MARKERS_CHUNK)['markers'] if m['name_hash'] == name_hash]

    def action(self, action, **args):
        return apply_spatial_action(self.bundle_id, self.block, self.data, 'route_point', action, args)

    def test_race_chunks_should_be_read_and_written_back(self):
        self.assertIsInstance(self.block, NfsuTrackBundle)
        self.assertEqual(len(self.chunk(nfsu_race.POSITION_MARKERS_CHUNK)['markers']), 10)
        self.assertEqual(self.chunk(nfsu_race.GROUND_POLYGONS_CHUNK)['polygons'][0]['x'], [-150.0, 0.0, 0.0, -150.0])
        self.assertEqual(self.chunk(0x34131)['squares'][0]['centre']['x'], 999999.0)
        self.assertEqual(self.chunk(0x34134)['maximum'], {'x': 0.0, 'y': -1350.0, 'z': 127.0})
        paths = self.chunk(nfsu_race.TRACK_PATHS_CHUNK)
        zones = paths['sub_chunks'][nfsu_race.sub_chunk(paths, nfsu_race.TRACK_PATH_ZONES_CHUNK)]['data']['zones']
        self.assertEqual(len(zones), 10)
        self.assertTrue(all(z['num_points'] in (3, 4, 5, 6, 7, 8) for z in zones))
        self.assertEqual(self.block.pack(self.data), self.bundle_bytes)
        _, _, infos = require_file(os.path.join(self.temp_dir.name, 'GLOBAL', 'GLOBALB.BUN'))
        self.assertEqual(
            [(t['number'], t['name']) for t in infos['chunks'][0]['data']['tracks']][:2], [(1001, 'CT1'), (1002, 'CT2')]
        )
        self.assertEqual(infos['chunks'][0]['data']['tracks'][0]['folder'], 'Location1\\Track_1001')
        race_types = [m['race_types'] for m in infos['chunks'][1]['data']['messages']]
        self.assertEqual([x['drift'] for x in race_types], [True, True])
        self.assertEqual([x['sprint'] for x in race_types], [False, True])

    def test_route_values_should_make_again_what_the_files_derive_from_the_route(self):
        points, closed = self.route()
        self.assertEqual((len(points), closed), (11, True))
        distances, length = nfsu_race.route_distances(points, closed)
        stored = self.stored_points()
        # the spline's arc lengths, a loop's closing point a copy of the first one
        self.assertLess(max(abs(d - p['distance']) for d, p in zip(distances, stored)), 0.1)
        self.assertAlmostEqual(length, self.record()['end_distance'], delta=0.1)
        old_roads = [n['route_distance'] for r in self.chunk(nfsu_race.ROADS_CHUNK)['roads'] for n in r['nodes']]
        values = nfsu_race.nfsu_route_values(self.data, points, closed)
        new_roads = [
            values.get(
                f'chunks/{nfsu_race.top_chunk(self.data, nfsu_race.ROADS_CHUNK)}/data/roads/{r}/nodes/{n}/route_distance',
                old,
            )
            for r, road in enumerate(self.chunk(nfsu_race.ROADS_CHUNK)['roads'])
            for n, old in enumerate(n['route_distance'] for n in road['nodes'])
        ]
        # the roads' route distances are the nodes' projections on the route, as the game's files have them
        self.assertLess(max(abs(a - b) for a, b in zip(old_roads, new_roads)), 2.0)

    def test_moved_route_point_should_make_the_race_again_as_one_change(self):
        handles = self.block.spatial_handles(self.data, 'route_point')
        self.assertEqual(len(handles), 11)
        self.assertEqual(handles[0]['chunk'], 0)
        # on the ground (10 m) and lifted to show
        moved = next(h for h in handles if h['position'][0] > -140)
        self.assertAlmostEqual(moved['position'][2], 10.5, places=2)
        old_length = self.record()['end_distance']
        position = [moved['position'][0] + 10, moved['position'][1], 0]
        changes, back = apply_spatial_moves(
            self.bundle_id,
            self.block,
            self.data,
            'route_point',
            [{'id': moved['id'], 'position': position, 'rotation': None}],
        )
        self.assertAlmostEqual(back[0]['position'][0], position[0], places=3)
        self.assertNotEqual(self.record()['end_distance'], old_length)
        points, closed = self.route()
        stored = self.stored_points()
        self.assertEqual(len(stored), 12)
        self.assertEqual((stored[-1]['x'], stored[-1]['distance']), (stored[0]['x'], 0.0))
        distances, length = nfsu_race.route_distances(points, closed)
        self.assertEqual([p['distance'] for p in stored[:-1]], [nfsu_race.float32(d) for d in distances])
        # 8 places of each grid, the start lines and two splits; the other marker kept
        self.assertEqual(sorted(m['index'] for m in self.markers(nfsu_race.FORWARD_STARTING_POSITION)), list(range(8)))
        self.assertEqual(len(self.markers(nfsu_race.BACKWARD_STARTING_POSITION)), 8)
        self.assertEqual(len(self.markers(nfsu_race.SPLIT_TIME_BOUNDARY_2)), 1)
        self.assertEqual(len(self.markers(0x12345678)), 1)
        # the start line stays where it was on the route
        line = self.markers(nfsu_race.FORWARD_START_LINE)[0]
        arcs, gaps = nfsu_race.RouteSpline(points, closed).project([[line['position']['x'], line['position']['y']]])
        self.assertLess(gaps[0], 0.01)
        self.assertLess(math.dist([line['position']['x'], line['position']['y']], [-150.0, -1430.0]), 30)
        # one change: old values kept for undo
        self.assertTrue(all('oldValue' in c for c in changes))
        self.assertTrue(any(c['id'].endswith('route_distance') for c in changes))

    def test_route_actions_should_add_delete_close_reverse_and_start(self):
        points, _ = self.route()
        changes, result = self.action('insert', after=2, position=[-120.0, -1400.0, 0.0])
        self.assertEqual(result, {'ids': ['3']})
        self.assertEqual(len(self.route()[0]), 12)
        self.assertEqual(self.route()[0][3], [-120.0, -1400.0])
        self.action('delete', ids=['3', '4'])
        self.assertEqual(len(self.route()[0]), 10)
        self.assertEqual(self.route()[0][3], points[4])
        self.action('close', closed=False)
        points, closed = self.route()
        self.assertFalse(closed)
        stored = self.stored_points()
        self.assertEqual(len(stored), 10)
        # an open route's length: its last point's distance and its last segment again, as the files have it
        self.assertAlmostEqual(
            self.record()['end_distance'], stored[-1]['distance'] + math.dist(points[-1], points[-2]), delta=0.01
        )
        self.assertEqual(len(self.markers(nfsu_race.FORWARD_FINISH_LINE)), 1)
        self.assertEqual(self.markers(nfsu_race.BACKWARD_FINISH_LINE)[0]['index'], 1)
        self.action('close', closed=True)
        self.assertEqual(self.markers(nfsu_race.FORWARD_FINISH_LINE), [])
        before, _ = self.route()
        self.action('reverse')
        self.assertEqual(self.route()[0], [before[0], *before[:0:-1]])
        _, result = self.action('start', id='4')
        start = nfsu_race.route_lines(self.data).start
        self.assertAlmostEqual(start, nfsu_race.route_distances(*self.route())[0][4], delta=0.01)
        with self.assertRaises(ValueError):
            self.action('delete', ids=[str(i) for i in range(9)])

    def zones(self):
        paths = self.chunk(nfsu_race.TRACK_PATHS_CHUNK)
        return paths['sub_chunks'][nfsu_race.sub_chunk(paths, nfsu_race.TRACK_PATH_ZONES_CHUNK)]['data']['zones']

    def test_reverse_should_give_the_backward_races_zones_to_the_forward_race(self):
        # a zone's direction is the heading of its race direction's cars (kind 3: a car put back on the road), so the
        # zones made for the backward race are the reversed route's forward ones, their headings as they are
        before = [(z['race_direction'], z['direction']['x'], z['direction']['y']) for z in self.zones()]
        self.assertEqual({d for d, _, _ in before}, {-1, 0, 1})
        self.action('reverse')
        after = [(z['race_direction'], z['direction']['x'], z['direction']['y']) for z in self.zones()]
        self.assertEqual(after, [({0: 1, 1: 0}.get(d, d), x, y) for d, x, y in before])
        self.action('reverse')
        self.assertEqual(
            [(z['race_direction'], z['direction']['x'], z['direction']['y']) for z in self.zones()], before
        )

    def test_route_file_should_tell_the_points_off_the_ground(self):
        points, _ = self.route()
        route = nfsu_race.nfsu_route_json(self.data)
        self.assertEqual(route['off_ground'], [i for i, p in enumerate(points) if p[0] < -150])
        self.assertTrue(route['off_ground'])
        self.assertTrue(route['closed'])
        self.assertEqual(route['race'], 1001)
        self.assertEqual({m['name'] for m in route['markers'] if m['index'] == 7}, {'ForwardStartingPosition'})
        self.assertEqual(len(nfsu_race.ground_outline(self.data)), 4)
        serializer = get_serializer(self.block, self.data)
        with tempfile.TemporaryDirectory() as out:
            result = serializer.serialize_chunks(self.data, out, self.bundle_id, self.block, [0])
            with open(next(f for f in result['files'] if f.endswith('world_route.json'))) as f:
                written = json.load(f)
            self.assertEqual(len(written['points']), 11)
            self.assertGreater(len(written['spline']), 11)
            with open(next(f for f in result['files'] if f.endswith('world_ground.json'))) as f:
                self.assertEqual(len(json.load(f)['edges']), 4)

    def test_race_should_be_saved_as_another_race_of_its_kind(self):
        slots = self.block.track_slots(self.data, self.bundle_id)
        self.assertEqual(
            [(s['race'], s['name'], s['current']) for s in slots], [(1001, 'CT1', True), (1002, 'CT2', False)]
        )
        self.assertFalse(slots[1]['exists'])
        self.action('insert', after=2, position=[-120.0, -1400.0, 0.0])
        with self.assertRaises(ValueError):
            self.block.save_track(self.data, self.bundle_id, 1001)
        with self.assertRaises(ValueError):
            self.block.save_track(self.data, self.bundle_id, 1101)
        files = self.block.save_track(self.data, self.bundle_id, 1002)
        tracks = os.path.join(self.temp_dir.name, 'TRACKS')
        self.assertEqual(files, [os.path.join(tracks, 'TRACKB1002.lzc'), os.path.join(tracks, 'TEX1002TRACK.BIN')])
        with open(files[1], 'rb') as f:
            self.assertEqual(f.read(), RACE_TEXTURES)
        with open(files[0], 'rb') as f:
            raw = f.read()
        self.assertEqual(raw[:4], b'JDLZ')
        saved = NfsuChunkBundle().unpack_from_bytes(bytes(JdlzCompression().uncompress(BytesIO(raw), len(raw))))
        self.assertEqual(nfsu_race.nfsu_route(saved), self.route())
        self.assertEqual(nfsu_race.race_number(saved), 1002)
        visible = saved['chunks'][nfsu_race.top_chunk(saved, nfsu_race.VISIBLE_SECTIONS_CHUNK)]['data']
        self.assertEqual(visible['sub_chunks'][3]['data']['lists'][0]['race'], 1002)
        # the opened race is left as it is
        self.assertEqual(nfsu_race.race_number(self.data), 1001)

    def test_uncompressed_race_should_be_saved_with_its_textures(self):
        clear_file_cache(self.bundle_path)
        with open(self.bundle_path, 'wb') as f:
            f.write(self.bundle_bytes)
        self.file_id, _, _ = require_file(self.bundle_path)
        (_, block, data) = require_file(self.bundle_path)
        self.assertIsInstance(block, NfsuTrackBundle)
        files = block.save_track(data, self.file_id, 1002)
        tracks = os.path.join(self.temp_dir.name, 'TRACKS')
        self.assertEqual(files, [os.path.join(tracks, 'TRACKB1002.lzc'), os.path.join(tracks, 'TEX1002TRACK.BIN')])
        with open(files[0], 'rb') as f:
            saved = NfsuChunkBundle().unpack_from_bytes(f.read())
        self.assertEqual(nfsu_race.race_number(saved), 1002)
        with open(files[1], 'rb') as f:
            self.assertEqual(f.read(), RACE_TEXTURES)

    def test_race_with_its_textures_open_in_a_tab_should_be_written_none(self):
        tracks = os.path.join(self.temp_dir.name, 'TRACKS')
        textures = os.path.join(tracks, 'TEX1002TRACK.BIN')
        with open(textures, 'wb') as f:
            f.write(b'old')
        pin_file(textures)
        try:
            with self.assertRaisesRegex(Exception, 'open in a tab'):
                self.block.save_track(self.data, self.bundle_id, 1002)
        finally:
            unpin_file(textures)
        self.assertFalse(os.path.exists(os.path.join(tracks, 'TRACKB1002.lzc')))


class TestNfsuRouteMarkers(unittest.TestCase):
    def test_sprint_grids_should_stay_on_the_route_with_a_start_at_its_first_point(self):
        points = [[i * 50.0, 0.0] for i in range(8)]
        spline = nfsu_race.RouteSpline(points, False)
        lines = nfsu_race.RouteLines.of(spline, [], 0.0)
        grid = nfsu_race.NFSU_LINE_RULES.grid_length
        self.assertGreaterEqual(lines.start, grid)
        self.assertLessEqual(lines.finish, spline.spline_length - grid)
        markers = nfsu_race.route_markers(spline, lines)
        places = [
            (round(m['position']['x'], 3), round(m['position']['y'], 3))
            for m in markers
            if m['name_hash'] in (nfsu_race.FORWARD_STARTING_POSITION, nfsu_race.BACKWARD_STARTING_POSITION)
        ]
        self.assertEqual(len(places), 2 * nfsu_race.GRID_PLACES)
        # no two cars of a grid on one place
        self.assertEqual(len(set(places)), len(places))

    def test_an_extrapolated_open_route_should_finish_before_its_last_point(self):
        # NFS HP2 PS2: the spline goes on one segment past the last point
        points = [[i * 100.0, 0.0] for i in range(10)]
        spline = nfsu_race.RouteSpline(points, False, ends='extrapolated')
        self.assertGreater(spline.spline_length, spline.distances[-1])
        lines = nfsu_race.RouteLines.of(spline, [])
        self.assertLessEqual(lines.finish, spline.distances[-1])

    def test_loop_splits_should_be_at_thirds_of_the_lap_from_the_start_line(self):
        points = [[100 * math.cos(a * math.pi / 6), 100 * math.sin(a * math.pi / 6)] for a in range(12)]
        spline = nfsu_race.RouteSpline(points, True)
        length = spline.spline_length
        start = length / 2
        lines = nfsu_race.RouteLines(spline, start, None, (start + 13.5) % length)
        markers = nfsu_race.route_markers(spline, lines)
        for name_hash, share in ((nfsu_race.SPLIT_TIME_BOUNDARY_1, 1 / 3), (nfsu_race.SPLIT_TIME_BOUNDARY_2, 2 / 3)):
            marker = next(m for m in markers if m['name_hash'] == name_hash)
            arcs, _ = spline.project([[marker['position']['x'], marker['position']['y']]])
            self.assertAlmostEqual(float(arcs[0]), (start + length * share) % length, delta=0.1)
