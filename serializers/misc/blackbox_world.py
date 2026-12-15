"""The worlds of NFS Underground, NFS Underground 2 and NFS Most Wanted as the games stream them: a bundle of the world
(NFSU a race bundle TRACKS/TRACKBnnnn.lzc, NFSU2 a location bundle TRACKS/L4RA.BUN, NFSMW TRACKS/L2RA.BUN: the streaming
sections table, the sections' boundaries and visible lists) and its stream file (TRACKS/STREAML1RA.BUN,
STREAML4RA.BUN, STREAML2RA.BUN: per section its sceneries, geometry packs and texture packs; X / Y sections the shared
geometry and textures). What the games differ by is a `WorldGame` (`NFSU_WORLD`, `NFSU2_WORLD`, `NFSMW_WORLD`).

The world is read the way the game reads it: a section's sceneries when the section is needed, a mesh when an object
drawing it is shown. The stream file is read lazily (`require_file`: a chunk is parsed on its first access, the GUI's
edits change the same data) and indexed once from its chunk headers (`stream_index`: every mesh's place, header
bounding box, triangle count and density, without parsing a pack). A chunk of the world (`BlackBoxWorld.chunks`, the
viewer's chunks, a gg-web-engine map graph node each) is a section holding sceneries: a drivable section (the game's
`drivable_numbers`) with, in NFSU2 / NFSMW, its props scenery (number - `drivable_offset`) when it has no section of its
own, another props section, Z0 (always drawn); a scenery a section holds for another number (NFSU's X99: the props of
85 sections without a section of their own, always loaded) is a chunk of its own."""

import math
import mmap
import os
import struct
from bisect import bisect_right
from dataclasses import dataclass, field, replace
from typing import Dict, FrozenSet, List, Optional, Tuple

from library.utils.id import join_id
from resources.blackbox.chunks import find_chunk, find_chunk_index, find_chunks, iter_chunks

SCENERY_CHUNK = 0x80034100
SCENERY_HEADER_CHUNK = 0x00034101
SCENERY_INFOS_CHUNK = 0x00034102
SCENERY_INSTANCES_CHUNK = 0x00034103
GEOMETRY_PACK_CHUNK = 0x80134000
MESH_DESCRIPTOR_CHUNK = 0x80134010
MESH_HEADER_CHUNK = 0x00134011
VISIBLE_SECTIONS_CHUNK = 0x80034150


@dataclass(frozen=True)
class WorldSky:
    """The sky dome a game's sky code draws, which the scenery gives no model: its mesh (`mesh_id`), drawn centred on
    the camera (`follows_camera`) or where the first instance of a definition of it as slot 0 stands (Speed1.exe
    Scenery_GetLocatorMatrix 0x5715d0); the textures of the dome the code draws as those of a time of day (`replaced`
    by the names of `times`, in the same order; `default` the first the game draws)"""

    mesh_id: int
    follows_camera: bool = False
    replaced: Tuple[str, ...] = ()
    times: Tuple[Tuple[str, Tuple[str, ...]], ...] = ()
    default: Optional[str] = None
    # the textures the sky's effect draws besides the dome's own (NFSMW's SKY_TEXTURE_MISC_1..3)
    shader_textures: Tuple[str, ...] = ()


