"""Spatial edits of NFS4 tracks (library/spatial_edit.py): the GUI's track editor moves the slices of the virtual road,
the block vertices (their road records and block bounds made again) and polygons (by their vertices), the extra
objects, the light and sound sources of `Nfs4FrdMap`, and the AI lines of `spdFA.bin` and `spdRA.bin`
(`Nfs4SpeedFile`, the linked files `NFS4_TRACK_SPEEDS`, `NFS4_TRACK_SPEEDS_REVERSE`).

Export space = the files the track serializer writes for the viewer: the game's axes with y and z swapped, in metres
(file units x `NFS4_TRACK_SCALE`): [x, z, y] x 1.3."""

import math
from typing import Dict, Iterator, List, Optional, Tuple

from library.spatial_edit import (
    SpatialEditable,
    TrackLinkedSpatialEditable,
    stored_value,
    terrain_polygon_spatial_edit_kind,
    track_blocks_near,
    track_linked_resource,
    track_polygon_handle,
    value_before_batch,
    vertices_at,
    xyz_cross,
    yaw_of,
)

NFS4_TRACK_SCALE = 1.3

# the path of an extra object's block (the chunks' objects are alike)
_OBJECTS = ('global_objects_0', 'objects', '*')

# extra object types (`Nfs4XObjHeader.type`, nfs4.exe 0x436a20)
_OBJECT_TYPE_NAMES = {1: 'static', 2: 'billboard', 3: 'animated', 4: 'knockable', 6: 'physics'}

NFS4_SPATIAL_EDIT_KINDS = [
    {
        'kind': 'prop',
        'title': 'Props',
        'description': 'Move extra objects (the props: knockable signs, billboard trees, animated and physics objects) '
        'and turn them around the vertical axis. A move moves what places the object: its position (and its '
        'collision reference, its physics location), every keyframe of an animated one, the vertices of a static one; '
        'a turn turns its vertices (a physics object: its transform)',
        'translate_axes': 'xyz',
        'rotate_axes': 'z',
        'pick_entities': True,
    },
    {
        'kind': 'terrain_vertex',
        'title': 'Terrain',
        'description': 'Move block vertices (the terrain at the level of detail shown (Scene) and the block objects; '
        'float32 file units); several selected vertices also turn around their centre. The vertices at the same '
        'place in the block, the blocks before and after it, its `neighbors` and the blocks drawn with it '
        '(`neighbour_data`) move along. The road records of the high-res track polygons using a moved vertex '
        '(cells, normal, forward) and the block bounds are made again as the tracks have them (`nfs4_road_records`); '
        "the block's rectangle (its visibility test) grows to hold the moved vertex",
        'translate_axes': 'xyz',
        'rotate_axes': 'xyz',
        'deforms_mesh': True,
    },
    terrain_polygon_spatial_edit_kind(
        'terrain_vertex',
        "A polygon is a quad of a block's terrain at the level of detail shown (its track and misc chunks) or of the "
        "block objects. Its texture is a slot of the track's QFS (not counting the mirrored copies); its flags turn, "
        'mirror, flip, repeat or scroll the texture over its corners (no texture coordinates are stored)',
    ),
    {
        'kind': 'road_point',
        'title': 'Road',
        'description': 'Move the slices of the virtual road (`vroad`): the forward vector of the slice and of the one '
        'before follows (towards the next slice), the normal and right vectors are made square to it again',
        'translate_axes': 'xyz',
        'rotate_axes': '',
    },
    {
        'kind': 'light',
        'title': 'Lights',
        'description': 'Move light sources (16.16 file units): nfs4.exe draws their glows and at night they light '
        'the cars near them',
        'translate_axes': 'xyz',
        'rotate_axes': '',
        'icon': 'lightbulb',
    },
    {
        'kind': 'sound',
        'title': 'Sounds',
        'description': 'Move sound sources (16.16 file units)',
        'translate_axes': 'xyz',
        'rotate_axes': '',
        'icon': 'volume_up',
    },
    {
        'kind': 'ai_line',
        'title': 'AI line',
        'description': "Move the AI line of spdFA.bin (next to the track) across the road: a point's offset from the "
        "slice centre along the slice's right vector (`line_offsets`); saved with the track",
        'translate_axes': 'xy',
        'rotate_axes': '',
    },
    {
        'kind': 'ai_line_reverse',
        'title': 'AI line (reversed)',
        'description': 'Move the AI line of the reversed race, spdRA.bin (next to the track), across the road: a '
        "point's offset from the slice centre along the slice's right vector (`line_offsets`, the slices in the "
        'order of the file: nfs4.exe 0x41c590 reads it as spdFA.bin); saved with the track',
        'translate_axes': 'xy',
        'rotate_axes': '',
    },
]

