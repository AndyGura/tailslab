"""Spatial edits of an NFS Underground, NFS Underground 2 or NFS Most Wanted world (an NFSU race bundle
TRACKS/TRACKBnnnn.lzc, `NfsuTrackBundle`; the location bundle TRACKS/L4RA.BUN, `Nfsu2LocationBundle`, or TRACKS/L2RA.BUN,
`NfsmwLocationBundle`): the kinds `section` (a chunk of the world, `serializers/misc/blackbox_world.py`: every object of
its sceneries, its centre in the streaming sections table, its boundary), `object` (a placed object, a scenery
instance of the stream file) and, for a world with a race route of its own (`race_route`), `route_point`
(`RouteSpatialEditable` of library/spatial_edit.py: points moved, added, inserted, deleted, the route closed, reversed, its
start set) with the race saved as another race of the game (`track_slots`, `save_track`). The objects are in the stream file: their values are
changed through `ResourcePath`s, one change with the bundle's; the game data of the stream file that belongs to a
moved section or object follows it (`_move_section_data`, `_preculler_values`). Export space is the world's (Z up)."""

import math
from typing import Any, Dict, List, Optional, Tuple

from library.spatial_edit import (
    ResourcePath,
    RouteSpatialEditable,
    SpatialHandle,
    float32,
    route_spatial_edit_kind,
    stored_value,
)


# the stream file's chunks of a section that move with it (`_move_section_data`): NFSU2's ground topology (its header
# and polygons), the smackables of NFSU2 and NFSMW, the emitter instances
TOPOLOGY_CHUNK = 0x80034130
TOPOLOGY_HEADER_CHUNK = 0x00034131
TOPOLOGY_POLYGONS_CHUNK = 0x00034134
SMACKABLES_CHUNK = 0x00034027
EMITTER_INSTANCES_CHUNK = 0x00035020

# why an object's slot names a mesh it has no "Edit model" for (`BlackBoxWorld.missing_mesh_ids`)
MISSING_MESH_REASON = 'No file of the game holds this mesh: the game draws nothing for it either'

ROUTE_SPATIAL_EDIT_KIND = route_spatial_edit_kind(
    'The race progress, laps and timing lines follow it; the start grids, timing lines and the route distances of the '
    'AI roads are made again with it'
)


def world_spatial_edit_kinds(no_matrix_flag: int, unmoved: str) -> List[dict]:
    """The edit kinds of a world whose instances of a mesh in world coordinates have flag `no_matrix_flag`; `unmoved`:
    what a section move leaves where it is"""
    return [
        {
            'kind': 'section',
            'title': 'Sections',
            'description': 'Move or turn a whole section: every object of its sceneries (their cull trees refitted), its '
            f'centre in the streaming sections table and its boundary. {unmoved} stay where they are',
            'translate_axes': 'xyz',
            'rotate_axes': 'z',
        },
        {
            'kind': 'object',
            'title': 'Objects',
            'description': 'Move or turn a placed object (a scenery instance): its position, matrix and bounding box, '
            f'its cull tree refitted; an object of a mesh in world coordinates (flag 0x{no_matrix_flag:x}) gets a '
            'matrix. Click an object to select it',
            'translate_axes': 'xyz',
            'rotate_axes': 'xyz',
            'pick_entities': True,
        },
    ]


NFSU_WORLD_SPATIAL_EDIT_KINDS = [
    *world_spatial_edit_kinds(
        0x200,
        "The race's route, roads, markers and zones, the smackables and the boundaries of the other race bundles "
        'sharing the stream file',
    ),
    ROUTE_SPATIAL_EDIT_KIND,
]
NFSU2_WORLD_SPATIAL_EDIT_KINDS = world_spatial_edit_kinds(
    0x100, 'Its ground topology, lights, flares, sound triggers, smackables and the streamer barriers'
)
NFSMW_WORLD_SPATIAL_EDIT_KINDS = world_spatial_edit_kinds(
    0x200, 'Its collision, camera ground, sound triggers and the road network'
)

Matrix = List[List[float]]


def _quaternion_matrix(q: List[float]) -> Matrix:
    """Column-vector rotation matrix of a unit quaternion [x, y, z, w]"""
    x, y, z, w = q
    return [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]


