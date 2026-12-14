"""Spatial edits (library/spatial_edit.py) of NFS3 tracks: the FRD's extra objects (`prop`), terrain vertices
(`terrain_vertex`) and polygons (`terrain_polygon`), light and sound sources (`light`, `sound`), the COL file's slices
and props (`road_point`, `col_prop`) and the AI line of SPEEDSF.BIN (`ai_line`): kinds of the FRD whose handles are
another file's (`spatial_edit_resource`). Export space = the game's axes with y and z swapped, as the FRD serializer
writes the chunks; a chunk is a block (slice s is in block s // 8, as nfs3.exe finds it: slice >> 3)"""

from math import cos, pi, sin, sqrt
from typing import Dict, Iterator, List, Optional, Tuple

from library.spatial_edit import (
    SAME_PLACE,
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

# the kinds of `FrdMap`, in the order of the GUI's edit modes
FRD_SPATIAL_EDIT_KINDS = [
    {
        'kind': 'prop',
        'title': 'Props',
        'description': 'Move the extra objects (XOBJ) and turn the static ones around the vertical axis: a static '
        "object's reference point moves (with its block's object reference), its vertices turn and its `facing` (the "
        "turn a knocked object lies with) turns with them; an animated object's keyframes move along. An object stays "
        'in its block. The global objects (the airliner) have their sound path in the COL: "COL props"',
        'translate_axes': 'xyz',
        'rotate_axes': 'z',
        'pick_entities': True,
    },
    {
        'kind': 'terrain_vertex',
        'title': 'Terrain',
        'description': "Move vertices of the blocks' terrain at the level of detail shown (Scene) and of the block "
        'objects (POLYOBJ); several selected vertices also turn around their centre. The vertices at the same place '
        'in the block, the blocks before and after it and the blocks drawn with it (its `neighbour_data`) move with '
        'them',
        'translate_axes': 'xyz',
        'rotate_axes': 'xyz',
        'deforms_mesh': True,
    },
    terrain_polygon_spatial_edit_kind(
        'terrain_vertex',
        "A polygon is a quad of a block's terrain at the level of detail shown (its track and misc chunks) or of the "
        "block objects (POLYOBJ). Its texture is an entry of the track's `texture_blocks`: an image of the QFS with the "
        'texture coordinates of its 4 corners, shared by every polygon of the entry',
    ),
    {
        'kind': 'road_point',
        'title': 'Road',
        'description': 'Move the slices of the road (the COL collision_data records: the centre line the AI and the '
        'physics follow). The forward, right and normal vectors of the slice and of the one before it are '
        'recomputed (the normal keeps its tilt). The terrain does not move',
        'translate_axes': 'xyz',
        'rotate_axes': '',
    },
    {
        'kind': 'ai_line',
        'title': 'AI line',
        'description': 'Move the AI line (SPEEDSF.BIN next to the track) across the road: a point per slice, '
        'stored as the lane nearest to it (the lane byte nfs3.exe reads for the slice), shown in the middle of that '
        'lane; an edge lane lies against the border',
        'translate_axes': 'xy',
        'rotate_axes': '',
    },
    {
        'kind': 'col_prop',
        'title': 'COL props',
        'description': "Move the COL file's props (props_7): the paths along which nfs3.exe plays the sounds of the "
        "track's animated objects (0x410e30). Prop i is a copy of the global extra object i, which the game draws "
        '(moved in "Props"); a move shifts all its keyframes',
        'translate_axes': 'xyz',
        'rotate_axes': '',
    },
    {
        'kind': 'light',
        'title': 'Lights',
        'description': 'Move the light sources of the blocks (their glows); their type is set in the area panel',
        'translate_axes': 'xyz',
        'rotate_axes': '',
        'icon': 'lightbulb',
    },
    {
        'kind': 'sound',
        'title': 'Sounds',
        'description': 'Move the sound sources of the blocks; their sound is set in the area panel (only the '
        'first sound source of a block plays)',
        'translate_axes': 'xyz',
        'rotate_axes': '',
        'icon': 'volume_up',
    },
]

SLICES_PER_BLOCK = 8


def _to_export(p: Dict) -> List[float]:
    return [p['x'], p['z'], p['y']]


def _from_export(v) -> Dict:
    return {'x': float(v[0]), 'y': float(v[2]), 'z': float(v[1])}


def _near(a: Dict, b: Dict, distance: float = SAME_PLACE) -> bool:
    return all(abs(a[c] - b[c]) <= distance for c in 'xyz')


def _wrapped_byte(value: int) -> int:
    """`value` as a signed byte, -128..127"""
    return (value + 128) % 256 - 128


def _normalized(v: Dict) -> Dict:
    length = sqrt(sum(v[c] ** 2 for c in 'xyz')) or 1
    return {c: v[c] / length for c in 'xyz'}


class FrdSpatialEditable(SpatialEditable):
    """Spatial edits of an NFS3 FRD (`FrdMap`), see the module docstring. The kinds are declared by the block's
    schema (`FRD_SPATIAL_EDIT_KINDS`)"""

    def _field(self, *path):
        block = self
        for key in path:
            block = block.child if key == '*' else block.field_blocks_map[key]
        return block

    def spatial_edit_resource(self, resource_id: str, kind: str) -> str:
        if kind not in ('road_point', 'col_prop', 'ai_line'):
            return resource_id
        from library.utils.id import path_to_name
        from serializers.maps import NFS3_TRACK_COL, NFS3_TRACK_SPEEDS

        if kind == 'ai_line':
            # the slices the AI line lies across
            return track_linked_resource(resource_id, NFS3_TRACK_SPEEDS)
        path = NFS3_TRACK_COL.path(resource_id)
        return path_to_name(path) if path else resource_id

    # extra objects

    @staticmethod
    def _xobj_block(read_data, chunk_i: int, xobj) -> int:
        """The block of an extra object: of its chunk, the nearest one to a track-wide object"""
        blocks = read_data['blocks']
        if chunk_i // 4 < len(blocks):
            return chunk_i // 4
        point = FrdSpatialEditable._xobj_position(xobj)
        return min(range(len(blocks)), key=lambda i: sum((blocks[i]['position'][c] - point[c]) ** 2 for c in 'xyz'))

    @staticmethod
    def _xobj_position(xobj) -> Optional[Dict]:
        # a record whose `cross_type` was changed alone (in the Data view) keeps the data of its old type: no position,
        # not drawn nor edited until its data is of its type again
        data = xobj['data']['data']
        if xobj['cross_type'] == 4:
            return data.get('pt_ref')
        return data['animdata'][0]['pt'] if data.get('animdata') else None

    def spatial_textures(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List:
        # the textures are in the track's QFS, picked through the FRD's texture blocks
        from library.texture_refs import archive_textures
        from library.utils.id import path_to_name
        from serializers.maps import NFS3_TRACK_TEXTURES, FrdMapSerializer

        names = FrdMapSerializer().texture_names(read_data, resource_id, kind, handle_ids)
        if names is None:
            return super().spatial_textures(read_data, kind, handle_ids, resource_id)
        qfs_path = NFS3_TRACK_TEXTURES.path(resource_id)
        return archive_textures(qfs_path and path_to_name(qfs_path), names, "the track's QFS")

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[Dict]:
        chunk_set = None if chunks is None else set(chunks)
        in_chunks = lambda chunk: chunk_set is None or chunk in chunk_set
        blocks = read_data['blocks']
        if kind == 'prop':
            return [
                self.spatial_handle(read_data, kind, f'{c}/{i}')
                for c, chunk in enumerate(read_data['extraobject_blocks'])
                for i, xobj in enumerate(chunk)
                if self._xobj_position(xobj) is not None and in_chunks(self._xobj_block(read_data, c, xobj))
            ]
        if kind == 'terrain_vertex':
            return [
                self.spatial_handle(read_data, kind, f'{b}/{v}')
                for b, block in enumerate(blocks)
                if in_chunks(b)
                for v in self._terrain_vertex_indices(block)
            ]
        if kind == 'terrain_polygon':
            return [
                handle
                for b in range(len(blocks))
                if in_chunks(b)
                for place in self._block_polygons(read_data, b)
                for handle in [self._polygon_handle(read_data, b, *place)]
                if handle is not None
            ]
        if kind in ('light', 'sound'):
            field = 'lightsrc' if kind == 'light' else 'soundsrc'
            return [
                self.spatial_handle(read_data, kind, f'{b}/{k}')
                for b, block in enumerate(blocks)
                if in_chunks(b)
                for k in range(len(block[field]))
            ]
        if kind in ('road_point', 'col_prop', 'ai_line'):
            # the COL or SPEEDSF.BIN file was not found (`spatial_edit_resource`)
            return []
        raise ValueError(f'Unknown spatial edit kind {kind}')

    @staticmethod
    def _terrain_vertex_indices(block) -> List[int]:
        """The vertices of a block's objects (POLYOBJ) and of its terrain (the high level's, which has every one)"""
        return list(range(min(block['num_vertices_high'], len(block['vertices']))))

    @staticmethod
    def _vertex_lods(block, v: int) -> Optional[List[int]]:
        """The levels of detail drawing terrain vertex v of a block (0 the highest): the levels' polygons use the
        vertices from `num_vertices_obj` up to `num_vertices_high` (0), `num_vertices_med` (1), `num_vertices_low`
        (2); None for a vertex of the block objects (POLYOBJ, drawn at every level)"""
        if v < block['num_vertices_obj']:
            return None
        return [
            lod
            for lod, end in enumerate(('num_vertices_high', 'num_vertices_med', 'num_vertices_low'))
            if v < block[end]
        ]

    # the names of a block's terrain polygon chunks 0..5 (`FrdPolyBlock.polygons`) in the polygon handles' labels
    _POLYGON_CHUNK_NAMES = (
        'low-res track',
        'low-res misc',
        'medium-res track',
        'medium-res misc',
        'high-res track',
        'high-res misc',
    )

    @staticmethod
    def _block_polygons(read_data, b: int) -> Iterator[Tuple[str, str, Optional[int], Dict]]:
        """(handle id, data path, level of detail or None, record) of the polygons `FrdMapSerializer._block_meshes`
        draws of block `b` but the lane markings (their vertices are no terrain vertex handles): its terrain chunks of
        every level ("<b>/<chunk>/<k>") and its block objects (POLYOBJ, drawn at every level: "<b>/p<chunk>/<object>/
        <k>")"""
        from serializers.maps import FRD_LOD_POLYGON_CHUNKS

        polygon_block = read_data['polygon_blocks'][b]
        for lod, lod_chunks in enumerate(FRD_LOD_POLYGON_CHUNKS):
            for c in lod_chunks:
                chunk = polygon_block['polygons'][c]
                if chunk['sz'] != 0:
                    for k, polygon in enumerate(chunk['data']['data']):
                        yield f'{b}/{c}/{k}', f'polygon_blocks/{b}/polygons/{c}/data/data/{k}', lod, polygon
        for c, chunk in enumerate(polygon_block['polyobj']):
            if chunk['sz'] > 0:
                for o, obj in enumerate(chunk['data']['data']):
                    if obj['type'] == 1:
                        path = f'polygon_blocks/{b}/polyobj/{c}/data/data/{o}/data/data'
                        for k, polygon in enumerate(obj['data']['data']):
                            yield f'{b}/p{c}/{o}/{k}', f'{path}/{k}', None, polygon

    def _polygon_handle(
        self, read_data, b: int, polygon_id: str, path: str, lod: Optional[int], polygon: Dict
    ) -> Optional[Dict]:
        """A polygon of block `b` as the export draws it, its corners the terrain vertex handles at them; None for a
        polygon of fewer than 3 vertices"""
        # `_add_quads` with `NFS3_QUAD_SIDES` writes the quad v0, v3, v2, v1 (the other way round than nfs3.exe draws
        # it in its axes: the side the game draws is the front, counter-clockwise), its two triangles fan from v0
        corners = [polygon['vertices'][k] for k in (0, 3, 2, 1)]
        corners = [v for k, v in enumerate(corners) if v != corners[k - 1]]
        if len(corners) < 3:
            return None
        parts = polygon_id.split('/')
        if lod is None:
            label = f'Block {b}, object {parts[2]} of POLYOBJ chunk {parts[1][1:]}, polygon {parts[3]}'
        else:
            label = f'Block {b}, {self._POLYGON_CHUNK_NAMES[int(parts[1])]} polygon {parts[2]} (LOD {lod})'
        vertices = read_data['blocks'][b]['vertices']
        return track_polygon_handle(
            polygon_id,
            b,
            [_to_export(vertices[v]) for v in corners],
            [f'{b}/{v}' for v in corners],
            label,
            data_path=path,
            two_sided=bool(polygon['flags'] & 0x10),
            lods=None if lod is None else [lod],
        )

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> Dict:
        blocks = read_data['blocks']
        if kind == 'prop':
            c, i = (int(x) for x in handle_id.split('/'))
            xobj = read_data['extraobject_blocks'][c][i]
            static = xobj['cross_type'] == 4
            b = self._xobj_block(read_data, c, xobj)
            return {
                'id': handle_id,
                'chunk': b,
                'position': _to_export(self._xobj_position(xobj)),
                'rotation': [0.0, 0.0, 0.0, 1.0],
                'label': f'Extra object {i} of chunk {c} ({"static" if static else "animated"}, block {b})',
                'data_path': f'extraobject_blocks/{c}/{i}',
                'match': {'xobj': handle_id},
            }
        if kind == 'terrain_vertex':
            b, v = (int(x) for x in handle_id.split('/'))
            block = blocks[b]
            lods = self._vertex_lods(block, v)
            part = 'block object' if lods is None else f'terrain, LOD {", ".join(str(x) for x in lods)}'
            return {
                'id': handle_id,
                'chunk': b,
                'position': _to_export(block['vertices'][v]),
                'rotation': None,
                'label': f'Block {b}, vertex {v} ({part})',
                'data_path': f'blocks/{b}/vertices/{v}',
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
        if kind in ('light', 'sound'):
            field = 'lightsrc' if kind == 'light' else 'soundsrc'
            b, k = (int(x) for x in handle_id.split('/'))
            source = blocks[b][field][k]
            if kind == 'light':
                label = f'Light source {k} of block {b} ({source["type"]})'
            else:
                plays = 'at random moments' if source['mode'] == 1 else 'continuously'
                label = f'Sound source {k} of block {b} (sound {source["sound"]}, {plays}{"" if k == 0 else ", not played"})'
            return {
                'id': handle_id,
                'chunk': b,
                'position': _to_export(source['position']),
                'rotation': None,
                'label': label,
                'data_path': f'blocks/{b}/{field}/{k}',
            }
        raise ValueError(f'Unknown spatial edit kind {kind}')

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict:
        if kind == 'terrain_polygon':
            raise ValueError('Terrain polygons are moved by their vertices')
        target = _from_export(position)
        blocks = read_data['blocks']
        if kind == 'prop':
            return self._xobj_move(read_data, handle_id, target, rotation)
        if kind == 'terrain_vertex':
            b, v = (int(x) for x in handle_id.split('/'))
            new = stored_value(self._field('blocks', '*', 'vertices', '*'), target)
            if new == blocks[b]['vertices'][v]:
                return {}
            # the copies of the vertex in the block (its lower levels, its objects) and in the blocks around it, where
            # they were before the change
            near = track_blocks_near(b, len(blocks), blocks[b]['neighbour_data'][0::2])
            paths = ((f'blocks/{nb}/vertices/{nv}', p) for nb in near for nv, p in enumerate(blocks[nb]['vertices']))
            places = ((path, value_before_batch(read_data, path, p)) for path, p in paths)
            old = value_before_batch(read_data, f'blocks/{b}/vertices/{v}', blocks[b]['vertices'][v])
            return {path: new for path in vertices_at(old, places)}
        if kind in ('light', 'sound'):
            field = 'lightsrc' if kind == 'light' else 'soundsrc'
            b, k = (int(x) for x in handle_id.split('/'))
            return {
                f'blocks/{b}/{field}/{k}/position': stored_value(
                    self._field('blocks', '*', field, '*', 'position'), target
                )
            }
        raise ValueError(f'Unknown spatial edit kind {kind}')

    def _xobj_move(self, read_data, handle_id: str, target: Dict, rotation) -> Dict:
        from resources.eac.maps.nfs3 import ExtraObjectBlock, ExtraObjectDataCrossType3, ExtraObjectDataCrossType4

        c, i = (int(x) for x in handle_id.split('/'))
        xobj = read_data['extraobject_blocks'][c][i]
        path = f'extraobject_blocks/{c}/{i}'
        data = xobj['data']['data']
        changes = {}
        if xobj['cross_type'] != 4:
            frames = data.get('animdata') or []
            if not frames:
                return {}
            start = frames[0]['pt']
            point_block = ExtraObjectDataCrossType3().field_blocks_map['animdata'].child.field_blocks_map['pt']
            for k, frame in enumerate(frames):
                changes[f'{path}/data/data/animdata/{k}/pt'] = stored_value(
                    point_block, {a: frame['pt'][a] + target[a] - start[a] for a in 'xyz'}
                )
            return changes
        if 'pt_ref' not in data:
            return {}
        old = data['pt_ref']
        new = stored_value(ExtraObjectDataCrossType4().field_blocks_map['pt_ref'], target)
        if new != old:
            changes[f'{path}/data/data/pt_ref'] = new
            # its references: the object of its block (`cross_no`), the POLYOBJ reference of the block's first chunk
            blocks = read_data['blocks']
            b = c // 4 if c // 4 < len(blocks) else 0
            refs = blocks[b]['xobj']
            k = xobj['cross_no']
            if 0 <= k < len(refs) and _near(refs[k]['position'], old, 0.01):
                changes[f'blocks/{b}/xobj/{k}/position'] = stored_value(
                    self._field('blocks', '*', 'xobj', '*', 'position'), new
                )
            if c % 4 == 0 and c // 4 < len(blocks):
                for r, ref in enumerate(blocks[b]['polyobj']):
                    if ref['type'] == 4 and ref.get('xobj_idx') == i and _near(ref['position'], old, 0.01):
                        changes[f'blocks/{b}/polyobj/{r}/position'] = stored_value(
                            self._field('blocks', '*', 'polyobj', '*', 'position'), new
                        )
        yaw = yaw_of(rotation) if rotation is not None else 0.0
        if abs(yaw) > 1e-6:
            # the game lies a knocked object down with RotY(-facing) first (row vectors, 1/256 turns): the yaw its
            # vertices are stored turned by. Turned here by RotY(-yaw), they are turned by facing - yaw
            facing = _wrapped_byte(xobj['facing'] - round(yaw / (2 * pi) * 256))
            if facing != xobj['facing']:
                changes[f'{path}/facing'] = facing
            # the export's z turn is a turn in the game's x / z plane: export (x, y) = game (x, z)
            vertex_block = ExtraObjectBlock().field_blocks_map['vertices'].child
            cos_yaw, sin_yaw = cos(yaw), sin(yaw)
            changes[f'{path}/vertices'] = [
                stored_value(
                    vertex_block,
                    {
                        'x': v['x'] * cos_yaw - v['z'] * sin_yaw,
                        'y': v['y'],
                        'z': v['x'] * sin_yaw + v['z'] * cos_yaw,
                    },
                )
                for v in xobj['vertices']
            ]
        return changes


class Nfs3ColSpatialEditable(SpatialEditable):
    """The slices of an NFS3 COL file (the collision_data records) as the handles of the FRD's kind `road_point` and
    its props (props_7) as the handles of `col_prop` (`FrdSpatialEditable.spatial_edit_resource`): slice s in chunk
    s // 8, a prop in the chunk of the slice nearest to it. A moved slice recomputes the forward vector (to the next
    slice), right (normal x forward) and normal (forward x right) of itself and of the slice before it; the slices are a
    closed line. A moved prop moves all its keyframes"""

    def spatial_textures(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List:
        # the props draw the FRD's global extra objects, no texture of the COL's (not NFS2's `e/r` props of MapColFile)
        return SpatialEditable.spatial_textures(self, read_data, kind, handle_ids, resource_id)

    def _extrablock(self, read_data, block_type: str) -> Tuple[Optional[int], List]:
        """(extrablock index, records) of the extrablock of `block_type`, (None, []) without one"""
        for x, extrablock in enumerate(read_data['extrablocks']):
            if extrablock['type'] == block_type:
                return x, extrablock['data_records']['data']
        return None, []

    def _collision_data(self, read_data):
        return self._extrablock(read_data, 'collision_data')

    @staticmethod
    def _prop_points(prop) -> List[Dict]:
        """The positions of a props_7 record: its keyframes, or its one position; none for a record whose `type` was
        changed alone (in the Data view), its position data still of its old type"""
        position = prop['position']['data']
        if not isinstance(position, dict):
            return []
        if prop['type'] == 'animated_prop':
            return [f['position'] for f in position.get('frames') or []]
        if prop['type'] == 'special_prop':
            return [position['position']] if 'position' in position else []
        return [position] if 'x' in position else []

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[Dict]:
        chunk_set = None if chunks is None else set(chunks)
        if kind == 'road_point':
            _, records = self._collision_data(read_data)
            ids = [str(s) for s in range(len(records))]
        elif kind == 'col_prop':
            _, props = self._extrablock(read_data, 'props_7')
            ids = [str(i) for i, prop in enumerate(props) if self._prop_points(prop)]
        else:
            raise ValueError(f'Unknown spatial edit kind {kind}')
        handles = [self.spatial_handle(read_data, kind, x) for x in ids]
        return [h for h in handles if chunk_set is None or h['chunk'] in chunk_set]

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> Dict:
        _, records = self._collision_data(read_data)
        if kind == 'col_prop':
            i = int(handle_id)
            _, props = self._extrablock(read_data, 'props_7')
            point = self._prop_points(props[i])[0]
            s = min(
                range(len(records)),
                key=lambda r: sum((records[r]['position'][c] - point[c]) ** 2 for c in 'xyz'),
                default=0,
            )
            return {
                'id': handle_id,
                'chunk': s // SLICES_PER_BLOCK,
                'position': _to_export(point),
                'rotation': None,
                'label': f'COL prop {i} (model {props[i]["prop_descr_idx"]}, {props[i]["type"]}): the sound path of '
                f'global extra object {i}',
            }
        s = int(handle_id)
        return {
            'id': handle_id,
            'chunk': s // SLICES_PER_BLOCK,
            'position': _to_export(records[s]['position']),
            'rotation': None,
            'label': f'Slice {s} (block {s // SLICES_PER_BLOCK})',
        }

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict:
        if kind == 'col_prop':
            return self._prop_move(read_data, int(handle_id), _from_export(position))
        s = int(handle_id)
        from resources.eac.maps.nfs_common import Nfs3CollisionExtraDataRecord

        x, records = self._collision_data(read_data)
        record_block = Nfs3CollisionExtraDataRecord()
        path = f'extrablocks/{x}/data_records/data'
        new = stored_value(record_block.field_blocks_map['position'], _from_export(position))
        if new == records[s]['position']:
            return {}
        n = len(records)
        positions = {s: new}
        changes = {f'{path}/{s}/position': new}
        vector_block = record_block.field_blocks_map['forward']
        for m in ((s - 1) % n, s):
            a = positions.get(m, records[m]['position'])
            b = positions.get((m + 1) % n, records[(m + 1) % n]['position'])
            forward = _normalized({c: b[c] - a[c] for c in 'xyz'})
            right = _normalized(xyz_cross(records[m]['normal'], forward))
            normal = _normalized(xyz_cross(forward, right))
            for name, vector in (('forward', forward), ('right', right), ('normal', normal)):
                changes[f'{path}/{m}/{name}'] = stored_value(vector_block, vector)
        return changes

    def _prop_move(self, read_data, i: int, target: Dict) -> Dict:
        from resources.eac.maps.nfs_common import AnimatedPropPositionFrame

        x, props = self._extrablock(read_data, 'props_7')
        prop = props[i]
        points = self._prop_points(prop)
        point_block = AnimatedPropPositionFrame().field_blocks_map['position']
        delta = {c: target[c] - points[0][c] for c in 'xyz'}
        moved = [stored_value(point_block, {c: p[c] + delta[c] for c in 'xyz'}) for p in points]
        if moved[0] == points[0]:
            return {}
        path = f'extrablocks/{x}/data_records/data/{i}/position/data'
        if prop['type'] == 'animated_prop':
            return {f'{path}/frames/{k}/position': p for k, p in enumerate(moved)}
        return {f'{path}/position' if prop['type'] == 'special_prop' else path: moved[0]}


def nfs3_lane_place(n: int, s: int) -> Tuple[str, int]:
    """Where SPEEDSF.BIN has the lane nfs3.exe reads for slice s of n (0x40e0c0 reads byte (n + 1) / 2 + s of the
    file, `Nfs3SpeedsFile`): ('lanes', s) for an odd n; for an even n ('lanes', s - 1), slice 0 the high 4 bits of
    ('speeds', the last one)"""
    if n % 2:
        return 'lanes', s
    return ('lanes', s - 1) if s > 0 else ('speeds', n // 2)


class Nfs3SpeedsSpatialEditable(TrackLinkedSpatialEditable):
    """The AI line of SPEEDSF.BIN (`Nfs3SpeedsFile`), the kind `ai_line` of its track (`FrdSpatialEditable` hands the
    track's resource id over as `track_id`): a point per slice, in the middle of the slice's lane (against the border
    for an edge lane: `nfs3_lane_offset`) across the COL slice; a move stores the lane nearest to the point"""

    def _slices(self) -> List[Dict]:
        from library import require_resource
        from library.utils.id import path_to_name
        from serializers.maps import NFS3_TRACK_COL

        if not self.track_id:
            raise ValueError('The AI line is edited through its track')
        col_path = NFS3_TRACK_COL.path(self.track_id)
        if not col_path:
            return []
        (_, _, col), _ = require_resource(path_to_name(col_path))
        return Nfs3ColSpatialEditable()._collision_data(col)[1]

    @staticmethod
    def _lane(read_data, s: int) -> int:
        field, index = nfs3_lane_place(len(read_data['lanes']), s)
        if field == 'lanes':
            return read_data['lanes'][index]['lane']
        return read_data['speeds'][index] >> 4

    def _handle(self, read_data, slices: List[Dict], s: int) -> Dict:
        from serializers.maps import _nfs3_slice_point, nfs3_lane_offset

        lane = self._lane(read_data, s)
        speeds = read_data['speeds']
        speed = speeds[s // 2] if s // 2 < len(speeds) else None
        record = slices[s]
        return {
            'id': str(s),
            'chunk': s // SLICES_PER_BLOCK,
            'position': _to_export(_nfs3_slice_point(record, nfs3_lane_offset(record, lane, against_edges=True))),
            'rotation': None,
            'label': f'AI line at slice {s}: lane {lane}, {speed} m/s',
        }

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[Dict]:
        slices = self._slices()
        if len(slices) != len(read_data['lanes']):
            # SPEEDSF.BIN of another track
            return []
        chunk_set = None if chunks is None else set(chunks)
        return [
            self._handle(read_data, slices, s)
            for s in range(len(slices))
            if chunk_set is None or s // SLICES_PER_BLOCK in chunk_set
        ]

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> Dict:
        return self._handle(read_data, self._slices(), int(handle_id))

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict:
        from serializers.maps import nfs3_lane_offset

        s = int(handle_id)
        record = self._slices()[s]
        right = _normalized(record['right'])
        target = _from_export(position)
        offset = sum((target[c] - record['position'][c]) * right[c] for c in 'xyz')
        lanes = record.get('lanes') or {'left': 0, 'right': 0}
        current = self._lane(read_data, s)
        candidates = range(max(0, 6 - lanes['left']), min(15, lanes['right'] + 7) + 1)
        lane = min(
            candidates,
            key=lambda t: (abs(nfs3_lane_offset(record, t, against_edges=True) - offset), abs(t - current)),
            default=current,
        )
        if lane == current:
            return {}
        field, index = nfs3_lane_place(len(read_data['lanes']), s)
        if field == 'lanes':
            return {f'lanes/{index}/lane': lane}
        return {f'speeds/{index}': (lane << 4) | (read_data['speeds'][index] & 0xF)}
