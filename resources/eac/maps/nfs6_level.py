"""The props and the terrain of an NFS Hot Pursuit 2 PC level in the track viewer: `Nfs6AiPaths`' spatial kinds `prop`,
`terrain` and `terrain_polygon` (resources/eac/maps/nfs6.py), the chunk export's prop dummies and models
(`Nfs6AiPathsSerializer`).

What NFSHP2.exe does (decompiled functions in nfs-web `decomp/nfs6/port-work/track-editor/props/`):

- LevelManager_Load 0x4d90f0 reads the level's `level.dat`: its game objects first (GobDefs_Parse 0x4d8080: objects,
  reference records, physics records, model records...), then loads `levelG.o` with the EAGL dynamic loader (0x4d5c60,
  the textures of `level.fsh`).
- A game object (GOBManager 0x433f40) takes its reference record's model record: the first EAGL model of levelG.o whose
  name holds the record's name (0x4d9830 -> 0x4d6fa0, strstr: "000287" -> "levelft.000287"); its physics record. A
  kind 0 object (every one of the game's files) is put on the floor under it (0x43acc0, the compartments' floors) and
  raised by its physics record's height (+0x3c): the files hold those positions already (within 5 cm). Its quaternion
  is made a rotation matrix R (0x5ffa30); the model is drawn turned by R's transpose (signs face along their roads so,
  not with R: 0.98 against 0.64 on the flat models of Tropics level02, `probe_turn.py`).
- The compartments (`compNN.o`) are EAGL models in the world's coordinates, drawn as they are; the car drives on their
  floors (`compNN.viv` mesh.sim), separate geometry whose corners lie on drawn vertices: a moved vertex takes the
  corners at it along (resources/eac/maps/nfs6_floor.py).

Coordinates: the export space of the viewer is game x, -z, y (Z up, `eagl_to_export`: a turn, the game's models are
right-handed). A prop's drawn rotation in it is the quaternion (-x, z, -y, w) of the file's (x, y, z, w): the transpose
(the inverse turn) with its axis in the export's axes.
"""

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from library.spatial_edit import terrain_polygon_spatial_edit_kind, track_polygon_handle

# the prefix of the levelG.o models' names ("levelft.000287")
LEVEL_MODEL_PREFIX = 'levelft.'

NFS6_PROP_SPATIAL_EDIT_KIND = {
    'kind': 'prop',
    'title': 'Props',
    'description': "The level's game objects (level.dat: signs, cones, barriers), each a model of levelG.o: moved "
    'over the ground (the game puts them on the floor under them, raised by their physics record) and turned about '
    'the vertical. An edit opens level.dat in its own tab',
    'translate_axes': 'xy',
    'rotate_axes': 'z',
    'pick_entities': True,
}

NFS6_TERRAIN_SPATIAL_EDIT_KIND = {
    'kind': 'terrain',
    'title': 'Terrain',
    'description': 'The vertices of the compartments (compNN.o, EAGL models); several selected vertices also turn '
    "around their centre. An edit opens the compartment in its own tab. The car drives on the compartment's floor "
    "(compNN.viv mesh.sim): its corners at a moved vertex follow, their quads' normals and the floor's grid made "
    'again (compNN.viv in its own tab)',
    'translate_axes': 'xyz',
    'rotate_axes': 'xyz',
    'deforms_mesh': True,
}

NFS6_TERRAIN_POLYGON_SPATIAL_EDIT_KIND = terrain_polygon_spatial_edit_kind(
    'terrain',
    "A polygon is a triangle of a compartment's meshes (compNN.o: the triangle strips of a render method), drawn from "
    "both sides. Its texture is the image of the location's track.fsh its mesh's texture reference names: the "
    "compartment's meshes drawing the same reference (the texture at the other levels of detail and draw states) "
    'change with it. Its texture coordinates are those of its vertex records, which the triangles next to it in the '
    'strip share. An edit opens the compartment in its own tab',
)


@dataclass
class Nfs6LevelProp:
    """A game object of level.dat: its index, the name of its model record (None: none), position (game axes, Y up),
    the file's quaternion (x, y, z, w) and its height over the floor (its physics record's, None: none)"""

    index: int
    model: Optional[str]
    position: Tuple[float, float, float]
    rotation: Tuple[float, float, float, float]
    height: Optional[float]


