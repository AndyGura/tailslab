"""The export of an NFS Underground 2 or NFS Most Wanted world (`Nfsu2LocationBundle`: TRACKS/L4RA.BUN,
`NfsmwLocationBundle`: TRACKS/L2RA.BUN, and their stream files) in the way the game streams it
(`serializers/misc/blackbox_world.py`): a file per section of the objects it places, a file per mesh written when an
object drawing it is first shown, textures by name hash shared by every mesh. The GUI's world editor asks for the
sections around the camera (`serialize_chunks`) and for the meshes their objects draw at the level of detail chosen
(`serialize_preview_asset` "meshes"); a whole export writes everything. nfs-web draws the same files with
`BlackBoxWorldMapEntity` (nfs-three-lib)."""

import json
import os
import threading
import traceback
from collections.abc import Sequence
from typing import Dict, List, Optional

from library.linked_files import LinkedFile
from library.utils.file_utils import find_file_case_insensitive, find_files_case_insensitive
from library.utils import path_join
from library.utils.id import id_to_path, path_to_name
from serializers.base import MODEL_UI, BaseFileSerializer
from serializers.maps import NFSU2_LOCATION_ROADS, NFSU_TRACK_STREAM, BlackBoxRoad
from serializers.misc.blackbox_world import NFSMW_WORLD, NFSU2_WORLD, BlackBoxWorld, WorldGame, blackbox_world

# the format of the files; bump when it changes
BLACKBOX_WORLD_FORMAT_VERSION = 4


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


