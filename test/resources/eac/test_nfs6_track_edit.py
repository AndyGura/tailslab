import json
import math
import os
import struct
import tempfile
import unittest
from unittest import mock

from library import require_file, require_resource
from library.loader import clear_file_cache, path_to_name, pin_file, unpin_file
from library.spatial_edit import apply_spatial_action, apply_spatial_moves, float32
from resources.eac.geometries.nfs6 import eagl_to_export
from resources.eac.maps import nfs6_race as race
from resources.eac.maps.nfs6 import Nfs6AiPaths, Nfs6DrvPathIni, Nfs6LevelData

SAMPLES = os.path.join(os.path.dirname(__file__), '..', '..', 'samples')
# tracks/Parkland/level00/level.dat and drvpath.ini of the game
LEVEL_SAMPLE = os.path.join(SAMPLES, 'nfs6_tracks', 'Parkland', 'level00')

# the synthetic location: a square circuit of 400 m sides at the height 5 over two compartments (x < 200: 1, else 2)
SIDE = 400.0
HEIGHT = 5.0


def at(x: float, z: float, height: float = 0.0) -> list:
    """The viewer's export position of a point of the game's ground plane (the paths' x, z) at `height`: x, -z, height
    (`eagl_to_export`)"""
    return eagl_to_export((x, height, z))


def _bigf(entries) -> bytes:
    """A BIGF archive of (name, bytes) entries"""
    header = 16 + sum(8 + len(name) + 1 for name, _ in entries)
    directory, data, offset = b'', b'', header
    for name, payload in entries:
        directory += struct.pack('>II', offset, len(payload)) + name.encode() + b'\0'
        data += payload
        offset += len(payload)
    return b'BIGF' + struct.pack('>III', header + len(data), len(entries), header) + directory + data


def _mesh_sim(quads) -> bytes:
    """A compartment floor: quads of 4 corners (x, y, z of the AI paths: the file's z negated)"""
    raw = struct.pack('<II', len(quads), 0)
    for corners in quads:
        raw += b''.join(struct.pack('<3f', x, y, -z) for x, y, z in corners) + bytes(16)
    return raw


def _floor(x0, x1, z0, z1, cell=50.0):
    quads = []
    x = x0
    while x < x1:
        z = z0
        while z < z1:
            quads.append([(x, HEIGHT, z), (x + cell, HEIGHT, z), (x + cell, HEIGHT, z + cell), (x, HEIGHT, z + cell)])
            z += cell
        x += cell
    return quads


def _point(x, z, left=10.0, right=-10.0, offset=0.0, speed=44.7):
    return {
        'position': {'x': x, 'y': HEIGHT, 'z': z},
        'left_width': left,
        'right_width': right,
        'aim_offset': offset,
        'target_speed': speed,
    }


def _path(name, points, path_type=1):
    return {
        'name': name,
        'start_node': 0,
        'end_node': 0,
        'speed_limit': race.PATH_SPEED,
        'path_type': path_type,
        'points': points,
    }


def _graph(paths):
    nodes = []
    for i, p in enumerate(paths):
        p['start_node'], p['end_node'] = 2 * i, 2 * i + 1
        nodes += [dict(p['points'][0]['position']), dict(p['points'][-1]['position'])]
    return {'nodes': nodes, 'paths': paths}


