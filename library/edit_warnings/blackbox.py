"""The game data of an NFS Underground, NFS Underground 2 or NFS Most Wanted world that a moved section or object leaves
where it was (`library/edit_warnings`). The moves are found by comparing the objects of the stream file in memory with
the file on disk. Only the sceneries parsed in memory are compared: an edit parses its scenery."""

import io
import os
from typing import Any, Dict, List, Optional, Tuple

from library.edit_warnings import checker

# the stream file's data of a section that stays when the section or an object of it moves: (chunk id, what it is)
_STAYING = {
    'nfsu': [],
    'nfsu2': [(0x80135000, 'world lights'), (0x80135100, 'light flares'), (0x80036000, 'sound triggers')],
    'nfsmw': [
        (0x0003B801, 'collision'),
        (0x00034159, 'camera ground'),
        (0x80036000, 'sound triggers'),
        (0x0003BC00, 'emitters'),
    ],
}
# what else stays when a section moves: the location's data outside the stream file
_SECTION_STAYING = {
    'nfsu': "the race's ground, roads and route of the race bundle",
    'nfsu2': 'the streamer barriers of the location bundle and the roads of ROUTES<location>/',
    'nfsmw': "the road network and the scenery overrides' places of the location bundle",
}
_INSTANCES_CHUNK = 0x00034103
_NFSU2_TOPOLOGY = 0x80034130
_NFSU_RACE_POLYGONS = 0x00034132
# a polygon this close to an object's old box (m) is taken as inside it
_REACH = 0.25

# (path, top) -> ((mtime, size) of the file read, instances of the scenery on disk): one entry per scenery, a save
# replaces it
_DISK_CACHE: Dict[Tuple[str, int], Tuple[Tuple[int, int], List[dict]]] = {}


def _world_checker(resource_id: str, block, data: dict) -> Optional[List[Dict[str, Any]]]:
    if not getattr(block, 'world_game', None):
        return None
    block.spatial_edit_resource(resource_id, 'object')
    world = block._world(data)
    game = world.game.game
    warnings = []
    for chunk, moved in _moved_objects(world).items():
        tops = [top for top, section in enumerate(world.section_of_chunk) if section == world.chunks[chunk].section]
        ids = {world.index.ids[top] for top in tops}
        staying = [label for chunk_id, label in _STAYING[game] if chunk_id in ids]
        name = world.chunks[chunk].name
        whole = len(moved) == sum(1 for _ in world.chunk_objects(chunk))
        turned = any(old['rotation'] != new['rotation'] for _, _, old, new in moved)
        if whole:
            parts = list(staying)
            if game == 'nfsu2' and turned and _NFSU2_TOPOLOGY in ids:
                parts.insert(0, 'its ground and walls (a turned section keeps its topology)')
            if game == 'nfsmw' and turned and 0x00034027 in ids:
                parts.append('smackable orientations (moved, not turned)')
            parts.append(_SECTION_STAYING[game])
            warnings.append(
                {
                    'title': f'Section {name} moved',
                    'detail': f'Not moved with it: {", ".join(parts)}',
                    'file': world.stream_path,
                }
            )
            continue
        polygons = _polygons_in_boxes(world, block, data, tops, [old for _, _, old, _ in moved])
        parts = []
        if polygons:
            parts.append(
                f'{polygons} polygon{"s" if polygons > 1 else ""} of the ground and walls inside the old boxes'
            )
        parts += [f"the section's {label}" for label in staying]
        if not parts:
            continue
        names = sorted({world.definition_name(info, chunk) for info, _, _, _ in moved})
        shown = ', '.join(names[:4]) + (f' and {len(names) - 4} more' if len(names) > 4 else '')
        warnings.append(
            {
                'title': f'{len(moved)} object{"s" if len(moved) > 1 else ""} of {name} moved',
                'detail': f'{shown}. Not moved with {"them" if len(moved) > 1 else "it"}: {", ".join(parts)}',
                'file': world.stream_path,
            }
        )
    return warnings


for _class_name in ('NfsuTrackBundle', 'Nfsu2LocationBundle', 'NfsmwLocationBundle'):
    checker(_class_name)(_world_checker)


def _moved_objects(world) -> Dict[int, List[Tuple[Optional[dict], int, dict, dict]]]:
    """Chunk -> (definition, instance index, instance on disk, instance in memory) of the moved instances of the
    sceneries parsed in memory"""
    from library.lazy import is_loaded

    moved: Dict[int, list] = {}
    for top, chunk in world.chunk_of_scenery.items():
        if not is_loaded(world.stream['chunks'][top]['data']):
            continue
        on_disk = _disk_instances(world, top)
        infos, instances, _, _ = world.scenery_parts(top)
        for i, old, new in _paired_instances(on_disk, instances):
            if old['position'] != new['position'] or old['rotation'] != new['rotation']:
                info = infos[new['info_index']] if new['info_index'] < len(infos) else None
                moved.setdefault(chunk, []).append((info, i, old, new))
    return moved


