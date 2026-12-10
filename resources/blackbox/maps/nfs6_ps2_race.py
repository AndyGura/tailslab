"""An NFS Hot Pursuit 2 (PS2) race of its track bundle (TRACKS/TRACKB<track>.LZC, `Nfs6Ps2TrackBundle`) as the track
viewer's route editing and "Save as track" write it (SLUS_203.62; nfs-web's port of the race code,
src/nfs6/nfs6-physics: trackpath.c, trackroute_init.c, trackroute_reverse.c, racestandings.c, race.c; the checks of the
rules below against the 30 tracks: nfs-web decomp/nfs6_ps2/port-work/track-editor/):

- the race route: path 0 of the track paths 0x80034147 (points 0x34149, record 0x34148). TrackPathManager::Init
  0x2078e8 makes each path a QuickSpline (Catmull-Rom; a loop wrapped, an open path's ends extrapolated: end type 2)
  whose control points carry their arc length, 16 chords a segment (CalibrateLength 0x23dc00): the stored point
  distances and the record's end_distance are these (within 0.02 m on every track; an open path's length goes one
  segment past its last point). A car's route distance (TrackPathCoordinate, UpdatePosition 0x208048: its nearest
  point, kept while within 128 m, that point's neighbours and near points of other paths, the spline parameter found
  from the last one) is its path's start distance + the arc length there x its scale; the race's progress, laps, the
  timing lines (Race::FigureOutBoundaries 0x147b20: the lap fraction of a marker's coordinate) and the grid's
  headings (AddRacingCar 0x149f10: the route's direction at the slot) follow it;
- what the files derive from it, made again as they have it: the branches (paths 1..: shortcuts) map their own length
  onto the route between their start and end distances (scale = (end - start) / the branch's length, a point's
  distance start + its arc length x scale: exact on every branch); their start and end keep the files' offsets from
  their first and last points' projections on the route; the near points of every point (the three nearest points
  of other paths, those flagged 0x100 none; the files' are near ones, not always the nearest); the route distance of
  every point of the routes 0x34121 (the AI racers' racing lines, the traffic's lanes): TrackPathCoordinate walked along
  the route from its first point, as TrackRoute::SetFirstAndLast 0x1c2600 walks it (within 0.06 m of the files' on all
  30 tracks); the start grids and timing lines (position markers 0x34146, `route_markers`);
- reversing the route bakes the game's backward race into the bundle (InitTrackRoutes(0) 0x1c3250: ReverseRoutes
  0x1c2ab8, ReverseSigns 0x1c1060): the AI racers' routes (1..49) turned around as the game turns them, the signposts
  onto them pointing at the turned points, the branches turned, the forward and backward start lines and objects
  swapped (scenery instance flags 0x4 / 0x8: the barriers and start banners of each direction).

The rest stays the bundle's: its ground and walls (0x34130..0x34133: the ground around its own roads, walled in;
`route_off_ground` tells the route points off it), the routes' points and driving lines (the AI and the traffic drive
them: a route away from them has no AI there) and signposts, the sceneries (the barriers closing the roads the race
does not drive), the collision volumes; the track's settings (GLOBALB 0x34201: name, point to point, the AI's start
route). A track is one bundle: nothing of the other tracks' bundles is read."""

import math
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from resources.blackbox.maps.nfsu_race import (
    BACKWARD_FINISH_LINE,
    BACKWARD_START_LINE,
    BACKWARD_STARTING_POSITION,
    FORWARD_FINISH_LINE,
    FORWARD_START_LINE,
    FORWARD_STARTING_POSITION,
    MARKER_NAMES,
    POSITION_MARKERS_CHUNK,
    ROUTE_SPLINE_SPACING,
    SPLIT_TIME_BOUNDARY_1,
    SPLIT_TIME_BOUNDARY_2,
    TRACK_PATH_POINTS_CHUNK,
    TRACK_PATH_RECORDS_CHUNK,
    TRACK_PATHS_CHUNK,
    RaceLineRules,
    RouteLines,
    RouteSpline,
    float32,
    nfsu_route,
    race_ground,
    route_off_ground,
    sub_chunk,
    top_chunk,
    with_values,
    write_file,
)

ROUTES_CHUNK = 0x00034121
SIGNPOSTS_CHUNK = 0x00034122
SCENERY_CHUNK = 0x80034100
SCENERY_INSTANCES_CHUNK = 0x00034103
THIS_TRACK_INFO_CHUNK = 0x00034200
TRACK_INFOS_CHUNK = 0x00034201

SPLIT_TIME_BOUNDARY_3 = 0xE5FAE1D1
ROUTE_MARKER_NAMES = frozenset(
    {
        FORWARD_STARTING_POSITION,
        BACKWARD_STARTING_POSITION,
        FORWARD_START_LINE,
        BACKWARD_START_LINE,
        FORWARD_FINISH_LINE,
        BACKWARD_FINISH_LINE,
        SPLIT_TIME_BOUNDARY_1,
        SPLIT_TIME_BOUNDARY_2,
        SPLIT_TIME_BOUNDARY_3,
    }
)
PS2_MARKER_NAMES = {**MARKER_NAMES, SPLIT_TIME_BOUNDARY_3: 'SplitTimeBoundary3'}
# a marker's twin of the other race direction (a reversed route's)
_OTHER_DIRECTION = {
    FORWARD_STARTING_POSITION: BACKWARD_STARTING_POSITION,
    BACKWARD_STARTING_POSITION: FORWARD_STARTING_POSITION,
    FORWARD_START_LINE: BACKWARD_START_LINE,
    BACKWARD_START_LINE: FORWARD_START_LINE,
    FORWARD_FINISH_LINE: BACKWARD_FINISH_LINE,
    BACKWARD_FINISH_LINE: FORWARD_FINISH_LINE,
}