# the AI line kinds and the linked file (serializers/maps.py) each one edits
_AI_LINE_FILES = {'ai_line': 'NFS4_TRACK_SPEEDS', 'ai_line_reverse': 'NFS4_TRACK_SPEEDS_REVERSE'}


def _to_export(p: Dict) -> List[float]:
    return [p['x'] * NFS4_TRACK_SCALE, p['z'] * NFS4_TRACK_SCALE, p['y'] * NFS4_TRACK_SCALE]


def _from_export(v: List[float]) -> Dict:
    return {'x': v[0] / NFS4_TRACK_SCALE, 'y': v[2] / NFS4_TRACK_SCALE, 'z': v[1] / NFS4_TRACK_SCALE}


def _add(a: Dict, b: Dict) -> Dict:
    return {c: a[c] + b[c] for c in 'xyz'}


def _sub(a: Dict, b: Dict) -> Dict:
    return {c: a[c] - b[c] for c in 'xyz'}


def _scale(a: Dict, k: float) -> Dict:
    return {c: a[c] * k for c in 'xyz'}


def _dot(a: Dict, b: Dict) -> float:
    return sum(a[c] * b[c] for c in 'xyz')


def _length(a: Dict) -> float:
    return math.sqrt(_dot(a, a))


def _with_length(a: Dict, length: float) -> Dict:
    current = _length(a)
    return _scale(a, length / current) if current > 1e-9 else a


def nfs4_slice_blocks(data) -> List[int]:
    """The block of each slice: block b owns the `num_slices` slices after those of the blocks before it (nfs4.exe
    0x439d60)"""
    blocks = []
    for b, header in enumerate(data['blocks_headers']):
        blocks += [b] * header['num_slices']
    return blocks[: len(data['vroad'])] + [len(data['blocks_headers']) - 1] * (len(data['vroad']) - len(blocks))


def nfs4_is_closed(data) -> bool:
    """Whether the road is a circuit: its last slice is near its first one (the files have no flag)"""
    vroad = data['vroad']
    return len(vroad) > 2 and _length(_sub(vroad[-1]['ref_point'], vroad[0]['ref_point'])) < 4 * 6.0 / NFS4_TRACK_SCALE


def nfs4_ai_line_point(slice_record: Dict, offset: float) -> Dict:
    """The AI line at a slice: its centre + the right vector (as stored, nfs4.exe 0x41c590) x the offset"""
    return _add(slice_record['ref_point'], _scale(slice_record['right'], offset))


def _object_chunks(data):
    """(id prefix, block index or None, chunk data, chunk path) of every extra object chunk of the track"""
    for b, block in enumerate(data['blocks']):
        for c in range(4):
            yield f'{b}/{c}', b, block[f'extra_objects_{c}'], f'blocks/{b}/extra_objects_{c}'
    for c in range(2):
        yield f'g{c}', None, data[f'global_objects_{c}'], f'global_objects_{c}'


def nfs4_object_position(header: Dict, obj: Dict) -> Dict:
    """Where an extra object is (file units, game axes): the first keyframe of an animated one, the mean of the
    vertices of one whose vertices are where they are drawn (type 1, `pt` 0), else its `pt`"""
    keyframes = (obj.get('anim_data') or {}).get('keyframes') or []
    if header['type'] == 3 and keyframes:
        return dict(keyframes[0]['pt'])
    if header['type'] == 1 and obj['vertices']:
        n = len(obj['vertices'])
        return {c: sum(v[c] for v in obj['vertices']) / n for c in 'xyz'}
    return dict(header['pt'])


def _nearest_block(data, position: Dict) -> int:
    positions = [h['position'] for h in data['blocks_headers']]
    return min(range(len(positions)), key=lambda b: _length(_sub(positions[b], position)))


def nfs4_object_chunk(data, block_index: Optional[int], header: Dict, obj: Dict) -> int:
    """The chunk (block) of an extra object: its block's, the nearest block for a global one"""
    return block_index if block_index is not None else _nearest_block(data, nfs4_object_position(header, obj))


# the polygon chunks of a block (`Nfs4TrkBlock`) in the order of the header's `polygon_chunk_sizes`: chunk c of a
# `terrain_polygon` handle "<block>/<c>/<k>"; the terrain chunks' names in its labels
NFS4_POLYGON_CHUNKS = [
    'polygons_low_res_track',
    'polygons_low_res_misc',
    'polygons_med_res_track',
    'polygons_med_res_misc',
    'polygons_high_res_track',
    'polygons_high_res_misc',
    'lanes',
    'polygons_objects_0',
    'polygons_objects_1',
    'polygons_objects_2',
    'polygons_objects_3',
]
_TERRAIN_CHUNK_NAMES = (
    'low-res track',
    'low-res misc',
    'medium-res track',
    'medium-res misc',
    'high-res track',
    'high-res misc',
)


