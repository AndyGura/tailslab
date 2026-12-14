"""The import of an NFS5 car or front-end model CRP (`CrpGeometrySerializer.deserialize`) from the folder of its export
(OBJ + MTL, `geometry_extra.json`, `assets/`), edited. The model's export as it is now is made again (in a temporary
folder, its meshes in memory: `fresh`) and every file of the folder is compared with it: only what differs changes,
an unchanged folder changes nothing (the CRP writes back byte for byte). Values within the precision of a 3D editor
(1e-5 m, texture coordinates 1e-5, normals 1e-4: Blender writes 6 decimals) count as unchanged.

`geometry.obj`: the objects are found by name, `<article>_a<index>_LOD<level>_ai<frame>[_<texture>][_damaged]` (the
article's name and a trailing `.001` aside), several objects of one name merged; an object of no level of the model is
an error, a level without objects is kept as it is. A face without `usemtl` is on its object's texture.
- A level whose objects keep their faces (the vertices of each object and the faces on them as the export wrote them,
  every face on its object's texture, one texture coordinate and normal per vertex, the materials of `nfs5Materials`)
  changes in place: the `vt` vertices of each frame that moved (through the inverse of the level's `rt`), their
  normals (`mn`), texture coordinates (`vu`), dents (the `_damaged` objects: the offset to the vertex; a dent not moved
  keeps its offset when its vertex moves), the damage zones (`nfs5DamageZones`). The planes of the triangles on a
  moved vertex (`n$`) and the level's sphere are computed again (`update_level_planes`).
- A level whose faces changed is made again from its objects (`_LevelBuilder`): a vertex per position and normal (a
  corner without normal gets the mean of its triangles' normals), the triangles grouped by material into `pr` parts
  (an n-gon as a fan), each part's vertices and texture coordinates within 256 of each other (its index tables hold
  bytes), their planes (all zeros where the level's were) and the level's sphere; the parts' flags and rows are those
  of the level's part of the same material (else the article's, else the level's first). A face's material is its
  corners' of `nfs5Materials` when that list still fits the object and the material draws the face's texture, else
  the material most faces of its object have in the export (most faces of the face's texture in the model when it is
  on another texture than its object). Each vertex takes its frames, dent and damage zone from the `ai<n>` /
  `_damaged` objects and `nfs5DamageZones` when those still fit the level's objects (the same faces), else from the
  nearest vertex of the level as it was.
`geometry_extra.json` `nfs5Car`: an article's base part values (`flags`, `slot`, `value`, `order`, `id`, `wheel`,
`pivot`, `animation`, `drawFlags`, `light`, `cockpit`, `insideOnly`), `name`, `transforms` (the level's `rt`: the
pivot moves, the meshes stay where the OBJ has them; a level without meshes, a glare article's, too) and `glares`
(effect parts of type 5; a glare added copies the article's last one); a material's `method` (its render method's
name), `page` and the `param` of its reflection layers. The keys made from other data (`lods`, `frames`, `pageLayers`,
`passes`...) are reported when changed, not imported."""

import json
import math
import os
import re
from collections import Counter, defaultdict
from copy import deepcopy
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from library.context import ReadContext
from library.exceptions import SerializationException
from library.spatial_edit import float32
from resources.eac.geometries.nfs5 import (
    CRP_PAGE,
    crp_bounding_sphere,
    crp_inverse_transform_normal,
    crp_inverse_transform_point,
    crp_primitive_triangles,
    crp_stream_indices,
    crp_transform_normals,
    crp_transform_point,
    crp_triangle_cross,
    crp_triangle_plane,
)
from serializers.common.three_d.obj_reader import ObjObject, read_obj
from serializers.misc.nfs5_car_model import (
    NFS5_GLARE_TEXTURES,
    NFS5_LAYER_SKY_MAP,
    NFS5_LAYER_SPECULAR_TEXTURE,
    NFS5_MODEL_TEXTURES_FOLDER,
    NFS5_SPECULAR_TEXTURES,
    nfs5_damage_zones,
    nfs5_layer_parameter_keys,
    nfs5_render_methods,
    nfs5_set_material_float,
)

# what a 3D editor's rounding may change: Blender writes 6 decimals
POSITION_TOLERANCE = 1e-5
UV_TOLERANCE = 1e-5
NORMAL_TOLERANCE = 1e-4

# `<article>_a<index>_LOD<level>_ai<frame>[_<texture>][_damaged]` (`CrpGeometrySerializer._build_article_meshes`), a
# 3D editor's `.001` of a repeated name after it
MESH_NAME = re.compile(r'_a(\d+)_LOD(\d+)_ai(\d+)(?:_(page_\d+(?:_alpha)?))?(_damaged)?(?:\.\d+)?$')

# the base part values of an `nfs5Car` article (`nfs5_car_article_info`): key -> field of `CrpBasePartData`, the tag's
# byte, a flag byte (0 / 1)
_ARTICLE_FIELDS = {
    'flags': 'flags',
    'wheel': 'car_wheel',
    'pivot': 'car_pivot',
    'animation': 'car_animation',
    'drawFlags': 'car_draw_flags',
    'light': 'light',
}
_ARTICLE_TAG_BYTES = {'slot': 0, 'value': 1, 'order': 2, 'id': 3}
_ARTICLE_FLAGS = {'cockpit': 'car_cockpit', 'insideOnly': 'car_inside_only'}
# made from the geometry
_ARTICLE_DERIVED = ('lods', 'frames', 'index')
# the level of detail in the info byte `unk0` of a level's parts (`vt`, `nm`, `uv`, `pr`, `n$`, `zd`): 3 | level << 3,
# + 0x80 on some
_LEVEL_BITS = 0x78

# `nfs5Car` keys of other files (the .tpg, packages.ini) or made from other data
NFS5_CAR_DERIVED_KEYS = ('formatVersion', 'pageLayers')

# the info rows of a `pr` part by block class: the stream they index
_ROW_STREAMS = {
    'CullingInfoRow': 'n$',
    'NormalInfoRow': 'nm',
    'UVInfoRow': 'uv',
    'VertexInfoRow': 'vt',
    'VertexColorInfoRow': 'fd',
}

_ZERO_PLANE = {'normal': {'x': 0.0, 'y': 0.0, 'z': 0.0}, 'threshold': 0.0}


def _crp(p) -> List[float]:
    """Export axes (x, z, y) <-> CRP axes"""
    return [p[0], p[2], p[1]]


def _close(a, b, tolerance: float) -> bool:
    return all(abs(x - y) <= tolerance for x, y in zip(a, b))


def _point(values) -> Dict[str, float]:
    return {'x': float32(values[0]), 'y': float32(values[1]), 'z': float32(values[2])}


def _xyz(point: dict) -> List[float]:
    return [point['x'], point['y'], point['z']]


def mesh_key(name: str) -> Optional[Tuple[int, int, int, Optional[str], bool]]:
    """(article, level, frame, texture or None, damaged) of an exported mesh name, None for another name"""
    match = MESH_NAME.search(name)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3)), match.group(4), bool(match.group(5))


class ObjMesh:
    """OBJ objects as one mesh: its vertices (the `v` its faces use, in file order), the faces on them, per corner the
    texture coordinates (OBJ's, V up) and normal, per face its `usemtl`"""

    def __init__(self, objects: List[ObjObject]):
        used = sorted({i for o in objects for f in o.faces for i in f.position_indices})
        local = {g: k for k, g in enumerate(used)}
        self.positions: List[Optional[Tuple[float, float, float]]] = [None] * len(used)
        self.faces: List[Tuple[int, ...]] = []
        self.uvs: List[Optional[list]] = []
        self.normals: List[Optional[list]] = []
        self.materials: List[Optional[str]] = []
        for o in objects:
            for f in o.faces:
                corners = tuple(local[g] for g in f.position_indices)
                for k, position in zip(corners, f.vertices):
                    self.positions[k] = position
                self.faces.append(corners)
                self.uvs.append(f.uvs)
                self.normals.append(f.normals)
                # a 3D editor's `.001` of a copied material
                self.materials.append(re.sub(r'\.\d{3}$', '', f.material) if f.material else f.material)

    @property
    def num_corners(self) -> int:
        return sum(len(f) for f in self.faces)

    def vertex_values(self, values: List[Optional[list]], tolerance: float) -> Optional[List[Optional[tuple]]]:
        """The value (texture coordinates or normal) of each vertex from its corners' (`values`: per face, None for
        none); None when the corners of a vertex differ"""
        result: List[Optional[tuple]] = [None] * len(self.positions)
        seen = [False] * len(self.positions)
        for face, face_values in zip(self.faces, values):
            for k, vertex in enumerate(face):
                value = face_values[k] if face_values is not None else None
                if not seen[vertex]:
                    seen[vertex] = True
                    result[vertex] = value
                elif (value is None) != (result[vertex] is None) or (
                    value is not None and not _close(value, result[vertex], tolerance)
                ):
                    return None
        return result


class FreshMesh:
    """A mesh of the export as made now: export axes, the `vt` and `vu` index of each vertex, the material of each
    face"""

    def __init__(self, sub_mesh, sources: List[int], uv_sources: List[Optional[int]], texture: Optional[str]):
        self.sub_mesh = sub_mesh
        self.sources = sources
        self.uv_sources = uv_sources
        self.texture = texture or 'untextured'
        materials = sub_mesh.vertex_byte_attributes.get('_NFS5_MATERIAL') or []
        self.face_materials = [materials[p[0]][0] if materials else None for p in sub_mesh.polygons]

    def same_faces(self, mesh: ObjMesh) -> bool:
        """Whether OBJ objects have this mesh's vertices and faces, each face on this mesh's texture"""
        return (
            len(mesh.positions) == len(self.sub_mesh.vertices)
            and mesh.faces == [tuple(p) for p in self.sub_mesh.polygons]
            and all(m is None or m == self.texture for m in mesh.materials)
        )


class Level:
    """An article's level of detail as the export writes it: its meshes by (frame, damaged) and texture"""

    def __init__(self, article: int, lod: int):
        self.article = article
        self.lod = lod
        self.meshes: Dict[Tuple[int, bool], Dict[Optional[str], FreshMesh]] = defaultdict(dict)

    @property
    def base(self) -> Dict[Optional[str], FreshMesh]:
        return self.meshes[(0, False)]


