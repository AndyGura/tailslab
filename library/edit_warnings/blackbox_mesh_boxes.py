"""The objects of an NFS Underground, NFS Underground 2 or NFS Most Wanted world whose stored box a mesh edited in the
stream file's tab ("Edit model") grew out of (`library/edit_warnings`). The game culls an object by its instance box
and its scenery's cull tree, which the mesh edit leaves as they were: the grown part can vanish while it is in view.
Turning the object makes its box again from its pivot mesh (`BlackBoxWorldSpatialEditable`; a move shifts it as it is).

Only the meshes loaded in the stream file's tree are looked at (an edit loads its pack), and only the objects drawing
that copy of the mesh (`BlackBoxWorld.pivot_mesh`: the copy of the object's own section). Removing it: delete this
module and its name in the import of `edit_warnings`."""

import itertools
from typing import Any, Dict, List, Optional, Tuple

from library.edit_warnings import checker

# how far (m) a placed mesh may stick out of a stored box beyond what the mesh on disk did: a vertex move gives the
# mesh header the extent + 0.01
_REACH = 0.05
# objects named in a warning's detail
_SHOWN = 6


def _mesh_boxes_checker(resource_id: str, block, data: dict) -> Optional[List[Dict[str, Any]]]:
    if not getattr(block, 'world_game', None):
        return None
    block.spatial_edit_resource(resource_id, 'object')
    world = block._world(data)
    edited = _edited_meshes(world)
    if not edited:
        return []
    edited_ids = {mesh_id for mesh_id, _, _ in edited.values()}
    outgrown: Dict[Tuple[int, int], List[str]] = {}
    for top, chunk in sorted(world.chunk_of_scenery.items()):
        infos, instances, _, _ = world.scenery_parts(top)
        # the definitions whose pivot mesh is an edited copy
        pivots = {}
        for k, info in enumerate(infos):
            if not edited_ids.intersection(info['mesh_ids']):
                continue
            mesh = world.pivot_mesh(info, chunk)
            if mesh is not None and (mesh.pack, mesh.index) in edited:
                pivots[k] = (info, mesh)
        if not pivots:
            continue
        for i, instance in enumerate(instances):
            if instance['info_index'] not in pivots:
                continue
            info, mesh = pivots[instance['info_index']]
            _, on_disk, _ = edited[(mesh.pack, mesh.index)]
            stored = [instance['bounding_box_min'][k] for k in 'xyz'], [instance['bounding_box_max'][k] for k in 'xyz']
            rows, position = world.instance_matrix(instance)
            if (
                _overflow(stored, _placed(rows, position, mesh))
                > _overflow(stored, _placed(rows, position, on_disk)) + _REACH
            ):
                name = world.definition_name(info, chunk)
                outgrown.setdefault((mesh.pack, mesh.index), []).append(
                    f'{world.chunks[chunk].name}: {name} (instance {i})'
                )
    warnings = []
    for key, objects in outgrown.items():
        _, _, mesh_name = edited[key]
        count = len(objects)
        shown = ', '.join(objects[:_SHOWN]) + (f' and {count - _SHOWN} more' if count > _SHOWN else '')
        warnings.append(
            {
                'title': f'{mesh_name} edited: {count} object{"s" if count > 1 else ""} outside '
                f'{"their boxes" if count > 1 else "its box"}',
                'detail': f"{shown}. The game culls an object by its stored box and its scenery's cull tree: the "
                f'grown part can vanish while it is in view. Turning an object makes its box again from the mesh.',
                'file': world.stream_path,
            }
        )
    return warnings


for _class_name in ('NfsuTrackBundle', 'Nfsu2LocationBundle', 'NfsmwLocationBundle'):
    checker(_class_name)(_mesh_boxes_checker)


def _edited_meshes(world) -> Dict[Tuple[int, int], Tuple[int, Any, str]]:
    """(pack, index) -> (mesh id, the mesh as the file on disk has it, its name) of the meshes whose header box in the
    stream file's tree differs from the file's: of the geometry packs loaded there only"""
    from library.lazy import is_loaded
    from serializers.misc.blackbox_world import GEOMETRY_PACK_CHUNK

    loaded = {
        top
        for top, chunk_id in enumerate(world.index.ids)
        if chunk_id == GEOMETRY_PACK_CHUNK
        and isinstance(world.stream['chunks'][top]['data'], dict)
        and is_loaded(world.stream['chunks'][top]['data'])
    }
    if not loaded:
        return {}
    res = {}
    for mesh_id, entries in world.index.meshes.items():
        for entry in entries:
            if entry.pack not in loaded:
                continue
            current = world.current_mesh(entry)
            if (current.box_min, current.box_max) != (entry.box_min, entry.box_max):
                res[(entry.pack, entry.index)] = (mesh_id, entry, entry.name)
    return res


def _placed(rows: List[List[float]], position: List[float], mesh) -> Tuple[List[float], List[float]]:
    """The world box of a mesh's header box placed by an instance's matrix rows and position"""
    points = [
        [sum(corner[k] * rows[k][axis] for k in range(3)) + position[axis] for axis in range(3)]
        for corner in itertools.product(*zip(mesh.box_min, mesh.box_max))
    ]
    return [min(p[axis] for p in points) for axis in range(3)], [max(p[axis] for p in points) for axis in range(3)]


def _overflow(stored, placed) -> float:
    """How far (m) a placed box sticks out of a stored one at most"""
    return max(max(stored[0][axis] - placed[0][axis], placed[1][axis] - stored[1][axis], 0.0) for axis in range(3))
