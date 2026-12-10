"""NFS Most Wanted's world as the game streams it: the location bundle TRACKS/L2RA.BUN (the streaming sections table,
the sections' boundaries and visible lists, the road network) and its stream file TRACKS/STREAML2RA.BUN (per section
its sceneries, geometry packs and texture packs; X / Y / V sections the shared geometry and textures).

The world is read the way the game reads it: a section's sceneries when the section is needed, a mesh when an object
drawing it is shown. The stream file is read lazily (`require_file`: a chunk is parsed on its first access, the GUI's
edits change the same data) and indexed once from its chunk headers (`nfsmw_stream_index`: every mesh's place, header
bounding box, triangle count and density, without parsing a pack). A chunk of the world (`NfsmwWorld.chunks`, the
viewer's chunks, a gg-web-engine map graph node each) is a section holding sceneries: a drivable section (number % 100 in
40..79) with its props scenery (number - 40) when it has no section of its own, another props section, Z0 (always
drawn)."""

import math
import mmap
import os
import struct
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from library.utils.id import join_id, path_to_name

SCENERY_CHUNK = 0x80034100
SCENERY_HEADER_CHUNK = 0x00034101
SCENERY_INFOS_CHUNK = 0x00034102
SCENERY_INSTANCES_CHUNK = 0x00034103
SCENERY_TREE_CHUNK = 0x00034105
GEOMETRY_PACK_CHUNK = 0x80134000
MESH_DESCRIPTOR_CHUNK = 0x80134010
MESH_HEADER_CHUNK = 0x00134011
STREAMING_SECTIONS_CHUNK = 0x00034110
VISIBLE_SECTIONS_CHUNK = 0x80034150
SECTION_BOUNDARIES_CHUNK = 0x00034152
VISIBLE_LISTS_CHUNK = 0x00034153

# a scenery of a drivable section number n + this also holds the props scenery n; its boundary and visible list are
# numbered n (`NFSMW_DRIVABLE_SECTION_OFFSET` of resources/blackbox/maps/nfsu.py)
DRIVABLE_SECTION_OFFSET = 40

# the instance flag of a mesh in world coordinates (no matrix)
NO_MATRIX_FLAG = 0x200

# meshes the scenery gives no model (speed.exe 0x7311f0: `bin_hash` of SKYDOME and SKY_SPECULAR, drawn by the sky)
UNDRAWN_MESH_IDS = {0xBE43EDBB, 0x90F70174}


def is_drivable_section(number: int) -> bool:
    """A drivable section (A..T, number % 100 in 40..79): terrain, roads, its props scenery number - 40"""
    return 40 <= number % 100 < 80 and number // 100 <= 20


@dataclass
class NfsmwMeshEntry:
    """A mesh of the stream file: its place (top-level chunk of the geometry pack, chunk of the pack), name, header
    bounding box (local coordinates), triangle count and triangle density (the scenery's level of detail reads both)"""

    pack: int
    index: int
    name: str
    box_min: Tuple[float, float, float]
    box_max: Tuple[float, float, float]
    triangles: int
    density: float

    @property
    def key(self) -> str:
        return f'{self.pack}_{self.index}'


@dataclass
class NfsmwStreamIndex:
    """Chunk headers of a stream file: offset and id of every top-level chunk, the meshes by mesh id (every copy: 564
    ids are in two packs)"""

    offsets: List[int]
    ids: List[int]
    meshes: Dict[int, List[NfsmwMeshEntry]] = field(default_factory=dict)

    def mesh(self, key: str) -> Optional[NfsmwMeshEntry]:
        pack, index = (int(x) for x in key.split('_'))
        return self._by_key().get((pack, index))

    def _by_key(self) -> Dict[Tuple[int, int], NfsmwMeshEntry]:
        if not hasattr(self, '_keys'):
            self._keys = {(e.pack, e.index): e for entries in self.meshes.values() for e in entries}
        return self._keys


_STREAM_INDEX_CACHE: Dict[str, Tuple[tuple, NfsmwStreamIndex]] = {}


def _chunk_headers(data: bytes, start: int, end: int):
    while start + 8 <= end:
        chunk_id, length = struct.unpack_from('<II', data, start)
        yield chunk_id, start + 8, min(start + 8 + length, end)
        start += 8 + length


