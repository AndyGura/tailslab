import struct
from typing import Any, Dict, List, Optional

from library.read_blocks import (
    ArrayBlock,
    BytesBlock,
    DecimalBlock,
    DeclarativeCompoundBlock,
    FixedPointBlock,
    IntegerBlock,
    CountOf,
)
from library.read_blocks.misc.value_validators import Eq
from library.read_blocks.strings import UTF8Block
from library.spatial_edit import (
    BytesAt,
    VertexRecordLayout,
    VertexRecordSpatialEditable,
    moved_bounding_boxes,
)
from resources.eac.fields.misc import Point3D
from resources.blackbox.chunks import (
    ChunkBlock,
    chunk_rest,
    chunks_field,
    file_label,
    peek_sub_chunk_text,
    records_to_chunk_end,
)

# NFS Hot Pursuit 2 (PS2, Black Box) meshes ("solids"): loader SLUS_203.62 0x1036c8. Vertex data is a VIF code stream
# for the VU1 microprogram of the game (.vutext, uploaded at VU1 address 0): see `nfs6_ps2_mesh` in
# serializers/geometries.py for its layout


class Nfs6Ps2SolidPackHeader(ChunkBlock):
    block_description = 'Mesh pack header: path of the pack in the development tools'

    CHUNK_ID = 0x00034001

    class Fields(ChunkBlock.Fields):
        file_path = (
            UTF8Block(length='chunk_length'),
            {'description': 'Path of the pack, e.g. "TRACK11\\Pipeline\\Scenery\\eLabScenery0.bin"'},
        )


class Nfs6Ps2MeshHeader(ChunkBlock):
    block_description = (
        'Mesh header: id, name, amounts, bounding box and the transformation of the mesh in the modelling tool'
    )

    CHUNK_ID = 0x00034003
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        runtime_pointers = (
            BytesBlock(length=8),
            {'description': 'List links, written by the game when the mesh is loaded', 'is_unknown': True},
        )
        mesh_id = (
            IntegerBlock(length=4),
            {
                'description': 'Mesh id: Black Box hash of the name (`bin_hash`) in most meshes, used by scenery '
                'definitions'
            },
        )
        version = (IntegerBlock(length=4), {'description': 'Always 11', 'is_unknown': True})
        name = (UTF8Block(length=24), {'description': 'Mesh name, e.g. "TRN_SECTION50_CHOP1"'})
        unk_hash = (IntegerBlock(length=4), {'description': 'A hash in some meshes, else 0', 'is_unknown': True})
        unk_zero = (IntegerBlock(length=4, value_validator=Eq(0)), {'is_unknown': True})
        flags = (IntegerBlock(length=4), {'is_unknown': True})
        num_draw_groups = (
            IntegerBlock(length=2),
            {'description': 'Amount of draw groups (records of the draw groups chunk)'},
        )
        unk0 = (ArrayBlock(child=IntegerBlock(length=2), length=3), {'is_unknown': True})
        unk1 = (IntegerBlock(length=4, value_validator=Eq(0)), {'is_unknown': True})
        bounding_box_min = (Point3D(child=DecimalBlock(length=4)), {'description': 'Bounding box of the vertices'})
        pad0 = (IntegerBlock(length=4, value_validator=Eq(0)), {'description': 'Padding'})
        bounding_box_max = (Point3D(child=DecimalBlock(length=4)), {'description': 'Bounding box of the vertices'})
        pad1 = (IntegerBlock(length=4, value_validator=Eq(0)), {'description': 'Padding'})
        transform = (
            ArrayBlock(child=DecimalBlock(length=4), length=16),
            {
                'description': 'Transformation matrix 4x4, row by row, the position in the last row: where the mesh '
                'was in the modelling tool. Not used to draw it: scenery instances place meshes'
            },
        )
        unk4 = (BytesBlock(length=32), {'is_unknown': True})


class Nfs6Ps2MeshTextures(ChunkBlock):
    block_description = 'Textures of the mesh, referenced by index by draw groups'

    CHUNK_ID = 0x00034006

    class Fields(ChunkBlock.Fields):
        textures = (
            records_to_chunk_end(ArrayBlock(child=IntegerBlock(length=4), length=2), 8),
            {
                'description': 'Texture name hash (`name_hash` of the texture in a texture pack) and a value written '
                'by the game, per texture'
            },
        )