def _paired_instances(on_disk: List[dict], instances: List[dict]) -> List[Tuple[int, dict, dict]]:
    """(index in memory, instance on disk, instance in memory) of the instances of a scenery: paired by index while
    their count is the disk's, else an instance in memory equal to one on disk is unchanged and the rest are paired
    with the other ones on disk of their definition, in order (an added instance is left out)"""
    if len(on_disk) == len(instances):
        return [(i, old, new) for i, (old, new) in enumerate(zip(on_disk, instances))]

    def key(instance):
        return instance['info_index'], repr(instance['position']), repr(instance['rotation'])

    unmatched: Dict[tuple, List[dict]] = {}
    for old in on_disk:
        unmatched.setdefault(key(old), []).append(old)
    rest = []
    for i, new in enumerate(instances):
        same = unmatched.get(key(new))
        if same:
            same.pop(0)
        else:
            rest.append((i, new))
    left = {id(x) for xs in unmatched.values() for x in xs}
    by_definition: Dict[int, List[dict]] = {}
    for old in on_disk:
        if id(old) in left:
            by_definition.setdefault(old['info_index'], []).append(old)
    pairs = []
    for i, new in rest:
        olds = by_definition.get(new['info_index'])
        if olds:
            pairs.append((i, olds.pop(0), new))
    return pairs


def _disk_instances(world, top: int) -> List[dict]:
    """The instances of a scenery of the stream file as the file on disk has them"""
    from library.context import ReadContext
    from resources.blackbox.maps.nfsu import Nfsu2Scenery, NfsmwScenery, NfsuScenery
    from serializers.misc.blackbox_world import mapped_file

    stat = os.stat(world.stream_path)
    key, state = (world.stream_path, top), (stat.st_mtime_ns, stat.st_size)
    if _DISK_CACHE.get(key, (None,))[0] != state:
        offset = world.index.offsets[top]
        mapped = mapped_file(world.stream_path)
        try:
            length = int.from_bytes(mapped[offset + 4 : offset + 8], 'little')
            raw = bytes(mapped[offset : offset + 8 + length])
        finally:
            mapped.close()
        block = {'nfsu': NfsuScenery, 'nfsu2': Nfsu2Scenery, 'nfsmw': NfsmwScenery}[world.game.game]()
        # the chunks' 0x11 fillers align to the file's offsets
        buffer = io.BytesIO(bytes(offset % 16) + raw)
        buffer.seek(offset % 16)
        scenery = block.unpack(ReadContext(buffer), read_bytes_amount=len(raw))
        _DISK_CACHE[key] = (
            state,
            next(
                (
                    c['data'].get('instances', [])
                    for c in scenery['sub_chunks']
                    if c['data'].get('chunk_id') == _INSTANCES_CHUNK
                ),
                [],
            ),
        )
    return _DISK_CACHE[key][1]


def _polygons_in_boxes(world, block, data: dict, tops: List[int], instances: List[dict]) -> int:
    """How many polygons of the ground and walls lie inside the old boxes of moved objects: NFSU2's topology of the
    section, NFSU's race ground (the race bundle)"""
    boxes = [
        (
            [instance['bounding_box_min'][k] - _REACH for k in 'xyz'],
            [instance['bounding_box_max'][k] + _REACH for k in 'xyz'],
        )
        for instance in instances
    ]
    polygons = []
    if world.game.game == 'nfsu2':
        for top in tops:
            if world.index.ids[top] != _NFSU2_TOPOLOGY:
                continue
            for sub in world.stream['chunks'][top]['data'].get('sub_chunks', []):
                polygons += sub['data'].get('polygons', []) if isinstance(sub['data'], dict) else []
    elif world.game.game == 'nfsu':
        for chunk in data.get('chunks', []):
            if isinstance(chunk['data'], dict) and chunk['data'].get('chunk_id') == _NFSU_RACE_POLYGONS:
                polygons += chunk['data'].get('polygons', [])
    count = 0
    for polygon in polygons:
        scale = 4 if polygon['flags'].get('heights_x4') else 1
        corners = 4 if polygon['flags'].get('quad') else 3
        points = [
            (polygon['x'][j], polygon['y'][j], polygon['z_base'] + polygon['z'][j] * scale) for j in range(corners)
        ]
        if any(all(low[k] <= p[k] <= high[k] for p in points for k in range(3)) for low, high in boxes):
            count += 1
    return count
