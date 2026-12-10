"""Spatial edits of an NFS Underground, NFS Underground 2 or NFS Most Wanted world (an NFSU race bundle
TRACKS/TRACKBnnnn.lzc, `NfsuTrackBundle`; the location bundle TRACKS/L4RA.BUN, `Nfsu2LocationBundle`, or TRACKS/L2RA.BUN,
`NfsmwLocationBundle`): the kinds `section` (a chunk of the world, `serializers/misc/blackbox_world.py`: every object of
its sceneries, its centre in the streaming sections table, its boundary), `object` (a placed object, a scenery
instance of the stream file) and, for a world with a race route of its own (`world_route`), `route_point` (a `route`
kind: points moved, added, inserted, deleted, the route closed, reversed, its start set: `spatial_action`) with the race
saved as another race of the game (`track_slots`, `save_track`). The objects are in the stream file: their values are
changed through `ResourcePath`s, one change with the bundle's. Export space is the world's (Z up)."""

import math
from typing import Any, Dict, List, Optional, Tuple

from library.spatial_edit import ResourcePath, SpatialEditable, SpatialHandle, float32, stored_value


# route points are shown this far (m) over the ground under them
ROUTE_HANDLE_LIFT = 0.5

ROUTE_SPATIAL_EDIT_KIND = {
    'kind': 'route_point',
    'title': 'Route',
    'description': 'Edit the race route: move its points, double-click the ground to add one after the selected point '
    '(snapped to the nearest road), Delete removes the selected points. The race progress, laps and timing lines follow '
    'it; the start grids, timing lines and the route distances of the AI roads are made again with it',
    'translate_axes': 'xy',
    'rotate_axes': '',
    'route': True,
    # the points show through the buildings and the ground: a route is followed from far
    'see_through': True,
}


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