def fresh_levels(meshes: list) -> Dict[tuple, Level]:
    """The levels of the model as the export makes them now: `meshes`, those its `serialize` built
    (`_build_article_meshes` items, export axes)"""
    levels: Dict[Tuple[int, int], Level] = {}
    for i, _, info, sub_mesh, sources, uv_sources in meshes:
        key = mesh_key(sub_mesh.name)
        level = levels.setdefault((i, info['lod']), Level(i, info['lod']))
        level.meshes[(info['animation_index'], info['damage'] == 8)][key[3]] = FreshMesh(
            sub_mesh, sources, uv_sources, key[3]
        )
    return levels


def part_id(choice, part: dict) -> int:
    """The chunk id of an article's part (u32: its 16-bit index and 2-char type, or a 4-char type): an article's parts
    are sorted by it, Porsche.exe finds them by binary search (0x59f7c0); every game file's ids of an article differ"""
    block = choice.possible_blocks[part['choice_index']]
    data = part['data']
    name, first = block.field_blocks[0]
    head = first.pack(data[name]) if name in ('part_info', 'idx') else b''
    head += data['identifier'].encode('latin-1')
    return int.from_bytes(head[:4].ljust(4, b'\0'), 'little')


class _Parts:
    """The parts of an article by kind (`choice`: the parts' MagicDispatchBlock)"""

    def __init__(self, article: dict, choice):
        self.article = article
        self.choice = choice

    def index(self, class_name: str) -> int:
        return self.choice.get_choice_index_by_class_name(class_name)

    def of(self, class_name: str) -> List[dict]:
        index = self.index(class_name)
        return [p['data'] for p in self.article['parts'] if p['choice_index'] == index]

    def level(self, class_name: str, lod: int, frame: int = 0, damage: int = 0) -> Optional[dict]:
        for part in self.of(class_name):
            info = part['part_info']
            if info['lod'] == lod and info.get('animation_index', 0) == frame and info.get('damage', 0) == damage:
                return part
        return None

    def triangles(self, lod: int) -> List[dict]:
        return [part for part in self.of('TrianglePart') if part['part_info']['lod'] == lod]

    def zones(self, lod: int) -> Optional[dict]:
        return next((part for part in self.of('CrpDamageZonesPart') if part['idx'] == lod), None)

    def frames(self, lod: int) -> List[int]:
        return sorted(
            part['part_info']['animation_index']
            for part in self.of('VertexPart')
            if part['part_info']['lod'] == lod and part['part_info']['damage'] == 0
        )

    def matrix(self, lod: int) -> Optional[List[float]]:
        part = self.level('TransformationPart', lod)
        return part['data'] if part is not None else None

    def row_streams(self, part: dict) -> List[Optional[str]]:
        """The stream of each info row of a `pr` part ('n$', 'nm', 'uv', 'vt', 'fd'; None for another)"""
        row_block = (
            self.choice.possible_blocks[self.index('TrianglePart')]
            .field_blocks_map['data']
            .field_blocks_map['info_rows']
            .child
        )
        names = {row_block.get_choice_index_by_class_name(k): v for k, v in _ROW_STREAMS.items()}
        return [names.get(r['choice_index']) for r in part['data']['info_rows']]

    def rows(self, part: dict) -> Dict[str, dict]:
        return {
            stream: row['data']
            for stream, row in zip(self.row_streams(part), part['data']['info_rows'])
            if stream is not None
        }

    def part_triangles(self, part: dict) -> List[Tuple[int, ...]]:
        """The triangles of a `pr` part as `vt` indices (all of them, as its `n$` row counts them)"""
        rows = self.rows(part)
        if 'vt' not in rows:
            return []
        indices = crp_stream_indices(part['data'], part['num_data'], rows['vt'], 16)
        if indices is None:
            return []
        return [
            tuple(indices[c] for c in t)
            for t in crp_primitive_triangles(part['data']['primitive_type'], part['num_data'])
        ]

    def planes_zero(self, lod: int) -> bool:
        """Whether the level's `n$` planes are all zeros (the animated articles: the driver, the convertible top...)"""
        culling = self.level('CullingPart', lod)
        return culling is not None and all(p == _ZERO_PLANE for p in culling['data'])


def update_level_planes(parts: _Parts, lod: int, moved: Optional[set] = None):
    """The `n$` planes of the triangles of a level's `pr` parts (every one, or those on a vertex of `moved`) from the
    level's `vt` positions (CRP coordinates, before `rt`), unless the level's planes are all zeros, and the sphere of
    every `pr` part of the level. Changes the parts in place"""
    base = parts.level('VertexPart', lod)
    if base is None:
        return
    vertices = [_xyz(v['position']) for v in base['data']]
    culling = parts.level('CullingPart', lod)
    zero = parts.planes_zero(lod)
    sphere = crp_bounding_sphere(vertices)
    for part in parts.triangles(lod):
        part['data']['unk_floats'] = list(sphere)
        rows = parts.rows(part)
        if zero or culling is None or 'n$' not in rows:
            continue
        first = rows['n$']['offset'] // 16
        for k, triangle in enumerate(parts.part_triangles(part)):
            if first + k >= len(culling['data']) or any(v >= len(vertices) for v in triangle):
                continue
            if moved is not None and not moved.intersection(triangle):
                continue
            normal, threshold = crp_triangle_plane(*(vertices[v] for v in triangle))
            culling['data'][first + k] = {'normal': _point(normal), 'threshold': threshold}


def set_zones(zone_part: dict, zones: Dict[int, Optional[int]]):
    """A `zd` part's data from vertex -> zone (255 or None: in no zone): the zones in ascending order, their vertices
    ascending"""
    by_zone = defaultdict(list)
    for vertex, zone in zones.items():
        if zone is not None and zone != 255:
            by_zone[zone].append(vertex)
    records, indices = [], []
    for zone in sorted(by_zone):
        vertices = sorted(by_zone[zone])
        records.append({'zone': zone, 'num_vertices': len(vertices), 'first_index': len(indices)})
        indices.extend(vertices)
    zone_part['data'] = {'num_zones': len(records), 'zones': records, 'vertex_indices': indices}
    zone_part['unk1'] = len(records)