# CalibrateLength's chords per segment (TrackPathManager::Init 0x2078e8 calls it with 0x10)
SPLINE_STEPS = 16
# where the game's tracks have their lines (all 30): a loop's backward start line 72.5 m before the forward one, the
# start of a point to point race 65..160 m after its first point, its finish 120..400 m before its end; a new route's
# start line 80 m after its first point, a point to point race's finish 80 m before its end
LINE_RULES = RaceLineRules(start_distance=80.0, backward_offset=-72.5, finish_margin=80.0, min_open_start=65.0)
SPLIT_LINES = (SPLIT_TIME_BOUNDARY_1, SPLIT_TIME_BOUNDARY_2, SPLIT_TIME_BOUNDARY_3)
# a split line is kept where it is while its marker is this near to the route (m): the game takes its coordinate
# wherever it is (track 11's second split is 194 m off the route)
SPLIT_KEPT_DISTANCE = 250.0
# the grid: car i 10 + 7.5 x i m behind its start line, the two columns 5 m apart (left first), as the tracks have it
GRID_FIRST = 10.0
GRID_SPACING = 7.5
GRID_SIDE = 2.5
GRID_PLACES = 8
# a route point's distance changed by less is kept
DISTANCE_TOLERANCE = 0.01
# the near points of a track path point (TrackPathPoint, 3 indexes)
NEAR_POINTS = 3
# points of a branch with this flag (the high byte of `path`) have no near points
NO_NEAR_POINTS_FLAG = 0x100
# scenery instances drawn in forward / backward races only (DrawAScenery 0x14fe18)
FORWARD_ONLY = 0x4
BACKWARD_ONLY = 0x8
# AI racers' routes are numbered below this, the traffic's from it (TrackRouteManager::ReverseRoutes 0x1c2ab8)
TRAFFIC_ROUTES = 50


def route_spline(points: List[List[float]], closed: bool) -> RouteSpline:
    """A path as the game's QuickSpline (TrackPathManager::Init): an open path's ends extrapolated, 16 chords a
    segment"""
    return RouteSpline(points, closed, ends='extrapolated', steps=SPLINE_STEPS)


def _paths(read_data: dict) -> Tuple[int, dict, int, int]:
    top = top_chunk(read_data, TRACK_PATHS_CHUNK)
    paths = read_data['chunks'][top]['data']
    return top, paths, sub_chunk(paths, TRACK_PATH_RECORDS_CHUNK), sub_chunk(paths, TRACK_PATH_POINTS_CHUNK)


# the game's QuickSpline and TrackPathCoordinate (a route distance at a position)

# Catmull-Rom basis (x 0.5) and its first derivative, rows by control point (InitBasisMatricies 0x23cdd0)
_BASIS = ((0, -1, 2, -1), (2, 0, -5, 3), (0, 1, 4, -3), (0, 0, -1, 1))
_BASIS_D1 = ((-1, 4, -3, 0), (0, -10, 9, 0), (1, 8, -9, 0), (0, -2, 3, 0))


class QuickSpline:
    """A path's spline as SLUS_203.62's QuickSpline: control points (x, y, w = arc length up to it, CalibrateLength
    0x23dc00 of 16 chords a segment), a loop's end points wrapped (end type 0), an open path's extrapolated (type 2,
    FixupEndpoints 0x23d368, GenerateExtrapolatedControlPoints 0x23d600); `point(t)` at a parameter (GetPoint
    0x23d708), `closest_param` (FindClosestParam 0x23da08)"""

    def __init__(self, points: List[List[float]], closed: bool):
        self.closed = closed
        self.n = len(points)
        self.cp = [[p[0], p[1], 0.0] for p in points]
        self.length = 0.0
        total = 0.0
        for i in range(self.n):
            self.cp[i][2] = total
            previous = self.point(i)
            for j in range(1, SPLINE_STEPS + 1):
                q = self.point(i + j / SPLINE_STEPS)
                total += math.hypot(q[0] - previous[0], q[1] - previous[1])
                previous = q
        self.length = total

    def _ends(self):
        n, cp, length = self.n, self.cp, self.length
        if self.closed:
            before = [cp[n - 1][0], cp[n - 1][1], cp[n - 1][2] - length]
            return before, [
                [cp[0][0], cp[0][1], length + cp[0][2]],
                [cp[1 % n][0], cp[1 % n][1], length + cp[1 % n][2]],
            ]
        before = [2 * cp[0][k] - cp[1][k] for k in range(3)]
        end = [2 * cp[n - 1][k] - cp[n - 2][k] for k in range(3)]
        if length != 0:
            before[2] = -cp[1][2]
            end[2] = 2 * length - cp[n - 1][2]
        return before, [end]

    def _four(self, i: int):
        n, cp = self.n, self.cp
        before, after = self._ends()
        if not self.closed and (i < 0 or i >= n - 1):
            start = i - 1
            res = []
            for k in range(4):
                index = start + k
                if index < -1:
                    res.append([cp[0][c] + (cp[0][c] - cp[1][c]) * -index for c in range(3)])
                elif index > n:
                    res.append([cp[n - 1][c] + (cp[n - 1][c] - cp[n - 2][c]) * (index - n + 1) for c in range(3)])
                elif index == -1:
                    res.append(before)
                elif index == n:
                    res.append(after[0])
                else:
                    res.append(cp[index])
            return res
        return [before if j == -1 else after[j - n] if j >= n else cp[j] for j in range(i - 1, i + 3)]

    def clamp(self, t: float) -> float:
        return t % self.n if self.closed else t

    def point(self, t: float, derivative: int = 0) -> List[float]:
        """(x, y, w) at the parameter `t` (`derivative` 1: the tangent)"""
        t = self.clamp(t)
        i = math.floor(t)
        u = t - i
        points = self._four(i)
        powers = (1.0, u, u * u, u * u * u)
        basis = _BASIS_D1 if derivative else _BASIS
        weights = [0.5 * sum(basis[r][c] * powers[c] for c in range(4)) for r in range(4)]
        return [sum(points[r][k] * weights[r] for r in range(4)) for k in range(3)]

    def closest_param(self, p, t: float, tolerance: float = 0.05) -> float:
        """The parameter of the point of the spline nearest to `p` from `t` on: Newton / secant steps of at most 1,
        halved when a step changes sign, until the distance along the tangent is under `tolerance`"""
        previous_error, max_step, previous_step = 0.0, 1.0, 0.0
        for _ in range(998):
            position = self.point(t)
            tangent = self.point(t, 1)
            tangent_length = math.hypot(tangent[0], tangent[1])
            if tangent_length == 0:
                return t
            error = ((p[0] - position[0]) * tangent[0] + (p[1] - position[1]) * tangent[1]) / tangent_length
            if abs(error) < tolerance:
                return t
            slope = tangent_length
            if previous_step != 0:
                slope = (previous_error - error) / previous_step
                if slope == 0:
                    return t
            step = max(-max_step, min(max_step, error / slope))
            t = self.clamp(t + step)
            if step * previous_step < 0:
                max_step *= 0.5
            previous_step = step
            previous_error = error
        return t


