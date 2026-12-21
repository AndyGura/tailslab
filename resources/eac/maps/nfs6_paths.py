"""The paths of an NFS Hot Pursuit 2 PC level's "aipaths.dat" (`Nfs6AiPaths`) edited point by point in the track
viewer: the road paths (the AI's roads, the race route's too) and the police helicopter's flight paths. NFSHP2.exe
joins the paths whose ends lie within 1 m of each other on every axis (0x4ba7b0): a moved end takes the ends joined
to it along. A path point's frame (0x4bf880): its direction to the next point (the last point's from the one before,
0x4bf680) made level, the widths and the third distance across it along (dir z, 0, -dir x)."""

import math
from typing import Any, Dict, List, Optional

from library.spatial_edit import SpatialEditKind, SpatialHandle, float32
from resources.eac.maps.nfs6_race import NODE_TOLERANCE, _xyz

NFS6_AI_PATH_SPATIAL_EDIT_KIND: SpatialEditKind = {
    'kind': 'path_point',
    'title': 'AI paths',
    'description': "Move the points of the road paths (aipaths.dat): the roads the AI drives, the race route's "
    "paths too. A path's end takes the ends of the paths joined there along (within 1 m, as NFSHP2.exe joins them). "
    'The race route and its distances follow the paths; the start / finish line, the grid (level.dat) and the '
    "compartment chain (drvpath.ini) stay as they are (the Route mode makes them again). The selected point's "
    "widths, third distance and speed, and its path's name and difficulty, are in its fields",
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

# the graph of aipaths.dat each kind edits
PATH_KIND_GRAPHS = {'path_point': 'road_paths', 'flight_point': 'helicopter_paths'}


def _export(point: dict) -> List[float]:
    """A path point's position in the viewer's export space (x, z, y of the file's)"""
    x, y, z = _xyz(point)
    return [x, z, y]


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
    new = (float32(position[0]), float32(position[2]), float32(position[1]))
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


def path_point_edges(points: List[dict]) -> List[List[List[float]]]:
    """The edges of a path's drivable area: per point its left and right width across the path (0x4bf880), [left,
    right] lines of export space points"""
    left, right = [], []
    for j, point in enumerate(points):
        x, y, z = _xyz(point)
        if len(points) < 2:
            dx, dz = 0.0, 0.0
        elif j < len(points) - 1:
            nx, _, nz = _xyz(points[j + 1])
            dx, dz = nx - x, nz - z
        else:
            px, _, pz = _xyz(points[j - 1])
            dx, dz = x - px, z - pz
        length = math.hypot(dx, dz)
        across = (dz / length, -dx / length) if length else (0.0, 0.0)
        for line, width in ((left, point['left_width']), (right, point['right_width'])):
            line.append([x + across[0] * width, z + across[1] * width, y])
    return [left, right]


def ai_paths_json(data: dict) -> Dict[str, Any]:
    """The paths as the track viewer draws them ("ai_paths.json"): `roads` (every road path: `name`, `type` its
    difficulty, `points` and the drivable area's `edges` [x, y, z] export axes, z up) and `helicopter` (`name`,
    `points`)"""
    rounded = lambda p: [round(float(v), 2) for v in p]
    roads = [
        {
            'name': path['name'],
            'type': path['path_type'],
            'points': [rounded(_export(p)) for p in path['points']],
            'edges': [[rounded(p) for p in line] for line in path_point_edges(path['points'])],
        }
        for path in data['road_paths']['paths']
    ]
    helicopter = [
        {'name': path['name'], 'points': [rounded(_export(p)) for p in path['points']]}
        for path in data['helicopter_paths']['paths']
    ]
    return {'roads': roads, 'helicopter': helicopter}
