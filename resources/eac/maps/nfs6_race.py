"""An NFS Hot Pursuit 2 PC race (a level of a location: tracks/<location>/levelNN/) as the track viewer's route editing
and "Save as track" write it. NFSHP2.exe; the decompiled functions and the probes checking the rules below on the 24
levels of the game: nfs-web decomp/nfs6/port-work/track-editor/.

- The level: the track's `id` of tracks/Tracks.ini picks levelNN, NN = id % 3, + 3 for the reversed race (0x4d7f90).
- The race route: NFSHP2.exe builds a graph of the road paths of "aipaths.dat" (0x4c9230 -> 0x4ba7b0: a node is a
  place, the paths whose ends lie within 1 m of it on each axis meet there; a path of fewer than 2 points is dropped)
  and gives every node a race distance from the start / finish line (0x4ca680: the first line of "level.dat" kept,
  0x4bb7c0): the line's nearest path segment (of every road path) and its distance along that path, clamped 0.1 m
  inside it, is the distance of the path's start node; then back from it, to each node the path of the lowest
  difficulty (`path_type`, the first one on a tie: file order) ending there, its length added, until a node with a
  distance; the other nodes from their paths. A car's race distance is its path's start and end node distances
  interpolated by its place on the path (0x4bbd50, a car on no path is not followed): the distance to go to the
  line. A circuit (Tracks.ini `loop`) counts a lap when that distance jumps from below 10 % of the lap to above 90 %
  (0x4c2c20; the lap: the line's path's length + its end node's distance - its start node's); a point to point race
  ends where it drops below 0: there the line is the finish. These paths, walked back from the line, are the race
  route; path distances are 3D (0x4c6fe0: segments of the path's points).
- "level.dat" (`Nfs6LevelData`): the start / finish line (`lines`: every record a copy of it) and the start grid
  (`grid`: 8 places for every race and their copies for tree 99; the game orders them along the first one's heading,
  FUN_0041b290). The files: a circuit's grid 8.5 + 16.7 i m behind the line, 3.3 m to its sides by turns; a point to
  point race's grid 40..700 m after the route's start, its finish 8..720 m before the route's end; places and lines
  turned to the road's heading + 90 degrees.
- "drvpath.ini" (`Nfs6DrvPathIni`): the compartments the race streams along its route, a cyclic chain in driving
  order (node 0: where the race starts); the track draws the current node, the next and the previous one and one
  more ahead and moves on when the car is in the next or previous compartment's floor (compNN.viv mesh.sim, 0x43b4f0:
  a quad holding the point on x / z); a car in none of the three is lost (0x43a3f0). The files' chains match the
  compartments their routes pass in order (where compartments overlap, the race's variant of the place).

What a route edit writes: the race route as the main road paths (type 1, first in the file: on a tie they win), split
where another path joins it (its end following the route point it is at; a point to point race's not from its
finish on: the walk back from the finish takes its last path whole) and, on a circuit, at the route's first point;
the line and the grid, both in their copies, kept while the route around them is unchanged, else made again
(a circuit's line at the start distance or where it was, its grid behind it; a point to point race's grid at the start
distance or where it was, its finish where it was, else 80 m before the end; `race_lines`); the compartment chain
kept while it streams the route (`chain_follows`), else made from the route (`compartment_chain`) with each node's fog
of the level's node of the same compartment (else the previous node's), every event's start node 0, the cop players'
start nodes from their positions. Reverse turns the other paths too; the other paths ending at an open route's first
point are turned to start there (the walk back from the finish stops at the route's start). The rest stays the
level's: the other paths (shortcuts, other roads: a path no longer meeting the route keeps no race distance), the
helicopter paths, the level's objects (props, the places of the AI, its game objects), its props' models and
lighting, the track list (names, `loop`, the shown `length`). A level is its folder: nothing of the other levels is
read."""

import hashlib
import math
import os
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from library.spatial_edit import ResourcePath
from library.utils.id import id_to_path

# the ends of road paths within this of each other on every axis are one node (0x4ba7b0)
NODE_TOLERANCE = 1.0
# the line's distance on its path is kept this far inside the path (0x4bb7c0)
LINE_CLAMP = 0.1
# the game's road paths' third field (100 mph in m/s, as the files store it)
PATH_SPEED = 44.702999114990234
ROUTE_PATH_TYPE = 1
# the grid of the game's levels: 8 places, the first 8.5 m behind the line, 16.7 m apart, 3.3 m to the sides by turns
GRID_PLACES = 8
GRID_FIRST = 8.5
GRID_SPACING = 16.7
GRID_SIDE = 3.3
# a point to point race's grid front (from the route's start) and finish (before its end) when not kept
OPEN_GRID_FRONT = 125.0
OPEN_FINISH_MARGIN = 80.0
# a line or grid is kept where it was while within this of the route
KEPT_DISTANCE = 30.0
# the level's own line and grid stay while the route's points this near them (route distance) are unchanged
KEPT_AROUND = 25.0
# the game reads 63 nodes at most
MAX_NODES = 63
# compartments overlapping the shown ones by this share of their floor are variants of a place: not shown
VARIANT_OVERLAP = 0.8
# the floor's points within this height of each other overlap
OVERLAP_HEIGHT = 1.5
# the route is sampled this often (m) for the compartments it passes
CHAIN_SAMPLE = 4.0
# the compartment the route goes on in is the one it stays on for longest, up to this many samples ahead
CHAIN_LOOK_AHEAD = 25
# the floor grid's cells (m)
FLOOR_CELL = 25.0
# the places of every race (tree and event)
EVERY_RACE = -1


# ---------------------------------------------------------------------------------------------------------------------
# geometry
# ---------------------------------------------------------------------------------------------------------------------


def polyline_distances(points: List[List[float]], heights: Optional[List[float]] = None) -> List[float]:
    """The distance along the polyline (x, y and a height each) of each point"""
    distances = [0.0]
    for i in range(1, len(points)):
        a, b = points[i - 1], points[i]
        dz = (heights[i] - heights[i - 1]) if heights else 0.0
        distances.append(distances[-1] + math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 + dz * dz))
    return distances


def _project(points: List[List[float]], closed: bool, x: float, y: float) -> Tuple[float, float, int, float]:
    """The nearest place of a polyline (x, y) to a point: (2D distance, distance along the polyline in 2D, segment,
    its fraction)"""
    best = (math.inf, 0.0, 0, 0.0)
    along = 0.0
    count = len(points) if closed else len(points) - 1
    for i in range(count):
        a, b = points[i], points[(i + 1) % len(points)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length2 = dx * dx + dy * dy
        t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / length2))
        d = math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)
        if d < best[0]:
            best = (d, along + t * math.sqrt(length2), i, t)
        along += math.sqrt(length2)
    return best