class TrackPaths:
    """The track paths (records, points as the chunk holds them) with their splines, for `Coordinate`"""

    def __init__(self, records: List[dict], points: List[dict]):
        self.records = records
        self.points = points
        self.splines = [
            QuickSpline([[p['x'], p['y']] for p in points[r['first_point'] : r['end_point']]], bool(r['is_closed']))
            if r['end_point'] - r['first_point'] > 1
            else None
            for r in records
        ]

    def gap(self, k: int, p) -> float:
        q = self.points[k]
        return math.hypot(q['x'] - p[0], q['y'] - p[1])

    def closest_point(self, p) -> Optional[int]:
        """The point of any path nearest to `p` (FindClosestPoint 0x207c68)"""
        best, best_gap = None, 0.0
        for record in self.records:
            for k in range(record['first_point'], record['end_point']):
                gap = self.gap(k, p)
                if best is None or gap < best_gap:
                    best, best_gap = k, gap
        return best

    def adjacent(self, p, k: int) -> int:
        """Of the point `k` and its neighbours on its path (a loop wrapped) the one nearest to `p`
        (FindClosestAdjacentPointOnSamePath 0x207ed0)"""
        record = self.records[self.points[k]['path'] & 0xFF]
        candidates = [k]
        if k != record['first_point']:
            candidates.append(k - 1)
        elif record['is_closed']:
            candidates.append(record['end_point'] - 1)
        if k != record['end_point'] - 1:
            candidates.append(k + 1)
        elif record['is_closed']:
            candidates.append(record['first_point'])
        return min(candidates, key=lambda j: self.gap(j, p))


class Coordinate:
    """A TrackPathCoordinate: the route distance of positions it is moved to one after the other (UpdatePosition
    0x208048)"""

    def __init__(self, paths: TrackPaths):
        self.paths = paths
        self.point: Optional[int] = None
        self.param = 0.0
        self.position = (0.0, 0.0)
        self.distance = 0.0
        self.path = 0

    def update(self, p) -> float:
        paths = self.paths
        point = self.point
        if point is None or math.hypot(p[0] - self.position[0], p[1] - self.position[1]) > 128:
            point = paths.closest_point(p)
            if point is None:
                return 0.0
        point = paths.adjacent(p, point)
        best = paths.gap(point, p)
        old, param = self.point, self.param
        for near in paths.points[point]['near_points']:
            if 0 <= near < len(paths.points) and paths.gap(near, p) < best:
                point, best = near, paths.gap(near, p)
        index = paths.points[point]['path'] & 0xFF
        record, spline = paths.records[index], paths.splines[index]
        if point != old:
            self.point = point
            param = float(point - record['first_point'])
        if spline is None:
            self.position, self.path, self.distance = (p[0], p[1]), index, record['start_distance']
            return self.distance
        param = spline.closest_param(p, param)
        self.param = param
        self.position = (p[0], p[1])
        self.path = index
        self.distance = record['start_distance'] + spline.point(param)[2] * record['scale']
        return self.distance


# the track paths of a route


def nfs6_ps2_route(read_data: dict) -> Tuple[List[List[float]], bool]:
    """Points [x, y] of the race route (path 0, a loop's closing point left out) and whether it is a loop"""
    return nfsu_route(read_data)


