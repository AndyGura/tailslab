"""Spatial edits of NFS2 / NFS2 SE tracks (library/spatial_edit.py): the TRK's terrain vertices and polygons, props,
sound sources and type 10 points, the road slices and track-wide props of its COL file (`TrkMap.spatial_edit_resource`:
those kinds are the COL's, `MapColFile` takes their moves).

A prop turns as the game can draw it turned (nfs2sen.exe BWorld_DrawProps 0x435d10): an animated prop's keyframes
turn (their quaternions, their positions around the first one); a static prop becomes an animated prop of two equal
keyframes carrying the rotation (the game plays keyframe 0 to 1, the same pose); a special prop, which the game draws
unrotated while it stands, gets its model turned: its prop description when no other prop uses it, else a copy of it
appended to the prop descriptions.

Export space = the game's axes with y and z swapped, as `TrkMapSerializer` writes the chunks: [x, z, y], meters.
"""

import copy
from math import sqrt
from typing import Dict, List, Optional, Tuple

from library.read_blocks import FixedPointBlock
from library.spatial_edit import (
    SpatialEditable,
    cross_vector,
    read_back_value,
    stored_value,
    terrain_polygon_spatial_edit_kind,
    track_blocks_near,
    track_polygon_handle,
    unit_vector,
    value_before_batch,
    vertices_at,
)
from resources.eac.fields.misc import Point3D, Quaternion

# the stored forms of the values a move changes (as the record fields declare them)
_POSITION_16_16 = Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True))
_VERTEX_8_8 = Point3D(child=FixedPointBlock(length=2, fraction_bits=8, is_signed=True))
_VECTOR_1_7 = Point3D(child=FixedPointBlock(length=1, fraction_bits=7, is_signed=True))
_QUATERNION_2_14 = Quaternion(child=FixedPointBlock(length=2, fraction_bits=14, is_signed=True))
# the slices' unit vectors are stored at most this long (127 / 128: the game's slices have 126..127 / 128)
_VECTOR_LENGTH = 127 / 128

# a move shorter than this (m) leaves a 16.16 position as it is: the GUI sends float32 positions, whose noise would
# change the stored value (and a slice's vectors with it)
_NO_MOVE = 1e-3

# a turn smaller than this (radians) leaves a prop as it is
_NO_TURN = 1e-4

# the prop lists of a TRK block or a COL file the game draws (BWorld_DrawBlocks 0x4361a0: slot +0x460 / +0x464 /
# +0x468)
PROP_LISTS = ('props_7', 'props_18', 'props_19')
# a prop record's prop_descr_idx is a byte
_MAX_PROP_DESCRIPTIONS = 256

# the polygon sets of a TRK block by the game's set number 0..5 (a level's terrain, then what it draws over it) and
# the level of detail drawing each: 0 the highest, as the export names the levels' meshes (`_lod<n>_`, `TRK_LODS` of
# serializers/maps.py) and the track viewer shows them
POLYGON_SETS = (
    ('low_polygons', 2),
    ('low_extra_polygons', 2),
    ('medium_polygons', 1),
    ('medium_extra_polygons', 1),
    ('high_polygons', 0),
    ('high_extra_polygons', 0),
)