def _matrix_quaternion(m: Matrix) -> List[float]:
    """Unit quaternion [x, y, z, w] of a column-vector rotation matrix"""
    trace = m[0][0] + m[1][1] + m[2][2]
    if trace > 0:
        s = 0.5 / math.sqrt(trace + 1)
        q = [(m[2][1] - m[1][2]) * s, (m[0][2] - m[2][0]) * s, (m[1][0] - m[0][1]) * s, 0.25 / s]
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = 2 * math.sqrt(1 + m[0][0] - m[1][1] - m[2][2])
        q = [0.25 * s, (m[0][1] + m[1][0]) / s, (m[0][2] + m[2][0]) / s, (m[2][1] - m[1][2]) / s]
    elif m[1][1] > m[2][2]:
        s = 2 * math.sqrt(1 + m[1][1] - m[0][0] - m[2][2])
        q = [(m[0][1] + m[1][0]) / s, 0.25 * s, (m[1][2] + m[2][1]) / s, (m[0][2] - m[2][0]) / s]
    else:
        s = 2 * math.sqrt(1 + m[2][2] - m[0][0] - m[1][1])
        q = [(m[0][2] + m[2][0]) / s, (m[1][2] + m[2][1]) / s, 0.25 * s, (m[1][0] - m[0][1]) / s]
    length = math.sqrt(sum(x * x for x in q)) or 1
    return [x / length for x in q]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _unit(v):
    length = math.sqrt(sum(x * x for x in v))
    return [x / length for x in v] if length > 1e-12 else None


def rows_rotation(rows: Matrix) -> Tuple[Matrix, List[float]]:
    """The rotation (column-vector matrix, local axis i -> column i) and the signed scales of an instance's rows: row i
    is scale i x the direction of local axis i; a mirrored matrix (determinant < 0) has scale 0 negative. The axes are
    made orthonormal (Gram-Schmidt from x)"""
    scales = [math.sqrt(sum(x * x for x in r)) for r in rows]
    determinant = sum(a * b for a, b in zip(rows[0], _cross(rows[1], rows[2])))
    if determinant < 0:
        scales[0] = -scales[0]
    x = _unit([v / scales[0] for v in rows[0]]) if scales[0] else None
    y = _unit(rows[1])
    if x is None or y is None:
        return [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], [s or 1.0 for s in scales]
    z = _unit(_cross(x, y)) or [0.0, 0.0, 1.0]
    y = _cross(z, x)
    return [[x[k], y[k], z[k]] for k in range(3)], scales


def rotation_rows(rotation: Matrix, scales: List[float]) -> Matrix:
    """Rows of an instance matrix of a rotation and signed scales (`rows_rotation`)"""
    return [[rotation[k][i] * scales[i] for k in range(3)] for i in range(3)]


def _apply(m: Matrix, v: List[float]) -> List[float]:
    return [sum(m[r][k] * v[k] for k in range(3)) for r in range(3)]


def _place(rows: Matrix, position: List[float], v) -> List[float]:
    """World position of a mesh vertex `v` placed by an instance: v.x row0 + v.y row1 + v.z row2 + position"""
    return [sum(v[k] * rows[k][axis] for k in range(3)) + position[axis] for axis in range(3)]


def _box_of(points: List[List[float]]) -> Tuple[List[float], List[float]]:
    return [min(p[k] for p in points) for k in range(3)], [max(p[k] for p in points) for k in range(3)]


def _corners(low, high) -> List[List[float]]:
    return [[(low, high)[i >> k & 1][k] for k in range(3)] for i in range(8)]