@dataclass
class RouteLine:
    """A route of points [x, y] (the paths' x, z: the game's ground plane) with heights, closed or not, by distance"""

    xy: List[List[float]]
    heights: List[float]
    closed: bool
    distances: List[float] = field(init=False)
    length: float = field(init=False)

    def __post_init__(self):
        points = self.xy + ([self.xy[0]] if self.closed else [])
        heights = self.heights + ([self.heights[0]] if self.closed else [])
        self.distances = polyline_distances(points, heights)
        self.length = self.distances[-1]

    def at(self, distance: float) -> Tuple[float, float, float, float]:
        """x, y, height and heading (radians, atan2 of the direction's y, x) at a distance (wrapped on a loop,
        clamped on an open route)"""
        if self.closed:
            distance %= self.length or 1
        else:
            distance = max(0.0, min(self.length, distance))
        n = len(self.xy)
        count = n if self.closed else n - 1
        for i in range(count):
            if self.distances[i + 1] >= distance or i == count - 1:
                a, b = self.xy[i], self.xy[(i + 1) % n]
                ha, hb = self.heights[i], self.heights[(i + 1) % n]
                span = self.distances[i + 1] - self.distances[i]
                t = 0.0 if span == 0 else max(0.0, min(1.0, (distance - self.distances[i]) / span))
                return (
                    a[0] + (b[0] - a[0]) * t,
                    a[1] + (b[1] - a[1]) * t,
                    ha + (hb - ha) * t,
                    math.atan2(b[1] - a[1], b[0] - a[0]),
                )
        return (*self.xy[0], self.heights[0], 0.0)

    def project(self, x: float, y: float) -> Tuple[float, float]:
        """(2D distance to the route, route distance) of the nearest place of the route"""
        d, _, i, t = _project(self.xy, self.closed, x, y)
        return d, self.distances[i] + (self.distances[i + 1] - self.distances[i]) * t

    def passes(self, x: float, y: float, within: float) -> List[Tuple[float, float]]:
        """(2D distance, route distance) of the nearest place of every pass of the route within `within` of the point
        (a route passing a place twice: both)"""
        n = len(self.xy)
        count = n if self.closed else n - 1
        nearest = []
        for i in range(count):
            a, b = self.xy[i], self.xy[(i + 1) % n]
            dx, dy = b[0] - a[0], b[1] - a[1]
            length2 = dx * dx + dy * dy
            t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / length2))
            d = math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)
            nearest.append((d, self.distances[i] + (self.distances[i + 1] - self.distances[i]) * t))
        result = []
        for i, (d, along) in enumerate(nearest):
            if d > within:
                continue
            before = nearest[i - 1][0] if i > 0 or self.closed else math.inf
            after = nearest[(i + 1) % count][0] if i + 1 < count or self.closed else math.inf
            if d <= before and d < after:
                result.append((d, along))
        return result

    def place_of(self, x: float, y: float, prefer) -> Tuple[float, float]:
        """(2D distance, route distance) of the pass of the route by a point `prefer` picks (a key of route distances,
        the least wins), of the nearest place without a pass within `KEPT_DISTANCE`"""
        passes = self.passes(x, y, KEPT_DISTANCE)
        return min(passes, key=lambda p: prefer(p[1])) if passes else self.project(x, y)


# ---------------------------------------------------------------------------------------------------------------------
# the compartments' floors (compNN.viv mesh.sim)
# ---------------------------------------------------------------------------------------------------------------------


