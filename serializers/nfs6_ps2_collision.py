"""NFS Hot Pursuit 2 (PS2) track collision for other physics engines: the polygons of the track's topology (chunks
0x34130..0x34133, `Nfs6Ps2TopologyTreePolygon`), the ground, walls and ceilings SLUS_203.62 tests the car hulls against
(V-Clip wafers, TrackPolygonCollisionBody) and finds the wheels' ground and terrain types on
(TopologyCoordinate::GetElevation 0x152070), written next to the track's sections: each polygon goes with the
section whose drawn geometry lies there (`assign_polygons_to_chunks`), so it streams with the terrain drawn over it; a
wall, standing over every height, with the terrain drawn at its foot.

File (`sections/<name>.collision.json`, or `collision.json` with every polygon), format_version 1:
- `vertices`: x, y, z of every corner (game axes, Z up, metres, world coordinates: not around the section's position),
  shared corners once;
- `polygons`: 4 vertex indexes per polygon in the game's order v0 v1 v2 v3 (a triangle repeats v2 as v3, as the game
  stores it); the plane's normal is normalize((v1 - v0) x (v2 - v0)) (TrackPolygon::TrackPolygon 0x1514a8): up for the
  ground;
- `terrain`: the terrain type per polygon (index of the executable's terrain table 0x318c00, `NFS6_PS2_TERRAIN_TYPES`:
  grip, road noise);
- `flags`: the polygon's flags byte (1 never kept as the last ground polygon, 2 wall, 4 heights times 4 (applied to
  the vertices already), 8 ceiling, 0x10 quad).
The track's polygons that are exact copies of an earlier one (the same terrain, flags and corners: a few hundred per
track) are written once.
"""

import json
from typing import List, Optional, Tuple

import numpy as np

from library.utils import path_join
from resources.blackbox.chunks import find_chunks
from resources.blackbox.maps.nfs6_ps2 import NFS6_PS2_TERRAIN_TYPES

FORMAT_VERSION = 1
TERRAIN_NUMBERS = {name: number for number, name in NFS6_PS2_TERRAIN_TYPES}
FLAG_BITS = {'not_last_ground': 1, 'wall': 2, 'heights_x4': 4, 'ceiling': 8, 'quad': 0x10}

# the drawn triangles are searched in square cells of this size (m)
CELL = 8.0
# a polygon goes with the drawn triangle over or under its centre nearest in height, up to this far (m); further, or
# with none there: the chunk with the nearest drawn triangle (centre to centre). A wall has no height of its own (the
# side walls stand from -508 to 508 m): a drawn triangle between its lowest and highest corner is at its height
HEIGHT_TOLERANCE = 6.0
NEAREST_REACH_CELLS = (3, 12, 48)


def nfs6_ps2_topology_polygons(chunks: list) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Corners (n, 4, 3: game axes, metres; heights times 4 applied), terrain types (n) and flags (n) of the topology
    polygons of a track bundle's chunks (0x34132), exact copies of an earlier polygon left out"""
    polygons = next((x['polygons'] for x in find_chunks(chunks, 0x00034132) if 'polygons' in x), [])
    corners, terrains, flags, seen = [], [], [], set()
    for polygon in polygons:
        terrain = polygon['terrain']
        terrain = TERRAIN_NUMBERS[terrain] if isinstance(terrain, str) else int(terrain)
        bits = polygon['flags']
        flag = sum(bit for name, bit in FLAG_BITS.items() if bits.get(name)) if isinstance(bits, dict) else int(bits)
        scale = 4 if flag & 4 else 1
        points = tuple(
            (polygon['x'][i], polygon['y'][i], (polygon['z_base'] + polygon['z'][i]) * scale) for i in range(4)
        )
        key = (terrain, flag, points)
        if key in seen:
            continue
        seen.add(key)
        corners.append(points)
        terrains.append(terrain)
        flags.append(flag)
    return (
        np.array(corners, dtype=np.float64).reshape(-1, 4, 3),
        np.array(terrains, dtype=np.int64),
        np.array(flags, dtype=np.int64),
    )