def _inside(x: float, y: float, polygon) -> bool:
    inside = False
    j = len(polygon) - 1
    for i in range(len(polygon)):
        (xi, yi), (xj, yj) = polygon[i], polygon[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _point(p: dict) -> List[float]:
    return [p['x'], p['y'], p['z']]


def _box_value(game, value: float, is_max: bool):
    """A box corner's value as the game stores it: float32, NFSU's int16 rounded outward (floor of a minimum, ceiling
    of a maximum)"""
    if game.integer_boxes:
        return max(-0x8000, min(0x7FFF, math.ceil(value) if is_max else math.floor(value)))
    return float32(value)


class BlackBoxWorldSpatialEditable(RouteSpatialEditable):
    """Spatial edits of a location bundle and its stream file (`world_spatial_edit_kinds`) of the game `world_game`
    ("nfsu2", "nfsmw": `WORLD_GAMES` of serializers/misc/blackbox_world.py), its instances' block
    `world_instance_block` and their flags `world_instance_flags` ((bit, meaning)). The GUI asks for the kinds through
    the location's resource (`spatial_edit_resource` keeps its id: the stream file is its linked file
    `NFSU_TRACK_STREAM`)"""

    location_id: Optional[str] = None
    world_game: str = ''
    world_instance_block = None
    world_instance_flags: List[Tuple[int, str]] = []

    def spatial_edit_resource(self, resource_id: str, kind: str) -> str:
        self.location_id = resource_id
        return resource_id

    def _world(self, read_data):
        from serializers.maps import NFSU_TRACK_STREAM
        from serializers.misc.blackbox_world import WORLD_GAMES, blackbox_world

        if not self.location_id:
            raise ValueError('Edited through its location bundle')
        stream_path = NFSU_TRACK_STREAM.path(self.location_id)
        if not stream_path:
            raise FileNotFoundError('No stream file of the location')
        return blackbox_world(read_data, stream_path, WORLD_GAMES[self.world_game])

    # handles

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
        world = self._world(read_data)
        indices = range(len(world.chunks)) if chunks is None else [k for k in chunks if 0 <= k < len(world.chunks)]
        if kind == 'route_point':
            return self.route_handles(read_data, list(indices))
        if kind == 'section':
            return [self._section_handle(world, k) for k in indices]
        if kind == 'object':
            return [
                self._object_handle(world, k, top, i, instance, info)
                for k in indices
                for top, i, instance, info in world.chunk_objects(k)
            ]
        raise ValueError(f'Unknown spatial edit kind {kind}')

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> SpatialHandle:
        if kind == 'route_point':
            return next(h for h in self.route_handles(read_data) if h['id'] == handle_id)
        world = self._world(read_data)
        if kind == 'section':
            return self._section_handle(world, int(handle_id))
        top, i = (int(x) for x in handle_id.split('/'))
        chunk = world.chunk_of_scenery[top]
        infos, instances, _, _ = world.scenery_parts(top)
        instance = instances[i]
        info = infos[instance['info_index']] if instance['info_index'] < len(infos) else None
        return self._object_handle(world, chunk, top, i, instance, info)

    def spatial_textures(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List:
        """An object's textures: those its definition's meshes draw (every slot), found in the stream file's texture
        packs, then in the world serializer's `texture_packs` (as the export finds them)"""
        if kind != 'object':
            return super().spatial_textures(read_data, kind, handle_ids, resource_id)
        from library.utils.id import path_to_name
        from serializers import get_serializer
        from serializers.blackbox_textures import blackbox_texture_refs, nfsu_mesh_texture_hashes
        from serializers.geometries import nfsu_geometry_meshes

        world = self._world(read_data)
        hashes = []
        for handle_id in handle_ids:
            top, i = (int(x) for x in handle_id.split('/'))
            chunk = world.chunk_of_scenery[top]
            infos, instances, _, _ = world.scenery_parts(top)
            instance = instances[i]
            info = infos[instance['info_index']] if instance['info_index'] < len(infos) else None
            meshes = {m.key: m for m in world.object_meshes(info, chunk) if m is not None}
            for entry in meshes.values():
                try:
                    descriptor = world.stream['chunks'][entry.pack]['data']['chunks'][entry.index]['data']
                    hashes += nfsu_mesh_texture_hashes(nfsu_geometry_meshes({'chunks': [{'data': descriptor}]}))
                except Exception:
                    continue
        packs = [linked.path(resource_id) for linked in get_serializer(self, read_data).texture_packs]
        return blackbox_texture_refs(hashes, [world.stream_id, *(path_to_name(p) for p in packs if p)])

    def spatial_models(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List:
        """An object's meshes (every slot of its definition), each a mesh of the stream file's geometry packs: its
        chunk, which the stream file's editor opens in the model editor. A mesh id no file of the game holds
        (`BlackBoxWorld.missing_mesh_ids`) is listed as missing"""
        if kind != 'object':
            return super().spatial_models(read_data, kind, handle_ids, resource_id)
        from library.texture_refs import ModelRef, unique_textures
        from library.utils.id import join_id

        world = self._world(read_data)
        refs = []
        for handle_id in handle_ids:
            top, i = (int(x) for x in handle_id.split('/'))
            chunk = world.chunk_of_scenery[top]
            infos, instances, _, _ = world.scenery_parts(top)
            instance = instances[i]
            info = infos[instance['info_index']] if instance['info_index'] < len(infos) else None
            for entry in world.object_meshes(info, chunk):
                if entry is not None:
                    mesh_id = join_id(world.stream_id, f'chunks/{entry.pack}/data/chunks/{entry.index}/data')
                    refs.append(ModelRef(entry.name, mesh_id))
            for missing in world.missing_mesh_ids(info):
                refs.append(ModelRef(f'{missing:08x}', missing=MISSING_MESH_REASON))
        return unique_textures(refs)

    def _section_handle(self, world, chunk: int) -> SpatialHandle:
        c = world.chunks[chunk]
        return {
            'id': str(chunk),
            'chunk': chunk,
            'position': world.chunk_position(chunk),
            'rotation': [0.0, 0.0, 0.0, 1.0],
            'label': f'Section {c.name}',
            'match': {'section': chunk},
        }

    def _object_handle(self, world, chunk: int, top: int, i: int, instance: dict, info) -> SpatialHandle:
        rows, _ = world.instance_matrix(instance)
        rotation, _ = rows_rotation(rows)
        meshes = world.object_meshes(info, chunk)
        missing = set(world.missing_mesh_ids(info))
        flags = world.instance_flags(instance)
        name = world.definition_name(info, chunk)
        return {
            'id': f'{top}/{i}',
            'chunk': chunk,
            'position': world.object_pivot(instance, world.pivot_mesh(info, chunk)),
            'rotation': _matrix_quaternion(rotation),
            'label': name or f'Object {top}/{i}',
            'match': {'object': f'{top}/{i}'},
            # the instance in the stream file, for the GUI's section of a selected object
            'resource_id': world.instance_id(top, i),
            'details': {
                'section': world.chunks[chunk].name,
                'scenery': world.scenery_number(top),
                'instance': i,
                'definition': name or None,
                'meshes': [
                    m.name if m else (f'{mesh_id:08x} (in no file of the game)' if mesh_id in missing else None)
                    for m, mesh_id in zip(meshes, info['mesh_ids'] if info else [0] * len(meshes))
                ],
                'slots': list(world.game.slot_names),
                'radius': info['radius'] if info else None,
                'flags': [f'0x{bit:x}: {meaning}' for bit, meaning in self.world_instance_flags if flags & bit],
            },
        }

    def race_route_chunks(self, read_data, points: List[List[float]]) -> List[int]:
        """The chunk whose boundary holds each point (else the nearest chunk's node)"""
        world = self._world(read_data)
        _, boundaries, _ = world.visible_sections()
        drivable = []
        for k in range(len(world.chunks)):
            boundary = (
                boundaries.get(world.boundary_number(k)) if world.is_drivable_section(world.chunks[k].number) else None
            )
            if boundary:
                drivable.append((k, [(p['x'], p['y']) for p in world.boundary_points(boundary)]))
        positions = [world.chunk_position(k) for k in range(len(world.chunks))]
        chunks = []
        for point in points:
            chunk = next((k for k, polygon in drivable if _inside(point[0], point[1], polygon)), None)
            if chunk is None:
                chunk = min(
                    range(len(positions)),
                    key=lambda k: (positions[k][0] - point[0]) ** 2 + (positions[k][1] - point[1]) ** 2,
                )
            chunks.append(chunk)
        return chunks

    def spatial_action(self, read_data, kind: str, action: str, args: Dict[str, Any]):
        if kind != 'route_point':
            return super().spatial_action(read_data, kind, action, args)
        return self.route_action(read_data, action, args)

    # moves

    def spatial_move(
        self, read_data, kind: str, handle_id: str, position: List[float], rotation: Optional[List[float]]
    ) -> Dict[Any, Any]:
        if kind == 'route_point':
            return self.route_move_values(read_data, handle_id, position)
        world = self._world(read_data)
        if kind == 'section':
            return self._move_section(world, int(handle_id), position, rotation)
        if kind == 'object':
            top, i = (int(x) for x in handle_id.split('/'))
            values = self._move_object(world, top, i, position, rotation)
            values.update(self._refit_tree(world, top, {i: values}))
            return values
        raise ValueError(f'Unknown spatial edit kind {kind}')

    def _instance_values(
        self,
        world,
        top: int,
        i: int,
        instance: dict,
        rows: Matrix,
        position: List[float],
        box: Tuple[List[float], List[float]],
        rotated: bool,
    ) -> Dict[Any, Any]:
        """The new values of an instance: its position, its rows when `rotated` (or when it had no matrix: the game's
        `no_matrix_flag` cleared), its box (float32; NFSU's int16 rounded outward; the rows as their 2.13 fixed point
        values)"""
        game = world.game
        path = world.instance_path(top, i)
        values = {}
        flags = world.instance_flags(instance)
        no_matrix = bool(flags & game.no_matrix_flag)
        if no_matrix:
            values[ResourcePath(world.stream_id, f'{path}/{game.flags_field}')] = flags & ~game.no_matrix_flag
        if rotated or no_matrix:
            rotation_block = self.world_instance_block.field_blocks_map['rotation'].child
            for k, value in enumerate(v for row in rows for v in row):
                values[ResourcePath(world.stream_id, f'{path}/rotation/{k}')] = stored_value(rotation_block, value)
        for axis, key in enumerate('xyz'):
            values[ResourcePath(world.stream_id, f'{path}/position/{key}')] = float32(position[axis])
            values[ResourcePath(world.stream_id, f'{path}/bounding_box_min/{key}')] = _box_value(
                game, box[0][axis], False
            )
            values[ResourcePath(world.stream_id, f'{path}/bounding_box_max/{key}')] = _box_value(
                game, box[1][axis], True
            )
        values.update(self._preculler_values(world, top, instance, path))
        return values

    @staticmethod
    def _preculler_values(world, top: int, instance: dict, path: str) -> Dict[Any, Any]:
        """A moved instance's preculler record (NFSU2, NFSMW: the 32 m cells where the camera does not see it, for
        where it stood) made record 0, empty in every preculler of the games' files: drawn from every cell"""
        game = world.game
        index = instance.get(game.preculler_field, 0) if game.preculler_field else 0
        if not index or index < 0:
            return {}
        for chunk in world.scenery(top)['sub_chunks']:
            data = chunk['data']
            if isinstance(data, dict) and data.get('chunk_id') == game.preculler_chunk:
                records = data.get('records', [])
                if records and not any(records[0]):
                    return {ResourcePath(world.stream_id, f'{path}/{game.preculler_field}'): 0}
        return {}

    def _placed_box(self, world, info, chunk, rows, position, old_box, turn, pivot, new_pivot):
        """The world box of an instance placed by `rows` / `position`: its pivot mesh's header box placed, else its old
        box turned by `turn` about `pivot` and moved to `new_pivot`"""
        mesh = world.pivot_mesh(info, chunk)
        if mesh is not None:
            return _box_of([_place(rows, position, c) for c in _corners(mesh.box_min, mesh.box_max)])
        return _box_of(
            [
                [a + b for a, b in zip(new_pivot, _apply(turn, [c[k] - pivot[k] for k in range(3)]))]
                for c in _corners(*old_box)
            ]
        )

    def _move_object(
        self, world, top: int, i: int, position: List[float], rotation: Optional[List[float]]
    ) -> Dict[Any, Any]:
        """An object moved: its pivot (`BlackBoxWorld.object_pivot`) to `position`, its axes to `rotation` (the scales
        kept); only moved: its box shifted, its matrix kept"""
        chunk = world.chunk_of_scenery[top]
        infos, instances, _, _ = world.scenery_parts(top)
        instance = instances[i]
        info = infos[instance['info_index']] if instance['info_index'] < len(infos) else None
        rows, stored_position = world.instance_matrix(instance)
        old_rotation, scales = rows_rotation(rows)
        mesh = world.pivot_mesh(info, chunk)
        pivot = world.object_pivot(instance, mesh)
        old_box = (_point(instance['bounding_box_min']), _point(instance['bounding_box_max']))
        new_rotation = _quaternion_matrix(rotation) if rotation else old_rotation
        rotated = (
            rotation is not None
            and max(abs(a - b) for ra, rb in zip(new_rotation, old_rotation) for a, b in zip(ra, rb)) > 1e-5
        )
        if not rotated:
            delta = [position[k] - pivot[k] for k in range(3)]
            new_position = [stored_position[k] + delta[k] for k in range(3)]
            box = ([old_box[0][k] + delta[k] for k in range(3)], [old_box[1][k] + delta[k] for k in range(3)])
            return self._instance_values(world, top, i, instance, rows, new_position, box, False)
        # the rows as stored (2.13 fixed point): the position puts the pivot where it was asked for with them
        new_rows = self._stored_rows(rotation_rows(new_rotation, scales))
        centre = [(a + b) / 2 for a, b in zip(mesh.box_min, mesh.box_max)] if mesh else [0.0, 0.0, 0.0]
        placed_centre = _place(new_rows, [0.0, 0.0, 0.0], centre)
        new_position = [position[k] - placed_centre[k] for k in range(3)]
        # the turn from the old axes to the new ones, for an object without a mesh: its old box turned about its pivot
        turn = [[sum(new_rotation[r][k] * old_rotation[c][k] for k in range(3)) for c in range(3)] for r in range(3)]
        box = self._placed_box(world, info, chunk, new_rows, new_position, old_box, turn, pivot, position)
        return self._instance_values(world, top, i, instance, new_rows, new_position, box, True)

    def _move_section(
        self, world, chunk: int, position: List[float], rotation: Optional[List[float]]
    ) -> Dict[Any, Any]:
        """A section moved and turned about z: every object of its sceneries about its node, their cull trees, its
        centre in the streaming sections table and its boundary"""
        pivot = world.chunk_position(chunk)
        turn = _quaternion_matrix(rotation) if rotation else [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]]
        rotated = max(abs(turn[r][c] - (r == c)) for r in range(3) for c in range(3)) > 1e-6

        def moved(p: List[float]) -> List[float]:
            offset = _apply(turn, [p[k] - pivot[k] for k in range(3)])
            return [position[k] + offset[k] for k in range(3)]

        values: Dict[Any, Any] = {}
        changed_by_scenery: Dict[int, Dict[int, Dict[Any, Any]]] = {}
        for top, i, instance, info in world.chunk_objects(chunk):
            rows, stored_position = world.instance_matrix(instance)
            old_box = (_point(instance['bounding_box_min']), _point(instance['bounding_box_max']))
            if rotated:
                new_rows = self._stored_rows([_apply(turn, row) for row in rows])
                new_position = moved(stored_position)
                box = self._placed_box(world, info, chunk, new_rows, new_position, old_box, turn, pivot, position)
            else:
                delta = [position[k] - pivot[k] for k in range(3)]
                new_rows = rows
                new_position = [stored_position[k] + delta[k] for k in range(3)]
                box = ([old_box[0][k] + delta[k] for k in range(3)], [old_box[1][k] + delta[k] for k in range(3)])
            instance_values = self._instance_values(world, top, i, instance, new_rows, new_position, box, rotated)
            changed_by_scenery.setdefault(top, {})[i] = instance_values
            values.update(instance_values)
        for top, changed in changed_by_scenery.items():
            values.update(self._refit_tree(world, top, changed))
        section = world.sections[world.chunks[chunk].section]
        centre = section.get('center') or {'x': 0, 'y': 0}
        number = section['number'] & 0xFFFF
        # a scenery the section holds for another number (NFSU's X99) moves without the section's centre
        own = world.chunks[chunk].number in (number, number - world.game.drivable_offset)
        if own:
            delta = None if rotated else [position[k] - pivot[k] for k in range(3)]
            values.update(self._move_section_data(world, chunk, moved, turn, delta))
        if own and (centre['x'] or centre['y']):
            moved_centre = moved([centre['x'], centre['y'], pivot[2]])
            for axis, key in enumerate('xy'):
                values[f'chunks/{world.sections_chunk}/data/sections/{world.chunks[chunk].section}/center/{key}'] = (
                    float32(moved_centre[axis])
                )
        values.update(self._move_boundary(world, chunk, moved))
        return values

    def _move_section_data(self, world, chunk: int, moved, turn: Matrix, delta: Optional[List[float]]) -> Dict:
        """What the stream file keeps of a section besides its sceneries, moved with it (`delta`: the move, None for a
        turned section): NFSU2's ground topology (moved only: its grid of 32 m cells runs along the world's axes),
        smackables (NFSU2: matrices and boxes; NFSMW: positions, the orientations in the physics frame not turned) and
        emitter instances (NFSU2: matrices). Lights, flares, sound triggers, NFSMW's collision, camera ground and
        emitters stay (`library/edit_warnings/blackbox.py` lists them)"""
        section = world.chunks[chunk].section
        values: Dict[Any, Any] = {}
        for top, top_section in enumerate(world.section_of_chunk):
            if top_section != section:
                continue
            chunk_id = world.index.ids[top]
            if chunk_id == TOPOLOGY_CHUNK and delta is not None:
                values.update(self._moved_topology(world, top, delta))
            elif chunk_id == SMACKABLES_CHUNK:
                values.update(self._moved_smackables(world, top, moved, turn))
            elif chunk_id == EMITTER_INSTANCES_CHUNK:
                values.update(self._moved_emitters(world, top, moved, turn))
        return values

    @staticmethod
    def _moved_topology(world, top: int, delta: List[float]) -> Dict[Any, Any]:
        """NFSU2's ground topology of a section moved by `delta` (x and y by whole 1/8 m, as the polygons store them,
        the grid's origin and box along; z: the polygons' height base by whole metres, their heights by the rest in
        1/256 m). None when a polygon would leave the int16 range: it stays (a warning lists it)"""
        data = world.stream['chunks'][top]['data']
        if not isinstance(data, dict):
            return {}
        dx, dy = round(delta[0] * 8) / 8, round(delta[1] * 8) / 8
        dz_base = round(delta[2])
        dz = round((delta[2] - dz_base) * 256) / 256
        values: Dict[Any, Any] = {}
        for k, sub in enumerate(data.get('sub_chunks', [])):
            sub_data = sub['data']
            if not isinstance(sub_data, dict):
                continue
            path = f'chunks/{top}/data/sub_chunks/{k}/data'
            if sub_data.get('chunk_id') == TOPOLOGY_HEADER_CHUNK:
                for key, d in (('x', dx), ('y', dy)):
                    values[ResourcePath(world.stream_id, f'{path}/origin/{key}')] = float32(sub_data['origin'][key] + d)
                for corner in ('bounding_box_min', 'bounding_box_max'):
                    for key, d in (('x', dx), ('y', dy), ('z', dz_base + dz)):
                        values[ResourcePath(world.stream_id, f'{path}/{corner}/{key}')] = float32(
                            sub_data[corner][key] + d
                        )
            elif sub_data.get('chunk_id') == TOPOLOGY_POLYGONS_CHUNK:
                for i, polygon in enumerate(sub_data.get('polygons', [])):
                    xs = [x + dx for x in polygon['x']]
                    ys = [y + dy for y in polygon['y']]
                    scale = 4 if polygon['flags'].get('heights_x4') else 1
                    zs = [z + dz / scale for z in polygon['z']]
                    z_base = polygon['z_base'] + dz_base
                    if (
                        max(abs(v) for v in xs + ys) >= 4096
                        or max(abs(z) for z in zs) >= 128
                        or not -32768 <= z_base < 32768
                    ):
                        return {}
                    for j in range(4):
                        values[ResourcePath(world.stream_id, f'{path}/polygons/{i}/x/{j}')] = xs[j]
                        values[ResourcePath(world.stream_id, f'{path}/polygons/{i}/y/{j}')] = ys[j]
                        if dz:
                            values[ResourcePath(world.stream_id, f'{path}/polygons/{i}/z/{j}')] = (
                                round(zs[j] * 256) / 256
                            )
                    if dz_base:
                        values[ResourcePath(world.stream_id, f'{path}/polygons/{i}/z_base')] = z_base
        return values

    @staticmethod
    def _moved_matrix(matrix: List[float], moved, turn: Matrix) -> List[float]:
        """A 4x4 matrix of row vectors (rows 0..2 axes, row 3 the position) moved and turned with a section"""
        rows = [_apply(turn, matrix[r * 4 : r * 4 + 3]) + [matrix[r * 4 + 3]] for r in range(3)]
        return [v for row in rows for v in row] + moved(matrix[12:15]) + [matrix[15]]

    def _moved_smackables(self, world, top: int, moved, turn: Matrix) -> Dict[Any, Any]:
        data = world.stream['chunks'][top]['data']
        values: Dict[Any, Any] = {}
        for i, smackable in enumerate(data.get('smackables', []) if isinstance(data, dict) else []):
            path = f'chunks/{top}/data/smackables/{i}'
            if 'matrix' in smackable:
                matrix = self._moved_matrix(smackable['matrix'], moved, turn)
                for k, v in enumerate(matrix):
                    values[ResourcePath(world.stream_id, f'{path}/matrix/{k}')] = float32(v)
                low, high = smackable['bounding_box_min'], smackable['bounding_box_max']
                box = _box_of([moved(c) for c in _corners(low[:3], high[:3])])
                for corner, point in (('bounding_box_min', box[0]), ('bounding_box_max', box[1])):
                    for k in range(3):
                        values[ResourcePath(world.stream_id, f'{path}/{corner}/{k}')] = float32(point[k])
            else:
                # the physics frame: (-world y, world z, world x)
                p = smackable['position']
                w = moved([p[2], -p[0], p[1]])
                for k, v in enumerate((-w[1], w[2], w[0])):
                    values[ResourcePath(world.stream_id, f'{path}/position/{k}')] = float32(v)
        return values

    def _moved_emitters(self, world, top: int, moved, turn: Matrix) -> Dict[Any, Any]:
        data = world.stream['chunks'][top]['data']
        values: Dict[Any, Any] = {}
        for i, instance in enumerate(data.get('instances', []) if isinstance(data, dict) else []):
            matrix = self._moved_matrix(instance['matrix'], moved, turn)
            for k, v in enumerate(matrix):
                values[ResourcePath(world.stream_id, f'chunks/{top}/data/instances/{i}/matrix/{k}')] = float32(v)
        return values

    def _move_boundary(self, world, chunk: int, moved) -> Dict[str, Any]:
        """The chunk's boundary polygon (visible sections chunk 0x80034150) moved, its box and centre (NFSU2, NFSMW)
        made again; none for a section whose number is a drivable section's boundary number (`boundary_number`)"""
        index, _, _ = world.visible_sections()
        number = world.boundary_number(chunk)
        if index is None or number is None:
            return {}
        for s, sub in enumerate(world.location['chunks'][index]['data'].get('sub_chunks', [])):
            for b, boundary in enumerate(sub['data'].get('boundaries', [])):
                if boundary['section_number'] != number:
                    continue
                path = f'chunks/{index}/data/sub_chunks/{s}/data/boundaries/{b}'
                values = {}
                points = [moved([p['x'], p['y'], 0.0]) for p in world.boundary_points(boundary)]
                for j, p in enumerate(points):
                    values[f'{path}/points/{j}/x'] = float32(p[0])
                    values[f'{path}/points/{j}/y'] = float32(p[1])
                if points and 'centre' in boundary:
                    low = [min(p[k] for p in points) for k in range(2)]
                    high = [max(p[k] for p in points) for k in range(2)]
                    for k, key in enumerate('xy'):
                        values[f'{path}/bounding_box_min/{key}'] = float32(low[k])
                        values[f'{path}/bounding_box_max/{key}'] = float32(high[k])
                        values[f'{path}/centre/{key}'] = float32((low[k] + high[k]) / 2)
                return values
        return {}

    def _refit_tree(self, world, top: int, changed: Dict[int, Dict[Any, Any]]) -> Dict[Any, Any]:
        """The cull tree of a scenery (nodes: a box, up to 5 children, an instance index >= 0 or minus a node index)
        after instances moved (`changed`: their new values): every node's box the union of its children's, as the files
        have them, stored as the instances' boxes (`_box_value`: NFSU's int16)"""
        infos, instances, instances_index, tree_index = world.scenery_parts(top)
        if tree_index is None:
            return {}
        nodes = world.scenery(top)['sub_chunks'][tree_index]['data'].get('nodes', [])
        prefix = world.instance_path(top, 0).rsplit('/', 1)[0]

        def instance_box(i: int):
            new = changed.get(i, {})
            box = []
            for corner in ('bounding_box_min', 'bounding_box_max'):
                box.append(
                    [
                        new.get(
                            ResourcePath(world.stream_id, f'{prefix}/{i}/{corner}/{key}'), instances[i][corner][key]
                        )
                        for key in 'xyz'
                    ]
                )
            return box

        boxes: Dict[int, Optional[List[List[float]]]] = {}

        def node_box(n: int, depth: int = 0):
            if n in boxes:
                return boxes[n]
            boxes[n] = None
            node = nodes[n]
            parts = []
            for child in node['children'][: node['children_amount']]:
                if child >= 0:
                    if child < len(instances):
                        parts.append(instance_box(child))
                elif -child < len(nodes) and depth < 64:
                    box = node_box(-child, depth + 1)
                    if box is not None:
                        parts.append(box)
            boxes[n] = (
                [[min(b[0][k] for b in parts) for k in range(3)], [max(b[1][k] for b in parts) for k in range(3)]]
                if parts
                else None
            )
            return boxes[n]

        values = {}
        tree_path = f'chunks/{top}/data/sub_chunks/{tree_index}/data/nodes'
        for n in range(len(nodes)):
            box = node_box(n)
            if box is None:
                continue
            for corner, values_of in (('bounding_box_min', box[0]), ('bounding_box_max', box[1])):
                for k, key in enumerate('xyz'):
                    value = _box_value(world.game, values_of[k], corner == 'bounding_box_max')
                    if value != nodes[n][corner][key]:
                        values[ResourcePath(world.stream_id, f'{tree_path}/{n}/{corner}/{key}')] = value
        return values

    def _stored_rows(self, rows: Matrix) -> Matrix:
        """The rows of an instance matrix as the file holds them (2.13 fixed point); a value beyond the stored range
        (+-4: an object scaled more than 4 along an axis, turned) raises instead of being stored clamped"""
        block = self.world_instance_block.field_blocks_map['rotation'].child
        schema = block.schema
        stored = [[stored_value(block, v) for v in row] for row in rows]
        for row, stored_row in zip(rows, stored):
            for v, s in zip(row, stored_row):
                if abs(v - s) > schema['value_interval']:
                    raise ValueError(
                        f'The object cannot be turned this way: a value of its matrix ({v:.3f}) would leave the '
                        f'{schema["min_value"]:g}..{schema["max_value"]:g} the file keeps'
                    )
        return stored