class BlackBoxWorldSpatialEditable(SpatialEditable):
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

    # the race route of a world with one (an NFSU race bundle)

    def world_route(self, read_data) -> Optional[Tuple[List[List[float]], bool]]:
        """The race route of the bundle: points [x, y] and whether it is a loop; None for a world without one"""
        return None

    def world_route_values(
        self, read_data, points: List[List[float]], closed: bool, start: Optional[float] = None
    ) -> Dict[Any, Any]:
        """New values of the data for the race route `points` (`closed`: a loop; `start`: the route distance of the start
        line, None: where it is), and of what the game derives from it"""
        raise NotImplementedError

    def world_route_heights(self, read_data, points: List[List[float]]) -> List[float]:
        """Heights of route points (for their handles)"""
        return [0.0] * len(points)

    def world_route_distances(self, read_data, points: List[List[float]], closed: bool) -> List[float]:
        """The route distance of each point"""
        return [0.0] * len(points)

    def track_slots(self, read_data, resource_id: str) -> List[Dict[str, Any]]:
        """The races the bundle's race can be saved as: {'race', 'name', 'kind', 'path', 'exists', 'current'}"""
        return []

    def save_track(self, read_data, resource_id: str, race: int) -> List[str]:
        """Writes the bundle's race, as edited, as the race `race`; the files written"""
        raise NotImplementedError('This world keeps no race of its own')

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
            wanted = set(indices)
            return [h for h in self._route_handles(world, read_data) if h['chunk'] in wanted]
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
        world = self._world(read_data)
        if kind == 'route_point':
            return self._route_handles(world, read_data)[int(handle_id)]
        if kind == 'section':
            return self._section_handle(world, int(handle_id))
        top, i = (int(x) for x in handle_id.split('/'))
        chunk = world.chunk_of_scenery[top]
        infos, instances, _, _ = world.scenery_parts(top)
        instance = instances[i]
        info = infos[instance['info_index']] if instance['info_index'] < len(infos) else None
        return self._object_handle(world, chunk, top, i, instance, info)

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
                'meshes': [m.name if m else None for m in meshes],
                'slots': list(world.game.slot_names),
                'radius': info['radius'] if info else None,
                'flags': [f'0x{bit:x}: {meaning}' for bit, meaning in self.world_instance_flags if flags & bit],
            },
        }

    def _route(self, read_data) -> Tuple[List[List[float]], bool]:
        route = self.world_route(read_data)
        if route is None:
            raise ValueError('This world keeps no race route')
        return route

    def _route_handles(self, world, read_data) -> List[SpatialHandle]:
        """The route's points, in the chunk whose boundary holds them (else the nearest chunk's node)"""
        points, closed = self._route(read_data)
        heights = self.world_route_heights(read_data, points)
        distances = self.world_route_distances(read_data, points, closed)
        _, boundaries, _ = world.visible_sections()
        drivable = []
        for k in range(len(world.chunks)):
            boundary = (
                boundaries.get(world.boundary_number(k)) if world.is_drivable_section(world.chunks[k].number) else None
            )
            if boundary:
                drivable.append((k, [(p['x'], p['y']) for p in world.boundary_points(boundary)]))
        positions = [world.chunk_position(k) for k in range(len(world.chunks))]
        handles = []
        for i, (point, z, distance) in enumerate(zip(points, heights, distances)):
            chunk = next((k for k, polygon in drivable if _inside(point[0], point[1], polygon)), None)
            if chunk is None:
                chunk = min(
                    range(len(positions)),
                    key=lambda k: (positions[k][0] - point[0]) ** 2 + (positions[k][1] - point[1]) ** 2,
                )
            handles.append(
                {
                    'id': str(i),
                    'chunk': chunk,
                    'position': [point[0], point[1], z + ROUTE_HANDLE_LIFT],
                    'rotation': None,
                    'label': f'Route point {i}' + (' (first)' if i == 0 else ''),
                    'details': {'distance': round(distance, 1), 'closed': closed, 'points': len(points)},
                }
            )
        return handles

    def spatial_action(self, read_data, kind: str, action: str, args: Dict[str, Any]):
        """The route's actions: 'insert' (`position` [x, y, ...] after the point `after`, -1: before the first one,
        None: after the last one), 'delete' (the points `ids`), 'close' (`closed`), 'reverse', 'start' (the start line
        at the point `id`). The result's `ids`: the points to select"""
        if kind != 'route_point':
            return super().spatial_action(read_data, kind, action, args)
        points, closed = self._route(read_data)
        points = [list(p) for p in points]
        start = None
        ids: List[str] = []
        if action == 'insert':
            after = args.get('after')
            index = len(points) if after is None else int(after) + 1
            points.insert(index, [float(args['position'][0]), float(args['position'][1])])
            ids = [str(index)]
        elif action == 'delete':
            removed = {int(x) for x in args.get('ids', [])}
            points = [p for i, p in enumerate(points) if i not in removed]
            if len(points) < 2:
                raise ValueError('A race route keeps 2 points at least')
        elif action == 'close':
            closed = bool(args.get('closed'))
        elif action == 'reverse':
            # a loop keeps its first point
            points = [points[0], *points[:0:-1]] if closed else points[::-1]
        elif action == 'start':
            index = int(args['id'])
            start = self.world_route_distances(read_data, points, closed)[index]
            ids = [str(index)]
        else:
            raise ValueError(f'No route action {action}')
        return self.world_route_values(read_data, points, closed, start), {'ids': ids}

    # moves

    def spatial_move(
        self, read_data, kind: str, handle_id: str, position: List[float], rotation: Optional[List[float]]
    ) -> Dict[Any, Any]:
        if kind == 'route_point':
            points, closed = self._route(read_data)
            points = [list(p) for p in points]
            points[int(handle_id)] = [position[0], position[1]]
            return self.world_route_values(read_data, points, closed)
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
        return values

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
        if own and (centre['x'] or centre['y']):
            moved_centre = moved([centre['x'], centre['y'], pivot[2]])
            for axis, key in enumerate('xy'):
                values[f'chunks/{world.sections_chunk}/data/sections/{world.chunks[chunk].section}/center/{key}'] = (
                    float32(moved_centre[axis])
                )
        values.update(self._move_boundary(world, chunk, moved))
        return values

    def _move_boundary(self, world, chunk: int, moved) -> Dict[str, Any]:
        """The chunk's boundary polygon (visible sections chunk 0x80034150) moved, its box and centre (NFSU2, NFSMW)
        made again"""
        index, _, _ = world.visible_sections()
        if index is None:
            return {}
        number = world.boundary_number(chunk)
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
        """The cull tree of a scenery (36-byte nodes: a box, up to 5 children, an instance index >= 0 or minus a node
        index) after instances moved (`changed`: their new values): every node's box the union of its children's, as
        the files have them"""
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
                    value = float32(values_of[k])
                    if value != nodes[n][corner][key]:
                        values[ResourcePath(world.stream_id, f'{tree_path}/{n}/{corner}/{key}')] = value
        return values

    def _stored_rows(self, rows: Matrix) -> Matrix:
        """The rows of an instance matrix as the file holds them (2.13 fixed point)"""
        block = self.world_instance_block.field_blocks_map['rotation'].child
        return [[stored_value(block, v) for v in row] for row in rows]