NFS2_TRACK_SPATIAL_EDIT_KINDS = [
    {
        'kind': 'prop',
        'title': 'Props',
        'description': 'Move and turn the props of the TRK blocks (props_7 / props_18 / props_19 records, global '
        "positions). A special prop's track object (the record of track_objects it names) moves with it, an animated "
        "prop's keyframes all move and turn with it. A turned static prop becomes an animated prop of two equal "
        "keyframes (the game's turned prop); a turned special prop gets its model turned (a copy of it when other "
        'props use it)',
        'translate_axes': 'xyz',
        'rotate_axes': 'xyz',
        'pick_entities': True,
    },
    {
        'kind': 'terrain_vertex',
        'title': 'Terrain',
        'description': "Move terrain vertices (8.8 fixed point, relative to the block's position); several selected "
        'vertices also turn around their centre. A vertex shows at the levels of detail whose polygons use it; the '
        "vertices at the same place in the block, the blocks before and after it (the previous block's first `nv8` "
        "vertices are copies of this block's, stored relative to it; a copy the next block has no vertex at is a "
        'vertex of its own) and the blocks drawn with it (its `block_numbers`) move with it',
        'translate_axes': 'xyz',
        'rotate_axes': 'xyz',
        'deforms_mesh': True,
    },
    terrain_polygon_spatial_edit_kind(
        'terrain_vertex',
        "A polygon is a quad of a TRK block's polygon sets: the terrain of a level of detail and what the level draws "
        "over it (rails, fences), shown at its level. Its texture is an entry of the COL file's texture map "
        "(textures_map: an image of the track's QFS with its orientation and drawing flags), which every polygon and "
        'prop drawn with the entry shares',
    ),
    {
        'kind': 'road_point',
        'title': 'Road',
        'description': 'Move the road slices of the COL file (collision_data: the road centre line the physics and '
        'the AI walk, 8 per block). The forward vector of the slice and of the previous one points to the next slice '
        'again, their right and normal vectors turn with it, keeping the bank',
        'translate_axes': 'xyz',
        'rotate_axes': '',
    },
    {
        'kind': 'col_prop',
        'title': 'Track props',
        'description': "Move and turn the track-wide props of the COL file (its props_7 records). An animated prop's "
        'keyframes all move and turn with it, a turned static prop becomes an animated prop of two equal keyframes',
        'translate_axes': 'xyz',
        'rotate_axes': 'xyz',
        'pick_entities': True,
    },
    {
        'kind': 'sound',
        'title': 'Sounds',
        'description': "Move the sound sources of the TRK blocks (sound_sources records: a sample of the track's "
        'ambient sound bank TRAMB<nn>.BNK, heard around the blocks near the view)',
        'translate_axes': 'xyz',
        'rotate_axes': '',
        'icon': 'volume_up',
    },
    {
        'kind': 'point_10',
        'title': 'Points (type 10)',
        'description': 'Move the points of the extrablocks type 10 of the TRK blocks (points_10, a position and a '
        'number: the game loads them and does not read them)',
        'translate_axes': 'xyz',
        'rotate_axes': '',
        'icon': 'place',
    },
]

# the point records of the TRK blocks by kind: their extrablock type
POINT_KINDS = {'sound': 'sound_sources', 'point_10': 'points_10'}

# the kinds of the COL file
COL_KINDS = ('road_point', 'col_prop')


def to_export(p: Dict) -> List[float]:
    return [p['x'], p['z'], p['y']]


def from_export(v: List[float]) -> Dict:
    return {'x': float(v[0]), 'y': float(v[2]), 'z': float(v[1])}


def trk_blocks(read_data) -> List[Tuple[int, int, Dict]]:
    """(superblock index, index in it, block) of every block, in block order (chunk index)"""
    return [(s, k, b) for s, sb in enumerate(read_data['superblocks']) for k, b in enumerate(sb['blocks'])]


def next_block(read_data, b: int) -> int:
    """The block whose position the first `nv8` vertices of block `b` are relative to (block 0 after the last)"""
    return b + 1 if b < len(read_data['block_positions']) - 1 else 0


def previous_block(read_data, b: int) -> int:
    """The block whose first `nv8` vertices are relative to block `b`'s position (the last block before block 0)"""
    return b - 1 if b > 0 else len(read_data['block_positions']) - 1


def vertex_world(read_data, block: Dict, b: int, i: int) -> Dict:
    """Position of vertex `i` of block `b` in the world (game axes)"""
    base = read_data['block_positions'][next_block(read_data, b) if i < block['nv8'] else b]
    v = block['vertices'][i]
    return {c: base[c] + v[c] for c in 'xyz'}


def _extrablocks(holder: Dict, kind: str):
    return [(e, eb) for e, eb in enumerate(holder['extrablocks']) if eb['type'] == kind]


def prop_records(holder: Dict) -> List[Tuple[int, int, Dict]]:
    """(extrablock index, record index, record) of the props of a TRK block or a COL file (`PROP_LISTS`), placed ones
    only (static, animated with keyframes, special)"""
    return [
        (e, r, record)
        for e, eb in enumerate(holder['extrablocks'])
        if eb['type'] in PROP_LISTS
        for r, record in enumerate(eb['data_records']['data'])
        if _position_fits_type(record)
        and (record['type'] in ('static_prop', 'special_prop') or record['position']['data']['frames'])
    ]