def nfsmw_stream_index(path: str) -> NfsmwStreamIndex:
    """`NfsmwStreamIndex` of a stream file, read from its chunk headers and mesh headers only; cached until the file
    changes"""
    stat = os.stat(path)
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _STREAM_INDEX_CACHE.get(path)
    if cached and cached[0] == key:
        return cached[1]
    with open(path, 'rb') as f:
        # mapped, not read: the stream file is half a gigabyte
        data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) if stat.st_size else b''
    index = NfsmwStreamIndex([], [])
    for top, (chunk_id, start, end) in enumerate(_chunk_headers(data, 0, len(data))):
        index.offsets.append(start - 8)
        index.ids.append(chunk_id)
        if chunk_id != GEOMETRY_PACK_CHUNK:
            continue
        for k, (sub_id, sub_start, sub_end) in enumerate(_chunk_headers(data, start, end)):
            if sub_id != MESH_DESCRIPTOR_CHUNK:
                continue
            for header_id, header_start, header_end in _chunk_headers(data, sub_start, sub_end):
                if header_id != MESH_HEADER_CHUNK:
                    continue
                # the header's fields start 16-aligned from the beginning of the file (0x11 filler before)
                p = header_start + (-header_start % 0x10)
                if header_end - p < 0xA1:
                    break
                mesh_id, triangles = struct.unpack_from('<IH', data, p + 0x10)
                box_min = struct.unpack_from('<3f', data, p + 0x20)
                box_max = struct.unpack_from('<3f', data, p + 0x30)
                density = struct.unpack_from('<f', data, p + 0x9C)[0]
                name = bytes(data[p + 0xA0 : header_end]).split(b'\0')[0].decode('latin-1')
                index.meshes.setdefault(mesh_id, []).append(
                    NfsmwMeshEntry(top, k, name, box_min, box_max, triangles, density)
                )
                break
    if isinstance(data, mmap.mmap):
        data.close()
    _STREAM_INDEX_CACHE[path] = (key, index)
    return index


@dataclass
class NfsmwWorldChunk:
    """A chunk of the world: a section of the streaming sections table holding sceneries (top-level chunks of the
    stream file, by the scenery number of their header)"""

    section: int
    name: str
    number: int
    sceneries: Dict[int, int]


def _find_chunk(chunks: list, chunk_id: int) -> Optional[dict]:
    return next(
        (x['data'] for x in chunks if isinstance(x['data'], dict) and x['data'].get('chunk_id') == chunk_id), None
    )


def nfsmw_location_chunk(location_data: dict, chunk_id: int) -> Tuple[Optional[int], Optional[dict]]:
    """(index, data) of the first chunk `chunk_id` of a location bundle, (None, None) without one"""
    for i, chunk in enumerate(location_data.get('chunks', [])):
        if isinstance(chunk['data'], dict) and chunk['data'].get('chunk_id') == chunk_id:
            return i, chunk['data']
    return None, None


def is_nfsmw_location(location_data: dict) -> bool:
    """An NFSMW location bundle: its streaming sections table has NFSMW's records (`NfsmwStreamingSections`: centres)"""
    _, table = nfsmw_location_chunk(location_data, STREAMING_SECTIONS_CHUNK)
    return bool(table and table.get('sections') and 'center' in table['sections'][0])


