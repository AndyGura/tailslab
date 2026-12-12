"""The game data of an NFS5 track CRP the edits may leave out of date (`library/edit_warnings`)"""

import math
import os
from typing import Any, Dict, List, Optional

from library.edit_warnings import checker

# a wall edge end this close (m) to a collision vertex lies on it (every end of the game's files: on the vertex)
_REACH = 0.01


@checker('CrpGeometry')
def nfs5_track(resource_id: str, block, data: dict) -> Optional[List[Dict[str, Any]]]:
    """- the wall edges of `<track>.edg` whose ends lie on no vertex of the collision's level of detail (Porsche.exe
      keeps the walls of the file where they are: the faces they came from moved);
    - `<track>.jnc` (`NFS5_TRACK_JUNCTIONS`, as in its tab) read by the game only when it has a record per junction the
      road spline makes (0x481080): a road edit changing the junctions makes the game take its default weights"""
    from serializers.geometries import _is_nfs5_track

    if not _is_nfs5_track(resource_id):
        return None
    return _wall_edge_warnings(resource_id, block, data) + _junction_warnings(resource_id, data)


def _wall_edge_warnings(resource_id: str, block, data: dict) -> List[Dict[str, Any]]:
    from library import require_resource
    from library.utils.id import path_to_name
    from serializers.geometries import NFS5_TRACK_WALL_EDGES

    path = NFS5_TRACK_WALL_EDGES.path(resource_id)
    if not path:
        return []
    (_, _, edges), _ = require_resource(path_to_name(path))
    # the collision's vertices: the `vt` parts of the first level of detail, first frame, as stored
    cells: Dict[tuple, List[tuple]] = {}
    for i, j, lod, frame, _ in block._layout(data).vertex_parts:
        if lod != 0 or frame != 0:
            continue
        for v in data['articles'][i]['parts'][j]['data']['data']:
            p = v['position']
            point = (p['x'], p['y'], p['z'])
            cells.setdefault(tuple(math.floor(c) for c in point), []).append(point)

    def on_vertex(point) -> bool:
        cx, cy, cz = (math.floor(c) for c in point)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for q in cells.get((cx + dx, cy + dy, cz + dz), ()):
                        if max(abs(q[k] - point[k]) for k in range(3)) <= _REACH:
                            return True
        return False

    off = sum(
        1
        for edge in edges['edges']
        for end in ('p0', 'p1')
        if not on_vertex((edge[end]['x'], edge[end]['y'], edge[end]['z']))
    )
    if not off:
        return []
    return [
        {
            'title': 'Wall edges off the terrain',
            'detail': f'{off} {"end" if off == 1 else "ends"} of the wall edges of {os.path.basename(path)} '
            f'{"lies" if off == 1 else "lie"} on no vertex of the collision (the first level of detail): the game keeps '
            'walls where the faces they came from were',
            'file': path,
        }
    ]


def _junction_warnings(resource_id: str, data: dict) -> List[Dict[str, Any]]:
    from library import require_resource
    from library.utils.id import path_to_name
    from serializers.geometries import NFS5_TRACK_JUNCTIONS
    from serializers.misc.nfs5_road_network import nfs5_spline_junctions, nfs5_spline_sections
    from serializers.misc.nfs5_track_chunks import nfs5_track_spline

    path = NFS5_TRACK_JUNCTIONS.path(resource_id)
    if not path:
        return []
    _, slices, lengths = nfs5_track_spline(data)
    if not slices:
        return []
    positions = [s['position'] for s in slices]
    junctions = len(nfs5_spline_junctions(positions, nfs5_spline_sections(positions, lengths)))
    (_, _, weights), _ = require_resource(path_to_name(path))
    # a file of no whole number of records isn't read as junction weights: the game's count of it (size / 36)
    records = len(weights['junctions']) if isinstance(weights, dict) and 'junctions' in weights else None
    if records is None:
        records = os.path.getsize(path) // 36
    if junctions == records:
        return []
    return [
        {
            'title': 'Junction weights ignored',
            'detail': f'The road spline makes {junctions} junctions, {os.path.basename(path)} has {records} records: '
            'the game reads it only when they are as many, else every branch of a junction is as likely',
            'file': path,
        }
    ]