class Nfs6Ps2MeshDrawGroup(DeclarativeCompoundBlock):
    block_description = (
        'A run of VIF packets drawn with one texture: one call of the VU1 microprogram per '
        'packet, each packet a set of triangle strips of up to 40 vertices'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        texture_index = (IntegerBlock(length=4), {'description': 'Index of the texture in the textures chunk'})
        unk0 = (IntegerBlock(length=4), {'description': 'Always 0x80008000', 'is_unknown': True})
        data_offset = (
            IntegerBlock(length=4),
            {'description': 'Offset of the VIF packets in the VIF data (after its alignment filler)'},
        )
        num_qwords = (IntegerBlock(length=2), {'description': 'Length of the VIF packets in 16-byte units'})
        vu_flags = (
            IntegerBlock(length=2),
            {
                'description': 'The VIF ITOP value of the packets, bits of what the VU1 microprogram does (SLUS_203.62 '
                '.vutext 0x3d; 0x1c0: the camera ray reflected by the vertex normals first, 0x2c4): 0x80 lighting '
                '(0x333: the vertex colours become ambient + diffuse + specular of 3 directional lights from the '
                'vertex normals, scaled by the vertex colours, see `Nfs6Ps2LightingParameters`), 0x40 the specular '
                "pass of the tracks' roads (0xc3: the main pass's vertex alpha becomes paint_alpha + "
                '(paint_alpha_specular - paint_alpha) x the paint specular of light 0, the sun; the GIF tag 0x320 '
                'then draws the strips again with SPECULARFALLOFF of TEX<track>TRACK.BIN added by the destination '
                'alpha, View_UploadVuState 0x10ac50), 0x100 environment map pass (0x42b: every triangle drawn again '
                'with a sphere map of the reflection vector, added by an alpha from the material), 0x200 clipping '
                '(set by the game). 0x4000: the packets have vertex normals. The game removes 0x100 when environment '
                'maps are off and 0x1c0 for a mesh drawn without lights, skips draw groups with 0x400 in the normal '
                'draw (0x10dd58) and adds 4 for textures with `vertex_lit_env` set'
            },
        )
        bounding_box_min = (Point3D(child=DecimalBlock(length=4)), {'description': 'Bounding box of the vertices'})
        unk1 = (IntegerBlock(length=1), {'is_unknown': True})
        num_vertices = (IntegerBlock(length=1), {'description': 'Amount of vertices of all packets'})
        num_triangles = (IntegerBlock(length=1), {'description': 'Amount of triangles of all packets'})
        material_index = (
            IntegerBlock(length=1),
            {
                'description': 'Index of the lighting material in the lighting materials chunk of the mesh '
                '(0x3401D), 255: the material "Default"'
            },
        )
        bounding_box_max = (Point3D(child=DecimalBlock(length=4)), {'description': 'Bounding box of the vertices'})
        vu_flags_2 = (IntegerBlock(length=4), {'description': 'The same as `vu_flags`', 'is_unknown': True})
        unk3 = (BytesBlock(length=16), {'is_unknown': True})


class Nfs6Ps2MeshDrawGroups(ChunkBlock):
    block_description = 'Draw groups of the mesh'

    CHUNK_ID = 0x00034004
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        draw_groups = (
            records_to_chunk_end(Nfs6Ps2MeshDrawGroup(), 64),
            {'description': 'Draw groups'},
        )


class Nfs6Ps2MeshVifData(ChunkBlock):
    block_description = (
        'Vertex data: a VIF code stream (UNPACK commands, MSCAL starting the VU1 microprogram after every packet)'
    )

    CHUNK_ID = 0x00034005
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        data = (
            chunk_rest(),
            {'description': 'VIF codes and their data'},
        )


class Nfs6Ps2MeshLightingMaterials(ChunkBlock):
    block_description = (
        'Lighting materials of the mesh (`Nfs6Ps2LightingMaterial` of GLOBAL/GLOBALB), '
        'referenced by index by draw groups (`material_index`). Looked up by name hash when the mesh is loaded '
        '(SLUS_203.62 0x10c458), an unknown hash takes the material "Default"'
    )

    CHUNK_ID = 0x0003401D
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        materials = (
            records_to_chunk_end(ArrayBlock(child=IntegerBlock(length=4), length=2), 8),
            {
                'description': 'Material name hash (`bin_hash`, the `name_hash` of a lighting material) and a value '
                'written by the game (the material pointer), per material'
            },
        )


class _Nfs6Ps2MeshLayout(VertexRecordLayout):
    """The vertices and triangles of an NFS HP2 PS2 mesh as the model editor edits them (`Nfs6Ps2MeshSpatialEditable`):
    the vertex records of its VIF packets (`nfs6_ps2_mesh` with their offsets), the triangles in draw order"""

    def __init__(self, data: dict):
        import numpy as np

        from serializers.geometries import nfs6_ps2_mesh

        def index_of(chunk_id: int) -> Optional[int]:
            return next((i for i, x in enumerate(data['sub_chunks']) if x['data'].get('chunk_id') == chunk_id), None)

        self.vif_index = index_of(0x00034005)
        self.vif_path = f'sub_chunks/{self.vif_index}/data/data'
        self.header_path = f'sub_chunks/{index_of(0x00034003)}/data'
        self.draw_groups_path = f'sub_chunks/{index_of(0x00034004)}/data/draw_groups'
        self.mesh = nfs6_ps2_mesh(data, offsets=True)
        if self.mesh is None:
            super().__init__([])
            return
        super().__init__([(self.mesh.vertices, self.mesh.normals, self.mesh.triangles)])
        # 32-bit fields of the positions of every record, for the bounding boxes; -1 for a coordinate a record does not
        # store (0.0, as `record_position` reads it)
        self.position_fields = np.array(
            [[o // 4 if o is not None else -1 for o in x['position']] for x in self.mesh.vertex_offsets],
            dtype=np.int64,
        ).reshape(-1, 3)
        self.record_draw_groups = np.array(self.mesh.vertex_groups, dtype=np.int64)


class Nfs6Ps2MeshSpatialEditable(VertexRecordSpatialEditable):
    """Vertex, triangle and normal edits of an NFS HP2 PS2 mesh (`Nfs6Ps2Mesh`, the model editor): a vertex is a place
    of the mesh (`_Nfs6Ps2MeshLayout`, `VertexRecordSpatialEditable`); a move writes the 32-bit floats of its records
    and the bounding boxes of the mesh header and of the draw groups it is in (the extent of their vertices + 0.01 in
    99% of the meshes: their sides move with the extent);
    the normals are the signed bytes (127 = 1.0) of the draw groups with `vu_flags` 0x4000; a triangle has the texture
    coordinates of its corners' records (two floats, in the order "u, v" or "v, u": `order`). Every vertex value is a
    `BytesAt` of the VIF data. Export space: the mesh's own coordinates (`Nfs6Ps2MeshSerializer`); one mesh, the
    handles have no part"""

    def record_layout(self, read_data) -> _Nfs6Ps2MeshLayout:
        return _Nfs6Ps2MeshLayout(read_data)

    def _vif(self, read_data, layout: _Nfs6Ps2MeshLayout):
        return read_data['sub_chunks'][layout.vif_index]['data']['data']

    def _offsets(self, read_data, record: int) -> Dict[str, Any]:
        return self._layout(read_data).mesh.vertex_offsets[record]

    def record_position(self, read_data, mesh: int, record: int) -> List[float]:
        layout = self._layout(read_data)
        vif = self._vif(read_data, layout)
        return [
            struct.unpack_from('<f', vif, o)[0] if o is not None else 0.0
            for o in self._offsets(read_data, record)['position']
        ]

    def record_normal(self, read_data, mesh: int, record: int) -> Optional[List[float]]:
        offsets = self._offsets(read_data, record)['normal']
        if offsets is None or None in offsets:
            return None
        vif = self._vif(read_data, self._layout(read_data))
        return [struct.unpack_from('<b', vif, o)[0] / 127 for o in offsets]

    def record_position_values(self, read_data, mesh: int, records: List[int], position: List[float]) -> Dict[str, Any]:
        layout = self._layout(read_data)
        stored = [struct.pack('<f', c) for c in position]
        patches = [
            BytesAt(o, stored[c])
            for r in records
            for c, o in enumerate(self._offsets(read_data, r)['position'])
            if o is not None
        ]
        return {layout.vif_path: patches, **self._bounding_boxes(read_data, layout, records, position)}

    def _bounding_boxes(self, read_data, layout: _Nfs6Ps2MeshLayout, records: List[int], position) -> Dict[str, Any]:
        """The bounding boxes of the mesh header and of the draw groups of `records` with these records at `position`
        (`moved_bounding_boxes`)"""
        import numpy as np

        vif = self._vif(read_data, layout)
        fields = np.frombuffer(vif, dtype='<f4', count=len(vif) // 4)
        stored = layout.position_fields >= 0
        before = np.where(stored, fields[np.where(stored, layout.position_fields, 0)], 0.0).astype(np.float64)
        boxes = [(f'{layout.header_path}/bounding_box_min', f'{layout.header_path}/bounding_box_max', slice(None))]
        for group in sorted({int(layout.record_draw_groups[r]) for r in records}):
            path = f'{layout.draw_groups_path}/{group}'
            boxes.append((f'{path}/bounding_box_min', f'{path}/bounding_box_max', layout.record_draw_groups == group))
        return moved_bounding_boxes(read_data, before, records, position, boxes)

    def record_normal_values(self, read_data, mesh: int, records: List[int], normal: List[float]) -> Dict[str, Any]:
        stored = [struct.pack('<b', max(-127, min(127, round(c * 127)))) for c in normal]
        patches = []
        for r in records:
            offsets = self._offsets(read_data, r)['normal']
            if offsets is not None and None not in offsets:
                patches += [BytesAt(o, stored[c]) for c, o in enumerate(offsets)]
        return {self._layout(read_data).vif_path: patches} if patches else {}

    def mesh_vertex_part(self, read_data, index: int) -> Optional[str]:
        return None

    def mesh_polygon_part(self, read_data, index: int) -> Optional[str]:
        return None

    def _draw_group(self, layout: _Nfs6Ps2MeshLayout, record: int) -> int:
        return layout.mesh.vertex_groups[record]

    def mesh_vertex_label(self, read_data, index: int) -> str:
        layout = self._layout(read_data)
        records = sorted(layout.records(index))
        groups = sorted({self._draw_group(layout, r) for r in records})
        label = f'Vertex {records[0]} of draw group{"s" if len(groups) > 1 else ""} {", ".join(map(str, groups))}'
        return label + (f', {len(records)} records' if len(records) > 1 else '')

    def mesh_polygon_label(self, read_data, index: int) -> str:
        layout = self._layout(read_data)
        _, triangle, _, records = layout.polygons[index]
        return f'Triangle {triangle} of draw group {self._draw_group(layout, records[0])}'

    def mesh_polygon_uvs(self, read_data, index: int) -> Optional[List[Optional[Dict[str, Any]]]]:
        layout = self._layout(read_data)
        _, _, _, records = layout.polygons[index]
        vif = self._vif(read_data, layout)
        uvs = []
        for r in records:
            offset, order = self._offsets(read_data, r)['uv']
            if offset is None:
                uvs.append(None)
                continue
            a, b = struct.unpack_from('<2f', vif, offset)
            u, v = (a, b) if order == 'uv' else (b, a)
            uvs.append(
                {
                    'bytes_path': layout.vif_path,
                    'offset': offset,
                    'order': order,
                    'u': u,
                    'v': v,
                    'shared': layout.record_users[0][r] > 1,
                }
            )
        return uvs

    def mesh_polygon_properties(self, read_data, index: int) -> Optional[Dict[str, Any]]:
        layout = self._layout(read_data)
        group = self._draw_group(layout, layout.polygons[index][3][0])
        draw_group = layout.mesh.draw_groups[group]
        return {
            'draw_group': group,
            'texture_id': draw_group['texture_id'],
            'vu_flags': draw_group['vu_flags'],
            'material_hash': draw_group['material_hash'],
        }


class Nfs6Ps2Mesh(Nfs6Ps2MeshSpatialEditable, ChunkBlock):
    block_description = 'Mesh: header, textures, draw groups and VIF data'
    serializer = 'Nfs6Ps2MeshSerializer'

    CHUNK_ID = 0x80034002

    def peek_label(self, ctx):
        # the name of the header (`Nfs6Ps2MeshHeader`, aligned to 16 bytes: after 8 bytes, the id and the version)
        return peek_sub_chunk_text(ctx, [0x00034003], 16, 24, alignment=0x10)

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [
                Nfs6Ps2MeshHeader(),
                Nfs6Ps2MeshTextures(),
                Nfs6Ps2MeshDrawGroups(),
                Nfs6Ps2MeshVifData(),
                Nfs6Ps2MeshLightingMaterials(),
            ],
            'Child chunks. Unknown ones: 0x34007, 0x34012, 0x34011',
        )


class Nfs6Ps2SolidPack(ChunkBlock):
    block_description = 'Mesh pack (Black Box "solid list"): a header and meshes, found by their mesh id'
    serializer = 'Nfs6Ps2SolidPackSerializer'

    CHUNK_ID = 0x80034000

    def peek_label(self, ctx):
        # the file of the header's path: "eLabInGame"
        return file_label(peek_sub_chunk_text(ctx, [0x00034001]))

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field([Nfs6Ps2SolidPackHeader(), Nfs6Ps2Mesh()], 'Header and meshes')


class Nfs6Ps2LightingParameters(DeclarativeCompoundBlock):
    block_description = (
        'Lighting parameters of a material, turned into the 4 VU1 vectors of the draw by '
        'SLUS_203.62 0x116828. The VU1 lighting (.vutext 0x333, `vu_flags` 0x80) per vertex: colour = ambient + '
        'sum of the 3 lights of light colour * (diffuse * max(N.L, 0) + specular * S(max(R.L, 0.1))), times '
        '1 + (vertex colour - 255) * vertex_colors / 255, clamped to 0..255; N the vertex normal, L the direction '
        'to the light, R the camera ray reflected by N, S(d) = specular_scale * d ^ specular_exponent computed '
        'with the float bit pattern (bits(S) = bits(scale) + exponent * (bits(d) - bits(1.0)))'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        specular_exponent = (DecimalBlock(length=4), {'description': 'Exponent of the specular highlight'})
        specular_scale = (DecimalBlock(length=4), {'description': 'Scale of the specular highlight'})
        specular_exponent_factor = (DecimalBlock(length=4), {'description': 'Multiplies specular_exponent'})
        specular_scale_factor = (DecimalBlock(length=4), {'description': 'Multiplies specular_scale'})
        diffuse_color = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {'description': 'RGB multipliers of the light colours for the diffuse light'},
        )
        env_facing = (
            DecimalBlock(length=4),
            {
                'description': 'Environment map pass (`vu_flags` 0x100, .vutext 0x42b): its vertex alpha / 128 where '
                'the reflected camera ray comes back towards the camera, env_grazing where it goes away from it, '
                'linear in between (the z of the ray in the environment map view)'
            },
        )
        specular_color = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {'description': 'RGB multipliers of the light colours for the specular light'},
        )
        env_grazing = (DecimalBlock(length=4), {'description': 'See env_facing'})
        paint_specular_exponent = (
            DecimalBlock(length=4),
            {'description': 'Specular exponent instead of specular_exponent for a texture with `vertex_lit_env`'},
        )
        paint_specular_scale = (
            DecimalBlock(length=4),
            {'description': 'Specular scale instead of specular_scale for a texture with `vertex_lit_env`'},
        )
        paint_specular_exponent_factor = (DecimalBlock(length=4), {'description': 'Multiplies paint_specular_exponent'})
        paint_specular_scale_factor = (DecimalBlock(length=4), {'description': 'Multiplies paint_specular_scale'})
        paint_alpha = (
            DecimalBlock(length=4),
            {
                'description': 'Texture with `vertex_lit_env`: the lighting writes the vertex alpha paint_alpha + '
                '(paint_alpha_specular - paint_alpha) * the specular of the first light, which masks the environment '
                'map pass in a race (destination alpha)'
            },
        )
        paint_alpha_specular = (DecimalBlock(length=4), {'description': 'See paint_alpha'})
        vertex_colors = (
            DecimalBlock(length=4),
            {'description': 'How much the vertex colours scale the light: 1 fully, 0 not at all'},
        )
        unk = (BytesBlock(length=4), {'is_unknown': True})


class Nfs6Ps2LightingMaterial(DeclarativeCompoundBlock):
    block_description = (
        'Lighting material: two parameter sets, the front end one and the race one '
        '(SLUS_203.62 0x10a438 uploads the race set while a race is loaded, 0x169168)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        runtime_links = (BytesBlock(length=8), {'description': 'List links, written by the game', 'is_unknown': True})
        name_hash = (IntegerBlock(length=4), {'description': 'Black Box hash of the name (`bin_hash`)'})
        name = (UTF8Block(length=20), {'description': 'Material name, e.g. "RegPaintRed"'})
        frontend = (Nfs6Ps2LightingParameters(), {'description': 'Parameters in the front end (car showroom)'})
        race = (Nfs6Ps2LightingParameters(), {'description': 'Parameters in a race'})
        runtime_vu_vectors = (
            BytesBlock(length=128),
            {'description': 'The VU1 vectors of both sets, written by the game (0x1169f8)', 'is_unknown': True},
        )


class Nfs6Ps2LightingMaterials(ChunkBlock):
    block_description = (
        'Lighting materials (GLOBAL/GLOBALB, loader SLUS_203.62 0x114f38), found by name '
        'hash by the meshes (`Nfs6Ps2MeshLightingMaterials`)'
    )

    CHUNK_ID = 0x0003401E
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        unk = (BytesBlock(length=8), {'is_unknown': True})
        version = (IntegerBlock(length=4, value_validator=Eq(1)), {'description': 'Always 1, the game checks it'})
        num_materials = (
            IntegerBlock(length=4, programmatic_value=CountOf('materials')),
            {'description': 'Amount of materials'},
        )
        materials = (
            ArrayBlock(child=Nfs6Ps2LightingMaterial(), length='num_materials'),
            {'description': 'Materials'},
        )


# Collision volumes (chunk 0x80034020: car hulls "<model>_CV" in CARS/<car>/GEOMETRY, the props' in the track bundles,
# GLOBAL/INGAMEB's): V-Clip polyhedra as memory images, LoaderCollisionVolumes SLUS_203.62 0x218e10. The loader takes
# the sub-chunks five by five in this order, without checking their ids: the polyhedron, its vertices, edges, faces
# and Voronoi planes. Pointers between the features are indexes in the images (ConvertToPointers 0x1d3e68)


class Nfs6Ps2Polyhedron(ChunkBlock):
    block_description = (
        'A collision polyhedron (PipelinePolyhedron object, 0x60 bytes, used in place; '
        'PipelinePolyhedron::MemoryImageLoad). Its features are the next four sub-chunks'
    )

    CHUNK_ID = 0x00034021
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        list_node = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {
                'description': 'Written by the game: next and previous of the polyhedra list (0x331a18); leftover '
                'pointers in the files'
            },
        )
        owns_arrays = (
            IntegerBlock(length=4),
            {'description': '1 in the files: the arrays are its own (VCPolyhedron::Init 0x1d3148 / 0x1d3200)'},
        )
        debug_object = (IntegerBlock(length=4), {'description': 'Debug drawing object, 0 in the files'})
        counts = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=4),
            {
                'description': 'Amounts of vertices, edges, faces and Voronoi planes: the loader sets them from the '
                "sub-chunks' sizes (equal in the files)"
            },
        )
        maxima = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=4),
            {
                'description': "Room for vertices, edges, faces and planes: the tool's (200, 400, 100, 2400 for the "
                'cars); the loader sets them to the counts'
            },
        )
        pointers = (
            ArrayBlock(child=IntegerBlock(length=4), length=4),
            {'description': "Written by the game: the arrays' addresses; leftovers of the tool in the files"},
        )
        name_hash = (
            IntegerBlock(length=4),
            {
                'description': 'bStringHash of the name (h = -1, h = h x 33 + byte): FindPipelinePolyhedron 0x219078 '
                'finds a car\'s hull by it ("<model name>_CV", CarCollisionBody::CarCollisionBody 0x1d7e48)'
            },
        )
        name = (
            UTF8Block(length=32),
            {'description': 'Name, e.g. "CORVETTE_CV" (36 vertices, 102 edges, 68 triangles); not read by the game'},
        )
        cog_moved = (
            IntegerBlock(length=4),
            {
                'description': "0 in the files, 1 once moved by a car type's centre of gravity "
                '(PipelinePolyhedron::MoveCenterOfGravity 0x2190e0): car types sharing a model share its hull, moved '
                'by the first one'
            },
        )
        padding = (BytesBlock(length=8), {'description': 'Leftover bytes', 'is_unknown': True})


