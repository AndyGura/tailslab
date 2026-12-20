"""The import of an NFS Underground / NFSU2 / NFSMW car GEOMETRY.BIN (`NfsuBinGeometrySerializer.deserialize`) from the
folder of its export (geometry.obj, car.json, assets/), edited. The export as it is now is made again (in a temporary
folder: `fresh`, with what each object of its OBJ is made of, `NfsuExportedObject`) and the folder is compared with
it: only what differs changes, an unchanged folder changes nothing (the file writes back byte for byte), nor does one
a 3D editor read and wrote again unchanged (checked with Blender's OBJ import and export): positions and texture
coordinates within 1e-5 (Blender writes 6 decimals), colours to 1 / 255, normals within 1 degree (Blender keeps them
as custom normals, moving them by up to 0.25 degrees) count as unchanged, and the faces a 3D editor drops on import
are no edit (`editor_faces`: Blender drops a face on the vertex set of an earlier face of its object, the back of a
double-sided face, and cannot keep the normals of its vertices, of a flat face (corners at one place or on a line:
NFSMW's slivers), nor of the vertices a back face on other vertices shares with its front: NFSMW's folds; checked on
every NFSU2 and NFSMW car and shared part file).

`geometry.obj`: an object is found by its exported name, `<mesh>__<texture>[__<light material>[__<envmap mode>]]` (a 3D
editor's `.001` after it aside, several objects of one name merged; the objects of a mesh a file holds twice, NFSMW
COPSUVL's and RX8SPEEDT's KIT00_DRIVER_A, are one name each copy: they go to the copies in order); an object of
another name by its mesh (the longest mesh name before `__`), its faces drawn with the texture, light material and
environment map mode its name gives. A mesh without objects in the OBJ is kept as it is.
- A mesh whose objects keep their faces (the vertices of each object and the faces on them as the export wrote them,
  but those a 3D editor drops; every face on its object's texture, one texture coordinate and colour per vertex)
  changes in place: the positions, texture coordinates (OBJ's V is up), normals (the mean of a vertex's corners', not
  on the vertices whose normals a 3D editor cannot keep) and colours (the RGB of the `v` colours, the alpha kept) of
  the records that changed, the bounding boxes of the mesh header and of its materials by as much as their vertices'
  extent (`nfsu_solid_box_values`), NFSU2's and NFSMW's volume and density of the header's box.
- A mesh whose faces changed is made again from its objects (NFSU, NFSU2, NFSMW of one vertex buffer: every car mesh
  of the game; one of several effects changes in place only): a corner at the place and texture coordinates of a
  record of the mesh as it was is that record (its normal kept, its colour's RGB the OBJ's), another one a record of
  its position, texture coordinates, normal (none: the mean of the normals of its object's triangles at its vertex)
  and colour (the alpha and what the OBJ lacks the nearest record's), the faces grouped by material (n-gons as
  fans); the faces of the mesh a 3D editor drops are put back where the face whose vertices they repeat is. A face's
  material is the one of the nearest face of its object as exported; a face whose `usemtl` names another texture, or
  of an object of a new name, takes the mesh's material of that texture, light material and flags, else a new one
  copying its object's material (the texture and light material added to the mesh's lists; NFSMW: the texture slots
  showing the diffuse texture show the new one, its name chunk the copied material's). The bounding boxes (the
  vertices' extent + 0.01), counts, NFSU2's and NFSMW's volume and density, the seam smoothing records 0x00134019
  (each record kept for the new record equal to its vertex, else for one of new values at its place, never for a
  vertex keeping its own records, `_seam_records`), the 0x11 fillers and the padding chunk after the mesh (the next
  one 0x80-aligned, `_pad_after`) follow. NFSMW (`_store_nfsmw`): each material a run of its own records in the
  vertex buffer, its faces indexing the buffer, its first index, a name chunk per material, the mesh info's counts and
  flags (the OR of the materials').
`car.json` `markers`: a marker's `matrix` (the markers in the export's order). `assets/`: an image differing from the
export made now goes into the texture of the packs it was made of (`pack_texture`: the car's TEXTURES.BIN, the shared
one, GLOBALB..., a change of that file in its own tab); the car skin, which the game composites, is not imported."""

import json
import math
import os
import re
import struct
from collections import Counter, defaultdict
from copy import deepcopy
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from library.exceptions import SerializationException
from library.spatial_edit import data_at_path, float32
from resources.blackbox.chunks import ZeroChunk, find_chunk, find_chunk_index
from serializers.base import export_folder
from serializers.common.three_d.obj_reader import ObjMesh, read_obj

# what a 3D editor's rounding may change (module docstring)
POSITION_TOLERANCE = 1e-5
UV_TOLERANCE = 1e-5
NORMAL_ANGLE = math.radians(1)
# a triangle with corners on a line (twice its area below this share of its longest side squared): flat to a 3D editor
FLAT_FACE = 1e-6

# the faces of a mesh index its vertices with 16 bits
MAX_RECORDS = 0x10000
# the margin of the stored bounding boxes around their vertices
BOX_MARGIN = 0.01
# the material flags of the environment map modes of the objects' names (`nfsu_envmap_mode`)
_ENVMAP_FLAGS = {'both': 0x180, 'none': 0x80, 'only': 0x100}
# an NFSMW material's texture slots besides the diffuse one (`NfsmwMeshMaterial`)
_NFSMW_TEXTURE_SLOTS = (
    'normal_texture_index',
    'height_texture_index',
    'specular_texture_index',
    'opacity_texture_index',
)


def _close(a, b, tolerance: float) -> bool:
    return all(abs(x - y) <= tolerance for x, y in zip(a, b))


def _point(values) -> Dict[str, float]:
    return {'x': float32(values[0]), 'y': float32(values[1]), 'z': float32(values[2])}


def _xyz(point: dict) -> Tuple[float, float, float]:
    return point['x'], point['y'], point['z']


def _material_box(material: dict, records: List[dict]):
    """A material's bounding box: the extent of its records + `BOX_MARGIN`"""
    positions = np.array([_xyz(r['position']) for r in records], dtype=np.float64).reshape(-1, 3)
    material['bounding_box_min'] = _point(positions.min(axis=0) - BOX_MARGIN)
    material['bounding_box_max'] = _point(positions.max(axis=0) + BOX_MARGIN)


