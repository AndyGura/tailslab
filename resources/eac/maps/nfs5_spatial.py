"""Spatial edits of NFS5 tracks (library/spatial_edit.py): the GUI's track editor moves the objects (props), the terrain
vertices (and polygons, by their vertices), the slices of the road spline and the lights of a track CRP (`CrpGeometry`,
"karT"), the racing lines of `racer/work/<track>0.lsp` / `<track>1.lsp` (`Nfs5AiRacingLine`, the linked files
`NFS5_TRACK_RACING_LINE`, `NFS5_TRACK_RACING_LINE_REVERSE` of serializers/geometries.py) and the sound sources of the
track's audio scene (`Nfs5TrackScene`, the linked file `NFS5_TRACK_AUDIO_SCENE`).

Export space = the files the track serializer writes for the viewer: CRP coordinates (metres) with y and z swapped,
[x, z, y]. A handle's chunk is the chunk of the track's layout (`nfs5_track_chunks`, serializers/misc/nfs5_track_chunks.py)
its article or slice is in, a sound source's the chunk nearest to it."""

import math
import re
from collections import Counter
from typing import Dict, Iterable, List, Optional, Tuple

from library.spatial_edit import (
    PerCallValue,
    ResourcePath,
    SpatialEditable,
    SpatialHandle,
    TrackLinkedSpatialEditable,
    batch_value,
    read_back_value,
    stored_value,
    terrain_polygon_spatial_edit_kind,
    track_linked_resource,
    track_polygon_handle,
    yaw_of,
)
from resources.eac.maps.nfs4_spatial import matrix_export_rotation, rotate_export_yaw

NFS5_TRACK_SPATIAL_EDIT_KINDS = [
    {
        'kind': 'prop',
        'title': 'Props',
        'description': 'Move the objects (the articles with an object tag: signs, lamp posts, sawhorses, bushes...; '
        'not the templates of the instance bundle) and turn them around the vertical axis. An instance (an article '
        'with a `rt` part) moves and turns by its transformations; any other one by its vertices (every level of '
        'detail and frame), its effects (lights, particles) and its bounding box and sphere, the wall edges of '
        '`<track>.edg` at its vertices along (in their own tab)',
        'translate_axes': 'xyz',
        'rotate_axes': 'z',
    },
    {
        'kind': 'terrain_vertex',
        'title': 'Terrain',
        'description': 'Move the vertices of the terrain (the articles without an object tag: road pieces, the '
        'chunks beside them...) of the level of detail shown; several selected vertices also turn around their centre. '
        'The same corner of the articles next to it (at the same place, of the same level) moves along; the bounding '
        'box and sphere of a changed article grow to hold the vertex (Porsche.exe draws an article by its sphere, a '
        'cylinder object collides at the centre of its box). The collision faces follow (the game builds them from the '
        'triangles), so do the ends of the wall edges of `<track>.edg` at the vertex (the walls between a drivable and '
        'a not drivable face; in their own tab)',
        'translate_axes': 'xyz',
        'rotate_axes': 'xyz',
        'deforms_mesh': True,
    },
    terrain_polygon_spatial_edit_kind(
        'terrain_vertex',
        "A polygon is a primitive of a terrain article's triangle part (`pr`) of the level of detail shown: a "
        "triangle of a list or a strip, a quad of a quad list (two triangles). Its texture is the image of its part's "
        "material (`tm`, the texture of the track's FSH it names): a part has one material, so a new one is that of "
        'every polygon of the part',
    ),
    {
        'kind': 'road_point',
        'title': 'Road',
        'description': 'Move the slices of the road spline ("DmiS"): the forward vectors of the slice and of the one '
        'before it follow (the direction to the next slice of the section), the right vectors of the slices next to '
        'them (square in x / z to the bisector of the forward vectors before and at the slice), as every slice of '
        "the game has them; the up vector stays. The racing lines' points of the slice (`racer/work/<track>0.lsp` / "
        '`1.lsp`) move as much in x / z (in their own tabs)',
        'translate_axes': 'xyz',
        'rotate_axes': '',
    },
    {
        'kind': 'light',
        'title': 'Lights',
        'description': 'Move the lights: the effect parts of type 2 (lamp posts, building lights, flashers, the '
        "arrows of the bends), each named by its flare of `GameData/Render/flare.dat`; an instance's in its own "
        'frame',
        'translate_axes': 'xyz',
        'rotate_axes': '',
        'icon': 'lightbulb',
    },
    {
        'kind': 'sound',
        'title': 'Sounds',
        'description': "Move the sound sources of the track's audio scene (`<track>_audio.scn` next to the track, its "
        '`AUDIO_ELEMENT`s); saved with the track',
        'translate_axes': 'xyz',
        'rotate_axes': '',
        'icon': 'volume_up',
    },
    {
        'kind': 'trigger',
        'title': 'Triggers',
        'description': "Move the trigger lines of the track's start file (`<track>_fstart.scn` next to the track, its "
        '`TRIGGER_ELEMENT`s: the start, where the race puts the grid, and the finish); the two ends of a line move '
        'with it',
        'translate_axes': 'xyz',
        'rotate_axes': '',
        'icon': 'flag',
    },
    {
        'kind': 'camera',
        'title': 'Cameras',
        'description': "Move the trackside cameras of the track's cameras file (`<track>_cameras.scn` next to the "
        'track, its `CAMERA_ELEMENT`s: the replay and TV cameras)',
        'translate_axes': 'xyz',
        'rotate_axes': '',
        'icon': 'videocam',
    },
    {
        'kind': 'ai_line',
        'title': 'AI line',
        'description': "Move the racing line of `racer/work/<track>0.lsp` (the AI racers' line of a forward race): a "
        "point per slice of the road spline, x and z (the AI aims at the slice centre's height + 1 m); saved with "
        'the track',
        'translate_axes': 'xy',
        'rotate_axes': '',
    },
    {
        'kind': 'ai_line_reverse',
        'title': 'AI line (reversed)',
        'description': "Move the racing line of `racer/work/<track>1.lsp` (the AI racers' line of a reversed race), "
        'as the AI line; saved with the track',
        'translate_axes': 'xy',
        'rotate_axes': '',
    },
]