def _square(step=50.0):
    """The circuit's points: counter-clockwise from (0, 0), every `step` m"""
    corners = [(0, 0), (SIDE, 0), (SIDE, SIDE), (0, SIDE)]
    points = []
    for i, (x0, z0) in enumerate(corners):
        x1, z1 = corners[(i + 1) % 4]
        for k in range(int(SIDE // step)):
            points.append((x0 + (x1 - x0) * k * step / SIDE, z0 + (z1 - z0) * k * step / SIDE))
    return points


def _ai_paths() -> dict:
    """Two main paths making the square (split at (400, 400)), a shortcut (type 3) from (200, 0) to (200, 400)
    across it, a flight path"""
    square = _square()
    half = len(square) // 2
    first = [_point(x, z) for x, z in square[: half + 1]]
    second = [_point(x, z) for x, z in square[half:]] + [_point(*square[0])]
    first[3]['left_width'] = 6.0
    shortcut = [_point(200, 0), _point(200, 200, 5, -5, 1.5, 60), _point(200, 400)]
    # the shortcut's ends at route points: (200, 0) is point 4, (200, 400) point 20
    road = _graph([_path('AI_center0', first), _path('AI_center1', second), _path('AI_center2', shortcut, 3)])
    heli = _graph([_path('Helipath_center', [_point(0, 0), _point(100, 0)])])
    return {'version': 1, 'road_paths': road, 'helicopter_paths': heli}


def _placement(x, z, heading, tree=-1):
    yaw = heading + math.pi / 2
    return {
        'position': {'x': x, 'y': HEIGHT, 'z': z},
        'rotation': [0.0, math.sin(yaw / 2), 0.0, math.cos(yaw / 2)],
        'tree': tree,
        'event': tree,
    }


def _level_data() -> dict:
    """The line at (100, 0) heading +x, a grid of 2 x 8 places behind it (every race and the copies for tree 99)"""
    block = Nfs6LevelData()
    data = block.new_data()
    grid = [_placement(100 - 8.5 - 16.7 * (7 - k), 3.3 if k % 2 else -3.3, 0.0) for k in range(8)]
    level = data['level']
    level['grid'] = grid + [{**g, 'tree': 99, 'event': 99} for g in grid]
    level['lines'] = [_placement(100, 0, 0.0, 99), _placement(100, 0, 0.0)]
    level['padding'] = bytes(8)
    return data


DRVPATH = (
    '[path]\r\nnodenum=2\r\n\r\n[node0]\r\ncompartmentId=1\r\n[node1]\r\ncompartmentId=2\r\n\r\n'
    '[Tree0Event0]\r\nstartNode=0\r\n\r\n[PlayerCop1]\r\nstartNode=0\r\nposX=300.0\r\nposY=5.0\r\nposZ=-50.0\r\n\r\n'
    '\t[effects0]\r\nSunFogDensity=\t0.3200\r\nSunGlowOn=\t1\r\n\r\n\t[effects1]\r\nSunFogDensity=\t0.2600\r\nSunGlowOn=\t1\r\n'
)
TRACKS_INI = (
    '[track0]\r\nname=Square\r\ndisplayName=kTxtSquareCircuitT11\r\nid=0\r\nloop=1\r\n\r\n'
    '[track1]\r\nname=Square\r\ndisplayName=kTxtSquareSprintT12\r\nid=1\r\nloop=0\r\n'
)


class TestNfs6LevelFiles(unittest.TestCase):
    def test_level_files_of_the_game_should_remain_the_same(self):
        for name, block_class in (('level.dat', Nfs6LevelData), ('drvpath.ini', Nfs6DrvPathIni)):
            path = os.path.join(LEVEL_SAMPLE, name)
            _, block, data = require_file(path, lazy=False)
            self.assertIsInstance(block, block_class)
            with open(path, 'rb') as f:
                self.assertEqual(block.pack(data), f.read())

    def test_level_data_should_be_read(self):
        _, _, data = require_file(os.path.join(LEVEL_SAMPLE, 'level.dat'))
        level = data['level']
        self.assertEqual(len(level['grid']), 16)
        self.assertEqual([(x['tree'], x['event']) for x in level['lines']], [(99, 99), (-1, -1)])
        self.assertEqual(len(data['gob_definitions']['objects']), 172)
        # the line the race distances start from (`level_line_position`), on the route of aipaths.dat
        self.assertEqual([round(v, 2) for v in race.level_line_position(data)], [-67.19, -73.72, 616.01])

    def test_drvpath_should_be_read(self):
        _, _, data = require_file(os.path.join(LEVEL_SAMPLE, 'drvpath.ini'))
        self.assertEqual(data['path']['nodenum'], 12)
        self.assertEqual([n['compartmentId'] for n in data['nodes']], [1, 2, 3, 4, 30, 5, 6, 7, 8, 9, 10, 11])
        self.assertEqual(data['effects'][0]['SunFogDensity'], 0.32)
        self.assertEqual([c['startNode'] for c in data['player_cops']], [2, 7])
        self.assertEqual(len(data['events']), 5)


class TestNfs6RaceWalk(unittest.TestCase):
    def test_paths_should_meet_within_a_metre(self):
        paths = [
            _path('a', [_point(0, 0), _point(10, 0)]),
            _path('b', [_point(10.9, 0), _point(20, 0)]),
            _path('c', [_point(21.5, 0), _point(30, 0)]),
            _path('d', [_point(40, 0)]),
        ]
        ends = race.path_graph(paths)
        self.assertEqual(ends[0][1], ends[1][0])
        self.assertNotEqual(ends[1][1], ends[2][0])
        self.assertIsNone(ends[3])

    def test_a_short_point_to_point_route_should_have_its_grid_before_its_finish(self):
        route = race.RouteLine([[0.0, 0.0], [140.0, 0.0]], [0.0, 0.0], False)
        lines = race.race_lines(route, route.xy, None, None, [])
        self.assertLess(lines.front, lines.line)
        self.assertLessEqual(lines.line, route.length)
        # every place of the grid on the route, none at its start
        places = [lines.front - race.GRID_SPACING * k for k in range(race.GRID_PLACES)]
        self.assertGreaterEqual(min(places), 0.0)
        # a route too short for the grid is refused
        route = race.RouteLine([[0.0, 0.0], [60.0, 0.0]], [0.0, 0.0], False)
        with self.assertRaises(ValueError):
            race.race_lines(route, route.xy, None, None, [])

    def test_race_route_should_follow_the_main_paths_back_from_the_line(self):
        data = _ai_paths()
        paths, closed = race.race_walk(data['road_paths']['paths'], [100, HEIGHT, 0])
        # the shortcut (type 3) ends at a node of the second path too: the main path (type 1) is taken
        self.assertEqual((paths, closed), ([0, 1], True))
        route = race.read_route(data['road_paths'], [100, HEIGHT, 0])
        self.assertEqual(len(route.xy), 32)
        self.assertEqual(route.xy[0], [0, 0])
        self.assertAlmostEqual(route.line, 100.0)
        self.assertEqual(route.junctions, {4: [(2, 0)], 20: [(2, -1)]})
        self.assertAlmostEqual(route.line_of().length, 4 * SIDE)

    def test_an_open_route_should_end_at_its_line_path(self):
        paths = [_path('a', [_point(0, 0), _point(100, 0)]), _path('b', [_point(100, 0), _point(300, 0)])]
        self.assertEqual(race.race_walk(paths, [250, HEIGHT, 0]), ([0, 1], False))
        # a lower difficulty wins where two paths end
        paths.append(_path('c', [_point(50, 50), _point(100, 0)], 2))
        paths[0]['path_type'] = 5
        self.assertEqual(race.race_walk(paths, [250, HEIGHT, 0]), ([2, 1], False))

    def test_a_walk_meeting_a_node_it_passed_should_stop_there(self):
        # back from the line on b: a, then c, then the loop d back to (0, 0), which a's distance reached already
        paths = [
            _path('a', [_point(0, 0), _point(100, 0)]),
            _path('b', [_point(100, 0), _point(300, 0)]),
            _path('c', [_point(-100, 0), _point(0, 0)]),
            _path('d', [_point(0, 0), _point(-50, 50), _point(-100, 0)]),
        ]
        self.assertEqual(race.race_walk(paths, [250, HEIGHT, 0]), ([2, 0, 1], False))
        # d from b's end: the walk comes back to the line path's start, a loop
        paths[3]['points'][0] = _point(300, 0)
        self.assertEqual(race.race_walk(paths, [250, HEIGHT, 0]), ([0, 1, 3, 2], True))


class TestNfs6RouteEdits(unittest.TestCase):
    """The race route of a synthetic level edited through the spatial edit API"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        location = os.path.join(self.tmp.name, 'tracks', 'Square')
        self.level = os.path.join(location, 'level00')
        os.makedirs(self.level)
        with open(os.path.join(location, 'comp01.viv'), 'wb') as f:
            f.write(_bigf([('mesh.sim', _mesh_sim(_floor(-50, 200, -50, 450)))]))
        with open(os.path.join(location, 'comp02.viv'), 'wb') as f:
            f.write(_bigf([('mesh.sim', _mesh_sim(_floor(200, 450, -50, 450)))]))
        with open(os.path.join(self.tmp.name, 'tracks', 'Tracks.ini'), 'w', newline='') as f:
            f.write(TRACKS_INI)
        with open(os.path.join(self.level, 'aipaths.dat'), 'wb') as f:
            f.write(Nfs6AiPaths().pack(_ai_paths()))
        with open(os.path.join(self.level, 'level.dat'), 'wb') as f:
            f.write(Nfs6LevelData().pack(_level_data()))
        with open(os.path.join(self.level, 'drvpath.ini'), 'w', newline='') as f:
            f.write(DRVPATH)
        for name in ('levelG.o', 'level.fsh', 'lighting.ini'):
            with open(os.path.join(self.level, name), 'wb') as f:
                f.write(name.encode())
        self.id = path_to_name(os.path.join(self.level, 'aipaths.dat'))
        (_, self.block, self.data), _ = require_resource(self.id)
        self.block.spatial_edit_resource(self.id, 'route_point')

    def tearDown(self):
        for name in ('aipaths.dat', 'level.dat', 'drvpath.ini'):
            clear_file_cache(os.path.join(self.level, name))
        self.tmp.cleanup()

    def _race(self):
        return race.Nfs6Race.of(self.data, self.id)

    def _file(self, name):
        return require_file(os.path.join(self.level, name))[2]

    def test_handles_should_be_the_route_points(self):
        handles = self.block.spatial_handles(self.data, 'route_point')
        self.assertEqual(len(handles), 32)
        # export space: x, z, the height lifted
        self.assertEqual(handles[1]['position'], [50.0, 0.0, HEIGHT + 0.5])
        self.assertEqual(handles[2]['details']['distance'], 100.0)
        self.assertEqual(self._race().shown_compartments(), [1, 2])

    def test_shown_compartments_should_follow_the_picked_track_folder_and_chain(self):
        from resources.eac.maps.nfs6 import NFS6_LEVEL_DRVPATH, NFS6_ROUTE_TRACK_FOLDER

        location = os.path.dirname(self.level)
        # comp03: a variant of comp01 (the same floor), shown where a chain holds it
        with open(os.path.join(location, 'comp03.viv'), 'wb') as f:
            f.write(_bigf([('mesh.sim', _mesh_sim(_floor(-50, 200, -50, 450)))]))
        other_drvpath = os.path.join(location, 'level01', 'drvpath.ini')
        os.makedirs(os.path.dirname(other_drvpath))
        with open(other_drvpath, 'w', newline='') as f:
            f.write(DRVPATH.replace('compartmentId=1', 'compartmentId=3'))
        # another location, of the compartments 4 and 5
        other = os.path.join(self.tmp.name, 'tracks', 'Other')
        os.makedirs(other)
        for number, floor in ((4, _floor(-50, 200, -50, 450)), (5, _floor(200, 450, -50, 450))):
            with open(os.path.join(other, f'comp0{number}.viv'), 'wb') as f:
                f.write(_bigf([('mesh.sim', _mesh_sim(floor))]))
        self.assertEqual(self._race().shown_compartments(), [1, 2])
        try:
            NFS6_LEVEL_DRVPATH.pick(self.id, other_drvpath)
            self.assertEqual(self._race().shown_compartments(), [2, 3])
            NFS6_ROUTE_TRACK_FOLDER.pick(self.id, other)
            self.assertEqual(self._race().shown_compartments(), [4, 5])
        finally:
            NFS6_LEVEL_DRVPATH.pick(self.id, None)
            NFS6_ROUTE_TRACK_FOLDER.pick(self.id, None)
            clear_file_cache(other_drvpath)
        self.assertEqual(self._race().shown_compartments(), [1, 2])

    def test_unchanged_route_should_keep_the_level(self):
        route = self._race().route()
        values = self._race().route_values(route.xy, route.closed)
        self.assertEqual(list(values), ['road_paths'])
        back = race.read_route(values['road_paths'], race.level_line_position(self._file('level.dat')))
        self.assertEqual(back.xy, route.xy)
        # the route paths first, split at the first point and the shortcut's ends: 0..4, 4..20, 20..0
        paths = values['road_paths']['paths']
        self.assertEqual([len(p['points']) for p in paths], [5, 17, 13, 3])
        self.assertEqual([p['path_type'] for p in paths], [1, 1, 1, 3])
        self.assertEqual(paths[0]['points'][3]['left_width'], 6.0)
        self.assertEqual(values['road_paths']['nodes'][3], paths[1]['points'][-1]['position'])

    def test_moved_point_should_take_the_shortcut_end_along(self):
        handle = self.block.spatial_handles(self.data, 'route_point')[4]
        x, y, z = handle['position']
        # 20 m towards the game's -z: the export's y is its -z
        changes, _ = apply_spatial_moves(
            self.id, self.block, self.data, 'route_point', [{'id': '4', 'position': [x, y + 20, z], 'rotation': None}]
        )
        self.assertEqual(len(changes), 1)
        route = self._race().route()
        self.assertEqual(route.xy[4], [200.0, -20.0])
        shortcut = self.data['road_paths']['paths'][-1]
        self.assertEqual(shortcut['points'][0]['position'], {'x': 200.0, 'y': HEIGHT, 'z': -20.0})

    def test_ai_path_handles_should_be_every_point_of_the_paths(self):
        handles = self.block.spatial_handles(self.data, 'path_point')
        self.assertEqual(len(handles), 17 + 17 + 3)
        shortcut = next(h for h in handles if h['id'] == '2/1')
        # export space: x, -z, y
        self.assertEqual(shortcut['position'], [200.0, -200.0, HEIGHT])
        self.assertEqual(shortcut['data_path'], 'road_paths/paths/2/points/1')
        self.assertEqual(shortcut['label'], 'AI_center2 point 1')
        self.assertEqual(len(self.block.spatial_handles(self.data, 'flight_point')), 2)
        # a moved end takes the ends joined to it, in any chunk: the viewer reads every chunk's handles again
        kinds = {k['kind']: k for k in self.block.schema['spatial_edit']}
        self.assertTrue(kinds['path_point']['moves_others'] and kinds['flight_point']['moves_others'])

    def _straight_first_path(self):
        """The first road path along +x (across it to the left is -z) with the default widths of 10"""
        for j, p in enumerate(self.data['road_paths']['paths'][0]['points']):
            p['position'].update({'x': float(j * 10), 'z': 0.0})
            p['left_width'], p['right_width'], p['aim_offset'] = 10.0, -10.0, 0.0

    def test_racing_line_handles_should_lie_across_the_paths_by_their_offsets(self):
        self._straight_first_path()
        self.data['road_paths']['paths'][0]['points'][3]['aim_offset'] = 4.0
        handles = {h['id']: h for h in self.block.spatial_handles(self.data, 'aim_point')}
        self.assertEqual(len(handles), 17 + 17 + 3)
        # the first path runs along +x: across (to the left) is (dz, -dx) / length = (0, -1) in x, z, the export's +y
        point = self.data['road_paths']['paths'][0]['points'][3]['position']
        self.assertEqual(handles['0/3']['position'], at(point['x'], point['z'] - 4.0, HEIGHT))
        self.assertEqual(handles['0/3']['position'][1], 4.0)
        self.assertEqual(handles['0/3']['label'], 'AI_center0 racing line 3')

    def test_dragged_racing_line_point_should_take_the_way_across_the_path_and_snap(self):
        self._straight_first_path()
        point = self.data['road_paths']['paths'][0]['points'][3]['position']
        values = self.block.spatial_move(self.data, 'aim_point', '0/3', at(point['x'] + 50, point['z'] - 6.3), None)
        # along the path counts nothing; 6.3 across to the left is away from the edges and the centre
        self.assertEqual(values, {'road_paths/paths/0/points/3/aim_offset': float32(6.3)})
        near_edge = self.block.spatial_move(self.data, 'aim_point', '0/3', at(point['x'], point['z'] - 9.5), None)
        self.assertEqual(near_edge, {'road_paths/paths/0/points/3/aim_offset': 10.0})
        near_centre = self.block.spatial_move(self.data, 'aim_point', '0/3', at(point['x'], point['z'] + 0.4), None)
        self.assertEqual(near_centre, {'road_paths/paths/0/points/3/aim_offset': 0.0})

    def test_racing_line_falloff_should_move_the_neighbours_by_their_distance(self):
        from resources.eac.maps import nfs6_paths

        self._straight_first_path()
        point = self.data['road_paths']['paths'][0]['points'][3]['position']
        nfs6_paths.set_aim_falloff('test', 2)
        try:
            values = nfs6_paths.aim_point_move_values(self.data, '0/3', at(point['x'], point['z'] - 6.0), 'test')
        finally:
            nfs6_paths.set_aim_falloff('test', 0)
        prefix = 'road_paths/paths/0/points/'
        self.assertEqual(values[f'{prefix}3/aim_offset'], 6.0)
        self.assertAlmostEqual(values[f'{prefix}2/aim_offset'], 4.5, places=5)
        self.assertEqual(values[f'{prefix}2/aim_offset'], values[f'{prefix}4/aim_offset'])
        self.assertAlmostEqual(values[f'{prefix}1/aim_offset'], 1.5, places=5)
        self.assertNotIn(f'{prefix}0/aim_offset', values)

    def test_racing_line_actions_should_change_the_selected_offsets(self):
        points = self.data['road_paths']['paths'][0]['points']
        for j, offset in enumerate((0.0, 2.0, 6.0, 2.0, 0.0)):
            points[j]['aim_offset'] = offset
        ids = ['0/1', '0/2', '0/3']
        key = lambda j: f'road_paths/paths/0/points/{j}/aim_offset'
        self.assertEqual(
            self.block.spatial_action(self.data, 'aim_point', 'centre', {'ids': ids})[0],
            {key(1): 0.0, key(2): 0.0, key(3): 0.0},
        )
        self.assertEqual(
            self.block.spatial_action(self.data, 'aim_point', 'mirror', {'ids': ['0/2']})[0], {key(2): -6.0}
        )
        smooth = self.block.spatial_action(self.data, 'aim_point', 'smooth', {'ids': ['0/2']})[0]
        self.assertAlmostEqual(smooth[key(2)], 10.0 / 3, places=5)

    def test_falloff_action_should_set_the_falloff_without_a_change(self):
        from resources.eac.maps import nfs6_paths

        try:
            changes, result = apply_spatial_action(
                self.id, self.block, self.data, 'aim_point', 'falloff', {'points': 4}
            )
            self.assertEqual((changes, result), ([], {'points': 4}))
            self.assertEqual(nfs6_paths.aim_falloff(self.id), 4)
        finally:
            nfs6_paths.set_aim_falloff(self.id, 0)

    def test_apex_should_bend_the_run_to_the_inside_of_the_corner(self):
        # a made corner: a left turn (z decreasing is to the left of +x)
        points = self.data['road_paths']['paths'][0]['points']
        for j, p in enumerate(points):
            p['position'].update({'x': float(j * 10), 'z': 0.0 if j < 8 else -float((j - 8) * 10)})
            p['aim_offset'] = 0.0
        ids = ['0/7', '0/8', '0/9']
        values = self.block.spatial_action(self.data, 'aim_point', 'apex', {'ids': ids})[0]
        # a turn toward z < 0 is toward across (0, -1): the left side, width 10 * 0.8 at the middle point
        middle = values['road_paths/paths/0/points/8/aim_offset']
        self.assertGreater(middle, 0)
        self.assertGreaterEqual(middle, max(values.values()) - 1e-6)

    def test_ai_paths_json_should_hold_the_racing_line_and_speeds(self):
        from resources.eac.maps.nfs6_paths import ai_paths_json

        self._straight_first_path()
        self.data['road_paths']['paths'][0]['points'][3]['aim_offset'] = 4.0
        road = ai_paths_json(self.data)['roads'][0]
        self.assertEqual(len(road['aim']), 17)
        self.assertEqual(road['speeds'], [round(44.7, 1)] * 17)
        point = road['points'][3]
        # 4 m to the left of +x: the export's +y
        self.assertEqual(road['aim'][3], [point[0], round(point[1] + 4.0, 2), point[2]])

    def test_moved_path_end_should_take_the_joined_ends_along(self):
        road = self.data['road_paths']
        # the first path's last point (400, 400) is the second path's first one
        changes, handles = apply_spatial_moves(
            self.id,
            self.block,
            self.data,
            'path_point',
            [{'id': '0/16', 'position': at(410.0, 395.0, HEIGHT + 1), 'rotation': None}],
        )
        # one change: the coordinates of both ends and of their nodes
        self.assertEqual(len(changes), 12)
        moved = {'x': 410.0, 'y': HEIGHT + 1, 'z': 395.0}
        self.assertEqual(road['paths'][0]['points'][16]['position'], moved)
        self.assertEqual(road['paths'][1]['points'][0]['position'], moved)
        # the files' copies of the two ends, the other ends kept
        self.assertEqual([road['nodes'][1], road['nodes'][2]], [moved, moved])
        self.assertEqual(road['nodes'][0], {'x': 0.0, 'y': HEIGHT, 'z': 0.0})
        self.assertEqual(handles[0]['position'], at(410.0, 395.0, HEIGHT + 1))
        # the route follows the paths
        self.assertIn([410.0, 395.0], self._race().route().xy)

    def test_moved_middle_point_should_move_alone(self):
        road = self.data['road_paths']
        apply_spatial_moves(
            self.id,
            self.block,
            self.data,
            'path_point',
            [{'id': '2/1', 'position': at(210.0, 190.0, 7.0), 'rotation': None}],
        )
        self.assertEqual(road['paths'][2]['points'][1]['position'], {'x': 210.0, 'y': 7.0, 'z': 190.0})
        # its widths, racing line offset and wanted speed kept
        self.assertEqual(road['paths'][2]['points'][1]['left_width'], 5.0)
        self.assertEqual(road['paths'][2]['points'][0]['position'], {'x': 200.0, 'y': HEIGHT, 'z': 0.0})

    def test_moved_flight_path_point_should_change_the_helicopter_paths(self):
        apply_spatial_moves(
            self.id,
            self.block,
            self.data,
            'flight_point',
            [{'id': '0/1', 'position': at(100.0, 20.0, 80.0), 'rotation': None}],
        )
        heli = self.data['helicopter_paths']
        self.assertEqual(heli['paths'][0]['points'][1]['position'], {'x': 100.0, 'y': 80.0, 'z': 20.0})
        self.assertEqual(heli['nodes'][1], {'x': 100.0, 'y': 80.0, 'z': 20.0})
        self.assertEqual(self.data['road_paths']['paths'][0]['points'][2]['position']['z'], 0.0)

    def test_inserted_point_should_take_its_values_between_its_neighbours(self):
        _, result = apply_spatial_action(
            self.id, self.block, self.data, 'route_point', 'insert', {'after': 2, 'position': at(125, 10)}
        )
        self.assertEqual(result['ids'], ['3'])
        route = self._race().route()
        self.assertEqual(len(route.xy), 33)
        self.assertEqual(route.xy[3], [125, 10])
        # between 10 (point 2) and 6 (point 4 before, now 3 -> 4)
        self.assertEqual(route.attributes[3][0], 8.0)
        self.assertEqual(route.heights[3], HEIGHT)

    def test_line_and_grid_should_follow_a_start(self):
        apply_spatial_action(self.id, self.block, self.data, 'route_point', 'start', {'id': '10'})
        level = self._file('level.dat')['level']
        # point 10 = (400, 100): the line there, the grid behind it on the side x = 400
        line = level['lines'][1]['position']
        self.assertEqual((round(line['x'], 2), round(line['z'], 2)), (400.0, 100.0))
        self.assertEqual(level['lines'][0]['position'], line)
        pole = level['grid'][7]['position']
        self.assertEqual((round(pole['x'], 1), round(pole['z'], 1)), (403.3, 91.5))
        self.assertEqual(level['grid'][15]['position'], pole)
        # facing +z: a turn of 180 degrees about y (heading + 90)
        self.assertAlmostEqual(abs(level['grid'][7]['rotation'][1]), 1.0)
        # the level's chain still streams the route: kept
        self.assertEqual([n['compartmentId'] for n in self._file('drvpath.ini')['nodes']], [1, 2])

    def test_chain_should_be_made_where_the_level_s_does_not_stream_the_route(self):
        apply_spatial_action(self.id, self.block, self.data, 'route_point', 'start', {'id': '10'})
        # a level streaming compartment 1 only: the route passes 2 too
        path = os.path.join(self.level, 'drvpath.ini')
        clear_file_cache(path)
        with open(path, 'w', newline='') as f:
            f.write(DRVPATH.replace('nodenum=2', 'nodenum=1').replace('[node1]\r\ncompartmentId=2\r\n', ''))
        handle = self.block.spatial_handles(self.data, 'route_point')[1]
        x, y, z = handle['position']
        apply_spatial_moves(
            self.id, self.block, self.data, 'route_point', [{'id': '1', 'position': [x, y + 5, z], 'rotation': None}]
        )
        drvpath = self._file('drvpath.ini')
        # node 0: the compartment of the grid (behind the line at (400, 100))
        self.assertEqual([n['compartmentId'] for n in drvpath['nodes']], [2, 1])
        self.assertEqual(drvpath['path']['nodenum'], 2)
        # compartment 1's fog the level's, 2's the one before
        self.assertEqual([e['SunFogDensity'] for e in drvpath['effects']], [0.32, 0.32])
        self.assertEqual([e['section'] for e in drvpath['effects']], ['effects0', 'effects1'])
        # the cop at (300, -50) of the world: (300, 50) of the paths, in compartment 2
        self.assertEqual(drvpath['player_cops'][0]['startNode'], 0)
        self.assertEqual(drvpath['events'][0]['startNode'], 0)
        out = Nfs6DrvPathIni().pack(drvpath).decode('latin-1')
        self.assertIn('[node0]\r\ncompartmentId=2', out)
        self.assertIn('[node1]\r\ncompartmentId=1', out)
        self.assertIn('SunGlowOn=', out)

    def test_reversed_route_should_turn_the_grid_and_the_shortcut(self):
        apply_spatial_action(self.id, self.block, self.data, 'route_point', 'reverse', {})
        route = self._race().route()
        self.assertEqual(route.xy[0], [0, 0])
        self.assertEqual(route.xy[1], [0, 50])
        level = self._file('level.dat')['level']
        self.assertAlmostEqual(level['lines'][1]['position']['x'], 100.0)
        # the grid behind the line going -x: at x > 100, facing -x
        self.assertGreater(level['grid'][7]['position']['x'], 100)
        self.assertAlmostEqual(math.cos(race._heading_of(level['grid'][7]['rotation'])), -1.0, places=4)
        shortcut = self.data['road_paths']['paths'][-1]
        self.assertEqual(shortcut['points'][0]['position']['z'], 400.0)
        self.assertEqual(shortcut['points'][1]['left_width'], 5)
        self.assertEqual(shortcut['points'][1]['aim_offset'], -1.5)

    def test_reversed_open_route_should_start_where_the_old_one_ended(self):
        # a road leaving the open route's end (0, 50) to the west: turned with the others, it would lead into the new
        # start and the walk back from the finish would carry on along it
        self.data['road_paths']['paths'].append(_path('AI_center3', [_point(0, 50), _point(-100, 50)], 2))
        apply_spatial_action(self.id, self.block, self.data, 'route_point', 'close', {'closed': False})
        route = self._race().route()
        self.assertEqual((route.closed, len(route.xy)), (False, 32))
        apply_spatial_action(self.id, self.block, self.data, 'route_point', 'reverse', {})
        back = self._race().route()
        self.assertEqual((back.closed, back.xy), (False, route.xy[::-1]))
        road = self.data['road_paths']['paths'][-1]
        self.assertEqual(road['name'], 'AI_center3')
        self.assertEqual(road['points'][0]['position'], {'x': 0.0, 'y': HEIGHT, 'z': 50.0})

    def test_opened_loop_should_keep_its_points(self):
        # a road joining the loop at its first point (0, 0) from the west
        self.data['road_paths']['paths'].append(_path('AI_center3', [_point(-100, 0), _point(0, 0)], 2))
        route = self._race().route()
        apply_spatial_action(self.id, self.block, self.data, 'route_point', 'close', {'closed': False})
        back = self._race().route()
        self.assertEqual((back.closed, back.xy), (False, route.xy))
        # the road leaves the start now
        road = self.data['road_paths']['paths'][-1]
        self.assertEqual(road['points'][0]['position'], {'x': 0.0, 'y': HEIGHT, 'z': 0.0})

    def test_open_route_should_keep_its_points_past_a_road_after_its_finish(self):
        # a road leaving at (0, 100), 50 m before the end of the opened loop: past its finish (80 m before the end)
        self.data['road_paths']['paths'].append(_path('AI_center3', [_point(0, 100), _point(-100, 100)], 2))
        route = self._race().route()
        apply_spatial_action(self.id, self.block, self.data, 'route_point', 'close', {'closed': False})
        back = self._race().route()
        self.assertEqual((back.closed, back.xy), (False, route.xy))
        self.assertEqual(back.junctions[30], [(len(back.paths) + 1, 0)])

    def test_deleted_points_should_keep_two(self):
        with self.assertRaises(ValueError):
            apply_spatial_action(
                self.id, self.block, self.data, 'route_point', 'delete', {'ids': [str(i) for i in range(31)]}
            )

    def test_open_route_should_end_at_its_finish(self):
        apply_spatial_action(self.id, self.block, self.data, 'route_point', 'close', {'closed': False})
        route = self._race().route()
        self.assertFalse(route.closed)
        level = self._file('level.dat')['level']
        line = race.RouteLine(route.xy, route.heights, False)
        # the finish 80 m before the end, the pole 125 m after the start
        self.assertAlmostEqual(
            line.project(level['lines'][1]['position']['x'], level['lines'][1]['position']['z'])[1],
            line.length - 80,
            places=3,
        )
        pole = level['grid'][7]['position']
        self.assertAlmostEqual(line.project(pole['x'], pole['z'])[1], 125, places=3)
        self.assertEqual(route.line, line.length - 80)

    def test_level_should_be_saved_as_another_one(self):
        apply_spatial_action(self.id, self.block, self.data, 'route_point', 'close', {'closed': False})
        slots = self.block.track_slots(self.data, self.id)
        self.assertEqual(
            [(s['race'], s['name'], s['kind'], s['exists'], s['current']) for s in slots],
            [
                (1, 'Square Sprint', 'point to point', False, False),
                (4, 'Square Sprint (reversed)', 'point to point', False, False),
            ],
        )
        files = self.block.save_track(self.data, self.id, 4)
        target = os.path.join(os.path.dirname(self.level), 'level04')
        self.assertEqual(
            sorted(os.path.basename(f) for f in files),
            ['aipaths.dat', 'drvpath.ini', 'level.dat', 'level.fsh', 'levelG.o', 'lighting.ini'],
        )
        _, _, saved = require_file(os.path.join(target, 'aipaths.dat'))
        saved_route = race.read_route(
            saved['road_paths'], race.level_line_position(require_file(os.path.join(target, 'level.dat'))[2])
        )
        self.assertFalse(saved_route.closed)
        with open(os.path.join(target, 'levelG.o'), 'rb') as f:
            self.assertEqual(f.read(), b'levelG.o')
        with self.assertRaises(ValueError):
            self.block.save_track(self.data, self.id, 0)
        for name in ('aipaths.dat', 'level.dat', 'drvpath.ini'):
            clear_file_cache(os.path.join(target, name))

    def test_level_with_a_file_open_in_a_tab_should_be_written_none(self):
        apply_spatial_action(self.id, self.block, self.data, 'route_point', 'close', {'closed': False})
        target = os.path.join(os.path.dirname(self.level), 'level04')
        os.makedirs(target)
        open_one = os.path.join(target, 'level.dat')
        with open(open_one, 'wb') as f:
            f.write(b'old')
        pin_file(open_one)
        try:
            with self.assertRaisesRegex(Exception, 'open in a tab'):
                self.block.save_track(self.data, self.id, 4)
        finally:
            unpin_file(open_one)
        self.assertEqual(os.listdir(target), ['level.dat'])

    def test_viewer_files_should_be_written(self):
        from serializers import get_serializer

        out = os.path.join(self.tmp.name, 'export')
        result = get_serializer(self.block, self.data).serialize_chunks(self.data, out, self.id, self.block, [])
        self.assertEqual(result['chunk_count'], 0)
        names = sorted(os.path.basename(f) for f in result['files'])
        self.assertEqual(names, ['ai_paths.json', 'race_ground.json', 'race_route.json', 'terrain_chunks.json'])
        with open(os.path.join(out, 'race_route.json')) as f:
            route = json.load(f)
        self.assertEqual((route['race'], route['closed'], route['length']), (0, True, 1600.0))
        self.assertEqual(route['points'][1], [50.0, 0.0, HEIGHT])
        self.assertEqual([m['name'] for m in route['markers']][:2], ['ForwardStartLine', 'ForwardStartingPosition'])
        self.assertEqual(len(route['roads']), 1)
        self.assertEqual(route['compartments'], [1, 2])
        self.assertEqual(route['off_ground'], [])
        # the flight paths are in ai_paths.json
        self.assertNotIn('helicopter', route)
        with open(os.path.join(out, 'ai_paths.json')) as f:
            paths = json.load(f)
        # every road path, the route's too; the drivable area's edges across the direction to the next point
        self.assertEqual([(p['name'], p['type']) for p in paths['roads']][2], ('AI_center2', 3))
        self.assertEqual(paths['roads'][0]['points'][1], [50.0, 0.0, HEIGHT])
        # left, right: the left of +x is the export's +y (game -z)
        self.assertEqual([line[0] for line in paths['roads'][0]['edges']], [[0.0, 10.0, HEIGHT], [0.0, -10.0, HEIGHT]])
        # (150, 0), 6 m wide on the left
        self.assertEqual(
            [line[3] for line in paths['roads'][0]['edges']], [[150.0, 6.0, HEIGHT], [150.0, -10.0, HEIGHT]]
        )
        # the last point's across the direction from the point before: (400, 400) going +z (the export's -y), its left
        # the export's +x
        self.assertEqual(
            [line[16] for line in paths['roads'][0]['edges']], [[410.0, -400.0, HEIGHT], [390.0, -400.0, HEIGHT]]
        )
        self.assertEqual(paths['helicopter'][0]['points'], [[0.0, 0.0, HEIGHT], [100.0, 0.0, HEIGHT]])


# an EAGL model ("temp3", one mesh of the texture "0000") and its FSH, standing in for the level's levelG.o and
# level.fsh and for the compartments
EAGL_SAMPLE = os.path.join(SAMPLES, 'nfs6_actors', 'actors', 'Camera', 'Model1')
PROP_HEIGHT = 0.63


def _props_level_data() -> dict:
    """`_level_data` with two game objects of the model record "temp3": at (50, 0) turned 90 degrees and at (300, 400)"""
    data = _level_data()
    s = math.sin(math.pi / 4)
    gobs = data['gob_definitions']
    gobs['objects'] = [
        {
            'rotation': [0.0, s, 0.0, s],
            'position': {'x': 50.0, 'y': HEIGHT + PROP_HEIGHT, 'z': 0.0},
            'kind': 0,
            'unk': -1,
            'reference': 0,
        },
        {
            'rotation': [0.0, 0.0, 0.0, 1.0],
            'position': {'x': 300.0, 'y': HEIGHT + PROP_HEIGHT, 'z': 400.0},
            'kind': 0,
            'unk': -1,
            'reference': 0,
        },
    ]
    gobs['references'] = [{'physics': 0, 'model': 0, 'table_44': -1, 'table_74': -1, 'table_10': -1}]
    gobs['models'] = [{'name': 'temp3', 'unk': [-1, -1, -1]}]
    physics = bytearray(0x78)
    struct.pack_into('<f', physics, 0x3C, PROP_HEIGHT)
    gobs['table_78'] = [bytes(physics)]
    return data


class TestNfs6ExportAxes(unittest.TestCase):
    """The export's axes of the game's right-handed models (`eagl_to_export`) and the props' drawn rotations in them"""

    def test_export_axes_should_turn_not_mirror(self):
        x, y, z = (eagl_to_export(axis) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1)))
        # the image of x cross y is the image of z: a turn
        cross = [x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]]
        self.assertEqual(cross, z)

    def test_prop_rotation_should_turn_the_exported_model_as_the_game_draws_it(self):
        from resources.eac.maps.nfs6_level import export_rotation, file_rotation

        def rotate(q, v):
            # v' = q v q^-1 of a unit quaternion (x, y, z, w)
            qx, qy, qz, w = q
            tx, ty, tz = 2 * (qy * v[2] - qz * v[1]), 2 * (qz * v[0] - qx * v[2]), 2 * (qx * v[1] - qy * v[0])
            return [
                v[0] + w * tx + qy * tz - qz * ty,
                v[1] + w * ty + qz * tx - qx * tz,
                v[2] + w * tz + qx * ty - qy * tx,
            ]

        norm = math.sqrt(0.3**2 + 0.5**2 + 0.2**2 + 0.78**2)
        q = [0.3 / norm, -0.5 / norm, 0.2 / norm, 0.78 / norm]
        vertex = (1.0, 2.0, 3.0)
        # the game draws a model turned by the transpose of its quaternion's matrix: the inverse turn
        drawn = rotate([-q[0], -q[1], -q[2], q[3]], vertex)
        exported = rotate(export_rotation(q), eagl_to_export(vertex))
        for a, b in zip(exported, eagl_to_export(drawn)):
            self.assertAlmostEqual(a, b, places=6)
        for a, b in zip(file_rotation(export_rotation(q)), q):
            self.assertAlmostEqual(a, b, places=6)


