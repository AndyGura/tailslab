import re
import struct
from bisect import bisect_right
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
    DummySpatialEditable,
    PerCallValue,
    VertexRecordLayout,
    VertexRecordSpatialEditable,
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
#    Word 0xCC points to the draw list: (0xA000FFFF, render method + 0x30) per render method in draw order (index order
#    in "skyg.o"), in groups of the model's states (`_eagl_draw_groups`)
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
    # the state group of the model's draw list drawing it ("opaque", "alpha2LOD"...: `_eagl_draw_groups`) and its place
    # in the draw list, None for a render method the list does not draw
    group: Optional[str] = None
    draw_order: Optional[int] = None
    # ScrollTexture: the texture coordinates' change per second (c17 of its vertex shader, `_eagl_scroll`)
    scroll: Optional[Tuple[float, float]] = None
    # where the texture references ("__EAGL::TAR:::*", bytes 4..8 the image's name) of `textures` are in ".data"
    texture_references: List[int] = field(default_factory=list)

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


def _eagl_draw_groups(elf: _EaglElf) -> Dict[int, Tuple[Optional[str], int]]:
    """Render method offset -> (state group, place in the draw list) of the models' draw lists. The model's states are
    named at 0xA0 (0x9C of them: "opaque", "opaqueLOD", "alpha1".."alpha5" and their "LOD" ones; some compartments
    have shape names besides, with no render method), their flags at 0xC4 (a word each, the flag its high half; the
    first word the draw list's own). The list (NFSHP2.exe's model draw 0x54e390) is a sequence of entries: (0xA000FFFF,
    render method + 0x30) draws a render method; (0xA00000<level>, 0, n) starts a group whose n words are skipped
    while its flag is off, the k-th group header having the k-th flag: the first one the whole list's, then one per
    state in name order. A track compartment (0x437870 / 0x437980) is drawn with only "opaqueLOD" on, then only
    "opaque", then the alpha states together; the LOD states only at the higher detail levels"""
    groups = {}
    for name, model, section_index in elf.symbols:
        if section_index != elf.data_index or not name.startswith('__Model:::') or model + 0xD0 > len(elf.data):
            continue
        count, table, draw_list = elf.u32(model + 0x9C), elf.pointer(model + 0xA0), elf.pointer(model + 0xCC)
        if draw_list is None or not 0 <= count <= 256:
            continue
        names = []
        for i in range(count if table is not None else 0):
            name_pointer = elf.pointer(table + 4 * i)
            names.append(_string_at(elf, name_pointer) if name_pointer is not None else None)
        offset, header, order, group = draw_list, 0, 0, None
        first = elf.u32(offset) & 0xFFFF
        while offset + 8 <= len(elf.data):
            word = elf.u32(offset)
            if word & 0xFFFF == 0xFFFF:
                render_method = elf.pointer(offset + 4)
                if render_method is not None:
                    groups.setdefault(render_method - 0x30, (group, order))
                    order += 1
                offset += 8
                continue
            if word >> 16 != 0xA000 or (header and word & 0xFFFF <= first):
                break
            group = names[header - 1] if 0 < header <= len(names) else None
            header += 1
            offset += 12
    return groups


def _eagl_scroll(elf: _EaglElf, render_method: int) -> Optional[Tuple[float, float]]:
    """The scroll of a ScrollTexture render method: its parameter before "gTimeFactor" (the frame counter / 60, set at
    0x4d0358), 4 floats of which x, y move the texture coordinates per second (`mad oT0, c17, c18.x, v2`)"""
    previous = None
    for o in range(render_method, elf.symbol_end(render_method), 4):
        symbol = elf.relocations.get(o)
        if symbol is not None and symbol[0].endswith('gTimeFactor'):
            if previous is None:
                return None
            x, y = struct.unpack_from('<2f', elf.data, previous)
            return x, y
        if elf.pointer(o) is not None:
            previous = elf.pointer(o)
    return None


def read_eagl_meshes(data: dict) -> List[EaglMesh]:
    """Meshes of EAGL model (`EaglModel` data), one per render method"""
    elf = _EaglElf(data)
    geometry_names = _eagl_geometry_names(elf)
    draw_groups = _eagl_draw_groups(elf)
    meshes = []
    for name, rm, section_index in elf.symbols:
        if section_index != elf.data_index or not name.startswith('__RenderMethod:::'):
            continue
        shader_symbol = elf.relocations.get(rm + 8)
        shader = shader_symbol[0].replace('__EAGLMicroCode', '') if shader_symbol else ''
        # pointers in render method: textures, vertex and index buffers. Each pointer is preceded by item count
        textures = []
        texture_references = []
        pointers = {}
        for o in range(rm, elf.symbol_end(rm), 4):
            target = elf.pointer(o)
            if target is None:
                continue
            target_name = elf.data_symbols.get(target, '')
            if target_name.startswith('__EAGL::TAR:::'):
                textures.append(elf.data[target + 4 : target + 8].decode('latin-1'))
                texture_references.append(target)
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
                    group=draw_groups.get(rm, (None, None))[0],
                    draw_order=draw_groups.get(rm, (None, None))[1],
                    scroll=_eagl_scroll(elf, rm) if shader == 'ScrollTexture' else None,
                    texture_references=texture_references,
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