class NfsmwWorld:
    """The world of a location bundle (`location_data`) and its stream file (`stream_path`, read lazily: the same data
    the GUI edits). `chunks`: the sections holding sceneries, in the order of the table"""

    def __init__(self, location_data: dict, stream_path: str):
        from library import require_file

        self.location = location_data
        self.sections_chunk, table = nfsmw_location_chunk(location_data, STREAMING_SECTIONS_CHUNK)
        self.sections: List[dict] = table['sections'] if table else []
        self.stream_path = stream_path
        self.stream_id, _, self.stream = require_file(stream_path)
        self.index = nfsmw_stream_index(stream_path)
        self.section_of_chunk = self._sections_of_chunks()
        self.chunks: List[NfsmwWorldChunk] = []
        self.chunk_of_section: Dict[int, int] = {}
        # scenery number -> chunk index (a props scenery n is in its drivable section n + 40), and the number of each
        # scenery chunk
        self.chunk_of_number: Dict[int, int] = {}
        self.number_of_scenery: Dict[int, int] = {}
        for top, chunk_id in enumerate(self.index.ids):
            if chunk_id != SCENERY_CHUNK or self.section_of_chunk[top] is None:
                continue
            section = self.section_of_chunk[top]
            if section not in self.chunk_of_section:
                self.chunk_of_section[section] = len(self.chunks)
                s = self.sections[section]
                self.chunks.append(NfsmwWorldChunk(section, s['name'], s['number'], {}))
            header = _find_chunk(self.scenery(top)['sub_chunks'], SCENERY_HEADER_CHUNK)
            number = header['section_number'] if header else self.sections[section]['number']
            chunk = self.chunk_of_section[section]
            self.chunks[chunk].sceneries[number] = top
            self.chunk_of_number.setdefault(number, chunk)
            self.number_of_scenery[top] = number

    def _sections_of_chunks(self) -> List[Optional[int]]:
        """The section (index in the table) each top-level chunk of the stream file is in, None for none"""
        ranges = sorted((s['offset'], s['offset'] + s['size'], i) for i, s in enumerate(self.sections) if s['size'])
        starts = [r[0] for r in ranges]
        res = []
        for offset in self.index.offsets:
            k = bisect_right(starts, offset) - 1
            res.append(ranges[k][2] if k >= 0 and offset < ranges[k][1] else None)
        return res

    def scenery(self, top: int) -> dict:
        """The data of the scenery chunk `top` of the stream file (parsed on first access)"""
        return self.stream['chunks'][top]['data']

    def scenery_number(self, top: int) -> Optional[int]:
        """The scenery number of the header of a scenery chunk"""
        return self.number_of_scenery.get(top)

    def scenery_parts(self, top: int) -> Tuple[List[dict], List[dict], Optional[int], Optional[int]]:
        """(definitions, instances, index of the instances sub-chunk, index of the cull tree sub-chunk) of a scenery"""
        sub_chunks = self.scenery(top)['sub_chunks']
        infos, instances, instances_index, tree_index = [], [], None, None
        for i, chunk in enumerate(sub_chunks):
            chunk_id = chunk['data'].get('chunk_id') if isinstance(chunk['data'], dict) else None
            if chunk_id == SCENERY_INFOS_CHUNK:
                infos = chunk['data'].get('infos', [])
            elif chunk_id == SCENERY_INSTANCES_CHUNK:
                instances, instances_index = chunk['data'].get('instances', []), i
            elif chunk_id == SCENERY_TREE_CHUNK:
                tree_index = i
        return infos, instances, instances_index, tree_index

    def instance_path(self, top: int, instance: int) -> str:
        """Path of an instance in the stream file's data"""
        _, _, instances_index, _ = self.scenery_parts(top)
        return f'chunks/{top}/data/sub_chunks/{instances_index}/data/instances/{instance}'

    def instance_id(self, top: int, instance: int) -> str:
        return join_id(self.stream_id, *self.instance_path(top, instance).split('/'))

    def chunk_objects(self, chunk: int):
        """(scenery top-level chunk, instance index, instance, its definition) of every instance of the chunk"""
        for number, top in sorted(self.chunks[chunk].sceneries.items(), key=lambda x: x[1]):
            infos, instances, _, _ = self.scenery_parts(top)
            for i, instance in enumerate(instances):
                info = infos[instance['info_index']] if instance['info_index'] < len(infos) else None
                yield top, i, instance, info

    def mesh(self, mesh_id: int, chunk: Optional[int] = None) -> Optional[NfsmwMeshEntry]:
        """The copy of a mesh an object of the chunk draws: the one in its own section, else the first one"""
        entries = self.index.meshes.get(mesh_id)
        if not entries or mesh_id in UNDRAWN_MESH_IDS:
            return None
        if chunk is not None and len(entries) > 1:
            section = self.chunks[chunk].section
            own = [e for e in entries if self.section_of_chunk[e.pack] == section]
            if own:
                return own[0]
        return entries[0]

    def object_meshes(self, info: Optional[dict], chunk: int) -> List[Optional[NfsmwMeshEntry]]:
        """The meshes of a definition's 4 slots (None for none)"""
        if info is None:
            return [None] * 4
        return [self.mesh(mesh_id, chunk) if mesh_id else None for mesh_id in info['mesh_ids']]

    def object_pivot(self, instance: dict, mesh: Optional[NfsmwMeshEntry]) -> List[float]:
        """Where an object's handle is: the centre of its slot 0 mesh's box placed by the instance (a mesh in world
        coordinates: the centre of its box), else its position"""
        rows, position = instance_matrix(instance)
        if mesh is None:
            return position
        centre = [(a + b) / 2 for a, b in zip(mesh.box_min, mesh.box_max)]
        return [sum(centre[k] * rows[k][axis] for k in range(3)) + position[axis] for axis in range(3)]

    def chunk_box(self, chunk: int) -> Optional[Tuple[List[float], List[float]]]:
        """The union of the bounding boxes of the chunk's instances: of its sceneries' cull tree roots (node 0 holds
        every instance, its box the union of theirs in every file; the edits keep it so), else of the instances"""
        low, high = [math.inf] * 3, [-math.inf] * 3

        def take(box_min: dict, box_max: dict):
            for axis, key in enumerate('xyz'):
                low[axis] = min(low[axis], box_min[key])
                high[axis] = max(high[axis], box_max[key])

        for top in self.chunks[chunk].sceneries.values():
            _, instances, _, tree_index = self.scenery_parts(top)
            nodes = self.scenery(top)['sub_chunks'][tree_index]['data'].get('nodes') if tree_index is not None else None
            if nodes:
                take(nodes[0]['bounding_box_min'], nodes[0]['bounding_box_max'])
            else:
                for instance in instances:
                    take(instance['bounding_box_min'], instance['bounding_box_max'])
        return (low, high) if low[0] <= high[0] else None

    def chunk_position(self, chunk: int) -> List[float]:
        """The chunk's node: the centre of its section in the table (x, y; its instances' boxes without one) at the
        middle height of its instances' boxes"""
        box = self.chunk_box(chunk)
        section = self.sections[self.chunks[chunk].section]
        centre = section['center']
        if box is None:
            return [centre['x'], centre['y'], 0.0]
        if centre['x'] == 0 and centre['y'] == 0:
            return [(box[0][k] + box[1][k]) / 2 for k in range(3)]
        return [centre['x'], centre['y'], (box[0][2] + box[1][2]) / 2]

    def visible_sections(self) -> Tuple[Optional[int], Dict[int, dict], Dict[int, dict]]:
        """(index of the visible sections chunk, boundaries by section number, visible lists by section number) of the
        location bundle, the drivable ones lowered by `DRIVABLE_SECTION_OFFSET` as stored"""
        index, visible = nfsmw_location_chunk(self.location, VISIBLE_SECTIONS_CHUNK)
        boundaries, lists = {}, {}
        for sub in (visible or {}).get('sub_chunks', []):
            for boundary in sub['data'].get('boundaries', []):
                boundaries.setdefault(boundary['section_number'], boundary)
            for visible_list in sub['data'].get('lists', []):
                lists.setdefault(visible_list['section_number'], visible_list)
        return index, boundaries, lists

    def boundary_number(self, chunk: int) -> int:
        """The number a chunk's boundary and visible list have"""
        number = self.chunks[chunk].number
        return number - DRIVABLE_SECTION_OFFSET if is_drivable_section(number) else number