# the keys of the position data of each prop type (`PropExtraDataRecord.position` picks its block by `type`)
_POSITION_KEYS = {'static_prop': 'x', 'animated_prop': 'frames', 'special_prop': 'position'}


def _position_fits_type(record: Dict) -> bool:
    """The record's position data is of its type's block: a record whose `type` was changed alone (in the Data view)
    is left out, not drawn nor edited, until its position is of that type again"""
    key = _POSITION_KEYS.get(record['type'])
    data = record['position']['data']
    return key is not None and isinstance(data, dict) and key in data


def prop_position(record: Dict) -> Dict:
    """The position of a prop record (an animated one's first keyframe)"""
    position = record['position']['data']
    if record['type'] == 'special_prop':
        return position['position']
    if record['type'] == 'animated_prop':
        return position['frames'][0]['position']
    return position


def _unmoved(old: Dict, target: Dict) -> bool:
    return all(abs(target[c] - old[c]) < _NO_MOVE for c in 'xyz')


def _prop_move_values(path: str, record: Dict, target: Dict) -> Dict:
    """The changes moving a prop record (at `path`) to `target`: an animated one's keyframes by the same offset"""
    if _unmoved(prop_position(record), target):
        return {}
    position = record['position']['data']
    if record['type'] == 'animated_prop':
        start = position['frames'][0]['position']
        return {
            f'{path}/position/data/frames/{k}/position': stored_value(
                _POSITION_16_16, {c: frame['position'][c] + target[c] - start[c] for c in 'xyz'}
            )
            for k, frame in enumerate(position['frames'])
        }
    if record['type'] == 'special_prop':
        return {f'{path}/position/data/position': stored_value(_POSITION_16_16, target)}
    return {f'{path}/position/data': stored_value(_POSITION_16_16, target)}


# a static prop turned becomes an animated prop of two keyframes: its size (block_size, type, prop_descr_idx, num_frames,
# anim_delay, 2 x (position, orientation)) and delay (sim ticks per keyframe, nfs2sen.exe's default)
_TURNED_STATIC_PROP_SIZE = 8 + 2 * 20
_TURNED_STATIC_PROP_DELAY = 6


def _q_mul(a: Tuple, b: Tuple) -> Tuple:
    """Quaternion product a b, (x, y, z, w)"""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def _q_unit(q: Tuple) -> Tuple:
    length = sqrt(sum(c * c for c in q))
    return tuple(c / length for c in q) if length > 1e-9 else (0.0, 0.0, 0.0, 1.0)


def _q_rotate(q: Tuple, v: Dict) -> Dict:
    """v turned by q (v' = q v q^-1), as the game turns a prop's vertices"""
    x, y, z, w = q
    tx, ty, tz = 2 * (y * v['z'] - z * v['y']), 2 * (z * v['x'] - x * v['z']), 2 * (x * v['y'] - y * v['x'])
    return {
        'x': v['x'] + w * tx + y * tz - z * ty,
        'y': v['y'] + w * ty + z * tx - x * tz,
        'z': v['z'] + w * tz + x * ty - y * tx,
    }


def _game_rotation(rotation: List[float]) -> Tuple:
    """A rotation of export space ([x, y, z, w]; the game's y and z swapped mirror its axis and its angle) in the
    game's axes, the inverse of `_export_rotation`"""
    x, y, z, w = rotation
    return -x, -z, -y, w


def _export_rotation(q: Tuple) -> List[float]:
    """A rotation of the game's axes in export space, as the serializer writes the props' quaternions"""
    x, y, z, w = q
    return [-x, -z, -y, w]


def _prop_orientation(record: Dict) -> Tuple:
    """The rotation the game draws a prop with: an animated prop's first keyframe, none for the others"""
    if record['type'] == 'animated_prop':
        o = record['position']['data']['frames'][0]['orientation']
        return _q_unit((o['x'], o['y'], o['z'], o['w']))
    return 0.0, 0.0, 0.0, 1.0


def prop_rotation(record: Dict) -> List[float]:
    """The rotation of a prop's handle, export space"""
    return _export_rotation(_prop_orientation(record))