def nfs4_vertex_lods(header: Dict, i: int) -> Optional[List[int]]:
    """The levels of detail drawing vertex i of a block (0 the highest): a level's terrain polygons use the vertices
    from `num_vertices_obj` up to `num_vertices_high` (0), `num_vertices_med` (1), `num_vertices_low` (2), as nfs4.exe
    transforms them (0x437770); None for a vertex of the block objects, drawn at every level"""
    if i < header['num_vertices_obj']:
        return None
    return [
        lod for lod, end in enumerate(('num_vertices_high', 'num_vertices_med', 'num_vertices_low')) if i < header[end]
    ]


# a component of a road record's normal / forward vector is a signed 16-bit fraction of 32768
_UNIT_MAX = 32767 / 32768


def _road_cell(value: float, low: float, high: float) -> int:
    """The cell of a coordinate in the block's box as nfs4.exe 0x439fe0 makes it: trunc((p - min) x 255.0 / (max -
    min)), x87 precision; kept to 0..255"""
    if high <= low:
        return 0
    return max(0, min(255, math.trunc((value - low) * 255.0 / (high - low))))


def _road_vectors(corners: List[Dict], record: Dict) -> Dict:
    """The normal and forward vectors of a road polygon as the tracks have them: the normal of the corners 0, 1, 3
    (-(c1 - c0) x (c3 - c0), the way the stored one points), the forward the edge c3 -> c0 in the polygon's plane"""
    c0, c1, _, c3 = corners
    normal = _scale(xyz_cross(_sub(c1, c0), _sub(c3, c0)), -1)
    if _length(normal) < 1e-9:
        return {}
    normal = _with_length(normal, 1)
    if _dot(normal, record['normal']) < 0:
        normal = _scale(normal, -1)
    edge = _sub(c0, c3)
    forward = _sub(edge, _scale(normal, _dot(edge, normal)))
    clamp = lambda v: {c: max(-1.0, min(_UNIT_MAX, v[c])) for c in 'xyz'}
    values = {'normal': clamp(normal)}
    if _length(forward) > 1e-9:
        values['forward'] = clamp(_with_length(forward, 1))
    return values


def nfs4_road_records(records: List[Dict], polygons: List[Dict], vertices: List[Dict], bounds, moved: set, store=tuple):
    """The road records of a block (`polygon_vroad_data`, its high-res track `polygons`) made again after `moved`
    vertices (indices; `vertices`: the new positions) as the tracks have them: the bounds (`bounds_min`, `bounds_max`)
    are the box of the vertices of the polygons with a record (`store`: the box as stored, float32); a record's cells
    are the cells (`_road_cell`) of its polygon's corners, made again for every record when the box changed, else for
    those of a polygon with a moved vertex, which also get the normal and forward of their corners (`_road_vectors`).
    Returns ({record index: {field: value}}, bounds)"""
    used = sorted({v for r in records for v in polygons[r['polygon']]['vertices']})
    if used:
        new_bounds = store(
            (
                {c: min(vertices[v][c] for v in used) for c in 'xyz'},
                {c: max(vertices[v][c] for v in used) for c in 'xyz'},
            )
        )
    else:
        new_bounds = tuple(bounds)
    if not any(v in moved for v in used):
        return {}, tuple(bounds)
    low, high = new_bounds
    all_cells = new_bounds != tuple(bounds)
    result = {}
    for r, record in enumerate(records):
        corners_i = polygons[record['polygon']]['vertices']
        touched = any(v in moved for v in corners_i)
        if not touched and not all_cells:
            continue
        corners = [vertices[v] for v in corners_i]
        z_cells = [_road_cell(c['z'], low['z'], high['z']) for c in corners]
        x_cells = [_road_cell(c['x'], low['x'], high['x']) for c in corners]
        values = {
            'cell_z_min': min(z_cells),
            'cell_z_max': max(z_cells),
            'cell_x_min': min(x_cells),
            'cell_x_max': max(x_cells),
        }
        if touched:
            values.update(_road_vectors(corners, record))
        result[r] = values
    return result, new_bounds