def level_props(level_data: Optional[dict]) -> List[Nfs6LevelProp]:
    """The game objects of a level.dat (`Nfs6LevelData` data)"""
    import struct

    if not level_data:
        return []
    gobs = level_data['gob_definitions']
    references, models, physics = gobs['references'], gobs['models'], gobs['table_78']
    props = []
    for i, gob in enumerate(gobs['objects']):
        reference = (
            references[gob['reference']] if gob['kind'] != 2 and 0 <= gob['reference'] < len(references) else None
        )
        model, height = None, None
        if reference is not None:
            if 0 <= reference['model'] < len(models):
                model = models[reference['model']]['name'] or None
            if 0 <= reference['physics'] < len(physics):
                height = struct.unpack_from('<f', bytes(physics[reference['physics']]), 0x3C)[0]
        position = gob['position']
        props.append(
            Nfs6LevelProp(i, model, (position['x'], position['y'], position['z']), tuple(gob['rotation']), height)
        )
    return props


def export_rotation(rotation) -> List[float]:
    """The drawn rotation of a prop in the viewer's export space, quaternion [x, y, z, w], of the file's (x, y, z, w):
    its inverse (the game draws the transpose of its matrix) with the axis in the export's axes (`eagl_to_export`)"""
    x, y, z, w = rotation
    return [-x, z, -y, w]


def file_rotation(rotation: List[float]) -> List[float]:
    """The file's quaternion (x, y, z, w) of a drawn rotation in export space ([x, y, z, w]), a unit one"""
    x, y, z, w = rotation
    norm = (x * x + y * y + z * z + w * w) ** 0.5 or 1.0
    return [-x / norm, -z / norm, y / norm, w / norm]


def dummy_quaternion(rotation) -> List[float]:
    """A prop dummy's quaternion [w, x, y, z] (export axes, Blender's order) of the file's (x, y, z, w)"""
    x, y, z, w = export_rotation(rotation)
    return [w, x, y, z]


def level_models(levelg_data: Optional[dict]) -> Tuple[List[str], Dict[str, list]]:
    """The models of a levelG.o (`EaglModel` data): their names in the file's order and the meshes of each (its render
    methods "__GPRenderMethod_<model>_<i>")"""
    from resources.eac.geometries.nfs6 import _EaglElf, read_eagl_meshes

    if not levelg_data:
        return [], {}
    elf = _EaglElf(levelg_data)
    names = [s.split(':::')[-1] for s, _, _ in elf.symbols if s.startswith('__Model:::')]
    meshes: Dict[str, list] = {}
    for mesh in read_eagl_meshes(levelg_data):
        match = re.fullmatch(r'__GPRenderMethod_(.+)_\d+', mesh.name)
        if match:
            meshes.setdefault(match.group(1), []).append(mesh)
    return names, meshes


def find_level_model(names: List[str], record_name: Optional[str]) -> Optional[str]:
    """The model a model record's name draws: the first model whose name holds it (0x4d6fa0), None for none"""
    if not record_name:
        return None
    return next((name for name in names if record_name in name), None)


def model_digest(levelg_data: Optional[dict]) -> str:
    """A short digest of levelG.o's data, a part of its models' folder names in the export (an edited model is a new
    folder: the browser has no old copy of it)"""
    if not levelg_data:
        return 'none'
    return hashlib.sha1(bytes(levelg_data['sections_data'])).hexdigest()[:10]


def prop_handle(race, prop: Nfs6LevelProp, chunk: int, level_id: str) -> Dict[str, Any]:
    from resources.eac.geometries.nfs6 import eagl_to_export

    return {
        'id': str(prop.index),
        'chunk': chunk,
        'position': eagl_to_export(prop.position),
        'rotation': export_rotation(prop.rotation),
        'label': f'Prop {prop.index}' + (f' (model {prop.model})' if prop.model else ''),
        'match': {'gob': prop.index},
        'resource_id': level_id,
    }


def prop_move_values(race, prop: Nfs6LevelProp, level_id: str, position, rotation) -> Dict[Any, Any]:
    """New values of level.dat for the prop moved to `position` (export x, y) and turned to `rotation`: on the floor
    under it raised by its height, as the game puts it (none there: the height it had)"""
    from library.spatial_edit import ResourcePath
    from library.spatial_edit import float32
    from resources.eac.geometries.nfs6 import eagl_from_export

    path = f'gob_definitions/objects/{prop.index}'
    x, _, z = eagl_from_export([position[0], position[1], 0.0])
    y = prop.position[1]
    floors = race.floors()
    if floors is not None:
        under = prop.position[1] - (prop.height or 0.0)
        # a floor at 0.0 is one: only none found among the shown compartments looks in the others
        floor = floors.height(x, z, under, set(race.shown_compartments()))
        if floor is None:
            floor = floors.height(x, z, under)
        if floor is not None:
            y = floor + (prop.height or 0.0)
    values: Dict[Any, Any] = {
        ResourcePath(level_id, f'{path}/position/x'): float32(x),
        ResourcePath(level_id, f'{path}/position/y'): float32(y),
        ResourcePath(level_id, f'{path}/position/z'): float32(z),
    }
    if rotation is not None:
        stored = [float32(v) for v in file_rotation(rotation)]
        if sum(a * b for a, b in zip(stored, prop.rotation)) < 0:
            # the same turn, the sign of the file's
            stored = [-v for v in stored]
        values[ResourcePath(level_id, f'{path}/rotation')] = stored
    return values