class Nfs5CarImport:
    """One import (module docstring): changes copies of the articles and common parts of `data` (never `data`
    itself), `result()` gives the new CRP data"""

    def __init__(self, block, data: dict, fresh_extra: dict, levels: Dict[Tuple[int, int], Level]):
        self.block = block
        self.data = data
        self.fresh_extra = fresh_extra
        self.levels = levels
        self.choice = block.field_blocks_map['parts'].child
        self.common_choice = block.field_blocks_map['common_parts'].child
        self.new = dict(data)
        self.new['articles'] = list(data['articles'])
        self.new['common_parts'] = list(data['common_parts'])
        self.copied_articles = set()
        self.changed = False
        # parts were added or removed: the parts' data is laid out again (`lay_out_parts`)
        self.restructured = False
        # the place in the file as read (16 x chunk + offset) the data of a new part goes after, by id(part)
        self.new_positions: Dict[int, int] = {}
        self.report: List[str] = []
        self.ignored: List[str] = []

    # helpers

    def article(self, i: int) -> dict:
        """The article's copy in the new data"""
        if i not in self.copied_articles:
            self.new['articles'][i] = deepcopy(self.data['articles'][i])
            self.copied_articles.add(i)
        self.changed = True
        return self.new['articles'][i]

    def parts(self, i: int) -> _Parts:
        """The parts of the article's copy, to change"""
        return _Parts(self.article(i), self.choice)

    def current_parts(self, i: int) -> _Parts:
        """The parts of the article in the new data, to read"""
        return _Parts(self.new['articles'][i], self.choice)

    def article_name(self, i: int) -> str:
        names = [p for p in self.current_parts(i).of('TextPart4') if p['identifier'] == 'emaN']
        return names[0]['data'] if names else f'article_{i}'

    def level_label(self, i: int, lod: int) -> str:
        return f'{self.article_name(i).strip()} #{i} LOD{lod}'

    def old_positions(self, i: int) -> Dict[int, int]:
        """part id -> the place of its data in the file as read (16 x chunk + offset) of article i's parts"""
        chunk = 1 + len(self.data['articles']) + len(self.data['common_parts'])
        chunk += sum(len(a['parts']) for a in self.data['articles'][:i])
        result = {}
        for part in self.data['articles'][i]['parts']:
            result[part_id(self.choice, part)] = 16 * chunk + part['data']['offset']
            chunk += 1
        return result

    # geometry

    def import_obj(self, obj_path: Optional[str], user_extra: dict):
        """The objects of the OBJ (None: the folder has none, only the levels' `rt` changes of `user_extra`)"""
        objects = read_obj(obj_path)[0] if obj_path else []
        by_key: Dict[tuple, List[ObjObject]] = defaultdict(list)
        unknown = []
        for o in objects:
            key = mesh_key(o.name)
            if key is None or (key[0], key[1]) not in self.levels:
                unknown.append(o.name)
            else:
                by_key[key].append(o)
        if unknown:
            raise SerializationException(
                f'{len(unknown)} objects of the OBJ are of no level of this model: {", ".join(unknown[:8])}'
                f'{"..." if len(unknown) > 8 else ""}. Name an object as the export does, '
                '<article>_a<article index>_LOD<level>_ai<frame>_<texture>'
            )
        user_zones = user_extra.get('nfs5DamageZones') or {}
        user_materials = user_extra.get('nfs5Materials') or {}
        fresh_zones = self.fresh_extra.get('nfs5DamageZones') or {}
        fresh_materials = self.fresh_extra.get('nfs5Materials') or {}
        transforms = self.changed_transforms(user_extra)
        # the levels without meshes (a glare article's): only their `rt`
        for i, by_lod in sorted(transforms.items()):
            for lod, matrix in sorted(by_lod.items()):
                if (i, lod) not in self.levels:
                    self.parts(i).level('TransformationPart', lod)['data'] = [float32(x) for x in matrix]
        in_place, rebuilt, missing, value_count = [], [], [], 0
        for (i, lod), level in sorted(self.levels.items()):
            user: Dict[Tuple[int, bool], Dict[str, ObjMesh]] = defaultdict(dict)
            names: Dict[Tuple[int, bool], Dict[str, str]] = defaultdict(dict)
            for (a, l, frame, texture, damaged), objs in by_key.items():
                if (a, l) == (i, lod):
                    user[(frame, damaged)][texture or 'untextured'] = ObjMesh(objs)
                    names[(frame, damaged)][texture or 'untextured'] = re.sub(r'\.\d+$', '', objs[0].name)
            if lod in transforms.get(i, {}):
                self.parts(i).level('TransformationPart', lod)['data'] = [float32(x) for x in transforms[i][lod]]
            if not user.get((0, False)):
                if obj_path:
                    missing.append(self.level_label(i, lod))
                if lod in transforms.get(i, {}):
                    self.update_level(level, {}, {}, every_vertex=True)
                continue
            base = {fresh.texture: fresh for fresh in level.base.values()}
            fresh_names = {t: m.sub_mesh.name for t, m in base.items()}
            materials_changed = any(
                name in user_materials and user_materials[name] != fresh_materials.get(name)
                for name in fresh_names.values()
            )
            same = (
                set(user[(0, False)]) == set(base)
                and not materials_changed
                and all(base[t].same_faces(m) for t, m in user[(0, False)].items())
                and all(
                    m.vertex_values(m.uvs, UV_TOLERANCE) is not None
                    and m.vertex_values(m.normals, NORMAL_TOLERANCE) is not None
                    for m in user[(0, False)].values()
                )
            )
            if same:
                zones = {
                    t: user_zones[name]
                    for t, name in fresh_names.items()
                    if name in user_zones and user_zones[name] != fresh_zones.get(name)
                }
                count = self.update_level(level, user, zones, every_vertex=lod in transforms.get(i, {}))
                if count:
                    in_place.append(self.level_label(i, lod))
                    value_count += count
            else:
                zones = {t: user_zones.get(name) for t, name in names[(0, False)].items()}
                materials = {t: user_materials.get(name) for t, name in names[(0, False)].items()}
                count = _LevelBuilder(self, level, user, zones, materials).build()
                rebuilt.append(f'{self.level_label(i, lod)} ({count} triangles)')
        if in_place:
            self.report.append(f'{len(in_place)} levels changed in place ({value_count} values): {_listed(in_place)}')
        if rebuilt:
            self.report.append(f'{len(rebuilt)} levels made again: {_listed(rebuilt)}')
        if missing:
            self.report.append(f'{len(missing)} levels not in the OBJ kept: {_listed(missing, 4)}')

    def update_level(self, level: Level, user, zones: Dict[str, list], every_vertex: bool) -> int:
        """A level whose objects keep their faces changed in place (module docstring). `every_vertex`: its `rt`
        changed, every vertex, normal and dent is stored again through it (as the OBJ has it, else as exported). The
        count of values changed"""
        i, lod = level.article, level.lod
        # new positions (export axes) by (frame, damaged) and `vt` index; normals by `vt` index; UVs by `vu` index
        positions: Dict[Tuple[int, bool], Dict[int, list]] = defaultdict(dict)
        normals: Dict[int, list] = {}
        uvs: Dict[int, tuple] = {}
        new_zones: Dict[int, int] = {}
        for key, meshes in level.meshes.items():
            for fresh in meshes.values():
                mesh = user.get(key, {}).get(fresh.texture)
                if mesh is not None and not fresh.same_faces(mesh):
                    self.ignored.append(f"{fresh.sub_mesh.name} (not the faces of its level's first frame)")
                    mesh = None
                target = positions[key]
                fresh_vertices = fresh.sub_mesh.vertices
                fresh_normals = fresh.sub_mesh.vertex_normals
                # a moved copy of a vertex wins over one not moved
                if mesh is not None:
                    for j, s in enumerate(fresh.sources):
                        if not _close(mesh.positions[j], fresh_vertices[j], POSITION_TOLERANCE):
                            target.setdefault(s, list(mesh.positions[j]))
                if every_vertex:
                    for j, s in enumerate(fresh.sources):
                        target.setdefault(s, list(fresh_vertices[j]))
                if key != (0, False):
                    continue
                vertex_normals = mesh.vertex_values(mesh.normals, NORMAL_TOLERANCE) if mesh is not None else None
                vertex_uvs = mesh.vertex_values(mesh.uvs, UV_TOLERANCE) if mesh is not None else None
                for j, s in enumerate(fresh.sources):
                    if fresh_normals and vertex_normals is not None and vertex_normals[j] is not None:
                        if not _close(vertex_normals[j], fresh_normals[j], NORMAL_TOLERANCE):
                            normals.setdefault(s, list(vertex_normals[j]))
                    u, uv = fresh.uv_sources[j], vertex_uvs[j] if vertex_uvs is not None else None
                    if u is not None and uv is not None:
                        fresh_uv = fresh.sub_mesh.vertex_uvs[j]
                        if not _close(uv, (fresh_uv[0], 1 - fresh_uv[1]), UV_TOLERANCE):
                            uvs.setdefault(u, uv)
                if every_vertex and fresh_normals:
                    for j, s in enumerate(fresh.sources):
                        normals.setdefault(s, list(fresh_normals[j]))
                corner_zones = zones.get(fresh.texture)
                if mesh is not None and corner_zones is not None and len(corner_zones) == mesh.num_corners:
                    k = 0
                    for face in mesh.faces:
                        for vertex in face:
                            new_zones[fresh.sources[vertex]] = corner_zones[k]
                            k += 1
        dents = positions.pop((0, True), {})
        if every_vertex:
            # a dent keeps its offset in export axes when the rt changes
            for texture, fresh in level.meshes.get((0, True), {}).items():
                base = level.base.get(texture)
                for j, s in enumerate(fresh.sources):
                    if s not in dents and base is not None:
                        delta = [a - b for a, b in zip(fresh.sub_mesh.vertices[j], base.sub_mesh.vertices[j])]
                        dents[s] = [
                            b + d for b, d in zip(positions[(0, False)].get(s, base.sub_mesh.vertices[j]), delta)
                        ]
        if not (any(positions.values()) or normals or uvs or dents or new_zones):
            return 0
        parts = self.parts(i)
        matrix = parts.matrix(lod)

        def local(p):
            return _crp(p) if matrix is None else crp_inverse_transform_point(matrix, _crp(p))

        count = 0
        for (frame, _), moved in positions.items():
            part = parts.level('VertexPart', lod, frame)
            for s, p in moved.items():
                part['data'][s]['position'] = _point(local(p))
            count += len(moved)
        normal_part = parts.level('NormalPart', lod)
        if normal_part is not None:
            for s, n in normals.items():
                normal = _crp(n) if matrix is None else crp_inverse_transform_normal(matrix, _crp(n))
                normal_part['data'][s]['normal'] = _point(normal)
            count += len(normals)
        read_matrix = _Parts(self.data['articles'][i], self.choice).matrix(lod)
        if every_vertex and matrix is not None and read_matrix is not None and read_matrix != matrix:
            # the normals of the other animation frames (the OBJ has none of them) turned into the new `rt`'s space
            for frame in parts.frames(lod):
                frame_part = parts.level('NormalPart', lod, frame) if frame != 0 else None
                if frame_part is None:
                    continue
                for record in frame_part['data']:
                    exported = crp_transform_normals([_xyz(record['normal'])], read_matrix)[0]
                    record['normal'] = _point(crp_inverse_transform_normal(matrix, exported))
                count += len(frame_part['data'])
        uv_part = parts.level('UVPart', lod)
        if uv_part is not None:
            for u, (uu, vv) in uvs.items():
                uv_part['data'][u] = {'u': float32(uu), 'v': float32(1 - vv)}
            count += len(uvs)
        damaged_part = parts.level('VertexPart', lod, 0, 8)
        if damaged_part is not None and dents:
            base_part = parts.level('VertexPart', lod)
            for s, p in dents.items():
                damaged_part['data'][s]['position'] = _point(
                    [a - b for a, b in zip(local(p), _xyz(base_part['data'][s]['position']))]
                )
            count += len(dents)
        if new_zones:
            zone_part = parts.zones(lod)
            if zone_part is None:
                self.ignored.append(f'nfs5DamageZones of {self.level_label(i, lod)} (the level has no damage zones)')
            else:
                zones_now = nfs5_damage_zones(zone_part['data'])
                if any(zones_now.get(v, 255) != z for v, z in new_zones.items()):
                    zones_now.update(new_zones)
                    set_zones(zone_part, zones_now)
                    count += len(new_zones)
        if positions.get((0, False)):
            update_level_planes(parts, lod, None if every_vertex else set(positions[(0, False)]))
        return count

    def changed_transforms(self, user_extra: dict) -> Dict[int, Dict[int, List[float]]]:
        """article -> level -> the `rt` of `nfs5Car.articles[].transforms` that differs from the export's"""
        result = defaultdict(dict)
        user_articles = (user_extra.get('nfs5Car') or {}).get('articles') or []
        fresh_articles = (self.fresh_extra.get('nfs5Car') or {}).get('articles') or []
        for user, fresh in zip(user_articles, fresh_articles):
            for lod, matrix in (user.get('transforms') or {}).items():
                old = (fresh.get('transforms') or {}).get(lod)
                if old is not None and matrix != old and isinstance(matrix, list) and len(matrix) == 16:
                    result[fresh['index']][int(lod)] = [float(x) for x in matrix]
        return result

    # nfs5Car: articles, materials

    def import_articles(self, user_car: dict, fresh_car: dict):
        user_articles = user_car.get('articles') or []
        fresh_articles = fresh_car.get('articles') or []
        if len(user_articles) != len(fresh_articles):
            self.ignored.append('nfs5Car.articles added or removed')
        changed = []
        for user, fresh in zip(user_articles, fresh_articles):
            if user == fresh:
                continue
            i = fresh['index']
            values = []
            for key in _ARTICLE_DERIVED:
                if user.get(key) != fresh.get(key):
                    self.ignored.append(f'nfs5Car.articles[{i}].{key} (made from the geometry)')
            for key in [*_ARTICLE_FIELDS, *_ARTICLE_FLAGS, *_ARTICLE_TAG_BYTES]:
                if key not in fresh or user.get(key) is None or user.get(key) == fresh.get(key):
                    continue
                base = self.parts(i).of('CrpBasePart')[0]['data']
                if key in _ARTICLE_TAG_BYTES:
                    tag = bytearray(base['tag'])
                    tag[_ARTICLE_TAG_BYTES[key]] = int(user[key]) & 0xFF
                    base['tag'] = bytes(tag)
                elif key in _ARTICLE_FLAGS:
                    base[_ARTICLE_FLAGS[key]] = 1 if user[key] else 0
                else:
                    base[_ARTICLE_FIELDS[key]] = int(user[key])
                values.append(key)
            if user.get('name') is not None and user['name'] != fresh.get('name'):
                names = [p for p in self.parts(i).of('TextPart4') if p['identifier'] == 'emaN']
                if names:
                    names[0]['data'] = str(user['name'])
                    values.append('name')
            # a missing key keeps the glares, as a missing key of every other value
            if 'glares' in user and (user.get('glares') or []) != (fresh.get('glares') or []):
                if self.import_glares(i, user.get('glares') or []):
                    values.append('glares')
            if user.get('transforms') != fresh.get('transforms'):
                values.append('transforms')
            if values:
                changed.append(f'{self.article_name(i).strip()} #{i} ({", ".join(values)})')
        if changed:
            self.report.append(f'Articles: {_listed(changed)}')

    def import_glares(self, i: int, glares: List[dict]) -> bool:
        """The effect parts of type 5 of an article from `nfs5Car` glares: their values; glares past the article's
        added (copies of its last one), the article's past the glares removed"""
        effect_choice = self.choice.get_choice_index_by_class_name('EffectPart')
        if not any(p['data']['unk0'] == 5 for p in self.current_parts(i).of('EffectPart')):
            self.ignored.append(f'glares of {self.article_name(i).strip()} #{i} (the article has none)')
            return False
        article_parts = self.article(i)['parts']
        current = [p for p in article_parts if p['choice_index'] == effect_choice and p['data']['data']['unk0'] == 5]
        # the glare the added ones copy, their data after its data in the file
        source = current[-1]
        after = self.old_positions(i)[part_id(self.choice, source)] + 1
        for k, glare in enumerate(glares):
            if k >= len(current):
                part = deepcopy(source)
                frames = [
                    p['data']['part_info']['animation_index']
                    for p in article_parts
                    if p['choice_index'] == effect_choice
                ]
                part['data']['part_info'] = {**part['data']['part_info'], 'animation_index': max(frames) + 1}
                self.new_positions[id(part)] = after
                article_parts.append(part)
                current.append(part)
                self.restructured = True
            effect = current[k]['data']['data']
            for key in ('position', 'width', 'height', 'depth'):
                if glare.get(key) is not None:
                    effect[key] = _point(glare[key])
            for key, field in (('glowColor', 'glow_color'), ('sourceColor', 'source_color')):
                if glare.get(key) is not None:
                    effect[field] = int(glare[key]) & 0xFFFFFFFF
            if glare.get('mirrored') is not None:
                effect['mirror'] = (effect['mirror'] | 8) if glare['mirrored'] else (effect['mirror'] & ~8)
            for key, field in (('mirrorLight', 'mirror_light'), ('type', 'glare_type')):
                if glare.get(key) is not None:
                    effect[field] = int(glare[key]) & 0xFF
            if glare.get('nightFlare') is not None:
                effect['night_flare'] = 1 if glare['nightFlare'] else 0
        for part in current[len(glares) :]:
            article_parts.remove(part)
            self.restructured = True
        return True

    def import_materials(self, user_car: dict, fresh_car: dict):
        material_choice = self.common_choice.get_choice_index_by_class_name('MaterialPart')
        data_block = self.common_choice.possible_blocks[material_choice].field_blocks_map['data']
        fresh_by_index = {m['index']: m for m in fresh_car.get('materials') or []}
        methods = nfs5_render_methods(self.data['common_parts'])
        changed = []
        for user in user_car.get('materials') or []:
            fresh = fresh_by_index.get(user.get('index'))
            if fresh is None or user == fresh:
                continue
            k = next(
                (
                    k
                    for k, p in enumerate(self.new['common_parts'])
                    if p['choice_index'] == material_choice and p['data']['idx'] == fresh['index']
                ),
                None,
            )
            if k is None:
                continue
            part = deepcopy(self.new['common_parts'][k])
            values = []
            method = user.get('method')
            if method is not None and method != fresh['method'] and method not in methods:
                self.ignored.append(
                    f'nfs5Car.materials[{fresh["index"]}].method {method!r} (not a render method of the car)'
                )
            elif method is not None and method != fresh['method'] and len(str(method)) > 15:
                self.ignored.append(
                    f'nfs5Car.materials[{fresh["index"]}].method {method!r} (longer than 15 characters)'
                )
            elif method is not None and method != fresh['method']:
                rest = part['data']['data']['desc'].split('\x00', 1)
                desc = str(user['method']) + ('\x00' + rest[1] if len(rest) > 1 else '')
                part['data']['data']['desc'] = desc.ljust(16, '\x00')[:16]
                values.append('method')
            if user.get('page') is not None and user['page'] != fresh['page']:
                part['data']['data']['tex_page_index'] = int(user['page'])
                values.append('page')
            method = methods.get(part['data']['data']['desc'].split('\x00')[0])
            for layer, layer_type in (('specular', NFS5_LAYER_SPECULAR_TEXTURE), ('skyMap', NFS5_LAYER_SKY_MAP)):
                old, new = fresh.get(layer), user.get(layer)
                if not old or not new:
                    continue
                if new.get('param') is not None and new['param'] != old['param']:
                    raw = bytearray(data_block.pack(part['data']['data']))
                    keys = nfs5_layer_parameter_keys(method, layer_type) if method else []
                    if nfs5_set_material_float(raw, keys, float(new['param'])):
                        part['data']['data'] = data_block.unpack_from_bytes(bytes(raw))
                        values.append(f'{layer}.param')
                    else:
                        self.ignored.append(f'nfs5Car.materials[{fresh["index"]}].{layer}.param (no such parameter)')
                if new.get('passes') != old.get('passes'):
                    self.ignored.append(f'nfs5Car.materials[{fresh["index"]}].{layer}.passes (of the render method)')
            if values:
                self.new['common_parts'][k] = part
                self.changed = True
                changed.append(f'{fresh["index"]} ({", ".join(values)})')
        if changed:
            self.report.append(f'Materials: {_listed(changed)}')

    def compare_derived(self, user_car: dict, fresh_car: dict, keys):
        for key in keys:
            if key in user_car and user_car.get(key) != fresh_car.get(key):
                self.ignored.append(f'nfs5Car.{key} (made from other data)')

    # the result

    def lay_out_parts(self):
        """After articles' parts were added or removed: each article's parts sorted by id (the game's search needs
        it), the `offset` of every part set so that `CrpGeometry.write` keeps the order of the data in the file (a
        part keeps the place of its data as read, a new part takes `new_positions`) and data read at a 4 KB boundary
        starts at one again: the places move by whole 4 KB pages when the chunks grow, else stay (`write` lays the
        data out after the chunks in their order)"""
        if not self.restructured:
            return
        num_articles, num_common = len(self.data['articles']), len(self.data['common_parts'])
        old_total = 1 + num_articles + num_common + sum(len(a['parts']) for a in self.data['articles'])
        new_total = 1 + num_articles + num_common + sum(len(a['parts']) for a in self.new['articles'])
        shift = max(0, -(-16 * (new_total - old_total) // CRP_PAGE) * CRP_PAGE)
        if shift:
            for k, part in enumerate(self.new['common_parts']):
                self.new['common_parts'][k] = {
                    **part,
                    'data': {**part['data'], 'offset': part['data']['offset'] + shift},
                }
        chunk = 1 + num_articles + num_common
        for i in range(num_articles):
            if i in self.copied_articles:
                self.new['articles'][i]['parts'].sort(key=lambda p: part_id(self.choice, p))
            positions = self.old_positions(i)
            offsets = []
            for part in self.new['articles'][i]['parts']:
                position = self.new_positions.get(id(part), positions.get(part_id(self.choice, part)))
                offsets.append(position + shift - 16 * chunk)
                chunk += 1
            if any(part['data']['offset'] != o for part, o in zip(self.new['articles'][i]['parts'], offsets)):
                for part, offset in zip(self.article(i)['parts'], offsets):
                    part['data']['offset'] = offset

    def result(self) -> dict:
        """The new CRP data, written and read back (counts, lengths and offsets as saved; the check that it can be
        written), the parts as read kept (the GUI's data has none: `CrpGeometry.write` writes the articles')"""
        if not self.changed:
            # a copy: the caller replaces the loaded data's values with these
            return dict(self.data)
        self.lay_out_parts()
        raw = self.block.pack(self.new)
        result = self.block.unpack(ReadContext(BytesIO(raw), read_bytes_amount=len(raw)), read_bytes_amount=len(raw))
        result['parts'] = self.data['parts']
        return result


def _listed(items: List[str], limit: int = 6) -> str:
    return ', '.join(items[:limit]) + ('...' if len(items) > limit else '')


class _Window:
    """The entries of one stream (vertices or texture coordinates) a `pr` part uses: its index table holds bytes, the
    row's offset its first entry, so they lie within 256 of each other"""

    def __init__(self):
        self.low: Optional[int] = None
        self.high: Optional[int] = None

    def fits(self, index: int) -> bool:
        low = index if self.low is None else min(self.low, index)
        high = index if self.high is None else max(self.high, index)
        return high - low <= 255

    def add(self, index: int):
        self.low = index if self.low is None else min(self.low, index)
        self.high = index if self.high is None else max(self.high, index)

    def copy(self) -> '_Window':
        window = _Window()
        window.low, window.high = self.low, self.high
        return window


class _Stream:
    """Entries by key (a vertex's position and normal; texture coordinates) and their copies: a part uses a copy within
    its window, else a new one at the end"""

    def __init__(self):
        self.keys: List[Any] = []
        self.copies: Dict[Any, List[int]] = defaultdict(list)

    def pick(self, key, window: _Window, pending: List[Tuple[Any, int]], reuse: bool = True) -> Optional[int]:
        """The entry of a key for a part's window: one picked for the triangle, a copy (`reuse`), else a new one;
        None when none fits"""
        for pending_key, index in pending:
            if pending_key == key:
                return index
        for index in reversed(self.copies.get(key, []) if reuse else []):
            if window.fits(index):
                return index
        index = len(self.keys) + len(pending)
        if not window.fits(index):
            return None
        pending.append((key, index))
        return index

    def commit(self, pending: List[Tuple[Any, int]]):
        for key, index in pending:
            self.keys.append(key)
            self.copies[key].append(index)


def _most_used(materials) -> Optional[int]:
    """The material most of `materials` (None: no face's) are, None without any"""
    counts = Counter(m for m in materials if m is not None)
    return counts.most_common(1)[0][0] if counts else None


class _LevelBuilder:
    """A level made again from its objects (module docstring)"""

    def __init__(self, owner: Nfs5CarImport, level: Level, user, zones, materials):
        self.owner = owner
        self.level = level
        self.user = user
        self.zones = zones
        self.materials = materials
        self.i, self.lod = level.article, level.lod
        self.old = owner.current_parts(self.i)
        # the most used material of a texture: of the level's own faces on it, of the model's faces on it
        self.own_materials: Dict[str, Optional[int]] = {}
        self.model_materials: Dict[str, Optional[int]] = {}

    def face_material(self, texture: str, face_texture: Optional[str], corner_material: Optional[int]) -> int:
        fresh_textures = self.owner.fresh_extra.get('nfs5MaterialTextures') or {}
        target = face_texture or texture
        if corner_material is not None and (fresh_textures.get(str(corner_material)) or 'untextured') == target:
            return corner_material
        if target == texture:
            if texture not in self.own_materials:
                own = next((m for m in self.level.base.values() if m.texture == texture), None)
                self.own_materials[texture] = _most_used(own.face_materials if own is not None else [])
            if self.own_materials[texture] is not None:
                return self.own_materials[texture]
        if target not in self.model_materials:
            self.model_materials[target] = _most_used(
                m
                for level in self.owner.levels.values()
                for fresh in level.base.values()
                if fresh.texture == target
                for m in fresh.face_materials
            )
        if self.model_materials[target] is None:
            raise SerializationException(
                f'Faces of {self.owner.level_label(self.i, self.lod)} are on "{target}", which no material of the '
                'model draws: put them on a material of the MTL'
            )
        return self.model_materials[target]

    def template(self, material: int) -> dict:
        """The `pr` part the new parts of a material copy their flags and rows from (module docstring)"""
        level_parts = self.old.triangles(self.lod)
        candidates = [p for p in level_parts if p['data']['material_index'] == material]
        candidates += [p for p in self.old.of('TrianglePart') if p['data']['material_index'] == material]
        return (candidates or level_parts)[0]

    def build(self) -> int:
        """Makes the level again in the article's copy; the count of its triangles"""
        lod = self.lod
        matrix = self.old.matrix(lod)

        def local_point(p):
            return _crp(p) if matrix is None else crp_inverse_transform_point(matrix, _crp(p))

        def local_normal(n):
            return _crp(n) if matrix is None else crp_inverse_transform_normal(matrix, _crp(n))

        # the triangles by material, 3 corners each: (vertex key (position, normal), UV, (texture, OBJ vertex), zone)
        groups: Dict[int, list] = defaultdict(list)
        for texture, mesh in self.user[(0, False)].items():
            corner_zones = self.zones.get(texture)
            if corner_zones is not None and len(corner_zones) != mesh.num_corners:
                corner_zones = None
            corner_materials = self.materials.get(texture)
            if corner_materials is not None and len(corner_materials) != mesh.num_corners:
                corner_materials = None
            k = 0
            for f, face in enumerate(mesh.faces):
                material = self.face_material(
                    texture, mesh.materials[f], corner_materials[k] if corner_materials is not None else None
                )
                corners = []
                for c, vertex in enumerate(face):
                    position = tuple(float32(x) for x in local_point(mesh.positions[vertex]))
                    normals, uvs = mesh.normals[f], mesh.uvs[f]
                    normal = tuple(float32(x) for x in local_normal(normals[c])) if normals is not None else None
                    uv = (float32(uvs[c][0]), float32(1 - uvs[c][1])) if uvs is not None else (0.0, 0.0)
                    zone = corner_zones[k + c] if corner_zones is not None else None
                    corners.append(((position, normal), uv, (texture, vertex), zone))
                k += len(face)
                for t in range(1, len(corners) - 1):
                    triangle = (corners[0], corners[t], corners[t + 1])
                    # as the export: no triangle repeating a position
                    if len({corner[0][0] for corner in triangle}) == 3:
                        groups[material].append(triangle)
        # the materials in the order of the level's parts, then the others
        order = [p['data']['material_index'] for p in self.old.triangles(lod)]
        materials = [m for m in dict.fromkeys(order) if m in groups] + [m for m in groups if m not in order]

        vertices, uvs = _Stream(), _Stream()
        # per new vertex: (texture, OBJ vertex) of the corner that made it; zones of the corners
        sources: List[Optional[Tuple[str, int]]] = []
        corner_zones: Dict[int, int] = {}
        new_parts = []
        for material in materials:
            template = self.template(material)
            has_uvs = 'uv' in self.old.rows(template)
            corners, vertex_window, uv_window = [], _Window(), _Window()

            def resolve(triangle, reuse: bool):
                """The entries of the triangle's corners in the part (`reuse`: copies made before when they fit),
                with the part's windows taking them; None when they do not fit"""
                vertex_taken, uv_taken = vertex_window.copy(), uv_window.copy()
                pending_vertices, pending_uvs, resolved = [], [], []
                for vertex_key, uv, source, zone in triangle:
                    v = vertices.pick(vertex_key, vertex_taken, pending_vertices, reuse)
                    u = uvs.pick(uv, uv_taken, pending_uvs, reuse) if has_uvs else 0
                    if v is None or u is None:
                        return None
                    vertex_taken.add(v)
                    if has_uvs:
                        uv_taken.add(u)
                    resolved.append((v, u, source, zone))
                return resolved, pending_vertices, pending_uvs, vertex_taken, uv_taken

            for triangle in groups[material]:
                found = resolve(triangle, True)
                if found is None:
                    # the part is full: the triangle starts the next one, with new copies of its corners if need be
                    if corners:
                        new_parts.append((material, template, corners))
                    corners, vertex_window, uv_window = [], _Window(), _Window()
                    found = resolve(triangle, True) or resolve(triangle, False)
                resolved, pending_vertices, pending_uvs, vertex_window, uv_window = found
                vertices.commit(pending_vertices)
                uvs.commit(pending_uvs)
                for v, u, source, zone in resolved:
                    if v >= len(sources):
                        sources.extend([None] * (v + 1 - len(sources)))
                        sources[v] = source
                    if zone is not None:
                        corner_zones.setdefault(v, zone)
                    corners.append((v, u))
            if corners:
                new_parts.append((material, template, corners))

        positions = [list(key[0]) for key in vertices.keys]
        normals = self.normals(vertices.keys, new_parts)
        self.replace_parts(
            new_parts, positions, normals, [list(key) for key in uvs.keys], sources, corner_zones, matrix
        )
        return sum(len(c) // 3 for _, _, c in new_parts)

    @staticmethod
    def normals(keys: list, new_parts) -> List[List[float]]:
        """The normal of each vertex: its key's, else the area-weighted mean of its key's triangles' (c - a) x (b - a)
        (the side of the `n$` planes and the game's normals), over the level: the copies of a vertex in the windows of
        several triangle parts get one normal"""
        sums = defaultdict(lambda: [0.0, 0.0, 0.0])
        for _, _, corners in new_parts:
            for t in range(0, len(corners), 3):
                n = crp_triangle_cross(*(keys[corners[t + k][0]][0] for k in range(3)))
                for k in range(3):
                    total = sums[keys[corners[t + k][0]]]
                    for q in range(3):
                        total[q] += n[q]
        result = []
        for key in keys:
            normal = key[1]
            if normal is None:
                n = sums[key]
                length = math.sqrt(sum(x * x for x in n)) or 1
                normal = [x / length for x in n]
            result.append(list(normal))
        return result

    def matching_objects(self) -> Dict[Tuple[int, bool], Dict[str, ObjMesh]]:
        """The frames' and damaged objects of the level with the faces of its first frame's objects"""
        base = self.user[(0, False)]
        return {
            key: meshes
            for key, meshes in self.user.items()
            if key != (0, False)
            and set(meshes) == set(base)
            and all(
                len(meshes[t].positions) == len(base[t].positions) and meshes[t].faces == base[t].faces for t in base
            )
        }

    def replace_parts(self, new_parts, positions, normals, uvs, sources, corner_zones, matrix):
        """The level's parts in the article's copy replaced by the new ones"""
        owner, lod = self.owner, self.lod
        old = self.old
        # the level as it was in the space of the new `rt` (`matrix`), the `rt` read when the import changes it
        read_matrix = _Parts(owner.data['articles'][self.i], owner.choice).matrix(lod)
        if read_matrix is None or matrix is None or read_matrix == matrix:
            to_new = _xyz
        else:

            def to_new(point) -> List[float]:
                return crp_inverse_transform_point(matrix, crp_transform_point(read_matrix, _xyz(point)))

        old_base = np.array([to_new(v['position']) for v in old.level('VertexPart', lod)['data']], dtype=float)
        old_frames = {
            frame: [to_new(v['position']) for v in old.level('VertexPart', lod, frame)['data']]
            for frame in old.frames(lod)
            if frame != 0
        }
        old_damaged = old.level('VertexPart', lod, 0, 8)
        origin = to_new({'x': 0.0, 'y': 0.0, 'z': 0.0})
        old_zone_part = old.zones(lod)
        old_zones = nfs5_damage_zones(old_zone_part['data']) if old_zone_part is not None else {}
        zero_planes = old.planes_zero(lod)
        # the nearest vertex of the level as it was, for the frames, dents and zones without objects of their own
        nearest = (
            [int(np.argmin(np.sum((old_base - np.array(p)) ** 2, axis=1))) for p in positions]
            if len(old_base)
            else None
        )
        user = self.matching_objects()

        def user_position(key: Tuple[int, bool], v: int) -> Optional[List[float]]:
            if key not in user or v >= len(sources) or sources[v] is None:
                return None
            texture, vertex = sources[v]
            p = user[key][texture].positions[vertex]
            return _crp(p) if matrix is None else crp_inverse_transform_point(matrix, _crp(p))

        parts = owner.parts(self.i)
        article_parts = parts.article['parts']
        kinds = ('VertexPart', 'NormalPart', 'UVPart', 'TrianglePart', 'CullingPart', 'CrpDamageZonesPart')
        kind_of = {parts.index(k): k for k in kinds}

        def of_level(p) -> bool:
            kind = kind_of.get(p['choice_index'])
            if kind is None:
                return False
            return (p['data']['idx'] if kind == 'CrpDamageZonesPart' else p['data']['part_info']['lod']) == lod

        removed = [p for p in article_parts if of_level(p)]
        old_positions = owner.old_positions(self.i)
        removed_positions = {id(p): old_positions[part_id(owner.choice, p)] for p in removed}
        first = min(removed_positions.values())

        def like(kind: str) -> Optional[dict]:
            return next((p for p in removed if kind_of[p['choice_index']] == kind), None)

        added = []

        def add(kind: str, part_info: Optional[dict], values, template: Optional[dict] = None) -> dict:
            """A new part of the level; its info byte the template's (a `pr` part's data), else the replaced part's of
            its kind, else 3, with the level in bits 3..6 (`_LEVEL_BITS`: every level part of the game files has it
            there, a template may be of another level)"""
            data = parts.choice.possible_blocks[parts.index(kind)].new_data()
            source = template if template is not None else (like(kind) or {}).get('data')
            data['unk0'] = (source['unk0'] & ~_LEVEL_BITS if source is not None else 3) | (lod << 3)
            if part_info is not None:
                data['part_info'] = part_info
            else:
                data['idx'] = lod
            data['data'] = values
            part = {'choice_index': parts.index(kind), 'data': data}
            same_kind = [removed_positions[id(p)] for p in removed if kind_of[p['choice_index']] == kind]
            # a part of an id the article had keeps its data's place (`lay_out_parts`), another goes after its kind's
            owner.new_positions[id(part)] = (max(same_kind) if same_kind else first) + 1
            if part_id(owner.choice, part) in {part_id(owner.choice, p) for p in removed}:
                del owner.new_positions[id(part)]
            added.append(part)
            return part

        info = {'damage': 0, 'animation_index': 0, 'lod': lod}
        for frame in sorted(old_frames):
            values = []
            for v, p in enumerate(positions):
                own = user_position((frame, False), v)
                if own is None and nearest is not None:
                    n = nearest[v]
                    own = [p[k] + old_frames[frame][n][k] - old_base[n][k] for k in range(3)]
                values.append({'position': _point(own or p), 'unk': 1.0})
            add('VertexPart', {**info, 'animation_index': frame}, values)
        add('VertexPart', dict(info), [{'position': _point(p), 'unk': 1.0} for p in positions])
        if old_damaged is not None:
            values = []
            for v, p in enumerate(positions):
                own = user_position((0, True), v)
                if own is not None:
                    offset = [own[k] - p[k] for k in range(3)]
                elif nearest is not None:
                    # an offset: turned as the vertices
                    dent = to_new(old_damaged['data'][nearest[v]]['position'])
                    offset = [dent[k] - origin[k] for k in range(3)]
                else:
                    offset = [0.0, 0.0, 0.0]
                values.append({'position': _point(offset), 'unk': 0.0})
            add('VertexPart', {**info, 'damage': 8}, values)
        templates = [template for _, template, _ in new_parts]
        if like('NormalPart') is not None or any('nm' in old.rows(t) for t in templates):
            # the other animation frames' normals: the nearest vertex's as the level was (the OBJ has none of them),
            # turned into the new `rt`'s space
            for frame in sorted(old_frames):
                old_normals = old.level('NormalPart', lod, frame)
                if old_normals is None:
                    continue
                values = []
                for v, n in enumerate(normals):
                    if nearest is not None and nearest[v] < len(old_normals['data']):
                        n = _xyz(old_normals['data'][nearest[v]]['normal'])
                        if to_new is not _xyz:
                            n = crp_inverse_transform_normal(matrix, crp_transform_normals([n], read_matrix)[0])
                    values.append({'normal': _point(n), 'unk': 0.0})
                add('NormalPart', {**info, 'animation_index': frame}, values)
            add('NormalPart', dict(info), [{'normal': _point(n), 'unk': 0.0} for n in normals])
        if like('UVPart') is not None or any('uv' in old.rows(t) for t in templates):
            add('UVPart', dict(info), [{'u': u, 'v': v} for u, v in uvs])
        if like('CrpDamageZonesPart') is not None:
            zones = {}
            for v in range(len(positions)):
                zones[v] = corner_zones[v] if v in corner_zones else (old_zones.get(nearest[v]) if nearest else None)
            part = add('CrpDamageZonesPart', None, None)
            set_zones(part['data'], zones)
        sphere = crp_bounding_sphere(positions)
        planes = []
        for n, (material, template, corners) in enumerate(new_parts):
            triangle_data = deepcopy(template['data'])
            streams = old.row_streams(template)
            vertex_indices = [v for v, _ in corners]
            uv_indices = [u for _, u in corners]
            low_v, high_v = min(vertex_indices), max(vertex_indices)
            low_u, high_u = min(uv_indices), max(uv_indices)
            for stream, row in zip(streams, triangle_data['info_rows']):
                row_data = row['data']
                row_data['level_index'] = lod
                if stream == 'n$':
                    row_data.update(offset=16 * len(planes), length_used=16 * (len(corners) // 3), index_stream=0xFFFF)
                elif stream in ('vt', 'nm'):
                    row_data.update(offset=16 * low_v, length_used=16 * (high_v - low_v + 1), index_stream=0)
                elif stream == 'uv':
                    row_data.update(offset=8 * low_u, length_used=8 * (high_u - low_u + 1), index_stream=1)
            triangle_data.update(
                primitive_type=3,
                material_index=material,
                unk_floats=list(sphere),
                num_info_rows=len(triangle_data['info_rows']),
                index_rows=[{'idx': 1, 'identifier': 'vI', 'offset': 0}],
                index_table=[v - low_v for v in vertex_indices],
                uv_index_table=[],
            )
            if 'uv' in streams:
                triangle_data['index_rows'].append({'idx': 1, 'identifier': 'uI', 'offset': len(corners)})
                triangle_data['uv_index_table'] = [u - low_u for u in uv_indices]
            triangle_data['num_index_rows'] = len(triangle_data['index_rows'])
            part = add('TrianglePart', {'lod': lod, 'unk': n >> 4, 'part_index': n & 15}, triangle_data, template)
            part['data']['num_data'] = len(corners)
            if 'n$' in streams:
                for t in range(0, len(corners), 3):
                    if zero_planes:
                        planes.append(deepcopy(_ZERO_PLANE))
                    else:
                        normal, threshold = crp_triangle_plane(*(positions[corners[t + k][0]] for k in range(3)))
                        planes.append({'normal': _point(normal), 'threshold': threshold})
        if planes:
            add('CullingPart', dict(info), planes)
        for p in removed:
            article_parts.remove(p)
        article_parts.extend(added)
        owner.restructured = True


def read_extra(folder: str) -> dict:
    """The folder's `geometry_extra.json`, {} without one"""
    path = os.path.join(folder, 'geometry_extra.json')
    if not os.path.isfile(path):
        return {}
    with open(path, encoding='utf-8') as f:
        try:
            return json.load(f)
        except ValueError as ex:
            raise SerializationException(f'geometry_extra.json is not valid JSON: {ex}')


def _content(path: str):
    """What a file of the export holds, to compare: an image's size and RGBA texels, else its bytes"""
    from PIL import Image

    if path.lower().endswith('.png'):
        with Image.open(path) as image:
            return image.size, image.convert('RGBA').tobytes()
    with open(path, 'rb') as f:
        return f.read()


def changed_files(folder: str, fresh_folder: str) -> List[str]:
    """The files of `folder` (names, not in subfolders) that the export does not write the same, new ones too"""
    if not os.path.isdir(folder):
        return []
    result = []
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        fresh = os.path.join(fresh_folder, name)
        try:
            if not os.path.isfile(fresh) or _content(path) != _content(fresh):
                result.append(name)
        except OSError:
            result.append(name)
    return result


_PAGE_FILE = re.compile(r'page_(\d+)(?:_alpha)?\.png$')


def _alpha_edited(user, user_texels: np.ndarray, fresh_texels: np.ndarray) -> bool:
    """Whether an edited image or page (`user`, its RGBA texels) changes the alpha, the paint bands: not when it was
    saved without alpha, or with every texel opaque where the export's (`fresh_texels`) is not (an editor dropping
    it)"""
    if 'A' not in user.getbands() and 'transparency' not in user.info:
        return False
    return not ((user_texels[..., 3] == 255).all() and not (fresh_texels[..., 3] == 255).all())


class TextureImport:
    """The images of the export's `assets/` folder that differ from the export as made now, put into the files holding
    them: the images of the CRP's FSH parts (`<FSH part idx>/<image>.png`; a file of no image of the part is not
    imported: the .tpg and the images' atlas positions place them), the texels changed on a texture page
    (`page_<n>[_alpha].png`) into the image drawn there in the race (`CrpGeometrySerializer.page_sources`: of the CRP or
    of a global file such as shadow.fsh), `specular/<name>.png` into carcmn.fsh, `glare/<name>.png` into
    `GameData/Render/common.fsh`. Each file's images go through its SHPI import (`ShpiArchiveSerializer.deserialize`:
    the pixels in the image's format)"""

    def __init__(self, owner: Nfs5CarImport, id: str, page_sources: Dict[int, list]):
        from resources.eac.archives import ShpiBlock

        self.owner = owner
        self.id = id
        self.page_sources = page_sources
        self.shpi_block = ShpiBlock()
        # file -> (SHPI id, data, export file name by item index, label, CRP common part index or None)
        self.files: Dict[tuple, Optional[tuple]] = {}
        # file -> item index -> RGBA image to import
        self.edits: Dict[tuple, Dict[int, Any]] = defaultdict(dict)
        self.related: Dict[str, dict] = {}

    def file(self, file: tuple) -> Optional[tuple]:
        """(SHPI id, data, export names, label, common part index) of ('fsh', FSH part idx), ('global', k),
        ('specular',) or ('glare',); None when the model has no such file"""
        if file in self.files:
            return self.files[file]
        from library import require_resource_as
        from library.utils.id import join_id, path_to_name
        from serializers import ShpiArchiveSerializer
        from serializers.geometries import (
            NFS5_CAR_GLOBAL_TEXTURES,
            NFS5_CAR_SPECULAR_TEXTURES,
            NFS5_GLARE_TEXTURES_FILE,
        )
        from resources.eac.archives import ShpiBlock

        found = None
        if file[0] == 'fsh':
            fsh_choice = self.owner.common_choice.get_choice_index_by_class_name('FSHPart')
            k = next(
                (
                    k
                    for k, p in enumerate(self.owner.data['common_parts'])
                    if p['choice_index'] == fsh_choice and p['data']['idx'] == file[1]
                ),
                None,
            )
            if k is not None:
                data = self.owner.data['common_parts'][k]['data']['data'][0]
                found = (join_id(self.id, 'common_parts', str(k), 'data', 'data', '0'), data, f'FSH part {file[1]}', k)
        else:
            linked = {
                'global': lambda: NFS5_CAR_GLOBAL_TEXTURES[file[1] - 1] if 0 < file[1] <= 5 else None,
                'specular': lambda: NFS5_CAR_SPECULAR_TEXTURES,
                'glare': lambda: NFS5_GLARE_TEXTURES_FILE,
            }[file[0]]()
            path = linked.path(self.id) if linked is not None else None
            shpi = require_resource_as(path_to_name(path), ShpiBlock) if path else None
            if shpi is not None:
                found = (shpi[0], shpi[2], os.path.basename(path), None)
        if found is not None:
            shpi_id, data, label, k = found
            items = ShpiArchiveSerializer.items(data, self.shpi_block)
            names = ShpiArchiveSerializer.export_file_names(items, False)
            found = (shpi_id, data, names, label, k)
        self.files[file] = found
        return found

    def image(self, file: tuple, item: int):
        """The image to import of an item, the current one when not edited yet (RGBA, as the export draws it)"""
        from library.utils.id import join_id
        from serializers import ImageSerializer

        if item not in self.edits[file]:
            shpi_id, data, _, _, _ = self.file(file)
            child = data['children'][item]
            block = self.shpi_block.item_block.possible_blocks[child['item']['choice_index']]
            image = ImageSerializer().to_image(
                child['item']['data'], block, join_id(shpi_id, 'children', str(item), 'item', 'data')
            )
            self.edits[file][item] = image.convert('RGBA')
        return self.edits[file][item]

    def import_folder(self, file: tuple, folder: str, fresh_folder: str, name_of=None):
        """The changed image files of a folder: by the SHPI export name of an item (`name_of`: the item index of a
        file name, else the export names)"""
        from PIL import Image

        found = self.file(file)
        if found is None:
            return
        _, _, names, label, _ = found
        by_name = {name: i for i, name in names.items()}
        for file_name in changed_files(folder, fresh_folder):
            stem, extension = os.path.splitext(file_name)
            item = name_of(stem) if name_of is not None else by_name.get(stem)
            if extension.lower() != '.png' or item is None:
                self.owner.ignored.append(f'{os.path.basename(folder)}/{file_name} (no image of {label} of that name)')
                continue
            with Image.open(os.path.join(folder, file_name)) as image:
                texels = np.array(image.convert('RGBA'))
                fresh_path = os.path.join(fresh_folder, file_name)
                if os.path.isfile(fresh_path):
                    with Image.open(fresh_path) as fresh:
                        fresh_texels = np.array(fresh.convert('RGBA'))
                    if fresh_texels.shape == texels.shape and not _alpha_edited(image, texels, fresh_texels):
                        texels[..., 3] = fresh_texels[..., 3]
            self.edits[file][item] = Image.fromarray(texels, 'RGBA')

    def import_pages(self, folder: str, fresh_folder: str):
        from PIL import Image

        for file_name in changed_files(folder, fresh_folder):
            match = _PAGE_FILE.fullmatch(file_name)
            if match is None or not os.path.isfile(os.path.join(fresh_folder, file_name)):
                continue
            page = int(match.group(1))
            with (
                Image.open(os.path.join(folder, file_name)) as user,
                Image.open(os.path.join(fresh_folder, file_name)) as fresh,
            ):
                user_texels = np.array(user.convert('RGBA'))
                fresh_texels = np.array(fresh.convert('RGBA'))
                if user_texels.shape != fresh_texels.shape:
                    self.owner.ignored.append(f'{file_name} (another size than the page)')
                    continue
                channels = 4 if _alpha_edited(user, user_texels, fresh_texels) else 3
            changed = np.any(user_texels[..., :channels] != fresh_texels[..., :channels], axis=2)
            height, width = changed.shape
            # the image drawn at each texel: the first one of the list
            owner = np.full((height, width), -1, dtype=int)
            sources = self.page_sources.get(page, [])
            for k, (file, item, x, y, w, h) in enumerate(sources):
                x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, width), min(y + h, height)
                if x0 < x1 and y0 < y1:
                    region = owner[y0:y1, x0:x1]
                    region[region == -1] = k
            unowned = int(np.count_nonzero(changed & (owner == -1)))
            if unowned:
                self.owner.ignored.append(f'{unowned} texels of {file_name} (no image is drawn there)')
            for k, (file, item, x, y, w, h) in enumerate(sources):
                ys, xs = np.nonzero(changed & (owner == k))
                if not len(ys) or self.file(file) is None:
                    continue
                image = np.array(self.image(file, item))
                image[ys - y, xs - x, :channels] = user_texels[ys, xs, :channels]
                self.edits[file][item] = Image.fromarray(image, 'RGBA')

    def apply(self) -> List[str]:
        """Imports the edited images into their files: the CRP's FSH parts in the new data, the other files in
        `related`. What was imported, per file"""
        import tempfile
        from serializers import ShpiArchiveSerializer

        imported = []
        for file, images in self.edits.items():
            found = self.file(file)
            if not images or found is None:
                continue
            shpi_id, data, names, label, k = found
            with tempfile.TemporaryDirectory() as folder:
                for item, image in images.items():
                    image.save(os.path.join(folder, names[item] + '.png'))
                new_data = ShpiArchiveSerializer().deserialize([folder], shpi_id, self.shpi_block)
            if new_data == data:
                continue
            if k is None:
                self.related[shpi_id] = new_data
            else:
                part = self.owner.new['common_parts'][k]
                self.owner.new['common_parts'][k] = {**part, 'data': {**part['data'], 'data': [new_data]}}
                self.owner.changed = True
            aliases = sorted(data['children'][i]['alias'].strip() for i in images)
            imported.append(f'{label}: {_listed(aliases, 8)}')
        return imported


def import_textures(owner: Nfs5CarImport, folder: str, fresh_folder: str, id: str, page_sources) -> Dict[str, dict]:
    """The texture changes of the export's `assets/` (`TextureImport`); the files besides the CRP they change"""
    assets = os.path.join(folder, NFS5_MODEL_TEXTURES_FOLDER)
    fresh_assets = os.path.join(fresh_folder, NFS5_MODEL_TEXTURES_FOLDER)
    if not os.path.isdir(assets):
        return {}
    textures = TextureImport(owner, id, page_sources)
    fsh_choice = owner.common_choice.get_choice_index_by_class_name('FSHPart')
    for part in owner.data['common_parts']:
        if part['choice_index'] == fsh_choice:
            idx = part['data']['idx']
            textures.import_folder(('fsh', idx), os.path.join(assets, str(idx)), os.path.join(fresh_assets, str(idx)))
    textures.import_pages(assets, fresh_assets)

    def alias_item(file: tuple, names: List[str], exported_name):
        def item_of(stem: str) -> Optional[int]:
            found = textures.file(file)
            if found is None:
                return None
            for i, child in enumerate(found[1]['children']):
                if child['alias'] in names and exported_name(child['alias']) == stem:
                    return i
            return None

        return item_of

    specular_names = [name for names in NFS5_SPECULAR_TEXTURES.values() for name in names]
    textures.import_folder(
        ('specular',),
        os.path.join(assets, 'specular'),
        os.path.join(fresh_assets, 'specular'),
        alias_item(('specular',), specular_names, lambda alias: alias.strip() or '_'),
    )
    textures.import_folder(
        ('glare',),
        os.path.join(assets, 'glare'),
        os.path.join(fresh_assets, 'glare'),
        alias_item(('glare',), NFS5_GLARE_TEXTURES, lambda alias: alias),
    )
    imported = textures.apply()
    if imported:
        owner.report.append(f'Textures: {"; ".join(imported)}')
    return textures.related


# `nfs5Car.header` (`nfs5_car_tpg_info`) -> the `.tpg` `[header]` key
_TPG_HEADER_KEYS = {
    'driverCamPos': 'drivercampos',
    'driverCamRot': 'drivercamrot',
    'doorAxis': 'dooraxis',
    'noRoof': 'noroof',
    'hoodExtent': 'hoodextent',
    'trunkExtent': 'trunkextent',
    'headlightExtent': 'headlightextent',
    'moveSpoilerExtent': 'movespoilerextent',
}
# `nfs5Car.pages[].format` -> `bpp`
_TPG_FORMATS = {32: 32, 1555: 1555, 4444: 4444}


def _vector_text(values) -> str:
    """A `.tpg` vector as the game's files write it: `%f,%f,%f`"""
    return ','.join(f'{float(x):f}' for x in values)


def _group_item(items: List[dict], name: str, block) -> dict:
    """The section of a section group named `name`, added at the end when missing"""
    found = next((item for item in items if item.get('section') == name), None)
    if found is None:
        found = {**block.child.new_data(), 'section': name}
        items.append(found)
    return found


def _set_slots(item: dict, slots: List[list], entries: int):
    """`count` and the entries `geometry<i>` / `texture<i>` + `type<i>` of a style section from [slot, value]s"""
    if len(slots) > entries:
        raise SerializationException(f'{item["section"]}: {len(slots)} slots, at most {entries} are written')
    item['count'] = len(slots)
    item['geometry'] = [None] * entries
    item['texture'] = [None] * entries
    item['type'] = [None] * entries
    for k, (slot, value) in enumerate(slots):
        if int(slot) < 60:
            item['geometry'][k] = int(slot)
        else:
            item['texture'][k] = int(slot) - 60
        item['type'][k] = int(value)


def import_tpg(owner: Nfs5CarImport, user_car: dict, fresh_car: dict, id: str) -> Dict[str, dict]:
    """`nfs5Car` `header`, `damageZones`, `styles`, `pages` that differ from the export's into the car's `.tpg`
    (`NFS5_CAR_TEXTURE_PAGES`, `Nfs5TexturePages`): {its id: data} when it changes"""
    from library import require_resource
    from library.utils.id import path_to_name
    from serializers.geometries import NFS5_CAR_TEXTURE_PAGES

    keys = [
        k for k in ('header', 'damageZones', 'styles', 'pages') if k in user_car and user_car[k] != fresh_car.get(k)
    ]
    if not keys:
        return {}
    path = NFS5_CAR_TEXTURE_PAGES.path(id)
    if not path:
        owner.ignored.extend(f'nfs5Car.{k} (no .tpg next to the CRP)' for k in keys)
        return {}
    (tpg_id, tpg_block, tpg_data), _ = require_resource(path_to_name(path))
    new = deepcopy(tpg_data)
    changed = []
    user_header, fresh_header = user_car.get('header') or {}, fresh_car.get('header') or {}
    for key, ini_key in _TPG_HEADER_KEYS.items():
        if key not in user_header or user_header[key] == fresh_header.get(key):
            continue
        value = user_header[key]
        if isinstance(value, list):
            new['header'][ini_key] = _vector_text(value)
        elif isinstance(value, bool):
            new['header'][ini_key] = 1 if value else 0
        else:
            new['header'][ini_key] = float(value)
        changed.append(f'header.{key}')
    user_zones, fresh_zones = user_car.get('damageZones') or {}, fresh_car.get('damageZones') or {}
    zone_block = tpg_block.field_blocks_map['damage_zones']
    typed = {name for name, _ in zone_block.value_fields()}
    for key, value in user_zones.items():
        if fresh_zones.get(key) == value:
            continue
        if key in typed:
            new['damage_zones'][key] = float(value)
        else:
            others = new['damage_zones']['other_keys']
            other = next((o for o in others if o['key'] == key), None)
            if other is None:
                others.append({'key': key, 'value': f'{float(value):f}'})
            else:
                other['value'] = f'{float(value):f}'
        changed.append(f'damageZones.{key}')
    user_styles, fresh_styles = user_car.get('styles') or [], fresh_car.get('styles') or []
    styles_block = tpg_block.field_blocks_map['styles']
    entries = styles_block.child.field_blocks_map['geometry']._length
    for k, style in enumerate(user_styles):
        if k < len(fresh_styles) and style == fresh_styles[k]:
            continue
        item = _group_item(new['styles'], f'style{k + 1}', styles_block)
        fresh = fresh_styles[k] if k < len(fresh_styles) else {}
        if style.get('name') is not None and style.get('name') != fresh.get('name'):
            item['name'] = str(style['name'])
        if style.get('slots') is not None and style['slots'] != fresh.get('slots'):
            _set_slots(item, style['slots'], entries)
        if style.get('stripe') is not None and style['stripe'] != fresh.get('stripe'):
            item['stripe'] = 1 if style['stripe'] else 0
        changed.append(f'style{k + 1}')
    if len(user_styles) < len(fresh_styles):
        removed = {f'style{k + 1}' for k in range(len(user_styles), len(fresh_styles))}
        new['styles'] = [item for item in new['styles'] if item.get('section') not in removed]
        changed.append(f'{len(removed)} styles removed')
    if len(user_styles) != len(fresh_styles) and new['header'].get('numstyles') is not None:
        new['header']['numstyles'] = len(user_styles)
    fresh_pages = {p.get('index'): p for p in fresh_car.get('pages') or []}
    pages_block = tpg_block.field_blocks_map['pages']
    for page in user_car.get('pages') or []:
        fresh = fresh_pages.get(page.get('index'))
        if fresh is None or page == fresh:
            if fresh is None:
                owner.ignored.append(f'nfs5Car.pages: page {page.get("index")} (pages are added in the .tpg)')
            continue
        item = _group_item(new['pages'], f'tpage{fresh["index"] + 1}.details', pages_block)
        for key in ('width', 'height'):
            if page.get(key) != fresh.get(key) and page.get(key) is not None:
                item[key] = int(page[key])
        if page.get('format') != fresh.get('format'):
            if page.get('format') in _TPG_FORMATS:
                item['bpp'] = _TPG_FORMATS[page['format']]
            else:
                owner.ignored.append(f'nfs5Car.pages[{fresh["index"]}].format (32, 1555 or 4444)')
        if page.get('file') != fresh.get('file'):
            owner.ignored.append(f'nfs5Car.pages[{fresh["index"]}].file (the files name their page in the .tpg)')
        changed.append(f'page {fresh["index"]}')
    if new == tpg_data:
        return {}
    owner.report.append(f'{os.path.basename(path)}: {_listed(changed, 8)}')
    return {tpg_id: new}


def import_packages(owner: Nfs5CarImport, user_car: dict, fresh_car: dict, id: str) -> Dict[str, dict]:
    """`nfs5Car.packages` that differ from the export's into the game's `packages.ini` (`NFS5_CAR_STRIPE_PACKAGES`,
    `Nfs5StripePackages`; every car's): a band at its default (0, bands 14 and 15 3) not in the file stays out of it"""
    from library import require_resource
    from library.utils.id import path_to_name
    from serializers.geometries import NFS5_CAR_STRIPE_PACKAGES

    user, fresh = user_car.get('packages'), fresh_car.get('packages')
    if user is None or user == fresh:
        return {}
    path = NFS5_CAR_STRIPE_PACKAGES.path(id)
    if not path:
        owner.ignored.append('nfs5Car.packages (no packages.ini next to the CRP)')
        return {}
    (packages_id, packages_block, packages_data), _ = require_resource(path_to_name(path))
    new = deepcopy(packages_data)
    group = packages_block.field_blocks_map['packages']
    changed = []
    for n, bands in enumerate(user):
        if n < len(fresh or []) and bands == fresh[n]:
            continue
        item = _group_item(new['packages'], f'package{n + 1}', group)
        old = item['band']
        item['band'] = [
            int(v) if old[k] is not None or int(v) != (3 if k in (14, 15) else 0) else None
            for k, v in enumerate(list(bands)[:18])
        ] + old[len(bands) :]
        changed.append(f'package{n + 1}')
    if len(user) != len(fresh or []):
        new['header']['count'] = len(user)
        removed = {f'package{n + 1}' for n in range(len(user), len(fresh or []))}
        new['packages'] = [item for item in new['packages'] if item.get('section') not in removed]
        changed.append(f'{len(user)} packages')
    if new == packages_data:
        return {}
    owner.report.append(f"packages.ini (every car's): {_listed(changed, 8)}")
    return {packages_id: new}


def export_folder(file_paths: List[str]) -> str:
    """The export folder picked (or the folder of a file picked in it)"""
    if not file_paths:
        raise SerializationException('Pick the folder of the export')
    path = file_paths[0]
    return path if os.path.isdir(path) else os.path.dirname(path)


def import_nfs5_model(serializer, file_paths: List[str], id: str, block) -> Tuple[dict, Dict[str, Any], str]:
    """(new CRP data, {id: data} of the other files changed, report) of the import of an export folder into the CRP
    loaded under `id` (module docstring)"""
    import tempfile
    from config import conversion_config, get_selected_conversion_preset
    from serializers.base import current_resource
    from serializers.geometries import OBJ_EXPORT_SETTINGS

    folder = export_folder(file_paths)
    data = current_resource(id, block)
    if data is None:
        raise SerializationException(f'No CRP loaded under {id}')
    if data['resource_id'] == 'karT':
        raise SerializationException(
            'An NFS5 track is edited in the track viewer: only cars and front-end models are imported from OBJ'
        )
    obj_path = os.path.join(folder, 'geometry.obj')
    user_extra = read_extra(folder)
    if (
        not os.path.isfile(obj_path)
        and not user_extra
        and not os.path.isdir(os.path.join(folder, NFS5_MODEL_TEXTURES_FOLDER))
    ):
        raise SerializationException(
            f'{folder} holds no export of a model: no geometry.obj, geometry_extra.json, {NFS5_MODEL_TEXTURES_FOLDER}'
        )
    settings = serializer.settings
    saved = dict(settings)
    meshes = []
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
            serializer.serialize(data, fresh_folder, id, block, built_meshes=meshes)
        finally:
            settings.clear()
            settings.update(saved)
        fresh_extra = read_extra(fresh_folder)
        levels = fresh_levels(meshes)
        importer = Nfs5CarImport(block, data, fresh_extra, levels)
        user_car, fresh_car = user_extra.get('nfs5Car') or {}, fresh_extra.get('nfs5Car') or {}
        if user_car:
            importer.import_articles(user_car, fresh_car)
            importer.import_materials(user_car, fresh_car)
            importer.compare_derived(user_car, fresh_car, NFS5_CAR_DERIVED_KEYS)
        importer.import_obj(obj_path if os.path.isfile(obj_path) else None, user_extra)
        related = import_textures(importer, folder, fresh_folder, id, getattr(serializer, 'page_sources', {}))
        if user_car:
            related.update(import_tpg(importer, user_car, fresh_car, id))
            related.update(import_packages(importer, user_car, fresh_car, id))
        result = importer.result()
    report = list(importer.report)
    if related:
        report.append(f'{len(related)} other files changed, each in its tab')
    if importer.ignored:
        report.append(f'Not imported: {_listed(importer.ignored, 8)}')
    return result, related, '. '.join(report) if report else 'Nothing changed'