@dataclass(frozen=True)
class WorldGame:
    """What a game's world differs by: its bundle's streaming sections table chunk, its scenery's cull tree chunk, the
    drivable sections (number % 100 in `drivable_numbers`, letters A..T) and their offset (g_SectionNumberOffset: a
    drivable section n + it holds the props scenery n, its boundary and visible list are numbered n), the instance field
    of the flags and the flag of a mesh in world coordinates, the meshes the scenery gives no model, the mesh slots of a
    definition and what each is (the first `drawn_slots` the main views', the others the reflections' and mirrors'),
    whether the instances' and cull nodes' boxes are int16 (rounded outward), the meshes of the ground (name prefixes,
    in every section), the mesh header's layout (`mesh_header`), the scenery's preculler chunk and the instance field
    indexing its records (none in NFSU)"""

    game: str
    sections_chunk: int
    tree_chunk: int
    drivable_offset: int
    drivable_numbers: Tuple[int, int]
    flags_field: str
    no_matrix_flag: int
    undrawn_mesh_ids: FrozenSet[int]
    slot_names: Tuple[str, ...]
    drawn_slots: int
    integer_boxes: bool = False
    floor_mesh_prefixes: Tuple[str, ...] = ('TRN_',)
    # the marker in a ground mesh's name of the roads' ground (NFSU's TRS<sections>_ROAD..., NFSU2's TRN_..._ROAD...),
    # None for a game without one
    road_mesh_marker: Optional[str] = None
    preculler_chunk: Optional[int] = None
    preculler_field: Optional[str] = None
    sky: Optional[WorldSky] = None
    # the layers of the world's light flares by type (`nfsuFlareLayer`'s), none without flares
    flare_layers: Optional[Dict[int, List[dict]]] = None
    # the layers of the light flares of the drawn meshes' markers by marker type (NFSMW), none without
    marker_flare_layers: Optional[Dict[int, List[dict]]] = None
    # the data maps of the location bundle's fog by day and by night (`data_map`), none without the game's fog
    fog_maps: Optional[Tuple[str, str]] = None
    # the scenery groups (location bundle chunks: groups, their overrides), the names of hashed ones, the groups the
    # viewer offers (those starting with one of `group_choices`) and the one it shows first
    group_chunks: Optional[Tuple[int, int]] = None
    group_names: Tuple[str, ...] = ()
    group_choices: Tuple[str, ...] = ()
    group_default: Optional[str] = None

    @property
    def slots(self) -> int:
        return len(self.slot_names)

    def is_road_mesh(self, name: str) -> bool:
        """A mesh of the roads' ground: a ground mesh (`floor_mesh_prefixes`) named with `road_mesh_marker`"""
        name = (name or '').upper()
        return (
            bool(self.road_mesh_marker) and name.startswith(self.floor_mesh_prefixes) and self.road_mesh_marker in name
        )

    def is_drivable_section(self, number: int) -> bool:
        """A drivable section (A..T, number % 100 in `drivable_numbers`): terrain, roads, its props scenery number - N"""
        low, high = self.drivable_numbers
        return low <= number % 100 < high and number // 100 <= 20

    def mesh_header(self, data, p: int, end: int) -> Optional[Tuple[int, int, tuple, tuple, float, float, str]]:
        """(mesh id, triangle count, box min, box max, volume, density, name) of the mesh header fields at `p` (16-aligned,
        after the filler) up to `end`; None when too short. NFSU (176 bytes): uint32 triangles at 0x14, 28 name bytes at
        0x94 (no volume, no density: 0); NFSU2 (192 bytes): uint32 triangles at 0x14, the volume of the box and the
        triangle density at 0x94 / 0x98, 28 name bytes at 0xA4; NFSMW: uint16 triangles, the volume and density at 0x98 /
        0x9C, the name from 0xA0"""
        if self.game == 'nfsu':
            if end - p < 0xB0:
                return None
            mesh_id, triangles = struct.unpack_from('<II', data, p + 0x10)
            volume, density = 0.0, 0.0
            name_bytes = bytes(data[p + 0x94 : p + 0xB0])
        elif self.game == 'nfsu2':
            if end - p < 0xC0:
                return None
            mesh_id, triangles = struct.unpack_from('<II', data, p + 0x10)
            volume, density = struct.unpack_from('<2f', data, p + 0x94)
            name_bytes = bytes(data[p + 0xA4 : p + 0xC0])
        else:
            if end - p < 0xA1:
                return None
            mesh_id, triangles = struct.unpack_from('<IH', data, p + 0x10)
            volume, density = struct.unpack_from('<2f', data, p + 0x98)
            name_bytes = bytes(data[p + 0xA0 : end])
        box_min = struct.unpack_from('<3f', data, p + 0x20)
        box_max = struct.unpack_from('<3f', data, p + 0x30)
        name = name_bytes.split(b'\0')[0].decode('latin-1')
        return mesh_id, triangles, box_min, box_max, volume, density, name


# the sky dome meshes the sceneries give no model (the games' sky code draws the sky): SKYDOME, SKYDOME_ENVMAP
_SKY_DOMES = frozenset({0xBE43EDBB, 0x72923C81})

# Speed1.exe: SKYDOME drawn by its own code in the main views (0x571870) where its instance stands (the locator matrix
# 0x5715d0, taken when the streamer loaded), with its own textures
NFSU_SKY = WorldSky(mesh_id=0xBE43EDBB)

# speed2.exe: SKYDOME drawn by the sky code in the main views (0x60f880: centred on the camera at scale 1, effect
# IDI_SKYMORPH_FX: 2 x the texel x the vertex colour, blending to the next time's texel by SkyMorphAlpha). Its own
# textures SKY_SUNRISE_A / _CAP are drawn as those of the sky code's time (`TRACKS/LOC4DYNTEX.BIN`): with the setting
# at 0x870d14 on the times of a cycle (0x60faa0: sunrise, night, sunset, night; a 20 s morph to the next), the first
# sunrise; off, night (0x60f880)
# speed2.exe LightFlare_Draw 0x490920: the layers of the flare type 9, the street lamps (every flare of the files): the
# layer table 0x7f3cc8[9] (0x7f3b90: size 30 -> 30 pixels, RGBA 110, 100, 75, 110, exponent 1, 4 m to the camera, the
# metres per pixel clamped to 0.001..0.1, texture 2 of 0x7f39cc: HEADLIGHTGLOW of GLOBALB); flags 2: not weighted by
# the facing (only flag 4 is); the sprite 2 x the size wide, the alpha 2 x t x A
NFSU2_WORLD_FLARE_LAYERS = {
    9: [
        {
            'texture': 'HEADLIGHTGLOW',
            'size': [30, 30],
            'color': [110, 100, 75, 110],
            'exponent': 1.0,
            'clamp': [0.001, 0.1],
            'offset': 4.0,
            'span': 2,
            'alpha': 2,
        }
    ],
}

NFSU2_SKY = WorldSky(
    mesh_id=0xBE43EDBB,
    follows_camera=True,
    replaced=('SKY_SUNRISE_A', 'SKY_SUNRISE_A_CAP'),
    times=(
        ('sunrise', ('SKY_SUNRISE_A', 'SKY_SUNRISE_A_CAP')),
        ('night', ('SKY_NIGHT_A', 'SKY_NIGHT_A_CAP')),
        ('sunset', ('SKY_SUNSET_A', 'SKY_SUNSET_A_CAP')),
    ),
    default='sunrise',
)