def eagl_to_export(v) -> List[float]:
    """EAGL axes to the exports' (X right, Y forward, Z up): (x, -z, y), a turn about X. NFSHP2.exe's models are
    right-handed with Y up (a car's front at -Z, its left wheels and driver at -X; the lettering of the textures reads
    from outside), every one of them: cars, actors, the track's compartments, props and sky. The game's world (physics,
    camera, mesh.sim) is the models' with z negated (`Nfs6Persist_DrawSky` 0x4387d0). The game's triangles wind the
    other way round than the exports': they are reversed (`eagl_export_triangle`)"""
    return [v[0], -v[2], v[1]]


def eagl_from_export(v) -> Tuple[float, float, float]:
    """The EAGL position of an export one (`eagl_to_export`)"""
    return (v[0], v[2], -v[1])


def eagl_export_triangle(triangle) -> tuple:
    """A triangle of an EAGL model with its corners in the exports' order (`eagl_to_export`)"""
    return tuple(triangle[::-1])


class _EaglMeshLayout(VertexRecordLayout):
    """The vertices and triangles of an EAGL model as the model editor edits them (`EaglMeshSpatialEditable`): the
    records of each mesh's vertex buffer (`VertexRecordLayout`), the triangles in the export's corner order"""

    def __init__(self, data: dict):
        elf = _EaglElf(data)
        self.meshes = read_eagl_meshes(data)
        # offset of ".data" in `sections_data`
        self.base = data['section_headers'][elf.data_index]['offset'] - ELF_HEADER_SIZE
        super().__init__(
            [(mesh.vertices, mesh.normals, [eagl_export_triangle(t) for t in mesh.triangles]) for mesh in self.meshes]
        )

    def offset(self, mesh: int, record: int) -> int:
        """Offset of a vertex record in `sections_data`"""
        m = self.meshes[mesh]
        return self.base + m.vertex_offset + record * m.vertex_stride