def _write_atomically(file_path: str, write) -> str:
    """`write(temporary path)`, then the file moved to `file_path` at once: the GUI never reads a file half written"""
    temporary = f'{file_path}.{os.getpid()}.{threading.get_ident()}.tmp'
    try:
        write(temporary)
        os.replace(temporary, file_path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
    return file_path


# texture infos read from the packs (name hash -> (texture info, Direct3D format)), by file and its state on disk: a
# texture whose PNG is written is drawn again without parsing its pack; the animated textures of a stream file
_TEXTURE_CACHE: Dict[tuple, Dict[int, tuple]] = {}


def _file_key(path: str) -> tuple:
    stat = os.stat(path)
    return path, stat.st_mtime_ns, stat.st_size


class _SectionJsons:
    """The section JSON of a chunk, made on first access"""

    def __init__(self, serializer: 'BlackBoxWorldSerializer', world: BlackBoxWorld):
        self.serializer, self.world, self.made = serializer, world, {}

    def __getitem__(self, k: int) -> dict:
        if k not in self.made:
            self.made[k] = self.serializer._section_json(self.world, k)
        return self.made[k]


class _Fingerprints(Sequence):
    """Fingerprints of the chunks, computed on access (`export_chunks` without pruning asks for the requested ones)"""

    def __init__(self, count: int, compute):
        self.count, self.compute = count, compute

    def __len__(self) -> int:
        return self.count

    def __getitem__(self, k):
        if not 0 <= k < self.count:
            raise IndexError(k)
        return self.compute(k)


class BlackBoxWorldSerializer(BaseFileSerializer):
    """An NFSU2 / NFSMW world (`Nfsu2LocationBundle`, `NfsmwLocationBundle`) of the game `world_game`, world axes (Z
    up), into the folder:
    - "world_layout.json" (`format_version`, `game` "nfsu2" / "nfsmw"; `chunks`: per chunk of the world its section
      `name`, `number`, `section` (index in the streaming sections table), `position` (the map graph node:
      `BlackBoxWorld.chunk_position`), `drivable`, `objects` (count), `visible` (a drivable section's visible list: the
      chunks of its sceneries), `boundary` (points x, y of its boundary, null for none); `always`: the chunks drawn
      wherever the camera is, the Z sections);
    - "section_<k>.json" per chunk (`format_version`, `name`, `number`, `position`; `meshes`: key -> `name`,
      `triangles`, `density`, `volume` of every mesh its objects draw; `objects`: `id` (scenery chunk / instance, the
      spatial edit handle), `name` (its definition's), `meshes` (the keys of its definition's slots, null for none),
      `matrix` (the rows of its rotation and scale matrix, 9 values: world = v.x row0 + v.y row1 + v.z row2 +
      position), `position` (relative to the chunk's `position`), `center` (the stored position, relative: the level
      of detail's centre), `box` (its bounding box, min x y z then max, relative: the view test), `radius` (its
      definition's), `flags`);
    - "meshes/<key>.bin" + "meshes/<key>.json" per mesh (key: its geometry pack's chunk and its chunk in the pack;
      `_write_mesh`): its vertices in its own coordinates with their normals and RGBA colours, the triangles of each
      part; the JSON `name`, `mesh_id`, `triangles`, `density`, `game`, `vertices`, `buffers`, `parts`: `object`
      "p<part>", `indices`, `texture` and the part's shading (`nfsu_part_shading`: as "model.json" of a prop);
    - "textures/<name hash:08x>.png": the textures of the stream file's packs, then of the game's `texture_packs`;
    - "world_objects.json" (`chunks`: per chunk [id, name] of its objects) and "world_roads.json" (`roads`: `points`
      [x, y, z], `closed`: `world_roads`), written once: no edit of the world changes them"""

    ui = MODEL_UI

    # meshes written at once by a whole export
    MESH_BATCH = 256

    def __init__(self):
        super().__init__(is_dir=True)

    world_game: WorldGame = None
    # the texture packs read after the stream file's
    texture_packs: List[LinkedFile] = []

    def _world(self, data: dict, id: str) -> BlackBoxWorld:
        stream_path = NFSU_TRACK_STREAM.path(id)
        if not stream_path:
            raise FileNotFoundError('Cannot find the stream file STREAM<location>.BUN next to the location bundle')
        return blackbox_world(data, stream_path, self.world_game)

    def world_roads(self, data: dict, world: BlackBoxWorld, id: str) -> List[BlackBoxRoad]:
        """The roads of the world, heights included"""
        return []

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        with _EXPORT_LOCK:
            return self._serialize(data, path, id, block, **kwargs)

    def _serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path, id, block, **kwargs)
        world = self._world(data, id)
        files = self._whole_world_files(data, world, path, id)
        keys = set()
        for k in range(len(world.chunks)):
            section = self._section_json(world, k)
            files.append(self._write_json(path, f'section_{k}.json', section))
            keys |= {key for o in section['objects'] for key in o['meshes'] if key}
        keys = sorted(keys)
        # a batch of meshes at a time: their packs parsed and dropped again
        for start in range(0, len(keys), self.MESH_BATCH):
            files += self._write_meshes(world, path, keys[start : start + self.MESH_BATCH], id)
        return files

    def serialize_chunks(self, data: dict, path: str, id=None, block=None, chunks: List[int] = ()) -> Dict:
        """The GUI world editor's export (serializers/common/chunk_export.py): "section_<k>.json" of the requested
        chunks when out of date (a chunk's fingerprint: its section JSON); `files`: "world_layout.json" (written on
        every call), "world_objects.json" and "world_roads.json" (once). The meshes are asked for apart
        (`serialize_preview_asset`)"""
        with _EXPORT_LOCK:
            return self._serialize_chunks(data, path, id, chunks)

    def _serialize_chunks(self, data: dict, path: str, id, chunks: List[int]) -> Dict:
        from serializers.common.chunk_export import export_chunks, fingerprint

        world = self._world(data, id)
        sections = _SectionJsons(self, world)
        fingerprints = _Fingerprints(
            len(world.chunks), lambda k: fingerprint(BLACKBOX_WORLD_FORMAT_VERSION, sections[k])
        )

        def write_chunks(indices: List[int]) -> Dict[int, List[str]]:
            return {k: [self._write_json(path, f'section_{k}.json', sections[k])] for k in indices}

        # the sections asked for only: their files written again when they changed, the others left as they are
        states = export_chunks(path, fingerprints, chunks, write_chunks, prune=False)
        return {
            'chunk_count': len(world.chunks),
            'chunks': {k: {**state, 'position': sections[k]['position']} for k, state in states.items()},
            'files': self._whole_world_files(data, world, path, id),
        }

    def serialize_preview_asset(self, data: dict, path: str, id: str, block, asset: str, options: dict) -> List[str]:
        """The GUI world editor's asset "meshes": the files of the meshes `options['keys']` (written when missing or
        when their data is loaded and changed)"""
        if asset != 'meshes':
            raise ValueError(f'No preview asset {asset}')
        with _EXPORT_LOCK:
            world = self._world(data, id)
            return self._write_meshes(world, path, [str(x) for x in options.get('keys') or []], id)

    # the whole world's files

    @staticmethod
    def _write_json(path: str, name: str, value) -> str:
        os.makedirs(path, exist_ok=True)

        def write(temporary: str):
            with open(temporary, 'w') as f:
                json.dump(value, f, separators=(',', ':'))

        return _write_atomically(path_join(path, name), write)

    def _whole_world_files(self, data: dict, world: BlackBoxWorld, path: str, id: str) -> List[str]:
        files = [self._write_json(path, 'world_layout.json', self._layout_json(world))]
        objects_path = path_join(path, 'world_objects.json')
        if not os.path.isfile(objects_path):
            self._write_json(
                path,
                'world_objects.json',
                {
                    'format_version': BLACKBOX_WORLD_FORMAT_VERSION,
                    'chunks': [
                        [[f'{top}/{i}', info['name'] if info else ''] for top, i, _, info in world.chunk_objects(k)]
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
        return files

    def _layout_json(self, world: BlackBoxWorld) -> dict:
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
            chunks.append(
                {
                    'name': chunk.name,
                    'number': chunk.number,
                    'section': chunk.section,
                    'position': [round(x, 3) for x in world.chunk_position(k)],
                    'drivable': drivable,
                    'objects': sum(len(world.scenery_parts(top)[1]) for top in chunk.sceneries.values()),
                    'visible': visible,
                    'boundary': [[p['x'], p['y']] for p in boundary['points']] if boundary else None,
                }
            )
        return {
            'format_version': BLACKBOX_WORLD_FORMAT_VERSION,
            'game': world.game.game,
            'chunks': chunks,
            'always': [k for k, c in enumerate(world.chunks) if c.number // 100 == 26],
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
                    'name': info['name'] if info else '',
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
                }
            )
        return {
            'format_version': BLACKBOX_WORLD_FORMAT_VERSION,
            'name': chunk.name,
            'number': chunk.number,
            'position': [round(x, 4) for x in pivot],
            'meshes': meshes,
            'objects': objects,
        }

    # meshes

    def _write_meshes(self, world: BlackBoxWorld, path: str, keys: List[str], id: str) -> List[str]:
        """The files of the meshes `keys` ("meshes/<key>.bin" + ".json", `_write_mesh`), written when missing or when their data is
        loaded (it may have been edited): the meshes parsed one by one, their packs unloaded again when they were not
        loaded before"""
        from library.lazy import is_loaded
        from serializers.geometries import nfsu_geometry_meshes

        folder = path_join(path, 'meshes')
        os.makedirs(folder, exist_ok=True)
        files, todo = [], []
        for key in dict.fromkeys(keys):
            entry = world.index.mesh(key) if key.count('_') == 1 else None
            if entry is None:
                continue
            bin_path, json_path = path_join(folder, f'{key}.bin'), path_join(folder, f'{key}.json')
            pack = world.stream['chunks'][entry.pack]['data']
            loaded = is_loaded(pack) and is_loaded(pack['chunks'][entry.index]['data'])
            if loaded or not (os.path.isfile(bin_path) and os.path.isfile(json_path)):
                todo.append((key, entry))
            else:
                files += [bin_path, json_path]
        if not todo:
            return files
        parsed = []
        unload = []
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
        textures = self._textures(world, path, parsed, id)
        animations = self._animations(world)
        for key, entry, mesh in parsed:
            files += self._write_mesh(path, key, entry, mesh, textures, animations)
        for pack in unload:
            pack.unload()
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
        arrays, buffers, offset = [], {}, 0

        def add(name: Optional[str], array: np.ndarray, components: int) -> int:
            nonlocal offset
            at = offset
            raw = array.tobytes()
            arrays.append(raw)
            offset += len(raw)
            if name:
                buffers[name] = [at, components]
            return at

        add('position', np.asarray(mesh.vertices, dtype='<f4').reshape(-1, 3), 3)
        if mesh.normals and len(mesh.normals) == count:
            add('normal', np.asarray(mesh.normals, dtype='<f4').reshape(-1, 3), 3)
        uvs = np.asarray(mesh.uvs, dtype='<f4').reshape(-1, 2).copy()
        uvs[:, 1] = 1 - uvs[:, 1]
        add('uv', uvs, 2)
        if mesh.colors is not None and len(mesh.colors) == count:
            # 4 bytes a vertex: the arrays after it stay 4-byte aligned
            add('color', rgba_channels(mesh.colors), 4)
        parts = []
        for part, (texture_id, triangles) in enumerate(mesh.parts):
            indices = np.asarray(triangles, dtype='<u4').reshape(-1, 3)
            indices = indices[(indices < count).all(axis=1)]
            if not len(indices):
                continue
            parts.append(
                {
                    'object': f'p{part}',
                    'indices': [add(None, indices, 1), int(indices.size)],
                    'texture': texture_file(texture_id),
                    **nfsu_part_shading(mesh, part, textures, animations, texture_file),
                }
            )
        folder = path_join(path, 'meshes')
        bin_path = path_join(folder, f'{key}.bin')

        def write(temporary: str):
            with open(temporary, 'wb') as f:
                f.write(b''.join(arrays))

        _write_atomically(bin_path, write)
        json_path = self._write_json(
            folder,
            f'{key}.json',
            {
                'format_version': BLACKBOX_WORLD_FORMAT_VERSION,
                'name': mesh.name,
                'mesh_id': mesh.mesh_id,
                'triangles': entry.triangles,
                'density': entry.density,
                'game': mesh.game,
                'vertices': count,
                'buffers': buffers,
                'parts': parts,
            },
        )
        return [bin_path, json_path]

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

    def _textures(self, world: BlackBoxWorld, path: str, parsed: list, id: str) -> Dict[int, tuple]:
        """The textures the meshes draw (their parts', their materials' maps, the frames of their animations): name
        hash -> (texture info, Direct3D format, data), from the stream file's packs (the packs holding them parsed and
        unloaded again), then the game's `texture_packs`"""
        from library.lazy import is_loaded
        from serializers.bitmaps import nfsu_texture_pack_textures
        from serializers.geometries import nfsmw_material_maps, nfsu_bundle_texture_index, nfsu_bundle_textures

        wanted = set()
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

        cache = _TEXTURE_CACHE.setdefault(_file_key(world.stream_path), {})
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
            try:
                for info, d3d_format, data in nfsu_texture_pack_textures(pack, name_hashes=hashes):
                    if info['name_hash'] in hashes:
                        found[info['name_hash']] = (info, d3d_format, data)
                        cache[info['name_hash']] = (info, d3d_format)
            except Exception:
                traceback.print_exc()
            if not was_loaded:
                pack.unload()
        for linked in self.texture_packs:
            missing = wanted - set(found)
            linked_path = linked.path(id) if missing else None
            if not linked_path:
                continue
            linked_cache = _TEXTURE_CACHE.setdefault(_file_key(linked_path), {})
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

        key = ('animations',) + _file_key(world.stream_path)
        if key not in _TEXTURE_CACHE:
            _TEXTURE_CACHE[key] = nfsu_bundle_animations(world.stream_id)
        return _TEXTURE_CACHE[key]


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
