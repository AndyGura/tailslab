import re
import struct
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from library.read_blocks import (
    REMAINING,
    DeclarativeCompoundBlock,
    IntegerBlock,
    ArrayBlock,
    BytesBlock,
)
from library.read_blocks.misc.value_validators import Eq
from library.spatial_edit import (
    BytesAt,
    MeshSpatialEditable,
    SpatialHandle,
    add_vector,
    polygon_unit_normal,
    unit_vector,
)

# NFS6 (Hot Pursuit 2) models (track compartments "compNN.o", "levelG.o", "trackg.o", "skyg.o", cars "car.o" etc.) are compiled
# EAGL (EA Graphics Library) models: 32-bit little-endian MIPS ELF relocatable object files. Everything lives in
# the ".data" section; named symbols point to the model parts, and relocations of ".data" are pointers between them.
# Symbols this module relies on:
#  - "__RenderMethod:::<name>" - a draw call. Word 0 points to the command list of its "__geoprimdatabuffer_*",
#    word 2 is relocated against "<microcode>__EAGLMicroCode" (the shader: NamedTexture, ShadowTexture,
#    BlendedOverlay, ...). Then go (count, pointer) pairs of shader parameters, incl. the textures
#    ("__EAGL::TAR:::*"), the vertex buffer and the index buffer with the real index count
#  - "__geoprimdatabuffer_*" - one word, followed by a command list. Command header word is (opcode << 16 | length
#    in words, including the header). Opcode 0x04 (tracks) or 0x4B (cars) declares a vertex buffer (args: 0, stride,
#    D3D FVF, -1, -1, pointer, vertex count, ...), opcode 0x07 draws an indexed triangle strip (args: primitive type, -1, -1, pointer to
#    16-bit indices, index count padded to even number), opcode 0x11 ends the list
#  - "__EAGL::TAR:::tar_NNNN_*" - texture reference. Bytes 4..8 are the name of the image in the FSH file: "track.fsh"
#    (in "persist.viv") for compartments, "level.fsh" for "levelG.o", "sky.fsh" for "skyg.o", "car.fsh" (wheels, in
#    "car.viv") or "skin" image of "skinNN.fsh" (paint, in "skin.viv") for cars
#  - "__Model:::<name>" - the model. Car models have geometry names ("ALPHA_OPAQUE_HOODShape",
#    "ALPHA_TRANS_WINShape~EASVehicleGlass", ...) of render methods "__GPRenderMethod_<name>_<i>" (`_eagl_geometry_names`).
#    Word 0xCC points to the draw list: two header commands, then (0xA000FFFF, render method + 0x30) per render method
#    in draw order (index order in "skyg.o")
#  - "skyg.o" ("__Model:::skyfs", textures of "sky.fsh" in the same "persist.viv") is the location's sky: NamedTexture
#    meshes around the origin (cloud cap, sky band, horizon ring; Medit, Parkland and Tropics also the sea below the
#    horizon), drawn alpha blended in index order around the camera, 12.4 below the eye (NFSHP2.exe 0x4387d0, see
#    `library/utils/nfs6_sky_to_spherical.py`). Tr.ini's "[strip]" / "[clouds]" / "[sun]" are not read by NFSHP2.exe
#  - "__Skeleton:::<name>", "__Bone:::<name>.<bone>" - car skeleton ("skeleton.o", `read_eagl_skeleton`)
# Vertex positions are in world (model) space, Y is up. Cars: X right, front at -Z (right-handed, a mirrored export
# shows the license plate text mirrored). Vertex format is D3D FVF: position, blend weight (cars, always 0), normal
# (cars, unit vectors in model space), diffuse color (BGRA) and 1..4 UV sets. UV set i belongs to texture n-1-i of the
# render method (n textures)

FVF_POSITION_MASK = 0xE
FVF_XYZ = 0x2
FVF_XYZB1 = 0x6
FVF_NORMAL = 0x10
FVF_DIFFUSE = 0x40
FVF_SPECULAR = 0x80

ELF_HEADER_SIZE = 52