def _prop_turn(record: Dict, rotation: Optional[List[float]]) -> Optional[Tuple]:
    """The turn (game axes) taking a prop from its rotation to `rotation`, None for (almost) none"""
    if rotation is None:
        return None
    old = _prop_orientation(record)
    turn = _q_unit(_q_mul(_q_unit(_game_rotation(rotation)), (-old[0], -old[1], -old[2], old[3])))
    return None if 2 * sqrt(sum(c * c for c in turn[:3])) < _NO_TURN else turn


def _stored_quaternion(q: Tuple) -> Dict:
    return stored_value(_QUATERNION_2_14, dict(zip('xyzw', q)))


def prop_changes(prefix: str, holder: Dict, e: int, r: int, target: Dict, rotation: Optional[List[float]]) -> Dict:
    """The changes moving record `r` of the prop list `e` of `holder` (a TRK block at `prefix`, the COL file at '') to
    `target` and turning it to `rotation` (export space; see the module docstring)"""
    record = holder['extrablocks'][e]['data_records']['data'][r]
    path = f'{prefix}extrablocks/{e}/data_records/data/{r}'
    turn = _prop_turn(record, rotation)
    if turn is None:
        return _prop_move_values(path, record, target)
    if _unmoved(prop_position(record), target):
        # turned where it stands: its stored position, not the GUI's float32 one
        target = prop_position(record)
    position = record['position']['data']
    if record['type'] == 'animated_prop':
        # the keyframes turn around the first one
        start = position['frames'][0]['position']
        changes = {}
        for k, frame in enumerate(position['frames']):
            offset = _q_rotate(turn, {c: frame['position'][c] - start[c] for c in 'xyz'})
            o = frame['orientation']
            changes[f'{path}/position/data/frames/{k}/position'] = stored_value(
                _POSITION_16_16, {c: target[c] + offset[c] for c in 'xyz'}
            )
            changes[f'{path}/position/data/frames/{k}/orientation'] = _stored_quaternion(
                _q_mul(turn, (o['x'], o['y'], o['z'], o['w']))
            )
        return changes
    if record['type'] == 'static_prop':
        frame = {'position': stored_value(_POSITION_16_16, target), 'orientation': _stored_quaternion(turn)}
        return {
            path: {
                **record,
                'block_size': _TURNED_STATIC_PROP_SIZE,
                'type': 'animated_prop',
                'position': {
                    'choice_index': 1,
                    'data': {
                        'num_frames': 2,
                        'anim_delay': _TURNED_STATIC_PROP_DELAY,
                        'frames': [frame, copy.deepcopy(frame)],
                    },
                },
            }
        }
    # a special prop: its model turned
    changes = _prop_move_values(path, record, target)
    descriptions = _extrablocks(holder, 'prop_descriptions')
    d = record['prop_descr_idx']
    if not descriptions or d >= len(descriptions[0][1]['data_records']['data']):
        return changes
    de, models_block = descriptions[0]
    models = models_block['data_records']['data']
    models_path = f'{prefix}extrablocks/{de}/data_records/data'
    turned = [stored_value(_VERTEX_8_8, _q_rotate(turn, v)) for v in models[d]['vertices']]
    users = sum(
        1
        for eb in holder['extrablocks']
        if eb['type'] in PROP_LISTS
        for other in eb['data_records']['data']
        if other['prop_descr_idx'] == d
    )
    if users <= 1:
        changes[f'{models_path}/{d}/vertices'] = turned
    elif len(models) < _MAX_PROP_DESCRIPTIONS:
        model = copy.deepcopy(models[d])
        model['vertices'] = turned
        changes[models_path] = models + [model]
        changes[f'{path}/prop_descr_idx'] = len(models)
    return changes


def slice_frame(forward: List[float], old_right: List[float]) -> Optional[Tuple[List[float], List[float]]]:
    """The right and normal vectors of a slice heading `forward` (a unit vector), keeping the bank of `old_right`: the
    old right vector made perpendicular to the new forward one; normal = forward x right, as the game's slices
    have them"""
    dot = sum(old_right[k] * forward[k] for k in range(3))
    right = unit_vector([old_right[k] - dot * forward[k] for k in range(3)])
    if right is None:
        # the old right vector along the new forward one: a horizontal one
        right = unit_vector([forward[2], 0.0, -forward[0]])
    if right is None:
        return None
    return right, cross_vector(forward, right)