class Nfs6Ps2PolyhedronVertex(DeclarativeCompoundBlock):
    block_description = 'A vertex of a collision polyhedron (VCVertex, 0x14 bytes)'

    class Fields(DeclarativeCompoundBlock.Fields):
        feature_type = (IntegerBlock(length=1, is_signed=True), {'description': 'Feature type: 0, a vertex'})
        num_planes = (
            IntegerBlock(length=1, is_signed=True),
            {'description': 'Its Voronoi planes, one per edge at the vertex (VCVertex::SetVoronoiPlanes 0x1d2800)'},
        )
        unk = (IntegerBlock(length=2), {'description': 'Leftover bytes', 'is_unknown': True})
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': "Position in the model's coordinates (X forward, Y left, Z up), before the move by the "
                'centre of gravity'
            },
        )
        first_plane = (
            IntegerBlock(length=4, is_signed=True),
            {'description': 'Index of its first Voronoi plane; its num_planes planes follow it'},
        )


class Nfs6Ps2PolyhedronEdge(DeclarativeCompoundBlock):
    block_description = (
        'An edge of a collision polyhedron (VCEdge, 12 bytes). Its 4 Voronoi planes border '
        'its tail vertex, head vertex and its two faces'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        feature_type = (IntegerBlock(length=1, is_signed=True), {'description': 'Feature type: 1, an edge'})
        num_planes = (IntegerBlock(length=1, is_signed=True), {'description': 'Its Voronoi planes: 4'})
        direction = (
            Point3D(child=FixedPointBlock(length=2, fraction_bits=13, is_signed=True)),
            {'description': 'Unit direction, tail to head (stored x 8192, truncated: VCPolyhedron::NewEdge 0x1d3498)'},
        )
        first_plane = (
            IntegerBlock(length=4, is_signed=True),
            {'description': 'Index of its first Voronoi plane; its num_planes planes follow it'},
        )


class Nfs6Ps2PolyhedronFace(DeclarativeCompoundBlock):
    block_description = 'A face of a collision polyhedron (VCFace, 0x18 bytes)'

    class Fields(DeclarativeCompoundBlock.Fields):
        feature_type = (IntegerBlock(length=1, is_signed=True), {'description': 'Feature type: 2, a face'})
        num_planes = (
            IntegerBlock(length=1, is_signed=True),
            {'description': 'Its Voronoi planes, one per edge: 3 in every polyhedron of the files (triangles)'},
        )
        unk = (IntegerBlock(length=2), {'description': 'Leftover bytes', 'is_unknown': True})
        normal = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Outward unit normal (VCFace::Move 0x1d30a8)'},
        )
        d = (DecimalBlock(length=4), {'description': 'normal . p = d on the face'})
        first_plane = (
            IntegerBlock(length=4, is_signed=True),
            {'description': 'Index of its first Voronoi plane; its num_planes planes follow it'},
        )


