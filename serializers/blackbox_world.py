"""The export of an NFS Underground, NFS Underground 2 or NFS Most Wanted world (`NfsuTrackBundle`: an NFSU race bundle
TRACKS/TRACKBnnnn.lzc, `Nfsu2LocationBundle`: TRACKS/L4RA.BUN, `NfsmwLocationBundle`: TRACKS/L2RA.BUN, and their stream
files) in the way the game streams it (`serializers/misc/blackbox_world.py`): the geometry once, in the stream file's
export (`BlackBoxStreamSerializer`: a file per section of the objects it places, a prop per mesh, textures by name hash
shared by every prop), the location's JSON files naming its folder (`BlackBoxWorldSerializer`). The GUI's world editor
writes both into one folder: the sections around the camera (`serialize_chunks`) and the props their objects draw at
the level of detail chosen (`serialize_preview_asset` "meshes"). nfs-web draws the same files with
`BlackBoxWorldMapEntity` (nfs-three-lib). The bundles of models: `NfsuModelBundleSerializer`."""

import json
import os
import threading
import time
import traceback
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from library.linked_files import LinkedFile, BLACKBOX_BUNDLES
from library.utils.file_utils import find_file_case_insensitive, find_files_case_insensitive
from library.utils import path_join
from library.utils.id import id_to_path, path_to_name
from resources.blackbox.chunks import find_chunks
from serializers.base import DIRECTORY_UI, MODEL_UI, BaseFileSerializer
from serializers.maps import NFSU2_LOCATION_ROADS, NFSU_TRACK_STREAM, BlackBoxRoad
from serializers.misc.world_props import PROPS_FOLDER, TEXTURES_FOLDER
from serializers.misc.blackbox_world import (
    NFSMW_WORLD,
    NFSU2_WORLD,
    NFSU_WORLD,
    VISIBLE_SECTIONS_CHUNK,
    BlackBoxWorld,
    WorldGame,
    blackbox_world,
    location_chunk,
)

# NFSU's sections a race loads besides the visible lists (`NfsuRaceLoadedSections`)
RACE_LOADED_SECTIONS_CHUNK = 0x00034154

# the format of the files; bump when it changes
BLACKBOX_WORLD_FORMAT_VERSION = 8
# the folder of the sections' files of a world export
SECTIONS_FOLDER = 'sections'

# what the export's files were written from (`BlackBoxWorldSerializer._export_state`)
STATE_FILE = 'world_state.json'
# the files written once per state of the files they are read from
ONCE_FILES = ('world_objects.json', 'world_roads.json', 'world_ground.json')


def _file_state(path: Optional[str]) -> Optional[list]:
    """A file's path and state on disk (modification time, size), None for none"""
    if not path or not os.path.isfile(path):
        return None
    return list(_file_key(os.path.normcase(os.path.abspath(path))))


def _game_dir(id: str) -> str:
    return os.path.dirname(os.path.dirname(id_to_path(id)))


def _global_textures(id: str) -> Optional[str]:
    return next(
        iter(
            find_files_case_insensitive(
                [
                    path_join(_game_dir(id), 'GLOBAL', 'GLOBALB.BUN'),
                    path_join(_game_dir(id), 'GLOBAL', 'GLOBALB.LZC'),
                ]
            )
        ),
        None,
    )


def _nfsu2_location_textures(id: str) -> Optional[str]:
    """TRACKS/LOC<n>DYNTEX.BIN of a location bundle TRACKS/L<n>R<x>.BUN"""
    import re

    match = re.match(r'L(\d+)R', os.path.basename(id_to_path(id)), re.IGNORECASE)
    if not match:
        return None
    return find_file_case_insensitive(path_join(os.path.dirname(id_to_path(id)), f'LOC{match.group(1)}DYNTEX.BIN'))


def _nfsu_race(id: str) -> Optional[str]:
    """The race number of an NFSU race bundle TRACKS/TRACKB<race>.lzc"""
    import re

    match = re.match(r'TRACKB(\d+)\.', os.path.basename(id_to_path(id)), re.IGNORECASE)
    return match.group(1) if match else None


def _nfsu_race_stream(id: str) -> Optional[str]:
    """TRACKS/STREAM<location>_<race>.BUN of an NFSU race bundle: its section Y0 (the drag and drift races' textures;
    the city races' are empty), None when missing or empty"""
    stream_path, race = NFSU_TRACK_STREAM.path(id), _nfsu_race(id)
    if not stream_path or not race:
        return None
    found = find_file_case_insensitive(f'{os.path.splitext(stream_path)[0]}_{race}.BUN')
    return found if found and os.path.getsize(found) else None


def _nfsu_race_textures(id: str) -> Optional[str]:
    """TRACKS/TEX<race>TRACK.BIN of an NFSU race bundle"""
    race = _nfsu_race(id)
    return (
        find_file_case_insensitive(path_join(os.path.dirname(id_to_path(id)), f'TEX{race}TRACK.BIN')) if race else None
    )


NFSU_WORLD_TEXTURE_PACKS = [
    LinkedFile(
        'nfsu_world_ingame_textures',
        'In-game textures',
        '`GLOBAL/INGAMEB.BUN`: textures the world shares with the race props',
        lambda id: find_file_case_insensitive(path_join(_game_dir(id), 'GLOBAL', 'INGAMEB.BUN')),
        formats=BLACKBOX_BUNDLES,
    ),
    LinkedFile(
        'nfsu_world_global_textures',
        'Global textures',
        '`GLOBAL/GLOBALB.LZC` (or `.BUN`): textures every race loads',
        _global_textures,
        formats=BLACKBOX_BUNDLES,
    ),
    LinkedFile(
        'nfsu_world_race_stream',
        'Race stream file',
        "`TRACKS/STREAM<location>_<race>.BUN`: section Y0 of the race's own stream file, its textures (drag and drift "
        'races; the city races keep none)',
        _nfsu_race_stream,
        applies=lambda id: _nfsu_race_stream(id) is not None,
        formats=BLACKBOX_BUNDLES,
    ),
    LinkedFile(
        'nfsu_world_race_textures',
        'Race textures',
        "`TRACKS/TEX<race>TRACK.BIN`: the race's own textures (signs, banners, the map)",
        _nfsu_race_textures,
        formats=BLACKBOX_BUNDLES,
    ),
]

NFSU2_WORLD_TEXTURE_PACKS = [
    LinkedFile(
        'nfsu2_world_ingame_textures',
        'In-game textures',
        '`GLOBAL/InGameCommon.bun`: textures the world shares with the race props',
        lambda id: find_file_case_insensitive(path_join(_game_dir(id), 'GLOBAL', 'InGameCommon.bun')),
        formats=BLACKBOX_BUNDLES,
    ),
    LinkedFile(
        'nfsu2_world_global_textures',
        'Global textures',
        '`GLOBAL/GLOBALB.BUN`: textures every race loads',
        _global_textures,
        formats=BLACKBOX_BUNDLES,
    ),
    LinkedFile(
        'nfsu2_world_location_textures',
        'Location textures',
        '`TRACKS/LOC<n>DYNTEX.BIN` of the location `TRACKS/L<n>R<x>.BUN`: its dynamic textures (signs, the race map)',
        _nfsu2_location_textures,
        formats=BLACKBOX_BUNDLES,
    ),
]

NFSMW_WORLD_TEXTURE_PACKS = [
    LinkedFile(
        'nfsmw_world_ingame_textures',
        'In-game textures',
        '`GLOBAL/InGameA.bun`: textures the world shares with the race props',
        lambda id: find_file_case_insensitive(path_join(_game_dir(id), 'GLOBAL', 'InGameA.bun')),
        formats=BLACKBOX_BUNDLES,
    ),
    LinkedFile(
        'nfsmw_world_global_textures',
        'Global textures',
        '`GLOBAL/GLOBALB.BUN` (or `.LZC`): textures every race loads',
        _global_textures,
        formats=BLACKBOX_BUNDLES,
    ),
]