# terrain: the compartments' vertices (`EaglModel`'s kind `vertex`), ids "<chunk>/<vertex>", and their triangles (kind
# `polygon`), ids "<chunk>/<triangle>"


def terrain_handles(compartment_id: str, chunk: int, label: str) -> List[Dict[str, Any]]:
    from library import require_resource

    (model_id, block, data), _ = require_resource(compartment_id)
    handles = []
    for handle in block.spatial_handles(data, 'vertex'):
        handles.append(
            {
                'id': f'{chunk}/{handle["id"]}',
                'chunk': chunk,
                'position': handle['position'],
                'rotation': None,
                'label': f'{label}: {handle["label"]}',
                'resource_id': model_id,
            }
        )
    return handles


def _terrain_polygon(model_id: str, block, data, handle: Dict[str, Any], chunk: int, label: str) -> Dict[str, Any]:
    """The `terrain_polygon` handle of a triangle of a compartment (its `EaglModel` kind `polygon` handle): its corners
    the `terrain` handles "<chunk>/<vertex>", drawn from both sides (the compartments' states cull none); its
    properties the model's and `texture_name_offset` (`EaglMeshSpatialEditable.texture_name_offset`)"""
    extra = {'uvs': handle['uvs']} if handle.get('uvs') is not None else {}
    return track_polygon_handle(
        f'{chunk}/{handle["id"]}',
        chunk,
        handle['corners'],
        [f'{chunk}/{v}' for v in handle['vertices']],
        f'{label}: {handle["label"]}',
        two_sided=True,
        properties={**handle['properties'], 'texture_name_offset': block.texture_name_offset(data, int(handle['id']))},
        resource_id=model_id,
        **extra,
    )


def terrain_polygon_handles(compartment_id: str, chunk: int, label: str) -> List[Dict[str, Any]]:
    from library import require_resource

    (model_id, block, data), _ = require_resource(compartment_id)
    return [_terrain_polygon(model_id, block, data, h, chunk, label) for h in block.spatial_handles(data, 'polygon')]


def terrain_polygon_handle(compartment_id: str, chunk: int, triangle: str, label: str) -> Dict[str, Any]:
    from library import require_resource

    (model_id, block, data), _ = require_resource(compartment_id)
    return _terrain_polygon(model_id, block, data, block.spatial_handle(data, 'polygon', triangle), chunk, label)


def texture_reference_value(name: str) -> int:
    """The value of a texture reference naming the image `name` (an alias of the compartments' track.fsh) for the
    track viewer's polygon panel: its 4 bytes as a big-endian number (the order of the names)"""
    return int.from_bytes(name.encode('latin-1')[:4].ljust(4, b'\0'), 'big')


def terrain_move_values(compartment_id: str, vertex: str, position) -> Dict[Any, Any]:
    from library import require_resource
    from library.spatial_edit import ResourcePath

    (model_id, block, data), _ = require_resource(compartment_id)
    # the model's own values, and its floor's (compNN.viv mesh.sim, `EaglMeshSpatialEditable.spatial_move`)
    block.spatial_edit_resource(model_id, 'vertex')
    return {
        path if isinstance(path, ResourcePath) else ResourcePath(model_id, path): value
        for path, value in block.spatial_move(data, 'vertex', vertex, position, None).items()
    }


def compartment_file_digest(path: str) -> str:
    """What a compartment chunk of the export is made of: the file on disk, or its data in memory when it has unsaved
    changes (edited in its tab)"""
    import os

    from library.changes_service import ChangesService
    from library.utils.id import path_to_name

    name = path_to_name(path)
    if ChangesService.is_unsaved(name):
        from library import require_file

        _, _, data = require_file(path)
        return hashlib.sha1(bytes(data['sections_data'])).hexdigest()
    stat = os.stat(path)
    return f'{stat.st_mtime_ns}:{stat.st_size}'


def chunk_compartments(race) -> List[str]:
    """The compartment file ("compNN.o") of each chunk of the track viewer's export (`Nfs6Race.chunk_numbers`: those
    the viewer shows with a model file)"""
    from resources.eac.maps.nfs6_race import location_compartments

    if not race.folder:
        return []
    models = location_compartments(race.folder)
    return [models[n][0] for n in race.chunk_numbers()]


def prop_chunks(race, props: List[Nfs6LevelProp]) -> List[int]:
    """The chunk of each prop: the shown compartment whose floor holds it (`Nfs6Race.chunks_of`), else the nearest"""
    return race.chunks_of([[p.position[0], p.position[2]] for p in props]) if props else []