def _near_points(points: List[dict], owners: List[int], candidate: List[bool]) -> List[List[int]]:
    """The near points of every point: the `NEAR_POINTS` nearest points of other paths (`owners`: the path of each,
    -1 for a loop's closing point; `candidate`: the points which can be near ones), -1 for none; none for a point
    flagged `NO_NEAR_POINTS_FLAG`"""
    import numpy as np

    xy = np.array([[p['x'], p['y']] for p in points], dtype=np.float64).reshape(-1, 2)
    owner = np.array(owners)
    allowed = np.array(candidate, dtype=bool)
    res = []
    for k, p in enumerate(points):
        if p['path'] & NO_NEAR_POINTS_FLAG:
            res.append([-1] * NEAR_POINTS)
            continue
        own = owners[k] if owners[k] >= 0 else 0
        mask = allowed & (owner != own)
        indexes = np.flatnonzero(mask)
        gaps = ((xy[indexes] - xy[k]) ** 2).sum(axis=1)
        nearest = [int(indexes[j]) for j in np.argsort(gaps, kind='stable')[:NEAR_POINTS]]
        res.append(nearest + [-1] * (NEAR_POINTS - len(nearest)))
    return res


def track_path_values(
    read_data: dict, points: List[List[float]], closed: bool, reverse: bool = False
) -> Tuple[Dict[str, Any], List[dict], List[dict]]:
    """The track paths of a race route `points` (path 0; `closed`: a loop): its record and points (the distances the
    game's spline gives, a loop's closing point a copy of its first one), the branches after them (turned around too
    with `reverse`: the route was reversed), their start and end distances keeping the offsets the files have from
    their projections on the route, their scale and point distances; every point's near points. Returns the values
    (the records and points, whole lists) and the new records and points"""
    top, paths, records_index, points_index = _paths(read_data)
    records = paths['sub_chunks'][records_index]['data']['paths']
    stored = paths['sub_chunks'][points_index]['data']['points']
    spline = route_spline(points, closed)
    old_points, old_closed = nfs6_ps2_route(read_data)
    old_spline = route_spline(old_points, old_closed) if len(old_points) > 1 else None
    new_points = [
        {'x': float32(p[0]), 'y': float32(p[1]), 'path': 0, 'near_points': [-1] * NEAR_POINTS, 'distance': float32(d)}
        for p, d in zip(points, spline.distances)
    ]
    owners = [0] * len(new_points)
    if closed:
        new_points.append({**new_points[0], 'distance': 0.0})
        owners.append(-1)
    new_records = [
        {
            'path_index': 0,
            'is_closed': int(closed),
            'first_point': 0,
            'end_point': len(points),
            'num_points': len(points),
            'start_distance': 0.0,
            'end_distance': float32(spline.length),
            'scale': 1.0,
            'first_position': {'x': float32(points[0][0]), 'y': float32(points[0][1])},
            'last_position': {'x': float32(points[-1][0]), 'y': float32(points[-1][1])},
            'spline': 0,
        }
    ]
    length = spline.length

    def moved(distance: float, xy) -> float:
        """A branch end's route distance `distance` of the point `xy`, moved with that point's projection"""
        new = float(spline.project([xy])[0][0])
        if old_spline is None:
            return new
        offset = distance - float(old_spline.project([xy])[0][0])
        if old_closed and old_spline.length > 0:
            offset = (offset + old_spline.length / 2) % old_spline.length - old_spline.length / 2
        return new - offset if reverse else new + offset

    for record in records:
        if record['path_index'] == 0:
            continue
        branch = [dict(p) for p in stored[record['first_point'] : record['end_point']]]
        if len(branch) < 2:
            # no spline: kept as it is (a record's index is its path's number)
            new_records.append({**record, 'first_point': len(new_points), 'end_point': len(new_points) + len(branch)})
            new_points += branch
            owners += [record['path_index']] * len(branch)
            continue
        first, last = [branch[0]['x'], branch[0]['y']], [branch[-1]['x'], branch[-1]['y']]
        start = moved(record['start_distance'], first)
        end = moved(record['end_distance'], last)
        if reverse:
            branch.reverse()
            start, end = end, start
        if closed and length > 0:
            start %= length
            end = start + (end - start) % length
        branch_spline = route_spline([[p['x'], p['y']] for p in branch], bool(record['is_closed']))
        scale = (end - start) / branch_spline.length if branch_spline.length > 0 and end > start else 1.0
        first_index = len(new_points)
        for p, d in zip(branch, branch_spline.distances):
            new_points.append({**p, 'near_points': [-1] * NEAR_POINTS, 'distance': float32(start + d * scale)})
            owners.append(record['path_index'])
        new_records.append(
            {
                **record,
                'first_point': first_index,
                'end_point': len(new_points),
                'num_points': len(branch),
                'start_distance': float32(start),
                'end_distance': float32(end),
                'scale': float32(scale),
                'first_position': {'x': branch[0]['x'], 'y': branch[0]['y']},
                'last_position': {'x': branch[-1]['x'], 'y': branch[-1]['y']},
            }
        )
    candidate = [o >= 0 and not p['path'] & NO_NEAR_POINTS_FLAG for p, o in zip(new_points, owners)]
    for p, near in zip(new_points, _near_points(new_points, owners, candidate)):
        p['near_points'] = near
    if closed:
        new_points[len(points)]['near_points'] = list(new_points[0]['near_points'])
    base = f'chunks/{top}/data/sub_chunks'
    values = {
        f'{base}/{records_index}/data/paths': new_records,
        f'{base}/{points_index}/data/points': new_points,
    }
    return values, new_records, new_points


# the routes


def _routes(read_data: dict) -> Tuple[Optional[int], List[dict]]:
    top = top_chunk(read_data, ROUTES_CHUNK)
    if top is None or 'routes' not in read_data['chunks'][top]['data']:
        return None, []
    return top, read_data['chunks'][top]['data']['routes']


