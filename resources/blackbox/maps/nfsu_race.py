"""An NFS Underground race of its race bundle (TRACKS/TRACKB<race>.lzc, `NfsuTrackBundle`) as the world editor's route
editing and "Save as track" write it (Speed1.exe; nfs-web `decomp/nfsu/port-work/race-data.md`):

- the race route: path 0 of the track paths chunk 0x80034147 (points 0x34149, record 0x34148), which the game makes a
  Catmull-Rom spline (0x4432a0): the race progress, the laps and the timing lines follow it. It is a progress curve,
  not a driving line: the game's routes cut between the streets at their shortcuts. The points' distances are the
  spline's arc lengths, as the files have them (`route_distances`);
- what the files derive from it, made again as they have it: the route distances of the AI roads' nodes (0x34121:
  the projection of each node on the route, within 1 m on every race) and of the zones of the track paths (0x3414a:
  of their position and the least and most of their corners'), the start grids and timing lines (position markers
  0x34146, `route_markers`: Speed1.exe puts car i on the grid marker of index i of the race direction, 0x422580, a
  timing line at the route distance of its marker, 0x434640), the race's drivable sections (0x34153: those of the
  bundle and those whose boundaries the route crosses).

The rest of the race stays the bundle's: its ground and walls for the physics (0x34130..0x34133: the ground around its
own streets only, `route_off_ground` tells which route points are off it), its roads (the AI and the traffic drive
them: a route away from them has no AI roads there), its barriers and start banners (its Z section of the stream
file), lights, emitters and sound triggers. A race is one bundle: nothing of the other races' bundles is read."""

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from library.spatial_edit import float32

TRACK_PATHS_CHUNK = 0x80034147
TRACK_PATH_RECORDS_CHUNK = 0x00034148
TRACK_PATH_POINTS_CHUNK = 0x00034149
TRACK_PATH_ZONES_CHUNK = 0x0003414A
POSITION_MARKERS_CHUNK = 0x00034146
VISIBLE_SECTIONS_CHUNK = 0x80034150
SECTION_BOUNDARIES_CHUNK = 0x00034151
RACE_DRIVABLE_SECTIONS_CHUNK = 0x00034153
RACE_LOADED_SECTIONS_CHUNK = 0x00034154
GROUND_POLYGONS_CHUNK = 0x00034132
ROADS_CHUNK = 0x00034121
TRACK_INFOS_CHUNK = 0x00034201

# position marker names (bStringHash)
FORWARD_STARTING_POSITION = 0x8E55C895
BACKWARD_STARTING_POSITION = 0x8F90F7BF
FORWARD_START_LINE = 0x6A56B90A
BACKWARD_START_LINE = 0xEEC70374
FORWARD_FINISH_LINE = 0xC96CD7FD
BACKWARD_FINISH_LINE = 0xDBE66FA7
SPLIT_TIME_BOUNDARY_1 = 0xE5FAE1CF
SPLIT_TIME_BOUNDARY_2 = 0xE5FAE1D0
# looked up by the game (0x434810) but in no race of the files: left as it is by the route editing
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
    }
)

# where the markers go, as the game's races have them (TRACKB1001: the grid of 2 rows of 4 cars 3.5 m apart, the first
# row 2.75 m behind the start line, the rows 5.6 m apart; the backward start line 13.5 m after the forward one). A new
# route's start line is 12 m after its first point; a changed route keeps the route distance its start line projects to
# while that is within `MARKER_KEPT_DISTANCE` of it
START_LINE_DISTANCE = 12.0
MARKER_KEPT_DISTANCE = 30.0
BACKWARD_START_OFFSET = 13.5
GRID_SIDE_OFFSETS = (1.75, -1.75, 5.25, -5.25)
GRID_FIRST_ROW = 2.75
GRID_ROW_SPACING = 5.6
GRID_PLACES = 8
# the points of the route's polyline the arc lengths are measured on, per spline segment
SPLINE_STEPS = 32
# the samples of `route_sections`, m
SECTION_SAMPLE_SPACING = 16.0
# a value of a road node or a zone changed by less is kept
DISTANCE_TOLERANCE = 0.01
# a route keeps at most this many points (the game's spline buffer is made for them, (n + 3) x 16 bytes)
MAX_ROUTE_POINTS = 1024


def top_chunk(read_data: dict, chunk_id: int) -> Optional[int]:
    """Index of the bundle's first top-level chunk `chunk_id` (an unloaded lazy chunk's id is read without parsing it)"""
    for i, chunk in enumerate(read_data['chunks']):
        if isinstance(chunk['data'], dict) and chunk['data'].get('chunk_id') == chunk_id:
            return i
    return None


def sub_chunk(chunk_data: dict, chunk_id: int) -> Optional[int]:
    for i, chunk in enumerate(chunk_data.get('sub_chunks', [])):
        if isinstance(chunk['data'], dict) and chunk['data'].get('chunk_id') == chunk_id:
            return i
    return None


def has_route(read_data: dict) -> bool:
    top = top_chunk(read_data, TRACK_PATHS_CHUNK)
    return top is not None and sub_chunk(read_data['chunks'][top]['data'], TRACK_PATH_POINTS_CHUNK) is not None


