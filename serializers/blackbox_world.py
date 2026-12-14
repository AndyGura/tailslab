"""The export of an NFS Underground, NFS Underground 2 or NFS Most Wanted world (`NfsuTrackBundle`: an NFSU race bundle
TRACKS/TRACKBnnnn.lzc, `Nfsu2LocationBundle`: TRACKS/L4RA.BUN, `NfsmwLocationBundle`: TRACKS/L2RA.BUN, and their stream
files) in the way the game streams it
(`serializers/misc/blackbox_world.py`): a file per section of the objects it places, a file per mesh written when an
object drawing it is first shown, textures by name hash shared by every mesh. The GUI's world editor asks for the
sections around the camera (`serialize_chunks`) and for the meshes their objects draw at the level of detail chosen
(`serialize_preview_asset` "meshes"); a whole export writes everything. nfs-web draws the same files with
`BlackBoxWorldMapEntity` (nfs-three-lib)."""

import json
import os
import threading
import time
import traceback
from typing import Any, Dict, Iterable, List, Optional, Tuple

from library.linked_files import LinkedFile
from library.utils.file_utils import find_file_case_insensitive, find_files_case_insensitive
from library.utils import path_join
from library.utils.id import id_to_path, path_to_name
from resources.blackbox.chunks import find_chunks
from serializers.base import MODEL_UI, BaseFileSerializer
from serializers.maps import NFSU2_LOCATION_ROADS, NFSU_TRACK_STREAM, BlackBoxRoad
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
BLACKBOX_WORLD_FORMAT_VERSION = 7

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
    ),
    LinkedFile(
        'nfsu_world_global_textures',
        'Global textures',
        '`GLOBAL/GLOBALB.LZC` (or `.BUN`): textures every race loads',
        _global_textures,
    ),
    LinkedFile(
        'nfsu_world_race_stream',
        'Race stream file',
        "`TRACKS/STREAM<location>_<race>.BUN`: section Y0 of the race's own stream file, its textures (drag and drift "
        'races; the city races keep none)',
        _nfsu_race_stream,
        applies=lambda id: _nfsu_race_stream(id) is not None,
    ),
    LinkedFile(
        'nfsu_world_race_textures',
        'Race textures',
        "`TRACKS/TEX<race>TRACK.BIN`: the race's own textures (signs, banners, the map)",
        _nfsu_race_textures,
    ),
]

NFSU2_WORLD_TEXTURE_PACKS = [
    LinkedFile(
        'nfsu2_world_ingame_textures',
        'In-game textures',
        '`GLOBAL/InGameCommon.bun`: textures the world shares with the race props',
        lambda id: find_file_case_insensitive(path_join(_game_dir(id), 'GLOBAL', 'InGameCommon.bun')),
    ),
    LinkedFile(
        'nfsu2_world_global_textures',
        'Global textures',
        '`GLOBAL/GLOBALB.BUN`: textures every race loads',
        _global_textures,
    ),
    LinkedFile(
        'nfsu2_world_location_textures',
        'Location textures',
        '`TRACKS/LOC<n>DYNTEX.BIN` of the location `TRACKS/L<n>R<x>.BUN`: its dynamic textures (signs, the race map)',
        _nfsu2_location_textures,
    ),
]