def route_point_distances(routes: List[dict], records: List[dict], points: List[dict]) -> List[List[float]]:
    """The route distance of every point of the routes: a TrackPathCoordinate of the track paths (`records`, `points`)
    walked along each route from its first point (TrackRoute::SetFirstAndLast 0x1c2600 walks them so)"""
    paths = TrackPaths(records, points)
    res = []
    for route in routes:
        coordinate = Coordinate(paths)
        res.append([coordinate.update((p['position']['x'], p['position']['y'])) for p in route['points']])
    return res


def _route_distance_values(read_data: dict, records: List[dict], points: List[dict]) -> Dict[str, Any]:
    top, routes = _routes(read_data)
    values = {}
    for r, (route, distances) in enumerate(zip(routes, route_point_distances(routes, records, points))):
        for k, (point, distance) in enumerate(zip(route['points'], distances)):
            value = float32(distance)
            if abs(value - point['distance']) > DISTANCE_TOLERANCE:
                values[f'chunks/{top}/data/routes/{r}/points/{k}/distance'] = value
    return values


def reversed_route(route: dict) -> dict:
    """An AI racer's route turned around as the game turns it for a backward race (TrackRoute::ReverseRoute 0x1c2338):
    the points' data (position .. flags) in the other order, each moved to the end of its segment
    (TrackRoutePoint::ReversePoint 0x1c1570: position + forward x next_distance, forward = (dir, forward_z)), its
    direction and slopes negated, widths swapped; the driving lines' halves (0..9, 10..19) swapped in each point and in
    the route's line records; flags bit 1 toggled. The distances are made again apart"""
    head = (
        'position',
        'direction',
        'next_distance',
        'width_left',
        'width_right',
        'side_z',
        'forward_z',
        'distance',
        'flags',
    )
    old = route['points']
    n = len(old)
    swap_halves = lambda values: [*values[10:20], *values[:10], *values[20:]]
    points = []
    for i in range(n):
        source = old[n - 1 - i]
        p = {**old[i], **{key: source[key] for key in head}}
        along = p['next_distance']
        position, direction = p['position'], p['direction']
        p['position'] = {
            'x': float32(position['x'] + direction['x'] * along),
            'y': float32(position['y'] + direction['y'] * along),
            'z': float32(position['z'] + p['forward_z'] * along),
        }
        p['direction'] = {'x': -direction['x'], 'y': -direction['y']}
        p['forward_z'], p['side_z'] = -p['forward_z'], -p['side_z']
        p['width_left'], p['width_right'] = p['width_right'], p['width_left']
        p['line_offsets'] = swap_halves(list(p['line_offsets']))
        p['line_speeds'] = swap_halves(list(p['line_speeds']))
        points.append(p)
    return {
        **route,
        'points': points,
        'driving_lines': swap_halves(list(route['driving_lines'])),
        'flags': route['flags'] ^ 2,
    }


def _reversed_values(read_data: dict) -> Tuple[Dict[str, Any], List[dict]]:
    """The routes, signposts and scenery instances of the backward race made the forward one: the AI racers' routes
    turned (`reversed_route`; the traffic's lanes exist in both directions: kept), the signposts onto them pointing at
    the turned points with bit 3 of their kind (the other direction) toggled (Signpost::ReverseSigns 0x1c1060), the
    instances drawn in one race direction only drawn in the other. Returns the values and the routes"""
    values: Dict[str, Any] = {}
    top, routes = _routes(read_data)
    routes = [
        reversed_route(r) if r['number'] < TRAFFIC_ROUTES else {**r, 'points': [dict(p) for p in r['points']]}
        for r in routes
    ]
    if top is not None:
        values[f'chunks/{top}/data/routes'] = routes
    signposts_top = top_chunk(read_data, SIGNPOSTS_CHUNK)
    if signposts_top is not None and 'signposts' in read_data['chunks'][signposts_top]['data']:
        by_number = {r['number']: r for r in routes}
        signposts = []
        for s in read_data['chunks'][signposts_top]['data']['signposts']:
            if s['route'] < TRAFFIC_ROUTES and s['route'] in by_number:
                s = {**s, 'point': len(by_number[s['route']]['points']) - s['point'] - 1, 'kind': s['kind'] ^ 0x08}
            signposts.append(s)
        values[f'chunks/{signposts_top}/data/signposts'] = signposts
    for t, chunk in enumerate(read_data['chunks']):
        scenery = chunk['data']
        if not isinstance(scenery, dict) or scenery.get('chunk_id') != SCENERY_CHUNK:
            continue
        index = sub_chunk(scenery, SCENERY_INSTANCES_CHUNK)
        if index is None:
            continue
        for i, instance in enumerate(scenery['sub_chunks'][index]['data'].get('instances', [])):
            flags = instance['flags']
            direction = flags & (FORWARD_ONLY | BACKWARD_ONLY)
            if direction in (FORWARD_ONLY, BACKWARD_ONLY):
                values[f'chunks/{t}/data/sub_chunks/{index}/data/instances/{i}/flags'] = flags ^ (
                    FORWARD_ONLY | BACKWARD_ONLY
                )
    return values, routes


# the markers


def _markers(read_data: dict) -> Tuple[Optional[int], List[dict]]:
    top = top_chunk(read_data, POSITION_MARKERS_CHUNK)
    if top is None or 'markers' not in read_data['chunks'][top]['data']:
        return None, []
    return top, read_data['chunks'][top]['data']['markers']