# Speed1.exe: the race bundle's sections table 0x34107, cull tree 0x34104 (int16 boxes), the drivable sections A1..T9
# (number % 100 in 1..9, 0x446db0) their boundaries and visible lists numbered as them, `NfsuSceneryInstance.exclude_flags`
# 0x200 no matrix, SKYDOME and SKYDOME_ENVMAP get no model (0x4457c0), slots 0..3 levels of detail, 4 the road
# reflection, 5 the mirror and environment map (0x445ec0)
NFSU_WORLD = WorldGame(
    game='nfsu',
    sections_chunk=0x00034107,
    tree_chunk=0x00034104,
    drivable_offset=0,
    drivable_numbers=(1, 10),
    flags_field='exclude_flags',
    no_matrix_flag=0x200,
    undrawn_mesh_ids=_SKY_DOMES,
    slot_names=('Full detail', 'Detail 1', 'Detail 2', 'Detail 3', 'Road reflection', 'Mirror'),
    drawn_slots=4,
    integer_boxes=True,
    # the terrain and roads of the props sections: TRS<sections>_TERRAIN..., TRS<sections>_ROAD...
    floor_mesh_prefixes=('TRS', 'TRN_'),
    road_mesh_marker='_ROAD',
    sky=NFSU_SKY,
)

# speed2.exe: cull tree 0x34104, g_SectionNumberOffset 20 (0x800dfc), `Nfsu2SceneryInstance.flags` 0x100 no matrix,
# SKYDOME and SKYDOME_ENVMAP get no model (drawn by the sky), slots full detail / lower detail / reflections
NFSU2_WORLD = WorldGame(
    game='nfsu2',
    sections_chunk=0x00034110,
    tree_chunk=0x00034104,
    drivable_offset=20,
    drivable_numbers=(20, 40),
    flags_field='flags',
    no_matrix_flag=0x100,
    undrawn_mesh_ids=_SKY_DOMES,
    slot_names=('Full detail', 'Lower detail', 'Reflections'),
    drawn_slots=2,
    # the roads' ground: TRN_CN_RoadA_CHOP_...
    road_mesh_marker='_ROAD',
    preculler_chunk=0x00034106,
    preculler_field='preculler_index',
    sky=NFSU2_SKY,
    flare_layers=NFSU2_WORLD_FLARE_LAYERS,
    group_chunks=(0x00034108, 0x00034107),
    group_choices=('FREE_ROAM',),
    group_default='FREE_ROAM',
    # speed2.exe 0x614300: the fog of the main views from the data maps at the camera, blended by the sky's night share
    fog_maps=('Normal Fog', 'Night Normal Fog'),
)

# speed.exe's sky (0x6d1cf0, 0x6db310, 0x6de210): with the sky effect's shader technique (every PC with shaders: the
# effect object's +0x40, IDI_SKYBOX_FX) SKYDOME_XENON, centred on the camera at scale 1 in the players' views; the
# effect (SkyShader_Start 0x6c60f0) adds SKY_NEXGEN_CAP_A / CLOUDS_B / CAP_B as SKY_TEXTURE_MISC_1..3. Without shaders
# SKYDOME with the SKY_MIDDAY_A_* layers (fixed function, not drawn here)
NFSMW_SKY = WorldSky(
    mesh_id=0xED85BA82,
    follows_camera=True,
    shader_textures=('SKY_NEXGEN_CAP_A', 'SKY_NEXGEN_CLOUDS_B', 'SKY_NEXGEN_CAP_B'),
)

# speed.exe's light flares of the drawn meshes' markers (Scenery_CullInstance 0x729120, the players' views): flare type
# = marker type + 14, its layer of table 0x8f2868 (0x2c bytes: sizes, RGBA, exponent, offset, metres per pixel min / max,
# texture index of 0x8f2434, 2: HEADLIGHTGLOW); flag 4 (weighted by the facing, the direction from the instance's
# position to the flare's in the ground plane) for marker types 3..5, else 2
NFSMW_MARKER_FLARE_LAYERS = {
    marker_type: [
        {
            'texture': 'HEADLIGHTGLOW',
            'size': size,
            'color': color,
            'exponent': 1.0,
            'clamp': clamp,
            'offset': offset,
            'span': 2,
            'alpha': 2,
            'facing': marker_type in (3, 4, 5),
        }
    ]
    for marker_type, size, color, offset, clamp in (
        (0, [10, 10], [110, 75, 0, 150], 2.7, [0.001, 0.1]),
        (1, [10, 10], [110, 0, 0, 150], 4.0, [0.001, 0.1]),
        (2, [10, 10], [0, 0, 120, 150], 4.0, [0.001, 0.1]),
        (3, [30, 30], [110, 75, 0, 150], 4.0, [0.001, 0.1]),
        (4, [30, 30], [110, 10, 0, 150], 4.0, [0.001, 0.1]),
        (5, [1, 10], [0, 100.5, 20, 70], 1.0, [0.07, 0.07]),
        (6, [1, 10], [105, 26.5, 0, 70], 1.0, [0.07, 0.07]),
    )
}