def nfs4_grown_rectangle(rectangle: List[Dict], points: List[Dict]) -> List[Dict]:
    """The block's rectangle (header `bounds`: corners 0..3 at the block's height, the test of the block's visibility,
    nfs4.exe 0x435280 from Render_TrackBlocks) grown along its sides to hold the x / z of `points`, as it is when it
    holds them"""
    c0, c1, _, c3 = rectangle
    side_u = {'x': c1['x'] - c0['x'], 'z': c1['z'] - c0['z']}
    side_v = {'x': c3['x'] - c0['x'], 'z': c3['z'] - c0['z']}
    length_u = math.hypot(side_u['x'], side_u['z'])
    length_v = math.hypot(side_v['x'], side_v['z'])
    if length_u < 1e-9 or length_v < 1e-9:
        return rectangle
    u = {c: side_u[c] / length_u for c in 'xz'}
    v = {c: side_v[c] / length_v for c in 'xz'}
    lo_u, hi_u, lo_v, hi_v = 0.0, length_u, 0.0, length_v
    for p in points:
        du, dv = p['x'] - c0['x'], p['z'] - c0['z']
        s, t = du * u['x'] + dv * u['z'], du * v['x'] + dv * v['z']
        lo_u, hi_u, lo_v, hi_v = min(lo_u, s), max(hi_u, s), min(lo_v, t), max(hi_v, t)
    if (lo_u, hi_u, lo_v, hi_v) == (0.0, length_u, 0.0, length_v):
        return rectangle
    corner = lambda s, t: {'x': c0['x'] + u['x'] * s + v['x'] * t, 'y': c0['y'], 'z': c0['z'] + u['z'] * s + v['z'] * t}
    return [corner(lo_u, lo_v), corner(hi_u, lo_v), corner(hi_u, hi_v), corner(lo_u, hi_v)]


def rotate_export_yaw(v: Dict, angle: float) -> Dict:
    """A game vector turned by `angle` around the export's vertical axis (z = the game's y)"""
    x, y, z = v['x'], v['z'], v['y']
    cos, sin = math.cos(angle), math.sin(angle)
    return {'x': x * cos - y * sin, 'y': z, 'z': x * sin + y * cos}


def matrix_export_rotation(m: List[float]) -> List[float]:
    """The export space quaternion [x, y, z, w] of a physics object's transform (rotating row vectors: v' = v M)"""
    from serializers.maps import _matrix_to_quaternion, _quaternion_to_export_axes

    w, x, y, z = _quaternion_to_export_axes(
        _matrix_to_quaternion([m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8]])
    )
    return [x, y, z, w]


