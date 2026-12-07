"""Editing a block's data by moving things in a 3D viewport (the GUI's track viewer and model editor).

A block whose data has positions the GUI shows in 3D (props, terrain vertices, road points, model vertices...)
declares in its `schema` under `spatial_edit` the kinds of things which can be moved, and implements
`SpatialEditable`. The GUI offers the tools of the declared kinds only: a kind without `rotate_axes` gets no rotation
gizmo. A model made of vertices and polygons implements `MeshSpatialEditable` instead, which declares the kinds
`vertex` and `polygon` from a few methods describing the mesh.

Positions and rotations are in the coordinates of the files the block's serializer writes for the viewer (the
"export space": the OBJ chunks and their dummies), so the GUI needs no knowledge of the game's axes or units. A move
is an event "the GUI moved handle `id` of `kind` to `position` with `rotation`": the block knows which native values
it changes (often several: offsets of the next vertices, the props of a moved road point, recomputed angles), and
returns them without changing the data. `apply_spatial_moves` applies the moves of the selected handles as one
undoable change and reads the handles back from the data, so the GUI gets the transform the file can hold (fixed point precision, clamped ranges, a prop
re-anchored to another road point) instead of the one it asked for. A model storing vertex normals has them edited the
same way (`apply_mesh_normals`, `MeshSpatialEditable.mesh_auto_normals`). A model keeping its vertices in raw bytes
(EAGL models: one bytes field) returns `BytesAt` values, which become 'binary_delta' changes of that field.
"""

import math
import time
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from library.utils.id import join_id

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
# }
SpatialHandle = Dict[str, Any]

# A vector, export space
Vector = List[float]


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
        relative to the block ('props/12/position'). Must not change `read_data`: the caller applies them as one
        undoable change"""
        raise NotImplementedError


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


def _get_path(data, path: str):
    for key in path.split('/'):
        data = data[int(key)] if isinstance(data, list) else data[key]
    return data


def apply_spatial_moves(
    resource_id: str, block: SpatialEditable, read_data, kind: str, moves: List[Dict[str, Any]]
) -> Tuple[List[Dict[str, Any]], List[SpatialHandle]]:
    """Applies moves of several handles (`{'id', 'position', 'rotation'}`) to `read_data` as one change: each move is
    made on the data the earlier ones left (a terrain vertex chain keeps the vertices moved before), a value changed by
    several moves gets one change, from its first old value to its last new one. Returns the 'set' changes (ids like
    the GUI builds them, old values included, for undo) and the handles read back from the changed data, in the order
    of `moves`"""
    changes = _ValueChanges(resource_id, read_data)
    for move in moves:
        changes.apply(block.spatial_move(read_data, kind, move['id'], move['position'], move.get('rotation')))
    handles = [block.spatial_handle(read_data, kind, move['id']) for move in moves]
    return changes.list(), handles


def apply_mesh_normals(
    resource_id: str,
    block: MeshSpatialEditable,
    read_data,
    normals: Dict[int, Union[Vector, List[Optional[Vector]]]],
) -> Tuple[List[Dict[str, Any]], List[SpatialHandle]]:
    """Sets the normals of vertices (vertex index -> export space vector, or the vectors of its corner groups for a
    vertex with split normals (None: unchanged); made unit vectors, a zero one is left out) as one change, as
    `apply_spatial_moves`: the changes and the vertex handles read back, in the order of `normals`"""
    changes = _ValueChanges(resource_id, read_data)
    indices = []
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
    return changes.list(), [block.spatial_handle(read_data, 'vertex', str(index)) for index in indices]


class _ValueChanges:
    """New values applied to the data one after another as one change: a value changed several times gets one 'set'
    change, from its first old value to its last new one (ids like the GUI builds them, old values included, for
    undo). `BytesAt` values change their bytes field in place (made a bytearray) and get a 'binary_delta' change each
    (one per field and range)"""

    def __init__(self, resource_id: str, read_data):
        self.resource_id = resource_id
        self.read_data = read_data
        self.timestamp = int(time.time() * 1000)
        self.changes: Dict[Any, Dict[str, Any]] = {}

    def apply(self, new_values: Dict[str, Any]):
        import copy

        for path, new_value in new_values.items():
            parent_path, _, key = path.rpartition('/')
            parent = _get_path(self.read_data, parent_path) if parent_path else self.read_data
            index = int(key) if isinstance(parent, list) else key
            change_id = join_id(self.resource_id, *path.split('/'))
            if _is_bytes_value(new_value):
                self._apply_bytes(parent, index, change_id, _as_list(new_value))
                continue
            old_value = parent[index]
            if old_value == new_value:
                continue
            if change_id not in self.changes:
                self.changes[change_id] = {
                    'id': change_id,
                    'timestamp': self.timestamp,
                    'op': 'set',
                    'oldValue': copy.deepcopy(old_value),
                }
            self.changes[change_id]['newValue'] = copy.deepcopy(new_value)
            parent[index] = new_value

    def _apply_bytes(self, parent, index, change_id: str, patches: List[BytesAt]):
        if not isinstance(parent[index], bytearray):
            parent[index] = bytearray(parent[index])
        field = parent[index]
        for patch in patches:
            end = patch.offset + len(patch.data)
            key = (change_id, patch.offset, len(patch.data))
            if key not in self.changes:
                self.changes[key] = {
                    'id': change_id,
                    'timestamp': self.timestamp,
                    'op': 'binary_delta',
                    'index': patch.offset,
                    'oldPart': list(field[patch.offset : end]),
                }
            self.changes[key]['newPart'] = list(patch.data)
            field[patch.offset : end] = patch.data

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