def _unit(vector) -> Optional[Tuple[float, float, float]]:
    length = math.sqrt(sum(c * c for c in vector))
    return tuple(c / length for c in vector) if length > 1e-12 else None


def _same_direction(a, b) -> bool:
    """Whether two normals point the same way, within `NORMAL_ANGLE`"""
    a, b = _unit(a), _unit(b)
    if a is None or b is None:
        return a is b
    return math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b))))) <= NORMAL_ANGLE


def _flat(places: List[tuple]) -> bool:
    """Whether a triangle's corners lie on a line (`FLAT_FACE`)"""
    a, b, c = places[:3]
    u = [y - x for x, y in zip(a, b)]
    v = [y - x for x, y in zip(a, c)]
    w = [y - x for x, y in zip(b, c)]
    cross = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    longest = max(sum(x * x for x in edge) for edge in (u, v, w))
    return math.sqrt(sum(x * x for x in cross)) <= FLAT_FACE * longest


def editor_faces(faces: List[tuple], positions) -> Tuple[List[tuple], set]:
    """The faces (vertex indexes) a 3D editor keeps of these, in order (Blender's OBJ import drops a face on the vertex
    set of an earlier one: the back of a double-sided face) and the vertices whose normals it cannot keep (of the faces
    it drops, of the flat faces: two corners at one place or all on a line, `FLAT_FACE`; those a face on the corner
    places of an earlier one shares with it: a back face on vertices of its own but some, folding the surface onto
    itself; it writes them about the faces it keeps)"""
    seen = set()
    at_places = defaultdict(list)
    kept, unkept = [], set()
    for face in faces:
        key = tuple(sorted(face))
        if key in seen:
            unkept.update(face)
            continue
        seen.add(key)
        kept.append(face)
        places = [tuple(positions[i]) for i in face]
        if len(set(places)) < len(face) or _flat(places):
            unkept.update(face)
        for earlier in at_places[tuple(sorted(places))]:
            unkept.update(set(face) & set(earlier))
        at_places[tuple(sorted(places))].append(face)
    return kept, unkept


def mean_normals(mesh: ObjMesh) -> List[Optional[Tuple[float, float, float]]]:
    """The normal of each vertex of an OBJ mesh: the mean of its corners' (a 3D editor writes them per corner; zero ones
    left out), None without one"""
    sums = [None] * len(mesh.positions)
    for face, normals in zip(mesh.faces, mesh.normals):
        if normals is None:
            continue
        for vertex, normal in zip(face, normals):
            unit = _unit(normal)
            if unit is not None:
                sums[vertex] = unit if sums[vertex] is None else tuple(a + b for a, b in zip(sums[vertex], unit))
    return [_unit(x) if x is not None else None for x in sums]


