"""Heights of the ground of a Black Box world (`serializers/misc/blackbox_world.py`) for roads stored without any
(NFSU2's ROUTES<location>/RoutesAll.bin): the floor triangles of the terrain meshes (`NfsuFloorGrid` of
serializers/maps.py: the game's `floor_mesh_prefixes`, NFSU2's TRN_*, NFSU's TRS*; the road meshes over the rest) placed
by the instances of the drivable sections (NFSU: of every section), the heights with the least climb along a road
(`nfsu_ground_heights`). The terrain meshes' positions and triangles are read from the stream file's bytes
(`raw_mesh_triangles`), without parsing their packs: the world's first export needs them at once."""

import struct
from types import SimpleNamespace

from resources.blackbox.chunks import iter_chunks
from serializers.misc.blackbox_world import BlackBoxWorld, mapped_file

MESH_CONTAINER_CHUNK = 0x80134100
MESH_INFO_CHUNK = 0x00134900
MESH_VERTICES_CHUNK = 0x00134B01
MESH_FACES_CHUNK = 0x00134B03
# the vertex sizes of NFSU / NFSU2 meshes (`MeshVerticesChunk`): world effects, car, worldbone
VERTEX_SIZES = (24, 36, 60)


def raw_mesh_triangles(data, start: int, end: int):
    """(positions (n, 3), triangles (m, 3)) of an NFSU / NFSU2 mesh descriptor chunk's payload from `start` to `end`:
    the mesh info (vertex and face amounts), the vertices (the position first in each, the size that fills the chunk)
    and the faces (uint16 triangles); None when it has none of them"""
    import numpy as np

    for chunk in iter_chunks(data, start, end):
        if chunk.id != MESH_CONTAINER_CHUNK:
            continue
        info = vertices = faces = None
        a, b = chunk.offset, min(chunk.end, end)
        for sub in iter_chunks(data, a, b):
            sub_id, sa, sb = sub.id, sub.offset, min(sub.end, b)
            if sub_id == MESH_INFO_CHUNK:
                info = sa + (-sa % 0x10)
            elif sub_id == MESH_VERTICES_CHUNK:
                vertices = (sa + (-sa % 0x80), sb)
            elif sub_id == MESH_FACES_CHUNK:
                faces = (sa + (-sa % 0x10), sb)
        if info is None or vertices is None or faces is None:
            return None
        faces_amount = struct.unpack_from('<I', data, info + 0x24)[0]
        vertex_amount = struct.unpack_from('<I', data, info + 0x34)[0]
        size = next((s for s in VERTEX_SIZES if vertex_amount and vertices[1] - vertices[0] == vertex_amount * s), None)
        if size is None or faces[1] - faces[0] < faces_amount * 6:
            return None
        records = np.frombuffer(data, dtype=np.uint8, count=vertex_amount * size, offset=vertices[0])
        positions = records.reshape(-1, size)[:, :12].copy().view('<f4').astype(np.float64)
        triangles = np.frombuffer(data, dtype='<u2', count=faces_amount * 3, offset=faces[0]).astype(np.int64)
        triangles = triangles.reshape(-1, 3)
        return positions, triangles[(triangles < vertex_amount).all(axis=1)]
    return None


class _FloorSource:
    """What `NfsuFloorGrid` reads of a world (an `NfsuWorld`'s fields): the terrain meshes by mesh id (name, positions,
    triangles) and the drivable sections' sceneries (number, definitions, instances placed by the game's rules)"""

    skipped_mesh_prefixes = ('SHD_', 'RFL_', 'SHADOW')
    floor_faces_up = True
    road_mesh_marker = '_ROAD'
    road_part_prefixes = None
    race_direction_flags = 0

    def __init__(self, world: BlackBoxWorld):
        import numpy as np

        self.meshes = {}
        self.sceneries = []
        self.floor_grid = None
        self.floor_mesh_prefixes = world.game.floor_mesh_prefixes
        wanted = {}
        for k, chunk in enumerate(world.chunks):
            if world.game.floor_in_drivable_sections and not world.is_drivable_section(chunk.number):
                continue
            for number, top in chunk.sceneries.items():
                infos, instances, _, _ = world.scenery_parts(top)
                placed = []
                for instance in instances:
                    info = infos[instance['info_index']] if instance['info_index'] < len(infos) else None
                    mesh = world.mesh(info['mesh_ids'][0], k) if info else None
                    if mesh is None or not mesh.name.upper().startswith(self.floor_mesh_prefixes):
                        continue
                    wanted[info['mesh_ids'][0]] = mesh
                    rows, position = world.instance_matrix(instance)
                    placed.append(
                        {
                            'info_index': instance['info_index'],
                            'rotation': [v for row in rows for v in row],
                            'position': dict(zip('xyz', position)),
                        }
                    )
                self.sceneries.append((number, infos, placed))
        data = mapped_file(world.stream_path)
        for mesh_id, entry in wanted.items():
            start = world.index.offsets[entry.pack]
            _, length = struct.unpack_from('<II', data, start)
            for k, chunk in enumerate(iter_chunks(data, start + 8, start + 8 + length)):
                if k != entry.index:
                    continue
                parsed = raw_mesh_triangles(data, chunk.offset, min(chunk.end, start + 8 + length))
                if parsed is not None:
                    positions, triangles = parsed
                    self.meshes[mesh_id] = SimpleNamespace(
                        name=entry.name,
                        vertices=positions,
                        uvs=np.zeros((len(positions), 2)),
                        parts=[(None, triangles)],
                        colors=None,
                    )
                break

    def scenery_parts(self, *args, **kwargs):
        from serializers.maps import NfsuWorld

        return NfsuWorld.scenery_parts(self, *args, **kwargs)


def world_floor_heights(world: BlackBoxWorld, roads: list) -> list:
    """The roads (`BlackBoxRoad`s, a height None = from the ground) with heights of the world's ground"""
    from serializers.maps import BlackBoxRoad, blackbox_road_heights

    if not roads:
        return []
    if all(z is not None for road in roads for _, _, z in road.points):
        return roads
    source = _FloorSource(world)
    return [BlackBoxRoad(blackbox_road_heights(source, road.points), road.closed) for road in roads]