class Nfs6Ps2PolyhedronPlane(DeclarativeCompoundBlock):
    block_description = (
        'A Voronoi plane of a feature of a collision polyhedron (VCVoronoiPlane, 0x18 '
        'bytes): the border of its region towards a neighbouring feature'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        unk = (IntegerBlock(length=4), {'description': 'Leftover bytes', 'is_unknown': True})
        normal = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': '(0, 0, 1) in the files: the game computes the planes after loading '
                '(SetVoronoiPlanes of the features)'
            },
        )
        d = (DecimalBlock(length=4), {'description': '0 in the files, computed as the normal'})
        neighbor = (
            IntegerBlock(length=4),
            {
                'description': 'The feature beyond the plane as a feature code: index << 4 | feature type (0 vertex, '
                '1 edge, 2 face), 0xffffffff none (VCPolyhedron::GetFeature 0x1d3c60)'
            },
        )


class Nfs6Ps2PolyhedronVertices(ChunkBlock):
    block_description = 'Vertices of a collision polyhedron'

    CHUNK_ID = 0x00034024
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        vertices = (records_to_chunk_end(Nfs6Ps2PolyhedronVertex(), 0x14), {'description': 'Vertices'})


class Nfs6Ps2PolyhedronEdges(ChunkBlock):
    block_description = 'Edges of a collision polyhedron'

    CHUNK_ID = 0x00034023
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        edges = (records_to_chunk_end(Nfs6Ps2PolyhedronEdge(), 0xC), {'description': 'Edges'})