class Nfs4TrackSpatialEditable(SpatialEditable):
    """The spatial edit kinds of `Nfs4FrdMap` (`NFS4_SPATIAL_EDIT_KINDS`); the AI line is `Nfs4SpeedFile`'s"""

    def spatial_edit_resource(self, resource_id: str, kind: str) -> str:
        if kind not in _AI_LINE_FILES:
            return resource_id
        import serializers.maps

        # the slices the AI line lies across
        return track_linked_resource(resource_id, getattr(serializers.maps, _AI_LINE_FILES[kind]))

    def spatial_textures(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List:
        # the textures are in the track's QFS (`NFS4_TRACK_TEXTURES`)
        from library.texture_refs import archive_textures
        from library.utils.id import path_to_name
        from serializers.maps import NFS4_TRACK_TEXTURES, Nfs4FrdMapSerializer

        names = Nfs4FrdMapSerializer().texture_names(read_data, resource_id, kind, handle_ids)
        if names is None:
            return super().spatial_textures(read_data, kind, handle_ids, resource_id)
        qfs_path = NFS4_TRACK_TEXTURES.path(resource_id)
        return archive_textures(qfs_path and path_to_name(qfs_path), names, "the track's QFS")

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[Dict]:
        chunk_set = None if chunks is None else set(chunks)
        wanted = lambda chunk: chunk_set is None or chunk in chunk_set
        handles = []
        if kind == 'road_point':
            for n, b in enumerate(nfs4_slice_blocks(read_data)):
                if wanted(b):
                    handles.append(self.spatial_handle(read_data, kind, str(n)))
        elif kind == 'terrain_vertex':
            for b, header in enumerate(read_data['blocks_headers']):
                if wanted(b):
                    handles += [
                        self.spatial_handle(read_data, kind, f'{b}/{i}') for i in range(header['num_vertices_high'])
                    ]
        elif kind == 'terrain_polygon':
            for b in range(len(read_data['blocks'])):
                if wanted(b):
                    polygons = (
                        self._polygon_handle(read_data, b, *place) for place in self._block_polygons(read_data, b)
                    )
                    handles += [h for h in polygons if h is not None]
        elif kind == 'prop':
            for prefix, b, chunk, _ in _object_chunks(read_data):
                for i, (header, obj) in enumerate(zip(chunk['object_headers'], chunk['objects'])):
                    if wanted(nfs4_object_chunk(read_data, b, header, obj)):
                        handles.append(self.spatial_handle(read_data, kind, f'{prefix}/{i}'))
        elif kind in ('light', 'sound'):
            field = 'lightsrc' if kind == 'light' else 'soundsrc'
            for b, block in enumerate(read_data['blocks']):
                if wanted(b):
                    handles += [self.spatial_handle(read_data, kind, f'{b}/{k}') for k in range(len(block[field]))]
        elif kind in _AI_LINE_FILES:
            # no spdFA.bin / spdRA.bin next to the track
            return []
        else:
            raise ValueError(f'Unknown spatial edit kind {kind}')
        return handles

    @staticmethod
    def _block_polygons(read_data, b: int) -> Iterator[Tuple[str, str, Optional[int], Dict]]:
        """(handle id "<b>/<chunk>/<k>" (`NFS4_POLYGON_CHUNKS`), data path, level of detail or None, record) of the
        polygons `Nfs4FrdMapSerializer._block_meshes` draws of block `b` but the lane markings (their vertices are no
        terrain vertex handles): its terrain chunks of every level and its block objects (drawn at every level)"""
        from serializers.maps import NFS4_LOD_POLYGON_CHUNKS, NFS4_OBJECT_POLYGON_CHUNKS

        trk_block = read_data['blocks'][b]
        chunks = [(name, lod) for lod, names in enumerate(NFS4_LOD_POLYGON_CHUNKS) for name in names]
        for name, lod in chunks + [(name, None) for name in NFS4_OBJECT_POLYGON_CHUNKS]:
            c = NFS4_POLYGON_CHUNKS.index(name)
            for k, polygon in enumerate(trk_block[name]):
                yield f'{b}/{c}/{k}', f'blocks/{b}/{name}/{k}', lod, polygon

    @staticmethod
    def _polygon_handle(
        read_data, b: int, polygon_id: str, path: str, lod: Optional[int], polygon: Dict
    ) -> Optional[Dict]:
        """A polygon of block `b` as the export draws it, its corners the terrain vertex handles at them; None for a
        polygon of fewer than 3 vertices"""
        # `_add_quads` with `NFS4_QUAD_SIDES` writes the quad in its stored order (nfs4.exe draws it 1, 0, 3, 2 in its
        # axes: the side the game draws is the front, counter-clockwise), its two triangles fan from v0
        corners = list(polygon['vertices'])
        corners = [v for k, v in enumerate(corners) if v != corners[k - 1]]
        if len(corners) < 3:
            return None
        _, c, k = polygon_id.split('/')
        if lod is None:
            label = f'Block {b}, block object polygon {k} of chunk {c}'
        else:
            label = f'Block {b}, {_TERRAIN_CHUNK_NAMES[int(c)]} polygon {k} (LOD {lod})'
        vertices = read_data['blocks'][b]['vertices']
        return track_polygon_handle(
            polygon_id,
            b,
            [_to_export(vertices[v]) for v in corners],
            [f'{b}/{v}' for v in corners],
            label,
            data_path=path,
            two_sided=bool(polygon['tex_flags']['two_sided']),
            lods=None if lod is None else [lod],
        )

    def _object(self, read_data, handle_id: str):
        """(chunk path, block index or None, index, header, object) of an extra object handle"""
        prefix, _, index = handle_id.rpartition('/')
        i = int(index)
        for chunk_prefix, b, chunk, path in _object_chunks(read_data):
            if chunk_prefix == prefix:
                return path, b, i, chunk['object_headers'][i], chunk['objects'][i]
        raise ValueError(f'Unknown extra object {handle_id}')

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> Dict:
        if kind == 'road_point':
            n = int(handle_id)
            b = nfs4_slice_blocks(read_data)[n]
            return {
                'id': handle_id,
                'chunk': b,
                'position': _to_export(read_data['vroad'][n]['ref_point']),
                'rotation': None,
                'label': f'Slice {n} (block {b})',
                'data_path': f'vroad/{n}',
            }
        if kind == 'terrain_vertex':
            b, i = (int(x) for x in handle_id.split('/'))
            lods = nfs4_vertex_lods(read_data['blocks_headers'][b], i)
            role = 'object' if lods is None else f'terrain, LOD {", ".join(str(x) for x in lods)}'
            return {
                'id': handle_id,
                'chunk': b,
                'position': _to_export(read_data['blocks'][b]['vertices'][i]),
                'rotation': None,
                'label': f'Block {b}, vertex {i} ({role})',
                'data_path': f'blocks/{b}/vertices/{i}',
                'lods': lods,
            }
        if kind == 'terrain_polygon':
            b = int(handle_id.split('/')[0])
            for polygon_id, path, lod, polygon in self._block_polygons(read_data, b):
                if polygon_id == handle_id:
                    handle = self._polygon_handle(read_data, b, polygon_id, path, lod, polygon)
                    if handle is not None:
                        return handle
            raise ValueError(f'No terrain polygon {handle_id}')
        if kind == 'prop':
            path, b, i, header, obj = self._object(read_data, handle_id)
            special = obj.get('special_data')
            rotation = (
                matrix_export_rotation(special['transform'])
                if header['type'] == 6 and special
                else [0.0, 0.0, 0.0, 1.0]
            )
            where = f'block {b}, chunk {handle_id.split("/")[1]}' if b is not None else f'global chunk {handle_id[1]}'
            type_name = _OBJECT_TYPE_NAMES.get(header['type'], str(header['type']))
            return {
                'id': handle_id,
                'chunk': nfs4_object_chunk(read_data, b, header, obj),
                'position': _to_export(nfs4_object_position(header, obj)),
                'rotation': rotation,
                'label': f'Object {i} of {where} ({type_name})',
                'data_path': f'{path}/object_headers/{i}',
                'match': {'object_ref': handle_id},
            }
        if kind in ('light', 'sound'):
            field = 'lightsrc' if kind == 'light' else 'soundsrc'
            b, k = (int(x) for x in handle_id.split('/'))
            source = read_data['blocks'][b][field][k]
            if kind == 'light':
                what = f'glow {source["glow"]}' if source['glow'] < 32 else 'off'
            else:
                what = f'sound {source["sound"]}, {"random" if source["mode"] == 1 else "loop"}'
            return {
                'id': handle_id,
                'chunk': b,
                'position': _to_export(source['position']),
                'rotation': None,
                'label': f'{"Light" if kind == "light" else "Sound"} {k} of block {b} ({what})',
                'data_path': f'blocks/{b}/{field}/{k}',
            }
        raise ValueError(f'Unknown spatial edit kind {kind}')

    def _field_block(self, *path):
        block = self
        for key in path:
            block = block.child if key == '*' else block.field_blocks_map[key]
        return block

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict:
        if kind == 'terrain_polygon':
            raise ValueError('Terrain polygons are moved by their vertices')
        target = _from_export(position)
        if kind == 'road_point':
            return self._move_slice(read_data, int(handle_id), target)
        if kind == 'terrain_vertex':
            return self._move_vertex(read_data, handle_id, target)
        if kind == 'prop':
            return self._move_object(read_data, handle_id, target, rotation)
        if kind in ('light', 'sound'):
            field = 'lightsrc' if kind == 'light' else 'soundsrc'
            b, k = (int(x) for x in handle_id.split('/'))
            point_block = self._field_block('blocks', '*', field, '*', 'position')
            return {f'blocks/{b}/{field}/{k}/position': stored_value(point_block, target)}
        raise ValueError(f'Unknown spatial edit kind {kind}')

    def _move_slice(self, read_data, n: int, target: Dict) -> Dict:
        vroad = read_data['vroad']
        point_block = self._field_block('vroad', '*', 'ref_point')
        vector_block = self._field_block('vroad', '*', 'forward')
        new_point = stored_value(point_block, target)
        if new_point == vroad[n]['ref_point']:
            return {}
        points = {n: new_point}
        changes = {f'vroad/{n}/ref_point': new_point}
        closed = nfs4_is_closed(read_data)
        # the forward vector of a slice points at the next one; the normal and right vectors stay square to it,
        # with their lengths (the files' vectors are 63 / 64 long)
        for m in (n - 1, n):
            if (m < 0 or m + 1 >= len(vroad)) and not closed:
                continue
            m %= len(vroad)
            next_m = (m + 1) % len(vroad)
            record = vroad[m]
            direction = _sub(points.get(next_m, vroad[next_m]['ref_point']), points.get(m, record['ref_point']))
            if _length(direction) < 1e-6:
                continue
            forward = _with_length(direction, _length(record['forward']))
            unit = _with_length(direction, 1)
            normal = _sub(record['normal'], _scale(unit, _dot(record['normal'], unit)))
            normal = _with_length(normal, _length(record['normal']))
            right = _with_length(xyz_cross(normal, forward), _length(record['right']))
            changes[f'vroad/{m}/forward'] = stored_value(vector_block, forward)
            changes[f'vroad/{m}/normal'] = stored_value(vector_block, normal)
            changes[f'vroad/{m}/right'] = stored_value(vector_block, right)
        return changes

    def _move_vertex(self, read_data, handle_id: str, target: Dict) -> Dict:
        b, i = (int(x) for x in handle_id.split('/'))
        vertex_block = self._field_block('blocks', '*', 'vertices', '*')
        new = stored_value(vertex_block, target)
        if new == read_data['blocks'][b]['vertices'][i]:
            return {}
        blocks = read_data['blocks']
        header = read_data['blocks_headers'][b]
        drawn_with = list(header['neighbors']) + [n['block'] for n in header['neighbour_data']]
        near = track_blocks_near(b, len(blocks), drawn_with)
        moved = {}
        # the copies where they were before the change
        before = lambda o, j, p: value_before_batch(read_data, f'blocks/{o}/vertices/{j}', p)
        places = (((o, j), before(o, j, p)) for o in near for j, p in enumerate(blocks[o]['vertices']))
        old = before(b, i, read_data['blocks'][b]['vertices'][i])
        for other, j in vertices_at(old, places):
            moved.setdefault(other, {})[j] = new
        changes = {}
        for block_i, vertices in moved.items():
            changes.update({f'blocks/{block_i}/vertices/{j}': v for j, v in vertices.items()})
            changes.update(self._block_road_changes(read_data, block_i, vertices))
        return changes

    def _block_road_changes(self, read_data, b: int, moved: Dict[int, Dict]) -> Dict:
        """The values of block `b` made again after its `moved` vertices (index: new position): the bounds, the road
        records (`nfs4_road_records`) and the rectangle (`nfs4_grown_rectangle`)"""
        header = read_data['blocks_headers'][b]
        block = read_data['blocks'][b]
        vertices = [moved.get(j, v) for j, v in enumerate(block['vertices'])]
        bounds_block = self._field_block('blocks_headers', '*', 'bounds_min')
        stored_bounds = lambda bounds: tuple(stored_value(bounds_block, p) for p in bounds)
        records, bounds = nfs4_road_records(
            block['polygon_vroad_data'],
            block['polygons_high_res_track'],
            vertices,
            (header['bounds_min'], header['bounds_max']),
            set(moved),
            stored_bounds,
        )
        changes = {}
        if bounds != (header['bounds_min'], header['bounds_max']):
            changes[f'blocks_headers/{b}/bounds_min'], changes[f'blocks_headers/{b}/bounds_max'] = bounds
        vector_block = self._field_block('blocks', '*', 'polygon_vroad_data', '*', 'normal')
        for r, values in records.items():
            for key, value in values.items():
                if key in ('normal', 'forward'):
                    value = stored_value(vector_block, value)
                if value != block['polygon_vroad_data'][r][key]:
                    changes[f'blocks/{b}/polygon_vroad_data/{r}/{key}'] = value
        rectangle = nfs4_grown_rectangle(header['bounds'], list(moved.values()))
        if rectangle != header['bounds']:
            corner_block = self._field_block('blocks_headers', '*', 'bounds', '*')
            for k, corner in enumerate(rectangle):
                value = stored_value(corner_block, corner)
                if value != header['bounds'][k]:
                    changes[f'blocks_headers/{b}/bounds/{k}'] = value
        return changes

    def _move_object(self, read_data, handle_id: str, target: Dict, rotation) -> Dict:
        path, b, i, header, obj = self._object(read_data, handle_id)
        object_path = f'{path}/objects/{i}'
        delta = _sub(target, nfs4_object_position(header, obj))
        changes = {}
        point_block = self._field_block('global_objects_0', 'object_headers', '*', 'pt')
        moved = _length(delta) > 1e-9
        if header['type'] == 3 and (obj.get('anim_data') or {}).get('keyframes'):
            keyframe_block = self._field_block(*_OBJECTS, 'anim_data', '*', 'keyframes', '*', 'pt')
            if moved:
                for k, keyframe in enumerate(obj['anim_data']['keyframes']):
                    changes[f'{object_path}/anim_data/keyframes/{k}/pt'] = stored_value(
                        keyframe_block, _add(keyframe['pt'], delta)
                    )
        elif header['type'] == 1:
            if moved:
                changes.update(self._object_vertices(object_path, [_add(v, delta) for v in obj['vertices']]))
        elif moved:
            changes[f'{path}/object_headers/{i}/pt'] = stored_value(point_block, _add(header['pt'], delta))
            if header['type'] == 6 and obj.get('special_data'):
                changes[f'{object_path}/special_data/location'] = stored_value(
                    self._field_block(*_OBJECTS, 'special_data', '*', 'location'),
                    _add(obj['special_data']['location'], delta),
                )
            if header['type'] == 4 and b is not None:
                # the block's collision reference of the object; a global object's index names no reference of
                # its own
                refs = read_data['blocks'][b]['xobj']
                k = header['index']
                if 0 <= k < len(refs):
                    ref_block = self._field_block('blocks', '*', 'xobj', '*', 'pt')
                    changes[f'blocks/{b}/xobj/{k}/pt'] = stored_value(ref_block, _add(refs[k]['pt'], delta))
        if rotation is not None and header['type'] != 2:
            current = self.spatial_handle(read_data, 'prop', handle_id)['rotation']
            angle = yaw_of(rotation) - yaw_of(current)
            if abs(angle) > 1e-9:
                changes.update(self._turn_object(read_data, path, i, header, obj, angle, changes))
        return changes

    def _object_vertices(self, object_path: str, vertices: List[Dict]) -> Dict:
        vertex_block = self._field_block(*_OBJECTS, 'vertices', '*')
        return {f'{object_path}/vertices/{j}': stored_value(vertex_block, v) for j, v in enumerate(vertices)}

    def _turn_object(self, read_data, path: str, i: int, header: Dict, obj: Dict, angle: float, changes: Dict) -> Dict:
        object_path = f'{path}/objects/{i}'
        if header['type'] == 6 and obj.get('special_data'):
            # M' = M G^T: the row vectors turned after the transform (G: the turn in the game's axes)
            m = obj['special_data']['transform']
            rows = [{'x': m[r * 3], 'y': m[r * 3 + 1], 'z': m[r * 3 + 2]} for r in range(3)]
            turned = [rotate_export_yaw(row, angle) for row in rows]
            matrix_block = self._field_block(*_OBJECTS, 'special_data', '*', 'transform')
            return {
                f'{object_path}/special_data/transform': stored_value(
                    matrix_block, [r[c] for r in turned for c in 'xyz']
                )
            }
        # the vertices turn around the object's position: relative to it but for a static object (type 1)
        vertices = [changes.get(f'{object_path}/vertices/{j}', v) for j, v in enumerate(obj['vertices'])]
        if header['type'] == 1:
            pivot = {c: sum(v[c] for v in vertices) / max(len(vertices), 1) for c in 'xyz'}
            turned = [_add(pivot, rotate_export_yaw(_sub(v, pivot), angle)) for v in vertices]
        else:
            turned = [rotate_export_yaw(v, angle) for v in vertices]
        changes = self._object_vertices(object_path, turned)
        if header['type'] == 4:
            # a knocked object lies turned by RotY(-facing) of its vertices as stored (0x436a20, NFS3's
            # `ExtraObjectBlock.facing`): turned by `angle`, its facing turns by -angle (1/256 turns, a signed byte)
            facing = (header['facing'] - round(angle / (2 * math.pi) * 256) + 128) % 256 - 128
            if facing != header['facing']:
                changes[f'{path}/object_headers/{i}/facing'] = facing
        return changes


class Nfs4SpeedFileSpatialEditable(TrackLinkedSpatialEditable):
    """The AI line of `spdFA.bin` (`Nfs4SpeedFile`), the kind `ai_line` of its track (`Nfs4TrackSpatialEditable`
    hands the track's resource id over as `track_id`): a point per slice, the slice centre + its right vector x
    `line_offsets` of the slice; a move keeps the part of it across the road"""

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[Dict]:
        track = self._track()
        blocks = nfs4_slice_blocks(track)
        count = min(len(read_data['line_offsets']), len(track['vroad']))
        return [
            self._handle(read_data, track, blocks, s)
            for s in range(count)
            if chunks is None or blocks[s] in set(chunks)
        ]

    def _handle(self, read_data, track, blocks, s: int) -> Dict:
        speed = read_data['speeds'][s // 2] if s // 2 < len(read_data['speeds']) else None
        lane = read_data['lanes'][s]['lane'] if s < len(read_data['lanes']) else None
        return {
            'id': str(s),
            'chunk': blocks[s],
            'position': _to_export(nfs4_ai_line_point(track['vroad'][s], read_data['line_offsets'][s])),
            'rotation': None,
            'label': f'AI line at slice {s} (offset {read_data["line_offsets"][s]:.2f}, speed {speed} m/s, lane {lane})',
        }

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> Dict:
        track = self._track()
        return self._handle(read_data, track, nfs4_slice_blocks(track), int(handle_id))

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict:
        s = int(handle_id)
        record = self._track()['vroad'][s]
        right = record['right']
        offset = _dot(_sub(_from_export(position), record['ref_point']), right) / max(_dot(right, right), 1e-9)
        return {f'line_offsets/{s}': stored_value(self.field_blocks_map['line_offsets'].child, offset)}