# one export at a time: the GUI asks for sections and meshes from several threads at once (pywebview runs each call in
# a thread of its own), which would parse and unload the same lazily read packs and write the same files together
_EXPORT_LOCK = threading.RLock()


# Windows refuses to replace a file open without FILE_SHARE_DELETE (the GUI's server sending it): tried again meanwhile
_REPLACE_ATTEMPTS = 20
_REPLACE_WAIT = 0.05


def _write_atomically(file_path: str, write) -> str:
    """`write(temporary path)`, then the file moved to `file_path` at once: the GUI never reads a file half written"""
    temporary = f'{file_path}.{os.getpid()}.{threading.get_ident()}.tmp'
    try:
        write(temporary)
        for attempt in range(_REPLACE_ATTEMPTS):
            try:
                os.replace(temporary, file_path)
                break
            except PermissionError:
                if attempt == _REPLACE_ATTEMPTS - 1:
                    raise
                time.sleep(_REPLACE_WAIT)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
    return file_path


def write_json_atomically(file_path: str, value) -> str:
    """`value` as compact JSON, written at once (`_write_atomically`)"""

    def write(temporary: str):
        with open(temporary, 'w') as f:
            json.dump(value, f, separators=(',', ':'))

    return _write_atomically(file_path, write)


def part_triangles(triangles, vertices: int):
    """A part's triangles (m, 3) without those of a vertex past `vertices`"""
    import numpy as np

    indices = np.asarray(triangles, dtype=np.int64).reshape(-1, 3)
    return indices[(indices < vertices).all(axis=1)]


def write_nfsu_mesh_prop(
    path: str,
    name: str,
    info: dict,
    mesh,
    textures: dict,
    animations: dict,
    texture_file: Callable[[Optional[int]], Optional[str]],
    world_game: Optional[WorldGame] = None,
) -> List[str]:
    """ "props/<name>/" of an NFSU / NFSU2 / NFSMW mesh (`write_prop`; None: an empty one): its vertices in its own
    coordinates, its normals when it has them, its colours as stored (the alpha weighs the baked shadows), a part per
    texture and shading; "model.json" `info` (`name`...), `mesh_id`, `game`, `road` (`WorldGame.is_road_mesh` of
    `world_game`), `parts` (`object` "p<part>", `texture`: the exported name `texture_file` gives, and the part's
    shading, `nfsu_part_shading`), NFSMW's `flags` (0x80 the wind sway of trees) and `markers` (type and position: the
    scenery's light flares), the sky's second texture coordinates (`uv1`: the sky effect's SKY_TEXTURE_MISC_1 / _3)"""
    import numpy as np
    from library.utils.colors import rgba_channels
    from serializers.geometries import nfsu_part_shading
    from serializers.misc.world_props import write_prop

    info = {**info, 'mesh_id': mesh.mesh_id if mesh else None}
    if mesh is not None:
        info['game'] = mesh.game
    if world_game is not None and world_game.is_road_mesh(info.get('name')):
        info['road'] = True
    if mesh is None:
        return write_prop(path, name, info, np.zeros((0, 3)), np.zeros((0, 2)), [])
    if getattr(mesh, 'header_flags', 0):
        info['flags'] = mesh.header_flags
    if getattr(mesh, 'markers', None):
        info['markers'] = [[t, *(round(v, 4) for v in p)] for t, p in mesh.markers]
    count = len(mesh.vertices)
    parts = []
    for part, (texture_id, triangles) in enumerate(mesh.parts):
        kept = part_triangles(triangles, count)
        if not len(kept):
            continue
        parts.append(
            {
                'object': f'p{part}',
                'triangles': kept,
                'texture': texture_file(texture_id),
                **nfsu_part_shading(mesh, part, textures, animations, texture_file),
            }
        )
    return write_prop(
        path,
        name,
        info,
        mesh.vertices,
        mesh.uvs,
        parts,
        normals=mesh.normals if mesh.normals and len(mesh.normals) == count else None,
        colors=rgba_channels(mesh.colors) if mesh.colors is not None and len(mesh.colors) == count else None,
        uv1=mesh.uvs1 if getattr(mesh, 'uvs1', None) and len(mesh.uvs1) == count else None,
    )


def section_files(names: List[str]) -> List[str]:
    """The files of the sections of a world export by their names: "sections/<name>.json" (`prop_folder_name` of it;
    "<name>_<k>" for each of several sections of one name)"""
    from serializers.misc.world_props import prop_folder_name, unique_names

    folders = unique_names({str(k): prop_folder_name(name) for k, name in enumerate(names)}, lambda n, k: f'{n}_{k}')
    return [f'{SECTIONS_FOLDER}/{folders[str(k)]}.json' for k in range(len(names))]


def _stream_location_path(id: str) -> Optional[str]:
    """The location bundle whose world a stream file holds: NFSU2's / NFSMW's `<location>.BUN` of
    `STREAM<location>.BUN`; NFSU's first race bundle `TRACKB<race>.lzc` of the folder streaming from it (every race of a
    stream file lists the same sections)"""
    import re
    from library.loader import require_resource_as
    from resources.blackbox.maps.nfsu import NfsuTrackBundle

    path = id_to_path(id)
    folder, name = os.path.dirname(path), os.path.basename(path)
    match = re.fullmatch(r'STREAM(.+)', name, re.IGNORECASE)
    location = find_file_case_insensitive(path_join(folder, match.group(1))) if match else None
    if location:
        return location
    races = sorted(find_files_case_insensitive([path_join(folder, 'TRACKB*.lzc')]))
    # the races parsed once per state of the files (a race bundle is decompressed whole)
    key = (_file_state(path), *(_file_state(race) for race in races))
    if _STREAM_RACES.get(path, (None,))[0] == key:
        return _STREAM_RACES[path][1]
    found_race = None
    for race in races:
        try:
            found = require_resource_as(path_to_name(race), NfsuTrackBundle)
        except Exception:
            traceback.print_exc()
            continue
        stream = NFSU_TRACK_STREAM.path(found[0]) if found else None
        if stream and os.path.normcase(os.path.abspath(stream)) == os.path.normcase(os.path.abspath(path)):
            found_race = race
            break
    _STREAM_RACES[path] = (key, found_race)
    return found_race


# NFSU's race of a stream file (`_stream_location_path`) by the stream file's path: the state of the files, the race
_STREAM_RACES: Dict[str, Tuple[tuple, Optional[str]]] = {}


BLACKBOX_STREAM_LOCATION = LinkedFile(
    'blackbox_stream_location',
    'Location',
    "The location bundle of a stream file: NFSU2's / NFSMW's `<location>.BUN` of `STREAM<location>.BUN`, NFSU's first "
    'race bundle `TRACKB<race>.lzc` streaming from it: its streaming sections table cuts the stream file into sections',
    _stream_location_path,
    formats=('NfsuTrackBundle', 'NfsuJdlzCompressedBlock', 'Nfsu2LocationBundle', 'NfsmwLocationBundle'),
)


# texture infos read from the packs (name hash -> (texture info, Direct3D format)), by (kind, file): its state on disk
# and the values; a texture whose PNG is written is drawn again without parsing its pack; the animated textures of a
# stream file. One entry per file: a save drops the values of its file's state before
_TEXTURE_CACHE: Dict[Tuple[str, str], Tuple[tuple, Any]] = {}


def _file_key(path: str) -> tuple:
    stat = os.stat(path)
    return path, stat.st_mtime_ns, stat.st_size


def _file_cached(kind: str, path: str, make):
    """The cached value `kind` of the file `path` as it is on disk now, `make()` when it changed since"""
    stamp = _file_key(path)
    entry = _TEXTURE_CACHE.get((kind, path))
    if entry is None or entry[0] != stamp:
        entry = _TEXTURE_CACHE[(kind, path)] = (stamp, make())
    return entry[1]


