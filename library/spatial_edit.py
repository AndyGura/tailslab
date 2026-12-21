"""Editing a block's data by moving things in a 3D viewport (the GUI's track viewer and model editor).

A block whose data has positions the GUI shows in 3D (props, terrain vertices, road points, model vertices...)
declares in its `schema` under `spatial_edit` the kinds of things which can be moved, and implements
`SpatialEditable`. The GUI offers the tools of the declared kinds only: a kind without `rotate_axes` gets no rotation
gizmo. A model made of vertices and polygons implements `MeshSpatialEditable` instead, which declares the kinds
`vertex` and `polygon` from a few methods describing the mesh, and a model with dummies (the points a game draws its
lights at) `DummySpatialEditable`, the kind `dummy`. A kind may be another resource's of the same file
(`SpatialEditable.spatial_edit_resource`), and a move may change another resource too (`ResourcePath`).

Positions and rotations are in the coordinates of the files the block's serializer writes for the viewer (the
"export space": the OBJ chunks and their dummies), so the GUI needs no knowledge of the game's axes or units. A move
is an event "the GUI moved handle `id` of `kind` to `position` with `rotation`": the block knows which native values
it changes (often several: offsets of the next vertices, the props of a moved road point, recomputed angles), and
returns them without changing the data. `apply_spatial_moves` applies the moves of the selected handles as one
undoable change and reads the handles back from the data, so the GUI gets the transform the file can hold (fixed point precision, clamped ranges, a prop
re-anchored to another road point) instead of the one it asked for. A model storing vertex normals has them edited the
same way (`apply_mesh_normals`, `MeshSpatialEditable.mesh_auto_normals`). A model keeping its vertices in raw bytes
(EAGL models: one bytes field) returns `BytesAt` values, which become 'binary_delta' changes of that field.
The moves of one change are made one after another (`apply_spatial_moves`); a block finds the copies of a moved thing
where they were before the change (`value_before_batch`) and makes what follows all of them once at its end
(`after_batch`). What the moves of a change share is made once for all of them (`batch_value`: what they leave as it
is), what the handles read back after it share once for all of those (`read_back_value`: a track's chunk layout).
"""

import math
import struct
import threading
import time
from collections import Counter
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterable, List, Optional, Tuple, Union

from library.utils.id import join_id

if TYPE_CHECKING:
    from library.linked_files import LinkedFile
    from library.texture_refs import ModelRef, TextureRef

# A spatial edit kind, as declared in a block's schema `spatial_edit` list:
# {
#     'kind': 'prop',                 # passed back to the block's methods
#     'title': 'Props',               # tool name in the GUI
#     'description': '...',           # tooltip
#     'translate_axes': 'xyz',        # gizmo axes for moving (export space), '' = cannot be moved
#     'rotate_axes': 'z',             # gizmo axes for rotating, '' = no rotation
#     'deforms_mesh': True,           # (optional) moving it drags the mesh vertices at its position, as a preview
#     'pick_entities': True,          # (optional) handles with `match` are picked by clicking the matched objects
#     'polygons_of': 'vertex',        # (optional) the handles are polygons of the handles of that kind: picked by
#                                     # their faces, a selected one selects its vertices, which are what moves
#     'normals': True,                # (optional) the vertices have normals (`MeshSpatialEditable.mesh_has_normals`)
#     'see_through': True,            # (optional) points inside a model (its dummies, `DummySpatialEditable`): markers
#                                     # show through it, picks ignore it, every handle is shown whatever meshes are
#                                     # hidden
#     'route': True,                  # (optional) the handles are the points of a route (a race route of a world,
#                                     # `RouteSpatialEditable`): the GUI adds, inserts and deletes them and changes the
#                                     # route (`SpatialEditable.spatial_action`)
#     'moves_others': True,           # (optional) a move changes other handles of the kind too, in any chunk, and
#                                     # reloads no chunk (an NFS HP2 PC path's end takes the ends joined to it): the
#                                     # track viewer reads the handles of every loaded chunk again after a change
# }
SpatialEditKind = Dict[str, Any]

# A handle, one movable thing:
# {
#     'id': '12',                     # unique within its kind
#     'chunk': 3,                     # the chunk of the viewer it belongs to (its files show it)
#     'position': [x, y, z],          # export space
#     'rotation': [x, y, z, w],       # quaternion, export space; None for a kind without rotation
#     'label': 'Prop #12',            # shown in the GUI
#     'data_path': 'props/12',        # (optional) the data shown in the GUI's detail panel, relative to the block
#     'match': {'object_index': 12},  # (optional) properties of the exported dummy drawing it
#     'part': '3',                    # (optional) the part of the model it belongs to (`MeshSpatialEditable`)
#     'normal': [x, y, z],            # (optional) a vertex's normal, export space (`mesh_has_normals`)
#     'normals': [[x, y, z], ...],    # (optional) a vertex with split normals: those of its corner groups
#                                     # (`mesh_vertex_split_normals`), `normal` is the first
#     # a handle of a `polygons_of` kind:
#     'corners': [[x, y, z], ...],    # export space, in the order of the drawn (front, counter-clockwise) side
#     'vertices': ['3', '7', '8'],    # ids of the handles of its corners, of the `polygons_of` kind
#     'two_sided': False,             # drawn from both sides
#     'uvs': [{'path': ..., 'shared': False}, ...],  # (optional) per corner: the data path of its texture coordinate
#                                     # ({'u', 'v'}), whether other polygons' corners use it (`mesh_polygon_uvs`)
#     'properties': {...},            # (optional) values of a polygon without data of its own, for the format's
#                                     # polygon properties (`mesh_polygon_properties`)
#     'resource_id': '...',           # (optional) its data in another resource than the block (an NFSMW world's
#                                     # object: a scenery instance of the stream file)
#     'details': {...},               # (optional) what the GUI shows about it besides its data
# }
SpatialHandle = Dict[str, Any]

# A vector, export space
Vector = List[float]


@dataclass(frozen=True)
class ResourcePath:
    """The key of a new value of another resource than the block's (`spatial_move`): a move changing two files at once
    (an NFSMW world's section: its objects in the stream file, its centre in the location bundle). `path` is relative
    to the data of `resource_id`; its change is undone and saved with the others"""

    resource_id: str
    path: str


@dataclass(frozen=True)
class BytesAt:
    """A new value of a model keeping its vertices in raw bytes (`spatial_move`, `mesh_vertex_values`,
    `mesh_normal_values`; keyed by the path of the bytes field, several of one field a list): the bytes `data` from
    `offset` on, the rest of the field kept. Each is a 'binary_delta' change"""

    offset: int
    data: bytes