NFS5_TRACK_SPATIAL_EDIT_KIND_NAMES = {kind['kind'] for kind in NFS5_TRACK_SPATIAL_EDIT_KINDS}

# the kinds and the linked file (serializers/geometries.py) each one edits
_LINKED_KINDS = {
    'ai_line': 'NFS5_TRACK_RACING_LINE',
    'ai_line_reverse': 'NFS5_TRACK_RACING_LINE_REVERSE',
    'sound': 'NFS5_TRACK_AUDIO_SCENE',
    'trigger': 'NFS5_TRACK_START_SCENE',
    'camera': 'NFS5_TRACK_CAMERAS_SCENE',
}

# the effect type of a track light (`EffectPartData.unk0`)
NFS5_LIGHT_EFFECT = 2

# a vertex of an article this close (m) to a moved one is the same corner of the terrain: it moves along
_SHARED_VERTEX_DISTANCE = 1e-3
# the level of detail the collision is built from (Porsche.exe 0x4750b0: the first level of the Base part, its first
# frame): the faces of its `vt` vertices as stored, the wall edges of `<track>.edg` between a drivable and a
# not drivable face (0x488590, the file's cache of them: every end of the game's files lies on such a vertex)
_COLLISION_LEVEL = 0
# a wall edge end this close (m, on every axis) to a moved collision vertex is at it
_WALL_EDGE_REACH = 1e-3
# the margin (m) around an article's sphere within which its vertices are looked at for corners of a moved one (the
# sphere holds the first level of detail)
_SHARED_VERTEX_REACH = 1.0

Point = Tuple[float, float, float]


def _is_collision_part(part: Dict) -> bool:
    """Whether a `vt` part holds collision vertices: the first level's, first frame, not a damaged part's offsets"""
    info = part['part_info']
    return info['lod'] == _COLLISION_LEVEL and info['animation_index'] == 0 and info['damage'] == 0


def _neighbour_keys(key: Tuple[int, int, int]):
    """The metre cells around a point's cell (its own first)"""
    yield key
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                if dx or dy or dz:
                    yield key[0] + dx, key[1] + dy, key[2] + dz


def _to_export(p) -> List[float]:
    return [p[0], p[2], p[1]]


def _from_export(v) -> Point:
    return float(v[0]), float(v[2]), float(v[1])


def _xyz(d: Dict) -> Point:
    return d['x'], d['y'], d['z']


def _dict(p) -> Dict:
    return {'x': p[0], 'y': p[1], 'z': p[2]}


def _sub(a, b) -> Point:
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def _add(a, b) -> Point:
    return a[0] + b[0], a[1] + b[1], a[2] + b[2]


def _points_at(slice_from: Dict, slice_to: Dict) -> bool:
    """True when the stored forward vector of `slice_from` points at `slice_to` (within about 2.5°)"""
    direction = _sub(_xyz(slice_to['position']), _xyz(slice_from['position']))
    length = math.sqrt(sum(c * c for c in direction))
    forward = _xyz(slice_from['forward'])
    return length > 1e-6 and sum(d * f for d, f in zip(direction, forward)) / length > 0.999


def _turn(v, angle: float) -> Point:
    """A CRP vector turned by `angle` around the export's vertical axis (the CRP's y)"""
    return _xyz(rotate_export_yaw(_dict(v), angle))


def _track_chunks(read_data):
    """The track's chunk layout (`nfs5_track_chunks`), made once for the handles read back after a change"""
    from serializers.misc.nfs5_track_chunks import nfs5_track_chunks

    return read_back_value(('nfs5_track_chunks', id(read_data)), lambda: nfs5_track_chunks(read_data))


def _track_spline(read_data):
    """The track's slices (`nfs5_track_spline`), made once for the handles read back after a change"""
    from serializers.misc.nfs5_track_chunks import nfs5_track_spline

    return read_back_value(('nfs5_track_spline', id(read_data)), lambda: nfs5_track_spline(read_data))


def _tag_text(tag) -> str:
    return (tag.decode('latin-1') if isinstance(tag, bytes) else str(tag)).rstrip('\x00')


def nfs5_track_props(read_data) -> List[int]:
    """The articles of the track's objects: an object tag (Base `tag`, its `animdefs.txt` definition) and not a template
    of the instance bundle (`track_templates`)"""
    from serializers.misc.nfs5_track_chunks import nfs5_article_base, track_templates

    templates = track_templates(read_data)
    props = []
    for i, article in enumerate(read_data['articles']):
        _, base = nfs5_article_base(article)
        if base is not None and i not in templates and _tag_text(base['tag']):
            props.append(i)
    return props


def nfs5_track_lights(read_data) -> List[Tuple[int, int, int]]:
    """(article, part, light of the article) of every light of the track: the effect parts of type 2, but in the
    templates"""
    from serializers.misc.nfs5_track_chunks import nfs5_parts, track_templates

    templates = track_templates(read_data)
    lights = []
    for i, article in enumerate(read_data['articles']):
        if i in templates:
            continue
        n = 0
        for j, part in nfs5_parts(article, 'fe'):
            if part['data']['unk0'] == NFS5_LIGHT_EFFECT:
                lights.append((i, j, n))
                n += 1
    return lights