class _SectionJsons:
    """The section JSON of a chunk, made on first access"""

    def __init__(self, serializer: 'BlackBoxWorldSerializer', world: BlackBoxWorld):
        self.serializer, self.world, self.made = serializer, world, {}

    def __getitem__(self, k: int) -> dict:
        if k not in self.made:
            self.made[k] = self.serializer._section_json(self.world, k)
        return self.made[k]


class BlackBoxWorldSerializer(BaseFileSerializer):
    """An NFSU / NFSU2 / NFSMW world (`NfsuTrackBundle`, `Nfsu2LocationBundle`, `NfsmwLocationBundle`) of the game
    `world_game`, world axes (Z up). The location bundle's export (`serialize`) is its JSON files; the world's geometry is
    the stream file's export (`BlackBoxStreamSerializer`, `write_geometry`), "world_layout.json" `geometry` names its
    folder. The GUI's world editor writes both into one folder (`serialize_chunks`, `serialize_preview_asset`: the
    sections and props asked for). The location's files:
    - "world_layout.json" (`format_version`, `game` "nfsu" / "nfsu2" / "nfsmw"; `geometry`: the folder of the
      geometry's files, relative ("" the same folder); `textures`: the textures in this folder's "textures/" (the light
      flares', an NFSU race's own: `_race_textures`), the others in the geometry's; `chunks`: per chunk of the world its
      section `name`, `number`, `file` (its section's file in the geometry's folder), `section` (index in the streaming
      sections table), `holder` (the name of the section holding a scenery of another number, NFSU's X99; else null),
      `position` (the map graph node: `BlackBoxWorld.chunk_position`), `drivable`, `objects` (count), `visible` (a
      drivable section's visible list: the chunks of its sceneries), `boundary` (points x, y of its boundary, null for
      none); `always`: the chunks drawn wherever the camera is, `always_chunks`: the Z sections, NFSU's Z0 and the race's
      loaded ones; `sky`, `groups`, `flare_layers`, `marker_flare_layers`, `fog`; the GUI's `files_version`: the state of
      the files written once, another one when they were written again);
    - "world_roads.json" (`roads`: `points` [x, y, z], `closed`: `world_roads`);
    - a world with a race route of its own (an NFSU race bundle's): "world_route.json" (`world_route`: `closed`,
      `length`, `points` [x, y, z] the route points, `spline` [x, y, z] the game's spline through them every
      `ROUTE_SPLINE_SPACING` m, `markers` (`name`, `index`, `position`, `heading` in radians: the start grids and timing
      lines), `off_ground` (the points off the race's ground)) and "world_ground.json" (`world_ground`: `edges` [x0, y0,
      z0, x1, y1, z1], the edges of the race's ground).
    The geometry's files (`write_geometry`):
    - "world.json": `format_version`, `game`, `sections`: per chunk `name`, `number`, `file`, `position`, `objects`;
      `textures`: the textures of its "textures/" (a prop naming another one: an NFSU race's own, in the race's
      export);
    - "sections/<name>.json" per chunk (`section_files`; `format_version`, `name`, `number`, `position`; `props`: prop
      name -> `key` (its geometry pack's chunk and its chunk in the pack), `name`, `triangles`, `density`, `volume` of
      every mesh its objects draw; `objects`, the dummies: `id` (scenery chunk / instance, the spatial edit handle),
      `name` (its definition's, NFSU's its first mesh's), `props` (the props of its definition's slots, null for none),
      `matrix` (the rows of its rotation and scale matrix, 9 values: world = v.x row0 + v.y row1 + v.z row2 +
      position), `position` (relative to the section's `position`), `center` (the stored position, relative: the level
      of detail's centre), `box` (its bounding box, min x y z then max, relative: the view test), `radius` (its
      definition's), `flags`, NFSU's `pixels` (its definition's least size in pixels of each slot); NFSU2's `flares`);
    - "props/<name>/geometry.obj" + "material.mtl" + "model.json" per mesh (`write_prop`, names `prop_names`): its
      vertices in its own coordinates with their normals and colours, a part an object "p<part>"; "model.json" `name`,
      `key`, `mesh_id`, `triangles`, `density`, `game`, `road` (a road mesh: the ground of the roads), `parts`
      (`object`, `texture` and its shading, `nfsu_part_shading`), the vertex alpha, NFSMW's `flags` and `markers`;
    - "textures/<name hash:08x>.png": the textures of the stream file's packs, then of the game's `texture_packs` (not
      an NFSU race's own ones: a part drawing one names it all the same, its MTL material without an image).
    The GUI's files besides: "world_objects.json" (`chunks`: per chunk [id, name] of its objects) and "world_state.json"
    (what the files were written from, `_export_state`); "world_objects.json", "world_roads.json" and
    "world_ground.json" written once per state of the files they are read from (no edit of the world changes them)"""

    ui = DIRECTORY_UI

    # props written at once by a whole export
    MESH_BATCH = 256

    def __init__(self):
        super().__init__(is_dir=True)

    world_game: WorldGame = None
    # the texture packs read after the stream file's
    texture_packs: List[LinkedFile] = []
    # those of them a race bundle has of its own (NFSU's): the race's export writes their textures, the stream file's
    # export reads none of them
    race_texture_packs: List[LinkedFile] = []

    def asset_sources(self, data, block, id: str) -> List[str]:
        """The texture packs the world's textures may be found in (the opened bundle's, then those `_textures` reads:
        the stream file's, the game's `texture_packs`') and the stream file's geometry packs, its meshes"""
        from library.utils.id import join_id
        from serializers.blackbox_textures import blackbox_texture_packs
        from serializers.misc.blackbox_world import GEOMETRY_PACK_CHUNK

        paths = [id_to_path(id), NFSU_TRACK_STREAM.path(id), *(linked.path(id) for linked in self.texture_packs)]
        packs = [pack for p in dict.fromkeys(x for x in paths if x) for pack in blackbox_texture_packs(path_to_name(p))]
        world = self._world(data, id)
        return packs + [
            join_id(world.stream_id, f'chunks/{top}/data')
            for top, chunk_id in enumerate(world.index.ids)
            if chunk_id == GEOMETRY_PACK_CHUNK
        ]

    def _world(self, data: dict, id: str) -> BlackBoxWorld:
        stream_path = NFSU_TRACK_STREAM.path(id)
        if not stream_path:
            raise FileNotFoundError('Cannot find the stream file STREAM<location>.BUN next to the location bundle')
        return blackbox_world(data, stream_path, self.world_game)

    def texture_pack_paths(self, id: str, race: bool = True) -> List[str]:
        """The files of the texture packs read after the stream file's for the world of the bundle `id`; without
        `race`, a race bundle's own ones left out"""
        return [
            path
            for linked in self.texture_packs
            if race or linked not in self.race_texture_packs
            for path in [linked.path(id)]
            if path
        ]

    def world_roads(self, data: dict, world: BlackBoxWorld, id: str) -> List[BlackBoxRoad]:
        """The roads of the world, heights included"""
        return []

    def world_route(self, data: dict, world: BlackBoxWorld, id: str) -> Optional[dict]:
        """ "world_route.json" of a world with a race route of its own (an NFSU race bundle's), None for none"""
        return None

    def world_ground(self, data: dict, world: BlackBoxWorld, id: str) -> Optional[List[List[float]]]:
        """The edges of the ground of a world's race ([x0, y0, z0, x1, y1, z1]: where its cars drive), None for none"""
        return None

    def always_chunks(self, world: BlackBoxWorld, id: str) -> List[int]:
        """The chunks drawn wherever the camera is: the Z sections"""
        return [k for k, c in enumerate(world.chunks) if c.number // 100 == 26]

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        """The location's files (the class docstring), "world_layout.json" naming the stream file's export folder next
        to this one ("../STREAM<location>.BUN/": the converter writes a file's export to a folder of its name)"""
        with _EXPORT_LOCK:
            super().serialize(data, path, id, block, **kwargs)
            world = self._world(data, id)
            return self._location_files(data, world, path, id, f'../{os.path.basename(world.stream_path)}/', None)

    def serialize_chunks(self, data: dict, path: str, id=None, block=None, chunks: List[int] = ()) -> Dict:
        """The GUI world editor's export (serializers/common/chunk_export.py), the geometry in the same folder: the
        section files of the requested chunks when out of date (a chunk's fingerprint: its section JSON); `files`: the
        location's files ("world_layout.json" and "world_route.json" written on every call, "world_objects.json",
        "world_roads.json" and "world_ground.json" once). The props are asked for apart (`serialize_preview_asset`)"""
        with _EXPORT_LOCK:
            return self._serialize_chunks(data, path, id, chunks)

    def _serialize_chunks(self, data: dict, path: str, id, chunks: List[int]) -> Dict:
        from serializers.common.chunk_export import LazyFingerprints, export_chunks, fingerprint

        world = self._world(data, id)
        state = self._export_state(path, id)
        sections = _SectionJsons(self, world)
        files_of = section_files([chunk.name for chunk in world.chunks])
        fingerprints = LazyFingerprints(
            len(world.chunks), lambda k: fingerprint(BLACKBOX_WORLD_FORMAT_VERSION, sections[k])
        )

        def write_chunks(indices: List[int]) -> Dict[int, List[str]]:
            return {k: [self._write_json(path, files_of[k], sections[k])] for k in indices}

        # the sections asked for only: their files written again when they changed, the others left as they are
        states = export_chunks(path, fingerprints, chunks, write_chunks, prune=False)
        return {
            'chunk_count': len(world.chunks),
            'chunks': {k: {**chunk, 'position': sections[k]['position']} for k, chunk in states.items()},
            'files': self._location_files(data, world, path, id, '', state),
        }

    def serialize_preview_asset(self, data: dict, path: str, id: str, block, asset: str, options: dict) -> List[str]:
        """The GUI world editor's asset "meshes": the files of the props `options['keys']` (`_write_props`)"""
        if asset != 'meshes':
            raise ValueError(f'No preview asset {asset}')
        with _EXPORT_LOCK:
            world = self._world(data, id)
            state = self._export_state(path, id)
            names = [str(x) for x in options.get('keys') or []]
            return self._write_props(world, path, names, self.texture_pack_paths(id), state)

    def _export_state(self, path: str, id: str) -> dict:
        """What the files in `path` were written from (`STATE_FILE`): `assets` the format and the stream file and
        texture packs read (their paths and states on disk: the files picked in the GUI's linked files panel), of
        "props/" and "textures/"; `once` that, the opened file and the linked files it is made of (the roads) and the
        history's edits of them (`ChangeExecutor.file_structure_revision`: a Data view edit, an import, an undo), of
        each of `ONCE_FILES`, `files` all of them (`files_version` of the layout: the GUI fetches them again); `edited`
        the props written from a geometry pack loaded in the stream file's tree (an edit, written again from the file
        once the pack is not loaded: the edit discarded). The files of another state are deleted first"""
        import shutil
        from serializers.common.chunk_export import fingerprint

        state_path = path_join(path, STATE_FILE)
        try:
            with open(state_path) as f:
                old = json.load(f)
        except OSError, ValueError:
            old = {}
        assets_linked = [NFSU_TRACK_STREAM, *self.texture_packs]
        assets = fingerprint(BLACKBOX_WORLD_FORMAT_VERSION, *(_file_state(x.path(id)) for x in assets_linked))
        others = [x for x in self.linked_files if x not in assets_linked]
        # and the edits of the history (a Data view edit of an instance's model, an undo) of the files each is made of:
        # the objects' names and models, the roads and the ground come from the trees in memory
        from library.changes_service import ChangeExecutor
        from library.utils.id import split_id

        def made_of(*paths: Optional[str]) -> list:
            return [
                [_file_state(x), ChangeExecutor.file_structure_revision(path_to_name(x))] if x else None for x in paths
            ]

        opened, stream = id_to_path(split_id(id)[0]), NFSU_TRACK_STREAM.path(id)
        once = {
            # the location bundle's (or race bundle's) instances, the stream file's definitions and meshes
            'world_objects.json': fingerprint(assets, *made_of(opened, stream)),
            # the bundle's or the roads file's roads on the stream file's terrain
            'world_roads.json': fingerprint(assets, *made_of(opened, stream, *(x.path(id) for x in others))),
            # an NFSU race bundle's ground
            'world_ground.json': fingerprint(assets, *made_of(opened)),
        }
        files = fingerprint(*once.values())
        state = {'assets': assets, 'files': files, 'once': once, 'edited': old.get('edited', [])}
        if old.get('assets') != assets:
            for folder in (PROPS_FOLDER, TEXTURES_FOLDER):
                shutil.rmtree(path_join(path, folder), ignore_errors=True)
            state['edited'] = []
        for name in ONCE_FILES:
            if (old.get('once') or {}).get(name) != once[name] and os.path.isfile(path_join(path, name)):
                os.remove(path_join(path, name))
        if state != old:
            self._write_json(path, STATE_FILE, state)
        return state

    # the location's files

    @staticmethod
    def _write_json(path: str, name: str, value) -> str:
        file_path = path_join(path, name)
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        return write_json_atomically(file_path, value)

    def _location_files(
        self, data: dict, world: BlackBoxWorld, path: str, id: str, geometry: str, state: Optional[dict]
    ) -> List[str]:
        """The location's files (the layout with the geometry's folder `geometry`, the roads, an NFSU race's route and
        ground) and the textures of its folder; with the GUI's `state` (the geometry in the same folder) the objects'
        names too, and the files of `ONCE_FILES` written only when missing (`_export_state` deletes them when out of
        date)"""
        textures = self._write_flare_textures(world, path, id)
        if state is None:
            textures += self._race_textures(world, path, id)
        layout = {
            **self._layout_json(world, id, geometry),
            'textures': sorted({os.path.splitext(os.path.basename(x))[0] for x in textures}),
        }
        if state is not None:
            layout['files_version'] = state['files']
        files = [self._write_json(path, 'world_layout.json', layout), *textures]

        def once(name: str, make) -> Optional[str]:
            file_path = path_join(path, name)
            if state is None or not os.path.isfile(file_path):
                value = make()
                if value is None:
                    return None
                self._write_json(path, name, {'format_version': BLACKBOX_WORLD_FORMAT_VERSION, **value})
            return file_path

        if state is not None:
            files.append(
                once(
                    'world_objects.json',
                    lambda: {
                        'chunks': [
                            [
                                [f'{top}/{i}', world.definition_name(info, k)]
                                for top, i, _, info in world.chunk_objects(k)
                            ]
                            for k in range(len(world.chunks))
                        ]
                    },
                )
            )
        files.append(
            once(
                'world_roads.json',
                lambda: {
                    'roads': [
                        {'closed': road.closed, 'points': [[round(float(c), 2) for c in p] for p in road.points]}
                        for road in self.world_roads(data, world, id)
                    ]
                },
            )
        )
        route = self.world_route(data, world, id)
        if route is not None:
            files.append(
                self._write_json(path, 'world_route.json', {'format_version': BLACKBOX_WORLD_FORMAT_VERSION, **route})
            )
            files.append(
                once(
                    'world_ground.json',
                    lambda: {
                        'edges': [[round(float(c), 2) for c in e] for e in self.world_ground(data, world, id) or []]
                    },
                )
            )
        return [x for x in files if x]

    def _layout_json(self, world: BlackBoxWorld, id: str, geometry: str) -> dict:
        _, boundaries, lists = world.visible_sections()
        offset = world.game.drivable_offset
        files_of = section_files([chunk.name for chunk in world.chunks])
        chunks = []
        for k, chunk in enumerate(world.chunks):
            number = world.boundary_number(k)
            drivable = world.is_drivable_section(chunk.number)
            visible_list = lists.get(number) if drivable else None
            visible = []
            if visible_list:
                for n in visible_list['sections'][: visible_list['num_sections']]:
                    j = world.chunk_of_number.get(n)
                    if j is None and n + offset in world.chunk_of_number:
                        # a props scenery is in its drivable section
                        j = world.chunk_of_number[n + offset]
                    if j is not None and j != k and j not in visible:
                        visible.append(j)
            boundary = boundaries.get(number)
            holder = world.sections[chunk.section]['name']
            chunks.append(
                {
                    'name': chunk.name,
                    'number': chunk.number,
                    'file': files_of[k],
                    'section': chunk.section,
                    'holder': holder if holder != chunk.name else None,
                    'position': [round(x, 3) for x in world.chunk_position(k)],
                    'drivable': drivable,
                    'objects': sum(len(world.scenery_parts(top)[1]) for top in chunk.sceneries.values()),
                    'visible': visible,
                    'boundary': [[p['x'], p['y']] for p in world.boundary_points(boundary)] if boundary else None,
                }
            )
        return {
            'format_version': BLACKBOX_WORLD_FORMAT_VERSION,
            'game': world.game.game,
            'geometry': geometry,
            'chunks': chunks,
            'always': self.always_chunks(world, id),
            'sky': self._sky_json(world),
            # the scenery groups: the instances each shows (`BlackBoxWorld.scenery_groups`), the names offered (the
            # groups starting with one of them) and the one shown first
            'groups': world.scenery_groups(),
            'group_choices': list(world.game.group_choices),
            'group_default': world.game.group_default,
            # NFSU2's light flares: the layers of each type, their textures' exported names
            'flare_layers': self._flare_layers_json(world.game.flare_layers),
            # NFSMW's light flares of the drawn meshes' markers: the layers of each marker type
            'marker_flare_layers': self._flare_layers_json(world.game.marker_flare_layers),
            # NFSU2's fog: the data maps of the fog by day and by night (`data_map`)
            'fog': self._fog_json(world),
        }

    @staticmethod
    def _fog_json(world: BlackBoxWorld) -> Optional[dict]:
        """The fog's data maps (`WorldGame.fog_maps`) as `day` and `night` (`data_map`), None without them"""
        from serializers.misc.blackbox_world import data_map

        if not world.game.fog_maps:
            return None
        day, night = (data_map(world.location, name) for name in world.game.fog_maps)
        return {'day': day, 'night': night} if day and night else None

    @staticmethod
    def _flare_layers_json(layers: Optional[Dict[int, List[dict]]]) -> Optional[dict]:
        from serializers.geometries import bin_hash

        if not layers:
            return None
        return {
            str(kind): [{**layer, 'texture': f'{bin_hash(layer["texture"]):08x}'} for layer in kind_layers]
            for kind, kind_layers in layers.items()
        }

    @staticmethod
    def _sky_json(world: BlackBoxWorld) -> Optional[dict]:
        """The game's sky dome (`WorldGame.sky`): `mesh` (its prop), `matrix` (rows) and `position` of its instance, or
        None for a dome centred on the camera; `replaced`: the exported names of the dome's textures the sky code draws
        as those of the time of day `times` (time -> exported names, in the same order), `default` the game's first;
        None without a sky"""
        from serializers.geometries import bin_hash

        sky, found = world.game.sky, world.sky()
        if sky is None or found is None:
            return None
        mesh, rows, position = found
        name = lambda texture: f'{bin_hash(texture):08x}'
        return {
            'mesh': world.index.prop_names()[mesh.key],
            'matrix': None if sky.follows_camera else [v for row in rows for v in row],
            'position': None if sky.follows_camera else [round(v, 4) for v in position],
            'replaced': [name(x) for x in sky.replaced],
            'times': {time: [name(x) for x in names] for time, names in sky.times},
            'default': sky.default,
            'shader_textures': [name(x) for x in sky.shader_textures],
        }

    def _write_flare_textures(self, world: BlackBoxWorld, path: str, id: str) -> List[str]:
        """The textures of the light flares' layers (NFSU2's HEADLIGHTGLOW of GLOBALB), written once"""
        from serializers.geometries import bin_hash

        hashes = {
            bin_hash(layer['texture'])
            for table in (world.game.flare_layers, world.game.marker_flare_layers)
            for layers in (table or {}).values()
            for layer in layers
        }
        todo = {h for h in hashes if not os.path.isfile(path_join(path, TEXTURES_FOLDER, f'{h:08x}.png'))}
        textures = self._textures(world, path, [], self.texture_pack_paths(id), todo) if todo else {}
        files = []
        for texture_id in sorted(hashes):
            name = self._texture_png(path, texture_id, textures) if texture_id in todo else f'{texture_id:08x}'
            if name:
                files.append(path_join(path, TEXTURES_FOLDER, f'{name}.png'))
        return files

    def _race_textures(self, world: BlackBoxWorld, path: str, id: str) -> List[str]:
        """The textures of an NFSU race bundle's own packs (`race_texture_packs`: its stream file's Y0, its
        TEX<race>TRACK.BIN) that neither the stream file's packs nor the game's other packs hold, which the stream
        file's export leaves out; written to this folder"""
        from serializers.geometries import nfsu_bundle_texture_index, nfsu_bundle_textures

        race_paths = [p for linked in self.race_texture_packs for p in [linked.path(id)] if p]
        if not race_paths:
            return []
        held = set(nfsu_bundle_texture_index(world.stream_path))
        for other in self.texture_pack_paths(id, race=False):
            held |= set(nfsu_bundle_texture_index(other))
        files = []
        for race_path in race_paths:
            wanted = set(nfsu_bundle_texture_index(race_path)) - held
            for texture_id, texture in sorted(nfsu_bundle_textures(path_to_name(race_path), wanted).items()):
                name = self._texture_png(path, texture_id, {texture_id: texture})
                if name:
                    files.append(path_join(path, TEXTURES_FOLDER, f'{name}.png'))
            held |= wanted
        return files

    # the geometry's files

    def write_geometry(self, world: BlackBoxWorld, path: str, packs: List[str], placed: bool = False) -> List[str]:
        """The geometry's files of a whole world (the class docstring): "world.json", every section's file, every prop
        their objects draw and the sky dome's (no object draws it: the sky code does, `undrawn_mesh_ids`; the layout's
        `sky` names it), the textures they draw, of the stream file's packs and `packs`; with `placed` "map.obj" of
        every object's prop in place (`write_placed_props_obj`)"""
        from serializers.misc.world_props import write_placed_props_obj, write_world_json

        files_of = section_files([chunk.name for chunk in world.chunks])
        files, names, jsons = [], set(), []
        for k in range(len(world.chunks)):
            section = self._section_json(world, k)
            jsons.append(section)
            files.append(self._write_json(path, files_of[k], section))
            names |= {name for o in section['objects'] for name in o['props'] if name}
        sky = world.sky()
        if sky:
            names.add(world.index.prop_names()[sky[0].key])
        names = sorted(names)
        # a batch of props at a time: their packs parsed and dropped again
        for start in range(0, len(names), self.MESH_BATCH):
            files += self._write_props(world, path, names[start : start + self.MESH_BATCH], packs, None)
        files.append(write_world_json(path, BLACKBOX_WORLD_FORMAT_VERSION, world.game.game, jsons, files_of))
        if placed:
            files += write_placed_props_obj(path, jsons)
        return files

    def _section_json(self, world: BlackBoxWorld, k: int) -> dict:
        chunk = world.chunks[k]
        pivot = world.chunk_position(k)
        names = world.index.prop_names()
        props = {}
        objects = []
        for top, i, instance, info in world.chunk_objects(k):
            slots = world.object_meshes(info, k)
            for mesh in slots:
                if mesh is not None and names[mesh.key] not in props:
                    props[names[mesh.key]] = {
                        'key': mesh.key,
                        'name': mesh.name,
                        'triangles': mesh.triangles,
                        'density': mesh.density,
                        'volume': mesh.volume,
                    }
            rows, position = world.instance_matrix(instance)
            stored = [instance['position'][axis] for axis in 'xyz']
            objects.append(
                {
                    'id': f'{top}/{i}',
                    'name': world.definition_name(info, k),
                    'props': [names[mesh.key] if mesh else None for mesh in slots],
                    'matrix': [v for row in rows for v in row],
                    'position': [round(position[a] - pivot[a], 4) for a in range(3)],
                    'center': [round(stored[a] - pivot[a], 4) for a in range(3)],
                    # the view test's box (View_TestBBox), relative
                    'box': [
                        round(instance[corner][axis] - pivot[a], 3)
                        for corner in ('bounding_box_min', 'bounding_box_max')
                        for a, axis in enumerate('xyz')
                    ],
                    'radius': info['radius'] if info else 0.0,
                    'flags': world.instance_flags(instance),
                    # NFSU: the least size in pixels of each slot
                    **({'pixels': info['min_pixel_sizes']} if info and 'min_pixel_sizes' in info else {}),
                }
            )
        # NFSU2's light flares of the section: position relative to the pivot, type, flags, direction
        flares = [
            [round(f['position'][a] - pivot[k], 3) for k, a in enumerate('xyz')]
            + [f['type'], f['flags']]
            + [round(f['direction'][a], 4) for a in 'xyz']
            for f in world.flares(k)
        ]
        return {
            'format_version': BLACKBOX_WORLD_FORMAT_VERSION,
            'name': chunk.name,
            'number': chunk.number,
            'position': [round(x, 4) for x in pivot],
            'props': props,
            'objects': objects,
            **({'flares': flares} if flares else {}),
        }

    # props

    def _write_props(
        self, world: BlackBoxWorld, path: str, names: List[str], packs: List[str], state: Optional[dict]
    ) -> List[str]:
        """The files of the props `names` (`_write_prop`): all of them without the GUI's `state`, else when missing,
        when their data is loaded (it may have been edited) and when they were written from loaded data (`state`'s
        `edited`: the edit may have been discarded); the meshes parsed one by one, their packs unloaded again when they
        were not loaded before"""
        from library.lazy import is_loaded
        from serializers.misc.world_props import PROPS_FOLDER, prop_written

        edited = set(state['edited']) if state else set()
        files, todo, loaded_names = [], [], set()
        for name in dict.fromkeys(names):
            entry = world.index.prop_entry(name)
            if entry is None:
                continue
            pack = world.stream['chunks'][entry.pack]['data']
            if is_loaded(pack) and is_loaded(pack['chunks'][entry.index]['data']):
                loaded_names.add(name)
            if state is None or name in loaded_names or name in edited or not prop_written(path, name):
                todo.append((name, entry))
            else:
                folder = path_join(path, PROPS_FOLDER, name)
                files += [path_join(folder, x) for x in ('geometry.obj', 'material.mtl', 'model.json')]
        if not todo:
            return files
        # the stream file's export (no GUI state) names the textures of an NFSU race's own packs, which it reads none of
        written_files, written = self._write_parsed_props(world, path, todo, packs, state is None)
        files += written_files
        if state is not None:
            state['edited'] = sorted((edited - written) | (written & loaded_names))
            if set(state['edited']) != edited:
                self._write_json(path, STATE_FILE, state)
        return files

    def _write_parsed_props(
        self, world: BlackBoxWorld, path: str, todo: list, packs: List[str], name_missing: bool
    ) -> Tuple[List[str], set]:
        """The files of the props of `todo` ([name, index entry]) and of the textures they draw, and the names written
        (`name_missing`: `_write_prop`'s); the packs parsed for them unloaded again unless an edit was made meanwhile
        (another GUI call's: it may be in them)"""
        from library.lazy import edit_count, is_loaded, unload_unedited
        from serializers.geometries import nfsu_geometry_meshes

        files, written = [], set()
        parsed = []
        unload = []
        edits = edit_count()
        for name, entry in todo:
            pack = world.stream['chunks'][entry.pack]['data']
            if not is_loaded(pack):
                unload.append(pack)
            try:
                descriptor = pack['chunks'][entry.index]['data']
                meshes = nfsu_geometry_meshes({'chunks': [{'data': descriptor}]})
            except Exception:
                traceback.print_exc()
                continue
            if meshes:
                parsed.append((name, entry, meshes[0]))
            else:
                # an empty mesh (no vertices: an inverted header box, 0 triangles): drawn as nothing
                files += self._write_prop(path, name, entry, None, {}, {}, name_missing)
                written.add(name)
        sky_textures = self._sky_textures(world, [entry.key for _, entry, _ in parsed])
        textures = self._textures(world, path, parsed, packs, sky_textures)
        animations = self._animations(world)
        for name, entry, mesh in parsed:
            files += self._write_prop(path, name, entry, mesh, textures, animations, name_missing)
            written.add(name)
        for texture_id in sorted(sky_textures):
            texture_name = self._texture_png(path, texture_id, textures)
            if texture_name:
                files.append(path_join(path, TEXTURES_FOLDER, f'{texture_name}.png'))
        unload_unedited(unload, edits)
        return files, written

    def _write_prop(
        self, path: str, name: str, entry, mesh, textures: dict, animations: dict, name_missing: bool = False
    ) -> List[str]:
        """ "props/<name>/" of a mesh of the world (`write_nfsu_mesh_prop`; None: an empty one), "model.json" with its
        `key`, `triangles` and `density` as the stream file's index has them. `name_missing`: a texture no pack read
        holds named all the same ("<name hash:08x>": an NFSU race's own, which its export writes)"""
        info = {
            'name': mesh.name if mesh else entry.name,
            'key': entry.key,
            'triangles': entry.triangles,
            'density': entry.density,
            'game': self.world_game.game,
        }

        def texture_file(texture_id: Optional[int]) -> Optional[str]:
            written = self._texture_png(path, texture_id, textures)
            return written or (f'{texture_id:08x}' if name_missing and texture_id is not None else None)

        return write_nfsu_mesh_prop(path, name, info, mesh, textures, animations, texture_file, self.world_game)

    # textures

    @staticmethod
    def _texture_png(path: str, texture_id: Optional[int], textures: dict) -> Optional[str]:
        """The exported name of a texture ("textures/<name hash:08x>.png", written if it was not), None when no pack
        holds it"""
        from serializers.bitmaps import nfsu_texture_to_image

        if texture_id is None or texture_id not in textures:
            return None
        name = f'{texture_id:08x}'
        file_path = path_join(path, TEXTURES_FOLDER, f'{name}.png')
        if not os.path.isfile(file_path):
            os.makedirs(path_join(path, TEXTURES_FOLDER), exist_ok=True)
            try:
                image = nfsu_texture_to_image(*textures[texture_id], indexed=True)
                _write_atomically(file_path, lambda temporary: image.save(temporary, format='PNG'))
            except Exception:
                traceback.print_exc()
                return None
        return name

    @staticmethod
    def _sky_textures(world: BlackBoxWorld, keys: List[str]) -> set:
        """The name hashes of the textures of the sky's times when the sky dome's mesh is among `keys` (written with
        it: the sky code draws them in place of the dome's own)"""
        from serializers.geometries import bin_hash

        sky = world.game.sky
        found = world.sky() if sky and (sky.times or sky.shader_textures) else None
        if not found or found[0].key not in keys:
            return set()
        return {bin_hash(name) for _, names in sky.times for name in names} | {
            bin_hash(name) for name in sky.shader_textures
        }

    def _textures(
        self, world: BlackBoxWorld, path: str, parsed: list, packs: List[str], extra: Iterable[int] = ()
    ) -> Dict[int, tuple]:
        """The textures the meshes of `parsed` draw (their parts', their materials' maps, the frames of their
        animations) and the `extra` ones: name hash -> (texture info, Direct3D format, data), from the stream file's
        packs (the packs holding them parsed and unloaded again unless an edit was made meanwhile), then the files
        `packs`"""
        from library.lazy import edit_count, is_loaded, unload_unedited
        from serializers.bitmaps import nfsu_texture_pack_textures
        from serializers.geometries import nfsmw_material_maps, nfsu_bundle_texture_index, nfsu_bundle_textures

        wanted = set(extra)
        animations = self._animations(world)
        for _, _, mesh in parsed:
            for part, (texture_id, _) in enumerate(mesh.parts):
                if texture_id is not None:
                    wanted.add(texture_id)
                    wanted |= set(animations.get(texture_id, (0, []))[1])
                wanted |= set(nfsmw_material_maps(mesh, part).values())
        found: Dict[int, tuple] = {}
        written = lambda texture_id: os.path.isfile(path_join(path, TEXTURES_FOLDER, f'{texture_id:08x}.png'))

        def take_cached(cache: dict):
            # the info alone (no pixel data) of a texture whose PNG is written
            for texture_id in wanted - set(found):
                if texture_id in cache and written(texture_id):
                    found[texture_id] = (*cache[texture_id], None)

        cache = _file_cached('textures', world.stream_path, dict)
        take_cached(cache)
        missing = wanted - set(found)
        index = nfsu_bundle_texture_index(world.stream_path) if missing else {}
        by_pack: Dict[int, set] = {}
        for texture_id in missing:
            if texture_id in index:
                by_pack.setdefault(index[texture_id], set()).add(texture_id)
        for top, hashes in sorted(by_pack.items()):
            pack = world.stream['chunks'][top]['data']
            was_loaded = is_loaded(pack)
            edits = edit_count()
            try:
                for info, d3d_format, data in nfsu_texture_pack_textures(pack, name_hashes=hashes):
                    if info['name_hash'] in hashes:
                        found[info['name_hash']] = (info, d3d_format, data)
                        cache[info['name_hash']] = (info, d3d_format)
            except Exception:
                traceback.print_exc()
            if not was_loaded:
                unload_unedited([pack], edits)
        for linked_path in packs:
            missing = wanted - set(found)
            if not missing:
                break
            linked_cache = _file_cached('textures', linked_path, dict)
            take_cached(linked_cache)
            missing = wanted - set(found)
            if not missing:
                continue
            for texture_id, (info, d3d_format, data) in nfsu_bundle_textures(
                path_to_name(linked_path), missing
            ).items():
                found.setdefault(texture_id, (info, d3d_format, data))
                linked_cache[texture_id] = (info, d3d_format)
        return found

    @staticmethod
    def _animations(world: BlackBoxWorld) -> Dict[int, tuple]:
        """The animated textures of the stream file (`nfsu_bundle_animations`), read once per file state"""
        from serializers.geometries import nfsu_bundle_animations

        return _file_cached('animations', world.stream_path, lambda: nfsu_bundle_animations(world.stream_id))


class BlackBoxStreamSerializer(BaseFileSerializer):
    """A stream file of an NFSU / NFSU2 / NFSMW world (`NfsuStreamBundle`: TRACKS/STREAM<location>.BUN): the world's
    geometry (`BlackBoxWorldSerializer.write_geometry`: "world.json", "sections/", "props/", "textures/"), cut into
    sections by the streaming sections table of its location bundle (`BLACKBOX_STREAM_LOCATION`), whose export
    ("world_layout.json") places them; the textures of its packs and the game's (`texture_packs`, not an NFSU race's
    own ones: the race's export has them); with `maps__add_props_to_obj` "map.obj" of every object's prop in place"""

    ui = MODEL_UI
    linked_files = [BLACKBOX_STREAM_LOCATION]

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        from library.loader import require_resource_as
        from resources.blackbox.maps.nfsu import NfsuTrackBundle
        from serializers import get_serializer

        super().serialize(data, path, id, block, **kwargs)
        location_path = BLACKBOX_STREAM_LOCATION.path(id)
        found = require_resource_as(path_to_name(location_path), NfsuTrackBundle) if location_path else None
        if not found:
            raise FileNotFoundError('Cannot find the location bundle of the stream file (its streaming sections table)')
        location_id, location_block, location_data = found
        serializer = get_serializer(location_block, location_data)
        with _EXPORT_LOCK:
            # this stream file, cut by the location's table (the location may read another one, picked in the GUI)
            world = blackbox_world(location_data, id_to_path(id), serializer.world_game)
            return serializer.write_geometry(
                world,
                path,
                serializer.texture_pack_paths(location_id, race=False),
                self.settings.maps__add_props_to_obj,
            )


class NfsuWorldSerializer(BlackBoxWorldSerializer):
    """NFS Underground's world of a race bundle (`NfsuTrackBundle`, TRACKS/TRACKB<race>.lzc: the city's races list every
    section of TRACKS/STREAML1RA.BUN): `BlackBoxWorldSerializer`; the roads of "world_roads.json" are the race's (its
    roads chunk 0x34121, with heights), "world_route.json" its race route (`nfsu_route_json`), "world_ground.json" the
    edges of its ground (`ground_outline`); the race's own texture packs (its stream file's Y0, TEX<race>TRACK.BIN)
    are its export's, not the shared stream file's"""

    world_game = NFSU_WORLD
    texture_packs = NFSU_WORLD_TEXTURE_PACKS
    race_texture_packs = NFSU_WORLD_TEXTURE_PACKS[2:]
    linked_files = [NFSU_TRACK_STREAM, *NFSU_WORLD_TEXTURE_PACKS]

    def always_chunks(self, world: BlackBoxWorld, id: str) -> List[int]:
        """The Z sections the race loads: Z0 and those of the race's list of loaded sections (`NfsuRaceLoadedSections`:
        the city races' Z1..Z17, a race's barriers and start markers each); Speed1.exe's Scenery_GetDrawnSections
        (0x446400) draws every loaded Z section"""
        _, visible = location_chunk(world.location, VISIBLE_SECTIONS_CHUNK)
        loaded = {2600}
        for race_lists in find_chunks((visible or {}).get('sub_chunks', []), RACE_LOADED_SECTIONS_CHUNK):
            for race_list in race_lists.get('lists', []):
                loaded.update(race_list['sections'][: race_list['num_sections']])
        return [k for k, c in enumerate(world.chunks) if c.number // 100 == 26 and c.number in loaded]

    def world_roads(self, data: dict, world: BlackBoxWorld, id: str) -> List[BlackBoxRoad]:
        from serializers.maps import nfsu_track_paths
        from serializers.misc.blackbox_world_floor import world_floor_heights

        return world_floor_heights(world, nfsu_track_paths(data)[1])

    def world_route(self, data: dict, world: BlackBoxWorld, id: str) -> Optional[dict]:
        from resources.blackbox.maps.nfsu_race import nfsu_route_json

        return nfsu_route_json(data)

    def world_ground(self, data: dict, world: BlackBoxWorld, id: str) -> Optional[List[List[float]]]:
        from resources.blackbox.maps.nfsu_race import ground_outline

        return [[*a, *b] for a, b in ground_outline(data)]


class Nfsu2WorldSerializer(BlackBoxWorldSerializer):
    """NFS Underground 2's world (`Nfsu2LocationBundle`, TRACKS/L4RA.BUN...): `BlackBoxWorldSerializer`; the roads of
    "world_roads.json" are every road of the location's ROUTES<location>/RoutesAll.bin (`nfsu2_roads`), on the ground
    of its terrain meshes (`world_floor_heights`)"""

    world_game = NFSU2_WORLD
    texture_packs = NFSU2_WORLD_TEXTURE_PACKS
    linked_files = [NFSU_TRACK_STREAM, *NFSU2_WORLD_TEXTURE_PACKS, NFSU2_LOCATION_ROADS]

    def world_roads(self, data: dict, world: BlackBoxWorld, id: str) -> List[BlackBoxRoad]:
        from serializers.maps import nfsu2_roads
        from serializers.misc.blackbox_world_floor import world_floor_heights

        routes_path = NFSU2_LOCATION_ROADS.path(id)
        roads = nfsu2_roads(routes_path) if routes_path else []
        return world_floor_heights(world, roads)


class NfsmwWorldSerializer(BlackBoxWorldSerializer):
    """NFS Most Wanted's world (`NfsmwLocationBundle`, TRACKS/L2RA.BUN): `BlackBoxWorldSerializer`; the roads of
    "world_roads.json" are the road network's (`nfsmw_track_paths`)"""

    world_game = NFSMW_WORLD
    texture_packs = NFSMW_WORLD_TEXTURE_PACKS
    linked_files = [NFSU_TRACK_STREAM, *NFSMW_WORLD_TEXTURE_PACKS]

    def world_roads(self, data: dict, world: BlackBoxWorld, id: str) -> List[BlackBoxRoad]:
        from serializers.maps import nfsmw_track_paths

        return nfsmw_track_paths(data) or []


def _bundle_path(id: str) -> str:
    """The file of a bundle's resource"""
    from library.utils.id import is_file_id, split_id

    return id_to_path(id if is_file_id(id) else split_id(id)[0])


def _model_bundle_pack_find(index: int):
    """The find of `NFSU_PROP_TEXTURE_PACKS[index]` (the game's pack of that kind) for a bundle of models in a folder of
    the game (GLOBAL/INGAMEB.BUN) or one more down (FRONTEND/PLATFORMS/*.BIN): of the nearest folder above it with
    GLOBAL"""

    def find(id: str) -> Optional[str]:
        from library.utils.file_utils import find_folder_case_insensitive
        from serializers.geometries import NFSU_PROP_TEXTURE_PACKS

        path = _bundle_path(id)
        game = os.path.dirname(os.path.dirname(path))
        for candidate in (game, os.path.dirname(game)):
            if find_folder_case_insensitive(path_join(candidate, 'GLOBAL')):
                game = candidate
                break
        # as a file of its GLOBAL folder: the packs' finds take the game's folder two up
        return NFSU_PROP_TEXTURE_PACKS[index].find(path_to_name(path_join(game, 'GLOBAL', os.path.basename(path))))

    return find


def _model_bundle_pack_applies(index: int):
    """Whether a bundle of models reads the game's pack `index`: not when that is the bundle itself (INGAMEB.BUN's
    in-game pack, GLOBALB's global one; the same file whatever letter case it was opened with)"""

    def applies(id: str) -> bool:
        found = _model_bundle_pack_find(index)(id)
        own = _bundle_path(id)
        return not (found and os.path.isfile(found) and os.path.isfile(own) and os.path.samefile(found, own))

    return applies


NFSU_MODEL_BUNDLE_TEXTURE_PACKS = [
    LinkedFile(
        'nfsu_model_bundle_ingame_textures',
        'In-game textures',
        '`GLOBAL/INGAMEB.BUN` (NFSU2: `GLOBAL/InGameCommon.bun`, NFSMW: `GLOBAL/InGameA.bun`): the props of the races and '
        'the textures of the world they share',
        _model_bundle_pack_find(0),
        applies=_model_bundle_pack_applies(0),
        formats=BLACKBOX_BUNDLES,
    ),
    LinkedFile(
        'nfsu_model_bundle_global_textures',
        'Global textures',
        '`GLOBAL/GLOBALB.LZC` (or `.BUN`): textures every race loads',
        _model_bundle_pack_find(1),
        applies=_model_bundle_pack_applies(1),
        formats=BLACKBOX_BUNDLES,
    ),
]


class NfsuModelBundleSerializer(BaseFileSerializer):
    """A chunk bundle of models of NFSU / NFSU2 / NFSMW (`NfsuModelBundle`: GLOBAL/INGAMEB.BUN, GLOBAL/InGameCommon.bun,
    GLOBAL/InGameA.bun, GLOBAL/GLOBALB, FRONTEND/PLATFORMS/*.BIN, their *.lzc): every mesh of its geometry packs as a
    prop ("props/<name>/", `write_nfsu_mesh_prop`; names `prop_names`, "model.json" `key` "<pack chunk>_<mesh chunk>"),
    the textures they draw as "textures/<name hash:08x>.png": the bundle's own texture packs, then the files of
    `NFSU_MODEL_BUNDLE_TEXTURE_PACKS`; GLOBALB's car types and NFSU's paints (chunks 0x34600 / 0x34601) as
    `car_types.json` / `car_skins.json` (`write_nfsu_car_spec_json`). Only the geometry packs, texture packs, animated
    textures and car spec chunks are parsed (the chunks' blocks tell them), and unloaded again unless an edit was made
    meanwhile"""

    ui = MODEL_UI
    linked_files = NFSU_MODEL_BUNDLE_TEXTURE_PACKS

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        from library.lazy import edit_count, is_loaded, unload_unedited
        from resources.blackbox.bitmaps.nfsu import NfsuTexturePack
        from resources.blackbox.bitmaps.texture_anims import TextureAnimPack
        from resources.blackbox.geometries.nfsu import NfsuGeometryPack
        from resources.blackbox.maps.nfsu import NfsuChunkBundle
        from serializers.bitmaps import nfsu_texture_pack_textures, texture_anim_pack_frames
        from serializers.geometries import find_nfsu_car_textures, nfsmw_material_maps, nfsu_geometry_meshes
        from serializers.misc.world_props import prop_names
        from serializers.nfsu_car_specs import write_nfsu_car_spec_json

        super().serialize(data, path, id, block, **kwargs)
        # the blocks the bundle's chunks are read with (a geometry pack's data has no `chunk_id`: its header has it)
        chunk_blocks = NfsuChunkBundle().field_blocks_map['chunks'].child.possible_blocks
        meshes = {}
        packs, animations, unload = [], {}, []
        edits = edit_count()
        for top, chunk in enumerate(data.get('chunks', [])):
            chunk_block = chunk_blocks[chunk['choice_index']]
            if not isinstance(chunk_block, (NfsuGeometryPack, NfsuTexturePack, TextureAnimPack)):
                continue
            chunk_data = chunk['data']
            if not is_loaded(chunk_data):
                unload.append(chunk_data)
            if isinstance(chunk_block, NfsuGeometryPack):
                for index, sub in enumerate(chunk_data.get('chunks', [])):
                    try:
                        found = nfsu_geometry_meshes({'chunks': [sub]})
                    except Exception:
                        traceback.print_exc()
                        continue
                    if found:
                        meshes[f'{top}_{index}'] = found[0]
            elif isinstance(chunk_block, NfsuTexturePack):
                packs.append(chunk_data)
            else:
                for texture_hash, animation in texture_anim_pack_frames(chunk_data).items():
                    animations.setdefault(texture_hash, animation)
        wanted = set()
        for mesh in meshes.values():
            for part, (texture_id, _) in enumerate(mesh.parts):
                if texture_id is not None:
                    wanted.add(texture_id)
                    wanted |= set(animations.get(texture_id, (0, []))[1])
                wanted |= set(nfsmw_material_maps(mesh, part).values())
        textures = {}
        for pack in packs:
            for info, d3d_format, texture_data in nfsu_texture_pack_textures(pack, name_hashes=wanted):
                textures.setdefault(info['name_hash'], (info, d3d_format, texture_data))
        if id and wanted - set(textures):
            linked = [x.path(id) for x in NFSU_MODEL_BUNDLE_TEXTURE_PACKS if x.is_used_by(id)]
            for texture_id, texture in find_nfsu_car_textures('', [x for x in linked if x]).items():
                textures.setdefault(texture_id, texture)
        texture_file = lambda texture_id: BlackBoxWorldSerializer._texture_png(path, texture_id, textures)
        names = prop_names({key: mesh.name for key, mesh in meshes.items()})
        files = []
        for key, mesh in meshes.items():
            info = {'name': mesh.name, 'key': key, 'game': mesh.game}
            files += write_nfsu_mesh_prop(path, names[key], info, mesh, textures, animations, texture_file)
        unload_unedited(unload, edits)
        return files + write_nfsu_car_spec_json(data, path)