# speed.exe: cull tree 0x34105, g_SectionNumberOffset 40 (0x903164), `NfsmwSceneryInstance.exclude_flags` 0x200 no
# matrix, SKYDOME and SKY_SPECULAR get no model (0x7311f0), slots full detail / fallback / lower detail / reflections
NFSMW_WORLD = WorldGame(
    game='nfsmw',
    sections_chunk=0x00034110,
    tree_chunk=0x00034105,
    drivable_offset=40,
    drivable_numbers=(40, 80),
    flags_field='exclude_flags',
    no_matrix_flag=0x200,
    undrawn_mesh_ids=frozenset({0xBE43EDBB, 0x90F70174}),
    slot_names=('Full detail', 'Fallback', 'Lower detail', 'Reflections'),
    drawn_slots=3,
    preculler_chunk=0x00034107,
    preculler_field='preculler_info_index',
    sky=NFSMW_SKY,
    marker_flare_layers=NFSMW_MARKER_FLARE_LAYERS,
    # the groups 0x34109 (named by hash) of the overrides 0x34108: SMOKEABLE, the smackables (the game's smackable
    # objects stand at their instances until hit: in free roam too), SCENERY_GROUP_DOOR (0x64b460)
    group_chunks=(0x00034109, 0x00034108),
    group_names=('SMOKEABLE', 'SCENERY_GROUP_DOOR'),
    group_choices=('SMOKEABLE', 'SCENERY_GROUP_DOOR'),
    group_default='SMOKEABLE',
)

WORLD_GAMES = {x.game: x for x in (NFSU_WORLD, NFSU2_WORLD, NFSMW_WORLD)}


@dataclass
class WorldMeshEntry:
    """A mesh of the stream file: its place (top-level chunk of the geometry pack, chunk of the pack), name, header
    bounding box (local coordinates), triangle count, volume of the box and triangle density (the scenery's level of
    detail reads them)"""

    pack: int
    index: int
    name: str
    box_min: Tuple[float, float, float]
    box_max: Tuple[float, float, float]
    triangles: int
    density: float
    volume: float = 0.0

    @property
    def key(self) -> str:
        return f'{self.pack}_{self.index}'


@dataclass
class StreamIndex:
    """Chunk headers of a stream file: offset and id of every top-level chunk, the meshes by mesh id (every copy: NFSMW
    has 564 ids in two packs, NFSU2 1794)"""

    offsets: List[int]
    ids: List[int]
    meshes: Dict[int, List[WorldMeshEntry]] = field(default_factory=dict)

    def mesh(self, key: str) -> Optional[WorldMeshEntry]:
        pack, index = (int(x) for x in key.split('_'))
        return self._by_key().get((pack, index))

    def prop_names(self) -> Dict[str, str]:
        """The names of the meshes' props in an export by key (`prop_names` of serializers/misc/world_props.py)"""
        if not hasattr(self, '_prop_names'):
            from serializers.misc.world_props import prop_names

            self._prop_names = prop_names({e.key: e.name for e in self._by_key().values()})
            self._prop_entries = {
                name: self._by_key()[tuple(int(x) for x in key.split('_'))] for key, name in self._prop_names.items()
            }
        return self._prop_names

    def prop_entry(self, name: str) -> Optional[WorldMeshEntry]:
        """The mesh of a prop name (`prop_names`)"""
        self.prop_names()
        return self._prop_entries.get(name)

    def _by_key(self) -> Dict[Tuple[int, int], WorldMeshEntry]:
        if not hasattr(self, '_keys'):
            self._keys = {(e.pack, e.index): e for entries in self.meshes.values() for e in entries}
        return self._keys


_STREAM_INDEX_CACHE: Dict[Tuple[str, str], Tuple[tuple, StreamIndex]] = {}


def mapped_file(path: str):
    """The bytes of a file, mapped (a stream file is up to half a gigabyte); b'' for an empty one"""
    with open(path, 'rb') as f:
        return mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) if os.path.getsize(path) else b''


def stream_index(path: str, game: WorldGame) -> StreamIndex:
    """`StreamIndex` of a stream file, read from its chunk headers and mesh headers only; cached until the file changes"""
    stat = os.stat(path)
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _STREAM_INDEX_CACHE.get((path, game.game))
    if cached and cached[0] == key:
        return cached[1]
    data = mapped_file(path)
    index = StreamIndex([], [])
    for top, chunk in enumerate(iter_chunks(data, 0, len(data))):
        index.offsets.append(chunk.offset - 8)
        index.ids.append(chunk.id)
        if chunk.id != GEOMETRY_PACK_CHUNK:
            continue
        pack_end = min(chunk.end, len(data))
        for k, sub in enumerate(iter_chunks(data, chunk.offset, pack_end)):
            if sub.id != MESH_DESCRIPTOR_CHUNK:
                continue
            for header_chunk in iter_chunks(data, sub.offset, min(sub.end, pack_end)):
                if header_chunk.id != MESH_HEADER_CHUNK:
                    continue
                # the header's fields start 16-aligned from the beginning of the file (0x11 filler before)
                start = header_chunk.offset
                header = game.mesh_header(data, start + (-start % 0x10), min(header_chunk.end, pack_end))
                if header is not None:
                    mesh_id, triangles, box_min, box_max, volume, density, name = header
                    # an empty mesh has a volume of -inf (NFSU2): none
                    volume, density = (x if math.isfinite(x) else 0.0 for x in (volume, density))
                    index.meshes.setdefault(mesh_id, []).append(
                        WorldMeshEntry(top, k, name, box_min, box_max, triangles, density, volume)
                    )
                break
    if isinstance(data, mmap.mmap):
        data.close()
    _STREAM_INDEX_CACHE[(path, game.game)] = (key, index)
    return index


