"""The paths of an NFS Hot Pursuit 2 PC level's "aipaths.dat" (`Nfs6AiPaths`) edited point by point in the track
viewer: the road paths (the AI's roads, the race route's too) and the police helicopter's flight paths. NFSHP2.exe
joins the paths whose ends lie within 1 m of each other on every axis (0x4ba7b0): a moved end takes the ends joined
to it along. A path point's frame (0x4bf880): its direction to the next point (the last point's from the one before,
0x4bf680) made level, the widths and the racing line offset across it along (dir z, 0, -dir x)."""

import math
from typing import Any, Dict, List, Optional, Tuple

from library.spatial_edit import SpatialEditKind, SpatialHandle, float32
from resources.eac.geometries.nfs6 import eagl_from_export, eagl_to_export
from resources.eac.maps.nfs6_race import NODE_TOLERANCE, _xyz

NFS6_AI_PATH_SPATIAL_EDIT_KIND: SpatialEditKind = {
    'kind': 'path_point',
    'title': 'AI paths',
    'description': "Move the points of the road paths (aipaths.dat): the roads the AI drives, the race route's "
    "paths too. A path's end takes the ends of the paths joined there along (within 1 m, as NFSHP2.exe joins them). "
    'The race route and its distances follow the paths; the start / finish line, the grid (level.dat) and the '
    "compartment chain (drvpath.ini) stay as they are (the Route mode makes them again). The selected point's "
    "widths, racing line offset and wanted speed, and its path's name and difficulty, are in its fields",
    'translate_axes': 'xyz',
    'rotate_axes': '',
    'see_through': True,
    'moves_others': True,
}

NFS6_HELICOPTER_PATH_SPATIAL_EDIT_KIND: SpatialEditKind = {
    'kind': 'flight_point',
    'title': 'Helicopter paths',
    'description': "Move the points of the police helicopter's flight paths (aipaths.dat); a path's end takes the "
    'ends of the paths joined there along',
    'translate_axes': 'xyz',
    'rotate_axes': '',
    'see_through': True,
    'moves_others': True,
}

NFS6_AIM_POINT_SPATIAL_EDIT_KIND: SpatialEditKind = {
    'kind': 'aim_point',
    'title': 'Racing line',
    'description': "Drag the points of the AI's racing line: the point each road path point makes the AI steer at, "
    'its position + `aim_offset` across the path. Only the way across the road counts, a drag in any direction sets '
    "the offset; it snaps to the road's edges (`left_width`, `right_width`) and to the path's centre. The panel "
    'smooths, centres, mirrors or bends to the inside of the corner the selected points, and softens a drag over '
    'the points next to it (falloff)',
    'translate_axes': 'xy',
    'rotate_axes': '',
    'see_through': True,
    # a drag with a falloff changes the points next to the dragged one, which may lie in other chunks
    'moves_others': True,
}

# the graph of aipaths.dat each kind edits
PATH_KIND_GRAPHS = {'path_point': 'road_paths', 'flight_point': 'helicopter_paths', 'aim_point': 'road_paths'}

# a dragged racing line point snaps to the road's edges and the centre within this distance (m)
AIM_SNAP = 0.75
# the road's side the apex of a corner is bent to: this share of the width
APEX_SHARE = 0.8
# the points either side of a dragged racing line point its neighbours follow (falloff), by resource id
_AIM_FALLOFF: Dict[str, int] = {}


def _export(point: dict) -> List[float]:
    """A path point's position in the viewer's export space (`eagl_to_export`: x, -z, y of the file's)"""
    return eagl_to_export(_xyz(point))