def nfsu_route(read_data: dict) -> Tuple[List[List[float]], bool]:
    """Points [x, y] of the race route (path 0, the closing point of a loop left out) and whether it is a loop"""
    top = top_chunk(read_data, TRACK_PATHS_CHUNK)
    if top is None:
        return [], False
    paths = read_data['chunks'][top]['data']
    records = sub_chunk(paths, TRACK_PATH_RECORDS_CHUNK)
    points = sub_chunk(paths, TRACK_PATH_POINTS_CHUNK)
    if records is None or points is None:
        return [], False
    route = next((x for x in paths['sub_chunks'][records]['data']['paths'] if x['path_index'] == 0), None)
    if route is None:
        return [], False
    stored = paths['sub_chunks'][points]['data']['points']
    return [[p['x'], p['y']] for p in stored[route['first_point'] : route['end_point']]], bool(route['is_closed'])


# the route's spline


def _control_points(points: List[List[float]], closed: bool, ends: str = 'repeated') -> List[List[float]]:
    """The Catmull-Rom control points of the route: n + 3 of them (0x4432a0), a loop wrapped around, an open route's
    ends repeated; `ends` 'extrapolated': the end segments continued (NFS HP2 PS2's QuickSpline of end type 2,
    FixupEndpoints 0x23d368, GenerateExtrapolatedControlPoints 0x23d600: one before the first point, two after the last)"""
    if closed:
        return [points[-1], *points, points[0], points[1 % len(points)]]
    if ends == 'extrapolated':
        (ax, ay), (bx, by) = points[0], points[1]
        (cx, cy), (dx, dy) = points[-2], points[-1]
        return [[2 * ax - bx, 2 * ay - by], *points, [2 * dx - cx, 2 * dy - cy], [3 * dx - 2 * cx, 3 * dy - 2 * cy]]
    return [points[0], *points, points[-1], points[-1]]


def _segment(a, b, c, d, t: float) -> Tuple[float, float]:
    return tuple(
        0.5
        * (
            2 * b[k]
            + (-a[k] + c[k]) * t
            + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t * t
            + (-a[k] + 3 * b[k] - 3 * c[k] + d[k]) * t * t * t
        )
        for k in range(2)
    )


class RouteSpline:
    """The race route as the game's spline, sampled: `samples` (x, y) with their arc lengths `lengths` (a loop's up to
    its first point again, `spline_length`); `distances`: the arc length at each route point (`route_distances`),
    `length` the race route's length (the stored `end_distance`: a loop's `spline_length`; an open route's the last
    point's plus its last segment, as the files have it). `ends` 'extrapolated' (NFS HP2 PS2, `_control_points`): an
    open route's spline goes on one segment past its last point, `length` its `spline_length`; `steps`: chords per
    segment of the arc lengths (the PS2 game's CalibrateLength 0x23dc00 takes 16)"""

    def __init__(self, points: List[List[float]], closed: bool, ends: str = 'repeated', steps: int = SPLINE_STEPS):
        self.points = points
        self.closed = closed
        control = _control_points(points, closed, ends)
        extended = closed or ends == 'extrapolated'
        segments = len(points) if extended else len(points) - 1
        self.samples: List[Tuple[float, float]] = [tuple(points[0])]
        self.lengths: List[float] = [0.0]
        self.distances: List[float] = [0.0]
        for i in range(max(segments, 0)):
            a, b, c, d = control[i : i + 4]
            for step in range(1, steps + 1):
                p = _segment(a, b, c, d, step / steps)
                q = self.samples[-1]
                self.lengths.append(self.lengths[-1] + math.hypot(p[0] - q[0], p[1] - q[1]))
                self.samples.append(p)
            self.distances.append(self.lengths[-1])
        self.spline_length = self.lengths[-1]
        if extended:
            self.length = self.distances.pop()
        elif len(points) > 1:
            self.length = self.distances[-1] + math.dist(points[-1], points[-2])
        else:
            self.length = 0.0
        self._arrays = None

    def at(self, distance: float) -> Tuple[float, float, float]:
        """(x, y, heading in radians) at an arc length (wrapped around a loop, clamped on an open route)"""
        import bisect

        if self.closed and self.spline_length > 0:
            distance %= self.spline_length
        distance = min(max(distance, 0.0), self.spline_length)
        k = min(max(bisect.bisect_right(self.lengths, distance), 1), len(self.lengths) - 1)
        a, b = self.samples[k - 1], self.samples[k]
        span = self.lengths[k] - self.lengths[k - 1]
        t = (distance - self.lengths[k - 1]) / span if span > 0 else 0.0
        return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, math.atan2(b[1] - a[1], b[0] - a[0])

    def project(self, xy) -> Tuple['Any', 'Any']:
        """(arc lengths, distances) of the nearest points of the spline to points `xy` (n, 2): numpy arrays, a loop's
        arc lengths in [0, `spline_length`)"""
        import numpy as np

        if self._arrays is None:
            samples = np.array(self.samples, dtype=np.float64)
            self._arrays = (samples[:-1], samples[1:] - samples[:-1], np.array(self.lengths[:-1]))
        starts, directions, lengths = self._arrays
        squared = np.maximum((directions**2).sum(axis=1), 1e-12)
        xy = np.asarray(xy, dtype=np.float64).reshape(-1, 2)
        arcs = np.empty(len(xy))
        gaps = np.empty(len(xy))
        # a few hundred points at a time: points x segments of the arrays below
        for begin in range(0, len(xy), 256):
            part = xy[begin : begin + 256, None, :]
            t = np.clip(((part - starts) * directions).sum(axis=2) / squared, 0, 1)
            nearest = starts + directions * t[..., None]
            distances = np.sqrt(((nearest - part) ** 2).sum(axis=2))
            k = distances.argmin(axis=1)
            rows = np.arange(len(k))
            arcs[begin : begin + len(k)] = lengths[k] + t[rows, k] * np.sqrt(squared[k])
            gaps[begin : begin + len(k)] = distances[rows, k]
        if self.closed and self.spline_length > 0:
            arcs %= self.spline_length
        return arcs, gaps

    def span(self, arcs) -> Tuple[float, float]:
        """The least and the most of arc lengths along the route (a loop's: the shortest arc holding them all, its
        first one possibly after its last one)"""
        values = sorted(float(a) for a in arcs)
        if not self.closed or len(values) < 2:
            return values[0], values[-1]
        gaps = [(values[(i + 1) % len(values)] - values[i]) % self.spline_length for i in range(len(values))]
        widest = max(range(len(values)), key=lambda i: gaps[i])
        return values[(widest + 1) % len(values)], values[widest]