def nfs5_light_flare(effect: Dict) -> str:
    """The flare of a light (effect part of type 2: 44 bytes, its last 8 the flare's tag of `flare.dat` and a value of
    the tool; the effect data reads them as `unk2` and `height.x`): the tag as the game's files spell it, the bytes
    reversed (`stry`, a yellow street light; `tunb` a tunnel light; `arwa`..`arwe` the arrows of a bend)"""
    import struct

    return struct.pack('<f', effect['unk2'])[::-1].decode('latin-1').rstrip('\x00')


class Nfs5TrackSpatialEditable(SpatialEditable):
    """The spatial edit kinds of an NFS5 track CRP (`NFS5_TRACK_SPATIAL_EDIT_KINDS`), besides the model kinds of
    `CrpMeshSpatialEditable` (cars and the front end's models; the GUI offers each its kinds); the AI lines are
    `Nfs5AiRacingLine`'s, the sounds `Nfs5TrackScene`'s. Listed first in the bases of `CrpGeometry`"""

    @property
    def schema(self) -> Dict:
        schema = super().schema
        return {**schema, 'spatial_edit': [*schema.get('spatial_edit', []), *NFS5_TRACK_SPATIAL_EDIT_KINDS]}

    # the track's resource, given before every spatial call (`spatial_edit_resource`): its linked files (the wall edges,
    # the racing lines) follow its edits
    _resource_id = PerCallValue()

    def spatial_edit_resource(self, resource_id: str, kind: str) -> str:
        self._resource_id = resource_id
        if kind not in _LINKED_KINDS:
            return super().spatial_edit_resource(resource_id, kind)
        import serializers.geometries

        # the slices the AI line lies along, the chunks of the sound sources
        return track_linked_resource(resource_id, getattr(serializers.geometries, _LINKED_KINDS[kind]))

    # the block's parts

    def _part_block(self, class_name: str):
        choice = self.field_blocks_map['parts'].child
        return choice.possible_blocks[choice.get_choice_index_by_class_name(class_name)].field_blocks_map['data']

    def _slice_block(self, field: str):
        choice = self.field_blocks_map['common_parts'].child
        part = choice.possible_blocks[choice.get_choice_index_by_class_name('CrpSimDPart')]
        return part.field_blocks_map['data'].child.field_blocks_map[field]

    # handles

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
        if kind not in NFS5_TRACK_SPATIAL_EDIT_KIND_NAMES:
            return super().spatial_handles(read_data, kind, chunks)
        if kind in _LINKED_KINDS:
            # no linked file next to the track
            return []
        layout = _track_chunks(read_data)
        wanted = lambda chunk: chunks is None or chunk in chunks
        if kind == 'prop':
            return [
                self._prop_handle(read_data, layout, i)
                for i in nfs5_track_props(read_data)
                if wanted(layout.article_chunks[i] or 0)
            ]
        if kind == 'light':
            return [
                self._light_handle(read_data, layout, i, j, n)
                for i, j, n in nfs5_track_lights(read_data)
                if wanted(layout.article_chunks[i] or 0)
            ]
        if kind == 'road_point':
            return [
                self._slice_handle(read_data, layout, n) for n, chunk in enumerate(layout.slice_chunks) if wanted(chunk)
            ]
        mesh = self._layout(read_data)
        terrain = self._terrain_articles(read_data, layout)
        if kind == 'terrain_polygon':
            articles = {i for i in terrain if wanted(layout.article_chunks[i] or 0)}
            polygons, counts = self._terrain_polygons(
                read_data, mesh, (p for p, polygon in enumerate(mesh.polygons) if polygon[0] in articles)
            )
            shading = self._material_shading(read_data)
            return [
                self._terrain_polygon_handle(read_data, mesh, layout, triangles, counts, shading)
                for triangles in polygons
            ]
        handles = []
        for i, j, _, frame, first in mesh.vertex_parts:
            if frame != 0 or i not in terrain or not wanted(layout.article_chunks[i] or 0):
                continue
            count = len(self._part(read_data, i, j)['data'])
            handles += [self._vertex_handle_of(read_data, mesh, layout, first + k) for k in range(count)]
        return handles

    def spatial_textures(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List:
        # an object's textures: those of its article's triangles; a terrain vertex's: the model's vertex
        # (`CrpMeshSpatialEditable`)
        if kind == 'prop':
            articles = {int(x) for x in handle_ids}
            polygons = self._layout(read_data).polygons
            indices = [k for k, polygon in enumerate(polygons) if polygon[0] in articles]
            return self.mesh_polygon_textures(read_data, indices, resource_id)
        if kind == 'terrain_vertex':
            return super().spatial_textures(read_data, 'vertex', handle_ids, resource_id)
        if kind == 'terrain_polygon':
            # a polygon's id is its first triangle's, a quad's two triangles are of one part
            return super().spatial_textures(read_data, 'polygon', handle_ids, resource_id)
        return super().spatial_textures(read_data, kind, handle_ids, resource_id)

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> SpatialHandle:
        if kind not in NFS5_TRACK_SPATIAL_EDIT_KIND_NAMES:
            return super().spatial_handle(read_data, kind, handle_id)
        layout = _track_chunks(read_data)
        if kind == 'prop':
            return self._prop_handle(read_data, layout, int(handle_id))
        if kind == 'light':
            i, n = (int(x) for x in handle_id.split('/'))
            _, j, _ = next(x for x in nfs5_track_lights(read_data) if x[0] == i and x[2] == n)
            return self._light_handle(read_data, layout, i, j, n)
        if kind == 'road_point':
            return self._slice_handle(read_data, layout, int(handle_id))
        if kind == 'terrain_vertex':
            return self._vertex_handle_of(read_data, self._layout(read_data), layout, int(handle_id))
        if kind == 'terrain_polygon':
            mesh = self._layout(read_data)
            p = int(handle_id)
            if not 0 <= p < len(mesh.polygons) or mesh.polygons[p][0] not in self._terrain_articles(read_data, layout):
                raise ValueError(f'No terrain polygon {handle_id}')
            # the triangles of its part
            i, j = mesh.polygons[p][:2]
            first, end = p, p + 1
            while first > 0 and mesh.polygons[first - 1][:2] == (i, j):
                first -= 1
            while end < len(mesh.polygons) and mesh.polygons[end][:2] == (i, j):
                end += 1
            polygons, counts = self._terrain_polygons(read_data, mesh, range(first, end))
            triangles = next((t for t in polygons if t[0] == p), None)
            if triangles is None:
                raise ValueError(f'No terrain polygon {handle_id}: the second triangle of a quad')
            return self._terrain_polygon_handle(
                read_data, mesh, layout, triangles, counts, self._material_shading(read_data)
            )
        raise ValueError(f'Unknown spatial edit kind {kind}')

    def _terrain_articles(self, read_data, layout) -> set:
        """The articles of the terrain: every placed article but the objects"""
        props = set(nfs5_track_props(read_data))
        return {i for i, chunk in enumerate(layout.article_chunks) if chunk is not None and i not in props}

    def _terrain_polygons(self, read_data, mesh, triangles: Iterable[int]) -> Tuple[List[List[int]], Counter]:
        """The polygons of the model's triangles `triangles` (`_CrpMeshLayout.polygons` indices, in order) as the
        primitives of their `pr` parts: a triangle of a list or a strip alone, the two triangles of a quad of a quad
        list (0 1 2 and 0 2 3, as the export splits it; one when the other repeats a vertex) together; and the count of
        polygons of each part, (article, part) -> count"""
        polygons = []
        counts = Counter()
        quads = {}
        last = None
        for p in triangles:
            i, j, k, _, _ = mesh.polygons[p]
            if (i, j) not in quads:
                quads[(i, j)] = self._part(read_data, i, j)['data']['primitive_type'] == 4
            primitive = (i, j, k // 2 if quads[(i, j)] else k)
            if primitive == last:
                polygons[-1].append(p)
            else:
                polygons.append([p])
                counts[(i, j)] += 1
                last = primitive
        return polygons, counts

    def _material_shading(self, read_data) -> Dict[str, dict]:
        """How the game draws each material (`CrpGeometrySerializer.track_materials_shading`), made once for the
        handles read back after a change"""
        from serializers.geometries import CrpGeometrySerializer

        return read_back_value(
            ('nfs5_material_shading', id(read_data)),
            lambda: CrpGeometrySerializer.track_materials_shading(read_data, self),
        )

    def _terrain_polygon_handle(
        self, read_data, mesh, layout, triangles: List[int], counts: Counter, shading: Dict[str, dict]
    ) -> SpatialHandle:
        """A terrain polygon (`_terrain_polygons`): its id its first triangle's (the model's `polygon` handle id), its
        corners the vertex handles' at the part's stored corner order (counter-clockwise in export space: the side
        Porsche.exe draws with D3DCULL_CCW; a quad 0 1 2 3, the fan of its two triangles), two-sided when its material
        culls none, its data its `pr` part, its corners' texture coordinates the items of the level's `uv` part"""
        i, j, k, corners, uvs = mesh.polygons[triangles[0]]
        corners = list(corners)
        uvs = list(uvs) if uvs is not None else None
        if len(triangles) == 2:
            _, _, _, second, second_uvs = mesh.polygons[triangles[1]]
            corners.append(second[2])
            if uvs is not None:
                uvs.append(second_uvs[2])
        part = self._part(read_data, i, j)
        lod = part['part_info']['lod']
        material = shading.get(str(part['data']['material_index']))
        extra = {'lods': [lod], 'properties': {'part_polygons': counts[(i, j)]}}
        uv_part = mesh.uvs.get((i, lod))
        if uvs is not None and uv_part is not None:
            num_uvs = len(self._part(read_data, i, uv_part)['data'])
            # other polygons' corners use it: triangles other than the polygon's own
            own = Counter(uv for p in triangles for uv in set(mesh.polygons[p][4]))
            extra['uvs'] = [
                {
                    'path': f'articles/{i}/parts/{uv_part}/data/data/{uv}',
                    'shared': mesh.uv_users[(i, lod, uv)] > own[uv],
                }
                if uv < num_uvs
                else None
                for uv in uvs
            ]
        shape = f'Quad {k // 2}' if len(triangles) == 2 else f'Triangle {k}'
        return track_polygon_handle(
            str(triangles[0]),
            layout.article_chunks[i] or 0,
            [self._vertex_position(read_data, mesh, v) for v in corners],
            [str(v) for v in corners],
            f'{shape} of {mesh.names[i].strip()} #{i} LOD{lod}, part {j}',
            data_path=f'articles/{i}/parts/{j}/data',
            two_sided=material is not None and material['cull'] == 0,
            **extra,
        )

    def _prop_place(self, read_data, i: int) -> Tuple[Point, List[float]]:
        """Where an object is (CRP coordinates) and its turn (export space quaternion): its placing `rt` (an instance),
        else the centre of its sphere, not turned"""
        from serializers.misc.nfs5_track_chunks import nfs5_article_base, nfs5_article_transform

        article = read_data['articles'][i]
        _, m = nfs5_article_transform(article)
        if m is not None:
            return (m[12], m[13], m[14]), matrix_export_rotation(
                [m[0], m[1], m[2], m[4], m[5], m[6], m[8], m[9], m[10]]
            )
        _, base = nfs5_article_base(article)
        return _xyz(base['centre']), [0.0, 0.0, 0.0, 1.0]

    def _prop_handle(self, read_data, layout, i: int) -> SpatialHandle:
        from serializers.misc.nfs5_track_chunks import nfs5_article_base

        base_j, base = nfs5_article_base(read_data['articles'][i])
        position, rotation = self._prop_place(read_data, i)
        return {
            'id': str(i),
            'chunk': layout.article_chunks[i] or 0,
            'position': _to_export(position),
            'rotation': rotation,
            'label': f'{layout.names[i].strip()} #{i} ({_tag_text(base["tag"])})',
            'data_path': f'articles/{i}/parts/{base_j}/data/data',
        }

    def _light_handle(self, read_data, layout, i: int, j: int, n: int) -> SpatialHandle:
        from serializers.misc.nfs5_track_chunks import nfs5_article_transform, nfs5_transform_point

        effect = self._part(read_data, i, j)['data']
        _, m = nfs5_article_transform(read_data['articles'][i])
        return {
            'id': f'{i}/{n}',
            'chunk': layout.article_chunks[i] or 0,
            'position': _to_export(nfs5_transform_point(m, _xyz(effect['position']))),
            'rotation': None,
            'label': f'Light {n} of {layout.names[i].strip()} #{i} (flare {nfs5_light_flare(effect)})',
            'data_path': f'articles/{i}/parts/{j}/data/data',
        }

    def _slice_handle(self, read_data, layout, n: int) -> SpatialHandle:
        k, slices, _ = _track_spline(read_data)
        section = next((m for m, (first, last) in enumerate(layout.sections) if first <= n <= last), None)
        return {
            'id': str(n),
            'chunk': layout.slice_chunks[n],
            'position': _to_export(_xyz(slices[n]['position'])),
            'rotation': None,
            'label': f'Slice {n}' + (f' (section {section})' if section is not None else ''),
            'data_path': f'common_parts/{k}/data/data/{n}',
        }

    def _vertex_handle_of(self, read_data, mesh, layout, index: int) -> SpatialHandle:
        i, _, lod, _, _ = mesh.vertex(index)
        return {
            'id': str(index),
            'chunk': layout.article_chunks[i] or 0,
            'position': self._vertex_position(read_data, mesh, index),
            'rotation': None,
            'label': self.mesh_vertex_label(read_data, index),
            'data_path': self.mesh_vertex_data_path(read_data, index),
            'lods': [lod],
        }

    # moves

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict:
        if kind not in NFS5_TRACK_SPATIAL_EDIT_KIND_NAMES:
            return super().spatial_move(read_data, kind, handle_id, position, rotation)
        if kind == 'terrain_polygon':
            raise ValueError('Terrain polygons are moved by their vertices')
        target = _from_export(position)
        if kind == 'prop':
            return self._with_wall_edges(read_data, self._move_prop(read_data, int(handle_id), target, rotation))
        if kind == 'light':
            return self._move_light(read_data, handle_id, target)
        if kind == 'road_point':
            values = self._move_slice(read_data, int(handle_id), target)
            return {**values, **self._racing_line_values(read_data, int(handle_id), values)}
        if kind == 'terrain_vertex':
            return self._with_wall_edges(
                read_data, self._move_vertex(read_data, int(handle_id), [float(x) for x in position])
            )
        raise ValueError(f'Unknown spatial edit kind {kind}')

    # what the game reads besides the CRP follows its edits: the wall edges of `<track>.edg` (the collision faces are
    # built from the CRP when a race loads) and the racing lines of `racer/work/<track>0.lsp` / `1.lsp`

    def _linked(self, name: str):
        """(resource id, block, data) of a linked file of the track (serializers/geometries.py), None without it"""
        import serializers.geometries
        from library import require_resource
        from library.utils.id import path_to_name

        path = getattr(serializers.geometries, name).path(self._resource_id) if self._resource_id else None
        if not path:
            return None
        (linked_id, block, data), _ = require_resource(path_to_name(path))
        return linked_id, block, data

    def _with_wall_edges(self, read_data, values: Dict) -> Dict:
        """`values` (of vertex positions of the track) and the ends of the wall edges at the collision vertices they
        move, moved by as much (`<track>.edg`, a `ResourcePath`: an edit opens the file in its own tab). The game's
        cache of the edges between a drivable and a not drivable face: the faces keep their corners, so an edge keeps its
        ends at them. An end where a collision vertex the edit does not move stays is that vertex's (a bush's vertex on
        the road's: the edge is the road's), it stays"""
        from serializers.misc.nfs5_track_chunks import nfs5_article_transform, nfs5_transform_point

        moved = []
        moved_vertices = set()
        for path, value in values.items():
            match = (
                re.fullmatch(r'articles/(\d+)/parts/(\d+)/data/data/(\d+)/position', path)
                if isinstance(path, str)
                else None
            )
            if not match:
                continue
            i, j, k = (int(x) for x in match.groups())
            part = read_data['articles'][i]['parts'][j]['data']
            if not _is_collision_part(part):
                continue
            old, new = _xyz(part['data'][k]['position']), _xyz(value)
            if old != new:
                # the edges are where the collision is: an instance's vertices placed by its `rt`
                _, m = nfs5_article_transform(read_data['articles'][i])
                if m is not None:
                    old, new = tuple(nfs5_transform_point(m, old)), tuple(nfs5_transform_point(m, new))
                moved.append((old, new))
                moved_vertices.add((i, j, k))
        linked = self._linked('NFS5_TRACK_WALL_EDGES') if moved else None
        if linked is None:
            return values
        edges_id, edges_block, edges = linked
        point_block = edges_block.field_blocks_map['edges'].child.field_blocks_map['p0']
        ends = {}
        for e, edge in enumerate(edges['edges']):
            for end in ('p0', 'p1'):
                ends.setdefault(tuple(round(edge[end][c]) for c in 'xyz'), []).append((e, end))
        edge_values = {}
        for old, new in moved:
            delta = _sub(new, old)
            key = tuple(round(c) for c in old)
            for near in _neighbour_keys(key):
                for e, end in ends.get(near, ()):
                    point = _xyz(edges['edges'][e][end])
                    if max(abs(point[c] - old[c]) for c in range(3)) > _WALL_EDGE_REACH:
                        continue
                    if self._collision_vertex_stays(read_data, point, moved_vertices):
                        continue
                    edge_values[ResourcePath(edges_id, f'edges/{e}/{end}')] = stored_value(
                        point_block, _dict(_add(point, delta))
                    )
        return {**values, **edge_values}

    def _collision_vertex_stays(self, read_data, point: Point, moved) -> bool:
        """Whether a collision vertex (first level, first frame, as stored) not among `moved` ((article, part, vertex)
        indexes) is at a point: its faces stay there"""
        from resources.eac.geometries.nfs5 import crp_inverse_transform_point
        from serializers.misc.nfs5_track_chunks import nfs5_article_base, nfs5_article_transform, nfs5_parts

        for i, article in enumerate(read_data['articles']):
            _, base = nfs5_article_base(article)
            # the article's vertices are stored in its frame (an instance's placed by its `rt`), the point in the track's
            _, m = nfs5_article_transform(article)
            local = tuple(crp_inverse_transform_point(m, list(point))) if m is not None else tuple(point)
            # the sphere holds the first level, in the article's frame: as its vertices are stored
            if base is not None and math.dist(_xyz(base['centre']), local) > base['radius'][0] + _SHARED_VERTEX_REACH:
                continue
            for j, part in nfs5_parts(article, 'tv'):
                if not _is_collision_part(part):
                    continue
                for k, v in enumerate(part['data']):
                    p = v['position']
                    if (i, j, k) not in moved and max(
                        abs(p['x'] - local[0]), abs(p['y'] - local[1]), abs(p['z'] - local[2])
                    ) <= _WALL_EDGE_REACH:
                        return True
        return False

    def _racing_line_values(self, read_data, n: int, values: Dict) -> Dict:
        """The racing lines' points of slice `n` (`racer/work/<track>0.lsp` / `1.lsp`: a point per slice, x and z)
        moved by as much as the slice in x / z (`values` of `_move_slice`): the line keeps its place on the road"""
        from serializers.misc.nfs5_track_chunks import nfs5_track_spline

        k, slices, _ = nfs5_track_spline(read_data)
        new = values.get(f'common_parts/{k}/data/data/{n}/position')
        if new is None:
            return {}
        old = slices[n]['position']
        dx, dz = new['x'] - old['x'], new['z'] - old['z']
        line_values = {}
        for name in ('NFS5_TRACK_RACING_LINE', 'NFS5_TRACK_RACING_LINE_REVERSE'):
            linked = self._linked(name)
            if linked is None or n >= len(linked[2]['points']):
                continue
            line_id, line_block, line = linked
            point = line['points'][n]
            value = stored_value(
                line_block.field_blocks_map['points'].child, {'x': point['x'] + dx, 'z': point['z'] + dz}
            )
            if value != point:
                line_values[ResourcePath(line_id, f'points/{n}')] = value
        return line_values

    def _move_light(self, read_data, handle_id: str, target: Point) -> Dict:
        from resources.eac.geometries.nfs5 import crp_inverse_transform_point
        from serializers.misc.nfs5_track_chunks import nfs5_article_transform

        i, n = (int(x) for x in handle_id.split('/'))
        _, j, _ = next(x for x in nfs5_track_lights(read_data) if x[0] == i and x[2] == n)
        _, m = nfs5_article_transform(read_data['articles'][i])
        point = crp_inverse_transform_point(m, list(target)) if m is not None else target
        position_block = self._part_block('EffectPart').field_blocks_map['position']
        return {f'articles/{i}/parts/{j}/data/data/position': stored_value(position_block, _dict(point))}

    def _move_prop(self, read_data, i: int, target: Point, rotation) -> Dict:
        from serializers.misc.nfs5_track_chunks import nfs5_article_base, nfs5_article_transform, nfs5_parts

        article = read_data['articles'][i]
        position, current = self._prop_place(read_data, i)
        delta = _sub(target, position)
        moved = any(abs(c) > 1e-9 for c in delta)
        angle = yaw_of(rotation) - yaw_of(current) if rotation is not None else 0.0
        turned = abs(angle) > 1e-9
        if not moved and not turned:
            return {}
        changes = {}
        if nfs5_article_transform(article)[1] is not None:
            # an instance: its transformations (each level's) move and turn, around their own origin
            matrix_block = self._part_block('TransformationPart')
            for j, part in nfs5_parts(article, 'rt'):
                m = list(part['data'])
                if turned:
                    rows = [_turn((m[r], m[r + 1], m[r + 2]), angle) for r in (0, 4, 8)]
                    for r, row in zip((0, 4, 8), rows):
                        m[r : r + 3] = row
                m[12:15] = _add(m[12:15], delta)
                changes[f'articles/{i}/parts/{j}/data/data'] = stored_value(matrix_block, m)
            return changes
        # vertices where they are drawn: every one moves, turned around the sphere's centre
        base_j, base = nfs5_article_base(article)
        centre = _add(_xyz(base['centre']), delta)

        def place(p: Point) -> Point:
            q = _add(p, delta)
            return _add(centre, _turn(_sub(q, centre), angle)) if turned else q

        vertex_block = self._part_block('VertexPart').child.field_blocks_map['position']
        placed = []
        for j, part in nfs5_parts(article, 'tv'):
            damaged = part['part_info']['damage'] != 0
            for k, v in enumerate(part['data']):
                p = _xyz(v['position'])
                # a damaged part holds offsets: they only turn
                q = (_turn(p, angle) if turned else p) if damaged else place(p)
                if q != p:
                    changes[f'articles/{i}/parts/{j}/data/data/{k}/position'] = stored_value(vertex_block, _dict(q))
                if not damaged:
                    placed.append(q)
        effect_block = self._part_block('EffectPart').field_blocks_map['position']
        for j, part in nfs5_parts(article, 'fe'):
            changes[f'articles/{i}/parts/{j}/data/data/position'] = stored_value(
                effect_block, _dict(place(_xyz(part['data']['position'])))
            )
        # the spheres of the triangle parts (holding their level's vertices) move and turn with them
        sphere_block = self._part_block('TrianglePart').field_blocks_map['unk_floats']
        for j, part in nfs5_parts(article, 'rp'):
            sphere = part['data']['unk_floats']
            changes[f'articles/{i}/parts/{j}/data/data/unk_floats'] = stored_value(
                sphere_block, [*place(tuple(sphere[:3])), sphere[3]]
            )
        base_block = self._part_block('CrpBasePart')
        base_path = f'articles/{i}/parts/{base_j}/data/data'
        if turned and placed:
            box = [
                tuple(min(p[c] for p in placed) for c in range(3)),
                tuple(max(p[c] for p in placed) for c in range(3)),
            ]
        else:
            box = [_add(_xyz(base['box_min']), delta), _add(_xyz(base['box_max']), delta)]
        for field, value in zip(('box_min', 'box_max', 'centre'), (*box, centre)):
            changes[f'{base_path}/{field}'] = stored_value(base_block.field_blocks_map[field], _dict(value))
        return changes

    def _move_slice(self, read_data, n: int, target: Point) -> Dict:
        """A slice moved, the vectors of the slices next to it made again as every slice of the game has them: the
        forward vector the unit direction to the next slice of the section (a section's last slice keeps its own), the
        right vector square in x / z to the bisector of the previous slice's forward vector and its own (a section's
        first slice: its own). A loop (a section whose last slice's forward vector points at its first slice: the skid
        pad) has the first slice after the last"""
        from serializers.misc.nfs5_track_chunks import nfs5_track_spline

        k, slices, lengths = nfs5_track_spline(read_data)
        point_block = self._slice_block('position')
        new_point = stored_value(point_block, _dict(target))
        if new_point == slices[n]['position']:
            return {}
        path = f'common_parts/{k}/data/data'
        changes = {f'{path}/{n}/position': new_point}
        # the slices after and before each slice in its section of "TmiS" (one without), None at an open end
        following, preceding = {}, {}
        at = 0
        for length in lengths if len(lengths or []) >= 2 else [len(slices)]:
            first, last = at, at + length - 1
            at += length
            for m in range(first, last):
                following[m], preceding[m + 1] = m + 1, m
            if last > first and _points_at(slices[last], slices[first]):
                following[last], preceding[first] = first, last
        position = lambda m: _xyz(new_point) if m == n else _xyz(slices[m]['position'])
        vector_block = self._slice_block('forward')
        forwards = {}
        for m in (preceding.get(n), n):
            if m is None or following.get(m) is None:
                continue
            direction = _sub(position(following[m]), position(m))
            length = math.sqrt(sum(c * c for c in direction))
            if length > 1e-6:
                forwards[m] = stored_value(vector_block, _dict(tuple(c / length for c in direction)))
                changes[f'{path}/{m}/forward'] = forwards[m]
        forward = lambda m: forwards.get(m, slices[m]['forward'])
        for m in (preceding.get(n), n, following.get(n)):
            if m is None or not 0 <= m < len(slices):
                continue
            before = forward(m) if preceding.get(m) is None else forward(preceding[m])
            bisector = (before['x'] + forward(m)['x'], before['z'] + forward(m)['z'])
            length = math.hypot(*bisector)
            if length > 1e-6:
                right = (bisector[1] / length, 0.0, -bisector[0] / length)
                value = stored_value(vector_block, _dict(right))
                if value != slices[m]['right']:
                    changes[f'{path}/{m}/right'] = value
        return changes

    def _move_vertex(self, read_data, index: int, target: List[float]) -> Dict:
        """A terrain vertex (export space target) and the same corner of the articles next to it, the bounding boxes
        and spheres of the articles grown to hold them"""
        from resources.eac.geometries.nfs5 import crp_inverse_transform_point
        from serializers.misc.nfs5_track_chunks import nfs5_article_base, nfs5_article_transform

        mesh = self._layout(read_data)
        i, _, lod, _, _ = mesh.vertex(index)
        old = self._vertex_position(read_data, mesh, index)
        if max(abs(old[c] - target[c]) for c in range(3)) < 1e-9:
            return {}
        corners = [index]
        old_crp = _from_export(old)
        for other in self._articles_near(read_data, old_crp):
            for start, count in self._vertex_ranges(read_data, mesh, other, lod):
                for v in range(start, start + count):
                    if v == index:
                        continue
                    p = self._vertex_position(read_data, mesh, v)
                    if max(abs(p[c] - old[c]) for c in range(3)) < _SHARED_VERTEX_DISTANCE:
                        corners.append(v)
        changes = {}
        grown = {}
        for v in corners:
            changes.update(self.mesh_vertex_values(read_data, v, target))
            grown.setdefault(mesh.vertex(v)[0], []).append(v)
        base_block = self._part_block('CrpBasePart')
        new_crp = _from_export(target)
        for article_index in grown:
            article = read_data['articles'][article_index]
            base_j, base = nfs5_article_base(article)
            if base is None:
                continue
            _, m = nfs5_article_transform(article)
            # the box and sphere are in the article's frame
            p = tuple(crp_inverse_transform_point(m, list(new_crp))) if m is not None else new_crp
            path = f'articles/{article_index}/parts/{base_j}/data/data'
            low, high = _xyz(base['box_min']), _xyz(base['box_max'])
            new_low = tuple(min(low[c], p[c]) for c in range(3))
            new_high = tuple(max(high[c], p[c]) for c in range(3))
            if new_low != low:
                changes[f'{path}/box_min'] = stored_value(base_block.field_blocks_map['box_min'], _dict(new_low))
            if new_high != high:
                changes[f'{path}/box_max'] = stored_value(base_block.field_blocks_map['box_max'], _dict(new_high))
            reach = math.dist(_xyz(base['centre']), p)
            if reach > base['radius'][0]:
                changes[f'{path}/radius'] = stored_value(base_block.field_blocks_map['radius'], [reach, reach])
        return changes

    def _articles_near(self, read_data, point: Point) -> List[int]:
        """The articles whose sphere (and a margin) holds a point (CRP coordinates); the spheres' centres found once
        for the moves of a change (they move none: a sphere only grows)"""
        from serializers.misc.nfs5_track_chunks import nfs5_article_base, nfs5_article_centre

        def spheres():
            found = []
            for i, article in enumerate(read_data['articles']):
                _, base = nfs5_article_base(article)
                if base is not None:
                    found.append((i, base, nfs5_article_centre(article)))
            return found

        return [
            i
            for i, base, centre in batch_value(('nfs5_article_spheres', id(read_data)), spheres)
            if math.dist(centre, point) <= base['radius'][0] + _SHARED_VERTEX_REACH
        ]

    def _vertex_ranges(self, read_data, mesh, article: int, lod: int) -> List[Tuple[int, int]]:
        """(first vertex, count) of the article's first-frame vertex parts of a level"""
        return [
            (first, len(self._part(read_data, i, j)['data']))
            for i, j, part_lod, frame, first in mesh.vertex_parts
            if i == article and part_lod == lod and frame == 0
        ]


class Nfs5RacingLineSpatialEditable(TrackLinkedSpatialEditable):
    """The racing line of `<track>0.lsp` / `<track>1.lsp` (`Nfs5AiRacingLine`), the kinds `ai_line` /
    `ai_line_reverse` of its track: a point per slice, its x and z, at the height of the slice; a move keeps x and z"""

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
        from serializers.misc.nfs5_track_chunks import nfs5_track_spline

        track = self._track()
        _, slices, _ = nfs5_track_spline(track)
        layout = _track_chunks(track)
        count = min(len(read_data['points']), len(slices))
        return [
            self._handle(read_data, slices, layout, s)
            for s in range(count)
            if chunks is None or layout.slice_chunks[s] in chunks
        ]

    @staticmethod
    def _handle(read_data, slices, layout, s: int) -> SpatialHandle:
        point = read_data['points'][s]
        return {
            'id': str(s),
            'chunk': layout.slice_chunks[s],
            'position': [point['x'], point['z'], slices[s]['position']['y']],
            'rotation': None,
            'label': f'AI line at slice {s}',
            'data_path': f'points/{s}',
        }

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> SpatialHandle:
        track = self._track()
        return self._handle(read_data, _track_spline(track)[1], _track_chunks(track), int(handle_id))

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict:
        s = int(handle_id)
        point_block = self.field_blocks_map['points'].child
        value = stored_value(point_block, {'x': float(position[0]), 'z': float(position[1])})
        return {f'points/{s}': value} if value != read_data['points'][s] else {}


# the elements of a track scene each kind of its track moves (`Nfs5TrackScene`), and the points a move takes along
_SCENE_KIND_ELEMENTS = {
    'sound': ('audio_elements', ()),
    'trigger': ('trigger_elements', ('line_start', 'line_end')),
    'camera': ('camera_elements', ()),
}
# a trigger's type as the game reads it (0x46d290)
_TRIGGER_TYPES = {1: 'finish', 2: 'start', 6: 'camera switch'}


class Nfs5TrackSceneSpatialEditable(TrackLinkedSpatialEditable):
    """The elements of a track scene (`Nfs5TrackScene`) the kinds of its track move: `sound` the `AUDIO_ELEMENT`s'
    positions, `trigger` the `TRIGGER_ELEMENT`s' (the two ends of the line along), `camera` the `CAMERA_ELEMENT`s'"""

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
        layout = _track_chunks(self._track())
        key, _ = _SCENE_KIND_ELEMENTS[kind]
        handles = [self._handle(read_data, layout, kind, n) for n in range(len(read_data.get(key) or []))]
        return [h for h in handles if chunks is None or h['chunk'] in chunks]

    @staticmethod
    def _handle(read_data, layout, kind: str, n: int) -> SpatialHandle:
        key, _ = _SCENE_KIND_ELEMENTS[kind]
        element = read_data[key][n]
        p = _xyz(element['position'])
        if kind == 'sound':
            label = f'Sound source {n} (sound {element["sound"]}, reach {element["distance"]:g} m)'
        elif kind == 'trigger':
            label = f'Trigger {n} ({_TRIGGER_TYPES.get(element["type"], "type " + str(element["type"]))})'
        else:
            label = f'Camera {n}'
        return {
            'id': str(n),
            'chunk': layout.nearest(p[0], p[2]),
            'position': _to_export(p),
            'rotation': None,
            'label': label,
            'data_path': f'{key}/{n}',
        }

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> SpatialHandle:
        return self._handle(read_data, _track_chunks(self._track()), kind, int(handle_id))

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict:
        n = int(handle_id)
        key, along = _SCENE_KIND_ELEMENTS[kind]
        element = read_data[key][n]
        # the text holds 6 decimals (`%f`)
        value = {axis: round(v, 6) for axis, v in zip('xyz', _from_export(position))}
        if value == element['position']:
            return {}
        values = {f'{key}/{n}/position': value}
        delta = {axis: value[axis] - element['position'][axis] for axis in 'xyz'}
        for name in along:
            values[f'{key}/{n}/{name}'] = {axis: round(element[name][axis] + delta[axis], 6) for axis in 'xyz'}
        return values