class SpatialEditable:
    """Mixin of a block supporting spatial edits, see the module docstring"""

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
        """Handles of `kind` in the given chunks of the viewer (all of them when None)"""
        raise NotImplementedError

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> SpatialHandle:
        """One handle, read from the data as it is now"""
        raise NotImplementedError

    def spatial_move(
        self, read_data, kind: str, handle_id: str, position: List[float], rotation: Optional[List[float]]
    ) -> Dict[str, Any]:
        """New values of the data for the handle moved to `position` / `rotation` (export space), keyed by their path
        relative to the block ('props/12/position'), or by a `ResourcePath` of another resource. Must not change
        `read_data`: the caller applies them as one undoable change"""
        raise NotImplementedError

    def spatial_edit_resource(self, resource_id: str, kind: str) -> str:
        """The id of the resource whose block gives the handles of `kind` and takes their moves: this one, or another
        resource of the file declaring the kind too (an NFS6 car.o's dummies are the bones of the car's skeleton.o).
        Its handles have no `data_path` of this block"""
        return resource_id

    def spatial_action(
        self, read_data, kind: str, action: str, args: Dict[str, Any]
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """An edit of a kind's handles other than a move (a `route` kind's: a point added, inserted or deleted, the
        route closed or reversed): (new values as `spatial_move` returns them, without changing `read_data`; what the GUI
        gets back, e.g. the ids of the handles to select)"""
        raise NotImplementedError(f'No action {action} of {kind}')

    def spatial_textures(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List['TextureRef']:
        """The textures the handles `handle_ids` of `kind` draw (library/texture_refs.py: a prop's, the polygons' at a
        terrain vertex), each found in the file holding it, in order without repeats; `resource_id` is the block's.
        None of a kind drawing no texture"""
        return []

    def spatial_models(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List['ModelRef']:
        """The models the handles `handle_ids` of `kind` draw (library/texture_refs.py: a track prop's model), each found
        in the file holding it where an editor opens it (an archive item, a chunk), in order without repeats;
        `resource_id` is the block's. None of a kind drawing no model of its own"""
        return []


# route points are shown this far (m) over the ground under them
ROUTE_HANDLE_LIFT = 0.5


class PerCallValue:
    """An attribute of a block that serves every file of its class (its instance is shared), set for the API call being
    served: a value `spatial_edit_resource` gives that the later methods of the same call read (each GUI call runs on a
    thread of its own), never one another call set meanwhile. None until set in the thread"""

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        local = obj.__dict__.get('_per_call')
        return getattr(local, self.name, None) if local is not None else None

    def __set__(self, obj, value):
        setattr(obj.__dict__.setdefault('_per_call', threading.local()), self.name, value)


class TrackLinkedSpatialEditable(SpatialEditable):
    """A file next to a track whose handles lie on the track (a racing line across its slices, an audio scene's
    sources in its chunks): the track's kind edits it (`spatial_edit_resource`), handing the track's resource id over
    as `track_id` (`track_linked_resource`)"""

    track_id = PerCallValue()

    def _track(self):
        """The data of the track"""
        from library import require_resource

        if not self.track_id:
            raise ValueError('Edited through its track')
        (_, _, track), _ = require_resource(self.track_id)
        return track


def track_linked_resource(resource_id: str, linked: Optional['LinkedFile']) -> str:
    """The resource a track's kind edits in a file next to it (`SpatialEditable.spatial_edit_resource`): the linked
    file's, its block (`TrackLinkedSpatialEditable`) told the track's id; the track's own without the file"""
    from library import require_resource
    from library.utils.id import path_to_name

    path = linked.path(resource_id) if linked else None
    if not path:
        return resource_id
    linked_id = path_to_name(path)
    (_, block, _), _ = require_resource(linked_id)
    block.track_id = resource_id
    return linked_id


def route_spatial_edit_kind(description: str) -> dict:
    """The kind `route_point` of a block with a race route (`RouteSpatialEditable`), `description` telling what the game
    derives from the route"""
    return {
        'kind': 'route_point',
        'title': 'Route',
        'description': 'Edit the race route: move its points, double-click the ground to add one after the selected '
        f'point (snapped to the nearest road), Delete removes the selected points. {description}',
        'translate_axes': 'xy',
        'rotate_axes': '',
        'route': True,
        # the points show through the buildings and the ground: a route is followed from far
        'see_through': True,
    }


def terrain_polygon_spatial_edit_kind(vertex_kind: str, description: str) -> SpatialEditKind:
    """The kind `terrain_polygon` of a track's terrain (`polygons_of` its vertices, the kind `vertex_kind`): the track
    viewer selects polygons (`track_polygon_handle`), moves and turns their vertices as the vertex kind moves them, and
    edits the selected polygons' texture and flags in the adapter's polygon panel; `description` tells what a polygon
    is in the game's data and what its texture is"""
    return {
        'kind': 'terrain_polygon',
        'title': 'Polygons',
        'description': 'Select terrain polygons to edit their texture and properties; moving and turning them moves '
        f'their vertices, with the polygons sharing them (as the Terrain mode moves vertices). {description}',
        'translate_axes': 'xyz',
        'rotate_axes': 'xyz',
        'deforms_mesh': True,
        'polygons_of': vertex_kind,
    }


def track_polygon_handle(
    polygon_id: str,
    chunk: int,
    corners: List[Vector],
    vertices: List[str],
    label: str,
    data_path: Optional[str] = None,
    two_sided: bool = False,
    **extra,
) -> SpatialHandle:
    """A handle of a track's `terrain_polygon` kind: its `corners` (export space, the drawn side counter-clockwise, the
    first corner where the export's triangles fan from: the pick faces are those triangles) and the ids of the vertex
    handles at them (`vertices`, of the vertex kind; a corner of another chunk's vertex too), positioned at their
    centre. `extra`: further handle fields (`lods`, `uvs`, `properties`)"""
    return {
        'id': polygon_id,
        'chunk': chunk,
        'position': [sum(c[axis] for c in corners) / len(corners) for axis in range(3)],
        'rotation': None,
        'label': label,
        'data_path': data_path,
        'corners': corners,
        'vertices': vertices,
        'two_sided': two_sided,
        **extra,
    }


class RouteSpatialEditable(SpatialEditable):
    """Spatial edits of a block keeping a race route (an NFSU race bundle, an NFS HP2 PS2 track bundle, an NFS HP2 PC
    level's aipaths.dat: its values of the level's other files `ResourcePath`s): the kind
    `route_point` (`route_spatial_edit_kind`, a `route` kind) of the route's points, moved, added, inserted, deleted,
    the route closed, reversed, its start line put at a point (`spatial_action`), each edit one change making again
    what the game derives from the route (`race_route_values`); the race saved as another race of the game
    (`track_slots`, `save_track`). The block gives the route and its values through the `race_route*` hooks, and the
    chunk of the viewer each point's handle belongs to (`race_route_chunks`)"""

    def race_route(self, read_data) -> Optional[Tuple[List[List[float]], bool]]:
        """The race route of the block: points [x, y] (export space) and whether it is a loop; None without one"""
        return None

    def race_route_values(
        self, read_data, points: List[List[float]], closed: bool, start: Optional[float] = None
    ) -> Dict[Any, Any]:
        """New values of the data for the race route `points` (`closed`: a loop; `start`: the route distance of the start
        line, None: where it is), and of what the game derives from it"""
        raise NotImplementedError

    def race_route_reversed_values(self, read_data, points: List[List[float]], closed: bool) -> Dict[Any, Any]:
        """New values of the data for the race route driven the other way (a loop keeps its first point)"""
        return self.race_route_values(read_data, [points[0], *points[:0:-1]] if closed else points[::-1], closed)

    def race_route_heights(self, read_data, points: List[List[float]]) -> List[float]:
        """Heights of route points (for their handles)"""
        return [0.0] * len(points)

    def race_route_distances(self, read_data, points: List[List[float]], closed: bool) -> List[float]:
        """The route distance of each point"""
        return [0.0] * len(points)

    def race_route_chunks(self, read_data, points: List[List[float]]) -> List[int]:
        """The chunk of the viewer of each point's handle"""
        return [0] * len(points)

    def track_slots(self, read_data, resource_id: str) -> List[Dict[str, Any]]:
        """The races the block's race can be saved as: {'race', 'name', 'kind', 'path', 'exists', 'current'}"""
        return []

    def save_track(self, read_data, resource_id: str, race: int) -> List[str]:
        """Writes the block's race, as edited, as the race `race`; the files written"""
        raise NotImplementedError('This block keeps no race of its own')

    def _route(self, read_data) -> Tuple[List[List[float]], bool]:
        route = self.race_route(read_data)
        if route is None:
            raise ValueError('No race route here')
        return route

    def route_handles(self, read_data, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
        """The route's points (in the given chunks), numbered along the route, lifted `ROUTE_HANDLE_LIFT` over the
        ground"""
        points, closed = self._route(read_data)
        heights = self.race_route_heights(read_data, points)
        distances = self.race_route_distances(read_data, points, closed)
        wanted = None if chunks is None else set(chunks)
        handles = []
        for i, (point, z, distance, chunk) in enumerate(
            zip(points, heights, distances, self.race_route_chunks(read_data, points))
        ):
            if wanted is not None and chunk not in wanted:
                continue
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

    def route_handle(self, read_data, handle_id: str) -> SpatialHandle:
        """The handle of a route point, the route's handles made once for the handles read back after a change"""
        handles = read_back_value(('route_handles', id(read_data)), lambda: self.route_handles(read_data))
        return next(h for h in handles if h['id'] == handle_id)

    def route_move_values(self, read_data, handle_id: str, position: List[float]) -> Dict[Any, Any]:
        """The values of a route point moved: the route made again once for every point a change moves
        (`after_batch`)"""

        def values(moved: List[Tuple[int, List[float]]]) -> Dict[Any, Any]:
            points, closed = self._route(read_data)
            points = [list(p) for p in points]
            for index, point in moved:
                points[index] = point
            return self.race_route_values(read_data, points, closed)

        moved = (int(handle_id), [position[0], position[1]])
        return {} if after_batch(('route', id(read_data)), moved, values) else values([moved])

    def route_action(self, read_data, action: str, args: Dict[str, Any]) -> Tuple[Dict[Any, Any], Dict[str, Any]]:
        """The route's actions: 'insert' (`position` [x, y, ...] after the point `after`, -1: before the first one,
        None: after the last one), 'delete' (the points `ids`), 'close' (`closed`), 'reverse', 'start' (the start line
        at the point `id`). The result's `ids`: the points to select"""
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
            return self.race_route_reversed_values(read_data, points, closed), {'ids': ids}
        elif action == 'start':
            index = int(args['id'])
            start = self.race_route_distances(read_data, points, closed)[index]
            ids = [str(index)]
        else:
            raise ValueError(f'No route action {action}')
        return self.race_route_values(read_data, points, closed, start), {'ids': ids}


class DummySpatialEditable(SpatialEditable):
    """Spatial edits of a model's dummies, the kind `dummy` (`see_through`): points of the model a game draws lights,
    effects... at (an FCE's dummies, the bones of an NFS6 car's skeleton, the position markers of an NFS HP2 PS2 car,
    the light glares of a CRP car), in the export space of the model. The block lists them (`dummy_handles`) and
    writes a move (`dummy_values`). Listed before the block's other spatial edit bases: its `schema` adds the kind after
    theirs, its methods leave the other kinds to them"""

    # the kind's tooltip: what the dummies of the format are
    dummy_spatial_edit_description = 'Move the dummies: the points the game draws the lights and effects at'

    def dummy_handles(self, read_data) -> List[SpatialHandle]:
        """The dummies, export space, no rotation, chunk 0"""
        raise NotImplementedError

    def dummy_values(self, read_data, handle_id: str, position: List[float]) -> Dict[str, Any]:
        """New values of the data for dummy `handle_id` moved to `position` (export space), as `spatial_move`"""
        raise NotImplementedError

    @property
    def schema(self) -> Dict:
        schema = super().schema
        kind = {
            'kind': 'dummy',
            'title': 'Dummies',
            'description': self.dummy_spatial_edit_description + '. No points of the mesh: their markers show through '
            'it',
            'translate_axes': 'xyz',
            'rotate_axes': '',
            'see_through': True,
        }
        return {**schema, 'spatial_edit': [*schema.get('spatial_edit', []), kind]}

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
        if kind != 'dummy':
            return super().spatial_handles(read_data, kind, chunks)
        return self.dummy_handles(read_data) if chunks is None or 0 in chunks else []

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> SpatialHandle:
        if kind != 'dummy':
            return super().spatial_handle(read_data, kind, handle_id)
        return next(h for h in self.dummy_handles(read_data) if h['id'] == handle_id)

    def spatial_move(
        self, read_data, kind: str, handle_id: str, position: List[float], rotation: Optional[List[float]]
    ) -> Dict[str, Any]:
        if kind != 'dummy':
            return super().spatial_move(read_data, kind, handle_id, position, rotation)
        return self.dummy_values(read_data, handle_id, [float(x) for x in position])


def stored_value(block, value):
    """The value as the file holds it: written by `block` and read back (rounded, clamped, wrapped)"""
    return block.unpack_from_bytes(block.pack(value))


class MeshSpatialEditable(SpatialEditable):
    """Spatial edits of a model made of vertices and polygons (the GUI's model editor): the kinds `vertex` (move
    vertices, turn several of them around their centre) and `polygon` (`polygons_of` the vertices: select polygons,
    move and turn their vertices). The block describes its mesh in export space with `mesh_vertices`, `mesh_polygons`
    and `mesh_vertex_values`; all handles are in chunk 0 (a model is shown whole). Listed before the block class in the
    bases: its `schema` adds the edit kinds to the block's"""

    mesh_spatial_edit_kinds: List[SpatialEditKind] = [
        {
            'kind': 'vertex',
            'title': 'Vertices',
            'description': 'Move vertices; several selected vertices also turn around their centre. Polygons sharing '
            'a vertex move with it',
            'translate_axes': 'xyz',
            'rotate_axes': 'xyz',
            'deforms_mesh': True,
        },
        {
            'kind': 'polygon',
            'title': 'Polygons',
            'description': 'Select polygons to edit their properties; moving and turning them moves their vertices, '
            'with the polygons sharing them',
            'translate_axes': 'xyz',
            'rotate_axes': 'xyz',
            'deforms_mesh': True,
            'polygons_of': 'vertex',
        },
    ]

    # the model stores vertex normals (`mesh_vertex_normals`, `mesh_normal_values`): the GUI shows and edits them and
    # recalculates them from the polygons (`mesh_auto_normals`)
    mesh_has_normals = False

    @property
    def schema(self) -> Dict:
        kinds = self.mesh_spatial_edit_kinds
        if self.mesh_has_normals:
            kinds = [{**kind, 'normals': True} for kind in kinds]
        return {**super().schema, 'spatial_edit': kinds}

    def mesh_vertices(self, read_data) -> List[Optional[List[float]]]:
        """Export space position of each vertex (the index is the handle id), None for an item which is no vertex of
        the model (a morph delta vector)"""
        raise NotImplementedError

    def mesh_polygons(self, read_data) -> List[Optional[Dict[str, Any]]]:
        """Each polygon: {'vertices': indices of `mesh_vertices` in the order of the drawn side (counter-clockwise in
        export space), 'two_sided': drawn from both sides}, None for one which is not drawn as a face (a line)"""
        raise NotImplementedError

    def mesh_vertex_values(self, read_data, index: int, position: List[float]) -> Dict[str, Any]:
        """New values of the data (paths relative to the block, as `spatial_move` returns them) of vertex `index` moved
        to the export space `position`, as the file holds them (`stored_value`)"""
        raise NotImplementedError

    def mesh_vertex_normals(self, read_data) -> List[Optional[List[float]]]:
        """With `mesh_has_normals`: the export space normal of each vertex (indices as `mesh_vertices`), None for an
        item which is no vertex"""
        raise NotImplementedError

    def mesh_normal_values(self, read_data, index: int, normal: List[float]) -> Dict[str, Any]:
        """With `mesh_has_normals`: new values of the data (paths relative to the block) of the normal of vertex
        `index` set to the export space unit vector `normal` (every normal of a vertex with split normals), as the
        file holds them (`stored_value`)"""
        raise NotImplementedError

    def mesh_vertex_split_normals(self, read_data) -> Optional[List[Optional[List[Vector]]]]:
        """With `mesh_has_normals`, for a model whose vertices keep a normal per group of their corners (split normals:
        a record per hard edge, per side of a double-sided face): per vertex the normals of its groups, None for a
        vertex with one group (its `mesh_vertex_normals`). None: every vertex has one normal"""
        return None

    def mesh_split_normal_values(self, read_data, index: int, normals: List[Optional[Vector]]) -> Dict[str, Any]:
        """New values of the data of the normals of vertex `index`'s corner groups (`mesh_vertex_split_normals`) set to
        the export space unit vectors `normals` (None: unchanged), as `mesh_normal_values`"""
        return self.mesh_normal_values(read_data, index, next(n for n in normals if n is not None))

    def mesh_auto_normals(
        self, read_data, vertices: Optional[Iterable[int]] = None
    ) -> Dict[int, Union[Vector, List[Optional[Vector]]]]:
        """Normals of `vertices` (every vertex of a polygon when None) from the polygons: the mean of the unit normals of
        the drawn sides of the polygons using the vertex (Newell's normal of their corners), export space. Of the
        averages of the polygons' normals (unweighted, by area, by corner angle; also over the vertices at the same
        place) it is the one closest to the normals of the game files (NFS3 FCE: half of the vertices within 2.5
        degrees, a third within 0.8; none of them gives the files' normals exactly). A vertex of no polygon, or of
        degenerate ones only, is left out. A model with split normals returns per vertex the normals of its corner
        groups (None: a group of no polygon)"""
        positions = self.mesh_vertices(read_data)
        wanted = None if vertices is None else set(vertices)
        sums: Dict[int, List[float]] = {}
        for polygon in self.mesh_polygons(read_data):
            normal = polygon_unit_normal([positions[v] for v in polygon['vertices']]) if polygon else None
            if normal is None:
                continue
            for v in polygon['vertices']:
                if wanted is None or v in wanted:
                    add_vector(sums.setdefault(v, [0.0, 0.0, 0.0]), normal)
        normals = {}
        for v, total in sums.items():
            normal = unit_vector(total)
            if normal is not None:
                normals[v] = normal
        return normals

    def mesh_vertex_data_path(self, read_data, index: int) -> Optional[str]:
        return None

    def mesh_polygon_data_path(self, read_data, index: int) -> Optional[str]:
        return None

    def mesh_vertex_label(self, read_data, index: int) -> str:
        return f'Vertex {index}'

    def mesh_vertex_part(self, read_data, index: int) -> Optional[str]:
        """The part of the model the vertex belongs to, as the GUI component names the exported meshes' parts
        (`meshPartFunction`): the editor matches the handle to the meshes of its part only, not to other parts'
        vertices at the same place (levels of detail). None: matched by its position alone"""
        return None

    def mesh_polygon_part(self, read_data, index: int) -> Optional[str]:
        return None

    def mesh_polygon_label(self, read_data, index: int) -> str:
        return f'Polygon {index}'

    def mesh_polygon_uvs(self, read_data, index: int) -> Optional[List[Optional[Dict[str, Any]]]]:
        """For a model whose corners take their texture coordinates from items of their own (an index into a table of
        them): per corner {'path': the data path of its texture coordinate (a {'u', 'v'} item), 'shared': whether
        other polygons' corners use it too}, None for a corner without one; None: the GUI component finds them. A model
        keeping its vertices in raw bytes gives {'bytes_path': the path of the bytes field, 'offset': where the
        coordinate's two little-endian floats are in it, 'u', 'v': their values, 'shared'}"""
        return None

    def mesh_polygon_properties(self, read_data, index: int) -> Optional[Dict[str, Any]]:
        """Values of a polygon which has no data of its own (no `mesh_polygon_data_path`: a triangle of a strip), shown
        by the format's polygon properties; None: none"""
        return None

    def mesh_polygon_textures(self, read_data, indices: List[int], resource_id: str) -> List['TextureRef']:
        """The textures the polygons `indices` draw, each found in the file holding it (library/texture_refs.py);
        `resource_id` is the model's. None: the model has no textures of its own to show"""
        return []

    def spatial_textures(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List['TextureRef']:
        from library.texture_refs import unique_textures

        if kind == 'polygon':
            indices = [int(x) for x in handle_ids]
        elif kind == 'vertex':
            # the polygons at the vertices
            vertices = {int(x) for x in handle_ids}
            indices = [
                i
                for i, polygon in enumerate(self.mesh_polygons(read_data))
                if polygon is not None and vertices.intersection(polygon['vertices'])
            ]
        else:
            return super().spatial_textures(read_data, kind, handle_ids, resource_id)
        return unique_textures(self.mesh_polygon_textures(read_data, indices, resource_id)) if indices else []

    def _vertex_handle(
        self,
        read_data,
        index: int,
        position: List[float],
        normals: Optional[List] = None,
        split_normals: Optional[List] = None,
    ) -> SpatialHandle:
        handle = {
            'id': str(index),
            'chunk': 0,
            'position': position,
            'rotation': None,
            'label': self.mesh_vertex_label(read_data, index),
            'data_path': self.mesh_vertex_data_path(read_data, index),
            'part': self.mesh_vertex_part(read_data, index),
        }
        if normals is not None:
            handle['normal'] = normals[index]
            split = split_normals[index] if split_normals is not None else None
            if split is not None:
                handle['normals'] = split
        return handle

    def _normals(self, read_data) -> Tuple[Optional[List], Optional[List]]:
        """The normals of the vertices and their split normals (None: none)"""
        if not self.mesh_has_normals:
            return None, None
        return self.mesh_vertex_normals(read_data), self.mesh_vertex_split_normals(read_data)

    def _polygon_handle(self, read_data, index: int, polygon: Dict[str, Any], vertices) -> SpatialHandle:
        corners = [vertices[v] for v in polygon['vertices']]
        handle = {
            'id': str(index),
            'chunk': 0,
            'position': [sum(c[axis] for c in corners) / len(corners) for axis in range(3)],
            'rotation': None,
            'label': self.mesh_polygon_label(read_data, index),
            'data_path': self.mesh_polygon_data_path(read_data, index),
            'part': self.mesh_polygon_part(read_data, index),
            'corners': corners,
            'vertices': [str(v) for v in polygon['vertices']],
            'two_sided': polygon['two_sided'],
        }
        uvs = self.mesh_polygon_uvs(read_data, index)
        if uvs is not None:
            handle['uvs'] = uvs
        properties = self.mesh_polygon_properties(read_data, index)
        if properties is not None:
            handle['properties'] = properties
        return handle

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
        if chunks is not None and 0 not in chunks:
            return []
        vertices = self.mesh_vertices(read_data)
        if kind == 'vertex':
            normals, split_normals = self._normals(read_data)
            return [
                self._vertex_handle(read_data, i, p, normals, split_normals)
                for i, p in enumerate(vertices)
                if p is not None
            ]
        if kind == 'polygon':
            return [
                self._polygon_handle(read_data, i, polygon, vertices)
                for i, polygon in enumerate(self.mesh_polygons(read_data))
                if polygon is not None
            ]
        raise ValueError(f'Unknown spatial edit kind {kind}')

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> SpatialHandle:
        index = int(handle_id)
        vertices = self.mesh_vertices(read_data)
        if kind == 'vertex':
            return self._vertex_handle(read_data, index, vertices[index], *self._normals(read_data))
        if kind == 'polygon':
            return self._polygon_handle(read_data, index, self.mesh_polygons(read_data)[index], vertices)
        raise ValueError(f'Unknown spatial edit kind {kind}')

    def spatial_move(
        self, read_data, kind: str, handle_id: str, position: List[float], rotation: Optional[List[float]]
    ) -> Dict[str, Any]:
        # the GUI moves polygons by moving their vertices; a vertex has no rotation of its own
        if kind != 'vertex':
            raise ValueError(f'{kind} handles are moved by their vertices')
        return self.mesh_vertex_values(read_data, int(handle_id), position)


class VertexRecordLayout:
    """The vertices and triangles of a model whose meshes keep vertex records (a position, normal and texture
    coordinates each: EAGL models, NFS HP2 PS2 meshes) as the model editor edits them (`VertexRecordSpatialEditable`),
    built once per loaded model from the records as read. A vertex is a place of a mesh: the records of the mesh at
    one position (texture seams, hard edges and the two sides of a double-sided face have records of their own),
    grouped by the normal they have (a group per side or flat face; records of one smooth surface keep one normal).
    Positions and normals are read from the data each time, the grouping stays as read"""

    def __init__(self, meshes: List[Tuple[List[Any], Optional[List[Any]], List[Tuple[int, ...]]]]):
        """`meshes`: per mesh the positions and normals (None: none) of its records as read, and its triangles
        (records in the corner order of the export)"""
        # per vertex: its mesh, its records (indices in the mesh's records) grouped by their normal
        self.vertex_mesh: List[int] = []
        self.normal_groups: List[List[List[int]]] = []
        # per mesh and record: its vertex and normal group
        self.record_vertex: List[List[int]] = []
        self.record_group: List[List[int]] = []
        # per mesh: the triangles using each record
        self.record_users: List[Counter] = []
        # per triangle of every mesh in order: (mesh, triangle in the mesh, vertices, records); None for one with two
        # corners at one place
        self.polygons: List[Optional[Tuple[int, int, Tuple[int, ...], Tuple[int, ...]]]] = []
        for i, (positions, normals, triangles) in enumerate(meshes):
            first = len(self.vertex_mesh)
            vertex_of = {}
            record_vertex = []
            for position in positions:
                v = vertex_of.get(position)
                if v is None:
                    v = vertex_of[position] = len(self.vertex_mesh)
                    self.vertex_mesh.append(i)
                record_vertex.append(v)
            groups: List[Dict[Any, List[int]]] = [{} for _ in range(len(self.vertex_mesh) - first)]
            for r, v in enumerate(record_vertex):
                groups[v - first].setdefault(normals[r] if normals else None, []).append(r)
            record_group = [0] * len(positions)
            for vertex_groups in groups:
                self.normal_groups.append(list(vertex_groups.values()))
                for k, records in enumerate(self.normal_groups[-1]):
                    for r in records:
                        record_group[r] = k
            self.record_vertex.append(record_vertex)
            self.record_group.append(record_group)
            self.record_users.append(Counter(r for t in triangles for r in t))
            for k, records in enumerate(triangles):
                records = tuple(records)
                vertices = tuple(record_vertex[r] for r in records)
                self.polygons.append((i, k, vertices, records) if len(set(vertices)) == 3 else None)

    def records(self, vertex: int) -> List[int]:
        return [r for group in self.normal_groups[vertex] for r in group]


class VertexRecordSpatialEditable(MeshSpatialEditable):
    """Vertex, triangle and normal edits of a model of vertex records (`VertexRecordLayout`): a move writes every
    record of a vertex; a vertex keeps the normals of its groups of records (split normals). The block gives the
    layout (`record_layout`) and reads and writes records in export space (`record_position`, `record_normal`,
    `record_position_values`, `record_normal_values`); the handles' parts are the mesh indices"""

    mesh_has_normals = True

    def record_layout(self, read_data) -> VertexRecordLayout:
        raise NotImplementedError

    def record_position(self, read_data, mesh: int, record: int) -> List[float]:
        raise NotImplementedError

    def record_normal(self, read_data, mesh: int, record: int) -> Optional[List[float]]:
        """The export space normal of a record, None for a mesh without normals"""
        raise NotImplementedError

    def record_position_values(self, read_data, mesh: int, records: List[int], position: List[float]) -> Dict[str, Any]:
        """New values of the data (`mesh_vertex_values`) of the records of a mesh moved to the export space
        `position`"""
        raise NotImplementedError

    def record_normal_values(self, read_data, mesh: int, records: List[int], normal: List[float]) -> Dict[str, Any]:
        """New values of the data of the normals of the records of a mesh set to the export space unit vector `normal`,
        none for a mesh without normals"""
        raise NotImplementedError

    # the layouts of the data of the last models a block read (one block reads every file of its class: a track's
    # compartments edited together)
    _RECORD_LAYOUTS_KEPT = 64

    def _layout(self, read_data) -> VertexRecordLayout:
        """The layout of a model's data, kept across its vertex moves; made again after a change applied or reverted
        otherwise (`ChangeExecutor.structure_revision`: a Data tab edit, an import, an undo can change the records,
        counts and byte offsets in place)"""
        from library.changes_service import ChangeExecutor

        cache = self.__dict__.setdefault('_record_layout_cache', {})
        cached = cache.pop(id(read_data), None)
        revision = ChangeExecutor.structure_revision
        if cached is None or cached[0] is not read_data or cached[2] != revision:
            cached = (read_data, self.record_layout(read_data), revision)
        cache[id(read_data)] = cached
        while len(cache) > self._RECORD_LAYOUTS_KEPT:
            cache.pop(next(iter(cache)))
        return cached[1]

    def _position(self, read_data, layout: VertexRecordLayout, vertex: int) -> List[float]:
        return self.record_position(read_data, layout.vertex_mesh[vertex], layout.normal_groups[vertex][0][0])

    def _group_normals(self, read_data, layout: VertexRecordLayout, vertex: int) -> Optional[List[List[float]]]:
        """The normal of each of the vertex's groups, None for a mesh without normals"""
        mesh = layout.vertex_mesh[vertex]
        normals = [self.record_normal(read_data, mesh, group[0]) for group in layout.normal_groups[vertex]]
        return normals if normals[0] is not None else None

    def mesh_vertices(self, read_data) -> List[Optional[List[float]]]:
        layout = self._layout(read_data)
        return [self._position(read_data, layout, v) for v in range(len(layout.vertex_mesh))]

    def mesh_vertex_normals(self, read_data) -> List[Optional[List[float]]]:
        layout = self._layout(read_data)
        normals = [self._group_normals(read_data, layout, v) for v in range(len(layout.vertex_mesh))]
        return [n[0] if n else None for n in normals]

    def mesh_vertex_split_normals(self, read_data) -> Optional[List[Optional[List[List[float]]]]]:
        layout = self._layout(read_data)
        return [
            self._group_normals(read_data, layout, v) if len(layout.normal_groups[v]) > 1 else None
            for v in range(len(layout.vertex_mesh))
        ]

    def mesh_polygons(self, read_data) -> List[Optional[Dict[str, Any]]]:
        return [
            {'vertices': list(p[2]), 'two_sided': False} if p is not None else None
            for p in self._layout(read_data).polygons
        ]

    def mesh_vertex_values(self, read_data, index: int, position: List[float]) -> Dict[str, Any]:
        layout = self._layout(read_data)
        return self.record_position_values(read_data, layout.vertex_mesh[index], layout.records(index), position)

    def mesh_normal_values(self, read_data, index: int, normal: List[float]) -> Dict[str, Any]:
        return self.mesh_split_normal_values(
            read_data, index, [normal] * len(self._layout(read_data).normal_groups[index])
        )

    def mesh_split_normal_values(self, read_data, index: int, normals: List[Optional[List[float]]]) -> Dict[str, Any]:
        layout = self._layout(read_data)
        values: Dict[str, Any] = {}
        for group, normal in zip(layout.normal_groups[index], normals):
            if normal is not None:
                _merge_values(values, self.record_normal_values(read_data, layout.vertex_mesh[index], group, normal))
        return values

    def mesh_auto_normals(self, read_data, vertices=None) -> Dict[int, List[Optional[List[float]]]]:
        """The normal of each group of a vertex's records: the mean of the unit normals of the triangles having a corner
        in the group (`MeshSpatialEditable.mesh_auto_normals` per group), so the hard edges and the two sides of a
        double-sided face keep normals of their own. A triangle's normal is that of the side its corners' normals face:
        the strips of some models wind both ways (the EAGL Dog actor's: 36 of its 216 triangles), drawn from both
        sides"""
        layout = self._layout(read_data)
        positions = self.mesh_vertices(read_data)
        wanted = None if vertices is None else set(vertices)
        sums: Dict[Tuple[int, int], List[float]] = {}
        for polygon in layout.polygons:
            if polygon is None:
                continue
            mesh, _, triangle_vertices, records = polygon
            corners = [self.record_normal(read_data, mesh, r) for r in records]
            if corners[0] is None:
                continue
            normal = polygon_unit_normal([positions[v] for v in triangle_vertices])
            if normal is None:
                continue
            total = [0.0, 0.0, 0.0]
            for corner in corners:
                add_vector(total, corner)
            if sum(a * b for a, b in zip(normal, total)) < 0:
                normal = [-c for c in normal]
            for v, r in zip(triangle_vertices, records):
                if wanted is None or v in wanted:
                    add_vector(sums.setdefault((v, layout.record_group[mesh][r]), [0.0, 0.0, 0.0]), normal)
        normals: Dict[int, List[Optional[List[float]]]] = {}
        for (v, group), total in sums.items():
            unit = unit_vector(total)
            if unit is not None:
                normals.setdefault(v, [None] * len(layout.normal_groups[v]))[group] = unit
        return normals

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> SpatialHandle:
        if kind != 'vertex':
            return super().spatial_handle(read_data, kind, handle_id)
        # one vertex, not the whole mesh: a move of every vertex reads each one back
        layout = self._layout(read_data)
        index = int(handle_id)
        normals = self._group_normals(read_data, layout, index)
        return self._vertex_handle(
            read_data,
            index,
            self._position(read_data, layout, index),
            {index: normals[0] if normals else None},
            {index: normals if normals and len(normals) > 1 else None},
        )

    def mesh_vertex_part(self, read_data, index: int) -> Optional[str]:
        return str(self._layout(read_data).vertex_mesh[index])

    def mesh_polygon_part(self, read_data, index: int) -> Optional[str]:
        return str(self._layout(read_data).polygons[index][0])


def _merge_values(values: Dict[str, Any], new: Dict[str, Any]):
    """`new` values added to `values`: the `BytesAt` lists of one field joined"""
    for path, value in new.items():
        if path in values and _is_bytes_value(value) and _is_bytes_value(values[path]):
            values[path] = _as_list(values[path]) + _as_list(value)
        else:
            values[path] = value


def polygon_unit_normal(corners: List[Vector]) -> Optional[Vector]:
    """The unit normal of the side of a polygon its corners are counter-clockwise on (Newell's normal), None for a
    degenerate one"""
    normal = [0.0, 0.0, 0.0]
    for k, a in enumerate(corners):
        b = corners[(k + 1) % len(corners)]
        normal[0] += (a[1] - b[1]) * (a[2] + b[2])
        normal[1] += (a[2] - b[2]) * (a[0] + b[0])
        normal[2] += (a[0] - b[0]) * (a[1] + b[1])
    length = math.sqrt(sum(c * c for c in normal))
    return [c / length for c in normal] if length >= 1e-12 else None


def add_vector(total: Vector, vector: Vector):
    for axis in range(3):
        total[axis] += vector[axis]


def unit_vector(vector: Vector) -> Optional[Vector]:
    """`vector` scaled to length 1, None for a zero one"""
    length = math.sqrt(sum(float(c) ** 2 for c in vector))
    return [float(c) / length for c in vector] if length > 1e-9 else None


def cross_vector(a: Vector, b: Vector) -> Vector:
    """The cross product a x b of [x, y, z] vectors"""
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def xyz_cross(a: Dict, b: Dict) -> Dict:
    """The cross product a x b of {'x', 'y', 'z'} vectors (the games' points)"""
    return {
        'x': a['y'] * b['z'] - a['z'] * b['y'],
        'y': a['z'] * b['x'] - a['x'] * b['z'],
        'z': a['x'] * b['y'] - a['y'] * b['x'],
    }


def yaw_of(rotation: List[float]) -> float:
    """The heading of an export space quaternion [x, y, z, w]: of the turned x axis around the vertical (export z)
    axis"""
    qx, qy, qz, qw = rotation
    return math.atan2(2 * (qx * qy + qw * qz), 1 - 2 * (qy * qy + qz * qz))


def data_at_path(data, path: str):
    """The value at a path of keys joined by "/" (list indices as numbers) in parsed data"""
    for key in path.split('/'):
        data = data[int(key)] if isinstance(data, list) else data[key]
    return data


def float32(value: float) -> float:
    """A value as a 32-bit float stores it"""
    return struct.unpack('<f', struct.pack('<f', value))[0]


def moved_bounding_boxes(read_data, before, records: List[int], position: List[float], boxes) -> Dict[str, Any]:
    """New values of bounding boxes of a mesh whose records `records` move to `position`: `before` the positions of
    every record (an N x 3 numpy array), `boxes` (minimum corner path, maximum corner path, mask of the records the box
    bounds) per box, a corner an {x, y, z} item. A side moves by as much as the extent of the records on it (the stored
    values keep the file's margin and rounding, a side whose records did not move stays)"""
    after = before.copy()
    after[records] = position
    return extent_moved_boxes(read_data, before, after, boxes)


def extent_moved_boxes(read_data, before, after, boxes) -> Dict[str, Any]:
    """New values of bounding boxes of a mesh whose records moved from `before` to `after` (N x 3 numpy arrays of
    every record's position), `boxes` as `moved_bounding_boxes`'s: a side moves by as much as the extent of the records
    on it"""
    import numpy as np

    values = {}
    for min_path, max_path, inside in boxes:
        for point_path, extent in ((min_path, np.min), (max_path, np.max)):
            if isinstance(inside, np.ndarray) and not inside.any():
                continue
            point = data_at_path(read_data, point_path)
            moved = extent(after[inside], axis=0) - extent(before[inside], axis=0)
            for axis, delta in zip('xyz', moved):
                if delta:
                    values[f'{point_path}/{axis}'] = float32(point[axis] + float(delta))
    return values


# track vertices this close on every axis are copies of one vertex: the EAC tracks keep a vertex once per block using
# it, and in a block again where its levels of detail or its block objects meet the terrain
SAME_PLACE = 1e-3


def track_blocks_near(b: int, count: int, drawn_with: Iterable[int] = ()) -> List[int]:
    """The blocks of a track of `count` blocks which may hold copies of block `b`'s vertices: `b`, the blocks before
    and after it (the last block's next is block 0) and the blocks drawn with it (its visibility list `drawn_with`,
    numbers outside the track left out), in block order"""
    near = {b, (b - 1) % count, (b + 1) % count}
    near.update(n for n in drawn_with if 0 <= n < count)
    return sorted(near)


def vertices_at(place, vertices: Iterable[Tuple[Any, Any]], distance: float = SAME_PLACE) -> List[Any]:
    """The keys of the `vertices` ((key, {x, y, z}) pairs) within `distance` of `place` on every axis: the copies of a
    track vertex (`track_blocks_near`), the vertex itself included"""
    x, y, z = place['x'], place['y'], place['z']
    return [
        key
        for key, p in vertices
        if abs(p['x'] - x) <= distance and abs(p['y'] - y) <= distance and abs(p['z'] - z) <= distance
    ]


# the change `apply_spatial_moves` is making
_BATCH: ContextVar[Optional['_ValueChanges']] = ContextVar('spatial_edit_batch', default=None)
# the values its moves and the handles read back after it share (`batch_value`)
_BATCH_MEMO: ContextVar[Optional[Dict[Any, Any]]] = ContextVar('spatial_edit_batch_memo', default=None)
# the values the handles read back after a change share (`read_back_value`)
_READ_BACK: ContextVar[Optional[Dict[Any, Any]]] = ContextVar('spatial_edit_read_back', default=None)


def value_before_batch(read_data, path: str, current):
    """The value at `path` of `read_data` as it was before the moves of the change being made (`apply_spatial_moves`),
    `current` (the value now) when none of them changed it or outside a change: the copies of a moved track vertex are
    found where they were, so two vertices changing places in one change (a turn of a symmetric selection) keep their
    copies apart"""
    batch = _BATCH.get()
    return current if batch is None else batch.before.get((id(read_data), path), current)


def after_batch(key, item, values: Callable[[List[Any]], Dict[Union[str, ResourcePath], Any]]) -> bool:
    """Adds `item` to the items of `key` in the change being made (`apply_spatial_moves`): `values(items)` (the items in
    the order they were added) is applied once after its moves, on the data they left (a compartment floor following
    every vertex moved, its grid made once). False outside a change: the caller makes its values at once"""
    batch = _BATCH.get()
    if batch is None:
        return False
    batch.after.setdefault(key, (values, []))[1].append(item)
    return True


def batch_value(key, make: Callable[[], Any]):
    """`make()`, made once for every move and handle read back of the change being made (`apply_spatial_moves`), at
    each call outside one: for values its moves of one kind leave as they are (the spheres' centres of a track's
    articles for its terrain vertex moves); `key` names the value and its data (`id(read_data)`)"""
    memo = _BATCH_MEMO.get()
    if memo is None:
        return make()
    if key not in memo:
        memo[key] = make()
    return memo[key]


def read_back_value(key, make: Callable[[], Any]):
    """`make()`, made once for every handle read back after a change (`apply_spatial_moves`, `apply_mesh_normals`: the
    data is as the change left it), at each call outside one: a track's chunk layout; `key` names the value and its
    data (`id(read_data)`)"""
    memo = _READ_BACK.get()
    if memo is None:
        return make()
    if key not in memo:
        memo[key] = make()
    return memo[key]


def apply_spatial_moves(
    resource_id: str,
    block: SpatialEditable,
    read_data,
    kind: str,
    moves: List[Dict[str, Any]],
    record: Optional[Callable[[List[Dict[str, Any]]], None]] = None,
) -> Tuple[List[Dict[str, Any]], List[SpatialHandle]]:
    """Applies moves of several handles (`{'id', 'position', 'rotation'}`) to `read_data` as one change: each move is
    made on the data the earlier ones left (a terrain vertex chain keeps the vertices moved before; the copies of a
    moved thing found where they were before the change, `value_before_batch`), then the values made once for all of
    them (`after_batch`); a value changed by several moves gets one change, from its first old value to its last new
    one. Returns the 'set' changes (ids like the GUI builds them, old values included, for undo) and the handles read
    back from the changed data, in the order of `moves`. `record(changes)`: adds them to the history while the files
    they change are still held in the file cache (`_ValueChanges.release`)"""
    changes = _ValueChanges(resource_id, read_data)
    try:
        with changes:
            token, memo_token = _BATCH.set(changes), _BATCH_MEMO.set(changes.memo)
            try:
                for move in moves:
                    changes.apply(
                        block.spatial_move(read_data, kind, move['id'], move['position'], move.get('rotation'))
                    )
                for values, items in changes.after.values():
                    changes.apply(values(items))
            finally:
                _BATCH.reset(token)
                _BATCH_MEMO.reset(memo_token)
        memo_token = _BATCH_MEMO.set(changes.memo)
        try:
            handles = changes.read_back(lambda: [block.spatial_handle(read_data, kind, move['id']) for move in moves])
        finally:
            _BATCH_MEMO.reset(memo_token)
        if record is not None:
            record(changes.list())
    finally:
        changes.release()
    return changes.list(), handles


def apply_spatial_action(
    resource_id: str,
    block: SpatialEditable,
    read_data,
    kind: str,
    action: str,
    args: Dict[str, Any],
    record: Optional[Callable[[List[Dict[str, Any]]], None]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Applies an action of a kind (`SpatialEditable.spatial_action`) to `read_data` as one change: its 'set' changes
    (old values included, for undo) and the result of the action; `record` as `apply_spatial_moves`'"""
    changes = _ValueChanges(resource_id, read_data)
    try:
        with changes:
            values, result = block.spatial_action(read_data, kind, action, args)
            changes.apply(values)
        if record is not None:
            record(changes.list())
    finally:
        changes.release()
    return changes.list(), result


def apply_mesh_normals(
    resource_id: str,
    block: MeshSpatialEditable,
    read_data,
    normals: Dict[int, Union[Vector, List[Optional[Vector]]]],
    record: Optional[Callable[[List[Dict[str, Any]]], None]] = None,
) -> Tuple[List[Dict[str, Any]], List[SpatialHandle]]:
    """Sets the normals of vertices (vertex index -> export space vector, or the vectors of its corner groups for a
    vertex with split normals (None: unchanged); made unit vectors, a zero one is left out) as one change, as
    `apply_spatial_moves`: the changes and the vertex handles read back, in the order of `normals`"""
    indices = []
    changes = _ValueChanges(resource_id, read_data)
    try:
        with changes:
            for index, normal in normals.items():
                if normal and (normal[0] is None or isinstance(normal[0], (list, tuple))):
                    split = [unit_vector(n) if n is not None else None for n in normal]
                    if any(n is not None for n in split):
                        changes.apply(block.mesh_split_normal_values(read_data, index, split))
                        indices.append(index)
                    continue
                unit = unit_vector(normal)
                if unit is not None:
                    changes.apply(block.mesh_normal_values(read_data, index, unit))
                    indices.append(index)
        handles = changes.read_back(
            lambda: [block.spatial_handle(read_data, 'vertex', str(index)) for index in indices]
        )
        if record is not None:
            record(changes.list())
    finally:
        changes.release()
    return changes.list(), handles


class _ValueChanges:
    """New values applied to the data one after another as one change: a value changed several times gets one 'set'
    change, from its first old value to its last new one (ids like the GUI builds them, old values included, for
    undo). `BytesAt` values change their bytes field in place (a bytearray until the `with` block ends, bytes again then,
    as read) and get a 'binary_delta' change each (one per field and range). An exception in the `with` block (a later
    move failing) or in `read_back` undoes every value applied, the data's own objects put back. Every file a value is
    applied to stays in the file cache until `release` (a change moving the vertices of more compartments than the
    cache holds keeps every one: the ones it changed first are not dropped and read again from the disk)"""

    def __init__(self, resource_id: str, read_data):
        self.resource_id = resource_id
        self.read_data = read_data
        self.timestamp = int(time.time() * 1000)
        self.changes: Dict[Any, Dict[str, Any]] = {}
        # what puts a value back, by the key of its change, in the order of their first edit: (data, path, old value)
        # of a 'set', (data, path, offset, old bytes) of a range of bytes
        self._undo: Dict[Any, tuple] = {}
        # the values before the change of the paths it set: (id of the data, path) -> value (`value_before_batch`)
        self.before: Dict[Tuple[int, str], Any] = {}
        # the values made once after the moves: key -> (values function, items) (`after_batch`)
        self.after: Dict[Any, Tuple[Callable[[List[Any]], Dict], List[Any]]] = {}
        # the values the moves share, made once: key -> value (`batch_value`)
        self.memo: Dict[Any, Any] = {}
        # the files the change pinned in the file cache, let go by `release` (the GUI's changes service pins those of
        # the changes it adds)
        self.held: set = set()
        from library.changes_service import BytesEdits

        self.bytes_edits = BytesEdits()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *exc_info):
        self.bytes_edits.__exit__(exc_type, *exc_info)
        if exc_type is not None:
            self.revert()

    def hold(self, resource_id: str):
        """Keeps the file of a resource a value is applied to in the file cache until `release`"""
        from library.loader import pin_file, pinned_files
        from library.utils.id import id_to_path, split_id

        name = split_id(resource_id)[0]
        if name not in pinned_files:
            pin_file(id_to_path(name))
            self.held.add(name)

    def release(self):
        """Lets go the files the change pinned, but the ones the history now has unsaved changes of: they stay in the
        file cache until saved or closed (`ChangesService` pinned them when the change was recorded)"""
        from library.changes_service import ChangesService
        from library.loader import unpin_file
        from library.utils.id import id_to_path

        unsaved = ChangesService.unsaved_files() if self.held else set()
        for name in self.held - unsaved:
            unpin_file(id_to_path(name))
        self.held.clear()

    def read_back(self, read: Callable[[], Any]):
        """`read()` (the handles read back from the changed data, sharing `read_back_value`), the values undone if it
        raises"""
        token = _READ_BACK.set({})
        try:
            return read()
        except BaseException:
            self.revert()
            raise
        finally:
            _READ_BACK.reset(token)

    def revert(self):
        """Every value applied put back, the last edited first"""
        from library.changes_service import BytesEdits, ChangeExecutor
        from library.lazy import tree_edit

        ChangeExecutor.revision += 1
        with tree_edit(), BytesEdits() as edits:
            for undo in reversed(list(self._undo.values())):
                data, path = undo[0], undo[1]
                parent_path, _, key = path.rpartition('/')
                parent = data_at_path(data, parent_path) if parent_path else data
                index = int(key) if isinstance(parent, list) else key
                if len(undo) == 3:
                    parent[index] = undo[2]
                else:
                    edits.replace(parent, index, undo[2], undo[3], undo[3])
        self._undo.clear()
        self.changes.clear()
        self.before.clear()

    def apply(self, new_values: Dict[Union[str, ResourcePath], Any]):
        from library.changes_service import ChangeExecutor
        from library.lazy import tree_edit

        # the data changes: the caches of what is derived from it see another revision
        ChangeExecutor.revision += 1
        with tree_edit():
            self._apply(new_values)

    def _apply(self, new_values: Dict[Union[str, ResourcePath], Any]):
        import copy

        for path, new_value in new_values.items():
            resource_id, data = self.resource_id, self.read_data
            if isinstance(path, ResourcePath):
                # pinned before it is read: a file read while the pinned ones fill the cache is dropped at once
                self.hold(path.resource_id)
                resource_id, data, path = path.resource_id, self._resource_data(path.resource_id), path.path
            else:
                self.hold(resource_id)
            parent_path, _, key = path.rpartition('/')
            parent = data_at_path(data, parent_path) if parent_path else data
            index = int(key) if isinstance(parent, list) else key
            change_id = join_id(resource_id, *path.split('/'))
            if _is_bytes_value(new_value):
                self._apply_bytes(data, path, parent, index, change_id, _as_list(new_value))
                continue
            old_value = parent[index]
            new_value = _as_bytes(new_value)
            if old_value == new_value:
                continue
            if change_id not in self.changes:
                self.changes[change_id] = {
                    'id': change_id,
                    'timestamp': self.timestamp,
                    'op': 'set',
                    'oldValue': copy.deepcopy(_as_bytes(old_value)),
                }
                self._undo[change_id] = (data, path, old_value)
                self.before[(id(data), path)] = old_value
            self.changes[change_id]['newValue'] = copy.deepcopy(new_value)
            parent[index] = new_value

    def _resource_data(self, resource_id: str):
        from library import require_resource

        (_, _, data), _ = require_resource(resource_id)
        return data

    def _apply_bytes(self, data, path: str, parent, index, change_id: str, patches: List[BytesAt]):
        """Each patch written into the field, one 'binary_delta' change per range: the ranges of a field kept apart, a
        patch overlapping other ranges merged with them into one (old bytes of every range as they were first), so that
        the changes redo and undo in any order"""
        field = self.bytes_edits.editable(parent, index)
        for patch in patches:
            lo, hi = patch.offset, patch.offset + len(patch.data)
            overlapping = [
                k for k in self.changes if isinstance(k, tuple) and k[0] == change_id and k[1] < hi and k[1] + k[2] > lo
            ]
            key = (change_id, lo, hi - lo)
            if overlapping != [key]:
                lo = min([lo] + [k[1] for k in overlapping])
                hi = max([hi] + [k[1] + k[2] for k in overlapping])
                key = (change_id, lo, hi - lo)
                old = bytearray(field[lo:hi])
                for k in overlapping:
                    old[k[1] - lo : k[1] - lo + k[2]] = self._undo.pop(k)[3]
                    del self.changes[k]
                self.changes[key] = {
                    'id': change_id,
                    'timestamp': self.timestamp,
                    'op': 'binary_delta',
                    'index': lo,
                    'oldPart': list(old),
                }
                self._undo[key] = (data, path, lo, bytes(old))
            field[patch.offset : patch.offset + len(patch.data)] = patch.data
            self.changes[key]['newPart'] = list(field[lo:hi])

    def list(self) -> List[Dict[str, Any]]:
        return [
            c
            for c in self.changes.values()
            if (c['oldValue'] != c['newValue'] if c['op'] == 'set' else c['oldPart'] != c['newPart'])
        ]


def _is_bytes_value(value) -> bool:
    return isinstance(value, BytesAt) or (
        isinstance(value, list) and bool(value) and all(isinstance(x, BytesAt) for x in value)
    )


def _as_list(value) -> list:
    return value if isinstance(value, list) else [value]


def _as_bytes(value):
    """A bytes value as the data holds it (bytes, as read: not a bytearray of the edits in place), others as they are"""
    return bytes(value) if isinstance(value, (bytearray, memoryview)) else value


def apply_spatial_move(
    resource_id: str,
    block: SpatialEditable,
    read_data,
    kind: str,
    handle_id: str,
    position: List[float],
    rotation: Optional[List[float]],
) -> Tuple[List[Dict[str, Any]], SpatialHandle]:
    """`apply_spatial_moves` of one handle"""
    changes, handles = apply_spatial_moves(
        resource_id, block, read_data, kind, [{'id': handle_id, 'position': position, 'rotation': rotation}]
    )
    return changes, handles[0]