def route_distances(points: List[List[float]], closed: bool) -> Tuple[List[float], float]:
    """The distance of each route point along the race route (the arc length of the game's Catmull-Rom spline through
    them, within 0.4 m of the files' on every race) and the route's length (the record's `end_distance`)"""
    spline = RouteSpline(points, closed)
    return spline.distances, spline.length


# the markers


def _heading(angle: float) -> int:
    """A heading in radians as the markers store it: 0x10000 a full turn counter-clockwise from +x"""
    return round(angle / (2 * math.pi) * 0x10000) & 0xFFFF


def _marker(name_hash: int, index: int, x: float, y: float, z: float, heading: int) -> dict:
    return {
        'links': [11, 11],
        'name_hash': name_hash,
        'index': index,
        'position': {'x': float32(x), 'y': float32(y), 'z': float32(z)},
        'unk': 0.0,
        'heading': heading,
        'leftovers': bytes(14),
    }


@dataclass(frozen=True)
class RaceLineRules:
    """Where a game's races have their timing lines: a new route's start line `start_distance` after its first point
    (at most a quarter of the route), a loop's backward start line `backward_offset` from the forward one along the
    route, an open route's finish line `finish_margin` before its end and its start line `min_open_start` after its
    first point at least (its grid behind it on the route); `grid_length`: how far a grid reaches behind its line, the
    room an open route keeps before its start line and after its finish line (else the grid places clamped to the
    route's ends lie on each other), where the route is long enough"""

    start_distance: float
    backward_offset: float
    finish_margin: float
    min_open_start: float = 0.0
    grid_length: float = 0.0