class EaglSectionHeader(DeclarativeCompoundBlock):
    block_description = 'ELF32 section header'

    class Fields(DeclarativeCompoundBlock.Fields):
        name_offset = (IntegerBlock(length=4), {'description': 'Offset of section name in the section names table'})
        section_type = (
            IntegerBlock(length=4),
            {'description': '1: program data (".data"), 2: symbol table, 3: string table, 9: relocations'},
        )
        flags = (IntegerBlock(length=4), {'description': 'Section flags'})
        address = (IntegerBlock(length=4), {'description': 'Virtual address, always 0'})
        offset = (IntegerBlock(length=4), {'description': 'Offset of section data in the file'})
        size = (IntegerBlock(length=4), {'description': 'Size of section data in bytes'})
        link = (IntegerBlock(length=4), {'description': 'Index of related section (string table of symbol table)'})
        info = (
            IntegerBlock(length=4),
            {'description': 'Extra info (for relocations: index of the section the relocations apply to)'},
        )
        alignment = (IntegerBlock(length=4), {'description': 'Section alignment'})
        entry_size = (IntegerBlock(length=4), {'description': 'Size of table entry, if section is a table'})


@dataclass
class EaglMesh:
    name: str
    shader: str
    # texture names (aliases of FSH images), in render method order
    textures: List[str]
    vertices: List[Tuple[float, float, float]]
    # RGBA ints (0xRRGGBBAA), empty if vertex format has no diffuse color
    colors: List[int]
    uv_sets: List[List[Tuple[float, float]]]
    triangles: List[Tuple[int, int, int]] = field(default_factory=list)
    # normals (x, y, z) per vertex, empty if vertex format has none (cars have them)
    normals: List[Tuple[float, float, float]] = field(default_factory=list)
    # name of the model geometry, drawn by this render method ("ALPHA_OPAQUE_HOODShape", ...), if model has names
    geometry_name: Optional[str] = None
    # where the vertices are in the model's ".data" section: the first one's offset and the bytes per vertex; the
    # offsets in a vertex of its normal and of its first UV set, None for a vertex format without
    vertex_offset: int = 0
    vertex_stride: int = 0
    normal_offset: Optional[int] = None
    uv_offset: Optional[int] = None

    @property
    def main_texture_index(self) -> Optional[int]:
        """Index of the texture, which is drawn as base one. The first texture of "*Shadow*" shaders is a shadow
        map"""
        first = 1 if 'Shadow' in self.shader else 0
        return first if first < len(self.textures) else None

    @property
    def main_texture(self) -> Optional[str]:
        i = self.main_texture_index
        return self.textures[i] if i is not None else None

    @property
    def main_uv_set(self) -> Optional[int]:
        """Index of the UV set of the main texture, None without"""
        i = self.main_texture_index
        if i is None or not self.uv_sets:
            return None
        return max(0, min(len(self.uv_sets) - 1, len(self.textures) - 1 - i))

    @property
    def main_uvs(self) -> List[Tuple[float, float]]:
        i = self.main_uv_set
        return self.uv_sets[i] if i is not None else []