def _rgb(color: int) -> Tuple[int, int, int]:
    """R, G, B of a stored vertex colour (D3DCOLOR 0xAARRGGBB)"""
    return (color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF


def _with_rgb(color: int, rgb) -> int:
    r, g, b = (max(0, min(255, round(c * 255))) for c in rgb)
    return (color & 0xFF000000) | r << 16 | g << 8 | b


def _set_at_path(data, path: str, value):
    parent, key = path.rsplit('/', 1)
    container = data_at_path(data, parent)
    container[int(key) if isinstance(container, list) else key] = value


def _listed(items: List[str], limit: int = 6) -> str:
    return ', '.join(items[:limit]) + ('...' if len(items) > limit else '')


def object_name(name: str) -> str:
    """An OBJ object's name without a 3D editor's `.001` of a repeated name"""
    return re.sub(r'\.\d{3,}$', '', name)


def object_keys(names: List[str], objects: Dict[str, Any]) -> List[str]:
    """The key in `objects` (the export's, `NfsuExportedObject`s) of each OBJ object of these names: its name without a
    3D editor's `.001`; the objects of a name the export wrote for each copy of a mesh the file holds more than once
    (keys "<name>#<n>") go to the copies in order, by the 3D editor's number after the name (none first: Blender's OBJ
    import numbers a repeated name), then as they come in the OBJ (the last copy takes any more)"""
    keys = [object_name(name) for name in names]
    by_name = defaultdict(list)
    for k, key in enumerate(keys):
        by_name[key].append(k)

    def order(k: int) -> tuple:
        # the number after a name repeated by a 3D editor ("<name>.001"), then the place in the OBJ
        base = object_name(names[k])
        return int(names[k][len(base) + 1 :]) if names[k] != base else 0, k

    for key, indexes in by_name.items():
        copies = [key]
        while f'{key}#{len(copies) + 1}' in objects:
            copies.append(f'{key}#{len(copies) + 1}')
        if len(copies) > 1:
            for rank, k in enumerate(sorted(indexes, key=order)):
                keys[k] = copies[min(rank, len(copies) - 1)]
    return keys


def _lay_out(data: dict, block, offset: int) -> int:
    """Sets the 0x11 fillers of a chunk's data written at the file offset `offset` (what matters: the offset mod 0x80)
    and of its sub-chunks to the alignment of their payloads; the offset after the chunk"""
    start = offset
    offset += 8
    if 'elevens' in data:
        data['elevens'] = b'\x11' * (-offset % (getattr(block, 'ALIGNMENT', None) or 0x10))
        offset += len(data['elevens'])
    if 'sub_chunks' in data:
        delegate = block.field_blocks_map['sub_chunks'].child
        for item in data['sub_chunks']:
            offset = _lay_out(item['data'], delegate.possible_blocks[item['choice_index']], offset)
        return offset
    return start + len(block.write(data))


def _read_back(block, data: dict) -> dict:
    """A chunk's data as `block` writes and reads it again (lengths and counts as written); its file offset is taken as
    0x80-aligned"""
    from io import BytesIO

    from library.context import ReadContext

    raw = block.write(data)
    return block.unpack(ReadContext(BytesIO(raw), read_bytes_amount=len(raw)), read_bytes_amount=len(raw))


def _relative(id: str, parent_id: str) -> str:
    """The path of a resource in the resource `parent_id` holding it"""
    return id[len(parent_id) :].lstrip('/')


def _record_key(record: dict) -> str:
    return json.dumps(record, sort_keys=True)


def _seam_records(
    payload: bytes,
    old_records: List[dict],
    new_records: List[dict],
    old_groups: Optional[List[int]] = None,
    new_groups: Optional[List[int]] = None,
) -> bytes:
    """The seam smoothing records 0x00134019 (12 bytes: a position hash, a bit mask, a vertex) of a mesh made again,
    in their order: a record's vertex the new record equal to it (with `old_groups` / `new_groups`, NFSMW's material
    of each record: the one of its own material), else those equal to it of the groups which held no record equal to it
    (its faces drawn with a new material), else the new records at its place of values no record had (the vertex
    edited); a record of a vertex none of these is left out (never a vertex keeping its own records)"""
    old_groups = old_groups or [None] * len(old_records)
    new_groups = new_groups or [None] * len(new_records)
    old_kept = {(_record_key(record), group) for record, group in zip(old_records, old_groups)}
    old_keys = {key for key, _ in old_kept}
    same = {}
    elsewhere = defaultdict(list)
    edited = defaultdict(list)
    for k, (record, group) in enumerate(zip(new_records, new_groups)):
        key = _record_key(record)
        same.setdefault((key, group), k)
        if key in old_keys and (key, group) not in old_kept:
            elsewhere[key].append(k)
        if key not in old_keys:
            edited[_xyz(record['position'])].append(k)
    result = bytearray()
    for offset in range(0, len(payload) - 11, 12):
        name_hash, mask, vertex = struct.unpack_from('<III', payload, offset)
        if vertex >= len(old_records):
            continue
        old = old_records[vertex]
        key = _record_key(old)
        k = same.get((key, old_groups[vertex]))
        for new in [k] if k is not None else elsewhere.get(key) or edited.get(_xyz(old['position']), []):
            result += struct.pack('<III', name_hash, mask, new)
    return bytes(result)


class NfsuCarImport:
    """One import (module docstring): changes copies of the mesh descriptors of `data` (never `data` itself),
    `result()` gives the new GEOMETRY.BIN data. `objects`: the export's objects made now (`NfsuExportedObject` by
    name), `exported`: its textures (`nfsu_car_export`'s), `light_materials`: GLOBALB's (name hash -> material)"""

    def __init__(self, block, data: dict, objects: dict, exported: dict, light_materials: Dict[int, dict]):
        self.block = block
        self.data = data
        self.objects = objects
        self.exported = exported
        self.light_materials = light_materials
        self.chunks = list(data['chunks'])
        self.copies: Dict[int, dict] = {}
        # the mesh descriptors made again: their fillers and the padding after them laid out again
        self.remade: set = set()
        self.report: List[str] = []
        self.ignored: List[str] = []
        # the exported mesh name of each mesh descriptor with objects
        self.mesh_names = {x.mesh.chunk_index: x.mesh.name for x in objects.values()}
        # an exported texture name -> the texture ids the meshes keep for it (a slot's own, `NfsuCarRendering`)
        stored = defaultdict(Counter)
        for x in objects.values():
            for part in x.face_parts:
                stored[x.texture][x.mesh.parts[part][0]] += 1
        self.stored_textures = {name: ids.most_common(1)[0][0] for name, ids in stored.items()}
        self.texture_ids = {name: texture_id for texture_id, name in exported.get('names', {}).items()}

    def descriptor(self, chunk: int) -> dict:
        """The data of mesh descriptor `chunk` in the new data, a copy to change"""
        if chunk not in self.copies:
            item = self.data['chunks'][chunk]
            self.copies[chunk] = deepcopy(item['data'])
            self.chunks[chunk] = {'choice_index': item['choice_index'], 'data': self.copies[chunk]}
        return self.copies[chunk]

    def label(self, chunk: int) -> str:
        return self.mesh_names.get(chunk, f'mesh #{chunk}')

    def texture_id(self, name: str) -> Optional[int]:
        """The texture id of a texture name of the OBJ: the meshes' texture of an exported texture name (a slot's own
        id for a slot's texture), else the id of an exported texture, else of a texture of the packs read by its full
        name or by its name as stored (cut to 23 characters, characters other than letters, digits and "_" as "_")"""
        from serializers.geometries import bin_hash

        if name in self.stored_textures:
            return self.stored_textures[name]
        if name in self.texture_ids:
            return self.texture_ids[name]
        textures = self.exported.get('textures', {})
        if bin_hash(name) in textures:
            return bin_hash(name)
        return next(
            (x for x, (info, *_) in textures.items() if re.sub(r'[^A-Za-z0-9_]', '_', info['name']) == name), None
        )

    # geometry

    def import_obj(self, obj_path: str):
        """The objects of the OBJ, mesh by mesh (module docstring)"""
        obj_objects, _ = read_obj(obj_path)
        by_length = sorted(self.mesh_names.items(), key=lambda x: -len(x[1]))
        meshes: Dict[int, Dict[str, list]] = defaultdict(lambda: defaultdict(list))
        unknown = []
        keys = object_keys([o.name for o in obj_objects], self.objects)
        for o, name in zip(obj_objects, keys):
            fresh = self.objects.get(name)
            chunk = (
                fresh.mesh.chunk_index
                if fresh
                else next((c for c, mesh in by_length if name.startswith(f'{mesh}__')), None)
            )
            if chunk is None:
                unknown.append(name)
                continue
            meshes[chunk][name].append(o)
        if unknown:
            self.ignored.append(f'objects of no mesh ({_listed(unknown)})')
        for chunk in sorted(meshes):
            self.import_mesh(chunk, {name: ObjMesh(objects) for name, objects in meshes[chunk].items()})

    def _vertex_values(self, name: str, mesh: ObjMesh) -> Optional[tuple]:
        """The texture coordinates, normal and colour of each vertex of an object which keeps its faces (`ObjMesh`'s,
        `mean_normals`; None for none) and the vertices whose normals a 3D editor cannot keep (`editor_faces`), None
        for an object whose faces changed"""
        fresh = self.objects.get(name)
        if fresh is None or len(mesh.positions) != len(fresh.records):
            return None
        kept, unkept = editor_faces(fresh.faces, [fresh.mesh.vertices[r] for r in fresh.records])
        if mesh.faces not in (fresh.faces, kept) or any(m is not None and m != fresh.texture for m in mesh.materials):
            return None
        uvs, colors = mesh.vertex_values(mesh.uvs, UV_TOLERANCE), mesh.vertex_values(mesh.colors, 0)
        return None if uvs is None or colors is None else (uvs, mean_normals(mesh), colors, unkept)

    def import_mesh(self, chunk: int, meshes: Dict[str, ObjMesh]):
        exported = {name for name, x in self.objects.items() if x.mesh.chunk_index == chunk}
        values = (
            {name: self._vertex_values(name, mesh) for name, mesh in meshes.items()} if set(meshes) == exported else {}
        )
        if values and all(x is not None for x in values.values()):
            self.change_in_place(chunk, meshes, values)
        else:
            self.make_again(chunk, meshes)

    def change_in_place(self, chunk: int, meshes: Dict[str, ObjMesh], vertex_values: Dict[str, tuple]):
        """The changed positions, texture coordinates, normals and colours of a mesh's records, compared with the
        exported mesh's (`NfsuMesh`: the records as stored)"""
        from resources.blackbox.geometries.nfsu import _NfsuSolidLayout, nfsu_solid_box_values, nfsu_solid_positions

        changed: Dict[int, Dict[str, Any]] = {}
        conflicts = 0
        for name, mesh in meshes.items():
            fresh = self.objects[name]
            stored = fresh.mesh
            uvs, normals, colors, unkept = vertex_values[name]
            for k, r in enumerate(fresh.records):
                values = {}
                if not _close(mesh.positions[k], stored.vertices[r], POSITION_TOLERANCE):
                    values['position'] = _point(mesh.positions[k])
                if uvs[k] is not None:
                    u, v = uvs[k][0], 1 - uvs[k][1]
                    if not _close((u, v), stored.uvs[r], UV_TOLERANCE):
                        values['u'], values['v'] = float32(u), float32(v)
                normal = normals[k] if stored.normals and k not in unkept else None
                if normal is not None and not _same_direction(normal, stored.normals[r]):
                    values['normal'] = _point(normal)
                # the stored colours as RGBA 0xRRGGBBAA (`nfsu_vertex_colors`)
                rgb = tuple(max(0, min(255, round(c * 255))) for c in colors[k]) if colors[k] is not None else None
                if rgb is not None and rgb != tuple((stored.colors[r] >> s) & 0xFF for s in (24, 16, 8)):
                    values['color'] = colors[k]
                if not values:
                    continue
                if r in changed and changed[r] != values:
                    conflicts += 1
                    continue
                changed[r] = values
        if not changed:
            return
        original = self.data['chunks'][chunk]['data']
        layout = _NfsuSolidLayout(original)
        descriptor = self.descriptor(chunk)
        before = nfsu_solid_positions(original, layout)
        after = before.copy()
        for r, values in changed.items():
            path = layout.record_paths[r]
            if 'color' in values:
                values['color'] = _with_rgb(data_at_path(original, path)['color'], values['color'])
            for key, value in values.items():
                _set_at_path(descriptor, f'{path}/{key}', value)
            if 'position' in values:
                after[r] = _xyz(values['position'])
        for path, value in nfsu_solid_box_values(original, layout, before, after).items():
            _set_at_path(descriptor, path, value)
        self.report.append(
            f'{self.label(chunk)}: {len(changed)} vertices changed in place'
            + (f' ({conflicts} with other values in another object left as the first one)' if conflicts else '')
        )

    def make_again(self, chunk: int, meshes: Dict[str, ObjMesh]):
        """The mesh made again from its objects (module docstring)"""
        from resources.blackbox.geometries.nfsu import _NfsuSolidLayout, nfsmw_vertex_buffer_materials

        label = self.label(chunk)
        original = self.data['chunks'][chunk]['data']
        layout = _NfsuSolidLayout(original)
        if layout.nfsmw and len(nfsmw_vertex_buffer_materials(layout.materials)) > 1:
            self.ignored.append(
                f'{label}: faces changed (an NFS Most Wanted mesh of several effects, several vertex buffers, changes '
                'in place only)'
            )
            return
        if not layout.record_paths or not layout.materials:
            self.ignored.append(f'{label}: faces changed (a mesh without vertices or materials)')
            return
        records = [data_at_path(original, path) for path in layout.record_paths]
        builder = _MeshBuilder(self, chunk, layout, records)
        for name, mesh in meshes.items():
            if not builder.add_object(name, mesh):
                self.ignored.append(f'{name}: no texture, light material or environment map mode of that name')
        if not builder.num_faces:
            self.ignored.append(f'{label}: no faces left (kept as it is)')
            return
        if builder.num_records > MAX_RECORDS:
            self.ignored.append(f'{label}: {builder.num_records} vertices, the game takes {MAX_RECORDS} at most')
            return
        builder.store(self.descriptor(chunk))
        self.remade.add(chunk)
        self.report.append(
            f'{label}: made again ({builder.num_records} vertices, {builder.num_faces} triangles, '
            f'{len(builder.materials_used)} materials)'
        )

    # markers

    def import_markers(self, user: dict, fresh: dict):
        """car.json `markers`: the markers' matrices (the export's order)"""
        from resources.blackbox.geometries.nfsu import nfsu_car_markers

        user_markers, fresh_markers = user.get('markers'), fresh.get('markers')
        if user_markers is None or fresh_markers is None or user_markers == fresh_markers:
            return
        if len(user_markers) != len(fresh_markers):
            self.ignored.append('car.json markers added or removed (their matrices are imported, in their order)')
            return
        moved = 0
        for (path, _, _), mine, theirs in zip(nfsu_car_markers(self.data), user_markers, fresh_markers):
            matrix = mine.get('matrix')
            if (
                not isinstance(matrix, list)
                or len(matrix) != 16
                or _close(matrix, theirs['matrix'], POSITION_TOLERANCE)
            ):
                continue
            _, chunk, _, relative = path.split('/', 3)
            _set_at_path(self.descriptor(int(chunk)), f'{relative}/matrix', [float32(x) for x in matrix])
            moved += 1
        if moved:
            self.report.append(f'{moved} markers changed')

    # the new data

    def result(self) -> dict:
        """The new GEOMETRY.BIN data: the meshes made again laid out (`_lay_out`, `_pad_after`) and read back (their
        lengths as written), the mesh locations and the place of the chunks after the pack where the file has them"""
        if not self.copies:
            # a copy: the caller replaces the loaded data's values with these
            return dict(self.data)
        delegate = self.block.field_blocks_map['chunks'].child
        for chunk in sorted(self.remade):
            item = self.chunks[chunk]
            block = delegate.possible_blocks[item['choice_index']]
            self._pad_after(chunk, _lay_out(item['data'], block, 0), delegate)
            self.chunks[chunk] = {'choice_index': item['choice_index'], 'data': _read_back(block, item['data'])}
        new = {**self.data, 'chunks': self.chunks}
        if self.remade:
            new = self.block._with_chunk_locations(new, self.block.write(new)) or new
        return new

    def _pad_after(self, chunk: int, size: int, delegate):
        """The padding after a mesh descriptor of `size` bytes made again (its start 0x80-aligned): the zero chunk after
        it holds the bytes up to the next 0x80-aligned offset; without one the padding of the last chunk of its mesh
        data does (zeros the game does not read: NFSU's and NFSU2's faces, NFSMW's last material name, after the vertex
        buffer)"""
        gap = -size % 0x80
        after = self.chunks[chunk + 1] if chunk + 1 < len(self.chunks) else None
        if after is not None and isinstance(delegate.possible_blocks[after['choice_index']], ZeroChunk):
            # its id and length take 8 of the bytes
            length = gap - 8 if gap >= 8 else gap + 0x80 - 8
            zero = {**after['data'], 'chunk_length': length, 'payload': bytes(length)}
            self.chunks[chunk + 1] = {'choice_index': after['choice_index'], 'data': zero}
            self.copies.setdefault(chunk + 1, zero)
        elif gap:
            container = find_chunk(self.copies[chunk]['sub_chunks'], 0x80134100)
            container['sub_chunks'][-1]['data']['padding'] += bytes(gap)


class _MeshBuilder:
    """The records, faces and materials of a mesh made again (`NfsuCarImport.make_again`) from the objects of the OBJ,
    `store` puts them into a copy of its descriptor. `layout` and `records`: the mesh as it was"""

    def __init__(self, importer: NfsuCarImport, chunk: int, layout, records: List[dict]):
        self.importer = importer
        self.chunk = chunk
        self.layout = layout
        self.old_records = records
        self.old_positions = np.array([_xyz(r['position']) for r in records], dtype=np.float64)
        self.textures = list(layout.textures)
        self.light_materials = list(layout.light_materials)
        self.materials = [dict(m) for m in layout.materials]
        # the material of the mesh as it was each material copies (NFSMW: its name chunk)
        self.templates = list(range(len(self.materials)))
        self.records: List[dict] = []
        self.record_index: Dict[tuple, int] = {}
        self.faces: Dict[int, List[Tuple[int, int, int]]] = defaultdict(list)

    @property
    def num_faces(self) -> int:
        return sum(len(x) for x in self.faces.values())

    @property
    def materials_used(self) -> List[int]:
        return [k for k in range(len(self.materials)) if self.faces[k]]

    @property
    def num_records(self) -> int:
        """The records the mesh stores: NFSMW's materials each their own run of the vertex buffer"""
        if not self.layout.nfsmw:
            return len(self.records)
        return sum(len({r for t in self.faces[k] for r in t}) for k in self.materials_used)

    def places(self, positions) -> Tuple[np.ndarray, List[List[int]]]:
        """The record of the mesh as it was nearest to each position, and the records at its place (within
        `POSITION_TOLERANCE` on every axis)"""
        positions = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
        nearest = np.zeros(len(positions), dtype=np.int64)
        at_place = []
        for start in range(0, len(positions), 512):
            offsets = positions[start : start + 512, None, :] - self.old_positions[None, :, :]
            nearest[start : start + 512] = (offsets**2).sum(axis=2).argmin(axis=1)
            at_place.extend(list(np.nonzero(row)[0]) for row in (np.abs(offsets) <= POSITION_TOLERANCE).all(axis=2))
        return nearest, at_place

    # materials

    def _texture_of(self, material: dict) -> Optional[int]:
        index = material['texture_index'] & 0xFF
        return self.textures[index] if index < len(self.textures) else None

    def material_for(
        self, base: int, texture_id: Optional[int], light_index: Optional[int], flags: Optional[int]
    ) -> int:
        """The material of the mesh drawing `texture_id` (None: `base`'s) with the light material and flags given
        (None: `base`'s): the mesh's first such one, else a new one copying `base`"""
        template = self.materials[base]
        texture_id = self._texture_of(template) if texture_id is None else texture_id
        light_index = template['light_material_index'] if light_index is None else light_index
        flags = template['flags'] if flags is None else flags
        for k, material in enumerate(self.materials):
            if (
                self._texture_of(material) == texture_id
                and material['light_material_index'] == light_index
                and material['flags'] == flags
            ):
                return k
        if texture_id not in self.textures:
            self.textures.append(texture_id)
        material = deepcopy(template)
        index = self.textures.index(texture_id)
        # NFSMW: the slots showing the diffuse texture show the new one (the height and specular maps in every file)
        for slot in _NFSMW_TEXTURE_SLOTS if self.layout.nfsmw else ():
            if material[slot] == template['texture_index']:
                material[slot] = index
        material['texture_index'] = index
        material['light_material_index'] = light_index
        material['flags'] = flags
        self.materials.append(material)
        self.templates.append(self.templates[base])
        return len(self.materials) - 1

    def light_index(self, name: str) -> Optional[int]:
        """The index in the mesh's light material list of a light material name of an object's name (`CARSKIN`, a
        light material of GLOBALB, `DEFAULT`: none, 0xFF), added to the list when it is not in it; None for an unknown
        name"""
        from serializers.geometries import bin_hash
        from serializers.misc.nfsu_car import nfsu_light_material_name

        for k, light_hash in enumerate(self.light_materials):
            if nfsu_light_material_name(light_hash, self.importer.light_materials) == name:
                return k
        if name == 'DEFAULT':
            return 0xFF
        light_hash = bin_hash(name)
        if name != 'CARSKIN' and light_hash not in self.importer.light_materials:
            return None
        self.light_materials.append(light_hash)
        return len(self.light_materials) - 1

    def object_shading(self, name: str):
        """(material whose values an object of a new name copies, texture id, light material index, flags) of the
        object's name `<mesh>__<texture>[__<light material>[__<envmap mode>]]`; None when one of them is unknown"""
        mesh_name = self.importer.label(self.chunk)
        parts = name[len(mesh_name) + 2 :].split('__')
        texture_id = self.importer.texture_id(parts[0]) if parts[0] != 'untextured' else None
        if texture_id is None and parts[0] != 'untextured':
            return None
        light_index = self.light_index(parts[1]) if len(parts) > 1 else None
        mode = parts[2] if len(parts) > 2 else 'both'
        if (len(parts) > 1 and light_index is None) or mode not in _ENVMAP_FLAGS or len(parts) > 3:
            return None
        base = next(
            (
                k
                for k, m in enumerate(self.materials)
                if light_index is None or m['light_material_index'] == light_index
            ),
            0,
        )
        flags = None if len(parts) < 2 else (self.materials[base]['flags'] & ~0x180) | _ENVMAP_FLAGS[mode]
        return base, texture_id, light_index, flags

    # records

    def record(self, at_place: List[int], nearest: int, position, normal, uv, rgb) -> int:
        """The record of a corner: the record of the mesh as it was at its place with its texture coordinates (`uv`,
        OBJ's) and the normal nearest to its own (its colour's RGB `rgb`), else a record of its values (the alpha and
        what it lacks the `nearest` record's)"""
        stored_uv = (uv[0], 1 - uv[1]) if uv is not None else None
        same = [
            r
            for r in at_place
            if stored_uv is None
            or _close(stored_uv, (self.old_records[r]['u'], self.old_records[r]['v']), UV_TOLERANCE)
        ]
        if same:
            if normal is not None and 'normal' in self.old_records[same[0]]:
                same.sort(key=lambda r: -np.dot(normal, _xyz(self.old_records[r]['normal'])))
            record = deepcopy(self.old_records[same[0]])
        else:
            record = deepcopy(self.old_records[nearest])
            record['position'] = _point(position)
            if 'normal' in record and normal is not None:
                record['normal'] = _point(normal)
            if stored_uv is not None:
                record['u'], record['v'] = float32(stored_uv[0]), float32(stored_uv[1])
        if rgb is not None:
            record['color'] = _with_rgb(record['color'], rgb)
        key = _record_key(record)
        if key not in self.record_index:
            self.record_index[key] = len(self.records)
            self.records.append(record)
        return self.record_index[key]

    def add_object(self, name: str, mesh: ObjMesh) -> bool:
        """The faces of an OBJ object; False for an object of a new name of an unknown texture, light material or
        environment map mode"""
        fresh = self.importer.objects.get(name)
        if fresh is not None:
            materials = [fresh.mesh.part_materials[p] for p in fresh.face_parts]
            centres = np.array(
                [self.old_positions[[fresh.records[c] for c in face]].mean(axis=0) for face in fresh.faces]
            ).reshape(-1, 3)
            shading = None
        else:
            shading = self.object_shading(name)
            if shading is None:
                return False
        positions = np.array(mesh.positions, dtype=np.float64).reshape(-1, 3)
        # the textures of `usemtl` no file read holds
        missing = set()
        nearest, at_place = self.places(positions) if len(positions) else ([], [])
        # the normal of each vertex for corners without one: the mean of its triangles'
        vertex_normals = np.zeros((len(positions), 3))
        for face in mesh.faces:
            for t in range(1, len(face) - 1):
                a, b, c = positions[face[0]], positions[face[t]], positions[face[t + 1]]
                cross = np.cross(b - a, c - a)
                for k in (face[0], face[t], face[t + 1]):
                    vertex_normals[k] += cross
        built = Counter()
        for f, face in enumerate(mesh.faces):
            if shading is None:
                centre = positions[list(face)].mean(axis=0)
                base = materials[int(((centres - centre) ** 2).sum(axis=1).argmin())] if len(centres) else None
                if base is None:
                    return False
                texture = mesh.materials[f]
                texture_id = (
                    None
                    if texture is None or texture == fresh.texture or texture == 'untextured'
                    else self.importer.texture_id(texture)
                )
                if texture_id is None and texture not in (None, fresh.texture, 'untextured'):
                    missing.add(texture)
                material = base if texture_id is None else self.material_for(base, texture_id, None, None)
            else:
                base, texture_id, light_index, flags = shading
                texture = mesh.materials[f]
                if texture is not None and texture != 'untextured' and self.importer.texture_id(texture) is not None:
                    texture_id = self.importer.texture_id(texture)
                material = self.material_for(base, texture_id, light_index, flags)
            corners = []
            for k, vertex in enumerate(face):
                normal = _unit(mesh.normals[f][k]) if mesh.normals[f] is not None else None
                corners.append(
                    self.record(
                        at_place[vertex],
                        nearest[vertex],
                        positions[vertex],
                        normal or _unit(vertex_normals[vertex]),
                        mesh.uvs[f][k] if mesh.uvs[f] is not None else None,
                        mesh.colors[f][k] if mesh.colors[f] is not None else None,
                    )
                )
            for t in range(1, len(corners) - 1):
                triangle = (corners[0], corners[t], corners[t + 1])
                if len(set(triangle)) == 3:
                    self.faces[material].append(triangle)
                    built[tuple(sorted(triangle))] += 1
        if fresh is not None:
            self.put_back_dropped(fresh, built)
        if missing:
            self.importer.ignored.append(f'{name}: no texture {_listed(sorted(missing))} (its faces keep theirs)')
        return True

    def put_back_dropped(self, fresh, built: Counter):
        """The faces of an exported object a 3D editor drops (`editor_faces`: the back of a double-sided face) put back
        with their material where the object's triangles `built` (sorted records) still have the face they repeat, on
        the records they were on"""
        seen = Counter()
        for face, part in zip(fresh.faces, fresh.face_parts):
            corners = [self.record_index.get(_record_key(self.old_records[fresh.records[c]])) for c in face]
            if None in corners:
                continue
            key = tuple(sorted(corners))
            seen[key] += 1
            if built[key] and seen[key] > built[key]:
                self.faces[fresh.mesh.part_materials[part]].append(tuple(corners))

    def _store_nfsu(self, container: list) -> Tuple[List[dict], list]:
        """NFSU's and NFSU2's mesh data: one vertices chunk, the materials' ranges of the faces; (records, faces)"""
        faces, materials = [], []
        for k in self.materials_used:
            material = dict(self.materials[k])
            material['indices_offset'] = 3 * len(faces)
            material['indices_amount'] = 3 * len(self.faces[k])
            _material_box(material, [self.records[r] for r in sorted({r for t in self.faces[k] for r in t})])
            materials.append(material)
            faces.extend(self.faces[k])
        vertices = find_chunk(container, 0x00134B01)
        vertices['vertices'] = {**vertices['vertices'], 'data': self.records}
        find_chunk(container, 0x00134B02)['materials'] = materials
        find_chunk(container, 0x00134900).update(
            {'materials_amount': len(materials), 'faces_amount': len(faces), 'vertex_amount': len(self.records)}
        )
        return self.records, faces

    def _store_nfsmw(self, container: list) -> Tuple[List[dict], list, List[int]]:
        """NFSMW's mesh data (one vertex buffer: `make_again`): each material a run of its own records (a record of two
        materials twice), the faces of its range indexing the buffer, its first index in `unk2`, a name chunk per
        material (a new one its template's), the mesh info's counts and flags (the OR of the materials'); (records,
        faces, the material of each record)"""
        records, groups, faces, materials = [], [], [], []
        for k in self.materials_used:
            used = sorted({r for t in self.faces[k] for r in t})
            place = {r: len(records) + i for i, r in enumerate(used)}
            records.extend(deepcopy(self.records[r]) for r in used)
            groups.extend([k] * len(used))
            material = dict(self.materials[k])
            material['vertex_amount'] = len(used)
            material['faces_amount'] = len(self.faces[k])
            material['indices_amount'] = 3 * len(self.faces[k])
            # the first index of its range, then run time slots
            material['unk2'] = struct.pack('<I', 3 * len(faces)) + material['unk2'][4:]
            _material_box(material, [self.records[r] for r in used])
            materials.append(material)
            faces.extend(tuple(place[r] for r in t) for t in self.faces[k])
        vertices = find_chunk(container, 0x00134B01)
        vertices['vertices'] = {**vertices['vertices'], 'data': records}
        find_chunk(container, 0x00134B02)['materials'] = materials
        flags = 0
        for material in materials:
            flags |= material['flags']
        find_chunk(container, 0x00134900).update(
            {
                'materials_amount': len(materials),
                'vertex_buffers_amount': 1,
                'indices_amount': 3 * len(faces),
                'flags': flags,
            }
        )
        names = [k for k, x in enumerate(container) if x['data'].get('chunk_id') == 0x00134C02]
        if len(names) == len(self.layout.materials):
            chunks = []
            for k in self.materials_used:
                chunk = deepcopy(container[names[self.templates[k]]])
                # zeros up to a multiple of 4 bytes
                chunk['data']['padding'] = bytes(-(len(chunk['data']['name'].encode('utf-8')) + 1) % 4)
                chunks.append(chunk)
            container[:] = [x for k, x in enumerate(container) if k not in names[1:]]
            container[names[0] : names[0] + 1] = chunks
        return records, faces, groups

    def store(self, descriptor: dict):
        """The records, faces and materials into the descriptor's copy: its header (boxes, counts, lists, volume and
        density), mesh info, vertices, materials, faces and seam smoothing records"""
        sub_chunks = descriptor['sub_chunks']
        header = find_chunk(sub_chunks, 0x00134011)
        container = find_chunk(sub_chunks, 0x80134100)['sub_chunks']
        old_groups, groups = None, None
        if self.layout.nfsmw:
            records, faces, groups = self._store_nfsmw(container)
            old_groups = [k for k, m in enumerate(self.layout.materials) for _ in range(m['vertex_amount'])]
            if len(old_groups) != len(self.old_records):
                old_groups = None
            header['faces_amount'] = len(faces)
        else:
            records, faces = self._store_nfsu(container)
            header['unk7'] = len(faces)
        find_chunk(container, 0x00134B03)['faces'] = [list(t) for t in faces]
        # the faces end at a multiple of 4 bytes
        find_chunk(container, 0x00134B03)['padding'] = bytes(len(faces) * 6 % 4)
        positions = np.array([_xyz(r['position']) for r in records], dtype=np.float64).reshape(-1, 3)
        low = positions.min(axis=0) - BOX_MARGIN if len(positions) else np.zeros(3)
        high = positions.max(axis=0) + BOX_MARGIN if len(positions) else np.zeros(3)
        header['bounding_box_min'] = {**header['bounding_box_min'], 'vector': _point(low)}
        header['bounding_box_max'] = {**header['bounding_box_max'], 'vector': _point(high)}
        header['textures_amount'] = len(self.textures)
        header['light_materials_amount'] = len(self.light_materials)
        # NFSU2's and NFSMW's volume of the box and triangles per unit of it
        field = next((x for x in ('nfsu2_volume_density', 'volume_density') if header.get(x)), None)
        if field and math.isfinite(header[field][0]):
            box = [float32(h) - float32(lo) for lo, h in zip(low, high)]
            volume = float32(math.prod(box))
            header[field] = [volume, float32(len(faces) / volume) if volume else 0.0]
        for chunk_id, values in ((0x00134012, self.textures), (0x00134013, self.light_materials)):
            index = find_chunk_index(sub_chunks, chunk_id)
            if index is not None:
                items = sub_chunks[index]['data']['items']
                items.extend({'value': x, 'unk': 0} for x in values[len(items) :])
        for item in sub_chunks:
            if item['data'].get('index') == 0x19:
                item['data']['payload'] = _seam_records(
                    item['data']['payload'], self.old_records, records, old_groups, groups
                )


# textures


def import_textures(
    importer: NfsuCarImport, folder: str, fresh_folder: str, id: str, texture_files: List[Optional[str]]
):
    """The images of the export's `assets/` differing from the export made now into the textures of the packs they
    were made of (module docstring): {resource id of a pack: its new data}"""
    from PIL import Image

    from library import require_resource
    from library.utils.id import path_to_name
    from serializers.blackbox_textures import blackbox_texture_refs
    from serializers.misc.nfsu_car import NFSU_CAR_ASSETS
    from serializers.misc.pack_textures import NfsuPackTexture

    assets = os.path.join(folder, NFSU_CAR_ASSETS)
    if not os.path.isdir(assets):
        return {}
    names = importer.exported.get('names', {})
    textures = importer.exported.get('textures', {})
    images = importer.exported.get('images', set())
    by_name = {name: texture_id for texture_id, name in names.items() if name != 'untextured'}
    # the stored texture of each exported name (a slot's: the texture it shows), the images changed of each
    changed: Dict[int, List[Tuple[str, Any]]] = defaultdict(list)
    composited = []
    for file_name in sorted(os.listdir(assets)):
        name, extension = os.path.splitext(file_name)
        if extension.lower() != '.png' or name not in by_name:
            continue
        fresh_path = os.path.join(fresh_folder, NFSU_CAR_ASSETS, file_name)
        with Image.open(os.path.join(assets, file_name)) as image:
            image = image.convert('RGBA')
        if os.path.isfile(fresh_path):
            with Image.open(fresh_path) as fresh:
                if fresh.size == image.size and fresh.convert('RGBA').tobytes() == image.tobytes():
                    continue
        texture_id = by_name[name]
        if texture_id in images or texture_id not in textures:
            composited.append(name)
            continue
        changed[textures[texture_id][0]['name_hash']].append((name, image))
    if composited:
        importer.ignored.append(f'images the game makes ({_listed(composited)})')
    if not changed:
        return {}
    files = [path_to_name(x) if x else None for x in texture_files]
    refs = dict(zip(changed, blackbox_texture_refs(list(changed), files)))
    packs: Dict[str, dict] = {}
    imported, conflicts = [], []
    for name_hash, edits in changed.items():
        ref = refs.get(name_hash)
        if ref is None or ref.resource_id is None:
            importer.ignored.append(f'{edits[0][0]} (in none of the texture files read)')
            continue
        name, image = edits[0]
        if len(edits) > 1 and any(x.tobytes() != image.tobytes() for _, x in edits[1:]):
            conflicts.append(name)
        pack_id = ref.watch_id
        if pack_id not in packs:
            (_, _, pack), _ = require_resource(pack_id)
            packs[pack_id] = deepcopy(pack)
        record_path = _relative(ref.resource_id, pack_id)
        index = int(record_path.rsplit('/', 1)[1])
        try:
            record, others = NfsuPackTexture(pack_id, packs[pack_id], record_path, index).encode(image)
        except (ValueError, NotImplementedError) as ex:
            importer.ignored.append(f'{name}: {ex}')
            continue
        _set_at_path(packs[pack_id], record_path, record)
        for other_id, value in others.items():
            _set_at_path(packs[pack_id], _relative(other_id, pack_id), value)
        imported.append(name)
    if imported:
        importer.report.append(f'{len(imported)} textures changed ({_listed(imported)})')
    if conflicts:
        importer.report.append(f'images of one texture differing, the first one imported: {_listed(conflicts)}')
    return packs


def import_nfsu_car(serializer, file_paths: List[str], id: str, block) -> Tuple[dict, Dict[str, Any], str]:
    """(new GEOMETRY.BIN data, {id: data} of the other files changed, report) of the import of an export folder into
    the GEOMETRY.BIN loaded under `id` (module docstring)"""
    import tempfile

    from config import conversion_config, get_selected_conversion_preset
    from serializers.base import current_resource
    from serializers.geometries import NFSU_CAR_TEXTURE_FILES, OBJ_EXPORT_SETTINGS
    from serializers.misc.nfsu_car import NFSU_CAR_ASSETS, nfsu_car_data

    folder = export_folder(file_paths)
    data = current_resource(id, block)
    if data is None:
        raise SerializationException(f'No car geometry loaded under {id}')
    obj_path = os.path.join(folder, 'geometry.obj')
    car_path = os.path.join(folder, 'car.json')
    if not any(os.path.exists(os.path.join(folder, x)) for x in ('geometry.obj', 'car.json', NFSU_CAR_ASSETS)):
        raise SerializationException(f'{folder} holds no export of a car: no geometry.obj, car.json, {NFSU_CAR_ASSETS}')
    user_car = {}
    if os.path.isfile(car_path):
        with open(car_path, encoding='utf-8') as f:
            try:
                user_car = json.load(f)
            except ValueError as ex:
                raise SerializationException(f'car.json is not valid JSON: {ex}')
    settings = serializer.settings
    saved = dict(settings)
    objects, exported = {}, {}
    with tempfile.TemporaryDirectory() as fresh_folder:
        try:
            # the export as the GUI makes it: the converter's preset and the serializer's patch, OBJ + MTL only
            settings.update(
                {
                    **conversion_config(preset=get_selected_conversion_preset()),
                    **serializer.ui.settings_patch,
                    **OBJ_EXPORT_SETTINGS,
                }
            )
            serializer.serialize(data, fresh_folder, id, block, objects=objects, exported=exported)
        finally:
            settings.clear()
            settings.update(saved)
        fresh_car = {}
        if os.path.isfile(os.path.join(fresh_folder, 'car.json')):
            with open(os.path.join(fresh_folder, 'car.json'), encoding='utf-8') as f:
                fresh_car = json.load(f)
        car_data = nfsu_car_data(serializer._car_paths(id)['global'])
        importer = NfsuCarImport(block, data, objects, exported, car_data.light_materials if car_data else {})
        if os.path.isfile(obj_path):
            importer.import_obj(obj_path)
        if user_car and fresh_car:
            importer.import_markers(user_car, fresh_car)
        texture_files = [x.path(id) for x in NFSU_CAR_TEXTURE_FILES] + [
            serializer._car_paths(id)[x] for x in ('rim_textures', 'effects')
        ]
        related = import_textures(importer, folder, fresh_folder, id, texture_files)
        result = importer.result()
    report = list(importer.report)
    if related:
        report.append(f'{len(related)} texture packs of other files changed, each in its tab')
    if importer.ignored:
        report.append(f'Not imported: {_listed(importer.ignored, 8)}')
    return result, related, '. '.join(report) if report else 'Nothing changed'