class Nfs6Ps2PolyhedronFaces(ChunkBlock):
    block_description = 'Faces of a collision polyhedron'

    CHUNK_ID = 0x00034022
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        faces = (records_to_chunk_end(Nfs6Ps2PolyhedronFace(), 0x18), {'description': 'Faces'})


class Nfs6Ps2PolyhedronPlanes(ChunkBlock):
    block_description = 'Voronoi planes of a collision polyhedron, the planes of each feature one after the other'

    CHUNK_ID = 0x00034025
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        planes = (records_to_chunk_end(Nfs6Ps2PolyhedronPlane(), 0x18), {'description': 'Voronoi planes'})


class Nfs6Ps2CollisionVolumes(ChunkBlock):
    block_description = (
        'Collision volumes: convex polyhedra for V-Clip collision tests, five sub-chunks per '
        'polyhedron (LoaderCollisionVolumes SLUS_203.62 0x218e10). A car\'s GEOMETRY has its hull "<model>_CV"; '
        "the track bundles and GLOBAL/INGAMEB the props' (CS_BarrelA_L, CS_SMOKEBOMB...). Without a hull the "
        'game takes a box (RectPolyhedron)'
    )

    CHUNK_ID = 0x80034020

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [
                Nfs6Ps2Polyhedron(),
                Nfs6Ps2PolyhedronVertices(),
                Nfs6Ps2PolyhedronEdges(),
                Nfs6Ps2PolyhedronFaces(),
                Nfs6Ps2PolyhedronPlanes(),
            ],
            'For each polyhedron: the polyhedron, its vertices, edges, faces and Voronoi planes',
        )