# NFSU's races (TRACKB1001...): the backward start line 13.5 m after the forward one
NFSU_LINE_RULES = RaceLineRules(
    START_LINE_DISTANCE,
    BACKWARD_START_OFFSET,
    START_LINE_DISTANCE,
    grid_length=GRID_FIRST_ROW + GRID_ROW_SPACING * (GRID_PLACES // len(GRID_SIDE_OFFSETS) - 1),
)


class RouteLines:
    """Route distances of the timing lines: the forward `start`, an open route's `finish`, the backward start
    (`backward_start`; an open route's: its finish)"""

    def __init__(self, spline: RouteSpline, start: float, finish: Optional[float], backward_start: float):
        self.start = start
        self.finish = finish
        self.backward_start = backward_start

    @staticmethod
    def of(
        spline: RouteSpline, markers: List[dict], start: Optional[float] = None, rules: RaceLineRules = NFSU_LINE_RULES
    ) -> 'RouteLines':
        """The lines of a route: `start` when given, else where the route's start lines are now (the arc length their
        markers project to, when within `MARKER_KEPT_DISTANCE`), else `rules.start_distance` after the first point; an
        open route's finish `rules.finish_margin` before its end unless its marker projects on it"""
        length = spline.spline_length

        def kept(name_hash: int) -> Optional[float]:
            found = [m for m in markers if m['name_hash'] == name_hash]
            if not found or length <= 0:
                return None
            arcs, gaps = spline.project([[found[0]['position']['x'], found[0]['position']['y']]])
            return float(arcs[0]) if gaps[0] <= MARKER_KEPT_DISTANCE else None

        if start is None:
            start = kept(FORWARD_START_LINE)
        if start is None:
            start = min(rules.start_distance, length / 4)
        if spline.closed:
            backward = kept(BACKWARD_START_LINE)
            # on the side of the forward start line the rules put it
            side = ((backward - start + length / 2) % length - length / 2) if backward is not None else 0.0
            if backward is None or side * rules.backward_offset <= 0:
                backward = (start + rules.backward_offset) % length
            return RouteLines(spline, start, None, backward)
        start = max(start, min(rules.min_open_start, length / 4), min(rules.grid_length, length / 2))
        # the finish measured from the last route point (an extrapolated spline goes on one segment past it)
        end = min(length, spline.distances[-1]) if spline.distances else length
        finish = kept(FORWARD_FINISH_LINE)
        if finish is None or finish <= start:
            finish = max(end - rules.finish_margin, start)
        finish = max(min(finish, end - rules.grid_length), start)
        return RouteLines(spline, start, finish, finish)


def route_markers(spline: RouteSpline, lines: RouteLines, heights=None) -> List[dict]:
    """The start grids and timing lines of a route (position markers 0x34146), as the game's races place them: the
    forward start line with its grid behind it (2 rows of 4 cars), the backward start line with its grid behind it in
    its direction (a sprint's at its forward finish line), a sprint's finish lines (the backward one at the forward
    start line; index 1, as the files have them), the splits at a third and two thirds between start and finish. A
    line's heading is its cars' - 90 degrees, a split's height 0 (as stored). `heights(points)`: the ground under the
    points [x, y] (None: 0), asked once for all the markers on the ground"""
    if spline.spline_length <= 0:
        return []
    markers = []
    # the markers on the ground and their places
    grounded: List[Tuple[int, List[float]]] = []

    def add(name_hash: int, index: int, x: float, y: float, heading: int, ground: bool = True):
        if ground:
            grounded.append((len(markers), [x, y]))
        markers.append(_marker(name_hash, index, x, y, 0.0, heading))

    def line(name_hash: int, index: int, distance: float, backward: bool, ground: bool = True):
        x, y, angle = spline.at(distance)
        if backward:
            angle += math.pi
        add(name_hash, index, x, y, _heading(angle - math.pi / 2), ground)

    def grid(name_hash: int, line_distance: float, backward: bool):
        for i in range(GRID_PLACES):
            back = GRID_FIRST_ROW + GRID_ROW_SPACING * (i // len(GRID_SIDE_OFFSETS))
            x, y, angle = spline.at(line_distance + back if backward else line_distance - back)
            if backward:
                angle += math.pi
            side = GRID_SIDE_OFFSETS[i % len(GRID_SIDE_OFFSETS)]
            # to the left of the cars' heading
            x, y = x - math.sin(angle) * side, y + math.cos(angle) * side
            add(name_hash, i, x, y, _heading(angle))

    grid(FORWARD_STARTING_POSITION, lines.start, False)
    line(FORWARD_START_LINE, 0, lines.start, False)
    if lines.finish is not None:
        line(FORWARD_FINISH_LINE, 1, lines.finish, False)
    grid(BACKWARD_STARTING_POSITION, lines.backward_start, True)
    line(BACKWARD_START_LINE, 0, lines.backward_start, True)
    if lines.finish is not None:
        line(BACKWARD_FINISH_LINE, 1, lines.start, True)
    # a loop's lap, else the way from start to finish
    span = spline.spline_length if lines.finish is None else lines.finish - lines.start
    line(SPLIT_TIME_BOUNDARY_1, 0, lines.start + span / 3, False, ground=False)
    line(SPLIT_TIME_BOUNDARY_2, 0, lines.start + span * 2 / 3, False, ground=False)
    if heights is not None and grounded:
        for (i, _), z in zip(grounded, heights([place for _, place in grounded])):
            markers[i]['position']['z'] = float32(z)
    return markers


# the sections


def inside_polygon(x: float, y: float, polygon: List[Tuple[float, float]]) -> bool:
    """Whether (x, y) is inside the polygon [(x, y)...] (even-odd rule)"""
    inside = False
    j = len(polygon) - 1
    for i in range(len(polygon)):
        (xi, yi), (xj, yj) = polygon[i], polygon[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def route_sections(read_data: dict, spline: RouteSpline) -> List[int]:
    """The drivable sections whose boundaries (0x34151) the route passes through, in the order it reaches them"""
    top = top_chunk(read_data, VISIBLE_SECTIONS_CHUNK)
    if top is None:
        return []
    visible = read_data['chunks'][top]['data']
    index = sub_chunk(visible, SECTION_BOUNDARIES_CHUNK)
    if index is None:
        return []
    boundaries = [
        (b['section_number'], [(p['x'], p['y']) for p in b['points'][: b['num_points']]])
        for b in visible['sub_chunks'][index]['data']['boundaries']
    ]
    found = []
    distance = 0.0
    while distance <= spline.spline_length:
        x, y, _ = spline.at(distance)
        for number, polygon in boundaries:
            if number not in found and len(polygon) > 2 and inside_polygon(x, y, polygon):
                found.append(number)
                break
        distance += SECTION_SAMPLE_SPACING
    return found


def _drivable_section_values(read_data: dict, spline: RouteSpline) -> Dict[str, Any]:
    top = top_chunk(read_data, VISIBLE_SECTIONS_CHUNK)
    if top is None:
        return {}
    visible = read_data['chunks'][top]['data']
    index = sub_chunk(visible, RACE_DRIVABLE_SECTIONS_CHUNK)
    if index is None or not visible['sub_chunks'][index]['data'].get('lists'):
        return {}
    race_list = visible['sub_chunks'][index]['data']['lists'][0]
    sections = list(race_list['sections'][: race_list['num_sections']])
    for number in route_sections(read_data, spline):
        if number not in sections and len(sections) < len(race_list['sections']):
            sections.append(number)
    path = f'chunks/{top}/data/sub_chunks/{index}/data/lists/0'
    return {
        f'{path}/num_sections': len(sections),
        f'{path}/sections': sections + [0] * (len(race_list['sections']) - len(sections)),
    }


def race_number_values(read_data: dict, race: int) -> Dict[str, Any]:
    """The values making the bundle's race lists (0x34153, 0x34154) the race `race`'s"""
    top = top_chunk(read_data, VISIBLE_SECTIONS_CHUNK)
    if top is None:
        return {}
    values = {}
    visible = read_data['chunks'][top]['data']
    for chunk_id in (RACE_DRIVABLE_SECTIONS_CHUNK, RACE_LOADED_SECTIONS_CHUNK):
        index = sub_chunk(visible, chunk_id)
        if index is not None:
            for k, _ in enumerate(visible['sub_chunks'][index]['data'].get('lists', [])):
                values[f'chunks/{top}/data/sub_chunks/{index}/data/lists/{k}/race'] = race
    return values


# the route distances of the roads and zones


def _road_values(read_data: dict, spline: RouteSpline) -> Dict[str, Any]:
    """The roads' nodes' route distances (0x34121): their projections on the route"""
    top = top_chunk(read_data, ROADS_CHUNK)
    if top is None or 'roads' not in read_data['chunks'][top]['data']:
        return {}
    roads = read_data['chunks'][top]['data']['roads']
    nodes = [(r, n, node) for r, road in enumerate(roads) for n, node in enumerate(road['nodes'])]
    if not nodes:
        return {}
    arcs, _ = spline.project([[node['position']['x'], node['position']['y']] for _, _, node in nodes])
    values = {}
    for (r, n, node), arc in zip(nodes, arcs):
        value = float32(arc)
        if abs(value - node['route_distance']) > DISTANCE_TOLERANCE:
            values[f'chunks/{top}/data/roads/{r}/nodes/{n}/route_distance'] = value
    return values


def _zone_values(read_data: dict, paths_top: int, spline: RouteSpline) -> Dict[str, Any]:
    """The zones' route distances (0x3414a): their position's projection on the route, the least and the most of
    their corners'"""
    paths = read_data['chunks'][paths_top]['data']
    index = sub_chunk(paths, TRACK_PATH_ZONES_CHUNK)
    if index is None or 'zones' not in paths['sub_chunks'][index]['data']:
        return {}
    values = {}
    for k, zone in enumerate(paths['sub_chunks'][index]['data']['zones']):
        corners = [[p['x'], p['y']] for p in zone['points'][: zone['num_points']]]
        arcs, _ = spline.project([[zone['position']['x'], zone['position']['y']], *corners])
        low, high = spline.span(arcs[1:]) if corners else (arcs[0], arcs[0])
        new = [float32(arcs[0]), float32(low), float32(high)]
        if any(abs(a - b) > DISTANCE_TOLERANCE for a, b in zip(new, zone['route_distances'])):
            values[f'chunks/{paths_top}/data/sub_chunks/{index}/data/zones/{k}/route_distances'] = new
    return values


def reversed_zone_values(read_data: dict) -> Dict[str, Any]:
    """The zones of a race driven the other way: those of the backward race the forward race's and the other way
    round (`race_direction` 1 / 0 swapped; a zone's direction is its race's cars' heading, kind 3 where a car is put
    back on the road, so it stays as it is), the zones of both kept"""
    top = top_chunk(read_data, TRACK_PATHS_CHUNK)
    if top is None:
        return {}
    paths = read_data['chunks'][top]['data']
    index = sub_chunk(paths, TRACK_PATH_ZONES_CHUNK)
    if index is None or 'zones' not in paths['sub_chunks'][index]['data']:
        return {}
    return {
        f'chunks/{top}/data/sub_chunks/{index}/data/zones/{k}/race_direction': 1 - zone['race_direction']
        for k, zone in enumerate(paths['sub_chunks'][index]['data']['zones'])
        if zone['race_direction'] in (0, 1)
    }


# the values of a route


def nfsu_route_values(
    read_data: dict, points: List[List[float]], closed: bool, start: Optional[float] = None, heights=None
) -> Dict[str, Any]:
    """The values of the bundle for a race route (`points` [x, y], at least 2; `closed`: a loop; `start`: the route
    distance of the start line, None: where it is, `RouteLines.of`): the track path record and points (a loop's
    closing point a copy of its first one), the route distances of the roads' nodes and the zones, the position
    markers of the route (`route_markers`; markers of other names kept), the race's drivable sections with those of the
    route added. Keyed by their paths in the bundle's data (whole lists: a route of another length is one value).
    `heights(points)`: the ground under the markers' places [x, y]"""
    if len(points) < 2:
        raise ValueError('A race route needs 2 points at least')
    if len(points) > MAX_ROUTE_POINTS:
        raise ValueError(f'A race route has {MAX_ROUTE_POINTS} points at most')
    points = [[float32(p[0]), float32(p[1])] for p in points]
    spline = RouteSpline(points, closed)
    top = top_chunk(read_data, TRACK_PATHS_CHUNK)
    paths = read_data['chunks'][top]['data']
    base = f'chunks/{top}/data/sub_chunks'
    stored_points = [
        {'x': p[0], 'y': p[1], 'path': 0, 'near_points': [-1, -1, -1], 'distance': float32(d)}
        for p, d in zip(points, spline.distances)
    ]
    if closed:
        stored_points.append({**stored_points[0], 'near_points': [-1, -1, -1], 'distance': 0.0})
    record = {
        'path_index': 0,
        'is_closed': int(closed),
        'first_point': 0,
        'end_point': len(points),
        'num_points': len(points),
        'start_distance': 0.0,
        'end_distance': float32(spline.length),
        'scale': 1.0,
        'first_position': {'x': points[0][0], 'y': points[0][1]},
        'last_position': {'x': points[-1][0], 'y': points[-1][1]},
        'spline': 0,
    }
    values: Dict[str, Any] = {
        f'{base}/{sub_chunk(paths, TRACK_PATH_RECORDS_CHUNK)}/data/paths': [record],
        f'{base}/{sub_chunk(paths, TRACK_PATH_POINTS_CHUNK)}/data/points': stored_points,
    }
    values.update(_zone_values(read_data, top, spline))
    values.update(_road_values(read_data, spline))
    markers_top = top_chunk(read_data, POSITION_MARKERS_CHUNK)
    if markers_top is not None and 'markers' in read_data['chunks'][markers_top]['data']:
        markers = read_data['chunks'][markers_top]['data']['markers']
        kept = [m for m in markers if m['name_hash'] not in ROUTE_MARKER_NAMES]
        lines = RouteLines.of(spline, markers, start)
        values[f'chunks/{markers_top}/data/markers'] = route_markers(spline, lines, heights) + kept
    values.update(_drivable_section_values(read_data, spline))
    return values


def route_lines(read_data: dict) -> Optional[RouteLines]:
    """The route distances of the race's timing lines as its markers have them (`RouteLines.of`), None without a
    route"""
    points, closed = nfsu_route(read_data)
    if len(points) < 2:
        return None
    markers_top = top_chunk(read_data, POSITION_MARKERS_CHUNK)
    markers = read_data['chunks'][markers_top]['data'].get('markers', []) if markers_top is not None else []
    return RouteLines.of(RouteSpline(points, closed), markers)


# the race's ground


class RaceGround:
    """The ground polygons of a race (0x34132 without walls and ceilings: the corners, z the heights) in a grid of
    32 m cells, for `route_off_ground` and the heights under a point"""

    CELL = 32.0

    def __init__(self, polygons: List[dict]):
        self.polygons: List[List[Tuple[float, float, float]]] = []
        self.cells: Dict[Tuple[int, int], List[int]] = {}
        for polygon in polygons:
            flags = polygon['flags']
            if flags.get('wall') or flags.get('ceiling'):
                continue
            scale = 4 if flags.get('heights_x4') else 1
            count = 4 if flags.get('quad') else 3
            corners = [
                (polygon['x'][k], polygon['y'][k], (polygon['z_base'] + polygon['z'][k]) * scale) for k in range(count)
            ]
            k = len(self.polygons)
            self.polygons.append(corners)
            xs, ys = [c[0] for c in corners], [c[1] for c in corners]
            for cx in range(math.floor(min(xs) / self.CELL), math.floor(max(xs) / self.CELL) + 1):
                for cy in range(math.floor(min(ys) / self.CELL), math.floor(max(ys) / self.CELL) + 1):
                    self.cells.setdefault((cx, cy), []).append(k)

    def heights(self, x: float, y: float) -> List[float]:
        """Heights of the ground polygons over (x, y)"""
        res = []
        for k in self.cells.get((math.floor(x / self.CELL), math.floor(y / self.CELL)), []):
            corners = self.polygons[k]
            if inside_polygon(x, y, [(c[0], c[1]) for c in corners]):
                res.append(_plane_height(corners, x, y))
        return res

    def height(self, x: float, y: float, near: Optional[float] = None) -> Optional[float]:
        """The height of the ground at (x, y): the one nearest to `near`, else the highest; None off the ground"""
        heights = self.heights(x, y)
        if not heights:
            return None
        return min(heights, key=lambda z: abs(z - near)) if near is not None else max(heights)


def _plane_height(corners, x: float, y: float) -> float:
    (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = corners[:3]
    nx = (y1 - y0) * (z2 - z0) - (z1 - z0) * (y2 - y0)
    ny = (z1 - z0) * (x2 - x0) - (x1 - x0) * (z2 - z0)
    nz = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
    if abs(nz) < 1e-9:
        return sum(c[2] for c in corners) / len(corners)
    return z0 - (nx * (x - x0) + ny * (y - y0)) / nz


_GROUND_CACHE: Dict[int, Tuple[list, int, RaceGround]] = {}


def race_ground(read_data: dict) -> Optional[RaceGround]:
    """The race's `RaceGround` (made once per polygons list and edit: a Data view edit of a polygon changes it in
    place), None without ground polygons"""
    from library.changes_service import ChangeExecutor

    top = top_chunk(read_data, GROUND_POLYGONS_CHUNK)
    if top is None or 'polygons' not in read_data['chunks'][top]['data']:
        return None
    polygons = read_data['chunks'][top]['data']['polygons']
    # changes of the history (a Data view edit, an undo), not the route moves, which change no polygon
    revision = ChangeExecutor.structure_revision
    cached = _GROUND_CACHE.get(id(polygons))
    if cached is None or cached[0] is not polygons or cached[1] != revision:
        _GROUND_CACHE.clear()
        cached = _GROUND_CACHE[id(polygons)] = (polygons, revision, RaceGround(polygons))
    return cached[2]


def route_off_ground(read_data: dict, points: List[List[float]]) -> List[int]:
    """The route points over none of the race's ground polygons: a car cannot get there (the spline between the points
    may cut between streets, as the game's routes do)"""
    ground = race_ground(read_data)
    if ground is None:
        return []
    return [i for i, p in enumerate(points) if not ground.heights(p[0], p[1])]


def ground_outline(read_data: dict) -> List[List[List[float]]]:
    """The edges of the race's ground (edges of ground polygons no other ground polygon shares, [[x, y, z], [x, y,
    z]]): where its cars can drive"""
    ground = race_ground(read_data)
    if ground is None:
        return []
    count: Dict[tuple, int] = {}
    edges: Dict[tuple, Tuple[tuple, tuple]] = {}
    for corners in ground.polygons:
        for i in range(len(corners)):
            a, b = corners[i], corners[(i + 1) % len(corners)]
            if a[:2] == b[:2]:
                continue
            key = tuple(sorted([(round(a[0] * 8), round(a[1] * 8)), (round(b[0] * 8), round(b[1] * 8))]))
            count[key] = count.get(key, 0) + 1
            edges[key] = (a, b)
    return [[list(edges[key][0]), list(edges[key][1])] for key, n in count.items() if n == 1]


# the races of the game


def race_kind(race: int) -> Optional[str]:
    """'circuit' (10xx: a loop) or 'sprint' (11xx) of an NFSU race number; None for the others (drag 12xx, drift 13xx,
    the test track 1099: their own stream files)"""
    if race == 1099:
        return None
    return {10: 'circuit', 11: 'sprint'}.get(race // 100)


# heights


def route_heights(read_data: dict, points: List[List[float]]) -> List[float]:
    """Heights of points of the race's world: the ground under them nearest to its roads' heights there (bridges), the
    roads' heights off the ground (`nfsu_heights_from_roads`), else 0"""
    from serializers.maps import nfsu_heights_from_roads, nfsu_roads

    roads = nfsu_roads(read_data)
    road_heights = nfsu_heights_from_roads([(p[0], p[1]) for p in points], roads)
    ground = race_ground(read_data)
    res = []
    for p, z in zip(points, road_heights):
        g = ground.height(p[0], p[1], z) if ground is not None else None
        res.append(g if g is not None else (z if z is not None else 0.0))
    return res


def race_heights(read_data: dict):
    """`heights(points)` of the race's world (`route_heights`), for the markers"""
    return lambda points: route_heights(read_data, points)


# saving as another race


def race_number(read_data: dict) -> Optional[int]:
    """The bundle's race (the race of its drivable sections list 0x34153), None without one"""
    top = top_chunk(read_data, VISIBLE_SECTIONS_CHUNK)
    if top is None:
        return None
    visible = read_data['chunks'][top]['data']
    index = sub_chunk(visible, RACE_DRIVABLE_SECTIONS_CHUNK)
    lists = visible['sub_chunks'][index]['data'].get('lists', []) if index is not None else []
    return lists[0]['race'] if lists else None


def track_infos(globalb_path: Optional[str]) -> List[dict]:
    """The records of GLOBALB's track infos (0x34201): NFSU's races (number and name), NFS HP2 PS2's track settings
    (record track - 1)"""
    from library import require_file

    if not globalb_path:
        return []
    _, _, data = require_file(globalb_path)
    while isinstance(data, dict) and 'chunks' not in data and 'data' in data:
        data = data['data']
    top = top_chunk(data, TRACK_INFOS_CHUNK) if isinstance(data, dict) and 'chunks' in data else None
    return list(data['chunks'][top]['data'].get('tracks', [])) if top is not None else []


def race_slots(read_data: dict, bundle_path: str, globalb_path: Optional[str]) -> List[Dict[str, Any]]:
    """The races the bundle's race can be saved as: the races of its kind (a loop: the circuits 10xx, else the sprints
    11xx; all of the city, TRACKS/STREAML1RA.BUN), named by GLOBALB's track infos; each its race bundle
    TRACKB<race>.lzc next to the opened one"""
    import os
    from library.utils.file_utils import find_file_case_insensitive

    points, closed = nfsu_route(read_data)
    current = race_number(read_data)
    if race_kind(current or 0) is None:
        return []
    kind = 'circuit' if closed else 'sprint'
    folder = os.path.dirname(bundle_path)
    names = {t['number']: t['name'] for t in track_infos(globalb_path)}
    numbers = sorted({n for n in names if race_kind(n) == kind} | ({current} if race_kind(current) == kind else set()))
    slots = []
    for number in numbers:
        found = find_file_case_insensitive(os.path.join(folder, f'TRACKB{number}.lzc'))
        slots.append(
            {
                'race': number,
                'name': names.get(number, ''),
                'kind': kind,
                'path': found or os.path.join(folder, f'TRACKB{number}.lzc'),
                'exists': found is not None,
                'current': number == current,
            }
        )
    return slots


def with_values(data, values: Dict[str, Any]):
    """A copy of `data` with `values` (by path) set: the dicts and lists on their paths copied, the rest shared"""
    copies = {}

    def copied(path: str):
        if path in copies:
            return copies[path]
        parent_path, _, key = path.rpartition('/')
        if not path:
            node = data
        else:
            parent = copied(parent_path)
            node = parent[int(key) if isinstance(parent, list) else key]
        node = list(node) if isinstance(node, list) else dict(node)
        if path:
            parent = copies[parent_path]
            parent[int(key) if isinstance(parent, list) else key] = node
        copies[path] = node
        return node

    for path, value in values.items():
        parent_path, _, key = path.rpartition('/')
        parent = copied(parent_path)
        parent[int(key) if isinstance(parent, list) else key] = value
    return copies.get('', data)


def write_file(path: str, data: bytes):
    """Writes a game file "Save as race" makes, never one open in a tab of the GUI (`write_game_file`)"""
    from library.loader import write_game_file

    write_game_file(path, data)


class UncompressedFile:
    """The block of an uncompressed bundle as `save_race` writes a compressed one's: its data under 'data'"""

    def __init__(self, block):
        self.block = block

    def pack(self, data):
        return self.block.pack(data['data'])


def save_race(
    root_block, root_data: dict, read_data: dict, race: int, path: str, textures_path: Optional[str]
) -> List[str]:
    """Writes the race bundle `read_data` (the data of `root_data`, the opened .lzc, written with its compression) as
    the race `race` to `path`: its race lists made the race's (`race_number_values`); with `textures_path` (the
    opened race's TRACKS/TEX<race>TRACK.BIN) also its textures as TEX<race>TRACK.BIN next to it. The files written"""
    import os
    from library.loader import copy_game_file, refuse_open_files
    from library.utils.file_utils import find_file_case_insensitive

    target = None
    if textures_path:
        target = find_file_case_insensitive(os.path.join(os.path.dirname(path), f'TEX{race}TRACK.BIN')) or os.path.join(
            os.path.dirname(path), f'TEX{race}TRACK.BIN'
        )
        if os.path.abspath(target) == os.path.abspath(textures_path):
            target = None
    files = [path, *([target] if target else [])]
    refuse_open_files(files)
    bundle = with_values(read_data, race_number_values(read_data, race))
    write_file(path, root_block.pack({**root_data, 'data': bundle}))
    if target:
        copy_game_file(textures_path, target)
    return files


# what the world editor shows of the race

# the spacing of the route's spline in "world_route.json", m
ROUTE_SPLINE_SPACING = 4.0
MARKER_NAMES = {
    FORWARD_STARTING_POSITION: 'ForwardStartingPosition',
    BACKWARD_STARTING_POSITION: 'BackwardStartingPosition',
    FORWARD_START_LINE: 'ForwardStartLine',
    BACKWARD_START_LINE: 'BackwardStartLine',
    FORWARD_FINISH_LINE: 'ForwardFinishLine',
    BACKWARD_FINISH_LINE: 'BackwardFinishLine',
    SPLIT_TIME_BOUNDARY_1: 'SplitTimeBoundary1',
    SPLIT_TIME_BOUNDARY_2: 'SplitTimeBoundary2',
    SPLIT_TIME_BOUNDARY_3: 'SplitTimeBoundary3',
}


def nfsu_route_json(read_data: dict) -> Optional[Dict[str, Any]]:
    """The race route as the world editor draws it ("world_route.json" of `NfsuWorldSerializer`), None without one:
    `closed`, `length`, `points` [x, y, z], `spline` (the game's spline every `ROUTE_SPLINE_SPACING` m, [x, y, z]),
    `markers` (the start grids and timing lines: `name`, `index`, `position` [x, y, z], `heading` in radians),
    `off_ground` (indexes of the points off the race's ground), `race` (the bundle's race number)"""
    points, closed = nfsu_route(read_data)
    if len(points) < 2:
        return None
    spline = RouteSpline(points, closed)
    count = max(int(spline.spline_length // ROUTE_SPLINE_SPACING), 1)
    samples = [spline.at(spline.spline_length * k / count)[:2] for k in range(count + 1)]
    heights = route_heights(read_data, [*points, *samples])
    markers_top = top_chunk(read_data, POSITION_MARKERS_CHUNK)
    markers = read_data['chunks'][markers_top]['data'].get('markers', []) if markers_top is not None else []
    rounded = lambda values: [round(float(v), 2) for v in values]
    return {
        'race': race_number(read_data),
        'closed': closed,
        'length': round(spline.length, 2),
        'points': [rounded([*p, z]) for p, z in zip(points, heights)],
        'spline': [rounded([*p, z]) for p, z in zip(samples, heights[len(points) :])],
        'markers': [
            {
                'name': MARKER_NAMES.get(m['name_hash'], f'0x{m["name_hash"]:08x}'),
                'index': m['index'],
                'position': rounded([m['position']['x'], m['position']['y'], m['position']['z']]),
                'heading': round(m['heading'] / 0x10000 * 2 * math.pi, 4),
            }
            for m in markers
        ],
        'off_ground': route_off_ground(read_data, points),
    }