def path_point_handles(race, data: dict, kind: str, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
    """The handles of every point of the kind's paths (in the given chunks of the viewer), ids "<path>/<point>" """
    graph = PATH_KIND_GRAPHS[kind]
    paths = data[graph]['paths']
    entries = [(i, j, point) for i, path in enumerate(paths) for j, point in enumerate(path['points'])]
    chunk_of = race.chunks_of([[p['position']['x'], p['position']['z']] for _, _, p in entries])
    wanted = None if chunks is None else set(chunks)
    handles = []
    for (i, j, point), chunk in zip(entries, chunk_of):
        if wanted is not None and chunk not in wanted:
            continue
        name = paths[i]['name'] or f'Path {i}'
        handles.append(
            {
                'id': f'{i}/{j}',
                'chunk': chunk,
                'position': _export(point),
                'rotation': None,
                'label': f'{name} point {j}',
                'data_path': f'{graph}/paths/{i}/points/{j}',
            }
        )
    return handles


def path_point_move_values(data: dict, kind: str, handle_id: str, position) -> Dict[Any, Any]:
    """New values of a path point moved to `position` (export space): its position, the ends joined to it when it is
    a path's end, and the files' copies of those ends in the graph's nodes (2 i its path's start, 2 i + 1 its end; not
    read by the game)"""
    graph = PATH_KIND_GRAPHS[kind]
    paths = data[graph]['paths']
    i, j = (int(x) for x in handle_id.split('/'))
    points = paths[i]['points']
    old = _xyz(points[j])
    new = tuple(float32(v) for v in eagl_from_export(position))
    moved = [(i, j)]
    if j in (0, len(points) - 1):
        for k, path in enumerate(paths):
            # a path of fewer than 2 points joins nothing: the game drops it
            if len(path['points']) < 2:
                continue
            for end in (0, len(path['points']) - 1):
                joined = all(abs(a - b) < NODE_TOLERANCE for a, b in zip(_xyz(path['points'][end]), old))
                if joined and (k, end) not in moved:
                    moved.append((k, end))
    values: Dict[Any, Any] = {}
    nodes = data[graph]['nodes']
    for k, end in moved:
        for axis, value in zip('xyz', new):
            values[f'{graph}/paths/{k}/points/{end}/position/{axis}'] = value
        last = len(paths[k]['points']) - 1
        for n, at in ((2 * k, 0), (2 * k + 1, last)):
            if at == end and n < len(nodes) and all(abs(nodes[n][a] - b) < 1e-3 for a, b in zip('xyz', old)):
                for axis, value in zip('xyz', new):
                    values[f'{graph}/nodes/{n}/{axis}'] = value
    return values


def aim_point_handles(race, data: dict, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
    """The handles of every racing line point (`aim_point`): the road path point's position + `aim_offset` across the
    path, ids "<path>/<point>" as the road points'"""
    paths = data['road_paths']['paths']
    handles = path_point_handles(race, data, 'aim_point', chunks)
    for handle in handles:
        i, j = (int(x) for x in handle['id'].split('/'))
        handle['position'] = racing_line_point(paths[i]['points'], j)
        handle['label'] = f'{paths[i]["name"] or f"Path {i}"} racing line {j}'
    return handles


def racing_line_point(points: List[dict], j: int) -> List[float]:
    """The racing line point of the path point j, export space"""
    x, y, z = _xyz(points[j])
    ax, az = across_of(points, j)
    offset = points[j]['aim_offset']
    return eagl_to_export((x + ax * offset, y, z + az * offset))


def aim_offset_at(points: List[dict], j: int, position) -> float:
    """The `aim_offset` of a racing line point dragged to `position` (export space): the way across the path of its
    distance from the path point, snapped to the road's edges and the centre"""
    x, _, z = _xyz(points[j])
    ax, az = across_of(points, j)
    px, _, pz = eagl_from_export([position[0], position[1], 0.0])
    offset = (px - x) * ax + (pz - z) * az
    for edge in (max(points[j]['left_width'], 0.0), min(points[j]['right_width'], 0.0), 0.0):
        if abs(offset - edge) < AIM_SNAP:
            return float32(edge)
    return float32(offset)


def falloff_weights(points: int) -> List[float]:
    """The shares of a drag the points 1, 2... next to a dragged one follow it by: a smooth step down to 0 past the
    `points`th one"""
    return [0.5 + 0.5 * math.cos(math.pi * k / (points + 1)) for k in range(1, points + 1)]


def aim_point_move_values(data: dict, handle_id: str, position, resource_id: str = '') -> Dict[Any, Any]:
    """New values of a racing line point dragged to `position`: its `aim_offset` and, with a falloff set
    (`set_aim_falloff`), those of the points next to it on its path by the share of their distance"""
    i, j = (int(x) for x in handle_id.split('/'))
    points = data['road_paths']['paths'][i]['points']
    new = aim_offset_at(points, j, position)
    delta = new - points[j]['aim_offset']
    prefix = f'road_paths/paths/{i}/points/'
    values: Dict[Any, Any] = {f'{prefix}{j}/aim_offset': new}
    for k, weight in enumerate(falloff_weights(_AIM_FALLOFF.get(resource_id, 0)), 1):
        for n in (j - k, j + k):
            if 0 <= n < len(points):
                values[f'{prefix}{n}/aim_offset'] = float32(points[n]['aim_offset'] + delta * weight)
    return values


def set_aim_falloff(resource_id: str, points: int) -> None:
    """Sets how many points either side of a dragged racing line point follow it (0: none)"""
    _AIM_FALLOFF[resource_id] = max(0, min(int(points), 30))


def aim_falloff(resource_id: str) -> int:
    return _AIM_FALLOFF.get(resource_id, 0)


def _runs(ids: List[str]) -> List[Tuple[int, List[int]]]:
    """The selected points of each path as runs of neighbours: (path, [points])"""
    by_path: Dict[int, List[int]] = {}
    for handle_id in ids:
        i, j = (int(x) for x in handle_id.split('/'))
        by_path.setdefault(i, []).append(j)
    runs = []
    for i, indices in sorted(by_path.items()):
        run: List[int] = []
        for j in sorted(set(indices)):
            if run and j != run[-1] + 1:
                runs.append((i, run))
                run = []
            run.append(j)
        runs.append((i, run))
    return runs


def aim_action_values(data: dict, action: str, ids: List[str]) -> Dict[Any, Any]:
    """New `aim_offset`s of the selected racing line points: 'smooth' (the mean of each with its neighbours), 'centre'
    (0), 'mirror' (the sign changed), 'apex' (each run of neighbours bent to the inside of its corner: the middle one
    `APEX_SHARE` of the way to the road's edge, the ends of the run less)"""
    paths = data['road_paths']['paths']
    values: Dict[Any, Any] = {}

    def put(i: int, j: int, offset: float):
        values[f'road_paths/paths/{i}/points/{j}/aim_offset'] = float32(offset)

    if action in ('centre', 'mirror', 'smooth'):
        for handle_id in ids:
            i, j = (int(x) for x in handle_id.split('/'))
            points = paths[i]['points']
            current = points[j]['aim_offset']
            if action == 'centre':
                put(i, j, 0.0)
            elif action == 'mirror':
                put(i, j, -current)
            else:
                around = [points[n]['aim_offset'] for n in (j - 1, j, j + 1) if 0 <= n < len(points)]
                put(i, j, sum(around) / len(around))
        return values
    if action != 'apex':
        raise ValueError(f'No action {action} of aim_point')
    for i, run in _runs(ids):
        points = paths[i]['points']
        for k, j in enumerate(run):
            if j == 0 or j == len(points) - 1:
                continue
            x0, _, z0 = _xyz(points[j - 1])
            x1, _, z1 = _xyz(points[j])
            x2, _, z2 = _xyz(points[j + 1])
            # turning toward the left (across) is a negative cross product of the headings
            turn = (x1 - x0) * (z2 - z1) - (z1 - z0) * (x2 - x1)
            if turn == 0:
                continue
            width = max(points[j]['left_width'], 0.0) if turn < 0 else min(points[j]['right_width'], 0.0)
            weight = math.sin(math.pi * (k + 1) / (len(run) + 1))
            current = points[j]['aim_offset']
            put(i, j, current + (width * APEX_SHARE - current) * weight)
    return values


def across_of(points: List[dict], j: int) -> Tuple[float, float]:
    """The unit vector (x, z) across a path at its point j, to the left: the point's direction to the next one (the last
    point's from the one before) made level, turned (dz, -dx) (0x4bf880); zero for a path of one point"""
    x, _, z = _xyz(points[j])
    if len(points) < 2:
        return 0.0, 0.0
    if j < len(points) - 1:
        nx, _, nz = _xyz(points[j + 1])
        dx, dz = nx - x, nz - z
    else:
        px, _, pz = _xyz(points[j - 1])
        dx, dz = x - px, z - pz
    length = math.hypot(dx, dz)
    return (dz / length, -dx / length) if length else (0.0, 0.0)


def path_point_edges(points: List[dict]) -> List[List[List[float]]]:
    """The edges of a path's drivable area: per point its left and right width across the path (0x4bf880), [left,
    right] lines of export space points"""
    left, right = [], []
    for j, point in enumerate(points):
        x, y, z = _xyz(point)
        across = across_of(points, j)
        for line, width in ((left, point['left_width']), (right, point['right_width'])):
            line.append(eagl_to_export((x + across[0] * width, y, z + across[1] * width)))
    return [left, right]


def racing_line(points: List[dict]) -> List[List[float]]:
    """The racing line of a path: per point its position + `aim_offset` across the path, export space points"""
    line = []
    for j, point in enumerate(points):
        x, y, z = _xyz(point)
        across = across_of(points, j)
        offset = point['aim_offset']
        line.append(eagl_to_export((x + across[0] * offset, y, z + across[1] * offset)))
    return line


def ai_paths_json(data: dict) -> Dict[str, Any]:
    """The paths as the track viewer draws them ("ai_paths.json"): `roads` (every road path: `name`, `type` its
    difficulty, `points`, the drivable area's `edges`, the racing line `aim` [x, y, z] export axes, z up, and the
    wanted `speeds` of the points, m/s) and `helicopter` (`name`, `points`)"""
    rounded = lambda p: [round(float(v), 2) for v in p]
    roads = [
        {
            'name': path['name'],
            'type': path['path_type'],
            'points': [rounded(_export(p)) for p in path['points']],
            'edges': [[rounded(p) for p in line] for line in path_point_edges(path['points'])],
            'aim': [rounded(p) for p in racing_line(path['points'])],
            'speeds': [round(float(p['target_speed']), 1) for p in path['points']],
        }
        for path in data['road_paths']['paths']
    ]
    helicopter = [
        {'name': path['name'], 'points': [rounded(_export(p)) for p in path['points']]}
        for path in data['helicopter_paths']['paths']
    ]
    return {'roads': roads, 'helicopter': helicopter}