_WORLD_CACHE: Dict[tuple, NfsmwWorld] = {}


def nfsmw_world(location_data: dict, stream_path: str) -> NfsmwWorld:
    """The `NfsmwWorld` of a location bundle's data and its stream file, made again only when either was read again
    (another data object) or the stream file changed on disk: its chunks and their sceneries do not change with the
    values edited"""
    from library import require_file

    _, _, stream = require_file(stream_path)
    key = (id(location_data), stream_path, id(stream), id(nfsmw_stream_index(stream_path)))
    world = _WORLD_CACHE.get(key)
    if world is None or world.stream is not stream or world.location is not location_data:
        _WORLD_CACHE.clear()
        world = _WORLD_CACHE[key] = NfsmwWorld(location_data, stream_path)
    return world


def instance_matrix(instance: dict) -> Tuple[List[List[float]], List[float]]:
    """Rows of the rotation and scale matrix and the position of an instance: world = v.x row0 + v.y row1 + v.z row2 +
    position (a mesh in world coordinates, flag 0x200: identity and 0)"""
    if instance['exclude_flags'] & NO_MATRIX_FLAG:
        return [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], [0.0, 0.0, 0.0]
    m = instance['rotation']
    return [m[0:3], m[3:6], m[6:9]], [instance['position'][k] for k in 'xyz']


def nfsmw_world_stream_id(stream_path: str) -> str:
    return path_to_name(stream_path)