class TestNfs6LevelPropsAndTerrain(unittest.TestCase):
    """The props (level.dat's game objects, models of levelG.o) and the compartments' vertices of a synthetic level"""

    def setUp(self):
        import shutil

        TestNfs6RouteEdits.setUp(self)
        location = os.path.dirname(self.level)
        for name in ('comp01.o', 'comp02.o'):
            shutil.copy(os.path.join(EAGL_SAMPLE, 'model.o'), os.path.join(location, name))
        shutil.copy(os.path.join(EAGL_SAMPLE, 'model.o'), os.path.join(self.level, 'levelG.o'))
        shutil.copy(os.path.join(EAGL_SAMPLE, 'Tex1.fsh'), os.path.join(self.level, 'level.fsh'))
        with open(os.path.join(self.level, 'level.dat'), 'wb') as f:
            f.write(Nfs6LevelData().pack(_props_level_data()))
        self.files = [
            os.path.join(self.level, x) for x in ('level.dat', 'levelG.o', 'level.fsh', '../comp01.o', '../comp02.o')
        ]
        for path in self.files:
            clear_file_cache(path)

    def tearDown(self):
        for path in self.files:
            clear_file_cache(path)
        TestNfs6RouteEdits.tearDown(self)

    def _file(self, name):
        return require_file(os.path.join(self.level, name))[2]

    def _handles(self, kind, chunks=None):
        self.block.spatial_edit_resource(self.id, kind)
        return self.block.spatial_handles(self.data, kind, chunks)

    def test_viewer_chunks_should_be_the_compartments_with_their_node_s_fog(self):
        from serializers import get_serializer

        out = os.path.join(self.tmp.name, 'export')
        result = get_serializer(self.block, self.data).serialize_chunks(self.data, out, self.id, self.block, [0, 1])
        self.assertEqual(result['chunk_count'], 2)
        names = sorted(os.path.basename(f) for f in result['chunks'][1]['files'] if os.path.dirname(f) == out)
        self.assertEqual(names, ['terrain_chunk_1.bin', 'terrain_chunk_1.json', 'terrain_chunk_1_extra.json'])
        with open(os.path.join(out, 'terrain_chunk_1.json')) as f:
            chunk = json.load(f)
        # the fog of the compartment's node of drvpath.ini, the game's defaults for the keys it lacks
        self.assertEqual(chunk['compartment'], 2)
        self.assertEqual(chunk['fog'], {'density': 0.26, 'sky_density': 0.004, 'color': [133, 131, 123]})
        self.assertEqual([p['shader'] for p in chunk['parts']], ['EASTexture_Skin'])
        with open(os.path.join(out, 'race_ground.json')) as f:
            ground = json.load(f)
        # the chunk of each node and each one's floor: the outline of its quads
        self.assertEqual(ground['chain'], [0, 1])
        self.assertEqual(sorted(ground['floors']), ['0', '1'])
        xs = [x for edge in ground['floors']['1'] for x in (edge[0], edge[2])]
        self.assertEqual((min(xs), max(xs)), (200.0, 450.0))

    def test_props_should_be_the_game_objects_on_their_compartments(self):
        handles = self._handles('prop')
        self.assertEqual([h['id'] for h in handles], ['0', '1'])
        self.assertEqual([h['chunk'] for h in handles], [0, 1])
        self.assertEqual(handles[0]['position'][:2], [50.0, 0.0])
        self.assertAlmostEqual(handles[0]['position'][2], HEIGHT + PROP_HEIGHT, places=5)
        # the file's (x, y, z, w) turn of 90 degrees about y, drawn by its transpose: the export's turn of -90 degrees
        # about z, (-x, z, -y, w)
        s = math.sin(math.pi / 4)
        self.assertEqual(handles[0]['rotation'][:2], [0.0, 0.0])
        self.assertEqual([round(v, 6) for v in handles[0]['rotation'][2:]], [round(-s, 6), round(s, 6)])
        self.assertEqual(handles[0]['label'], 'Prop 0 (model temp3)')
        self.assertEqual(handles[0]['match'], {'gob': 0})
        self.assertEqual(self._handles('prop', [1])[0]['id'], '1')

    def test_moved_prop_should_stand_on_the_floor(self):
        handle = self._handles('prop')[0]
        s = math.sin(math.pi / 8)
        changes, handles = apply_spatial_moves(
            self.id,
            self.block,
            self.data,
            'prop',
            [{'id': '0', 'position': at(120.0, 30.0, 99.0), 'rotation': [0.0, 0.0, s, math.cos(math.pi / 8)]}],
        )
        level_id = path_to_name(os.path.join(self.level, 'level.dat'))
        self.assertTrue(all(c['id'].startswith(level_id + '__gob_definitions/objects/0/') for c in changes))
        gob = self._file('level.dat')['gob_definitions']['objects'][0]
        self.assertEqual((gob['position']['x'], gob['position']['z']), (120.0, 30.0))
        self.assertAlmostEqual(gob['position']['y'], HEIGHT + PROP_HEIGHT, places=4)
        # the export's turn of 45 degrees about z: the file's quaternion of -45 degrees about y (the game draws the
        # transpose)
        self.assertEqual(gob['rotation'][0], 0.0)
        self.assertAlmostEqual(gob['rotation'][1], -s, places=6)
        self.assertNotEqual(handles[0]['position'], handle['position'])

    def test_prop_should_open_its_model_and_textures(self):
        self.block.spatial_edit_resource(self.id, 'prop')
        models = [m.as_dict() for m in self.block.spatial_models(self.data, 'prop', ['0', '1'], self.id)]
        levelg_id = path_to_name(os.path.join(self.level, 'levelG.o'))
        self.assertEqual(
            models, [{'name': 'temp3 (levelG.o)', 'resource_id': levelg_id, 'missing': None, 'watch_id': levelg_id}]
        )
        textures = self.block.spatial_textures(self.data, 'prop', ['0'], self.id)
        self.assertEqual([t.name for t in textures], ['0000'])
        self.assertTrue(textures[0].resource_id.startswith(path_to_name(os.path.join(self.level, 'level.fsh'))))

    def test_terrain_vertex_should_move_in_its_compartment(self):
        handles = self._handles('terrain', [1])
        self.assertTrue(handles and all(h['id'].startswith('1/') and h['chunk'] == 1 for h in handles))
        moved = handles[0]
        target = [moved['position'][0] + 1.0, moved['position'][1], moved['position'][2] + 2.0]
        changes, read_back = apply_spatial_moves(
            self.id, self.block, self.data, 'terrain', [{'id': moved['id'], 'position': target, 'rotation': None}]
        )
        compartment = path_to_name(os.path.join(os.path.dirname(self.level), 'comp02.o'))
        self.assertTrue(changes and all(c['id'] == compartment + '__sections_data' for c in changes))
        self.assertEqual([round(v, 4) for v in read_back[0]['position']], [round(v, 4) for v in target])
        # the other compartment keeps its vertex
        self.assertEqual(self._handles('terrain', [0])[0]['position'], moved['position'])
        models = self.block.spatial_models(self.data, 'terrain', [moved['id']], self.id)
        self.assertEqual([(m.name, m.resource_id) for m in models], [('comp02.o', compartment)])

    def test_terrain_vertices_of_more_compartments_than_the_file_cache_holds_should_keep_their_moves(self):
        moves = []
        for chunk in (0, 1):
            handle = self._handles('terrain', [chunk])[0]
            moves.append({'id': handle['id'], 'position': [handle['position'][0] + 1.0, *handle['position'][1:]]})
        # the compartments read during the change, each dropping the other from a cache of one file
        for name in ('comp01.o', 'comp02.o'):
            clear_file_cache(os.path.join(os.path.dirname(self.level), name))
        with mock.patch('library.loader._file_cache_size', return_value=1):
            _, read_back = apply_spatial_moves(self.id, self.block, self.data, 'terrain', moves)
        for move, handle in zip(moves, read_back):
            self.assertEqual([round(v, 4) for v in handle['position']], [round(v, 4) for v in move['position']])
        # the compartments' trees hold the moves
        for move in moves:
            self.assertEqual(
                [round(v, 4) for v in self.block.spatial_handle(self.data, 'terrain', move['id'])['position']],
                [round(v, 4) for v in move['position']],
            )

    def _floor_at(self, vertex_position, second_position=None):
        """comp02.viv with a floor of two quads, the first with a corner at a vertex of comp02.o (export space) and a
        border edge, the second 40 m away (or with a corner at `second_position`), and its grid"""
        from resources.eac.maps.nfs6_floor import floor_file_point, mesh_sim_grid, mesh_sim_normal

        x, y, z = floor_file_point(vertex_position)
        x2, y2, z2 = floor_file_point(second_position) if second_position else (x + 40, y, z)
        quads = [
            [(x, y, z), (x + 4, y, z), (x + 4, y, z - 4), (x, y, z - 4)],
            [(x2, y2, z2), (x2 + 4, y2, z2), (x2 + 4, y2, z2 - 4), (x2, y2, z2 - 4)],
        ]
        raw = struct.pack('<II', len(quads), 0)
        for q, corners in enumerate(quads):
            raw += b''.join(struct.pack('<3f', *c) for c in corners) + bytes(4)
            raw += (
                struct.pack('<3h', *mesh_sim_normal(corners)) + bytes(2) + (b'\x01' if q == 0 else b'\x00') + bytes(3)
            )
        corners32 = [[list(c) for c in q] for q in quads]
        raw += mesh_sim_grid(corners32, [True, False])
        path = os.path.join(os.path.dirname(self.level), 'comp02.viv')
        with open(path, 'wb') as f:
            f.write(_bigf([('mesh.sim', raw)]))
        clear_file_cache(path)
        self.files.append(path)
        return path_to_name(path), raw

    def _mesh_sim(self, viv_id):
        (_, _, data), _ = require_resource(viv_id)
        return bytes(data['children'][0]['item']['data'])

    def test_terrain_vertex_should_take_its_floor_along(self):
        from resources.eac.maps.nfs6_floor import floor_file_point, mesh_sim_grid, mesh_sim_normal

        compartment = path_to_name(os.path.join(os.path.dirname(self.level), 'comp02.o'))
        (_, model, model_data), _ = require_resource(compartment)
        vertex = model.spatial_handles(model_data, 'vertex')[0]
        viv_id, before = self._floor_at(vertex['position'])
        moved = next(h for h in self._handles('terrain', [1]) if h['id'] == f'1/{vertex["id"]}')
        target = [moved['position'][0] + 3.0, moved['position'][1], moved['position'][2] + 2.0]
        changes, _ = apply_spatial_moves(
            self.id, self.block, self.data, 'terrain', [{'id': moved['id'], 'position': target, 'rotation': None}]
        )
        # one change of the model and of its floor (compNN.viv mesh.sim, in its own tab)
        self.assertTrue(any(c['id'].startswith(compartment + '__') for c in changes))
        self.assertTrue(any(c['id'] == viv_id + '__children/0/item/data' for c in changes))
        raw = self._mesh_sim(viv_id)
        corners = [list(struct.unpack_from('<12f', raw, 8 + q * 64)) for q in range(2)]
        corners = [[c[k : k + 3] for k in range(0, 12, 3)] for c in corners]
        self.assertEqual([round(v, 4) for v in corners[0][0]], [round(v, 4) for v in floor_file_point(target)])
        self.assertEqual(struct.unpack_from('<3h', raw, 8 + 52), mesh_sim_normal(corners[0]))
        # the other quad as it was, the grid made again from the quads
        self.assertEqual(raw[8 + 64 : 8 + 128], before[8 + 64 : 8 + 128])
        self.assertEqual(raw[8 + 128 :], mesh_sim_grid(corners, [True, False]))
        # the same corner moved again in the compartment's own model editor follows too
        model.spatial_edit_resource(compartment, 'vertex')
        handle = model.spatial_handle(model_data, 'vertex', vertex['id'])
        again = [handle['position'][0], handle['position'][1] - 2.0, handle['position'][2]]
        changes, _ = apply_spatial_moves(
            compartment, model, model_data, 'vertex', [{'id': vertex['id'], 'position': again, 'rotation': None}]
        )
        self.assertTrue(any(c['id'] == viv_id + '__children/0/item/data' for c in changes))
        raw = self._mesh_sim(viv_id)
        self.assertEqual(
            [round(v, 4) for v in struct.unpack_from('<3f', raw, 8)], [round(v, 4) for v in floor_file_point(again)]
        )

    def test_vertices_swapped_in_one_change_should_keep_their_floor_corners_apart(self):
        # a turn of a symmetric selection: two vertices of comp02.o change places. The floor's corners are found where
        # the vertices were before the change, not where an earlier move of it put them, and the grid made once
        from resources.eac.maps.nfs6_floor import floor_file_point, mesh_sim_grid

        compartment = path_to_name(os.path.join(os.path.dirname(self.level), 'comp02.o'))
        (_, model, model_data), _ = require_resource(compartment)
        model.spatial_edit_resource(compartment, 'vertex')
        handles = model.spatial_handles(model_data, 'vertex')
        a = handles[0]
        b = next(h for h in handles if max(abs(p - q) for p, q in zip(h['position'], a['position'])) > 1)
        viv_id, _ = self._floor_at(a['position'], b['position'])
        changes, _ = apply_spatial_moves(
            compartment,
            model,
            model_data,
            'vertex',
            [
                {'id': a['id'], 'position': b['position'], 'rotation': None},
                {'id': b['id'], 'position': a['position'], 'rotation': None},
            ],
        )
        raw = self._mesh_sim(viv_id)
        corners = [list(struct.unpack_from('<12f', raw, 8 + q * 64)) for q in range(2)]
        corners = [[c[k : k + 3] for k in range(0, 12, 3)] for c in corners]
        self.assertEqual([round(v, 3) for v in corners[0][0]], [round(v, 3) for v in floor_file_point(b['position'])])
        self.assertEqual([round(v, 3) for v in corners[1][0]], [round(v, 3) for v in floor_file_point(a['position'])])
        self.assertEqual(raw[8 + 128 :], mesh_sim_grid(corners, [True, False]))

    def test_floor_grid_should_list_the_quads_of_each_cell_borders_first(self):
        from resources.eac.maps.nfs6_floor import mesh_sim_grid

        # three quads along x: 0..10, 30..40 (a border), 60..70; cells centred on x = 0, 32, 64
        quads = [
            [(x0, 0.0, 0.0), (x0 + 10, 0.0, 0.0), (x0 + 10, 0.0, 10.0), (x0, 0.0, 10.0)] for x0 in (0.0, 30.0, 60.0)
        ]
        grid = mesh_sim_grid(quads, [False, True, False])
        ox, oz, sx, sz, nx, nz = struct.unpack_from('<4f2i', grid)
        # round(70 / 32) + 1 cells along x
        self.assertEqual((ox, oz, sx, sz, nx, nz), (0.0, 0.0, 32.0, 32.0, 3, 1))
        cells = [struct.unpack_from('<HHI', grid, 24 + 8 * k) for k in range(nx)]
        lists, at = [], 24 + 8 * nx
        for count, _, _ in cells:
            lists.append(list(struct.unpack_from(f'<{count}H', grid, at)))
            at += 2 * count
        self.assertEqual(lists, [[0], [1], [2]])
        self.assertEqual([c[1] for c in cells], [0, 1, 0])
        # a border quad joining a cell is swapped in after the earlier borders
        quads.append([(20.0, 0.0, 0.0), (40.0, 0.0, 0.0), (40.0, 0.0, 10.0), (20.0, 0.0, 10.0)])
        grid = mesh_sim_grid(quads, [False, False, False, True])
        nx = struct.unpack_from('<i', grid, 16)[0]
        cells = [struct.unpack_from('<HHI', grid, 24 + 8 * k) for k in range(nx)]
        at = 24 + 8 * nx + 2 * cells[0][0]
        self.assertEqual(list(struct.unpack_from(f'<{cells[1][0]}H', grid, at)), [3, 1])

    def test_viewer_chunks_should_hold_the_props(self):
        from serializers import get_serializer

        out = os.path.join(self.tmp.name, 'export')
        serializer = get_serializer(self.block, self.data)
        result = serializer.serialize_chunks(self.data, out, self.id, self.block, [0, 1])
        self.assertEqual(result['chunk_count'], 2)
        with open(os.path.join(out, 'terrain_chunk_0_extra.json')) as f:
            dummies = json.load(f)['dummies']
        self.assertEqual([d['properties']['gob'] for d in dummies], [0])
        model = dummies[0]['properties']['model_ref_id']
        self.assertTrue(model.startswith('temp3-'))
        self.assertTrue(os.path.isfile(os.path.join(out, 'props', model, 'geometry.obj')))
        before = {k: c['fingerprint'] for k, c in result['chunks'].items()}
        apply_spatial_moves(
            self.id, self.block, self.data, 'prop', [{'id': '1', 'position': [310.0, 400.0, 0.0], 'rotation': None}]
        )
        after = serializer.serialize_chunks(self.data, out, self.id, self.block, [0, 1])['chunks']
        self.assertEqual(after[0]['fingerprint'], before[0])
        self.assertNotEqual(after[1]['fingerprint'], before[1])

    def test_chunks_should_be_the_shown_compartments_with_a_model(self):
        from serializers import get_serializer

        self.assertEqual(race.Nfs6Race.of(self.data, self.id).chunks_of([[10, 10], [300, 10]]), [0, 1])
        # comp01 without its model: no chunk, the viewer's chunk 0 is comp02, which every handle falls in
        os.remove(os.path.join(os.path.dirname(self.level), 'comp01.o'))
        self.assertEqual(race.Nfs6Race.of(self.data, self.id).chunks_of([[10, 10], [300, 10]]), [0, 0])
        self.assertEqual([h['chunk'] for h in self._handles('prop')], [0, 0])
        self.assertEqual({h['chunk'] for h in self._handles('route_point')}, {0})
        out = os.path.join(self.tmp.name, 'export')
        result = get_serializer(self.block, self.data).serialize_chunks(self.data, out, self.id, self.block, [0])
        self.assertEqual(result['chunk_count'], 1)
        with open(os.path.join(out, 'terrain_chunk_0_extra.json')) as f:
            self.assertEqual([d['properties']['gob'] for d in json.load(f)['dummies']], [0, 1])

    def _chunk_triangles(self, out: str, k: int):
        """The triangles (corners, export space) and the texture of each part of the chunk export's
        "terrain_chunk_<k>.bin" / ".json" (`write_nfs6_meshes`)"""
        with open(os.path.join(out, f'terrain_chunk_{k}.json')) as f:
            chunk = json.load(f)
        with open(os.path.join(out, f'terrain_chunk_{k}.bin'), 'rb') as f:
            raw = f.read()
        triangles, textures = [], []
        for part in chunk['parts']:
            at, _ = part['buffers']['position']
            positions = struct.unpack_from(f'<{3 * part["vertices"]}f', raw, at)
            at, count = part['indices']
            indices = struct.unpack_from(f'<{count}I', raw, at)
            for t in range(0, count, 3):
                triangles.append([list(positions[3 * i : 3 * i + 3]) for i in indices[t : t + 3]])
            textures.append(part['textures'])
        return triangles, textures

    def test_terrain_polygons_should_be_the_triangles_the_export_draws_at_the_vertex_handles(self):
        from serializers import get_serializer

        kinds = {k['kind']: k for k in self.block.schema['spatial_edit']}
        self.assertEqual(kinds['terrain']['rotate_axes'], 'xyz')
        self.assertEqual(
            (kinds['terrain_polygon']['polygons_of'], kinds['terrain_polygon']['title']), ('terrain', 'Polygons')
        )
        polygons = self._handles('terrain_polygon', [1])
        vertices = {h['id']: h['position'] for h in self._handles('terrain', [1])}
        compartment = path_to_name(os.path.join(os.path.dirname(self.level), 'comp02.o'))
        self.assertTrue(polygons)
        for polygon in polygons:
            self.assertTrue(polygon['id'].startswith('1/'))
            self.assertEqual(polygon['chunk'], 1)
            # every corner a vertex handle of its chunk, where that one is
            self.assertEqual([vertices[v] for v in polygon['vertices']], polygon['corners'])
            # the compartments' states cull no side
            self.assertTrue(polygon['two_sided'])
            self.assertEqual(polygon['resource_id'], compartment)
        self.assertEqual(polygons[0]['label'], 'comp02.o: Triangle 0 of mesh 0 (CameraMeshShape)')
        self.assertEqual(self.block.spatial_handle(self.data, 'terrain_polygon', polygons[5]['id']), polygons[5])
        # the export's triangles of the chunk, but those with two corners at one place, are the polygons' corners in
        # their order: the same side up
        out = os.path.join(self.tmp.name, 'export')
        get_serializer(self.block, self.data).serialize_chunks(self.data, out, self.id, self.block, [1])
        triangles, _ = self._chunk_triangles(out, 1)
        drawn = [t for t in triangles if len({tuple(c) for c in t}) == 3]
        self.assertEqual(sorted(drawn), sorted(p['corners'] for p in polygons))
        with self.assertRaises(ValueError):
            self.block.spatial_move(self.data, 'terrain_polygon', polygons[0]['id'], [0, 0, 0], None)

    def test_terrain_polygon_texture_should_be_its_mesh_s_reference_and_redraw_its_chunk(self):
        import copy

        from library.changes_service import ChangesService
        from resources.eac.maps.nfs6_level import texture_reference_value
        from serializers import get_serializer

        # the location's track.fsh: the compartments' images "0000" and "0001"
        location = os.path.dirname(self.level)
        fsh_path = os.path.join(location, 'track.fsh')
        _, fsh, fsh_data = require_file(os.path.join(EAGL_SAMPLE, 'Tex1.fsh'))
        second = copy.deepcopy(dict(fsh_data['children'][0]))
        second['alias'] = '0001'
        with open(fsh_path, 'wb') as f:
            f.write(fsh.pack({**fsh_data, 'children': [dict(fsh_data['children'][0]), second]}))
        self.files.append(fsh_path)
        serializer = get_serializer(self.block, self.data)
        values = {'0000': texture_reference_value('0000'), '0001': texture_reference_value('0001')}
        self.assertEqual(values['0001'] - values['0000'], 1)
        self.assertEqual(
            serializer.area_textures(self.data, self.block, self.id),
            {'track': {values['0000']: 't0000', values['0001']: 't0001'}},
        )
        polygon = self._handles('terrain_polygon', [1])[0]
        properties = polygon['properties']
        self.assertEqual((properties['texture'], properties['shader']), ('0000', 'EASTexture_Skin'))
        compartment_path = os.path.join(location, 'comp02.o')
        compartment = path_to_name(compartment_path)
        model = require_file(compartment_path)[2]
        offset = properties['texture_name_offset']
        self.assertEqual(bytes(model['sections_data'][offset : offset + 4]), b'0000')
        textures = self.block.spatial_textures(self.data, 'terrain_polygon', [polygon['id']], self.id)
        self.assertEqual([t.name for t in textures], ['0000'])
        self.assertTrue(textures[0].resource_id.startswith(path_to_name(fsh_path)))
        models = self.block.spatial_models(self.data, 'terrain_polygon', [polygon['id']], self.id)
        self.assertEqual([m.resource_id for m in models], [compartment])
        out = os.path.join(self.tmp.name, 'export')
        before = serializer.serialize_chunks(self.data, out, self.id, self.block, [0, 1])['chunks']
        # every image of track.fsh written: the panel's choices
        self.assertTrue(all(os.path.isfile(os.path.join(out, 'textures', f'{n}.png')) for n in ('t0000', 't0001')))
        self.assertEqual(self._chunk_triangles(out, 1)[1], [['t0000']])

        # the panel's edits: the name of the reference, then a corner's texture coordinates, changes of the
        # compartment's bytes (unsaved: the chunk export reads its data in memory)
        def change(index, old, new):
            ChangesService.on_fe_update(
                {
                    'newLocalRevision': ChangesService.local_revision + 1,
                    'poppedChanges': 0,
                    'newChanges': [
                        {
                            'op': 'binary_delta',
                            'id': f'{compartment}__sections_data',
                            'timestamp': 0,
                            'index': index,
                            'oldPart': list(old),
                            'newPart': list(new),
                        }
                    ],
                }
            )

        ChangesService.clear()
        self.addCleanup(ChangesService.clear)
        self.addCleanup(clear_file_cache, compartment_path)
        change(offset, b'0000', b'0001')
        after = serializer.serialize_chunks(self.data, out, self.id, self.block, [0, 1])['chunks']
        self.assertEqual(after[0]['fingerprint'], before[0]['fingerprint'])
        self.assertNotEqual(after[1]['fingerprint'], before[1]['fingerprint'])
        self.assertEqual(self._chunk_triangles(out, 1)[1], [['t0001']])
        polygon = self.block.spatial_handle(self.data, 'terrain_polygon', polygon['id'])
        self.assertEqual(polygon['properties']['texture'], '0001')
        uv = polygon['uvs'][0]
        change(uv['offset'], struct.pack('<2f', uv['u'], uv['v']), struct.pack('<2f', 0.25, 0.75))
        again = serializer.serialize_chunks(self.data, out, self.id, self.block, [0, 1])['chunks']
        self.assertNotEqual(again[1]['fingerprint'], after[1]['fingerprint'])
        polygon = self.block.spatial_handle(self.data, 'terrain_polygon', polygon['id'])
        self.assertEqual((polygon['uvs'][0]['u'], polygon['uvs'][0]['v']), (0.25, 0.75))