@dataclass
class WorldChunk:
    """A chunk of the world: a section of the streaming sections table holding sceneries (top-level chunks of the
    stream file, by the scenery number of their header), or a scenery the section holds for another number (named and
    numbered by it)"""

    section: int
    name: str
    number: int
    sceneries: Dict[int, int]


def location_chunk(location_data: dict, chunk_id: int) -> Tuple[Optional[int], Optional[dict]]:
    """(index, data) of the first chunk `chunk_id` of a location bundle, (None, None) without one. A chunk its block
    did not take stays raw (`UnknownChunk`, `matches_chunk`): its readers take the fields they want with `get`"""
    chunks = location_data.get('chunks', [])
    index = find_chunk_index(chunks, chunk_id)
    return (None, None) if index is None else (index, chunks[index]['data'])


# the data maps chunk of a location bundle (`BlackBoxDataMaps`)
DATA_MAPS_CHUNK = 0x8003B600


def data_map(location_data: dict, name: str) -> Optional[dict]:
    """The data map `name` of a location bundle (chunk 0x8003B600, `BlackBoxDataMap`): `bounds` [min x, min y, max x,
    max y], `nodes` (the quad tree's, 4 values each: a leaf's first is 0, its second the record; empty: the first record
    everywhere) and `records` (the fields of each, floats); None without it"""
    from library.lazy import load_all
    from serializers.geometries import bin_hash

    _, maps = location_chunk(location_data, DATA_MAPS_CHUNK)
    for entry in load_all(maps).get('maps', []) if maps else []:
        parts = entry['data'].get('sub_chunks', [])
        header = find_chunk(parts, 0x0003B602)
        if not header or header.get('name_hash') != bin_hash(name):
            continue
        offsets = (find_chunk(parts, 0x0003B604) or {}).get('offsets', [])
        raw = bytes((find_chunk(parts, 0x0003B605) or {}).get('records', b''))
        size = header['record_size']
        records = [
            [struct.unpack_from('<f', raw, i * size + offset)[0] for offset in offsets]
            for i in range(min(header['num_records'], len(raw) // size if size else 0))
        ]
        tree = find_chunk(parts, 0x0003B608) or find_chunk(parts, 0x0003B607)
        return {
            'bounds': [header['min_x'], header['min_y'], header['max_x'], header['max_y']],
            'nodes': [list(node) for node in tree['nodes']] if tree else [],
            'records': [[round(v, 4) for v in record] for record in records],
        }
    return None


def section_number(section: dict) -> int:
    """The number of a section of the streaming sections table: letter index (A = 1) x 100 + number (NFSU keeps flags
    in the upper bytes)"""
    return section['number'] & 0xFFFF


class BlackBoxWorld:
    """The world of a bundle with the streaming sections table (`location_data`) and its stream file (`stream_path`,
    read lazily: the same data the GUI edits) of a game (`game`). `chunks`: the sections holding sceneries, in the order
    of the table, a scenery a section holds for another number a chunk of its own"""

    def __init__(self, location_data: dict, stream_path: str, game: WorldGame):
        from library import require_file
        from resources.blackbox.maps.nfsu import nfsu_section_name

        self.game = game
        self.location = location_data
        self.sections_chunk, table = location_chunk(location_data, game.sections_chunk)
        self.sections: List[dict] = table.get('sections', []) if table else []
        self.stream_path = stream_path
        self.stream_id, _, self.stream = require_file(stream_path)
        self.index = stream_index(stream_path, game)
        self.section_of_chunk = self._sections_of_chunks()
        self.chunks: List[WorldChunk] = []
        # scenery top-level chunk -> chunk index, scenery number -> chunk index (a props scenery n is in its drivable
        # section n + N), and the number of each scenery chunk
        self.chunk_of_scenery: Dict[int, int] = {}
        self.chunk_of_number: Dict[int, int] = {}
        self.number_of_scenery: Dict[int, int] = {}
        chunk_of_key: Dict[Tuple[int, Optional[int]], int] = {}
        for top, chunk_id in enumerate(self.index.ids):
            if chunk_id != SCENERY_CHUNK or self.section_of_chunk[top] is None:
                continue
            section = self.section_of_chunk[top]
            own = section_number(self.sections[section])
            header = find_chunk(self.scenery(top)['sub_chunks'], SCENERY_HEADER_CHUNK)
            number = header['section_number'] if header else own
            # the section's own scenery or its props scenery: the section's chunk; another number's: one of its own
            foreign = number not in (own, own - game.drivable_offset)
            key = (section, number if foreign else None)
            if key not in chunk_of_key:
                chunk_of_key[key] = len(self.chunks)
                name = nfsu_section_name(number) if foreign else self.sections[section]['name']
                self.chunks.append(WorldChunk(section, name, number if foreign else own, {}))
            chunk = chunk_of_key[key]
            self.chunks[chunk].sceneries[number] = top
            self.chunk_of_scenery[top] = chunk
            self.chunk_of_number.setdefault(number, chunk)
            self.number_of_scenery[top] = number

    def _sections_of_chunks(self) -> List[Optional[int]]:
        """The section (index in the table) each top-level chunk of the stream file is in, None for none. A section
        spanning others (NFSU's and NFSU2's "--") holds none: the chunks are in the sections it spans; nor do NFSU's
        sections of the race's own stream file"""
        ranges = sorted(
            (s['offset'], s['offset'] + s['size'], i)
            for i, s in enumerate(self.sections)
            # NFSU's file 1: the stream file (2: the race's own STREAM<location>_<race>.BUN)
            if s['size'] and s['name'] != '--' and (self.game.game != 'nfsu' or s['unk1'] == 1)
        )
        starts = [r[0] for r in ranges]
        res = []
        for offset in self.index.offsets:
            k = bisect_right(starts, offset) - 1
            res.append(ranges[k][2] if k >= 0 and offset < ranges[k][1] else None)
        return res

    def is_drivable_section(self, number: int) -> bool:
        return self.game.is_drivable_section(number)

    def scenery(self, top: int) -> dict:
        """The data of the scenery chunk `top` of the stream file (parsed on first access)"""
        return self.stream['chunks'][top]['data']

    def scenery_number(self, top: int) -> Optional[int]:
        """The scenery number of the header of a scenery chunk"""
        return self.number_of_scenery.get(top)

    def scenery_parts(self, top: int) -> Tuple[List[dict], List[dict], Optional[int], Optional[int]]:
        """(definitions, instances, index of the instances sub-chunk, index of the cull tree sub-chunk) of a scenery"""
        sub_chunks = self.scenery(top)['sub_chunks']
        instances_index = find_chunk_index(sub_chunks, SCENERY_INSTANCES_CHUNK)
        infos = (find_chunk(sub_chunks, SCENERY_INFOS_CHUNK) or {}).get('infos', [])
        instances = [] if instances_index is None else sub_chunks[instances_index]['data'].get('instances', [])
        return infos, instances, instances_index, find_chunk_index(sub_chunks, self.game.tree_chunk)

    def instance_path(self, top: int, instance: int) -> str:
        """Path of an instance in the stream file's data"""
        _, _, instances_index, _ = self.scenery_parts(top)
        return f'chunks/{top}/data/sub_chunks/{instances_index}/data/instances/{instance}'

    def instance_id(self, top: int, instance: int) -> str:
        return join_id(self.stream_id, *self.instance_path(top, instance).split('/'))

    def instance_flags(self, instance: dict) -> int:
        return instance[self.game.flags_field]

    def instance_matrix(self, instance: dict) -> Tuple[List[List[float]], List[float]]:
        return instance_matrix(instance, self.game)

    def chunk_objects(self, chunk: int):
        """(scenery top-level chunk, instance index, instance, its definition) of every instance of the chunk"""
        for number, top in sorted(self.chunks[chunk].sceneries.items(), key=lambda x: x[1]):
            infos, instances, _, _ = self.scenery_parts(top)
            for i, instance in enumerate(instances):
                info = infos[instance['info_index']] if instance['info_index'] < len(infos) else None
                yield top, i, instance, info

    def mesh(self, mesh_id: int, chunk: Optional[int] = None) -> Optional[WorldMeshEntry]:
        """The copy of a mesh an object of the chunk draws: the one in its own section, else the first one"""
        entries = self.index.meshes.get(mesh_id)
        if not entries or mesh_id in self.game.undrawn_mesh_ids:
            return None
        if chunk is not None and len(entries) > 1:
            section = self.chunks[chunk].section
            own = [e for e in entries if self.section_of_chunk[e.pack] == section]
            if own:
                return self.current_mesh(own[0])
        return self.current_mesh(entries[0])

    def current_mesh(self, entry: WorldMeshEntry) -> WorldMeshEntry:
        """A mesh of the index (read from the file on the disk) with its header's box, volume and density as the stream
        file's tree has them while its descriptor is loaded there: an edit of the mesh ("Edit model") moves them with
        its vertices"""
        from library.lazy import is_loaded

        pack = self.stream['chunks'][entry.pack]['data']
        if not isinstance(pack, dict) or not is_loaded(pack) or entry.index >= len(pack.get('chunks', [])):
            return entry
        descriptor = pack['chunks'][entry.index]['data']
        if not isinstance(descriptor, dict) or not is_loaded(descriptor):
            return entry
        header = find_chunk(descriptor.get('sub_chunks', []), MESH_HEADER_CHUNK)
        if not header or 'bounding_box_min' not in header:
            return entry
        box_min = tuple(header['bounding_box_min']['vector'][axis] for axis in 'xyz')
        box_max = tuple(header['bounding_box_max']['vector'][axis] for axis in 'xyz')
        volume, density = entry.volume, entry.density
        if len(header.get('nfsu2_volume_density') or []) == 2:
            volume, density = header['nfsu2_volume_density']
        elif len(header.get('volume_density') or []) == 2:
            volume, density = header['volume_density']
        volume, density = (x if math.isfinite(x) else 0.0 for x in (volume, density))
        if (box_min, box_max, volume, density) == (entry.box_min, entry.box_max, entry.volume, entry.density):
            return entry
        return replace(entry, box_min=box_min, box_max=box_max, volume=volume, density=density)

    def sky(self) -> Optional[Tuple[WorldMeshEntry, List[List[float]], List[float]]]:
        """(mesh, matrix rows, position) of the game's sky dome (`WorldGame.sky`): the mesh in its instance's section
        and the first instance of a definition of it as slot 0, in the order of the stream file (Speed1.exe
        Scenery_FindInstanceByMeshHash); None without a sky or its mesh"""
        sky = self.game.sky
        entries = self.index.meshes.get(sky.mesh_id) if sky else None
        if not entries:
            return None
        for top in sorted(self.chunk_of_scenery):
            infos, instances, _, _ = self.scenery_parts(top)
            for instance in instances:
                info = infos[instance['info_index']] if instance['info_index'] < len(infos) else None
                if info and info['mesh_ids'][0] == sky.mesh_id:
                    section = self.chunks[self.chunk_of_scenery[top]].section
                    own = [e for e in entries if self.section_of_chunk[e.pack] == section]
                    rows, position = self.instance_matrix(instance)
                    return self.current_mesh((own or entries)[0]), rows, position
        return None

    def flares(self, chunk: int) -> List[dict]:
        """NFSU2's light flares of a chunk's section (chunks 0x80135100 of its range of the stream file,
        `Nfsu2LightFlareSection`), for the section's own chunk only: their records (`Nfsu2LightFlare`)"""
        if not self.game.flare_layers:
            return []
        c = self.chunks[chunk]
        if c.number != section_number(self.sections[c.section]):
            return []
        res = []
        for top, chunk_id in enumerate(self.index.ids):
            if chunk_id != 0x80135100 or self.section_of_chunk[top] != c.section:
                continue
            data = self.stream['chunks'][top]['data']
            for flares in find_chunks(data.get('sub_chunks', []) if isinstance(data, dict) else [], 0x00135102):
                res += flares.get('flares', [])
        return res

    def scenery_groups(self) -> Dict[str, List[str]]:
        """The scenery groups of the location bundle (`WorldGame.group_chunks`; NFSU2's 0x34108 `Nfsu2SceneryGroups`
        named, NFSMW's 0x34109 by name hash: those of `group_names`): name -> the ids (`top/instance`) of the instances
        of its overrides (NFSU2 0x34107, NFSMW 0x34108: scenery number, instance index), whose flag 0x10 the game clears
        when it enables the group (SceneryGroup_Enable, speed2.exe 0x5710a0; NFSU2's free roam FREE_ROAM, or
        FREE_ROAM_STAGE0 / _STAGE0A at the career's start, Race_EnableBarriers 0x578060; a race BARRIERS_<race> and
        PLAYER_BARRIERS_<race>; the smackables of SMOKEABLE, Smackables_CreateForSection 0x5b0c30); none in NFSU"""
        from serializers.geometries import bin_hash

        if not self.game.group_chunks:
            return {}
        _, groups = location_chunk(self.location, self.game.group_chunks[0])
        _, overrides = location_chunk(self.location, self.game.group_chunks[1])
        if not groups or not overrides:
            return {}
        names = {bin_hash(name): name for name in self.game.group_names}
        top_of_number: Dict[int, int] = {}
        for top in sorted(self.number_of_scenery):
            top_of_number.setdefault(self.number_of_scenery[top], top)
        records = overrides.get('overrides', [])
        res = {}
        for group in groups.get('groups', []):
            name = group['name'] if 'name' in group else names.get(group.get('name_hash'))
            if name is None:
                continue
            ids = []
            for k in group['overrides']:
                if k < len(records) and records[k]['section_number'] in top_of_number:
                    ids.append(f'{top_of_number[records[k]["section_number"]]}/{records[k]["instance_index"]}')
            res[name] = ids
        return res

    def object_meshes(self, info: Optional[dict], chunk: int) -> List[Optional[WorldMeshEntry]]:
        """The meshes of a definition's slots (None for none)"""
        if info is None:
            return [None] * self.game.slots
        return [self.mesh(mesh_id, chunk) if mesh_id else None for mesh_id in info['mesh_ids']]

    def missing_mesh_ids(self, info: Optional[dict]) -> List[int]:
        """The mesh ids of a definition's slots that name no mesh of the stream file. The games resolve a slot's mesh
        by its name hash among the loaded solids (NFSU Solid_Find 0x540680: the stream file's sections and the global
        bundles); these are in no file of the games (NFSMW 24 ids, 491 references of L2RA; NFSU2 38, 666 of L4RA; NFSU
        35, 442 of the city: not in `GLOBAL/InGameA.bun`, `InGameCommon.bun`, `INGAMEB.BUN` nor any other file), so the
        games draw nothing for them, nor does the viewer. The ids of meshes the games never draw are not listed"""
        if info is None:
            return []
        return [
            mesh_id
            for mesh_id in info['mesh_ids']
            if mesh_id and mesh_id not in self.game.undrawn_mesh_ids and not self.index.meshes.get(mesh_id)
        ]

    def pivot_mesh(self, info: Optional[dict], chunk: int) -> Optional[WorldMeshEntry]:
        """The mesh whose box centre is an object's pivot: of its first slot of the main views having one"""
        meshes = self.object_meshes(info, chunk)
        return next((m for m in meshes[: self.game.drawn_slots] if m is not None), None)

    def definition_name(self, info: Optional[dict], chunk: int) -> str:
        """The name of an object's definition: its own (NFSU2, NFSMW), else the name of its first mesh (NFSU's have
        none)"""
        if info is None:
            return ''
        if info.get('name'):
            return info['name']
        return next((m.name for m in self.object_meshes(info, chunk) if m is not None), '')

    def object_pivot(self, instance: dict, mesh: Optional[WorldMeshEntry]) -> List[float]:
        """Where an object's handle is: the centre of its pivot mesh's box placed by the instance (a mesh in world
        coordinates: the centre of its box), else its position"""
        rows, position = self.instance_matrix(instance)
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
        """The chunk's node: the centre of its section in the table (x, y; its instances' boxes without one: NFSU's
        table has none, a scenery of another number's chunk) at the median height of its instances' box centres (a
        props scenery may place a few objects kilometres away)"""
        box = self.chunk_box(chunk)
        c = self.chunks[chunk]
        section = self.sections[c.section]
        own = c.number in (section_number(section), section_number(section) - self.game.drivable_offset)
        centre = section.get('center') if own else None
        centre = centre or {'x': 0, 'y': 0}
        if box is None:
            return [centre['x'], centre['y'], 0.0]
        heights = sorted(
            (instance['bounding_box_min']['z'] + instance['bounding_box_max']['z']) / 2
            for top in self.chunks[chunk].sceneries.values()
            for instance in self.scenery_parts(top)[1]
        )
        z = heights[len(heights) // 2] if heights else (box[0][2] + box[1][2]) / 2
        if centre['x'] == 0 and centre['y'] == 0:
            return [(box[0][0] + box[1][0]) / 2, (box[0][1] + box[1][1]) / 2, z]
        return [centre['x'], centre['y'], z]

    def visible_sections(self) -> Tuple[Optional[int], Dict[int, dict], Dict[int, dict]]:
        """(index of the visible sections chunk, boundaries by section number, visible lists by section number) of the
        location bundle, the drivable ones lowered by the game's `drivable_offset` as stored (NFSU's lists of the races
        left out)"""
        index, visible = location_chunk(self.location, VISIBLE_SECTIONS_CHUNK)
        boundaries, lists = {}, {}
        for sub in (visible or {}).get('sub_chunks', []):
            for boundary in sub['data'].get('boundaries', []):
                boundaries.setdefault(boundary['section_number'], boundary)
            for visible_list in sub['data'].get('lists', []):
                if 'section_number' in visible_list:
                    lists.setdefault(visible_list['section_number'], visible_list)
        return index, boundaries, lists

    @staticmethod
    def boundary_points(boundary: dict) -> List[dict]:
        """The points of a boundary polygon (NFSU's records keep 16 places, the first `num_points` used)"""
        return boundary['points'][: boundary.get('num_points', len(boundary['points']))]

    def boundary_number(self, chunk: int) -> Optional[int]:
        """The number a chunk's boundary and visible list have: a drivable section's lowered by the drivable offset;
        another section's its own number (NFSU2's C41..C99, NFSMW's 81..99: boundaries around them, no visible list),
        None when that is a drivable section's (NFSU2's props section C1 (301), in C21 whose boundary is 301)"""
        number = self.chunks[chunk].number
        if self.is_drivable_section(number):
            return number - self.game.drivable_offset
        return None if self.is_drivable_section(number + self.game.drivable_offset) else number


_WORLD_CACHE: Dict[tuple, BlackBoxWorld] = {}


def blackbox_world(location_data: dict, stream_path: str, game: WorldGame) -> BlackBoxWorld:
    """The `BlackBoxWorld` of a location bundle's data and its stream file, made again only when either was read again
    (another data object) or the stream file changed on disk: its chunks and their sceneries do not change with the
    values edited"""
    from library import require_file

    _, _, stream = require_file(stream_path)
    key = (id(location_data), stream_path, id(stream), id(stream_index(stream_path, game)), game.game)
    world = _WORLD_CACHE.get(key)
    if world is None or world.stream is not stream or world.location is not location_data:
        _WORLD_CACHE.clear()
        world = _WORLD_CACHE[key] = BlackBoxWorld(location_data, stream_path, game)
    return world


def instance_matrix(instance: dict, game: WorldGame) -> Tuple[List[List[float]], List[float]]:
    """Rows of the rotation and scale matrix and the position of an instance: world = v.x row0 + v.y row1 + v.z row2 +
    position (a mesh in world coordinates, the game's `no_matrix_flag`: identity and 0)"""
    if instance[game.flags_field] & game.no_matrix_flag:
        return [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], [0.0, 0.0, 0.0]
    m = instance['rotation']
    return [m[0:3], m[3:6], m[6:9]], [instance['position'][k] for k in 'xyz']