def _marker(name_hash: int, index: int, x: float, y: float) -> dict:
    return {'list_node': [0, 0], 'name_hash': name_hash, 'index': index, 'position': {'x': float32(x), 'y': float32(y)}}


def default_splits(spline: RouteSpline, lines: RouteLines, count: int = 2) -> List[float]:
    """Route distances of `count` split lines: 2 at a third and two thirds of the lap or of the way from start to
    finish, 3 at its quarters"""
    span = (spline.length if lines.finish is None else lines.finish) - lines.start
    return [lines.start + span * (k + 1) / (count + 1) for k in range(count)]


def kept_splits(spline: RouteSpline, lines: RouteLines, markers: List[dict], count: int) -> Optional[List[float]]:
    """Route distances of the split lines `SPLIT_LINES[:count]` where their markers are: all within
    `SPLIT_KEPT_DISTANCE` of the route, one after the other between the start and the finish; None otherwise"""
    found = [next((m for m in markers if m['name_hash'] == name), None) for name in SPLIT_LINES[:count]]
    if None in found or spline.spline_length <= 0:
        return None
    arcs, gaps = spline.project([[m['position']['x'], m['position']['y']] for m in found])
    if any(g > SPLIT_KEPT_DISTANCE for g in gaps):
        return None
    end = spline.length if lines.finish is None else lines.finish - lines.start
    after_start = [(a - lines.start) % spline.length if spline.closed else a - lines.start for a in arcs]
    if not all(0 < a < b for a, b in zip(after_start, [*after_start[1:], end])):
        return None
    return [lines.start + a for a in after_start]


def route_markers(spline: RouteSpline, lines: RouteLines, splits: List[float]) -> List[dict]:
    """The start grids and timing lines of a route (position markers 0x34146) as the game's tracks place them: the
    backward grid (behind the backward start line in its direction), the forward grid (car i `GRID_FIRST` +
    `GRID_SPACING` x i m behind the start line, the columns `GRID_SIDE` m left and right of the route), the split lines
    at the route distances `splits` (a backward race passes them in the other order), the start lines, a point to
    point race's finish lines (the forward finish the backward start, the backward finish the forward start). The game
    takes a car's heading from the route (AddRacingCar 0x149f10), the height from the ground"""
    if spline.spline_length <= 0:
        return []
    markers = []

    def grid(name_hash: int, line_distance: float, backward: bool):
        for i in range(GRID_PLACES):
            back = GRID_FIRST + GRID_SPACING * i
            x, y, angle = spline.at(line_distance + back if backward else line_distance - back)
            if backward:
                angle += math.pi
            # right of the cars' heading: (dir.y, -dir.x); the left column first
            side = GRID_SIDE if i % 2 else -GRID_SIDE
            markers.append(_marker(name_hash, i, x + math.sin(angle) * side, y - math.cos(angle) * side))

    def line(name_hash: int, distance: float):
        x, y, _ = spline.at(distance)
        markers.append(_marker(name_hash, 0, x, y))

    grid(BACKWARD_STARTING_POSITION, lines.backward_start, True)
    grid(FORWARD_STARTING_POSITION, lines.start, False)
    for name_hash, distance in zip(SPLIT_LINES, splits):
        line(name_hash, distance)
    if lines.finish is not None:
        line(FORWARD_FINISH_LINE, lines.finish)
        line(BACKWARD_FINISH_LINE, lines.start)
    line(BACKWARD_START_LINE, lines.backward_start)
    line(FORWARD_START_LINE, lines.start)
    return markers


def _marker_values(read_data: dict, spline: RouteSpline, start: Optional[float], reverse: bool) -> Dict[str, Any]:
    top, markers = _markers(read_data)
    if top is None:
        return {}
    kept = [m for m in markers if m['name_hash'] not in ROUTE_MARKER_NAMES]
    count = 3 if any(m['name_hash'] == SPLIT_TIME_BOUNDARY_3 for m in markers) else 2
    # the lines where they are (a reversed route's: its backward race's made the forward one's, the splits passed in
    # the other order)
    where = markers
    if reverse:
        other = {**_OTHER_DIRECTION, **{a: b for a, b in zip(SPLIT_LINES[:count], SPLIT_LINES[:count][::-1])}}
        where = [{**m, 'name_hash': other.get(m['name_hash'], m['name_hash'])} for m in markers]
    lines = RouteLines.of(spline, where, start, LINE_RULES)
    splits = kept_splits(spline, lines, where, count) or default_splits(spline, lines, count)
    return {f'chunks/{top}/data/markers': route_markers(spline, lines, splits) + kept}


# the values of a route


def nfs6_ps2_route_values(
    read_data: dict, points: List[List[float]], closed: bool, start: Optional[float] = None, reverse: bool = False
) -> Dict[str, Any]:
    """The values of the bundle for a race route (`points` [x, y], at least 2; `closed`: a loop; `start`: the route
    distance of the start line, None: where it is, `RouteLines.of`): the track paths (`track_path_values`), the route
    distances of the routes' points, the markers of the route (`route_markers`; markers of other names kept); with
    `reverse` (`points` the reversed route) the backward race made the forward one (`_reversed_values`). Keyed by their
    paths in the bundle's data (whole lists: a route of another length is one value)"""
    if len(points) < 2:
        raise ValueError('A race route needs 2 points at least')
    points = [[float32(p[0]), float32(p[1])] for p in points]
    values, records, path_points = track_path_values(read_data, points, closed, reverse)
    if reverse:
        reversed_values, routes = _reversed_values(read_data)
        values.update(reversed_values)
        for route, distances in zip(routes, route_point_distances(routes, records, path_points)):
            for point, distance in zip(route['points'], distances):
                point['distance'] = float32(distance)
    else:
        values.update(_route_distance_values(read_data, records, path_points))
    values.update(_marker_values(read_data, route_spline(points, closed), start, reverse))
    return values


