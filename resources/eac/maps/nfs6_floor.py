"""The floor of an NFS Hot Pursuit 2 PC compartment (the "mesh.sim" of its "compNN.viv"), following the moves of the
compartment's drawn vertices ("compNN.o", `EaglModel`): the track viewer's terrain edits and the model editor's
vertex edits of a compartment. NFSHP2.exe; the decompiled functions in nfs-web decomp/nfs6/port-work/track-editor/
(`d_track_funcs.c`), the rules below checked on every compartment of the game (113 files, `probe_floor*.py`).

The file (world coordinates: z negated against the AI paths and the models):
- a 32-bit quad count, 4 zero bytes, then a 64-byte record per quad (0x43b970): four corners x, y, z (floats), four
  light bytes (TrackPos_LightLevel 0x43b600), a normal of three 16-bit values (x 2 / 65536 at 0x43b9b0: the unit
  normal x 32767, truncated; the files: the diagonals' cross product (c2 - c0) x (c3 - c1), negated, in single
  precision: 96 % of their normals exactly, 99 % within 1 / 32767; most quads are triangles, their last corner
  repeated; the others are small triangles whose normals their corners, stored to 1 cm, do not give), 2 bytes, four
  edge flags (a set flag: the edge is a border the car is kept off, 0x43bb10);
- a grid over x / z (0x43ba80): its origin (the least x and z of the corners), its cell size (32, 32), its cell counts
  (round(extent / 32) + 1 each; cell (i, j) is centred on origin + 32 (i, j): the lookup rounds), then a cell record
  each (row by row: 16-bit count, 16-bit count of the quads with a border, 32-bit run time slot 0), then the cells'
  quad numbers (16-bit). A cell lists every quad whose x / z box meets it, in quad order with each quad with a border
  swapped in after the earlier ones (an unstable partition: they come first, 0x43bb10 tests those only). Made again
  from the quads, every file of the game is the same bytes.

A drawn vertex the floor follows: every floor corner at its place (within `FLOOR_CORNER_REACH` on every axis, 2470 of
the 2472 corners of Parkland comp01 lie on a drawn vertex) takes its new place, the normals of the quads moved are made
again, then the grid. The light bytes and the edge flags stay."""

import struct
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

# a floor corner this close (m, on every axis) to a moved drawn vertex is at it
FLOOR_CORNER_REACH = 1e-3
# the cell size of the grid of every file
MESH_SIM_GRID_CELL = 32.0

_RECORD = 64
_NORMAL_OFFSET = 52
_FLAGS_OFFSET = 60

Point = Sequence[float]


def viv_mesh_sim(viv_data) -> Tuple[Optional[int], Optional[bytes]]:
    """(index in its children, bytes) of the "mesh.sim" item of a compartment's "compNN.viv" (its floor), (None, None)
    without one or one not read as bytes"""
    for k, child in enumerate(viv_data.get('children', [])):
        if (child.get('alias') or '').lower() == 'mesh.sim':
            raw = child['item']['data']
            return (k, bytes(raw)) if isinstance(raw, (bytes, bytearray)) else (None, None)
    return None, None