class Nfs6Ps2PositionMarker(DeclarativeCompoundBlock):
    block_description = 'A named position on a car model (ePositionMarker, 32 bytes, used in place)'

    class Fields(DeclarativeCompoundBlock.Fields):
        list_node = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {
                'description': 'Written by the game: next and previous of the markers list (0x330d70, '
                'LoaderPositionMarkers SLUS_203.62 0x1a7e90); 11 and 11 in every file'
            },
        )
        name_hash = (
            IntegerBlock(length=4),
            {
                'description': 'What the marker is, a name hash (`bin_hash` of the name where it is known: '
                '"HEADLIGHT_LEFT", "BRAKELIGHT_LEFT", "EXHAUST", "ENGINE"...). CarRenderInfo::CreateCarLightFlares '
                '0x120360 makes a light flare of the markers 0xacec665c / 0x4ae7f96f (left / right headlight), '
                '0x7efcf06f / 0x5f09c5e2 / 0x34970013 (left / right / centre brake light), 0xbea9aee6 / 0x944e5339 '
                '(left / right reverse light), 0x1e4150b4 / 0xe662c161 / 0xb4348dba (red / blue / white siren '
                'light), "HEADLIGHT_LEFT" / "HEADLIGHT_RIGHT" (the headlights flashing with the siren)'
            },
        )
        owner_hash = (
            IntegerBlock(length=4),
            {
                'description': 'Name hash of the model ("911TURBO"): the car finds its markers by it '
                '(eFindPositionMarker 0x1a7f78)'
            },
        )
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'Position in the axes of the meshes (X forward, Y left, Z up). A light flare is drawn '
                'at it minus the translation of the body mesh "<model>_A" (the last row of its header transform, '
                "CarRenderInfo +0x30, 0x11e860): MCLAREN's is (0.151, -0.003, -0.488), the others' nearly 0"
            },
        )
        kind = (
            IntegerBlock(length=1),
            {
                'description': 'The flare type of a light marker (0 headlight, 1 brake light, 2 reverse light, 4..6 '
                'siren red, blue, white), 0 for the other markers. Not read by CreateCarLightFlares (it goes by the '
                'name hash)'
            },
        )
        direction = (
            IntegerBlock(length=1),
            {
                'description': 'The direction the light shines to, index into the table 0x2e01f8: 0 forward (+X), '
                '1 backward, 2 left (+Y), 3 right, 4 forward, 5 left. The flare is the brightest seen from there '
                '(eRenderLightFlare 0x1164f0)'
            },
        )
        unused = (IntegerBlock(length=2), {'description': '0 in every file'})


class Nfs6Ps2PositionMarkers(ChunkBlock):
    block_description = (
        'Position markers of a car model, the first chunk of its GEOMETRY (LoaderPositionMarkers SLUS_203.62 '
        '0x1a7e90): the lights (the flares, CarRenderInfo::CreateCarLightFlares 0x120360), the exhausts, the engine...'
    )

    CHUNK_ID = 0x00034013
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        markers = (records_to_chunk_end(Nfs6Ps2PositionMarker(), 32), {'description': 'Markers'})