class EaglMeshSpatialEditable(VertexRecordSpatialEditable):
    """Vertex, triangle and normal edits of an EAGL model (`EaglModel`, the model editor): a vertex is a place of a mesh
    (`_EaglMeshLayout`, `VertexRecordSpatialEditable`); a triangle has the texture coordinates of its corners' records
    (the main texture's UV set, two floats). Every change is a `BytesAt` of `sections_data`. Export space: the axes of
    the export, `eagl_to_export`; the handles' parts are the mesh indices of the exported mesh names
    ("mesh_<i>_<texture>", a car's "<lod>_<i>_<geometry>")"""

    # the model's resource, given before every spatial call (`spatial_edit_resource`): a track compartment's floor
    # follows its vertices (resources/eac/maps/nfs6_floor.py)
    _mesh_resource_id = PerCallValue()

    def spatial_edit_resource(self, resource_id: str, kind: str) -> str:
        self._mesh_resource_id = resource_id
        return super().spatial_edit_resource(resource_id, kind)

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict[Any, Any]:
        values = super().spatial_move(read_data, kind, handle_id, position, rotation)
        if kind != 'vertex' or not values or not self._mesh_resource_id:
            return values
        from library.utils.id import id_to_path
        from resources.eac.maps.nfs6_floor import compartment_floor_follows, is_compartment_model

        if not is_compartment_model(id_to_path(self._mesh_resource_id)):
            return values
        old = self.spatial_handle(read_data, 'vertex', handle_id)['position']
        return {**values, **compartment_floor_follows(self._mesh_resource_id, handle_id, old, position)}

    def record_layout(self, read_data) -> _EaglMeshLayout:
        return _EaglMeshLayout(read_data)

    @staticmethod
    def _floats(read_data, offset: int, count: int = 3) -> Tuple[float, ...]:
        return struct.unpack_from(f'<{count}f', read_data['sections_data'], offset)

    def record_position(self, read_data, mesh: int, record: int) -> List[float]:
        layout = self._layout(read_data)
        return eagl_to_export(self._floats(read_data, layout.offset(mesh, record)))

    def record_normal(self, read_data, mesh: int, record: int) -> Optional[List[float]]:
        layout = self._layout(read_data)
        normal = layout.meshes[mesh].normal_offset
        if normal is None:
            return None
        return eagl_to_export(self._floats(read_data, layout.offset(mesh, record) + normal))

    def record_position_values(self, read_data, mesh: int, records: List[int], position: List[float]) -> Dict[str, Any]:
        layout = self._layout(read_data)
        stored = struct.pack('<3f', *eagl_from_export(position))
        return {'sections_data': [BytesAt(layout.offset(mesh, r), stored) for r in records]}

    def record_normal_values(self, read_data, mesh: int, records: List[int], normal: List[float]) -> Dict[str, Any]:
        layout = self._layout(read_data)
        normal_offset = layout.meshes[mesh].normal_offset
        if normal_offset is None:
            return {}
        stored = struct.pack('<3f', *eagl_from_export(normal))
        return {'sections_data': [BytesAt(layout.offset(mesh, r) + normal_offset, stored) for r in records]}

    def _label(self, layout: _EaglMeshLayout, mesh: int) -> str:
        m = layout.meshes[mesh]
        name = (m.geometry_name or '').split('~')[0] or (f'texture {m.main_texture}' if m.main_texture else m.shader)
        return f'mesh {mesh} ({name})'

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

    def mesh_polygon_textures(self, read_data, indices: List[int], resource_id: str) -> List:
        # the main texture of the polygons' meshes, an image of the model's FSH (`find_eagl_texture_archive`: of its
        # archive, or of `NFS6_MODEL_TEXTURES`)
        from library.texture_refs import TextureRef
        from library.utils.id import join_id
        from serializers.geometries import find_eagl_texture_archive

        layout = self._layout(read_data)
        aliases = [layout.meshes[layout.polygons[i][0]].main_texture for i in indices]
        aliases = [x for x in dict.fromkeys(aliases) if x]
        if not aliases:
            return []

        def image_ref(name: str, archive, label: str) -> Optional[TextureRef]:
            if archive is None:
                return None
            fsh_id, _, fsh = archive
            names = [child['alias'] for child in fsh['children']]
            if name not in names:
                return None
            return TextureRef(label, join_id(fsh_id, 'children', str(names.index(name)), 'item', 'data'))

        archive = find_eagl_texture_archive(resource_id)
        refs = []
        for alias in aliases:
            ref = image_ref(alias, archive, alias)
            if ref is None and alias == 'skin':
                # a car's paint: the image "skin" of each skin's FSH (`find_nfs6_car_skins`, car00.fsh...)
                from serializers.geometries import find_nfs6_car_skins

                skins = [
                    image_ref('skin', skin, f'skin ({name})') for name, _, _, skin in find_nfs6_car_skins(resource_id)
                ]
                refs += [x for x in skins if x]
                if any(skins):
                    continue
            refs.append(ref or TextureRef(alias, missing="Not in the model's FSH"))
        return refs

    def texture_name_offset(self, read_data, index: int) -> Optional[int]:
        """Where the name of the main texture's reference of triangle `index`'s mesh is in `sections_data` (4 bytes:
        the image's alias in the model's FSH; every render method pointing to the reference draws that image), None
        for a mesh without textures"""
        layout = self._layout(read_data)
        m = layout.meshes[layout.polygons[index][0]]
        i = m.main_texture_index
        return layout.base + m.texture_references[i] + 4 if i is not None else None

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


@dataclass
class EaglBone:
    name: str
    # index of parent bone, -1 for the root
    parent: int
    # bind pose position in model space
    position: Tuple[float, float, float]


def _eagl_skeleton_records(elf: '_EaglElf') -> Tuple[Dict[int, str], List[int]]:
    """(bone names by bone index, offsets of the bone records in ".data") of the skeleton of an EAGL model, no records
    without one (`read_eagl_skeleton`)"""
    skeleton = next(
        (v for (name, v, idx) in elf.symbols if idx == elf.data_index and name.startswith('__Skeleton:::')), None
    )
    if skeleton is None:
        return {}, []
    names = {
        v // 16: name.split(':::')[-1].split('.', 1)[-1]
        for (name, v, idx) in elf.symbols
        if idx == elf.data_index and name.startswith('__Bone:::')
    }
    records = [skeleton + 0x10 + 0x70 * i for i in range(elf.u32(skeleton + 8))]
    return names, [r for r in records if r + 0x70 <= len(elf.data)]