NFSMW_WORLD_TEXTURE_PACKS = [
    LinkedFile(
        'nfsmw_world_ingame_textures',
        'In-game textures',
        '`GLOBAL/InGameA.bun`: textures the world shares with the race props',
        lambda id: find_file_case_insensitive(path_join(_game_dir(id), 'GLOBAL', 'InGameA.bun')),
    ),
    LinkedFile(
        'nfsmw_world_global_textures',
        'Global textures',
        '`GLOBAL/GLOBALB.BUN` (or `.LZC`): textures every race loads',
        _global_textures,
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


class MeshBuffers:
    """The vertex attributes and triangles of a mesh's "meshes/<key>.bin": little endian arrays one after another,
    `buffers` attribute -> [byte offset, components] (the GUI's `blackBoxMeshGeometry`)"""

    def __init__(self):
        self.arrays: List[bytes] = []
        self.buffers: Dict[str, list] = {}
        self.size = 0

    def add(self, name: Optional[str], array, components: int) -> int:
        """`array` appended, under `name` in `buffers` (None: not an attribute); its byte offset"""
        at = self.size
        raw = array.tobytes()
        self.arrays.append(raw)
        self.size += len(raw)
        if name:
            self.buffers[name] = [at, components]
        return at

    def add_uvs(self, name: str, uvs) -> int:
        """Texture coordinates float32 x 2 with V from the bottom, as an OBJ's"""
        import numpy as np

        uvs = np.asarray(uvs, dtype='<f4').reshape(-1, 2).copy()
        uvs[:, 1] = 1 - uvs[:, 1]
        return self.add(name, uvs, 2)

    def add_triangles(self, triangles, vertices: int) -> Optional[list]:
        """A part's triangles (uint32 x 3; those of a vertex past `vertices` left out): its `indices` [byte offset,
        count], None without one"""
        import numpy as np

        indices = np.asarray(triangles, dtype='<u4').reshape(-1, 3)
        indices = indices[(indices < vertices).all(axis=1)]
        return [self.add(None, indices, 1), int(indices.size)] if len(indices) else None

    def write(self, folder: str, key: str, info: dict) -> List[str]:
        """ "<key>.bin" of the arrays and "<key>.json" of `info` (its `buffers` these), both written at once"""
        os.makedirs(folder, exist_ok=True)
        bin_path = path_join(folder, f'{key}.bin')

        def write(temporary: str):
            with open(temporary, 'wb') as f:
                f.write(b''.join(self.arrays))

        _write_atomically(bin_path, write)
        return [bin_path, write_json_atomically(path_join(folder, f'{key}.json'), info)]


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
    `world_game`, world axes (Z up), into the folder:
    - "world_layout.json" (`format_version`, `game` "nfsu" / "nfsu2" / "nfsmw"; `chunks`: per chunk of the world its
      section `name`, `number`, `section` (index in the streaming sections table), `holder` (the name of the section
      holding a scenery of another number, NFSU's X99; else null), `position` (the map graph node:
      `BlackBoxWorld.chunk_position`), `drivable`, `objects` (count), `visible` (a drivable section's visible list: the
      chunks of its sceneries), `boundary` (points x, y of its boundary, null for none); `always`: the chunks drawn
      wherever the camera is, `always_chunks`: the Z sections, NFSU's Z0 and the race's loaded ones; `files_version`:
      the state of the files written once, another one when they were written again);
    - "section_<k>.json" per chunk (`format_version`, `name`, `number`, `position`; `meshes`: key -> `name`,
      `triangles`, `density`, `volume` of every mesh its objects draw; `objects`: `id` (scenery chunk / instance, the
      spatial edit handle), `name` (its definition's, NFSU's its first mesh's), `meshes` (the keys of its definition's slots, null for none),
      `matrix` (the rows of its rotation and scale matrix, 9 values: world = v.x row0 + v.y row1 + v.z row2 +
      position), `position` (relative to the chunk's `position`), `center` (the stored position, relative: the level
      of detail's centre), `box` (its bounding box, min x y z then max, relative: the view test), `radius` (its
      definition's), `flags`, NFSU's `pixels` (its definition's least size in pixels of each slot));
    - "meshes/<key>.bin" + "meshes/<key>.json" per mesh (key: its geometry pack's chunk and its chunk in the pack;
      `_write_mesh`): its vertices in its own coordinates with their normals and RGBA colours, the triangles of each
      part; the JSON `name`, `mesh_id`, `triangles`, `density`, `game`, `vertices`, `buffers`, `parts`: `object`
      "p<part>", `indices`, `texture` and the part's shading (`nfsu_part_shading`: as "model.json" of a prop);
    - "textures/<name hash:08x>.png": the textures of the stream file's packs, then of the game's `texture_packs`;
    - "world_objects.json" (`chunks`: per chunk [id, name] of its objects) and "world_roads.json" (`roads`: `points`
      [x, y, z], `closed`: `world_roads`), written once per state of the files they are read from (no edit of the
      world changes them; the layout's `files_version` names it);
    - a world with a race route of its own (an NFSU race bundle's): "world_route.json" (`world_route`, written on every
      call: `closed`, `length`, `points` [x, y, z] the route points, `spline` [x, y, z] the game's spline through them
      every `ROUTE_SPLINE_SPACING` m, `markers` (`name`, `index`, `position`, `heading` in radians: the start grids and
      timing lines), `off_ground` (the points off the race's ground)) and "world_ground.json" (`world_ground`, as
      "world_objects.json": `edges` [x0, y0, z0, x1, y1, z1], the edges of the race's ground);
    - "world_state.json": what the files were written from (`_export_state`)"""

    ui = MODEL_UI

    # meshes written at once by a whole export
    MESH_BATCH = 256

    def __init__(self):
        super().__init__(is_dir=True)

    world_game: WorldGame = None
    # the texture packs read after the stream file's
    texture_packs: List[LinkedFile] = []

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
        with _EXPORT_LOCK:
            return self._serialize(data, path, id, block, **kwargs)

    def _serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path, id, block, **kwargs)
        world = self._world(data, id)
        state = self._export_state(path, id)
        files = self._whole_world_files(data, world, path, id, state)
        keys = set()
        for k in range(len(world.chunks)):
            section = self._section_json(world, k)
            files.append(self._write_json(path, f'section_{k}.json', section))
            keys |= {key for o in section['objects'] for key in o['meshes'] if key}
        # the sky dome: no object draws it (the sky code does, `undrawn_mesh_ids`), the layout's `sky` names it
        sky = world.sky()
        if sky:
            keys.add(sky[0].key)
        keys = sorted(keys)
        # a batch of meshes at a time: their packs parsed and dropped again
        for start in range(0, len(keys), self.MESH_BATCH):
            files += self._write_meshes(world, path, keys[start : start + self.MESH_BATCH], id, state)
        return files

    def serialize_chunks(self, data: dict, path: str, id=None, block=None, chunks: List[int] = ()) -> Dict:
        """The GUI world editor's export (serializers/common/chunk_export.py): "section_<k>.json" of the requested
        chunks when out of date (a chunk's fingerprint: its section JSON); `files`: "world_layout.json" (written on
        every call, and "world_route.json"), "world_objects.json", "world_roads.json" and "world_ground.json" (once). The
        meshes are asked for apart
        (`serialize_preview_asset`)"""
        with _EXPORT_LOCK:
            return self._serialize_chunks(data, path, id, chunks)

    def _serialize_chunks(self, data: dict, path: str, id, chunks: List[int]) -> Dict:
        from serializers.common.chunk_export import LazyFingerprints, export_chunks, fingerprint

        world = self._world(data, id)
        state = self._export_state(path, id)
        sections = _SectionJsons(self, world)
        fingerprints = LazyFingerprints(
            len(world.chunks), lambda k: fingerprint(BLACKBOX_WORLD_FORMAT_VERSION, sections[k])
        )

        def write_chunks(indices: List[int]) -> Dict[int, List[str]]:
            return {k: [self._write_json(path, f'section_{k}.json', sections[k])] for k in indices}

        # the sections asked for only: their files written again when they changed, the others left as they are
        states = export_chunks(path, fingerprints, chunks, write_chunks, prune=False)
        return {
            'chunk_count': len(world.chunks),
            'chunks': {k: {**chunk, 'position': sections[k]['position']} for k, chunk in states.items()},
            'files': self._whole_world_files(data, world, path, id, state),
        }

    def serialize_preview_asset(self, data: dict, path: str, id: str, block, asset: str, options: dict) -> List[str]:
        """The GUI world editor's asset "meshes": the files of the meshes `options['keys']` (`_write_meshes`)"""
        if asset != 'meshes':
            raise ValueError(f'No preview asset {asset}')
        with _EXPORT_LOCK:
            world = self._world(data, id)
            state = self._export_state(path, id)
            return self._write_meshes(world, path, [str(x) for x in options.get('keys') or []], id, state)

    def _export_state(self, path: str, id: str) -> dict:
        """What the files in `path` were written from (`STATE_FILE`): `assets` the format and the stream file and
        texture packs read (their paths and states on disk: the files picked in the GUI's linked files panel), of
        "meshes/" and "textures/"; `once` that, the opened file and the linked files it is made of (the roads) and the
        history's edits of them (`ChangeExecutor.file_structure_revision`: a Data view edit, an import, an undo), of
        each of `ONCE_FILES`, `files` all of them (`files_version` of the layout: the GUI fetches them again); `edited`
        the meshes written from a geometry pack loaded in the stream file's tree (an edit, written again from the file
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
            for folder in ('meshes', 'textures'):
                shutil.rmtree(path_join(path, folder), ignore_errors=True)
            state['edited'] = []
        for name in ONCE_FILES:
            if (old.get('once') or {}).get(name) != once[name] and os.path.isfile(path_join(path, name)):
                os.remove(path_join(path, name))
        if state != old:
            self._write_json(path, STATE_FILE, state)
        return state

    # the whole world's files

    @staticmethod
    def _write_json(path: str, name: str, value) -> str:
        os.makedirs(path, exist_ok=True)
        return write_json_atomically(path_join(path, name), value)

    def _whole_world_files(self, data: dict, world: BlackBoxWorld, path: str, id: str, state: dict) -> List[str]:
        files = [
            self._write_json(
                path, 'world_layout.json', {**self._layout_json(world, id), 'files_version': state['files']}
            )
        ]
        files += self._write_flare_textures(world, path, id)
        objects_path = path_join(path, 'world_objects.json')
        if not os.path.isfile(objects_path):
            self._write_json(
                path,
                'world_objects.json',
                {
                    'format_version': BLACKBOX_WORLD_FORMAT_VERSION,
                    'chunks': [
                        [[f'{top}/{i}', world.definition_name(info, k)] for top, i, _, info in world.chunk_objects(k)]
                        for k in range(len(world.chunks))
                    ],
                },
            )
        files.append(objects_path)
        roads_path = path_join(path, 'world_roads.json')
        if not os.path.isfile(roads_path):
            roads = self.world_roads(data, world, id)
            self._write_json(
                path,
                'world_roads.json',
                {
                    'format_version': BLACKBOX_WORLD_FORMAT_VERSION,
                    'roads': [
                        {'closed': road.closed, 'points': [[round(float(c), 2) for c in p] for p in road.points]}
                        for road in roads
                    ],
                },
            )
        files.append(roads_path)
        route = self.world_route(data, world, id)
        if route is not None:
            files.append(
                self._write_json(path, 'world_route.json', {'format_version': BLACKBOX_WORLD_FORMAT_VERSION, **route})
            )
            ground_path = path_join(path, 'world_ground.json')
            if not os.path.isfile(ground_path):
                edges = self.world_ground(data, world, id) or []
                self._write_json(
                    path,
                    'world_ground.json',
                    {
                        'format_version': BLACKBOX_WORLD_FORMAT_VERSION,
                        'edges': [[round(float(c), 2) for c in e] for e in edges],
                    },
                )
            files.append(ground_path)
        return files

    def _layout_json(self, world: BlackBoxWorld, id: str) -> dict:
        _, boundaries, lists = world.visible_sections()
        offset = world.game.drivable_offset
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
        """The game's sky dome (`WorldGame.sky`): `mesh` (its key in "meshes/"), `matrix` (rows) and `position` of its
        instance, or None for a dome centred on the camera; `replaced`: the exported names of the dome's textures the
        sky code draws as those of the time of day `times` (time -> exported names, in the same order), `default` the
        game's first; None without a sky"""
        from serializers.geometries import bin_hash

        sky, found = world.game.sky, world.sky()
        if sky is None or found is None:
            return None
        mesh, rows, position = found
        name = lambda texture: f'{bin_hash(texture):08x}'
        return {
            'mesh': mesh.key,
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
        todo = {h for h in hashes if not os.path.isfile(path_join(path, 'textures', f'{h:08x}.png'))}
        textures = self._textures(world, path, [], id, todo) if todo else {}
        files = []
        for texture_id in sorted(hashes):
            name = self._texture_png(path, texture_id, textures) if texture_id in todo else f'{texture_id:08x}'
            if name:
                files.append(path_join(path, 'textures', f'{name}.png'))
        return files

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

    def _section_json(self, world: BlackBoxWorld, k: int) -> dict:
        chunk = world.chunks[k]
        pivot = world.chunk_position(k)
        meshes = {}
        objects = []
        for top, i, instance, info in world.chunk_objects(k):
            slots = world.object_meshes(info, k)
            for mesh in slots:
                if mesh is not None and mesh.key not in meshes:
                    meshes[mesh.key] = {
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
                    'meshes': [mesh.key if mesh else None for mesh in slots],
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
            'meshes': meshes,
            'objects': objects,
            **({'flares': flares} if flares else {}),
        }

    # meshes

    def _write_meshes(self, world: BlackBoxWorld, path: str, keys: List[str], id: str, state: dict) -> List[str]:
        """The files of the meshes `keys` ("meshes/<key>.bin" + ".json", `_write_mesh`), written when missing, when
        their data is loaded (it may have been edited) and when they were written from loaded data (`state`'s
        `edited`: the edit may have been discarded): the meshes parsed one by one, their packs unloaded again when they
        were not loaded before"""
        from library.lazy import is_loaded

        folder = path_join(path, 'meshes')
        edited = set(state['edited'])
        files, todo, loaded_keys = [], [], set()
        for key in dict.fromkeys(keys):
            entry = world.index.mesh(key) if key.count('_') == 1 else None
            if entry is None:
                continue
            bin_path, json_path = path_join(folder, f'{key}.bin'), path_join(folder, f'{key}.json')
            pack = world.stream['chunks'][entry.pack]['data']
            if is_loaded(pack) and is_loaded(pack['chunks'][entry.index]['data']):
                loaded_keys.add(key)
            if key in loaded_keys or key in edited or not (os.path.isfile(bin_path) and os.path.isfile(json_path)):
                todo.append((key, entry))
            else:
                files += [bin_path, json_path]
        if not todo:
            return files
        written_files = self._write_parsed_meshes(world, path, todo, id)
        files += written_files
        written = {key for key, _ in todo if path_join(folder, f'{key}.json') in written_files}
        state['edited'] = sorted((edited - written) | (written & loaded_keys))
        if set(state['edited']) != edited:
            self._write_json(path, STATE_FILE, state)
        return files

    def _write_parsed_meshes(self, world: BlackBoxWorld, path: str, todo: list, id: str) -> List[str]:
        """The files of the meshes of `todo` ([key, index entry]) and of the textures they draw; the packs parsed for
        them unloaded again unless an edit was made meanwhile (another GUI call's: it may be in them)"""
        from library.lazy import edit_count, is_loaded, unload_unedited
        from serializers.geometries import nfsu_geometry_meshes

        files = []
        parsed = []
        unload = []
        edits = edit_count()
        for key, entry in todo:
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
                parsed.append((key, entry, meshes[0]))
            else:
                # an empty mesh (no vertices: an inverted header box, 0 triangles): drawn as nothing
                files += self._write_mesh_files(path, key, entry, None, MeshBuffers(), [])
        sky_textures = self._sky_textures(world, [key for key, _, _ in parsed])
        textures = self._textures(world, path, parsed, id, sky_textures)
        animations = self._animations(world)
        for key, entry, mesh in parsed:
            files += self._write_mesh(path, key, entry, mesh, textures, animations)
        for texture_id in sorted(sky_textures):
            name = self._texture_png(path, texture_id, textures)
            if name:
                files.append(path_join(path, 'textures', f'{name}.png'))
        unload_unedited(unload, edits)
        return files

    def _write_mesh(self, path: str, key: str, entry, mesh, textures: dict, animations: dict) -> List[str]:
        """ "meshes/<key>.bin": the mesh's vertices as little endian arrays one after another (positions float32 x 3,
        normals float32 x 3 when it has them, texture coordinates float32 x 2 with V from the bottom as an OBJ's, colours
        uint8 RGBA as stored: the alpha weighs the baked shadows), then the triangles of each part (uint32 x 3); and
        "meshes/<key>.json": `vertices`, `buffers` (attribute -> [byte offset, components]), `parts` (`object`
        "p<part>", `indices` [byte offset, count], `texture` and the part's shading, `nfsu_part_shading`)"""
        import numpy as np
        from library.utils.colors import rgba_channels
        from serializers.geometries import nfsu_part_shading

        def texture_file(texture_id: Optional[int]) -> Optional[str]:
            return self._texture_png(path, texture_id, textures)

        count = len(mesh.vertices)
        buffers = MeshBuffers()
        buffers.add('position', np.asarray(mesh.vertices, dtype='<f4').reshape(-1, 3), 3)
        if mesh.normals and len(mesh.normals) == count:
            buffers.add('normal', np.asarray(mesh.normals, dtype='<f4').reshape(-1, 3), 3)
        buffers.add_uvs('uv', mesh.uvs)
        if getattr(mesh, 'uvs1', None) and len(mesh.uvs1) == count:
            # NFSMW's sky vertices: the coordinates of the sky effect's SKY_TEXTURE_MISC_1 / _3, V as the first's
            buffers.add_uvs('uv1', mesh.uvs1)
        if mesh.colors is not None and len(mesh.colors) == count:
            # 4 bytes a vertex: the arrays after it stay 4-byte aligned
            buffers.add('color', rgba_channels(mesh.colors), 4)
        parts = []
        for part, (texture_id, triangles) in enumerate(mesh.parts):
            indices = buffers.add_triangles(triangles, count)
            if indices is None:
                continue
            parts.append(
                {
                    'object': f'p{part}',
                    'indices': indices,
                    'texture': texture_file(texture_id),
                    **nfsu_part_shading(mesh, part, textures, animations, texture_file),
                }
            )
        return self._write_mesh_files(path, key, entry, mesh, buffers, parts)

    def _write_mesh_files(self, path: str, key: str, entry, mesh, buffers: MeshBuffers, parts: list) -> List[str]:
        """ "meshes/<key>.bin" of the buffers and "meshes/<key>.json" of a mesh (None: an empty one)"""
        return buffers.write(
            path_join(path, 'meshes'),
            key,
            {
                'format_version': BLACKBOX_WORLD_FORMAT_VERSION,
                'name': mesh.name if mesh else entry.name,
                'mesh_id': mesh.mesh_id if mesh else None,
                'triangles': entry.triangles,
                'density': entry.density,
                'game': mesh.game if mesh else self.world_game.game,
                'vertices': len(mesh.vertices) if mesh else 0,
                'buffers': buffers.buffers,
                'parts': parts,
                # NFSMW: the header's flags (0x80 the wind sway of trees), the markers' type and position (the scenery's
                # light flares)
                **({'flags': mesh.header_flags} if mesh and getattr(mesh, 'header_flags', 0) else {}),
                **(
                    {'markers': [[t, *(round(v, 4) for v in p)] for t, p in mesh.markers]}
                    if mesh and getattr(mesh, 'markers', None)
                    else {}
                ),
            },
        )

    # textures

    @staticmethod
    def _texture_png(path: str, texture_id: Optional[int], textures: dict) -> Optional[str]:
        """The exported name of a texture ("textures/<name hash:08x>.png", written if it was not), None when no pack
        holds it"""
        from serializers.bitmaps import nfsu_texture_to_image

        if texture_id is None or texture_id not in textures:
            return None
        name = f'{texture_id:08x}'
        file_path = path_join(path, 'textures', f'{name}.png')
        if not os.path.isfile(file_path):
            os.makedirs(path_join(path, 'textures'), exist_ok=True)
            try:
                # the fastest compression: thousands of textures written as the editor shows them
                image = nfsu_texture_to_image(*textures[texture_id], indexed=True)
                _write_atomically(file_path, lambda temporary: image.save(temporary, format='PNG', compress_level=1))
            except Exception:
                traceback.print_exc()
                return None
        return name

    def _textures(
        self, world: BlackBoxWorld, path: str, parsed: list, id: str, extra: Iterable[int] = ()
    ) -> Dict[int, tuple]:
        """The textures the meshes draw (their parts', their materials' maps, the frames of their animations) and the
        `extra` ones: name hash -> (texture info, Direct3D format, data), from the stream file's packs (the packs holding
        them parsed and unloaded again unless an edit was made meanwhile), then the game's `texture_packs`"""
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
        written = lambda texture_id: os.path.isfile(path_join(path, 'textures', f'{texture_id:08x}.png'))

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
        for linked in self.texture_packs:
            missing = wanted - set(found)
            linked_path = linked.path(id) if missing else None
            if not linked_path:
                continue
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


class NfsuWorldSerializer(BlackBoxWorldSerializer):
    """NFS Underground's world of a race bundle (`NfsuTrackBundle`, TRACKS/TRACKB<race>.lzc: the city's races list every
    section of TRACKS/STREAML1RA.BUN): `BlackBoxWorldSerializer`; the roads of "world_roads.json" are the race's (its
    roads chunk 0x34121, with heights), "world_route.json" its race route (`nfsu_route_json`), "world_ground.json" the
    edges of its ground (`ground_outline`)"""

    world_game = NFSU_WORLD
    texture_packs = NFSU_WORLD_TEXTURE_PACKS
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