def _stored_vector(v: List[float]) -> Dict:
    return stored_value(_VECTOR_1_7, {c: v[k] * _VECTOR_LENGTH for k, c in enumerate('xyz')})


def collision_slices(col_data) -> Tuple[Optional[int], List[Dict]]:
    """(extrablock index, records) of the COL's collision_data (the road slices)"""
    for e, eb in _extrablocks(col_data, 'collision_data'):
        return e, eb['data_records']['data']
    return None, []


class Nfs2TrackSpatialEditable(SpatialEditable):
    """Spatial edits of `TrkMap`: terrain vertices, terrain polygons (ids `<block>/<set>/<polygon>`, `POLYGON_SETS`)
    and props of the blocks; the road slices and the track-wide props are the COL file's (`spatial_edit_resource`)"""

    def spatial_edit_resource(self, resource_id: str, kind: str) -> str:
        if kind in COL_KINDS:
            from library.utils.id import path_to_name
            from serializers.maps import NFS2_TRACK_COL

            col_path = NFS2_TRACK_COL.path(resource_id)
            if not col_path:
                raise ValueError('The COL file of the track was not found')
            return path_to_name(col_path.replace('\\', '/'))
        return resource_id

    def spatial_textures(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List:
        # the textures are in the track's QFS, picked through the COL's texture map
        from library.texture_refs import archive_textures
        from library.utils.id import path_to_name
        from serializers.maps import NFS2_TRACK_TEXTURES, TrkMapSerializer

        names = TrkMapSerializer().texture_names(read_data, resource_id, kind, handle_ids)
        if names is None:
            return super().spatial_textures(read_data, kind, handle_ids, resource_id)
        qfs_path = NFS2_TRACK_TEXTURES.path(resource_id)
        return archive_textures(qfs_path and path_to_name(qfs_path), names, "the track's QFS")

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[Dict]:
        chunk_set = None if chunks is None else set(chunks)
        blocks = trk_blocks(read_data)
        memo = {}
        handles = []
        for b, (_, _, block) in enumerate(blocks):
            if chunk_set is not None and b not in chunk_set:
                continue
            if kind == 'terrain_vertex':
                # its own vertices and the copies no own vertex stands at
                handles += [
                    self._handle(read_data, blocks, kind, f'{b}/{i}', memo)
                    for i, place in enumerate(self._vertex_handle_places(read_data, blocks, b, memo))
                    if place == (b, i)
                ]
            elif kind == 'terrain_polygon':
                handles += [
                    handle
                    for s, (field, _) in enumerate(POLYGON_SETS)
                    for p in range(len(block[field]))
                    for handle in [self._polygon_handle(read_data, blocks, b, s, p, memo)]
                    if handle is not None
                ]
            elif kind == 'prop':
                handles += [self._handle(read_data, blocks, kind, f'{b}/{e}/{r}') for e, r, _ in prop_records(block)]
            elif kind in POINT_KINDS:
                handles += [
                    self._handle(read_data, blocks, kind, f'{b}/{e}/{r}')
                    for e, eb in _extrablocks(block, POINT_KINDS[kind])
                    for r in range(len(eb['data_records']['data']))
                ]
            else:
                raise ValueError(f'Unknown spatial edit kind {kind}')
        return handles

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> Dict:
        # the terrain's vertex places shared by the handles read back after a change
        memo = read_back_value(('nfs2_terrain', id(read_data)), dict)
        if kind == 'terrain_polygon':
            handle = self._polygon_handle(
                read_data, trk_blocks(read_data), *(int(x) for x in handle_id.split('/')), memo
            )
            if handle is None:
                raise ValueError(f'No terrain polygon {handle_id}')
            return handle
        return self._handle(read_data, trk_blocks(read_data), kind, handle_id, memo)

    def _vertex_handle_places(self, read_data, blocks, b: int, memo: Dict) -> List[Tuple[int, int]]:
        """(block, vertex) of the `terrain_vertex` handle at each vertex of block `b` (`memo`: those of the blocks
        found before): an own vertex's (from nv8 on) itself; a copy of the next block's vertex (below nv8) the next
        block's own vertex at its place, else this block's, else itself (a copy no own vertex stands at, a vertex of
        its own: 14..63 per NFS2 / NFS2 SE track)"""
        key = ('places', b)
        if key not in memo:
            _, _, block = blocks[b]
            n = next_block(read_data, b)
            own = [
                ((p, w), vertex_world(read_data, blocks[p][2], p, w))
                for p in dict.fromkeys((n, b))
                for w in range(blocks[p][2]['nv8'], len(blocks[p][2]['vertices']))
            ]
            # a copy has the values of its vertex (relative to the same block): the same floats
            exact = {}
            for place, p in own:
                exact.setdefault((p['x'], p['y'], p['z']), place)
            places = []
            for i in range(len(block['vertices'])):
                if i >= block['nv8']:
                    places.append((b, i))
                    continue
                p = vertex_world(read_data, block, b, i)
                found = exact.get((p['x'], p['y'], p['z'])) or next(iter(vertices_at(p, own)), None)
                places.append(found or (b, i))
            memo[key] = places
        return memo[key]

    def _vertex_lods(self, read_data, blocks, b: int, memo: Dict) -> Dict[Tuple[int, int], List[int]]:
        """The levels of detail (`POLYGON_SETS`) whose polygons use each `terrain_vertex` handle of block `b`, by (block,
        vertex): the polygons of the block and of the previous one (whose copies of its vertices are its handles)"""
        key = ('lods', b)
        if key not in memo:
            lods = {}
            for p in dict.fromkeys((previous_block(read_data, b), b)):
                places = self._vertex_handle_places(read_data, blocks, p, memo)
                block = blocks[p][2]
                for field, lod in POLYGON_SETS:
                    for polygon in block[field]:
                        for v in polygon['vertices']:
                            if v < len(places) and places[v][0] == b:
                                lods.setdefault(places[v], set()).add(lod)
            memo[key] = {place: sorted(levels) for place, levels in lods.items()}
        return memo[key]

    def _polygon_handle(self, read_data, blocks, b: int, s: int, p: int, memo: Dict) -> Optional[Dict]:
        """Polygon `p` of set `s` (`POLYGON_SETS`) of block `b` as the export draws it: its vertices in their stored
        order (the export's quad, whose triangles fan from the first; consecutive vertices of one handle make one
        corner), at the `terrain_vertex` handles there (a copy of the next block's vertex: that vertex's handle).
        Drawn from both sides: nfs2sea.exe culls none of the track's polygons (R3dfx_PolyQuad 0x42b6b0). None for one
        of fewer than 3 corners or with a vertex index past the block's vertices"""
        bs, bk, block = blocks[b]
        field, lod = POLYGON_SETS[s]
        polygon = block[field][p]
        places = self._vertex_handle_places(read_data, blocks, b, memo)
        if any(v >= len(places) for v in polygon['vertices']):
            return None
        corners = [places[v] for v in polygon['vertices']]
        corners = [c for k, c in enumerate(corners) if c != corners[k - 1]]
        if len(corners) < 3:
            return None
        return track_polygon_handle(
            f'{b}/{s}/{p}',
            b,
            [to_export(vertex_world(read_data, blocks[q][2], q, w)) for q, w in corners],
            [f'{q}/{w}' for q, w in corners],
            f'Block {b}, {field[: -len("_polygons")].replace("_", " ")} polygon {p} (LOD {lod})',
            data_path=f'superblocks/{bs}/blocks/{bk}/{field}/{p}',
            two_sided=True,
            lods=[lod],
        )

    def _handle(self, read_data, blocks, kind: str, handle_id: str, memo: Optional[Dict] = None) -> Dict:
        if kind == 'terrain_vertex':
            b, i = (int(x) for x in handle_id.split('/'))
            s, k, block = blocks[b]
            lods = self._vertex_lods(read_data, blocks, b, {} if memo is None else memo).get((b, i))
            details = [f'relative to block {next_block(read_data, b)}'] if i < block['nv8'] else []
            if lods:
                details.append(f'LOD {", ".join(str(lod) for lod in lods)}')
            return {
                'id': handle_id,
                'chunk': b,
                'position': to_export(vertex_world(read_data, block, b, i)),
                'rotation': None,
                'label': f'Block {b}, vertex {i}' + (f' ({"; ".join(details)})' if details else ''),
                'data_path': f'superblocks/{s}/blocks/{k}/vertices/{i}',
                # shown at every level when no polygon uses it
                'lods': lods or None,
            }
        if kind == 'prop':
            b, e, r = (int(x) for x in handle_id.split('/'))
            s, k, block = blocks[b]
            record = block['extrablocks'][e]['data_records']['data'][r]
            return {
                'id': handle_id,
                'chunk': b,
                'position': to_export(prop_position(record)),
                'rotation': prop_rotation(record),
                'label': f'Prop {r} of block {b} ({record["type"].replace("_", " ")}, model {record["prop_descr_idx"]})',
                'data_path': f'superblocks/{s}/blocks/{k}/extrablocks/{e}/data_records/data/{r}',
                'match': {'prop_id': handle_id},
            }
        if kind in POINT_KINDS:
            b, e, r = (int(x) for x in handle_id.split('/'))
            s, k, block = blocks[b]
            record = block['extrablocks'][e]['data_records']['data'][r]
            if kind == 'sound':
                played = 'now and then' if record['mode'] == 1 else 'all the time'
                label = f'Sound source of block {b} (sample {record["sound"]}, {played})'
            else:
                label = f'Point {r} of block {b} (value {record["value"]})'
            return {
                'id': handle_id,
                'chunk': b,
                'position': to_export(record['position']),
                'rotation': None,
                'label': label,
                'data_path': f'superblocks/{s}/blocks/{k}/extrablocks/{e}/data_records/data/{r}',
            }
        raise ValueError(f'Unknown spatial edit kind {kind}')

    @staticmethod
    def _world_before_batch(read_data, blocks, b: int, i: int) -> Dict:
        """`vertex_world` of vertex `i` of block `b` as it was before the change being made (`value_before_batch`)"""
        s, k, block = blocks[b]
        base = read_data['block_positions'][next_block(read_data, b) if i < block['nv8'] else b]
        v = value_before_batch(read_data, f'superblocks/{s}/blocks/{k}/vertices/{i}', block['vertices'][i])
        return {c: base[c] + v[c] for c in 'xyz'}

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict:
        if kind == 'terrain_polygon':
            raise ValueError('Terrain polygons are moved by their vertices')
        target = from_export(position)
        blocks = trk_blocks(read_data)
        if kind == 'terrain_vertex':
            b, i = (int(x) for x in handle_id.split('/'))
            s, k, block = blocks[b]
            drawn_with = [
                n for _, numbers in _extrablocks(block, 'block_numbers') for n in numbers['data_records']['data']
            ]
            near = track_blocks_near(b, len(blocks), drawn_with)
            changes = {}
            # its copies, each stored relative to its own block (the first nv8 vertices of a block: to the next one),
            # where they were before the change
            places = (
                ((p, j), self._world_before_batch(read_data, blocks, p, j))
                for p in near
                for j in range(len(blocks[p][2]['vertices']))
            )
            old = self._world_before_batch(read_data, blocks, b, i)
            for p, j in vertices_at(old, places):
                ps, pk, other = blocks[p]
                base = read_data['block_positions'][next_block(read_data, p) if j < other['nv8'] else p]
                changes[f'superblocks/{ps}/blocks/{pk}/vertices/{j}'] = stored_value(
                    _VERTEX_8_8, {c: target[c] - base[c] for c in 'xyz'}
                )
            return changes
        if kind == 'prop':
            b, e, r = (int(x) for x in handle_id.split('/'))
            s, k, block = blocks[b]
            record = block['extrablocks'][e]['data_records']['data'][r]
            changes = prop_changes(f'superblocks/{s}/blocks/{k}/', block, e, r, target, rotation)
            if record['type'] == 'special_prop' and not _unmoved(prop_position(record), target):
                # the track object the car collides with stands at the same place
                special = record['position']['data']['special_idx'] & 0xFF
                for oe, objects in _extrablocks(block, 'track_objects'):
                    if special < len(objects['data_records']['data']):
                        changes[f'superblocks/{s}/blocks/{k}/extrablocks/{oe}/data_records/data/{special}/position'] = (
                            stored_value(_POSITION_16_16, target)
                        )
            return changes
        if kind in POINT_KINDS:
            b, e, r = (int(x) for x in handle_id.split('/'))
            s, k, block = blocks[b]
            record = block['extrablocks'][e]['data_records']['data'][r]
            if _unmoved(record['position'], target):
                return {}
            path = f'superblocks/{s}/blocks/{k}/extrablocks/{e}/data_records/data/{r}/position'
            return {path: stored_value(_POSITION_16_16, target)}
        raise ValueError(f'Unknown spatial edit kind {kind}')


class Nfs2ColSpatialEditable(SpatialEditable):
    """Spatial edits of an NFS2 COL file, the kinds its track's TRK declares: `road_point` (the slices of
    collision_data) and `col_prop` (the props of props_7). A handle's chunk is the TRK block of its slice (a prop's:
    of the nearest slice)"""

    def spatial_textures(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List:
        if kind != 'col_prop':
            return super().spatial_textures(read_data, kind, handle_ids, resource_id)
        from library.texture_refs import archive_textures
        from library.utils.id import path_to_name
        from serializers.maps import NFS2_TRACK_TEXTURES, TrkMapSerializer

        names = TrkMapSerializer.col_texture_names(read_data, resource_id, handle_ids)
        qfs_path = NFS2_TRACK_TEXTURES.path(resource_id)
        return archive_textures(qfs_path and path_to_name(qfs_path), names, "the track's QFS")

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[Dict]:
        chunk_set = None if chunks is None else set(chunks)
        if kind == 'road_point':
            _, slices = collision_slices(read_data)
            ids = [str(n) for n, s in enumerate(slices) if chunk_set is None or s['block_idx'] in chunk_set]
        elif kind == 'col_prop':
            ids = [f'{e}/{r}' for e, r, _ in prop_records(read_data)]
        else:
            raise ValueError(f'Unknown spatial edit kind {kind}')
        handles = [self.spatial_handle(read_data, kind, x) for x in ids]
        return [h for h in handles if chunk_set is None or h['chunk'] in chunk_set]

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> Dict:
        _, slices = collision_slices(read_data)
        if kind == 'road_point':
            n = int(handle_id)
            record = slices[n]
            return {
                'id': handle_id,
                'chunk': record['block_idx'],
                'position': to_export(record['position']),
                'rotation': None,
                'label': f'Slice {n} (block {record["block_idx"]})',
                'data_path': None,
            }
        if kind == 'col_prop':
            e, r = (int(x) for x in handle_id.split('/'))
            record = read_data['extrablocks'][e]['data_records']['data'][r]
            position = prop_position(record)
            nearest = min(
                slices,
                key=lambda s: sum((s['position'][c] - position[c]) ** 2 for c in 'xyz'),
                default=None,
            )
            return {
                'id': handle_id,
                'chunk': nearest['block_idx'] if nearest else 0,
                'position': to_export(position),
                'rotation': prop_rotation(record),
                'label': f'Track prop {r} ({record["type"].replace("_", " ")}, model {record["prop_descr_idx"]})',
                'data_path': None,
                'match': {'col_prop_id': handle_id},
            }
        raise ValueError(f'Unknown spatial edit kind {kind}')

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict:
        target = from_export(position)
        if kind == 'road_point':
            e, slices = collision_slices(read_data)
            n = int(handle_id)
            if _unmoved(slices[n]['position'], target):
                return {}
            new_position = stored_value(_POSITION_16_16, target)
            path = f'extrablocks/{e}/data_records/data'
            positions = {n: new_position}
            changes = {f'{path}/{n}/position': new_position}
            # a slice's forward vector points to the next slice (the slices make a loop)
            count = len(slices)
            for m in ((n - 1) % count, n):
                a = positions.get(m, slices[m]['position'])
                b = positions.get((m + 1) % count, slices[(m + 1) % count]['position'])
                forward = unit_vector([b[c] - a[c] for c in 'xyz'])
                if forward is None:
                    continue
                frame = slice_frame(forward, [slices[m]['right'][c] for c in 'xyz'])
                if frame is None:
                    continue
                right, normal = frame
                changes[f'{path}/{m}/forward'] = _stored_vector(forward)
                changes[f'{path}/{m}/right'] = _stored_vector(right)
                changes[f'{path}/{m}/normal'] = _stored_vector(normal)
            return changes
        if kind == 'col_prop':
            e, r = (int(x) for x in handle_id.split('/'))
            return prop_changes('', read_data, e, r, target, rotation)
        raise ValueError(f'Unknown spatial edit kind {kind}')