def read_eagl_skeleton(data: dict) -> List[EaglBone]:
    """Bones of EAGL skeleton (NFS6 car "skeleton.o"). "__Skeleton:::<name>" is followed by bone count at offset 8
    and 0x70-byte bone records at offset 0x10: scale (3 floats), parent index, rotation quaternion (x, y, z, w),
    local translation (3 floats, in the parent's axes), bone index, inverse bind pose matrix (4x4 floats, row vectors).
    Bone names are "__Bone:::<skeleton>.<name>" symbols with value 16 * bone index. Empty list if the model has no
    skeleton"""
    elf = _EaglElf(data)
    names, records = _eagl_skeleton_records(elf)
    bones = []
    for i, record in enumerate(records):
        parent = struct.unpack_from('<i', elf.data, record + 0xC)[0]
        m = struct.unpack_from('<16f', elf.data, record + 0x30)
        # inverse bind pose maps model space to bone space: p * R + t = 0 for the bone origin, so p = -t * R^T
        t = m[12:15]
        position = tuple(-sum(t[j] * m[4 * k + j] for j in range(3)) for k in range(3))
        bones.append(EaglBone(name=names.get(i, f'bone_{i}'), parent=parent, position=position))
    return bones


# the bones of a car skeleton which are no dummies of the export: the root, the joints, the anchors of the damage chains
_EAGL_NON_DUMMY_BONE = re.compile(r'(Root|false_?root\d*|joint\d+|DAMAGE\d+)$', re.IGNORECASE)


def is_eagl_dummy_bone(name: str) -> bool:
    """Whether a car skeleton's bone is a dummy of the export (the lights, wheels, exhausts, the parts that open...)"""
    return not _EAGL_NON_DUMMY_BONE.match(name)


class EaglSkeletonSpatialEditable(DummySpatialEditable):
    """The dummies of an NFS6 car (`DummySpatialEditable`): the bones of its skeleton.o (an EAGL model of a skeleton
    without meshes) the export writes as dummies (`is_eagl_dummy_bone`), by name (vehicle.ini's light groups attach
    their glows to them by name), in the car's export axes. A car model's (car.o...) are those of the skeleton.o of its
    car.viv, else next to it (`spatial_edit_resource`); a model with meshes has none (an actor's skeleton skins them).
    A move changes the bone's local translation (in its parent's axes) and the translation of its inverse bind pose,
    and the inverse bind poses of the bones under it: they move along (the cop lights under "copjoint"), as the game's
    pose chains the local translations"""

    dummy_spatial_edit_description = (
        "Move the car's dummies, the bones of its skeleton.o: the lights (LIGHT_*, the glows of vehicle.ini's light "
        'groups), wheels, exhausts, the parts that open; a bone moves the bones under it along'
    )

    def spatial_edit_resource(self, resource_id: str, kind: str) -> str:
        if kind != 'dummy':
            return super().spatial_edit_resource(resource_id, kind)
        from serializers.geometries import nfs6_car_skeleton_id

        return nfs6_car_skeleton_id(resource_id) or resource_id

    def dummy_handles(self, read_data) -> List[Dict[str, Any]]:
        if read_eagl_meshes(read_data):
            return []
        return [
            {
                'id': bone.name,
                'chunk': 0,
                'position': eagl_to_export(bone.position),
                'rotation': None,
                'label': bone.name,
            }
            for bone in read_eagl_skeleton(read_data)
            if is_eagl_dummy_bone(bone.name)
        ]

    def dummy_values(self, read_data, handle_id: str, position: List[float]) -> Dict[str, Any]:
        elf = _EaglElf(read_data)
        _, records = _eagl_skeleton_records(elf)
        bones = read_eagl_skeleton(read_data)
        index = next(i for i, b in enumerate(bones) if b.name.lower() == handle_id.lower())
        delta = [a - b for a, b in zip(eagl_from_export(position), bones[index].position)]
        base = read_data['section_headers'][elf.data_index]['offset'] - ELF_HEADER_SIZE

        def rotation(i: int) -> Tuple[float, ...]:
            # the rows of the bone's inverse bind pose: model space to its axes; the root's parent: the model's axes
            return (
                struct.unpack_from('<16f', elf.data, records[i] + 0x30) if i >= 0 else (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
            )

        def turned(v: List[float], m) -> List[float]:
            return [sum(v[r] * m[4 * r + c] for r in range(3)) for c in range(3)]

        local = struct.unpack_from('<3f', elf.data, records[index] + 0x20)
        local_delta = turned(delta, rotation(bones[index].parent))
        patches = [
            BytesAt(base + records[index] + 0x20, struct.pack('<3f', *[a + b for a, b in zip(local, local_delta)]))
        ]
        moved = {index}
        for i, bone in enumerate(bones):
            if bone.parent in moved:
                moved.add(i)
        for i in sorted(moved):
            m = rotation(i)
            t = [a - b for a, b in zip(m[12:15], turned(delta, m))]
            patches.append(BytesAt(base + records[i] + 0x60, struct.pack('<3f', *t)))
        return {'sections_data': patches}


class EaglModel(EaglSkeletonSpatialEditable, EaglMeshSpatialEditable, DeclarativeCompoundBlock):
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