def route_lines(read_data: dict) -> Optional[RouteLines]:
    """The route distances of the race's timing lines as its markers have them, None without a route"""
    points, closed = nfs6_ps2_route(read_data)
    if len(points) < 2:
        return None
    return RouteLines.of(route_spline(points, closed), _markers(read_data)[1], None, LINE_RULES)


# heights


def lane_points(read_data: dict):
    """Positions (n, 3) of every point of the routes (the AI's racing lines and the traffic's lanes)"""
    import numpy as np

    _, routes = _routes(read_data)
    xyz = [[p['position'][k] for k in 'xyz'] for r in routes for p in r['points']]
    return np.array(xyz, dtype=np.float64).reshape(-1, 3)


def route_heights(read_data: dict, points: List[List[float]], fallback=None) -> List[float]:
    """Heights of points of the track: the ground under them nearest to the height of the nearest point of the routes
    (bridges), that height off the ground, else the highest ground; else (no ground, no routes) `fallback(points)`'s
    (the world's floor), else 0"""
    import numpy as np

    lanes = lane_points(read_data)
    ground = race_ground(read_data)
    res = []
    for begin in range(0, len(points), 256):
        part = np.array([p[:2] for p in points[begin : begin + 256]], dtype=np.float64).reshape(-1, 2)
        if len(lanes):
            gaps = ((lanes[None, :, :2] - part[:, None, :]) ** 2).sum(axis=2)
            near = lanes[gaps.argmin(axis=1), 2]
        else:
            near = [None] * len(part)
        for (x, y), z in zip(part, near):
            g = ground.height(x, y, z) if ground is not None else None
            res.append(None if g is None and z is None else float(g if g is not None else z))
    missing = [i for i, z in enumerate(res) if z is None]
    if missing:
        filled = fallback([list(points[i][:2]) for i in missing]) if fallback else [0.0] * len(missing)
        for i, z in zip(missing, filled):
            res[i] = float(z)
    return res


# the tracks of the game


def _track_number_from_path(path: str) -> Optional[int]:
    match = re.search(r'TRACKB(\d+)\.[^.\\/]+$', path, re.IGNORECASE)
    return int(match.group(1)) if match else None


def track_number(read_data: dict, path: Optional[str] = None) -> Optional[int]:
    """The bundle's track: its copy of its settings (0x34200), else the number of its file name"""
    top = top_chunk(read_data, THIS_TRACK_INFO_CHUNK)
    if top is not None and 'track' in read_data['chunks'][top]['data']:
        number = read_data['chunks'][top]['data']['track']['track_number']
        if number > 0:
            return number
    return _track_number_from_path(path) if path else None


def nfs6_ps2_globalb_path(bundle_path: str) -> Optional[str]:
    """GLOBAL/GLOBALB.LZC (or .BUN) of the game folder of a track bundle TRACKS/TRACKB<track>.LZC"""
    from library.utils.file_utils import find_file_case_insensitive

    data_dir = os.path.dirname(os.path.dirname(bundle_path)) or '.'
    for name in ('GLOBALB.LZC', 'GLOBALB.BUN'):
        found = find_file_case_insensitive(os.path.join(data_dir, 'GLOBAL', name))
        if found:
            return found
    return None


def track_infos(globalb_path: Optional[str]) -> List[dict]:
    """The track settings of GLOBALB (0x34201: record track - 1)"""
    from library import require_file

    if not globalb_path:
        return []
    _, _, data = require_file(globalb_path)
    while isinstance(data, dict) and 'chunks' not in data and 'data' in data:
        data = data['data']
    top = top_chunk(data, TRACK_INFOS_CHUNK) if isinstance(data, dict) and 'chunks' in data else None
    return list(data['chunks'][top]['data'].get('tracks', [])) if top is not None else []


def _is_track(info: dict) -> bool:
    return bool(info.get('name')) and info['name'][0] != '\0'


def track_slots(read_data: dict, bundle_path: str, globalb_path: Optional[str]) -> List[Dict[str, Any]]:
    """The tracks the bundle's track can be saved as: the tracks of its location (track = location x 10 + variant) of
    the route's kind (a loop: the circuits, else the point to point races; GLOBALB's `point_to_point`, without GLOBALB
    the variants 3 and 6), named by GLOBALB's settings; each its bundle TRACKB<track> next to the opened one (with its
    extension)"""
    from library.utils.file_utils import find_file_case_insensitive

    points, closed = nfs6_ps2_route(read_data)
    current = track_number(read_data, bundle_path)
    if current is None or len(points) < 2:
        return []
    location = current // 10
    infos = track_infos(globalb_path)
    folder = os.path.dirname(bundle_path)
    extension = os.path.splitext(bundle_path)[1] or '.LZC'
    slots = []
    for number in range(location * 10 + 1, location * 10 + 10):
        info = infos[number - 1] if 0 < number <= len(infos) else None
        if infos:
            if info is None or not _is_track(info) or bool(info['point_to_point']) == closed:
                continue
        elif number % 10 > 6 or (number % 10 in (3, 6)) == closed:
            continue
        name = f'TRACKB{number}{extension}'
        found = find_file_case_insensitive(os.path.join(folder, name))
        slots.append(
            {
                'race': number,
                'name': info['name'].rstrip('\0') if info else '',
                'kind': 'circuit' if closed else 'point to point',
                'path': found or os.path.join(folder, name),
                'exists': found is not None,
                'current': number == current,
            }
        )
    return slots