def compartment_floor_quads(mesh_sim: bytes):
    """The floor quads of a compartment's "mesh.sim" (in its "compNN.viv"): a 32-bit count, 4 bytes, then a 64-byte
    record each (0x43b970 reads them: four corners x, y, z, four light bytes (TrackPos_LightLevel 0x43b600), a normal
    of three 16-bit values, 2 bytes, four edge flags). Returns an array (n, 4, 3) in the AI paths' coordinates (the
    file has the world's: z negated)"""
    import numpy as np

    from resources.eac.maps.nfs6_floor import mesh_sim_corners

    count = int.from_bytes(mesh_sim[:4], 'little')
    count = min(count, max(0, (len(mesh_sim) - 8) // 64))
    corners = mesh_sim_corners(mesh_sim, count).astype(np.float64)
    corners[:, :, 2] *= -1
    return corners


class Nfs6Floors:
    """The floors of a location's compartments (`quads`: number -> (n, 4, 3), the AI paths' coordinates), in a grid of
    `FLOOR_CELL` cells for point queries"""

    def __init__(self, quads: Dict[int, Any]):
        import numpy as np

        self.quads = quads
        # the outlines made (`outline`), by the compartments: the viewer asks for the chain's with every chunk
        self._outlines: Dict[Tuple[int, ...], List[List[float]]] = {}
        self.cells: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
        for number, corners in quads.items():
            if not len(corners):
                continue
            lo = np.floor(corners[:, :, [0, 2]].min(axis=1) / FLOOR_CELL).astype(int)
            hi = np.floor(corners[:, :, [0, 2]].max(axis=1) / FLOOR_CELL).astype(int)
            for q in range(len(corners)):
                for cx in range(lo[q, 0], hi[q, 0] + 1):
                    for cz in range(lo[q, 1], hi[q, 1] + 1):
                        self.cells.setdefault((cx, cz), []).append((number, q))

    def hits(self, x: float, z: float, compartments=None) -> List[Tuple[int, float]]:
        """(compartment, floor height) of every quad holding the point (x, z) (any winding, edges included), of the
        given compartments (all without)"""
        result = []
        for number, q in self.cells.get((math.floor(x / FLOOR_CELL), math.floor(z / FLOOR_CELL)), []):
            if compartments is not None and number not in compartments:
                continue
            corners = self.quads[number][q]
            height = _quad_height(corners, x, z)
            if height is not None:
                result.append((number, height))
        return result

    def height(self, x: float, z: float, near: Optional[float], compartments=None) -> Optional[float]:
        """The floor height under (x, z) nearest to `near` (the highest without), None off the floors"""
        heights = [h for _, h in self.hits(x, z, compartments)]
        if not heights:
            return None
        return max(heights) if near is None else min(heights, key=lambda h: abs(h - near))

    def overlap(self, number: int, others) -> float:
        """The share of a compartment's floor (its quads' centres) over the floors of `others` within
        `OVERLAP_HEIGHT`"""
        corners = self.quads.get(number)
        if corners is None or not len(corners):
            return 0.0
        centres = corners.mean(axis=1)[::3]
        covered = 0
        for cx, cy, cz in centres:
            if any(abs(h - cy) < OVERLAP_HEIGHT for _, h in self.hits(cx, cz, others)):
                covered += 1
        return covered / len(centres)

    def outline(self, compartments) -> List[List[float]]:
        """The edges of the floors of the compartments no other quad of them shares: [x0, y0, z0, x1, y1, z1] (made
        once per set of compartments)"""
        key = tuple(sorted(set(compartments)))
        if key not in self._outlines:
            self._outlines[key] = self._outline(key)
        return self._outlines[key]

    def _outline(self, compartments) -> List[List[float]]:
        counts: Dict[tuple, int] = {}
        edges: Dict[tuple, tuple] = {}
        for number in compartments:
            for corners in self.quads.get(number, []):
                for i in range(4):
                    a, b = tuple(corners[i]), tuple(corners[(i + 1) % 4])
                    if a == b:
                        continue
                    key = tuple(sorted((tuple(round(v, 1) for v in a), tuple(round(v, 1) for v in b))))
                    counts[key] = counts.get(key, 0) + 1
                    edges[key] = (a, b)
        return [[*edges[k][0], *edges[k][1]] for k, c in counts.items() if c == 1]


def _quad_height(corners, x: float, z: float) -> Optional[float]:
    """The height at (x, z) of the quad (its triangles 0 1 2 and 0 2 3), None outside"""
    for a, b, c in ((corners[0], corners[1], corners[2]), (corners[0], corners[2], corners[3])):
        det = (b[2] - c[2]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[2] - c[2])
        if abs(det) < 1e-9:
            continue
        w1 = ((b[2] - c[2]) * (x - c[0]) + (c[0] - b[0]) * (z - c[2])) / det
        w2 = ((c[2] - a[2]) * (x - c[0]) + (a[0] - c[0]) * (z - c[2])) / det
        w3 = 1 - w1 - w2
        if w1 >= -1e-6 and w2 >= -1e-6 and w3 >= -1e-6:
            return float(w1 * a[1] + w2 * b[1] + w3 * c[1])
    return None


_FLOORS_LOCK = threading.RLock()
_FLOORS: Dict[str, Tuple[list, Nfs6Floors]] = {}


def location_compartments(folder: str) -> Dict[int, Tuple[Optional[str], Optional[str]]]:
    """The compartments of a location folder: number -> (compNN.o, compNN.viv) paths (None for a missing one)"""
    found: Dict[int, List[Optional[str]]] = {}
    try:
        names = os.listdir(folder)
    except OSError:
        return {}
    for name in names:
        match = re.fullmatch(r'comp(\d+)\.(o|viv)', name, re.IGNORECASE)
        if match:
            entry = found.setdefault(int(match.group(1)), [None, None])
            entry[0 if match.group(2).lower() == 'o' else 1] = os.path.join(folder, name)
    return {k: (v[0], v[1]) for k, v in sorted(found.items())}


def _floor_file_key(path: str) -> list:
    """What a compartment's floor is read from: the file on disk, or its data in memory while it has unsaved changes
    (its floor following a terrain edit, `nfs6_floor.py`)"""
    from library.changes_service import ChangesService
    from library.utils.id import path_to_name

    if ChangesService.is_unsaved(path_to_name(path)):
        from library import require_file
        from resources.eac.maps.nfs6_floor import viv_mesh_sim

        _, _, data = require_file(path)
        _, raw = viv_mesh_sim(data)
        return [path, 'memory', hashlib.sha1(raw).hexdigest() if raw is not None else None]
    stat = os.stat(path)
    return [path, stat.st_mtime_ns, stat.st_size]


def location_floors(folder: str) -> Nfs6Floors:
    """The floors of every compartment of a location folder, read again when a "compNN.viv" changed on disk or in
    memory"""
    from library import require_file
    from library.lazy import load_all
    from resources.eac.maps.nfs6_floor import viv_mesh_sim

    vivs = {n: viv for n, (_, viv) in location_compartments(folder).items() if viv}
    key = [[n, *_floor_file_key(p)] for n, p in vivs.items()]
    with _FLOORS_LOCK:
        cached = _FLOORS.get(folder)
        if cached is not None and cached[0] == key:
            return cached[1]
        quads = {}
        for number, path in vivs.items():
            try:
                _, _, data = require_file(path)
                load_all(data)
                _, raw = viv_mesh_sim(data)
                if raw is not None:
                    quads[number] = compartment_floor_quads(raw)
            except Exception:
                import traceback

                traceback.print_exc()
        floors = Nfs6Floors(quads)
        _FLOORS[folder] = (key, floors)
        return floors


def shown_compartments(floors: Nfs6Floors, numbers: List[int], own: List[int]) -> List[int]:
    """The compartments of a location the track viewer shows (in number order): the level's own (`own`), then every
    other one whose floor lies over those shown for less than `VARIANT_OVERLAP` (the others are variants of a place
    shown: a junction with or without barriers, a start area)"""
    shown = [n for n in numbers if n in set(own)]
    for number in numbers:
        if number in shown:
            continue
        if not shown or floors.overlap(number, set(shown)) < VARIANT_OVERLAP:
            shown.append(number)
    return sorted(shown)


# ---------------------------------------------------------------------------------------------------------------------
# the race route of the road paths (0x4ba7b0, 0x4bb7c0)
# ---------------------------------------------------------------------------------------------------------------------


def _xyz(point: dict) -> Tuple[float, float, float]:
    p = point['position']
    return p['x'], p['y'], p['z']


def path_graph(paths: List[dict]) -> List[Optional[Tuple[int, int]]]:
    """The start and end node of every road path (None for a path the game drops: fewer than 2 points), nodes made
    as 0x4ba7b0 makes them (the first node within `NODE_TOLERANCE` on every axis)"""
    nodes: List[Tuple[float, float, float]] = []

    def node(p):
        for i, q in enumerate(nodes):
            if (
                abs(q[0] - p[0]) < NODE_TOLERANCE
                and abs(q[1] - p[1]) < NODE_TOLERANCE
                and abs(q[2] - p[2]) < NODE_TOLERANCE
            ):
                return i
        nodes.append(p)
        return len(nodes) - 1

    ends = []
    for path in paths:
        points = path['points']
        if len(points) < 2:
            ends.append(None)
            continue
        ends.append((node(_xyz(points[0])), node(_xyz(points[-1]))))
    return ends


def _path_length(path: dict) -> float:
    points = [_xyz(p) for p in path['points']]
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def _nearest_path(paths: List[dict], ends, position) -> Tuple[Optional[int], float]:
    """The road path with the segment nearest to a position (3D) and the distance along it of the nearest place"""
    best = (math.inf, None, 0.0)
    for i, path in enumerate(paths):
        if ends[i] is None:
            continue
        points = [_xyz(p) for p in path['points']]
        along = 0.0
        for a, b in zip(points, points[1:]):
            d = [b[k] - a[k] for k in range(3)]
            length2 = sum(v * v for v in d)
            length = math.sqrt(length2)
            t = (
                0.0
                if length2 == 0
                else max(0.0, min(1.0, sum((position[k] - a[k]) * d[k] for k in range(3)) / length2))
            )
            distance = math.dist(position, [a[k] + t * d[k] for k in range(3)])
            if distance < best[0]:
                best = (distance, i, along + t * length)
            along += length
    return best[1], best[2]


def race_walk(paths: List[dict], line) -> Tuple[List[int], bool]:
    """The race route of road paths as the race distances go (0x4bb7c0): (the paths of the route in driving order,
    whether it is a loop). The walk stops at a node with a distance: a loop when that is the line path's start (the
    loop starts at its path of the lowest index), else the route starts at the node before it"""
    ends = path_graph(paths)
    first, _ = _nearest_path(paths, ends, line)
    if first is None:
        return [], False
    walked = [first]
    seen = {ends[first][0]: 0}
    current = first
    while True:
        start = ends[current][0]
        candidates = [i for i, e in enumerate(ends) if e is not None and e[1] == start]
        if not candidates:
            return walked[::-1], False
        best = candidates[0]
        for i in candidates:
            if paths[i]['path_type'] < paths[best]['path_type']:
                best = i
        node = ends[best][0]
        if node in seen and seen[node] != 0:
            return walked[::-1], False
        walked.append(best)
        if node in seen:
            cycle = walked[1:][::-1]
            low = cycle.index(min(cycle))
            return cycle[low:] + cycle[:low], True
        seen[node] = len(walked) - 1
        current = best


# ---------------------------------------------------------------------------------------------------------------------
# the route of a level
# ---------------------------------------------------------------------------------------------------------------------

# a point's values besides its position: its widths, racing line offset and wanted speed
_ATTRIBUTES = ('left_width', 'right_width', 'aim_offset', 'target_speed')


@dataclass
class Nfs6Route:
    """The race route of a level's road paths: its points (the paths' x, z; `heights` their y),
    their other values (`attributes`: widths, racing line offset, wanted speed), whether it is a loop, its paths (`paths`, driving order), the start / finish
    line's route distance (`line`, None without one) and the other paths' ends at its points (`junctions`: point ->
    [(path, 0 its first point / -1 its last)])"""

    xy: List[List[float]]
    heights: List[float]
    attributes: List[List[float]]
    closed: bool
    paths: List[int]
    line: Optional[float]
    junctions: Dict[int, List[Tuple[int, int]]]

    def line_of(self) -> RouteLine:
        return RouteLine(self.xy, self.heights, self.closed)


def read_route(road_paths: dict, line_position) -> Optional[Nfs6Route]:
    """The race route of the road paths from the line's position ([x, y, z] of the paths), None without one"""
    paths = road_paths['paths']
    if line_position is None or not paths:
        return None
    route_paths, closed = race_walk(paths, line_position)
    if not route_paths:
        return None
    xy, heights, attributes = [], [], []
    for k, i in enumerate(route_paths):
        points = paths[i]['points']
        for j, p in enumerate(points):
            if k > 0 and j == 0:
                continue
            x, y, z = _xyz(p)
            xy.append([x, z])
            heights.append(y)
            attributes.append([p[a] for a in _ATTRIBUTES])
    if closed and len(xy) > 1 and math.dist(xy[0], xy[-1]) < NODE_TOLERANCE * 1.5:
        xy, heights, attributes = xy[:-1], heights[:-1], attributes[:-1]
    on_route = set(route_paths)
    junctions: Dict[int, List[Tuple[int, int]]] = {}
    for i, path in enumerate(paths):
        if i in on_route or len(path['points']) < 2:
            continue
        for end in (0, -1):
            x, y, z = _xyz(path['points'][end])
            for k, (px, pz) in enumerate(xy):
                if (
                    abs(px - x) < NODE_TOLERANCE
                    and abs(pz - z) < NODE_TOLERANCE
                    and abs(heights[k] - y) < NODE_TOLERANCE
                ):
                    junctions.setdefault(k, []).append((i, end))
                    break
    route = Nfs6Route(xy, heights, attributes, closed, route_paths, None, junctions)
    if len(xy) > 1:
        route.line = route.line_of().project(line_position[0], line_position[2])[1]
    return route


def _matched_points(old: Nfs6Route, points: List[List[float]]) -> List[Optional[int]]:
    """The old route point each new point is (the same position; a moved point: the same index of a list of the same
    length), None for a new one"""
    by_position = {(round(p[0], 4), round(p[1], 4)): i for i, p in enumerate(old.xy)}
    matched = [by_position.get((round(p[0], 4), round(p[1], 4))) for p in points]
    if len(points) == len(old.xy):
        matched = [m if m is not None else i for i, m in enumerate(matched)]
    return matched


def _interpolated(values: List[Optional[list]], closed: bool, default: list) -> List[list]:
    """The values filled in where None: linearly between the nearest known ones (by index), else `default`"""
    known = [i for i, v in enumerate(values) if v is not None]
    if not known:
        return [list(default) for _ in values]
    n = len(values)
    result = []
    for i, v in enumerate(values):
        if v is not None:
            result.append(list(v))
            continue
        before = [k for k in known if k < i] or ([k - n for k in known] if closed else [])
        after = [k for k in known if k > i] or ([k + n for k in known] if closed else [])
        if before and after:
            a, b = max(before), min(after)
            t = (i - a) / (b - a)
            va, vb = values[a % n], values[b % n]
            result.append([x + (y - x) * t for x, y in zip(va, vb)])
        else:
            result.append(list(values[(max(before) if before else min(after)) % n]))
    return result


def _point(x: float, y: float, z: float, attributes: List[float]) -> dict:
    return {'position': {'x': x, 'y': y, 'z': z}, **dict(zip(_ATTRIBUTES, attributes))}


def turned_path(path: dict) -> dict:
    """A road path driven the other way: its points reversed, left and right widths swapped, the racing line offset
    negated"""
    points = []
    for p in reversed(path['points']):
        points.append(
            {
                **p,
                'position': dict(p['position']),
                'left_width': -p['right_width'],
                'right_width': -p['left_width'],
                'aim_offset': -p['aim_offset'],
            }
        )
    return {**path, 'points': points}


def _ends_at(path: dict, place: Tuple[float, float, float]) -> bool:
    """Whether a road path of 2 points at least ends at the node of a place (x, y, z)"""
    if len(path['points']) < 2:
        return False
    end = _xyz(path['points'][-1])
    return all(abs(end[k] - place[k]) < NODE_TOLERANCE for k in range(3))


def route_paths_value(
    road_paths: dict,
    old: Nfs6Route,
    points: List[List[float]],
    heights: List[float],
    closed: bool,
    turned: bool = False,
    finish: Optional[float] = None,
) -> dict:
    """The road paths with the race route made the points (the paths' x, z; `heights`): the route's paths replaced by
    paths of type 1 written first, split where the other paths' ends are at its points (those ends moved with their
    points; an open route not from its `finish` on: the race is over there, the walk back from the finish takes its
    last path whole) and, on a loop, at the first point; with `turned` the other paths turned around too; on an open
    route the other paths ending at its first point turned to start there"""
    paths = road_paths['paths']
    matched = _matched_points(old, points)
    attributes = _interpolated(
        [old.attributes[m] if m is not None else None for m in matched], closed, [10.0, -10.0, 0.0, PATH_SPEED]
    )
    if turned:
        attributes = [[-a[1], -a[0], -a[2], a[3]] for a in attributes]
    new_index = {}
    for k, m in enumerate(matched):
        if m is not None and m not in new_index:
            new_index[m] = k
    others = [dict(p) for i, p in enumerate(paths) if i not in set(old.paths)]
    other_index = {i: n for n, i in enumerate(i for i in range(len(paths)) if i not in set(old.paths))}
    splits = {0} if closed else set()
    distances = RouteLine(points, heights, closed).distances if finish is not None else None
    for point, ends in old.junctions.items():
        k = new_index.get(point)
        if k is None:
            continue
        if distances is None or distances[k] < finish - LINE_CLAMP:
            splits.add(k)
        for path_index, end in ends:
            other = others[other_index[path_index]]
            other['points'] = list(other['points'])
            other['points'][end] = {
                **other['points'][end],
                'position': {'x': points[k][0], 'y': heights[k], 'z': points[k][1]},
            }
    if turned:
        others = [turned_path(p) for p in others]
    if not closed:
        # an open route's first node stays a dead end: the walk back from the finish stops there
        first = (points[0][0], heights[0], points[0][1])
        others = [turned_path(p) if _ends_at(p, first) else p for p in others]
    n = len(points)
    cuts = sorted(splits)
    if not closed:
        cuts = [0] + [c for c in cuts if 0 < c < n - 1] + [n - 1]
    template = paths[old.paths[0]] if old.paths else {'speed_limit': PATH_SPEED}
    route = []
    pieces = len(cuts) if closed else len(cuts) - 1
    for p in range(pieces):
        a = cuts[p]
        b = cuts[p + 1] if p + 1 < len(cuts) else cuts[0] + n
        indices = [k % n for k in range(a, b + 1)]
        route.append(
            {
                'name': f'AI_route{p}',
                'start_node': 0,
                'end_node': 0,
                'speed_limit': template.get('speed_limit', PATH_SPEED),
                'path_type': ROUTE_PATH_TYPE,
                'points': [_point(points[k][0], heights[k], points[k][1], attributes[k]) for k in indices],
            }
        )
    all_paths = route + others
    nodes = []
    for i, path in enumerate(all_paths):
        path['start_node'], path['end_node'] = 2 * i, 2 * i + 1
        nodes += [dict(path['points'][0]['position']), dict(path['points'][-1]['position'])]
    return {**road_paths, 'nodes': nodes, 'paths': all_paths}


# ---------------------------------------------------------------------------------------------------------------------
# the line and the grid (level.dat)
# ---------------------------------------------------------------------------------------------------------------------


def _rotation(heading: float) -> List[float]:
    """The quaternion of a place turned to a road heading (atan2(dz, dx)) + 90 degrees"""
    yaw = heading + math.pi / 2
    return [0.0, math.sin(yaw / 2), 0.0, math.cos(yaw / 2)]


def _heading_of(rotation: List[float]) -> float:
    return 2 * math.atan2(rotation[1], rotation[3]) - math.pi / 2


def _place(line: RouteLine, floors: Optional[Nfs6Floors], distance: float, side: float) -> dict:
    x, y, height, heading = line.at(distance)
    # left of the heading (x, y: the paths' x, z)
    px, py = x - math.sin(heading) * side, y + math.cos(heading) * side
    floor = floors.height(px, py, height) if floors is not None else None
    return {
        'position': {'x': px, 'y': floor if floor is not None and abs(floor - height) < 3 else height, 'z': py},
        'rotation': _rotation(heading),
    }


def grid_places(line: RouteLine, front: float, floors: Optional[Nfs6Floors]) -> List[dict]:
    """The 8 grid places, the first (pole) at the route distance `front`, the others behind it, to the sides by
    turns"""
    return [
        _place(line, floors, front - GRID_SPACING * k, -GRID_SIDE if k % 2 == 0 else GRID_SIDE)
        for k in range(GRID_PLACES)
    ]


def _unchanged_around(old: Nfs6Route, points: List[List[float]], distances: List[float], margin: float) -> bool:
    """Whether the old route's points within `margin` of the route distances are all points of the new route"""
    line = old.line_of()
    kept = {(round(p[0], 4), round(p[1], 4)) for p in points}
    for p, d in zip(old.xy, line.distances):
        near = False
        for target in distances:
            gap = abs(d - target)
            if old.closed and line.length:
                gap = min(gap, line.length - gap)
            near = near or gap <= margin
        if near and (round(p[0], 4), round(p[1], 4)) not in kept:
            return False
    return True


@dataclass
class RaceLines:
    """Where a route's line and grid go: their route distances (`line`, `front`: the pole) and whether the level's
    own stay (`keep_line`, `keep_grid`: the route around them unchanged)"""

    line: float
    front: float
    keep_line: bool
    keep_grid: bool


def race_lines(
    route: RouteLine,
    points: List[List[float]],
    old: Optional[Nfs6Route],
    start: Optional[float],
    grid: List[List[float]],
    keep: bool = True,
) -> RaceLines:
    """The line and the grid of a route (`grid`: the old grid places of every race, x, z): kept while the route around
    them (`KEPT_AROUND` m) is the old one's and no start is given; else a circuit's line at `start`, else where it
    was within `KEPT_DISTANCE`, else 12 m after the first point, its grid behind it; a point to point race's grid
    front at `start`, else where it was, else `OPEN_GRID_FRONT`, its finish where it was, else
    `OPEN_FINISH_MARGIN` before the end. Without `keep` (a route turned around) both are made again"""
    old_line = old_line_old = None
    if old is not None and old.line is not None and len(old.xy) > 1:
        old_route = old.line_of()
        x, y, _, _ = old_route.at(old.line)
        distance, along = route.project(x, y)
        old_line = along if distance <= KEPT_DISTANCE else None
        old_line_old = old.line
    old_front = None
    grid_old = []
    if old is not None and grid and len(old.xy) > 1:
        old_route = old.line_of()
        # the grid's pass of a route by it: an open route's earliest, a circuit's nearest behind the line
        behind = lambda r, line_at: (
            (lambda d: (line_at - d) % r.length) if r.closed and line_at is not None and r.length else (lambda d: d)
        )
        grid_old = [old_route.place_of(x, z, behind(old_route, old_line_old))[1] for x, z in grid]
        pole = grid[
            max(range(len(grid)), key=lambda i: _ahead(grid_old[i], old_line_old, old.closed, old_route.length))
        ]
        distance, along = route.place_of(*pole, behind(route, old_line))
        old_front = along if distance <= KEPT_DISTANCE else None
    keep_line = keep and start is None and old_line is not None and old.closed == route.closed
    keep_line = keep_line and _unchanged_around(old, points, [old_line_old], KEPT_AROUND)
    keep_grid = (
        keep_line if route.closed else (keep and start is None and old is not None and old.closed == route.closed)
    )
    keep_grid = keep_grid and old_front is not None and _unchanged_around(old, points, grid_old, KEPT_AROUND)
    if route.closed:
        line = start if start is not None else (old_line if old_line is not None else min(12.0, route.length / 2))
        front = old_front if keep_grid else line - GRID_FIRST
        return RaceLines(line, front, keep_line, keep_grid)
    front = start if start is not None else (old_front if old_front is not None else OPEN_GRID_FRONT)
    front = max(GRID_SPACING * (GRID_PLACES - 1), min(front, route.length))
    finish = old_line if old_line is not None and front < old_line <= route.length - LINE_CLAMP else None
    if finish is None:
        finish = max(front + GRID_SPACING, route.length - OPEN_FINISH_MARGIN)
    finish = min(finish, route.length - LINE_CLAMP)
    # a route too short for the grid before the finish: the grid's front a place before the finish, its last place on
    # the route (not every car at its start)
    if front >= finish:
        front = finish - GRID_SPACING
    if front < GRID_SPACING * (GRID_PLACES - 1):
        raise ValueError(
            f'A point to point race route is {GRID_SPACING * GRID_PLACES + LINE_CLAMP:.1f} m long at least: its grid '
            f'of {GRID_PLACES} places lies before its finish line'
        )
    return RaceLines(finish, front, keep_line and finish == old_line, keep_grid)


def _ahead(distance: float, line: Optional[float], closed: bool, length: float) -> float:
    """How far a route distance is along the race: on a circuit the nearer the line from behind the more, on a point
    to point race the farther"""
    if closed and line is not None and length:
        return -((line - distance) % length)
    return distance


def level_line_position(level_data: Optional[dict]) -> Optional[List[float]]:
    """The start / finish line the race distances start from: the first line of every race (tree -1, event -1)"""
    if not level_data:
        return None
    for place in level_data['level']['lines']:
        if place['tree'] == EVERY_RACE and place['event'] == EVERY_RACE:
            p = place['position']
            return [p['x'], p['y'], p['z']]
    return None


def grid_positions(level_data: Optional[dict]) -> List[List[float]]:
    """The grid places of every race (x, z)"""
    if not level_data:
        return []
    return [[g['position']['x'], g['position']['z']] for g in level_data['level']['grid'] if g['tree'] == EVERY_RACE]


def level_values(
    level_id: str, level_data: dict, line_place: Optional[dict], places: Optional[List[dict]]
) -> Dict[Any, Any]:
    """New values of level.dat: every line the line, the grid places of each race group (tree, event) the places in
    file order from the last one back (the files' order: the pole last); None: kept"""
    values = {}
    for i, _ in enumerate(level_data['level']['lines'] if line_place else []):
        values[ResourcePath(level_id, f'level/lines/{i}/position')] = dict(line_place['position'])
        values[ResourcePath(level_id, f'level/lines/{i}/rotation')] = list(line_place['rotation'])
    if not places:
        return values
    groups: Dict[Tuple[int, int], List[int]] = {}
    for i, place in enumerate(level_data['level']['grid']):
        groups.setdefault((place['tree'], place['event']), []).append(i)
    for indices in groups.values():
        for n, i in enumerate(indices):
            slot = places[min(len(indices) - 1 - n, len(places) - 1)]
            values[ResourcePath(level_id, f'level/grid/{i}/position')] = dict(slot['position'])
            values[ResourcePath(level_id, f'level/grid/{i}/rotation')] = list(slot['rotation'])
    return values


# ---------------------------------------------------------------------------------------------------------------------
# the compartment chain (drvpath.ini)
# ---------------------------------------------------------------------------------------------------------------------


def compartment_chain(
    floors: Nfs6Floors, route: RouteLine, shown: List[int], own: List[int], start: float
) -> List[int]:
    """The compartments the route passes, in driving order (sampled every `CHAIN_SAMPLE` m): the one holding a point
    kept while it does, else of those holding it the level's own, the one the route stays on longest; node 0 the
    compartment at the route distance `start` (the grid), a loop closed. At most `MAX_NODES`"""
    count = max(2, int(route.length // CHAIN_SAMPLE))
    samples = [route.at(route.length * k / count) for k in range(count + (0 if route.closed else 1))]
    allowed = set(shown)
    own_set = set(own)
    visits: List[List[int]] = []  # [compartment, first sample]
    current = None
    inside = [
        {n for n, h in floors.hits(x, z, allowed) if abs(h - height) <= OVERLAP_HEIGHT} for x, z, height, _ in samples
    ]
    for k, (x, z, height, _) in enumerate(samples):
        hits = [n for n, _ in floors.hits(x, z, allowed)]
        if not hits or current in hits:
            continue

        def ahead(number: int) -> int:
            # how far the route stays on its floor from here (wrapping on a loop)
            run = 0
            for j in range(k, k + CHAIN_LOOK_AHEAD):
                if not route.closed and j >= len(samples):
                    break
                if number not in inside[j % len(samples)]:
                    break
                run += 1
            return run

        current = min(hits, key=lambda n: (n not in own_set, -ahead(n), n))
        visits.append([current, k])
    if not visits:
        return []
    start_distance = start % route.length if route.closed and route.length else max(0.0, min(start, route.length))
    start_sample = start_distance / (route.length or 1) * count
    first = max((i for i, v in enumerate(visits) if v[1] <= start_sample), default=0)
    chain = []
    for number, _ in visits[first:] + visits[:first]:
        if not chain or chain[-1] != number:
            chain.append(number)
    if len(chain) > 1 and chain[0] == chain[-1]:
        chain.pop()
    return chain[:MAX_NODES]


def _route_samples(
    route: RouteLine, start: float, end: Optional[float] = None
) -> List[Tuple[float, float, float, float]]:
    """The route every `CHAIN_SAMPLE` m from the route distance `start` on: once round a loop, to `end` (default: the
    end) of an open route"""
    end = start + route.length if route.closed else (route.length if end is None else end)
    count = max(1, int((end - start) // CHAIN_SAMPLE))
    return [route.at(start + (end - start) * k / count) for k in range(count + 1)]


def chain_follows(
    floors: Nfs6Floors, route: RouteLine, chain: List[int], start: float, finish: Optional[float] = None
) -> bool:
    """Whether a compartment chain streams the route as the game would (0x43a3f0, 0x43a150): from node 0 at the route
    distance `start` (the grid) on (to the `finish` of an open route), every place of the route on a floor is in the
    current node's compartment, the next or the previous one's (x / z, as 0x43b4f0 tests), the node moving on to the
    one holding it"""
    if not chain:
        return False
    n = len(chain)
    current = 0
    for x, z, _, _ in _route_samples(route, start, finish):
        hits = {number for number, _ in floors.hits(x, z)}
        if not hits or chain[current] in hits:
            continue
        if chain[(current + 1) % n] in hits:
            current = (current + 1) % n
        elif chain[(current - 1) % n] in hits:
            current = (current - 1) % n
        else:
            return False
    return True


def drvpath_values(
    drvpath_id: str, drvpath: dict, chain: List[int], floors: Nfs6Floors, cop_positions=None
) -> Dict[Any, Any]:
    """New values of drvpath.ini for a compartment chain: its nodes and nodenum, each node's fog (the level's node of
    the same compartment's, else the previous new node's, else the first), every event's start node 0, the cop
    players' start nodes (a node of a compartment holding their position: the old one if it still does, else the
    first; none holding it: kept)"""
    from copy import deepcopy

    old_nodes = drvpath.get('nodes') or []
    old_effects = drvpath.get('effects') or []
    effects_by_name = {e.get('section', '').lower(): e for e in old_effects}
    fog_of = {}
    for i, node in enumerate(old_nodes):
        effect = effects_by_name.get(f'effects{i}')
        if node.get('compartmentId') is not None and effect is not None:
            fog_of.setdefault(node['compartmentId'], effect)
    template_node = old_nodes[0] if old_nodes else {'compartmentId': 0, 'other_keys': []}
    nodes, effects = [], []
    previous = old_effects[0] if old_effects else None
    for i, number in enumerate(chain):
        nodes.append({**deepcopy(template_node), 'section': f'node{i}', 'compartmentId': number, 'other_keys': []})
        effect = fog_of.get(number, previous)
        if effect is not None:
            effects.append({**deepcopy(effect), 'section': f'effects{i}'})
            previous = effect
    values = {
        ResourcePath(drvpath_id, 'path/nodenum'): len(nodes),
        ResourcePath(drvpath_id, 'nodes'): nodes,
        ResourcePath(drvpath_id, 'effects'): effects,
    }
    for i, event in enumerate(drvpath.get('events') or []):
        values[ResourcePath(drvpath_id, f'events/{i}/startNode')] = 0
    for i, cop in enumerate(drvpath.get('player_cops') or []):
        if cop.get('posX') is None or cop.get('posZ') is None:
            continue
        # the cop players' positions are the world's: z of the paths negated
        held = {n for n, _ in floors.hits(cop['posX'], -cop['posZ'])}
        nodes_holding = [k for k, number in enumerate(chain) if number in held]
        if nodes_holding:
            kept = cop.get('startNode')
            values[ResourcePath(drvpath_id, f'player_cops/{i}/startNode')] = (
                kept if kept in nodes_holding else nodes_holding[0]
            )
        elif (cop.get('startNode') or 0) >= len(chain):
            values[ResourcePath(drvpath_id, f'player_cops/{i}/startNode')] = 0
    return values


# ---------------------------------------------------------------------------------------------------------------------
# a level
# ---------------------------------------------------------------------------------------------------------------------

_SHOWN_LOCK = threading.RLock()
# (level folder, track folder, its compartments, drvpath.ini) -> the compartments shown, made from the chain the first
# time
_SHOWN: Dict[tuple, List[int]] = {}


def _file_data(path: Optional[str]) -> Tuple[Optional[str], Optional[dict]]:
    """(file id, data) of a file of the level (from the file cache: with the GUI's unsaved edits), (None, None)"""
    from library import require_file
    from library.loader import path_to_name

    if not path or not os.path.isfile(path):
        return None, None
    try:
        _, _, data = require_file(path)
        return path_to_name(path), data
    except Exception:
        import traceback

        traceback.print_exc()
        return None, None


def _chain_of(drvpath: Optional[dict]) -> List[int]:
    if not drvpath:
        return []
    return [n['compartmentId'] for n in drvpath.get('nodes') or [] if n.get('compartmentId') is not None]


def level_number(path: str) -> Optional[int]:
    match = re.search(r'level(\d+)[\\/][^\\/]*$', path.replace('\\', '/'), re.IGNORECASE)
    return int(match.group(1)) if match else None


class Nfs6Race:
    """The race of a level: its road paths (`data`, aipaths.dat), the level's level.dat and drvpath.ini (their data
    in the file cache, edits included), the location's compartments (`Nfs6AiPaths`'s linked files of the resource
    `resource_id`)"""

    def __init__(self, data: dict, resource_id: Optional[str]):
        from resources.eac.maps.nfs6 import (
            NFS6_LEVEL_DATA,
            NFS6_LEVEL_DRVPATH,
            NFS6_ROUTE_TRACK_FOLDER,
            NFS6_TRACKS_INI,
        )

        self.data = data
        self.id = resource_id
        self.path = id_to_path(resource_id) if resource_id else None
        self.level_path = NFS6_LEVEL_DATA.path(resource_id)
        self.drvpath_path = NFS6_LEVEL_DRVPATH.path(resource_id)
        self.folder = NFS6_ROUTE_TRACK_FOLDER.path(resource_id)
        self.tracks_ini = NFS6_TRACKS_INI.path(resource_id)

    @staticmethod
    def of(data: dict, resource_id: Optional[str]) -> 'Nfs6Race':
        return Nfs6Race(data, resource_id)

    def level_data(self) -> Tuple[Optional[str], Optional[dict]]:
        return _file_data(self.level_path)

    def drvpath(self) -> Tuple[Optional[str], Optional[dict]]:
        return _file_data(self.drvpath_path)

    def floors(self) -> Optional[Nfs6Floors]:
        return location_floors(self.folder) if self.folder else None

    def shown_compartments(self) -> List[int]:
        """The compartments the viewer shows (`shown_compartments`), made from the chain once per level, track folder
        (its compartment files) and drvpath.ini picked: the route's edits of the chain keep the viewer's chunks"""
        if not self.folder:
            return []
        numbers = list(location_compartments(self.folder))
        key = (
            os.path.normpath(os.path.dirname(self.path)) if self.path else None,
            os.path.normpath(self.folder),
            tuple(numbers),
            os.path.normpath(self.drvpath_path) if self.drvpath_path else None,
        )
        with _SHOWN_LOCK:
            if key not in _SHOWN:
                _SHOWN[key] = shown_compartments(self.floors(), numbers, _chain_of(self.drvpath()[1]))
            return _SHOWN[key]

    def route(self) -> Optional[Nfs6Route]:
        return read_route(self.data['road_paths'], level_line_position(self.level_data()[1]))

    def heights(self, points: List[List[float]]) -> List[float]:
        """Heights of points (the paths' x, z): a route point's own, else the shown floor's nearest to the route's
        height there"""
        route = self.route()
        floors = self.floors()
        shown = set(self.shown_compartments())
        by_position = {}
        if route is not None:
            by_position = {(round(p[0], 4), round(p[1], 4)): h for p, h in zip(route.xy, route.heights)}
        known = [by_position.get((round(p[0], 4), round(p[1], 4))) for p in points]
        near = _interpolated([[h] if h is not None else None for h in known], False, [0.0])
        heights = []
        for p, h, n in zip(points, known, near):
            if h is not None:
                heights.append(h)
                continue
            floor = floors.height(p[0], p[1], n[0], shown) if floors is not None else None
            if floor is None and floors is not None:
                floor = floors.height(p[0], p[1], n[0])
            heights.append(floor if floor is not None else n[0])
        return heights

    def chunk_numbers(self) -> List[int]:
        """The compartment of each chunk of the track viewer's export: those shown with a model file ("compNN.o")"""
        if not self.folder:
            return []
        files = location_compartments(self.folder)
        return [n for n in self.shown_compartments() if files.get(n, (None, None))[0]]

    def chunks_of(self, points: List[List[float]]) -> List[int]:
        """The viewer's chunk (`chunk_numbers`) of each point: the first whose floor holds it, else the nearest
        centre"""
        chunks = self.chunk_numbers()
        floors = self.floors()
        if not chunks or floors is None:
            return [0] * len(points)
        centres = []
        for number in chunks:
            corners = floors.quads.get(number)
            centres.append(corners.reshape(-1, 3).mean(axis=0) if corners is not None and len(corners) else None)
        index = {n: k for k, n in enumerate(chunks)}
        result = []
        for p in points:
            hits = [index[n] for n, _ in floors.hits(p[0], p[1], set(chunks))]
            if hits:
                result.append(min(hits))
                continue
            near = [(math.hypot(c[0] - p[0], c[2] - p[1]), k) for k, c in enumerate(centres) if c is not None]
            result.append(min(near)[1] if near else 0)
        return result

    def off_ground(self, points: List[List[float]]) -> List[int]:
        """Indexes of the points over no shown compartment's floor"""
        floors = self.floors()
        if floors is None:
            return []
        shown = set(self.shown_compartments())
        return [i for i, p in enumerate(points) if not floors.hits(p[0], p[1], shown)]

    def route_values(
        self, points: List[List[float]], closed: bool, start: Optional[float] = None, turned: bool = False
    ) -> Dict[Any, Any]:
        """New values of the level's files for the race route `points` (the paths' x, z), see the module docstring"""
        old = self.route()
        if old is None:
            raise ValueError('No race route here: the level needs its level.dat (the start / finish line)')
        if len(points) < 2:
            raise ValueError('A race route keeps 2 points at least')
        heights = self.heights(points)
        line = RouteLine(points, heights, closed)
        floors = self.floors()
        level_id, level_data = self.level_data()
        # a route of the other kind or a point to point race turned around (it starts at the other end): the line
        # and the grid where a new one's go; a circuit turned around keeps its line's place
        kept = old if old.closed == closed and not (turned and not closed) else None
        lines = race_lines(line, points, kept, start, grid_positions(level_data), keep=not turned)
        finish = None if closed else lines.line
        values: Dict[Any, Any] = {
            'road_paths': route_paths_value(self.data['road_paths'], old, points, heights, closed, turned, finish)
        }
        if level_id and level_data:
            values.update(
                level_values(
                    level_id,
                    level_data,
                    None if lines.keep_line else _place(line, floors, lines.line, 0.0),
                    None if lines.keep_grid else grid_places(line, lines.front, floors),
                )
            )
        drvpath_id, drvpath = self.drvpath()
        if drvpath_id and drvpath and floors is not None:
            own = _chain_of(drvpath)
            # the level's chain while it still streams the route (an unchanged route keeps its files)
            if not chain_follows(floors, line, own, lines.front, lines.line):
                chain = compartment_chain(floors, line, self.shown_compartments(), own, lines.front)
                if chain:
                    values.update(drvpath_values(drvpath_id, drvpath, chain, floors))
        return values

    # the viewer's files

    def route_json(self) -> Optional[Dict[str, Any]]:
        """The race route as the track viewer draws it ("race_route.json"): `race` (the level), `closed`, `length`,
        `points` and `spline` (the route) [x, y, z] (export axes, z up), `markers` (the grid places and the line:
        `name`, `index`, `position`, `heading` radians), `off_ground`, `roads` (the other road paths, [x, y, z]
        points), `compartments` (the chain of drvpath.ini); None without a route"""
        from resources.eac.geometries.nfs6 import eagl_to_export

        route = self.route()
        if route is None or len(route.xy) < 2:
            return None
        rounded = lambda values: [round(float(v), 2) for v in values]
        line = route.line_of()
        points = [rounded(eagl_to_export((x, h, z))) for (x, z), h in zip(route.xy, route.heights)]
        _, level_data = self.level_data()
        markers = []
        if level_data:
            for i, place in enumerate(level_data['level']['lines']):
                if place['tree'] == EVERY_RACE:
                    p = place['position']
                    name = 'ForwardStartLine' if route.closed else 'ForwardFinishLine'
                    # across the road; the export's angles go the other way round than the game's (its y is -z)
                    heading = _heading_of(place['rotation']) - math.pi / 2
                    markers.append(
                        {
                            'name': name,
                            'index': i,
                            'position': rounded(eagl_to_export(_xyz(place))),
                            'heading': round(-heading, 4),
                        }
                    )
                    break
            grid = [g for g in level_data['level']['grid'] if g['tree'] == EVERY_RACE]
            for i, place in enumerate(grid):
                markers.append(
                    {
                        'name': 'ForwardStartingPosition',
                        'index': i,
                        'position': rounded(eagl_to_export(_xyz(place))),
                        'heading': round(-_heading_of(place['rotation']), 4),
                    }
                )
        on_route = set(route.paths)
        as_line = lambda path: [rounded(eagl_to_export(_xyz(q))) for q in path['points']]
        return {
            'race': level_number(self.path) if self.path else None,
            'closed': route.closed,
            'length': round(line.length, 2),
            'points': points,
            'spline': points + ([points[0]] if route.closed else []),
            'markers': markers,
            'off_ground': self.off_ground(route.xy),
            'roads': [as_line(p) for i, p in enumerate(self.data['road_paths']['paths']) if i not in on_route],
            'compartments': _chain_of(self.drvpath()[1]),
        }

    def ground_json(self) -> Optional[Dict[str, Any]]:
        """The floors of the race's compartments (drvpath.ini's chain): `edges` [x0, y0, z0, x1, y1, z1] of all of them
        (export axes, `eagl_to_export`); `chain` the chunk of each node's compartment (`chunk_numbers`, null: none) and
        `floors` the edges [x0, y0, x1, y1] of each one's own floor by chunk, which the viewer's streaming tests the
        camera against as the game tests a car (Nfs6Compartment_HoldsPoint 0x43b4f0, x and z)"""
        floors = self.floors()
        chain = _chain_of(self.drvpath()[1])
        if floors is None or not chain:
            return None
        from resources.eac.geometries.nfs6 import eagl_to_export

        edges = floors.outline(sorted(set(chain)))
        numbers = self.chunk_numbers()
        chunks = [numbers.index(n) if n in numbers else None for n in chain]
        ends = lambda e: (eagl_to_export(e[:3]), eagl_to_export(e[3:]))
        return {
            'edges': [[round(float(v), 2) for v in (*a, *b)] for a, b in map(ends, edges)],
            'chain': chunks,
            'floors': {
                str(k): [
                    [round(float(v), 1) for v in (*a[:2], *b[:2])] for a, b in map(ends, floors.outline([numbers[k]]))
                ]
                for k in sorted({k for k in chunks if k is not None})
            },
        }

    # the levels of the location

    def track_slots(self) -> List[Dict[str, Any]]:
        """The levels the race can be saved as: the levels 0..5 of the location (Tracks.ini: the track of `id` % 3 =
        level % 3, levels 3..5 its reversed race) of the route's kind (a loop: `loop` 1), named by the track's
        `displayName`; each its folder levelNN next to the opened one"""
        route = self.route()
        if route is None or not self.path:
            return []
        current = level_number(self.path)
        location_dir = os.path.dirname(os.path.dirname(self.path))
        location = os.path.basename(location_dir)
        tracks = _location_tracks(self.tracks_ini, location)
        slots = []
        for level in range(6):
            track = tracks.get(level % 3)
            if tracks and (track is None or bool(track['loop']) != route.closed):
                continue
            folder = _level_folder(location_dir, level)
            name = track['name'] if track else ''
            slots.append(
                {
                    'race': level,
                    'name': f'{name} (reversed)' if level >= 3 and name else name,
                    'kind': 'circuit' if route.closed else 'point to point',
                    'path': folder,
                    'exists': os.path.isfile(os.path.join(folder, 'aipaths.dat')),
                    'current': level == current,
                }
            )
        return slots

    def save_as_level(self, level: int) -> List[str]:
        """Writes the race, as edited, as the level `level` of the location (`track_slots`): its aipaths.dat,
        level.dat and drvpath.ini, the opened level's other files (props, their textures, lighting) copied"""
        from library import require_file
        from library.loader import copy_game_file, refuse_open_files
        from resources.blackbox.maps.nfsu_race import write_file

        slot = next((s for s in self.track_slots() if s['race'] == level), None)
        if slot is None:
            raise ValueError(f'The race cannot be saved as level {level}: not a level of its kind')
        source = os.path.dirname(self.path)
        target = slot['path']
        if slot['current'] or os.path.normcase(os.path.abspath(target)) == os.path.normcase(os.path.abspath(source)):
            raise ValueError('This is the opened level: save it with Save')
        os.makedirs(target, exist_ok=True)
        own_files = [p for p in (self.path, self.level_path, self.drvpath_path) if p]
        own = {os.path.basename(p).lower() for p in own_files}
        copied = [
            name
            for name in sorted(os.listdir(source))
            if name.lower() not in own and os.path.isfile(os.path.join(source, name))
        ]
        written = [os.path.join(target, _file_name_in(target, os.path.basename(p))) for p in own_files]
        written += [os.path.join(target, _file_name_in(target, name)) for name in copied]
        refuse_open_files(written)
        for path, out in zip(own_files, written):
            _, block, data = require_file(path)
            write_file(out, block.pack(data))
        for name, out in zip(copied, written[len(own_files) :]):
            copy_game_file(os.path.join(source, name), out)
        return written


def _file_name_in(folder: str, name: str) -> str:
    """The name of the file `name` in a folder as spelled there (any case), else `name`"""
    try:
        return next((n for n in os.listdir(folder) if n.lower() == name.lower()), name)
    except OSError:
        return name


def _level_folder(location_dir: str, level: int) -> str:
    name = f'level{level:02d}'
    try:
        found = next((n for n in os.listdir(location_dir) if n.lower() == name), None)
    except OSError:
        found = None
    return os.path.join(location_dir, found or name)


def _location_tracks(tracks_ini: Optional[str], location: str) -> Dict[int, Dict[str, Any]]:
    """The tracks of a location in tracks/Tracks.ini (`[trackN]` `name`): `id` % 3 -> {'name' (of `displayName`:
    kTxtCoastalParklandsT11 -> Coastal Parklands), 'loop'}"""
    if not tracks_ini or not os.path.isfile(tracks_ini):
        return {}
    from resources.eac.ini import parse_ini

    with open(tracks_ini, 'rb') as f:
        raw = f.read()
    text = parse_ini(raw)
    tracks = {}
    for section in text.sections:
        values = {}
        for key in section.keys:
            line = key.line
            values[key.name.lower()] = raw[line.value_start : line.end].decode('latin-1').strip()
        if values.get('name', '').lower() != location.lower():
            continue
        try:
            number = int(values.get('id', ''))
        except ValueError:
            continue
        display = re.sub(r'^kTxt|T\d+$', '', values.get('displayname', ''))
        tracks.setdefault(
            number % 3,
            {
                'name': re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', display) or values.get('name', ''),
                'loop': values.get('loop', '0').strip() not in ('', '0'),
            },
        )
    return tracks