def mesh_sim_corners(raw: bytes, count: int) -> np.ndarray:
    """The corners (count, 4, 3) of the first `count` quads of a "mesh.sim" (float32, the file's coordinates; a view
    of `raw`)"""
    records = np.frombuffer(raw, dtype='<f4', count=count * 16, offset=8).reshape(count, _RECORD // 4)
    return records[:, :12].reshape(count, 4, 3)


def mesh_sim_moved(raw: bytes, moves: List[Tuple[Point, Point]]) -> bytes:
    """The floor `raw` with its corners at the moved points (old, new: the file's coordinates) moved along, the normals
    of the changed quads and the grid made again; `raw` itself when no corner is at a moved point (or a file without
    a grid: its records only). Every move's corners are those at its old point in `raw` (two points changing places
    keep their corners apart)"""
    count = int.from_bytes(raw[:4], 'little')
    end = 8 + count * _RECORD
    if count == 0 or len(raw) < end or not moves:
        return raw
    before = mesh_sim_corners(raw, count)
    corners = before.copy()
    changed = np.zeros(count, dtype=bool)
    for old, new in moves:
        old32 = np.array(old, dtype=np.float32)
        at = np.all(np.abs(before - old32) <= FLOOR_CORNER_REACH, axis=2)
        if at.any():
            corners[at] = np.array(new, dtype=np.float32)
            changed |= at.any(axis=1)
    if not changed.any():
        return raw
    out = bytearray(raw[:end])
    for q in np.flatnonzero(changed):
        o = 8 + int(q) * _RECORD
        out[o : o + 48] = corners[q].astype('<f4').tobytes()
        out[o + _NORMAL_OFFSET : o + _NORMAL_OFFSET + 6] = struct.pack('<3h', *mesh_sim_normal(corners[q]))
    if len(raw) == end:
        return bytes(out)
    boundary = [any(out[8 + q * _RECORD + _FLAGS_OFFSET : 8 + (q + 1) * _RECORD]) for q in range(count)]
    return bytes(out) + mesh_sim_grid(corners, boundary)


def mesh_sim_normal(corners) -> Tuple[int, int, int]:
    """The stored normal of a floor quad (four corners, the file's coordinates)"""
    return tuple(int(v) for v in mesh_sim_normals(np.asarray(corners, dtype=np.float32)[None])[0])


def mesh_sim_normals(corners) -> np.ndarray:
    """The stored normals of floor quads (n, 4, 3): (n, 3) integers, 0 for a quad without an area"""
    c = np.asarray(corners, dtype=np.float32)
    n = -np.cross(c[:, 2] - c[:, 0], c[:, 3] - c[:, 1]).astype(np.float32)
    length = np.sqrt((n * n).sum(axis=1, dtype=np.float32)).astype(np.float32)[:, None]
    unit = np.divide(n, length, out=np.zeros_like(n), where=length != 0).astype(np.float32)
    return np.trunc(unit * np.float32(32767)).astype(int)


def mesh_sim_grid(corners, boundary: List[bool]) -> bytes:
    """The grid of a floor (its quads' corners (n, 4, 3) float32, the file's coordinates; `boundary`: whether each
    quad has a border edge), as the game's files have it"""
    corners = np.asarray(corners, dtype=np.float32)
    count = len(corners)
    xmin, xmax = corners[:, :, 0].min(axis=1), corners[:, :, 0].max(axis=1)
    zmin, zmax = corners[:, :, 2].min(axis=1), corners[:, :, 2].max(axis=1)
    ox, oz = xmin.min(), zmin.min()
    cell = np.float32(MESH_SIM_GRID_CELL)
    nx = int(round(float(xmax.max() - ox) / MESH_SIM_GRID_CELL)) + 1
    nz = int(round(float(zmax.max() - oz) / MESH_SIM_GRID_CELL)) + 1
    half = lambda k: np.float32((k - 0.5) * MESH_SIM_GRID_CELL)
    lists: List[List[int]] = [[] for _ in range(nx * nz)]
    firsts = [0] * (nx * nz)
    for q in range(count):
        # the cells its box may meet, then the game's test of each
        i0 = max(0, int((xmin[q] - ox) // cell) - 1)
        i1 = min(nx - 1, int((xmax[q] - ox) // cell) + 1)
        j0 = max(0, int((zmin[q] - oz) // cell) - 1)
        j1 = min(nz - 1, int((zmax[q] - oz) // cell) + 1)
        for j in range(j0, j1 + 1):
            if not (zmax[q] >= oz + half(j) and zmin[q] <= oz + half(j + 1)):
                continue
            for i in range(i0, i1 + 1):
                if xmax[q] >= ox + half(i) and xmin[q] <= ox + half(i + 1):
                    k = j * nx + i
                    cell_list = lists[k]
                    cell_list.append(q)
                    if boundary[q]:
                        first = firsts[k]
                        cell_list[first], cell_list[-1] = cell_list[-1], cell_list[first]
                        firsts[k] = first + 1
    out = bytearray(struct.pack('<4f2i', ox, oz, cell, cell, nx, nz))
    for k, cell_list in enumerate(lists):
        out += struct.pack('<HHI', len(cell_list), firsts[k], 0)
    for cell_list in lists:
        out += struct.pack(f'<{len(cell_list)}H', *cell_list)
    return bytes(out)


def floor_file_point(export_position: Point) -> Tuple[float, float, float]:
    """A point of a compartment model's export space (`eagl_to_export`: x, -z, y of the AI paths) in the floor file's
    coordinates (x, y, -z of the AI paths)"""
    return float(export_position[0]), float(export_position[2]), float(export_position[1])


def compartment_viv(compartment_path: str) -> Optional[str]:
    """The "compNN.viv" next to the compartment model "compNN.o" (None: none)"""
    import os

    from library.utils.file_utils import find_file_case_insensitive

    stem = os.path.splitext(os.path.basename(compartment_path))[0]
    return find_file_case_insensitive(os.path.join(os.path.dirname(compartment_path) or '.', stem + '.viv'))


def is_compartment_model(path: str) -> bool:
    """Whether a file is a compartment model of a track location ("compNN.o" with its "compNN.viv")"""
    import os
    import re

    return bool(re.fullmatch(r'comp\d+\.o', os.path.basename(path), re.IGNORECASE)) and bool(compartment_viv(path))


def compartment_floor_values(compartment_id: str, moves: List[Tuple[Point, Point]]) -> Dict[Any, Any]:
    """New values of the floor of the compartment model `compartment_id` for its drawn vertices moved (old, new:
    export positions): the "mesh.sim" item of its "compNN.viv" (a `ResourcePath`: an edit opens the file in its own tab),
    the bytes changed (`BytesAt`) or, when the grid's size changed, the whole item"""
    from library import require_resource
    from library.lazy import load_all
    from library.spatial_edit import ResourcePath
    from library.utils.id import id_to_path, path_to_name

    viv = compartment_viv(id_to_path(compartment_id))
    if not viv or not moves:
        return {}
    viv_id = path_to_name(viv)
    (_, _, data), _ = require_resource(viv_id)
    load_all(data)
    k, raw = viv_mesh_sim(data)
    if raw is None:
        return {}
    new = mesh_sim_moved(raw, [(floor_file_point(old), floor_file_point(new)) for old, new in moves])
    if new == raw:
        return {}
    path = ResourcePath(viv_id, f'children/{k}/item/data')
    if len(new) != len(raw):
        return {path: new}
    return {path: _changed_runs(raw, new)}


def compartment_floor_follows(compartment_id: str, vertex: str, old: Point, new: Point) -> Dict[Any, Any]:
    """The values of the floor of the compartment model `compartment_id` for its drawn vertex `vertex` moved (old, new:
    export positions): in a change of several moves (`after_batch`) made once after them (`compartment_floor_values`
    of every vertex moved, from where it was before the change; the floor matched as it was, the grid made once),
    else at once"""
    from library.spatial_edit import after_batch

    def values(items: List[Tuple[str, Point, Point]]) -> Dict[Any, Any]:
        moves: Dict[str, Tuple[Point, Point]] = {}
        for moved, before, after in items:
            moves[moved] = (moves[moved][0] if moved in moves else before, after)
        return compartment_floor_values(compartment_id, list(moves.values()))

    if after_batch(('compartment floor', compartment_id), (vertex, old, new), values):
        return {}
    return values([(vertex, old, new)])


def _changed_runs(old: bytes, new: bytes, gap: int = 16) -> List[Any]:
    """The runs of bytes `new` changes in `old` (same length) as `BytesAt` values, runs closer than `gap` joined"""
    from library.spatial_edit import BytesAt

    a = np.frombuffer(old, dtype=np.uint8)
    b = np.frombuffer(new, dtype=np.uint8)
    diff = np.flatnonzero(a != b)
    runs = []
    start = prev = int(diff[0])
    for i in diff[1:]:
        i = int(i)
        if i - prev > gap:
            runs.append((start, prev + 1))
            start = i
        prev = i
    runs.append((start, prev + 1))
    return [BytesAt(s, new[s:e]) for s, e in runs]