TRACK_TEXTURES = ('TEX{}TRACK.BIN', 'TEX{}LOCATION.BIN')


def save_track(
    root_block,
    root_data: dict,
    read_data: dict,
    track: int,
    path: str,
    textures_folder: Optional[str],
    from_track: Optional[int],
    info: Optional[dict],
) -> List[str]:
    """Writes the track bundle `read_data` (the data of `root_data`, the opened file, written with its compression) as
    the track `track` to `path`: its copy of its settings (0x34200) the track's record of GLOBALB `info` (else its
    number made `track`'s); with `textures_folder` and `from_track` also the opened track's textures
    (TEX<track>TRACK.BIN, TEX<track>LOCATION.BIN of that folder) as the track's. The files written"""
    import shutil
    from library.lazy import close_file_source
    from library.loader import clear_file_cache
    from library.utils.file_utils import find_file_case_insensitive

    values = {}
    top = top_chunk(read_data, THIS_TRACK_INFO_CHUNK)
    if top is not None and 'track' in read_data['chunks'][top]['data']:
        if info is not None:
            values[f'chunks/{top}/data/track'] = dict(info)
        else:
            values[f'chunks/{top}/data/track/track_number'] = track
    bundle = with_values(read_data, values)
    write_file(path, root_block.pack({**root_data, 'data': bundle}))
    files = [path]
    if textures_folder and from_track is not None:
        target_folder = os.path.dirname(path)
        for pattern in TRACK_TEXTURES:
            source = find_file_case_insensitive(os.path.join(textures_folder, pattern.format(from_track)))
            if not source:
                continue
            target = find_file_case_insensitive(os.path.join(target_folder, pattern.format(track))) or os.path.join(
                target_folder, pattern.format(track)
            )
            if os.path.abspath(target) == os.path.abspath(source):
                continue
            clear_file_cache(target)
            close_file_source(target)
            shutil.copyfile(source, target)
            files.append(target)
    return files


# what the track viewer shows of the race


def _marker_heading(spline: RouteSpline, name_hash: int, x: float, y: float) -> float:
    """The heading (radians) a marker is drawn with: a grid place's car's (the route's direction there, backward: the
    other way), a line's across the route (the cars' - 90 degrees)"""
    arcs, _ = spline.project([[x, y]])
    angle = spline.at(float(arcs[0]))[2]
    if name_hash in (BACKWARD_STARTING_POSITION, BACKWARD_START_LINE, BACKWARD_FINISH_LINE):
        angle += math.pi
    if name_hash not in (FORWARD_STARTING_POSITION, BACKWARD_STARTING_POSITION):
        angle -= math.pi / 2
    return math.atan2(math.sin(angle), math.cos(angle))


def nfs6_ps2_route_json(read_data: dict, fallback=None) -> Optional[Dict[str, Any]]:
    """The race route as the track viewer draws it ("race_route.json" of `Nfs6Ps2TrackBundleSerializer`), None
    without one: `race` (the track), `closed`, `length`, `points` [x, y, z], `spline` (the game's spline every
    `ROUTE_SPLINE_SPACING` m, [x, y, z]), `markers` (the start grids and timing lines: `name`, `index`, `position`
    [x, y, z], `heading` in radians, `_marker_heading`), `off_ground` (indexes of the points off the track's ground),
    `lanes` (every route of 0x34121: `number`, `traffic`, `points` [x, y, z]: the AI racers' racing lines, the
    traffic's lanes); heights as `route_heights` (`fallback`: the world's floor)"""
    points, closed = nfs6_ps2_route(read_data)
    if len(points) < 2:
        return None
    spline = route_spline(points, closed)
    end = spline.spline_length if closed else spline.distances[-1]
    count = max(int(end // ROUTE_SPLINE_SPACING), 1)
    samples = [spline.at(end * k / count)[:2] for k in range(count + 1)]
    _, markers = _markers(read_data)
    marker_xy = [[m['position']['x'], m['position']['y']] for m in markers]
    heights = route_heights(read_data, [*points, *samples, *marker_xy], fallback)
    rounded = lambda values: [round(float(v), 2) for v in values]
    _, routes = _routes(read_data)
    marker_heights = heights[len(points) + len(samples) :]
    return {
        'race': track_number(read_data),
        'closed': closed,
        'length': round(spline.length, 2),
        'points': [rounded([*p, z]) for p, z in zip(points, heights)],
        'spline': [rounded([*p, z]) for p, z in zip(samples, heights[len(points) :])],
        'markers': [
            {
                'name': PS2_MARKER_NAMES.get(m['name_hash'], f'0x{m["name_hash"]:08x}'),
                'index': m['index'],
                'position': rounded([*xy, z]),
                'heading': round(_marker_heading(spline, m['name_hash'], *xy), 4),
            }
            for m, xy, z in zip(markers, marker_xy, marker_heights)
        ],
        'off_ground': route_off_ground(read_data, points),
        'lanes': [
            {
                'number': r['number'],
                'traffic': r['number'] >= TRAFFIC_ROUTES,
                'points': [rounded([p['position'][k] for k in 'xyz']) for p in r['points']],
            }
            for r in routes
        ],
    }