def polygon_centres(corners: np.ndarray, flags: np.ndarray) -> np.ndarray:
    """Centre of every polygon: the mean of its 3 or 4 corners"""
    quads = (flags & 0x10) != 0
    return np.where(quads[:, None], corners.mean(axis=1), corners[:, :3].mean(axis=1))


def polygon_height_ranges(corners: np.ndarray, flags: np.ndarray) -> np.ndarray:
    """Lowest and highest z (n, 2) a drawn triangle is at the polygon's height in: of a wall its corners', of the
    others their centre's"""
    centre_z = polygon_centres(corners, flags)[:, 2]
    walls = (flags & FLAG_BITS['wall']) != 0
    z = corners[:, :, 2]
    return np.stack([np.where(walls, z.min(axis=1), centre_z), np.where(walls, z.max(axis=1), centre_z)], axis=1)


def _height_distance(z: np.ndarray, ranges: np.ndarray) -> np.ndarray:
    """How far the heights `z` are from the ranges (lowest, highest)"""
    return np.maximum(0, np.maximum(ranges[..., 0] - z, z - ranges[..., 1]))


class _TriangleCells:
    """Drawn triangles (m, 3, 3) of the chunks in square cells of the ground plane"""

    OFFSET = 1 << 15

    def __init__(self, triangles: np.ndarray, chunk_ids: np.ndarray):
        self.triangles = triangles
        self.chunk_ids = chunk_ids
        self.centres = triangles.mean(axis=1)
        lo = np.floor(triangles[:, :, :2].min(axis=1) / CELL).astype(np.int64)
        hi = np.floor(triangles[:, :, :2].max(axis=1) / CELL).astype(np.int64)
        nx, ny = hi[:, 0] - lo[:, 0] + 1, hi[:, 1] - lo[:, 1] + 1
        count = nx * ny
        tri = np.repeat(np.arange(len(triangles)), count)
        offset = np.arange(count.sum()) - np.repeat(np.cumsum(count) - count, count)
        cx = lo[tri, 0] + offset % nx[tri]
        cy = lo[tri, 1] + offset // nx[tri]
        keys = self.key(cx, cy)
        order = np.argsort(keys, kind='stable')
        self.keys = keys[order]
        self.cell_triangles = tri[order]

    def key(self, cx, cy):
        return (np.asarray(cx) + self.OFFSET) * (2 * self.OFFSET) + (np.asarray(cy) + self.OFFSET)

    def in_cells(self, keys: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """(index of the key, triangle) for every triangle in the cells of `keys`"""
        start = np.searchsorted(self.keys, keys, 'left')
        end = np.searchsorted(self.keys, keys, 'right')
        count = end - start
        which = np.repeat(np.arange(len(keys)), count)
        positions = np.arange(count.sum()) - np.repeat(np.cumsum(count) - count, count) + np.repeat(start, count)
        return which, self.cell_triangles[positions]


def assign_polygons_to_chunks(
    centres: np.ndarray,
    chunk_triangles: List[np.ndarray],
    stats: Optional[dict] = None,
    height_ranges: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Chunk of every polygon (its centre in `centres`): the chunk of the drawn triangle over or under it nearest in
    height (within HEIGHT_TOLERANCE), else of the drawn triangle nearest to it; -1 when no chunk has any. Heights are
    measured from the polygon's `height_ranges` (`polygon_height_ranges`; default: its centre's height). `stats` gets
    `over` (polygons placed by a triangle over or under them) and `nearest` (by the nearest triangle)"""
    result = np.full(len(centres), -1, dtype=np.int64)
    if height_ranges is None:
        height_ranges = np.repeat(centres[:, 2:3], 2, axis=1)
    sizes = [len(x) for x in chunk_triangles]
    if not len(centres) or not sum(sizes):
        return result
    triangles = np.concatenate([x for x in chunk_triangles if len(x)]).astype(np.float64)
    chunk_ids = np.repeat(np.arange(len(chunk_triangles)), sizes)
    cells = _TriangleCells(triangles, chunk_ids)
    qcell = np.floor(centres[:, :2] / CELL).astype(np.int64)
    best = np.full(len(centres), np.inf)
    batch = 2048
    for first in range(0, len(centres), batch):
        q = np.arange(first, min(first + batch, len(centres)))
        which, tri = cells.in_cells(cells.key(qcell[q, 0], qcell[q, 1]))
        if not len(tri):
            continue
        t = triangles[tri]
        p = centres[q[which]]
        a, b, c = t[:, 0], t[:, 1], t[:, 2]
        v0, v1, v2 = (b - a)[:, :2], (c - a)[:, :2], p[:, :2] - a[:, :2]
        den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
        ok = np.abs(den) > 1e-9
        den = np.where(ok, den, 1.0)
        u = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / den
        v = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / den
        inside = ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
        dz = _height_distance(a[:, 2] + u * (b - a)[:, 2] + v * (c - a)[:, 2], height_ranges[q[which]])
        if not inside.any():
            continue
        # per polygon the triangle nearest in height (the first one of the chunks' order among equals)
        qq, dd, cc = q[which[inside]], dz[inside], chunk_ids[tri[inside]]
        order = np.lexsort((cc, dd, qq))
        qq, dd, cc = qq[order], dd[order], cc[order]
        first_of = np.r_[True, qq[1:] != qq[:-1]]
        best[qq[first_of]] = dd[first_of]
        result[qq[first_of]] = cc[first_of]
    result[best > HEIGHT_TOLERANCE] = -1
    if stats is not None:
        stats['over'] = int((result >= 0).sum())
        stats['nearest'] = int((result < 0).sum())

    # the rest: the drawn triangle nearest to the centre (centre to centre), searched in growing squares of cells
    def distances(triangle_centres: np.ndarray, qi: int) -> np.ndarray:
        return np.hypot(
            np.linalg.norm(triangle_centres[:, :2] - centres[qi, :2], axis=1),
            _height_distance(triangle_centres[:, 2], height_ranges[qi]),
        )

    for reach in NEAREST_REACH_CELLS:
        left = np.nonzero(result < 0)[0]
        if not len(left):
            break
        steps = np.arange(-reach, reach + 1)
        dx, dy = np.meshgrid(steps, steps)
        for qi in left:
            keys = np.unique(cells.key(qcell[qi, 0] + dx.ravel(), qcell[qi, 1] + dy.ravel()))
            _, tri = cells.in_cells(keys)
            if len(tri):
                result[qi] = chunk_ids[tri[np.argmin(distances(cells.centres[tri], qi))]]
    for qi in np.nonzero(result < 0)[0]:
        result[qi] = chunk_ids[np.argmin(distances(cells.centres, qi))]
    return result


def collision_json(corners: np.ndarray, terrains: np.ndarray, flags: np.ndarray) -> dict:
    """The collision file of these polygons (format in the module's description)"""
    vertices, indexes, polygons = [], {}, []
    for polygon in corners:
        for point in polygon:
            key = tuple(float(x) for x in point)
            if key not in indexes:
                indexes[key] = len(vertices)
                vertices.append(key)
            polygons.append(indexes[key])
    return {
        'format_version': FORMAT_VERSION,
        'vertices': [x for point in vertices for x in point],
        'polygons': polygons,
        'terrain': [int(x) for x in terrains],
        'flags': [int(x) for x in flags],
    }


def write_nfs6_ps2_collision(
    chunks: list, path: str, chunk_triangles: Optional[List[np.ndarray]], chunk_files: Optional[List[str]] = None
) -> List[str]:
    """The track's collision files in `path`: with `chunk_triangles` (the drawn triangles (m, 3, 3) of every section,
    world coordinates) one per section, its file `chunk_files` (every section gets one, maybe empty), else
    "collision.json" with every polygon"""
    import os

    corners, terrains, flags = nfs6_ps2_topology_polygons(chunks)
    if not len(corners):
        return []
    written = []

    def write(name: str, selected: np.ndarray):
        file_path = path_join(path, name)
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, 'w') as f:
            json.dump(collision_json(corners[selected], terrains[selected], flags[selected]), f, separators=(',', ':'))
        written.append(file_path)

    if chunk_triangles is None:
        write('collision.json', np.arange(len(corners)))
        return written
    owners = assign_polygons_to_chunks(
        polygon_centres(corners, flags), chunk_triangles, height_ranges=polygon_height_ranges(corners, flags)
    )
    for i, name in enumerate(chunk_files):
        write(name, np.nonzero(owners == i)[0])
    return written