class _EaglElf:
    """Symbols and relocations of EAGL model ".data" section"""

    def __init__(self, data: dict):
        body = data['sections_data']
        headers = data['section_headers']

        def section_bytes(h):
            start = h['offset'] - ELF_HEADER_SIZE
            return body[start : start + h['size']]

        def string_at(table: bytes, offset: int) -> str:
            end = table.index(b'\0', offset)
            return table[offset:end].decode('latin-1')

        names = section_bytes(headers[data['section_names_index']])
        self.data_index = next(
            i for i, h in enumerate(headers) if h['section_type'] == 1 and string_at(names, h['name_offset']) == '.data'
        )
        self.data = section_bytes(headers[self.data_index])
        symtab_header = next(h for h in headers if h['section_type'] == 2)
        symtab = section_bytes(symtab_header)
        strtab = section_bytes(headers[symtab_header['link']])
        # (name, value, section index)
        self.symbols = []
        for i in range(len(symtab) // 16):
            name_offset, value, _, _, _, section_index = struct.unpack_from('<IIIBBH', symtab, 16 * i)
            self.symbols.append((string_at(strtab, name_offset), value, section_index))
        # offset in .data -> symbol
        self.relocations = {}
        for h in headers:
            if h['section_type'] == 9 and h['info'] == self.data_index:
                rel = section_bytes(h)
                for i in range(len(rel) // 8):
                    offset, info = struct.unpack_from('<II', rel, 8 * i)
                    self.relocations[offset] = self.symbols[info >> 8]
        self.data_symbols = {value: name for (name, value, idx) in self.symbols if idx == self.data_index and name}
        self.data_symbol_offsets = sorted(self.data_symbols)

    def u32(self, offset: int) -> int:
        return struct.unpack_from('<I', self.data, offset)[0]

    def pointer(self, offset: int) -> Optional[int]:
        """Target offset in .data of a relocated word, None if the word is not a pointer to .data"""
        symbol = self.relocations.get(offset)
        if symbol is None or symbol[2] != self.data_index:
            return None
        return self.u32(offset) + symbol[1]

    def symbol_end(self, offset: int) -> int:
        i = bisect_right(self.data_symbol_offsets, offset)
        return self.data_symbol_offsets[i] if i < len(self.data_symbol_offsets) else len(self.data)

    def commands(self, offset: int):
        while offset + 4 <= len(self.data):
            word = self.u32(offset)
            opcode, length = word >> 16, word & 0xFFFF
            if length == 0:
                return
            yield opcode, [self.u32(offset + 4 * i) for i in range(1, length)]
            if opcode == 0x11:
                return
            offset += 4 * length


def _vertex_layout(fvf: int) -> Tuple[Optional[int], Optional[int], Optional[int]]:
    """Offsets in a vertex of D3D vertex format `fvf`: of its normal, diffuse colour and first UV set (None: none).
    D3DFVF_XYZB1 (0x6)..D3DFVF_XYZB5 (0xE): the position is followed by 1..5 blend weights (car models: one, always 0)"""
    offset = 12 + 4 * max(0, ((fvf & FVF_POSITION_MASK) - FVF_XYZB1) // 2 + 1)
    normal = color = None
    if fvf & FVF_NORMAL:
        normal = offset
        offset += 12
    if fvf & FVF_DIFFUSE:
        color = offset
        offset += 4
    if fvf & FVF_SPECULAR:
        offset += 4
    return normal, color, offset if (fvf >> 8) & 0xF else None


def _decode_vertices(elf: _EaglElf, stride: int, fvf: int, pointer: int, count: int):
    normal, color, uv = _vertex_layout(fvf)
    vertices, normals, colors, uv_sets = [], [], [], [[] for _ in range((fvf >> 8) & 0xF)]
    for i in range(count):
        o = pointer + i * stride
        vertices.append(struct.unpack_from('<3f', elf.data, o))
        if normal is not None:
            normals.append(struct.unpack_from('<3f', elf.data, o + normal))
        if color is not None:
            b, g, r, a = elf.data[o + color : o + color + 4]
            colors.append(r << 24 | g << 16 | b << 8 | a)
        for k, uvs in enumerate(uv_sets):
            uvs.append(struct.unpack_from('<2f', elf.data, o + uv + 8 * k))
    return vertices, normals, colors, uv_sets


def _strip_to_triangles(indices: List[int], vertex_count: int) -> List[Tuple[int, int, int]]:
    triangles = []
    for i in range(len(indices) - 2):
        a, b, c = indices[i : i + 3]
        if a == b or b == c or a == c or max(a, b, c) >= vertex_count:
            continue
        triangles.append((b, a, c) if i % 2 else (a, b, c))
    return triangles


def _string_at(elf: _EaglElf, offset: int) -> Optional[str]:
    end = elf.data.find(b'\0', offset)
    return elf.data[offset:end].decode('latin-1') if end >= 0 else None


def _eagl_geometry_names(elf: _EaglElf) -> Dict[str, str]:
    """Render method symbol suffix ("<model>_<i>") -> geometry name. Car models ("__Model:::car") have the amount of
    geometries at offset 0x9C of the model and a pointer to the table of their name pointers at 0xA0, i-th geometry
    is drawn by render method "__GPRenderMethod_<model>_<i>". Geometry names end with "~<microcode>" if it is not
    the default one: "ALPHA_TRANS_WINShape~EASVehicleGlass"""
    names = {}
    for symbol, model, section_index in elf.symbols:
        if section_index != elf.data_index or not symbol.startswith('__Model:::') or '.' in symbol:
            continue
        model_name = symbol.split(':::')[-1]
        if model + 0xA4 > len(elf.data):
            continue
        count, table = elf.u32(model + 0x9C), elf.pointer(model + 0xA0)
        if table is None or not 0 < count <= 1024:
            continue
        for i in range(count):
            name_pointer = elf.pointer(table + 4 * i)
            name = _string_at(elf, name_pointer) if name_pointer is not None else None
            if not name:
                break
            names[f'{model_name}_{i}'] = name
    return names


def read_eagl_meshes(data: dict) -> List[EaglMesh]:
    """Meshes of EAGL model (`EaglModel` data), one per render method"""
    elf = _EaglElf(data)
    geometry_names = _eagl_geometry_names(elf)
    meshes = []
    for name, rm, section_index in elf.symbols:
        if section_index != elf.data_index or not name.startswith('__RenderMethod:::'):
            continue
        shader_symbol = elf.relocations.get(rm + 8)
        shader = shader_symbol[0].replace('__EAGLMicroCode', '') if shader_symbol else ''
        # pointers in render method: textures, vertex and index buffers. Each pointer is preceded by item count
        textures = []
        pointers = {}
        for o in range(rm, elf.symbol_end(rm), 4):
            target = elf.pointer(o)
            if target is None:
                continue
            target_name = elf.data_symbols.get(target, '')
            if target_name.startswith('__EAGL::TAR:::'):
                textures.append(elf.data[target + 4 : target + 8].decode('latin-1'))
            pointers.setdefault(target, elf.u32(o - 4))
        commands_start = elf.pointer(rm)
        if commands_start is None:
            continue
        mesh = None
        for opcode, args in elf.commands(commands_start):
            if opcode in (0x04, 0x4B) and len(args) >= 7:
                stride, fvf, pointer, count = args[1], args[2], args[5], args[6]
                vertices, normals, colors, uv_sets = _decode_vertices(elf, stride, fvf, pointer, count)
                normal_offset, _, uv_offset = _vertex_layout(fvf)
                mesh = EaglMesh(
                    name=name.split(':::')[-1],
                    shader=shader,
                    textures=textures,
                    vertices=vertices,
                    colors=colors,
                    uv_sets=uv_sets,
                    normals=normals,
                    geometry_name=geometry_names.get(name.split('__GPRenderMethod_')[-1]),
                    vertex_offset=pointer,
                    vertex_stride=stride,
                    normal_offset=normal_offset,
                    uv_offset=uv_offset,
                )
                meshes.append(mesh)
            elif opcode == 0x07 and len(args) >= 5 and mesh is not None:
                pointer, count = args[3], args[4]
                # index count in the command is padded to even number, render method has the real one
                real_count = pointers.get(pointer, count)
                if not 0 < real_count <= count:
                    real_count = count
                indices = struct.unpack_from(f'<{real_count}H', elf.data, pointer)
                mesh.triangles.extend(_strip_to_triangles(list(indices), len(mesh.vertices)))
    return meshes


def eagl_model_name(data: dict) -> Optional[str]:
    """Name of the model ("trackft", "skyfs", ...), from "__Model:::<name>" symbol"""
    elf = _EaglElf(data)
    return next((name.split(':::')[-1] for (name, _, _) in elf.symbols if name.startswith('__Model:::')), None)


def eagl_texture_file_name(alias: str) -> str:
    """Name of the PNG the exports give an FSH image of an EAGL model's textures ("textures/<name>.png")"""
    return re.sub(r'[^0-9A-Za-z-]', '-', alias.strip())


def is_eagl_car_model(meshes: List[EaglMesh]) -> bool:
    """NFS6 car models (car.o, carRigid.o etc.) are drawn with "EASVehicle*" microcodes"""
    return any(m.shader.startswith('EASVehicle') for m in meshes)


def _to_export(v, car: bool) -> List[float]:
    """Game axes (Y up) to the exports' ones: a car X right, Y forward, Z up (front at game -Z), the other models Y and
    Z swapped"""
    return [v[0], -v[2], v[1]] if car else [v[0], v[2], v[1]]


def _from_export(v, car: bool) -> Tuple[float, float, float]:
    return (v[0], v[2], -v[1]) if car else (v[0], v[2], v[1])


class _EaglMeshLayout:
    """The vertices and triangles of an EAGL model as the model editor edits them (`EaglMeshSpatialEditable`), read
    once per loaded model. A vertex is a place of a mesh: the vertex records of the mesh's buffer at one position
    (texture seams, hard edges and the two sides of a double-sided face have records of their own), grouped by the
    normal they have (a group per side or flat face; records of one smooth surface keep one normal). Positions,
    normals and texture coordinates are read from the bytes each time, the grouping stays as read"""

    def __init__(self, data: dict):
        elf = _EaglElf(data)
        self.meshes = read_eagl_meshes(data)
        self.car = is_eagl_car_model(self.meshes)
        # offset of ".data" in `sections_data`
        self.base = data['section_headers'][elf.data_index]['offset'] - ELF_HEADER_SIZE
        # per vertex: its mesh, its records (indices in the mesh's buffer) grouped by their normal
        self.vertex_mesh: List[int] = []
        self.normal_groups: List[List[List[int]]] = []
        # per mesh and record: its vertex and normal group
        self.record_vertex: List[List[int]] = []
        self.record_group: List[List[int]] = []
        # per mesh: the triangles using each record
        self.record_users: List[Counter] = []
        # per triangle of every mesh in order: (mesh, triangle in the mesh, vertices, records), corners in the export's
        # order; None for one with two corners at one place
        self.polygons: List[Optional[Tuple[int, int, Tuple[int, ...], Tuple[int, ...]]]] = []
        for i, mesh in enumerate(self.meshes):
            first = len(self.vertex_mesh)
            vertex_of = {}
            record_vertex = []
            for position in mesh.vertices:
                v = vertex_of.get(position)
                if v is None:
                    v = vertex_of[position] = len(self.vertex_mesh)
                    self.vertex_mesh.append(i)
                record_vertex.append(v)
            groups: List[Dict[Any, List[int]]] = [{} for _ in range(len(self.vertex_mesh) - first)]
            for r, v in enumerate(record_vertex):
                groups[v - first].setdefault(mesh.normals[r] if mesh.normals else None, []).append(r)
            record_group = [0] * len(mesh.vertices)
            for vertex_groups in groups:
                self.normal_groups.append(list(vertex_groups.values()))
                for k, records in enumerate(self.normal_groups[-1]):
                    for r in records:
                        record_group[r] = k
            self.record_vertex.append(record_vertex)
            self.record_group.append(record_group)
            self.record_users.append(Counter(r for t in mesh.triangles for r in t))
            for k, triangle in enumerate(mesh.triangles):
                records = tuple(triangle[::-1]) if self.car else tuple(triangle)
                vertices = tuple(record_vertex[r] for r in records)
                self.polygons.append((i, k, vertices, records) if len(set(vertices)) == 3 else None)

    def offset(self, mesh: int, record: int) -> int:
        """Offset of a vertex record in `sections_data`"""
        m = self.meshes[mesh]
        return self.base + m.vertex_offset + record * m.vertex_stride

    def records(self, vertex: int) -> List[int]:
        return [r for group in self.normal_groups[vertex] for r in group]


class EaglMeshSpatialEditable(MeshSpatialEditable):
    """Vertex, triangle and normal edits of an EAGL model (`EaglModel`, the model editor): a vertex is a place of a mesh
    (`_EaglMeshLayout`), a move writes every record there; a vertex keeps the normals of its groups of records (split
    normals); a triangle has the texture coordinates of its corners' records (the main texture's UV set, two floats).
    Every change is a `BytesAt` of `sections_data`. Export space: the axes of the export, `_to_export`; the handles'
    parts are the mesh indices of the exported mesh names ("mesh_<i>_<texture>", a car's "<lod>_<i>_<geometry>")"""

    mesh_has_normals = True

    def _layout(self, read_data) -> _EaglMeshLayout:
        cached = getattr(self, '_eagl_layout', None)
        if cached is None or cached[0] is not read_data:
            cached = self._eagl_layout = (read_data, _EaglMeshLayout(read_data))
        return cached[1]

    @staticmethod
    def _floats(read_data, offset: int, count: int = 3) -> Tuple[float, ...]:
        return struct.unpack_from(f'<{count}f', read_data['sections_data'], offset)

    def _position(self, read_data, layout: _EaglMeshLayout, vertex: int) -> List[float]:
        offset = layout.offset(layout.vertex_mesh[vertex], layout.normal_groups[vertex][0][0])
        return _to_export(self._floats(read_data, offset), layout.car)

    def _group_normals(self, read_data, layout: _EaglMeshLayout, vertex: int) -> Optional[List[List[float]]]:
        """The normal of each of the vertex's groups, None for a mesh without normals"""
        mesh = layout.vertex_mesh[vertex]
        normal = layout.meshes[mesh].normal_offset
        if normal is None:
            return None
        return [
            _to_export(self._floats(read_data, layout.offset(mesh, group[0]) + normal), layout.car)
            for group in layout.normal_groups[vertex]
        ]

    def _label(self, layout: _EaglMeshLayout, mesh: int) -> str:
        m = layout.meshes[mesh]
        name = (m.geometry_name or '').split('~')[0] or (f'texture {m.main_texture}' if m.main_texture else m.shader)
        return f'mesh {mesh} ({name})'

    def mesh_vertices(self, read_data) -> List[Optional[List[float]]]:
        layout = self._layout(read_data)
        return [self._position(read_data, layout, v) for v in range(len(layout.vertex_mesh))]

    def mesh_vertex_normals(self, read_data) -> List[Optional[List[float]]]:
        layout = self._layout(read_data)
        normals = [self._group_normals(read_data, layout, v) for v in range(len(layout.vertex_mesh))]
        return [n[0] if n else None for n in normals]

    def mesh_vertex_split_normals(self, read_data) -> Optional[List[Optional[List[List[float]]]]]:
        layout = self._layout(read_data)
        return [
            self._group_normals(read_data, layout, v) if len(layout.normal_groups[v]) > 1 else None
            for v in range(len(layout.vertex_mesh))
        ]

    def mesh_polygons(self, read_data) -> List[Optional[Dict[str, Any]]]:
        return [
            {'vertices': list(p[2]), 'two_sided': False} if p is not None else None
            for p in self._layout(read_data).polygons
        ]

    def mesh_vertex_values(self, read_data, index: int, position: List[float]) -> Dict[str, Any]:
        layout = self._layout(read_data)
        mesh, stored = layout.vertex_mesh[index], struct.pack('<3f', *_from_export(position, layout.car))
        return {'sections_data': [BytesAt(layout.offset(mesh, r), stored) for r in layout.records(index)]}

    def mesh_normal_values(self, read_data, index: int, normal: List[float]) -> Dict[str, Any]:
        return self.mesh_split_normal_values(
            read_data, index, [normal] * len(self._layout(read_data).normal_groups[index])
        )

    def mesh_split_normal_values(self, read_data, index: int, normals: List[Optional[List[float]]]) -> Dict[str, Any]:
        layout = self._layout(read_data)
        mesh = layout.vertex_mesh[index]
        normal_offset = layout.meshes[mesh].normal_offset
        if normal_offset is None:
            return {}
        patches = []
        for group, normal in zip(layout.normal_groups[index], normals):
            if normal is not None:
                stored = struct.pack('<3f', *_from_export(normal, layout.car))
                patches += [BytesAt(layout.offset(mesh, r) + normal_offset, stored) for r in group]
        return {'sections_data': patches} if patches else {}

    def mesh_auto_normals(self, read_data, vertices=None) -> Dict[int, List[Optional[List[float]]]]:
        """The normal of each group of a vertex's records: the mean of the unit normals of the triangles having a corner
        in the group (`MeshSpatialEditable.mesh_auto_normals` per group), so the hard edges and the two sides of a
        double-sided face keep normals of their own. A triangle's normal is that of the side its corners' normals face:
        the strips of some models wind both ways (the Dog actor's: 36 of its 216 triangles), drawn from both sides"""
        layout = self._layout(read_data)
        positions = self.mesh_vertices(read_data)
        wanted = None if vertices is None else set(vertices)
        sums: Dict[Tuple[int, int], List[float]] = {}
        for polygon in layout.polygons:
            if polygon is None or layout.meshes[polygon[0]].normal_offset is None:
                continue
            mesh, _, triangle_vertices, records = polygon
            normal = polygon_unit_normal([positions[v] for v in triangle_vertices])
            if normal is None:
                continue
            normal_offset = layout.meshes[mesh].normal_offset
            corners = [0.0, 0.0, 0.0]
            for r in records:
                add_vector(corners, self._floats(read_data, layout.offset(mesh, r) + normal_offset))
            if sum(a * b for a, b in zip(normal, _to_export(corners, layout.car))) < 0:
                normal = [-c for c in normal]
            for v, r in zip(triangle_vertices, records):
                if wanted is None or v in wanted:
                    add_vector(sums.setdefault((v, layout.record_group[mesh][r]), [0.0, 0.0, 0.0]), normal)
        normals: Dict[int, List[Optional[List[float]]]] = {}
        for (v, group), total in sums.items():
            unit = unit_vector(total)
            if unit is not None:
                normals.setdefault(v, [None] * len(layout.normal_groups[v]))[group] = unit
        return normals

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> SpatialHandle:
        if kind != 'vertex':
            return super().spatial_handle(read_data, kind, handle_id)
        # one vertex, not the whole mesh: a move of every vertex reads each one back
        layout = self._layout(read_data)
        index = int(handle_id)
        normals = self._group_normals(read_data, layout, index)
        return self._vertex_handle(
            read_data,
            index,
            self._position(read_data, layout, index),
            {index: normals[0] if normals else None},
            {index: normals if normals and len(normals) > 1 else None},
        )

    def mesh_vertex_part(self, read_data, index: int) -> Optional[str]:
        return str(self._layout(read_data).vertex_mesh[index])

    def mesh_polygon_part(self, read_data, index: int) -> Optional[str]:
        return str(self._layout(read_data).polygons[index][0])

    def mesh_vertex_label(self, read_data, index: int) -> str:
        layout = self._layout(read_data)
        records = sorted(layout.records(index))
        label = f'Vertex {records[0]} of {self._label(layout, layout.vertex_mesh[index])}'
        return label + (f', {len(records)} records' if len(records) > 1 else '')

    def mesh_polygon_label(self, read_data, index: int) -> str:
        mesh, triangle, _, _ = self._layout(read_data).polygons[index]
        return f'Triangle {triangle} of {self._label(self._layout(read_data), mesh)}'

    def mesh_polygon_uvs(self, read_data, index: int) -> Optional[List[Optional[Dict[str, Any]]]]:
        layout = self._layout(read_data)
        mesh, _, _, records = layout.polygons[index]
        m = layout.meshes[mesh]
        if m.uv_offset is None or m.main_uv_set is None:
            return None
        uvs = []
        for r in records:
            offset = layout.offset(mesh, r) + m.uv_offset + 8 * m.main_uv_set
            u, v = self._floats(read_data, offset, 2)
            uvs.append(
                {
                    'bytes_path': 'sections_data',
                    'offset': offset,
                    'u': u,
                    'v': v,
                    'shared': layout.record_users[mesh][r] > 1,
                }
            )
        return uvs

    def mesh_polygon_properties(self, read_data, index: int) -> Optional[Dict[str, Any]]:
        layout = self._layout(read_data)
        mesh = layout.polygons[index][0]
        m = layout.meshes[mesh]
        return {
            'mesh': mesh,
            'render_method': m.name,
            'geometry': m.geometry_name,
            'shader': m.shader,
            'texture': m.main_texture,
            'texture_file': eagl_texture_file_name(m.main_texture) if m.main_texture else None,
        }


class EaglModel(EaglMeshSpatialEditable, DeclarativeCompoundBlock):
    block_description = (
        'EAGL model, used by NFS6 for track compartments, sky, cars and other geometry. A 32-bit '
        'little-endian MIPS ELF relocatable object file with model data in ".data" section, where named symbols '
        'point to render methods, vertex/index buffers and texture references. Vertex buffers with a diffuse colour '
        '(Direct3D FVF): the export of a model which is no car gives the vertices these colours (the baked lighting '
        "of the track compartments and props, the sky's colours; OBJ `v` colours, GLB COLOR_0: RGBA / 255), a car "
        'only to its glass (the other car shaders compute the vertex colour from the lighting). A vertex record holds '
        'the position, normal and texture coordinates: a place of a mesh has a record per texture seam, hard edge and '
        'side of a double-sided face (the model editor moves them as one vertex)'
    )
    serializer = 'EaglModelSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        magic = (IntegerBlock(length=4, value_validator=Eq(0x464C457F)), {'description': 'ELF magic "\\x7fELF"'})
        file_class = (IntegerBlock(length=1), {'description': '1: 32-bit'})
        data_encoding = (IntegerBlock(length=1), {'description': '1: little-endian'})
        elf_version = (IntegerBlock(length=1), {'description': 'Always 1'})
        os_abi = (IntegerBlock(length=1), {'description': 'Always 0'})
        padding = (BytesBlock(length=8), {'usage': 'io,doc', 'description': 'Zeros'})
        object_type = (IntegerBlock(length=2), {'description': '1: relocatable object file'})
        machine = (IntegerBlock(length=2), {'description': '8: MIPS'})
        version = (IntegerBlock(length=4), {'description': 'Always 1'})
        entry = (IntegerBlock(length=4), {'description': 'Entry point, always 0'})
        program_headers_offset = (IntegerBlock(length=4), {'description': 'Always 0, no program headers'})
        section_headers_offset = (IntegerBlock(length=4), {'description': 'Offset of section headers table'})
        flags = (IntegerBlock(length=4), {'description': 'MIPS flags'})
        header_size = (IntegerBlock(length=2), {'description': 'Size of this header, 52'})
        program_header_size = (IntegerBlock(length=2), {'description': 'Always 0'})
        program_headers_count = (IntegerBlock(length=2), {'description': 'Always 0'})
        section_header_size = (IntegerBlock(length=2), {'description': 'Size of section header, 40'})
        section_headers_count = (IntegerBlock(length=2), {'description': 'Amount of sections'})
        section_names_index = (
            IntegerBlock(length=2),
            {'description': 'Index of the section with section names'},
        )
        sections_data = (
            BytesBlock(length=(lambda ctx: ctx.data('section_headers_offset') - 52, 'section_headers_offset - 52')),
            {
                'usage': 'io,doc',
                'description': 'Sections: ".data" with the model, ".shstrtab" and ".strtab" string tables, ".symtab" '
                'symbol table (16-byte records: name offset, value, size, info, other, section index) and '
                '".rel.data" relocations of ".data" (8-byte records: offset, symbol index << 8 | type)',
            },
        )
        section_headers = (
            ArrayBlock(child=EaglSectionHeader(), length='section_headers_count'),
            {'description': 'Section headers table'},
        )
        trailing_bytes = (
            BytesBlock(length=(REMAINING, 'up to end of file')),
            {
                'usage': 'io,doc',
                'description': 'Zeros after section headers, usually none. Car "skeleton.o" has 40 of them: a '
                'section header slot of absent relocations section',
            },
        )


@dataclass
class EaglBone:
    name: str
    # index of parent bone, -1 for the root
    parent: int
    # bind pose position in model space
    position: Tuple[float, float, float]


def read_eagl_skeleton(data: dict) -> List[EaglBone]:
    """Bones of EAGL skeleton (NFS6 car "skeleton.o"). "__Skeleton:::<name>" is followed by bone count at offset 8
    and 0x70-byte bone records at offset 0x10: scale (3 floats), parent index, rotation quaternion (x, y, z, w),
    local translation (3 floats), bone index, inverse bind pose matrix (4x4 floats, row vectors). Bone names are
    "__Bone:::<skeleton>.<name>" symbols with value 16 * bone index. Empty list if the model has no skeleton"""
    elf = _EaglElf(data)
    skeleton = next(
        (v for (name, v, idx) in elf.symbols if idx == elf.data_index and name.startswith('__Skeleton:::')), None
    )
    if skeleton is None:
        return []
    names = {
        v // 16: name.split(':::')[-1].split('.', 1)[-1]
        for (name, v, idx) in elf.symbols
        if idx == elf.data_index and name.startswith('__Bone:::')
    }
    count = elf.u32(skeleton + 8)
    bones = []
    for i in range(count):
        record = skeleton + 0x10 + 0x70 * i
        if record + 0x70 > len(elf.data):
            break
        parent = struct.unpack_from('<i', elf.data, record + 0xC)[0]
        m = struct.unpack_from('<16f', elf.data, record + 0x30)
        # inverse bind pose maps model space to bone space: p * R + t = 0 for the bone origin, so p = -t * R^T
        t = m[12:15]
        position = tuple(-sum(t[j] * m[4 * k + j] for j in range(3)) for k in range(3))
        bones.append(EaglBone(name=names.get(i, f'bone_{i}'), parent=parent, position=position))
    return bones
