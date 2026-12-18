import functools
import math
import re
import struct
from io import SEEK_CUR
from typing import Any, Dict, List, Optional, Tuple

from library.context import ReadContext
from library.exceptions import BlockDefinitionException
from library.read_blocks import (
    DeclarativeCompoundBlock,
    IntegerBlock,
    BytesBlock,
    ArrayBlock,
    DelegateBlock,
    DecimalBlock,
    CompoundBlock,
    SizeOf,
)
from library.read_blocks.misc.value_validators import Eq, Or
from library.spatial_edit import (
    DummySpatialEditable,
    SpatialHandle,
    VertexRecordLayout,
    VertexRecordSpatialEditable,
    data_at_path,
    extent_moved_boxes,
    float32,
)
from library.read_blocks.strings import NullTerminatedUTF8Block, UTF8Block
from resources.eac.fields.misc import Point3D
from resources.blackbox.bitmaps.nfsu import NfsuStreamEntry
from resources.blackbox.chunks import (
    CHUNK_LENGTH_DESCRIPTION,
    ChunkBlock,
    ZeroChunk,
    chunk_length_field,
    chunk_payload_remaining,
    chunk_rest,
    chunks_field,
    elevens_field,
    file_label,
    is_name_bytes,
    peek_chunk_length,
    peek_chunk_payload,
    peek_sub_chunk_bytes,
    peek_sub_chunk_text,
    records_to_chunk_end,
    walk_chunks,
)


class NfsuVec3(DeclarativeCompoundBlock):
    block_description = 'A 3D vector padded to 16 bytes'

    class Fields(DeclarativeCompoundBlock.Fields):
        vector = (Point3D(child=DecimalBlock(length=4)), {'description': 'Vector components'})
        pad = (DecimalBlock(length=4, value_validator=Eq(0.0)), {'description': 'Padding, always 0'})


_HULL_RUNTIME = 'Run time slot (written by the game); leftovers of the tool in the files'


class NfsuCollisionHull(ChunkBlock):
    block_description = (
        "A collision hull's header (CollisionHull, the GJK shape of type 1, 0x58 bytes used in place by Speed1.exe: "
        'CollisionHull_Loader 0x472b00 links it into the hull list 0x779bd8 and fills its run time slots, the unloader '
        '0x472c00 takes it out; a run time copy is 0x60 bytes): a convex shape for the GJK collisions given by its '
        'vertices (the next chunk, 0x39201) and their neighbours (0x39202), searched by hill climbing (Support '
        '0x472f30). Looked up by `name_hash` (CollisionHull_Find): a car\'s hull is "<model>_CV" (CarCollisionBody '
        '0x469b00, 0x57f020: `NfsuCarTypeInfo.base_model_name` + "_CV"; the first in the list when several have the '
        'name: CIVIC holds two CIVIC_CV hulls, of 50 and 46 vertices, and the first one is used). A body kit part may '
        "name another hull: its attribute CV holds the hull's name hash (CarPart_GetAttribute 0x57cc70; the kit "
        'hulls LANCER_W01_CV .. _W04_CV, PEUGOT_W01_CV .. _W04_CV). A car without a hull is a box (-2.217, -0.971, '
        '-0.2)..(2.165, 0.971, 0.624) (CollisionBox_ctor 0x473ca0). Racers 37..55 vertices, 168..282 adjacency '
        'entries, 1..16 inner vertices; traffic boxes 8 (NFSU2: 16)'
    )

    CHUNK_ID = 0x00039200
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': _HULL_RUNTIME + ': links of the hull list (the loader appends it; 3, 3 in the files)'},
        )
        support_function = (
            IntegerBlock(length=4),
            {'description': _HULL_RUNTIME + ": the shape's Support function (the loader writes 0x472f30)"},
        )
        vertex_function = (
            IntegerBlock(length=4),
            {'description': _HULL_RUNTIME + ": the shape's GetVertex function (the loader writes 0x472ee0)"},
        )
        shape_type = (
            IntegerBlock(length=4),
            {
                'description': 'Kind of collision shape: 1 a hull, in every file and written again by the loader (the '
                'others are made by the game: 2 wafer, 3 box, 4 point)'
            },
        )
        num_vertices = (
            IntegerBlock(length=4),
            {
                'description': 'Amount of vertices: the loader writes it again from the size of the 0x39201 chunk '
                '(its aligned data / 0x30, truncated to 16 bits); every file holds that value'
            },
        )
        name_hash = (
            IntegerBlock(length=4),
            {'description': 'bStringHash of `name` (h = -1, h = h x 33 + byte): the key the hull is looked up by'},
        )
        name = (
            UTF8Block(length=32),
            {
                'description': 'Name, e.g. "350Z_CV", NUL padded; not read by the code (CollisionHull_Copy copies '
                '+0x1c..+0x37)'
            },
        )
        num_adjacency = (
            IntegerBlock(length=2),
            {
                'description': 'Amount of entries of the adjacency (0x39202): the loader writes it again from that '
                "chunk's size (its aligned data / 2); every file holds that value"
            },
        )
        centred = (
            IntegerBlock(length=1),
            {
                'description': 'Run time slot: 1 while the hull is centred (CollisionHull_Center 0x472e40, Uncenter '
                '0x472ea0: the vertices of a non-traffic car are centred at load); 0 in every file'
            },
        )
        unk = (BytesBlock(length=1), {'description': 'Leftover byte of the tool, not read'})
        centre = (
            BytesBlock(length=16),
            {'description': _HULL_RUNTIME + ': the point CollisionHull_Center subtracts (vec3 + pad)'},
        )
        adjacency_pointer = (
            IntegerBlock(length=4),
            {'description': _HULL_RUNTIME + ': the loader points it at the adjacency (0x39202 aligned data)'},
        )
        vertices_pointer = (
            IntegerBlock(length=4),
            {'description': _HULL_RUNTIME + ': the loader points it at the vertices (0x39201 aligned data)'},
        )

    def matches_chunk(self, ctx) -> bool:
        start = ctx.buffer.tell() + 8
        return peek_chunk_length(ctx) - (-start % 0x10) == 0x58


class NfsuCollisionHullVertex(DeclarativeCompoundBlock):
    block_description = (
        'A vertex of a collision hull (GJKVertex, 0x30 bytes; read by GetVertex 0x472ee0 and Support 0x472f30)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': _HULL_RUNTIME + ": links of the support function's work queue (3, 3 in the files)"},
        )
        num_neighbours = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'Amount of its neighbours in the adjacency; 0: an inner vertex, never reached by the '
                'hill climbing'
            },
        )
        first_neighbour = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'First of its neighbours in the adjacency (0x39202)'},
        )
        index = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': "Its own index, copied into the GJK simplex as the support point's id (0 on the inner "
                'vertices)'
            },
        )
        visit_stamp = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'Run time slot: the visit stamp of a Support call ((QueryPerformanceCounter >> n) + '
                'bRandom % 0xffff), 0 in the files'
            },
        )
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': "Position in the car's coordinates (X forward, Y left, Z up), m, before the centring "
                '(BuildBoundingVolumes 0x468a50)'
            },
        )
        position_w = (DecimalBlock(length=4), {'description': '0 in every file'})
        cached_dot = (
            BytesBlock(length=4),
            {'description': _HULL_RUNTIME + ': the dot product of the current Support call (float)'},
        )
        unused = (BytesBlock(length=12), {'description': 'Not read; leftovers of the tool in some files'})


class NfsuCollisionHullVertices(ChunkBlock):
    block_description = 'Vertices of the collision hull of the previous 0x39200 chunk, from its 16-aligned data'

    CHUNK_ID = 0x00039201
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        vertices = (records_to_chunk_end(NfsuCollisionHullVertex(), 0x30), {'description': 'Vertices'})

    def matches_chunk(self, ctx) -> bool:
        start = ctx.buffer.tell() + 8
        return (peek_chunk_length(ctx) - (-start % 0x10)) % 0x30 == 0


class NfsuCollisionHullAdjacency(ChunkBlock):
    block_description = (
        "Neighbours of the vertices of the collision hull of the previous 0x39200 chunk (the convex hull's edge graph), "
        "from its 16-aligned data: vertex i's are the indexes at its `first_neighbour` .. + `num_neighbours` "
        '(symmetric: every neighbour lists it back)'
    )

    CHUNK_ID = 0x00039202
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        neighbours = (
            records_to_chunk_end(IntegerBlock(length=2, is_signed=True), 2),
            {'description': 'Vertex indexes'},
        )

    def matches_chunk(self, ctx) -> bool:
        start = ctx.buffer.tell() + 8
        return (peek_chunk_length(ctx) - (-start % 0x10)) % 2 == 0


class Chunk80034020(ChunkBlock):
    block_description = (
        "Collision hulls stored after a geometry pack, loaded with it (car GEOMETRY.BIN; the smokeable props' hulls of "
        'INGAMEB.BUN and the city bundles): per hull its header 0x39200, vertices 0x39201 and adjacency 0x39202, each '
        'used from its first 16-aligned address ((chunk + 0x17) & ~0xf: the files keep them at offsets where that lands '
        'on the data). Speed1.exe CollisionHull_Loader 0x472b00 (chunk loader table 0x7007e0) takes nothing but such '
        'triplets: any other sub-chunk stops its walk for good (it loops for ever). NFSU2 has the same'
    )

    CHUNK_ID = 0x80_03_40_20

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [NfsuCollisionHull(), NfsuCollisionHullVertices(), NfsuCollisionHullAdjacency()],
            'Per hull: header, vertices, adjacency',
        )


# the effect (fx\*.efx) NFSU draws a mesh with, by the bits of its flags (Speed1.exe 0x40c890, table 0x701440): the
# first bit set picks it, none: "world"
NFSU_MESH_EFFECT_BITS = [(0x1, 'worldbone'), (0x40, 'worldreflect'), (0x80, 'car')]


def nfsu_mesh_effect(flags: int) -> str:
    """The effect NFSU draws a mesh of these flags (`NfsuMeshChunk.flags`) with: "world" (texture x vertex colour x 2),
    "worldreflect" (plus the mirrored scene by the vertex and texture alphas: wet roads), "worldbone" (skinned, lit),
    "car" (lit by the car lighting)"""
    return next((effect for bit, effect in NFSU_MESH_EFFECT_BITS if flags & bit), 'world')


_RUNTIME = 'Run time slot (written by the game at load), 0 in the files'


class NfsuMeshChunk(ChunkBlock):
    block_description = (
        "Mesh info chunk: the mesh's flags (its effect) and amounts of materials, faces and vertices, used to read "
        'the faces and vertices chunks of the same mesh data container. NFSU (Speed1.exe 0x40c690) and NFSU2 '
        "(speed2.exe 0x5cc280) use it in place as the mesh's run time record"
    )

    CHUNK_ID = 0x00_13_49_00
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        list_links = (
            ArrayBlock(child=IntegerBlock(length=4, value_validator=Eq(0)), length=2),
            {'description': 'Run time slots: links of the list of loaded meshes (0x78bc40), 0 in the files'},
        )
        unk0 = (IntegerBlock(length=4), {'description': '16 in every NFSU file', 'is_unknown': True})
        flags = (
            IntegerBlock(length=4),
            {
                'description': 'Effect and vertex layout of the mesh (Speed1.exe 0x40c890, table 0x701440; speed2.exe '
                '0x5c58a0, table 0x800464: the first bit set picks the effect): 0x1 "worldbone" (60-byte skinned '
                'vertices: the crowds), 0x40 '
                '"worldreflect" (24-byte vertices, the scene mirrored on it: roads), 0x80 "car" (36-byte vertices with '
                'normals, lit), none of them "world" (24-byte vertices: texture x vertex colour x 2). Other bits '
                "(0x100, 0x1000, 0x4000, 0x8000) are the materials' flags (`NfsuMeshMaterial.flags`), the OR of "
                'them in 72 % of the meshes'
            },
        )
        materials_amount = (
            IntegerBlock(length=4),
            {'description': 'Amount of materials (`NfsuMeshMaterial`) of the materials chunk'},
        )
        materials_pointer = (
            IntegerBlock(length=4, value_validator=Eq(0)),
            {'description': _RUNTIME + ': the materials'},
        )
        faces_pointer = (IntegerBlock(length=4, value_validator=Eq(0)), {'description': _RUNTIME + ': the faces'})
        faces_size = (
            IntegerBlock(length=4, value_validator=Eq(0)),
            {'description': _RUNTIME + ': the size of the faces in bytes'},
        )
        index_buffer = (
            IntegerBlock(length=4, value_validator=Eq(0)),
            {'description': _RUNTIME + ': the Direct3D index buffer made of the faces'},
        )
        faces_amount = (IntegerBlock(length=4), {'description': 'Amount of faces (triangles) of the mesh'})
        vertices_pointer = (IntegerBlock(length=4, value_validator=Eq(0)), {'description': _RUNTIME + ': the vertices'})
        vertex_buffer = (
            IntegerBlock(length=4, value_validator=Eq(0)),
            {'description': _RUNTIME + ': the Direct3D vertex buffer made of the vertices'},
        )
        vertices_size = (
            IntegerBlock(length=4, value_validator=Eq(0)),
            {'description': _RUNTIME + ': the size of the vertices in bytes'},
        )
        vertex_amount = (IntegerBlock(length=4), {'description': 'Amount of vertices of the mesh'})
        unk_y = (
            IntegerBlock(length=4, value_validator=Eq(0)),
            {'description': _RUNTIME + " (NFSU2: the effect remap table of the mesh's draw)"},
        )
        unk_z = (IntegerBlock(length=4, value_validator=Eq(0)), {'description': _RUNTIME + ' (NFSU2: the effect)'})
        unk_tail = (
            records_to_chunk_end(IntegerBlock(length=4, value_validator=Eq(0)), 4, '0 in NFSU, 1 in NFSU2'),
            {
                'description': 'NFSU2 only, ' + _RUNTIME + ': set to 1 at every draw (speed2.exe 0x5cf420); NFSU2 '
                'creates the vertex buffer of a mesh at its first draw in the front end'
            },
        )


class NfsuMeshFacesChunk(ChunkBlock):
    block_description = (
        'Mesh faces: a triangle list. Amount of faces is defined by the mesh info chunk '
        '(the first chunk of the same mesh data container)'
    )

    CHUNK_ID = 0x00_13_4B_03
    ALIGNMENT = 0x10
    CHECK_ELEVENS = True

    class Fields(ChunkBlock.Fields):
        faces = (
            ArrayBlock(child=ArrayBlock(child=IntegerBlock(length=2), length=3), length='../0/data/faces_amount'),
            {'description': 'Triangles: 3 vertex indexes each, pointing to the vertices chunk of the same mesh'},
        )
        padding = (chunk_rest(), {'description': 'Padding to the end of the chunk'})


_VERTEX_COLOR_DESCRIPTION = (
    'Vertex colour, 32-bit ARGB (Direct3D D3DCOLOR: bytes B, G, R, A): world meshes the baked lighting, car meshes '
    'mostly white with black or grey parts (NFSU: whole parts black, such as engines, brake lights and mirrors, and '
    "odd colours such as 0xff99105f). NFSU's world effects (fx\\world.efx, worldreflect, worldheadlight) draw texel x "
    "colour x 2, alpha too; the car and worldbone effects do not read it (lit by the scene's spherical harmonics). "
    'Exported as the vertex colours of the track and car models (OBJ `v` colours, GLB COLOR_0: RGBA / 255)'
)


class NfsuVertex(DeclarativeCompoundBlock):
    block_description = (
        "A mesh vertex with normal (36 bytes): the vertex declaration of NFSU's car effect (Speed1.exe table 0x7010c0: "
        'position, normal, D3DCOLOR, texture coordinates), meshes of flag 0x80'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (Point3D(child=DecimalBlock(length=4)), {'description': 'Vertex position'})
        normal = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Vertex normal: the car effect lights the vertex by it (spherical harmonics, reflection)'},
        )
        color = (IntegerBlock(length=4), {'description': _VERTEX_COLOR_DESCRIPTION})
        u = (DecimalBlock(length=4), {'description': 'U texture coordinate'})
        v = (DecimalBlock(length=4), {'description': 'V texture coordinate'})


class NfsuVertexNoNormal(DeclarativeCompoundBlock):
    block_description = (
        "A mesh vertex without normal (24 bytes): the vertex declaration of NFSU's world effects (Speed1.exe table "
        '0x7010c0: position, D3DCOLOR, texture coordinates), the meshes of the world (scenery, props) and a few car '
        'meshes (e.g. SUPRA_STYLE02_HEADLIGHT_C)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (Point3D(child=DecimalBlock(length=4)), {'description': 'Vertex position'})
        color = (IntegerBlock(length=4), {'description': _VERTEX_COLOR_DESCRIPTION})
        u = (DecimalBlock(length=4), {'description': 'U texture coordinate'})
        v = (DecimalBlock(length=4), {'description': 'V texture coordinate'})


class NfsuVertexSkinned(DeclarativeCompoundBlock):
    block_description = (
        "A mesh vertex with normal and skinning data (60 bytes): the vertex declaration of NFSU's worldbone effect "
        '(Speed1.exe table 0x7010c0), meshes of flag 0x1 (the crowds, CROWD_*)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (Point3D(child=DecimalBlock(length=4)), {'description': 'Vertex position'})
        normal = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': "Vertex normal, turned by the first bone's matrix and lit (spherical harmonics)"},
        )
        color = (IntegerBlock(length=4), {'description': _VERTEX_COLOR_DESCRIPTION})
        u = (DecimalBlock(length=4), {'description': 'U texture coordinate'})
        v = (DecimalBlock(length=4), {'description': 'V texture coordinate'})
        blend_weights = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'Weights of the three bones (fx\\worldbone.efx: position = sum of the bone matrix x position x weight)'
            },
        )
        blend_indices = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Indexes of the three bones into the 16 bone matrices of the draw, stored as floats'},
        )


# Size in bytes of each vertex layout, in the order of MeshVerticesChunk.Fields.vertices possible blocks
_NFSU_VERTEX_SIZES = [36, 24, 60]


def _vertex_layout_index(ctx):
    # The vertex layout is not stored explicitly (or not found yet): it is the vertex size that fills the payload
    # after the alignment filler. Raw bytes (the last choice) if there are no vertices, or the size is not known
    vertex_amount = ctx.data('../0/data/vertex_amount')
    payload_length = chunk_payload_remaining(ctx)
    for i, size in enumerate(_NFSU_VERTEX_SIZES):
        if vertex_amount and payload_length == vertex_amount * size:
            return i
    return len(_NFSU_VERTEX_SIZES)


class MeshVerticesChunk(ChunkBlock):
    block_description = (
        'Mesh vertices. Amount of vertices is defined by the mesh info chunk (the first chunk of the same mesh data '
        "container). The layout is the vertex declaration of the mesh's effect (`NfsuMeshChunk.flags`): 36 bytes for "
        '"car", 24 for the world effects, 60 for "worldbone"; read by the size that fills the chunk (every NFSU mesh '
        'agrees with its flags)'
    )

    CHUNK_ID = 0x00_13_4B_01
    ALIGNMENT = 0x80
    CHECK_ELEVENS = True

    class Fields(ChunkBlock.Fields):
        vertices = (
            DelegateBlock(
                possible_blocks=[
                    ArrayBlock(child=NfsuVertex(), length='../0/data/vertex_amount'),
                    ArrayBlock(child=NfsuVertexNoNormal(), length='../0/data/vertex_amount'),
                    ArrayBlock(child=NfsuVertexSkinned(), length='../0/data/vertex_amount'),
                    chunk_rest(),
                ],
                choice_index=(lambda ctx, **_: _vertex_layout_index(ctx), 'depends on chunk_length'),
            ),
            {
                'description': 'Vertices: 36-byte vertices with normal (car effect), 24-byte vertices without normal '
                '(world effects) or 60-byte vertices with normal and skinning data (worldbone), whichever fills the '
                'chunk. Raw bytes if the mesh has no vertices. NFSU copies them into a Direct3D vertex buffer at load '
                '(Speed1.exe 0x40c690)'
            },
        )


class NfsuMeshMaterial(DeclarativeCompoundBlock):
    block_description = (
        'A part of the mesh drawn with one texture: a range of the triangle list. NFSU (Speed1.exe 0x40c910) draws '
        "each with DrawIndexedPrimitive (a triangle list) and the texture's alpha states"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        bounding_box_min = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Bounding box minimum corner: the view test of the part (skipped with flag 0x1)'},
        )
        indices_amount = (IntegerBlock(length=4), {'description': 'Amount of vertex indexes (3 per triangle)'})
        bounding_box_max = (Point3D(child=DecimalBlock(length=4)), {'description': 'Bounding box maximum corner'})
        texture_index = (
            IntegerBlock(length=4),
            {
                'description': 'Index of the texture in the texture list chunk (0x00134012) of the mesh (NFSU reads '
                'the low byte)'
            },
        )
        light_material_index = (
            IntegerBlock(length=1),
            {
                'description': 'Index of the light material in the light material list chunk (0x00134013) of the mesh, '
                '0xff for none (a default one): the lighting of the car effect'
            },
        )
        bone_palette = (
            ArrayBlock(child=IntegerBlock(length=1), length=16),
            {
                'description': "The model's bone matrices the vertices' blend indices pick, for the skinned worldbone "
                "effect (material flag 0x1: NFSU2 speed2.exe 0x5bdcd0 sets the effect's BLENDMATRICES to these 16); 0 "
                'in the materials of other effects'
            },
        )
        unused = (
            ArrayBlock(child=IntegerBlock(length=1), length=3),
            {'description': 'Not read, 0 in the files'},
        )
        indices_offset = (
            IntegerBlock(length=4),
            {
                'description': 'Index of the first vertex index in the faces chunk: sum of previous `indices_amount` '
                '(NFSU turns it into a pointer at load, 0x40c890)'
            },
        )
        flags = (
            IntegerBlock(length=4),
            {
                'description': "Flags: the mesh's flag bits (`NfsuMeshChunk.flags`, its effect: 0x1, 0x40, 0x80) "
                'of this part; bit 0x1 also draws the part without its view test (and with its bone palette). NFSU2 '
                "(speed2.exe 0x5bd4a0): 0x80 the light material's diffuse and specular terms, 0x100 its environment "
                'map terms (with the option on; 0x100 without 0x80: the environment map only). Others (0x1000, '
                '0x4000, 0x8000, 0x10000) not traced'
            },
        )


class NfsuMeshMaterialsChunk(ChunkBlock):
    block_description = 'Mesh materials: the triangle list of the mesh split into ranges with their own texture'

    CHUNK_ID = 0x00_13_4B_02
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        materials = (
            records_to_chunk_end(NfsuMeshMaterial(), 60),
            {'description': 'Materials, in the order of their ranges in the faces chunk'},
        )


# NFS Most Wanted: same chunk ids with other layouts. A mesh may have several vertex buffers (one 0x00134B01 chunk
# each); a new buffer starts at every material whose effect differs from the previous material's one. Vertex indexes
# of a material point to its buffer. Told apart from NFSU/NFSU2 chunks by layout (see `matches_chunk` methods)

NFSMW_EFFECTS = [
    'WorldShader',
    'WorldReflectShader',
    'WorldBoneShader',
    'WorldNormalMap',
    'CarShader',
    'GlossyWindow',
    'billboardshader',
    'WorldMinShader',
    'WorldNoFogShader',
    'FEShader',
    'FEMaskShader',
    'FilterShader',
    'OverbrightShader',
    'ScreenFilterShader',
    'RainDropShader',
    'RunwayLightShader',
    'VisualTreatmentShader',
    'WorldPrelitShader',
    'ParticlesShader',
    'skyshader',
    'shadow_map_mesh',
    'SkyboxCurrentGen',
    'ShadowPolyCurrentGen',
    'CarShadowMapShader',
    'WorldDepthShader',
    'WorldNormalMapDepth',
    'CarShaderDepth',
    'GlossyWindowDepth',
    'TreeDepthShader',
    'shadow_map_mesh_depth',
    'NormalMapNoFog',
]


def _peek_aligned_payload(ctx, alignment: int = 0x10) -> bytes:
    """Payload of the chunk at the buffer position without the 0x11 alignment filler. Buffer position is not changed"""
    pos = ctx.buffer.tell()
    try:
        ctx.buffer.seek(4, SEEK_CUR)
        length = int.from_bytes(ctx.buffer.read(4), 'little')
        filler = -ctx.buffer.tell() % alignment
        return ctx.buffer.read(length)[filler:]
    finally:
        ctx.buffer.seek(pos)


def _in_nfsmw_mesh_container(ctx) -> bool:
    """Whether the chunk at the buffer position is in NFSMW mesh data container: its first chunk (mesh info) has MW
    layout. `ctx` is context of the container's sub-chunks array"""
    items = ctx._data
    return bool(items) and isinstance(items[0]['data'], dict) and 'vertex_buffers_amount' in items[0]['data']


def nfsmw_material_effect(material: dict) -> str:
    """The name of the effect speed.exe draws an NFSMW material with (`NFSMW_EFFECTS`), its number when unknown"""
    effect = material['effect']
    return NFSMW_EFFECTS[effect] if 0 <= effect < len(NFSMW_EFFECTS) else str(effect)


def nfsmw_vertex_buffer_materials(materials: list) -> List[List[int]]:
    """Indexes of materials per vertex buffer: a new buffer starts at every change of effect"""
    groups = []
    for i, material in enumerate(materials):
        if not groups or material['effect'] != materials[i - 1]['effect']:
            groups.append([])
        groups[-1].append(i)
    return groups


class NfsmwMeshHeaderChunk(ChunkBlock):
    block_description = (
        'NFSMW mesh header: id, name, bounding box and transformation of a single mesh. Same id as in NFSU, the name '
        "is null-terminated. speed.exe 0x5070e0 uses it in place as the mesh's run time record"
    )

    CHUNK_ID = 0x00_13_40_11
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        unk0 = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {'description': _RUNTIME + ': the mesh info, links of the list of loaded meshes'},
        )
        version = (IntegerBlock(length=1, value_validator=Eq(0x16)), {'description': 'Version of the mesh header'})
        loaded = (IntegerBlock(length=1), {'description': _RUNTIME + ': 1 when loaded'})
        flags = (
            IntegerBlock(length=2),
            {
                'description': 'Flags: 0x10 the mesh does not take the place of an earlier one of the same id (run time '
                "bits 0x100 / 0x200); 0x80 swayed by the wind in the players' views (Scenery_CullInstance 0x729120: "
                'trees, bushes, boats); 0x40 (car meshes, some world ones) no reader found'
            },
        )
        mesh_id = (IntegerBlock(length=4), {'description': 'Mesh id (hash of the name), listed in the mesh ids chunk'})
        faces_amount = (IntegerBlock(length=2), {'description': 'Amount of faces (triangles) of the mesh'})
        vertex_amount = (
            IntegerBlock(length=2),
            {'description': 'Amount of vertices of a mesh without vertex buffers, 0 for the others'},
        )
        bones_amount = (IntegerBlock(length=1), {'description': 'Amount of bones (48: NIS characters), not read'})
        textures_amount = (IntegerBlock(length=1), {'description': 'Amount of items in the texture ids chunk'})
        light_materials_amount = (
            IntegerBlock(length=1),
            {'description': 'Amount of items in the light materials chunk'},
        )
        position_markers_amount = (
            IntegerBlock(length=1),
            {'description': _RUNTIME + ': amount of markers (0x0013401A length / 80)'},
        )
        unused = (IntegerBlock(length=4), {'description': '0 in every file'})
        bounding_box_min = (
            NfsuVec3(),
            {
                'description': 'Minimum corner of the axis-aligned bounding box of the mesh; its padding a run time '
                'slot: the texture list'
            },
        )
        bounding_box_max = (
            NfsuVec3(),
            {
                'description': 'Maximum corner of the axis-aligned bounding box of the mesh; its padding a run time '
                'slot: the light material list'
            },
        )
        transform = (
            ArrayBlock(child=DecimalBlock(length=4), length=16),
            {
                'description': 'Transformation matrix 4x4 of the modelling tool, row by row (not applied to the vertices)'
            },
        )
        unk2 = (
            ArrayBlock(child=IntegerBlock(length=4), length=6),
            {
                'description': _RUNTIME + ': the markers, the chunk 0x00134017, the head of the list of the model '
                'references (0x000EA550 in every file, a leftover of the tool) twice, the chunk 0x0013401B; then 0'
            },
        )
        volume_density = (
            ArrayBlock(child=DecimalBlock(length=4), length=2),
            {
                'description': 'The volume of the bounding box and the triangles per unit of it (for the scenery level '
                'of detail)'
            },
        )
        mesh_name = (
            NullTerminatedUTF8Block(length=None),
            {'description': 'Mesh name, e.g. "BMWM3GTR_BASE_A". Used as the name of exported mesh'},
        )
        name_padding = (chunk_rest(), {'usage': 'io,doc', 'description': 'Zero bytes up to 4-bytes alignment'})

    def matches_chunk(self, ctx) -> bool:
        # NFSU2 header (same version): fixed 28-byte name at offset 164, zeros before it
        payload = _peek_aligned_payload(ctx)
        if len(payload) < 161 or payload[12] != 0x16:
            return False
        return not (len(payload) == 192 and not any(payload[156:164]) and is_name_bytes(payload[164:]))


class NfsmwMeshChunk(ChunkBlock):
    block_description = (
        'NFSMW mesh info chunk: amounts of materials, vertex buffers and vertex indexes; speed.exe 0x6e3ee0 uses it in '
        "place as the mesh's run time record"
    )

    CHUNK_ID = 0x00_13_49_00
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        unk0 = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': _RUNTIME + ': links of the list of loaded meshes'},
        )
        unk1 = (IntegerBlock(length=4), {'description': '0x12 in every file, not read'})
        flags = (
            IntegerBlock(length=4),
            {
                'description': "The OR of the materials' flags; with 0x80 (car meshes) the vertex buffers are made at "
                'load even in the front end (speed.exe 0x6e3ee0)'
            },
        )
        materials_amount = (IntegerBlock(length=4), {'description': 'Amount of materials'})
        unk2 = (IntegerBlock(length=4), {'description': _RUNTIME + ': the materials'})
        vertex_buffers_amount = (IntegerBlock(length=4), {'description': 'Amount of vertices chunks (not read)'})
        unk3 = (
            ArrayBlock(child=IntegerBlock(length=4), length=4),
            {
                'description': '0, then ' + _RUNTIME + ': the vertex buffers state (made, deferred, made later), the '
                'faces, the Direct3D index buffer'
            },
        )
        indices_amount = (IntegerBlock(length=4), {'description': 'Amount of vertex indexes in the faces chunk'})

    def matches_chunk(self, ctx) -> bool:
        return len(_peek_aligned_payload(ctx)) == 48


class NfsmwMeshMaterial(DeclarativeCompoundBlock):
    block_description = (
        'NFSMW mesh material: a range of the triangle list drawn with one texture and effect (speed.exe 0x6da9b0: a '
        'material missing a texture of its 5 slots or whose effect has no technique is not drawn, but GlossyWindow '
        'with WorldShader)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        bounding_box_min = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Bounding box minimum corner: the view test of the material, its depth sort key'},
        )
        bounding_box_max = (Point3D(child=DecimalBlock(length=4)), {'description': 'Bounding box maximum corner'})
        texture_index = (
            IntegerBlock(length=1),
            {
                'description': 'Index of the diffuse texture id in the texture ids chunk (0x00134012) of the mesh: '
                'DiffuseMap and the draw states'
            },
        )
        normal_texture_index = (
            IntegerBlock(length=1),
            {
                'description': 'Index of the normal map texture id (NormalMapTexture of WorldReflectShader, WorldNormalMap)'
            },
        )
        height_texture_index = (
            IntegerBlock(length=1),
            {
                'description': 'Index of the height map texture id: no effect reads one (the diffuse index in every file)'
            },
        )
        specular_texture_index = (
            IntegerBlock(length=1),
            {
                'description': 'Index of the specular map texture id (SPECULARMAPTEXTURE of WorldReflectShader, '
                'WorldNormalMap)'
            },
        )
        opacity_texture_index = (
            IntegerBlock(length=1),
            {'description': 'Index of the opacity map texture id (car windows): no effect reads it'},
        )
        light_material_index = (
            IntegerBlock(length=1),
            {
                'description': 'Index of the light material in the light materials chunk (0x00134013), 0xFF none (a '
                'default one): read by CarShader and WorldBoneShader only'
            },
        )
        bone_palette = (
            ArrayBlock(child=IntegerBlock(length=1), length=16),
            {
                'description': "Bone palette: the model's bone matrices the vertices' blend indices pick "
                '(BLENDMATRICES of WorldBoneShader, speed.exe 0x6c7f50); 0 in the other materials'
            },
        )
        unused = (BytesBlock(length=2), {'description': '0 in every file'})
        effect = (
            IntegerBlock(length=4),
            {
                'description': 'Effect (shader), defines vertex layout: '
                + ', '.join(f'{i}: {name}' for i, name in enumerate(NFSMW_EFFECTS))
            },
        )
        effect_pointer = (IntegerBlock(length=4), {'description': _RUNTIME + ': the effect'})
        flags = (
            IntegerBlock(length=4),
            {
                'description': 'Flags: bit 0 draws the part without its view test (WorldBoneShader); the others (per '
                'effect: 0x4000 world, 0x2a4040 reflect, 0x4012 glossy window, 0x4008 billboards...) not read'
            },
        )
        vertex_amount = (
            IntegerBlock(length=4),
            {'description': "Amount of vertices of the material: the run of its effect's vertex buffer it uses"},
        )
        faces_amount = (IntegerBlock(length=4), {'description': 'Amount of triangles of the material'})
        unk2 = (
            BytesBlock(length=24),
            {
                'description': 'Index of its first vertex index (the sum of the earlier ones), 0, then '
                + _RUNTIME
                + ': the vertex data and its size, the Direct3D vertex buffer and its vertex count'
            },
        )
        indices_amount = (IntegerBlock(length=4), {'description': 'Amount of vertex indexes (3 per triangle)'})
        runtime = (BytesBlock(length=8), {'description': _RUNTIME + ': the material name, its attribute node'})


class NfsmwMeshMaterialsChunk(ChunkBlock):
    block_description = 'NFSMW mesh materials: the triangle list split into ranges with their own texture and effect'

    CHUNK_ID = 0x00_13_4B_02
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        materials = (
            records_to_chunk_end(NfsmwMeshMaterial(), 104),
            {'description': 'Materials, in the order of their ranges in the faces chunk'},
        )

    def matches_chunk(self, ctx) -> bool:
        return _in_nfsmw_mesh_container(ctx)


class NfsmwMeshFacesChunk(ChunkBlock):
    block_description = 'NFSMW mesh faces: a triangle list. Amount of vertex indexes is defined by the mesh info chunk'

    CHUNK_ID = 0x00_13_4B_03
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        faces = (
            ArrayBlock(
                child=ArrayBlock(child=IntegerBlock(length=2), length=3),
                length=lambda ctx: ctx.data('../0/data/indices_amount') // 3,
            ),
            {
                'description': 'Triangles: 3 vertex indexes each, pointing to the vertex buffer of the material the '
                'triangle belongs to'
            },
        )
        padding = (chunk_rest(), {'usage': 'io,doc', 'description': 'Padding to 4 bytes'})

    def matches_chunk(self, ctx) -> bool:
        return _in_nfsmw_mesh_container(ctx)


class NfsmwVertex44(DeclarativeCompoundBlock):
    block_description = 'NFSMW vertex with two texture coordinates (44 bytes), skyshader'

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (Point3D(child=DecimalBlock(length=4)), {'description': 'Vertex position'})
        normal = (Point3D(child=DecimalBlock(length=4)), {'description': 'Vertex normal'})
        color = (IntegerBlock(length=4), {'description': _VERTEX_COLOR_DESCRIPTION})
        u = (DecimalBlock(length=4), {'description': 'U texture coordinate'})
        v = (DecimalBlock(length=4), {'description': 'V texture coordinate'})
        uv2 = (
            ArrayBlock(child=DecimalBlock(length=4), length=2),
            {
                'description': "Second texture coordinates (U, V): those of the sky effect's SKY_TEXTURE_MISC_1 and _3 "
                '(IDI_SKYBOX_FX: SKY_NEXGEN_CAP_A / _CAP_B on SKYDOME_XENON)'
            },
        )


class NfsmwVertex60(DeclarativeCompoundBlock):
    block_description = 'NFSMW vertex with tangent (60 bytes), WorldReflectShader and WorldNormalMap effects'

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (Point3D(child=DecimalBlock(length=4)), {'description': 'Vertex position'})
        normal = (Point3D(child=DecimalBlock(length=4)), {'description': 'Vertex normal'})
        color = (IntegerBlock(length=4), {'description': _VERTEX_COLOR_DESCRIPTION})
        u = (DecimalBlock(length=4), {'description': 'U texture coordinate'})
        v = (DecimalBlock(length=4), {'description': 'V texture coordinate'})
        uv2 = (ArrayBlock(child=DecimalBlock(length=4), length=2), {'is_unknown': True})
        tangent = (ArrayBlock(child=DecimalBlock(length=4), length=4), {'description': 'Tangent (x, y, z, w)'})


def _nfsmw_vertex_buffer(ctx):
    """(vertex amount, effect) of the vertices chunk being read: its index among vertices chunks of the container picks
    the group of materials. `ctx`: the chunk's context, named by its index in the container (the chunks before it,
    whether it is read in place or as a lazy part later)"""
    items = ctx.parent._data[: int(ctx.name)]
    buffer_index = sum(1 for x in items if isinstance(x['data'], dict) and x['data'].get('chunk_id') == 0x00_13_4B_01)
    materials = next(
        (x['data']['materials'] for x in items if isinstance(x['data'], dict) and 'materials' in x['data']), []
    )
    groups = nfsmw_vertex_buffer_materials(materials)
    if buffer_index >= len(groups):
        return 0, None
    group = [materials[i] for i in groups[buffer_index]]
    return sum(m['vertex_amount'] for m in group), group[0]['effect']


def _nfsmw_vertex_layout_index(ctx):
    vertex_amount, effect = _nfsmw_vertex_buffer(ctx)
    payload_length = chunk_payload_remaining(ctx)
    if vertex_amount and payload_length == vertex_amount * 36:
        return 0
    if vertex_amount and payload_length == vertex_amount * 44:
        return 1
    if vertex_amount and payload_length == vertex_amount * 60:
        return 3 if effect == 2 else 2
    return 4


class NfsmwMeshVerticesChunk(ChunkBlock):
    block_description = (
        'NFSMW vertex buffer. A mesh has one per group of consecutive materials with the same '
        'effect; amount of vertices is the sum of `vertex_amount` of these materials. Vertex size (36, 44 or 60 '
        'bytes) depends on the effect'
    )

    CHUNK_ID = 0x00_13_4B_01
    ALIGNMENT = 0x80

    class Fields(ChunkBlock.Fields):
        vertices = (
            DelegateBlock(
                possible_blocks=[
                    ArrayBlock(child=NfsuVertex(), length=lambda ctx: _nfsmw_vertex_buffer(ctx)[0]),
                    ArrayBlock(child=NfsmwVertex44(), length=lambda ctx: _nfsmw_vertex_buffer(ctx)[0]),
                    ArrayBlock(child=NfsmwVertex60(), length=lambda ctx: _nfsmw_vertex_buffer(ctx)[0]),
                    ArrayBlock(child=NfsuVertexSkinned(), length=lambda ctx: _nfsmw_vertex_buffer(ctx)[0]),
                    chunk_rest(),
                ],
                choice_index=(lambda ctx, **_: _nfsmw_vertex_layout_index(ctx), 'depends on effect and chunk_length'),
            ),
            {
                'description': 'Vertices: 36-byte vertices with normal, 44-byte vertices with two texture coordinates, '
                '60-byte vertices with tangent or 60-byte vertices with skinning data (WorldBoneShader), whichever '
                'fills the chunk. Raw bytes if the layout is unknown'
            },
        )

    def matches_chunk(self, ctx) -> bool:
        return _in_nfsmw_mesh_container(ctx)


class NfsmwMeshMaterialName(ChunkBlock):
    block_description = 'NFSMW material name, one chunk per material in the order of materials'

    CHUNK_ID = 0x00_13_4C_02

    class Fields(ChunkBlock.Fields):
        name = (NullTerminatedUTF8Block(length=None), {'description': 'Material name, e.g. "BMWM3GTR_BADGING"'})
        padding = (chunk_rest(), {'usage': 'io,doc', 'description': 'Zero bytes up to 4-bytes alignment'})


class Chunk80134100(ChunkBlock):
    block_description = (
        'Mesh data container: holds the mesh info chunk (always first), vertices chunk and faces chunk of a single mesh'
    )

    CHUNK_ID = 0x80_13_41_00

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [
                NfsuMeshChunk(),
                NfsuMeshFacesChunk(),
                MeshVerticesChunk(),
                NfsuMeshMaterialsChunk(),
                NfsmwMeshChunk(),
                NfsmwMeshFacesChunk(),
                NfsmwMeshVerticesChunk(),
                NfsmwMeshMaterialsChunk(),
                NfsmwMeshMaterialName(),
            ],
            'Child chunks, read until the payload is exhausted. Block class picked according to the chunk id',
        )


class Chunk00134002(ChunkBlock):
    block_description = (
        'Geometry pack header (Black Box "solid list"): its file path, number of meshes and where the chunks loaded '
        "with it lie. NFSU (Speed1.exe 0x53fef0) and NFSU2 (speed2.exe 0x48d910) use it in place as the pack's run "
        'time record'
    )

    CHUNK_ID = 0x00_13_40_02

    class Fields(ChunkBlock.Fields):
        chunk_length = (
            IntegerBlock(length=4, value_validator=Or([128, 144])),
            {'usage': 'io,doc', 'description': CHUNK_LENGTH_DESCRIPTION + ': 128 in NFSU, 144 in NFSU2'},
        )
        unk_0 = (
            IntegerBlock(length=4),
            {'description': 'Run time slot: link of the list of loaded packs (0x743c60), 0 in the files'},
        )
        unk_1 = (IntegerBlock(length=4), {'description': 'Run time slot: the other link of that list, 0 in the files'})
        version = (
            IntegerBlock(length=4),
            {'description': 'Version: 0x1c in NFSU, 0x1d in NFSU2 (the pack constructor writes it), not checked'},
        )
        unk_3 = (
            IntegerBlock(length=4),
            {
                'description': 'Amount of meshes: the items of the mesh ids chunk, which NFSU binary searches '
                '(Speed1.exe 0x540630 -> 0x53e400)'
            },
        )
        file_path = (
            UTF8Block(length=56),
            {
                'description': 'Path of this file in the original development environment, e.g. '
                '"..\\PC\\CD\\CARS\\S2000\\GEOMETRY.BIN"; NFSU names the pack\'s memory "SolidList,<path>", NFSU2 '
                'does not read it'
            },
        )
        unk = (
            UTF8Block(length=32),
            {
                'description': 'Name of a group, not read: "DEFAULT" in every NFSU file; NFSU2 stream files: the '
                'section the pack belongs to ("X0", "C4"...) or "DEFAULT"',
            },
        )
        unk_4 = (
            IntegerBlock(length=4),
            {
                'description': 'Offset from the start of the pack of the chunks stored after it and loaded with it '
                '(the 0x80034020 chunk of a car GEOMETRY.BIN, of INGAMEB.BUN), 0 for none; the resource loaders of '
                'Speed1.exe 0x5405d0 / speed2.exe 0x48da00 read it with `unk_5` (when that is not 0). Leftovers '
                'pointing at nothing in some NFSU2 stream file packs'
            },
        )
        unk_5 = (IntegerBlock(length=4), {'description': 'Size in bytes of those chunks, 0 for none'})
        unk_6 = (
            IntegerBlock(length=4),
            {
                'description': 'Low half 0x80 in every file (not read); high half a run time slot: the games set it to '
                '1 when the pack is loaded'
            },
        )
        unk_7 = (
            IntegerBlock(length=4),
            {
                'description': 'Run time slot, 0 in the files: NFSU clears it at load; NFSU2 keeps the mesh ids chunk '
                'here'
            },
        )
        unk_8 = (
            IntegerBlock(length=4),
            {
                'description': 'Run time slot, 0 in the files: the mesh ids chunk (NFSU), the mesh locations chunk '
                '0x00134004 (NFSU2)'
            },
        )
        unk_9 = (
            IntegerBlock(length=4),
            {
                'description': 'Run time slot, 0 in the files: the mesh locations chunk 0x00134004 (NFSU); NFSU2: two '
                'counts, of the texture packs its meshes use and of their textures not found (0xffff: to be counted '
                'again, speed2.exe 0x493800)'
            },
        )
        nfsu2_padding = (
            BytesBlock(length=(lambda ctx: ctx.data('chunk_length') - 128, '0 in NFSU, 16 in NFSU2')),
            {
                'description': 'NFSU2 only, run time slots, 0 in the files: the heads of the lists of the texture packs '
                'its meshes use and of the textures not found, for rebinding the textures when packs load or unload '
                '(speed2.exe 0x4939b0)'
            },
        )


def _hash_and_pointer_list(hash_description: str, pointer_description: str):
    return records_to_chunk_end(
        CompoundBlock(
            fields=[
                ('value', IntegerBlock(length=4), {'description': hash_description}),
                ('unk', IntegerBlock(length=4, value_validator=Eq(0)), {'description': pointer_description}),
            ],
            inline_description='Two 32-bit unsigned integers (little-endian): a name hash, then a run time slot (0)',
        ),
        8,
    )


class Chunk00134003(ChunkBlock):
    block_description = (
        'List of mesh ids contained in the file, one item per mesh descriptor chunk, sorted by id (NFSU finds a mesh by '
        'binary search, Speed1.exe 0x53e400)'
    )

    CHUNK_ID = 0x00_13_40_03

    class Fields(ChunkBlock.Fields):
        items = (
            _hash_and_pointer_list(
                'Mesh id: `mesh_id` of the mesh header chunk',
                'Run time slot: the loaded mesh (0x53ffd0), 0 in the files',
            ),
            {'description': 'Mesh ids, in ascending order'},
        )


class NfsuMeshLocation(DeclarativeCompoundBlock):
    block_description = 'Where a mesh descriptor chunk lies in the pack'

    class Fields(DeclarativeCompoundBlock.Fields):
        mesh_id = (IntegerBlock(length=4), {'description': 'Mesh id: `mesh_id` of the mesh header chunk'})
        offset = (
            IntegerBlock(length=4),
            {'description': 'Offset of the mesh descriptor chunk from the start of the pack'},
        )
        size = (IntegerBlock(length=4), {'description': 'Size of the mesh descriptor chunk with its id and length'})
        unk = (
            ArrayBlock(child=IntegerBlock(length=4, value_validator=Eq(0)), length=2),
            {'description': '0 in every NFSU file', 'is_unknown': True},
        )


class NfsuMeshLocations(ChunkBlock):
    block_description = (
        'Locations of the meshes in a car GEOMETRY.BIN, in the order of the mesh ids chunk: NFSU loads the meshes of '
        'a car one by one (the resource loader Speed1.exe 0x5405d0..0x540620). NFSU2 / NFSMW have 24-byte records, '
        '`Nfsu2MeshLocations`'
    )

    CHUNK_ID = 0x00_13_40_04

    def matches_chunk(self, ctx) -> bool:
        # NFSU's 20-byte records: the chunk fills them, each with a location and two zeros
        payload = peek_chunk_payload(ctx, peek_chunk_length(ctx))
        if len(payload) % 20:
            return False
        records = [struct.unpack_from('<5I', payload, i) for i in range(0, len(payload), 20)]
        return all(r[1] > 0 and r[2] > 0 and r[3] == 0 and r[4] == 0 for r in records)

    class Fields(ChunkBlock.Fields):
        locations = (records_to_chunk_end(NfsuMeshLocation(), 20), {'description': 'Locations'})


class Chunk00134011(ChunkBlock):
    block_description = (
        'Mesh header: id, name, bounding box and amounts of the lists of a single mesh. NFSU (Speed1.exe 0x53ffd0) '
        'and NFSU2 (speed2.exe 0x493bb0) use it in place as the mesh\'s run time record ("eSolid")'
    )

    CHUNK_ID = 0x00_13_40_11

    class Fields(ChunkBlock.Fields):
        chunk_length = chunk_length_field(
            CHUNK_LENGTH_DESCRIPTION + ': 176 (NFSU) or 192 (NFSU2) + length of alignment filler'
        )
        elevens = elevens_field()
        unk2 = (
            IntegerBlock(length=4, value_validator=Eq(0x00_00_00_00)),
            {'description': '0 in every file', 'is_unknown': True},
        )
        unk3 = (
            IntegerBlock(length=4, value_validator=Eq(0x00_00_00_00)),
            {'description': 'Run time slot: link of the list of loaded meshes (0x743c58), 0 in the files'},
        )
        unk4 = (
            IntegerBlock(length=4, value_validator=Eq(0x00_00_00_00)),
            {'description': 'Run time slot: the other link of that list, 0 in the files'},
        )
        version = (
            IntegerBlock(length=1, value_validator=Or([0x13, 0x16])),
            {'description': 'Version of the mesh header: 0x13 in NFSU, 0x16 in NFSU2'},
        )
        loaded = (
            IntegerBlock(length=1, value_validator=Eq(0)),
            {'description': 'Run time slot: NFSU sets it to 1 when the mesh is loaded, 0 in the files'},
        )
        unk6 = (
            IntegerBlock(length=2),
            {
                'description': 'Flags. 0x40 (the meshes of the car, worldbone and worldreflect effects): the scenery '
                'draw (Speed1.exe 0x446730) computes the per-instance data of the effect (0x5437f0) for an instance with '
                'a matrix; NFSU2 (speed2.exe 0x488ec0, 0x5d6ad0): instances within 100 of the view get lighting of '
                'their own from the world lights. 0x10: the mesh does not take the place of an earlier mesh of the same '
                'id (else both get the run time bits 0x80 and 0x100 in NFSU, 0x100 and 0x200 in NFSU2). NFSU2 0x80 '
                "(trees, bushes, traffic lights): swaying in the wind in the players' views, a turn of phase "
                'trunc(60 x) % 360 (0x5d6570)'
            },
        )
        mesh_id = (
            IntegerBlock(length=4),
            {
                'description': 'Mesh id: the Black Box hash of the full mesh name (`bin_hash`; `mesh_name` may be cut), '
                'listed in the mesh ids chunk of the file; scenery and cars find meshes by it'
            },
        )
        unk7 = (
            IntegerBlock(length=4),
            {
                'description': 'Amount of triangles: `faces_amount` of the mesh info chunk (a few more in some '
                'meshes). NFSU2 draws the full detail mesh of a scenery object with fewer than 40 at any size '
                '(speed2.exe 0x5d6570)'
            },
        )
        unk8 = (
            IntegerBlock(length=1),
            {
                'description': 'Amount of bones of the skinned meshes (24, 35: crowds), 0 for the others; not read '
                'by the loaders'
            },
        )
        textures_amount = (
            IntegerBlock(length=1),
            {'description': 'Amount of items of the texture list chunk 0x00134012 (Speed1.exe 0x53f9b0)'},
        )
        light_materials_amount = (
            IntegerBlock(length=1),
            {'description': 'Amount of items of the light material list chunk 0x00134013 (Speed1.exe 0x53ffd0)'},
        )
        unk9 = (
            IntegerBlock(length=1),
            {'description': 'Run time slot: amount of 80-byte records of the chunk 0x0013401A, 0 in the files'},
        )
        unk10 = (IntegerBlock(length=4, value_validator=Eq(0)), {'is_unknown': True})
        bounding_box_min = (
            NfsuVec3(),
            {
                'description': 'Minimum corner of the axis-aligned bounding box of the mesh; its padding a run time '
                'slot: the texture list'
            },
        )
        bounding_box_max = (
            NfsuVec3(),
            {
                'description': 'Maximum corner of the axis-aligned bounding box of the mesh; its padding a run time '
                'slot: the light material list'
            },
        )
        obb_axis0 = (
            NfsuVec3(),
            {
                'description': 'First row of a 4x4 matrix of the modelling tool (rows: X, Y, Z axes, position with '
                'w = 1). The vertices are not transformed by it (its position is outside their bounding box for 63 % '
                'of the meshes with one)'
            },
        )
        obb_axis1 = (NfsuVec3(), {'description': 'Second row of that matrix'})
        obb_axis2 = (NfsuVec3(), {'description': 'Third row of that matrix'})
        unk_float0 = (DecimalBlock(length=4), {'description': 'Fourth row of that matrix: position x'})
        unk_float1 = (DecimalBlock(length=4), {'description': 'Position y'})
        unk_float2 = (DecimalBlock(length=4), {'description': 'Position z'})
        unk_U = (DecimalBlock(length=4, value_validator=Eq(1.0)), {'description': 'w, 1'})

        unk_V = (
            DecimalBlock(length=4, value_validator=Eq(0.0)),
            {'description': 'Run time slot: the 80-byte records of the chunk 0x0013401A, 0 in the files'},
        )
        unk_W = (
            DecimalBlock(length=4, value_validator=Eq(0.0)),
            {'description': 'Run time slot: the chunk 0x00134017, 0 in the files'},
        )
        unk_X = (
            IntegerBlock(length=4),
            {
                'description': 'Run time slot: head of the list of the model references drawing the mesh (the games '
                'link it to itself at load); 0x0012F800 in every NFSU file, 0x000EE580 in every NFSU2 one, a leftover '
                'of the tool',
            },
        )
        unk_Y = (IntegerBlock(length=4), {'description': 'Run time slot: the other link of that list, equals `unk_X`'})
        unk_Z = (
            IntegerBlock(length=4, value_validator=Eq(0x00_00_00_00)),
            {'description': 'Run time slot: the chunk 0x0013401B, 0 in the files'},
        )
        nfsu2_volume_density = (
            ArrayBlock(
                child=DecimalBlock(length=4),
                length=(lambda ctx: 2 if ctx.data('version') == 0x16 else 0, '0 in NFSU, 2 in NFSU2'),
            ),
            {
                'description': 'NFSU2 only: the volume of the bounding box (-inf for an empty mesh) and the triangles '
                'per unit of it (`unk7` / volume). A scenery object is drawn with its full detail mesh when that has '
                'a volume and its projected size / max(density, 6) is at least 4, else with its lower detail one '
                '(speed2.exe 0x5d6570, world detail 2 or 3)'
            },
        )
        nfsu2_unk_ints = (
            ArrayBlock(
                child=IntegerBlock(length=4),
                length=(lambda ctx: 2 if ctx.data('version') == 0x16 else 0, '0 in NFSU, 2 in NFSU2'),
            ),
            {'description': 'NFSU2 only: 0 in every file, no reader found', 'is_unknown': True},
        )
        mesh_name = (
            UTF8Block(length=28),
            {'description': 'Mesh name, e.g. "S2000_KIT08_FRONT_BUMPER_A". Used as the name of exported mesh'},
        )


class Chunk00134012(ChunkBlock):
    block_description = (
        'Textures of the mesh: name hashes of the textures its materials draw (`texture_index`), found in the loaded '
        'texture packs by NFSU at load (Speed1.exe 0x53f9b0)'
    )

    CHUNK_ID = 0x00_13_40_12

    class Fields(ChunkBlock.Fields):
        items = (
            _hash_and_pointer_list(
                'Texture id: `name_hash` of the texture info (the hash of the texture name)',
                'Run time slot: the texture, 0 in the files',
            ),
            {'description': 'Textures'},
        )


class Chunk00134013(ChunkBlock):
    block_description = (
        'Light materials of the mesh: name hashes of the lighting parameters of the car effect its materials use '
        '(`light_material_index`), found among the loaded light materials by NFSU at load (Speed1.exe 0x53ffd0; '
        'none found: a default one, 0x6f3df0)'
    )

    CHUNK_ID = 0x00_13_40_13

    class Fields(ChunkBlock.Fields):
        items = (
            _hash_and_pointer_list(
                'Light material id: the hash of its name', 'Run time slot: the light material, 0 in the files'
            ),
            {'description': 'Light materials'},
        )


class Nfsu2MeshLocations(ChunkBlock):
    block_description = (
        'NFSU2 / NFSMW locations of the meshes in a car GEOMETRY.BIN, in the order of the mesh ids chunk (`NfsuStreamEntry`: '
        'the record of the streamed texture packs; speed2.exe 0x48da00, 0x48d100)'
    )

    CHUNK_ID = 0x00_13_40_04

    def matches_chunk(self, ctx) -> bool:
        length = peek_chunk_length(ctx)
        return length > 0 and length % 24 == 0

    class Fields(ChunkBlock.Fields):
        locations = (records_to_chunk_end(NfsuStreamEntry(), 24), {'description': 'Locations'})


class NfsuMeshMarker(DeclarativeCompoundBlock):
    block_description = (
        'A marker of a mesh: a named place with axes (NFSU2 speed2.exe 0x48d8a0: car markers found by their names, '
        '"COPLIGHT_RED", "Side Mirror Left"...; the scenery draw makes a light flare of each, 0x5d6570)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name_hash = (IntegerBlock(length=4), {'description': 'Hash of the name (`bin_hash`)'})
        type = (
            IntegerBlock(length=4),
            {'description': 'Kind: 0 for most, 1 and 3 on some props; with 3 the flare takes the direction too'},
        )
        unused = (ArrayBlock(child=IntegerBlock(length=4), length=2), {'description': '0 in every file'})
        matrix = (
            ArrayBlock(child=DecimalBlock(length=4), length=16),
            {'description': '4x4 matrix, rows X, Y, Z axes and the position (w column 0, 0, 0, 1)'},
        )


class NfsuMeshMarkers(ChunkBlock):
    block_description = (
        'Markers of a mesh (80-byte records), counted into the mesh header at load (NFSU2 speed2.exe 0x493bb0)'
    )

    CHUNK_ID = 0x00_13_40_1A
    ALIGNMENT = 0x10

    def matches_chunk(self, ctx) -> bool:
        payload = _peek_aligned_payload(ctx)
        return len(payload) > 0 and len(payload) % 80 == 0

    class Fields(ChunkBlock.Fields):
        markers = (records_to_chunk_end(NfsuMeshMarker(), 80), {'description': 'Markers'})


class Chunk001340XX(DeclarativeCompoundBlock):
    block_description = (
        'Chunk with id 0x001340XX kept as raw bytes. NFSU (Speed1.exe 0x53ffd0) loads these of a mesh descriptor: '
        "0x00134017 (12 bytes, all run time slots: pointers to the next two chunks' records and their amounts), "
        '0x00134018 (8-byte records: a position hash, a bit, a normal as 3 signed bytes), 0x00134019 (12-byte records: '
        'a position hash, a bit mask, a vertex) - the three in car meshes only: NFSU2 (speed2.exe 0x489200, '
        "0x488ff0) averages the 0x00134018 normals of a position hash whose bit is in the mask and writes the vertex's "
        'normal, smoothing the seams between car parts -, 0x0013401B'
    )

    # the lowest byte of the id is `index`: picked for 0x001340XX ids but those of the other mesh chunks
    chunk_ids = [0x00134000 | i for i in range(0x100) if i not in (0x02, 0x03, 0x11, 0x12, 0x13)]

    class Fields(DeclarativeCompoundBlock.Fields):
        index = (
            IntegerBlock(length=1, value_validator=Or([4, 23, 24, 25, 0x1A])),
            {'description': 'Lowest byte of the chunk id'},
        )
        chunk_id = (
            IntegerBlock(length=3, is_signed=False, value_validator=Eq(0x00_13_40)),
            {'description': 'Upper 3 bytes of the chunk id'},
        )
        chunk_length = chunk_length_field()
        payload = (BytesBlock(length='chunk_length'), {'is_unknown': True})

    def read(self, ctx: ReadContext, name: str = '', read_bytes_amount=None):
        data = super().read(ctx, name, read_bytes_amount)
        if data['index'] == 23 and len(data['payload']) != 12:
            raise BlockDefinitionException(f'Chunk 0x00134017: {len(data["payload"])} bytes of payload, 12 expected')
        return data


class Chunk80134008(ChunkBlock):
    block_description = (
        'Container chunk of the file info container, empty in every file: the pack loaders (Speed1.exe 0x53fef0, '
        'speed2.exe 0x5bb720) walk its sub-chunks without reading them'
    )

    CHUNK_ID = 0x80_13_40_08

    class Fields(ChunkBlock.Fields):
        payload = (BytesBlock(length='chunk_length'), {'is_unknown': True})


def nfsu_mesh_header_name(header: bytes) -> Optional[str]:
    """`mesh_name` of the fields of a mesh header chunk 0x00134011 (after its alignment filler): NFSU (version 0x13)
    and NFSU2 (0x16, 192 bytes) keep 28 bytes at 0x94 / 0xA4, NFSMW (0x16) a null-terminated name at 0xA0. None for
    none"""
    if len(header) < 0x14:
        return None
    if header[12] == 0x13:
        raw = header[0x94 : 0x94 + 28]
    elif len(header) == 192 and not any(header[156:164]):
        raw = header[0xA4 : 0xA4 + 28]
    else:
        raw = header[0xA0:]
    return raw.split(b'\0', 1)[0].decode('latin-1').strip() or None


class _NfsuSolidLayout(VertexRecordLayout):
    """The vertices and triangles of an NFSU / NFSU2 / NFSMW mesh descriptor as the model editor edits them
    (`NfsuSolidSpatialEditable`), as the export numbers them (`nfsu_geometry_meshes`): its vertex records (NFSU / NFSU2:
    the vertices chunk; NFSMW: its vertex buffers one after the other, a buffer per run of materials of one effect,
    `record_paths`), its triangles (NFSU / NFSU2: the faces chunk; NFSMW: the ranges of its materials in order, each
    shifted to the first record of its buffer; the export's corner order), the paths of its chunks and the material of
    each triangle. `grouped`: the mesh's own places (False: a car pack's layout groups every mesh, `_NfsuCarLayout`;
    `mesh` keeps the positions, normals and triangles)"""

    def __init__(self, data: dict, grouped: bool = True):
        import numpy as np

        def indexes_of(chunks: list, chunk_id: int) -> List[int]:
            return [
                i for i, x in enumerate(chunks) if isinstance(x['data'], dict) and x['data'].get('chunk_id') == chunk_id
            ]

        def index_of(chunks: list, chunk_id: int) -> Optional[int]:
            return next(iter(indexes_of(chunks, chunk_id)), None)

        sub_chunks = data['sub_chunks']
        header, textures, lights, container = (
            index_of(sub_chunks, x) for x in (0x00134011, 0x00134012, 0x00134013, 0x80134100)
        )
        self.header_path = f'sub_chunks/{header}/data' if header is not None else None
        self.textures = [x['value'] for x in sub_chunks[textures]['data']['items']] if textures is not None else []
        self.light_materials = [x['value'] for x in sub_chunks[lights]['data']['items']] if lights is not None else []
        self.record_paths: List[str] = []
        self.materials_path = None
        self.materials: List[dict] = []
        self.triangle_materials: List[int] = []
        self.flags = 0
        self.nfsmw = False
        records, triangles = [], []
        inner = sub_chunks[container]['data']['sub_chunks'] if container is not None else []
        mesh, materials, faces = (index_of(inner, x) for x in (0x00134900, 0x00134B02, 0x00134B03))
        buffers = [(k, inner[k]['data']['vertices']['data']) for k in indexes_of(inner, 0x00134B01)]
        if mesh is not None and faces is not None and buffers and all(isinstance(b, list) for _, b in buffers):
            self.flags = inner[mesh]['data']['flags']
            face_list = inner[faces]['data']['faces']
            if materials is not None:
                self.materials_path = f'sub_chunks/{container}/data/sub_chunks/{materials}/data/materials'
                self.materials = inner[materials]['data']['materials']
            self.nfsmw = bool(self.materials) and 'effect' in self.materials[0]
            groups = nfsmw_vertex_buffer_materials(self.materials) if self.nfsmw else [[]]
            if len(groups) == len(buffers):
                buffer_of = {k: b for b, group in enumerate(groups) for k in group}
                firsts = []
                for k, vertices in buffers:
                    firsts.append(len(records))
                    path = f'sub_chunks/{container}/data/sub_chunks/{k}/data/vertices/data'
                    self.record_paths.extend(f'{path}/{i}' for i in range(len(vertices)))
                    records.extend(vertices)
                if self.nfsmw:
                    start = 0
                    for k, material in enumerate(self.materials):
                        end = start + material['indices_amount'] // 3
                        first = firsts[buffer_of[k]]
                        for t in face_list[start:end]:
                            triangles.append(tuple(first + i for i in t))
                            self.triangle_materials.append(k)
                        start = end
                else:
                    # the materials' ranges count the faces as stored: a face indexing past the vertices is left
                    # out, the faces after it keep their own material
                    kept = [(f, tuple(t)) for f, t in enumerate(face_list) if all(i < len(records) for i in t)]
                    triangles = [t for _, t in kept]
                    ranges = [
                        (m['indices_offset'] // 3, (m['indices_offset'] + m['indices_amount']) // 3)
                        for m in self.materials
                    ]
                    self.triangle_materials = [
                        next((k for k, (start, end) in enumerate(ranges) if start <= f < end), -1) for f, _ in kept
                    ]
        positions = [(v['position']['x'], v['position']['y'], v['position']['z']) for v in records]
        normals = None
        if records and all('normal' in v for v in records):
            normals = [(v['normal']['x'], v['normal']['y'], v['normal']['z']) for v in records]
        self.mesh = (positions, normals, triangles)
        if grouped:
            super().__init__([self.mesh])
        self.positions = np.array(positions, dtype=np.float64).reshape(-1, 3)
        # per material, the records of its triangles
        self.material_records = [
            np.isin(
                np.arange(len(positions)),
                [r for t, k2 in zip(triangles, self.triangle_materials) if k2 == k for r in t],
            )
            for k in range(len(self.materials))
        ]


def nfsu_solid_position_values(data: dict, layout: _NfsuSolidLayout, records: List[int], position: List[float]):
    """New values of a mesh descriptor's `data` (paths relative to it) for its records moved to `position`: their
    positions, the sides of the bounding boxes of the mesh header and of the materials they are in (their vertices'
    extent + 0.01, `moved_bounding_boxes`), and the header's volume of its box and triangles per unit of it (NFSU2,
    NFSMW: `_volume_density_values`)"""
    value = {axis: float32(c) for axis, c in zip('xyz', position)}
    values = {f'{layout.record_paths[r]}/position': value for r in records}
    before = nfsu_solid_positions(data, layout)
    after = before.copy()
    after[records] = position
    return {**values, **nfsu_solid_box_values(data, layout, before, after)}


def nfsu_solid_positions(data: dict, layout: _NfsuSolidLayout):
    """The positions of a mesh descriptor's records as `data` has them now (N x 3)"""
    positions = layout.positions.copy()
    for r in range(len(positions)):
        p = data_at_path(data, layout.record_paths[r])['position']
        positions[r] = [p['x'], p['y'], p['z']]
    return positions


def nfsu_solid_box_values(data: dict, layout: _NfsuSolidLayout, before, after) -> Dict[str, Any]:
    """New values of a mesh descriptor's `data` (paths relative to it) for its records moved from `before` to `after`
    (N x 3 numpy arrays): the sides of the bounding boxes of the mesh header and of the materials of moved records
    (their vertices' extent + 0.01, `extent_moved_boxes`), and the header's volume of its box and triangles per unit
    of it (NFSU2, NFSMW: `_volume_density_values`)"""
    import numpy as np

    moved = np.any(before != after, axis=1)
    boxes = []
    if layout.header_path is not None:
        header = layout.header_path
        boxes.append((f'{header}/bounding_box_min/vector', f'{header}/bounding_box_max/vector', slice(None)))
    for k, inside in enumerate(layout.material_records):
        if inside[moved].any():
            path = f'{layout.materials_path}/{k}'
            boxes.append((f'{path}/bounding_box_min', f'{path}/bounding_box_max', inside))
    box_values = extent_moved_boxes(data, before, after, boxes)
    return {**box_values, **_volume_density_values(data, layout, box_values)}


def _volume_density_values(data: dict, layout: _NfsuSolidLayout, box_values: Dict[str, float]) -> Dict[str, float]:
    """The volume of the mesh header's box and its triangles per unit of it after the box's sides `box_values` moved
    (NFSU2's `nfsu2_volume_density` with `unk7`, NFSMW's `volume_density` with `faces_amount`; the files' are the box's
    volume and the triangles / that volume); none for NFSU's header and an empty mesh's (volume -inf)"""
    if layout.header_path is None:
        return {}
    header = data_at_path(data, layout.header_path)
    if header.get('nfsu2_volume_density'):
        field, triangles = 'nfsu2_volume_density', header['unk7']
    elif 'volume_density' in header:
        field, triangles = 'volume_density', header['faces_amount']
    else:
        return {}
    if not math.isfinite(header[field][0]):
        return {}
    corners = []
    for corner in ('bounding_box_min', 'bounding_box_max'):
        path = f'{layout.header_path}/{corner}/vector'
        stored = header[corner]['vector']
        corners.append([box_values.get(f'{path}/{axis}', stored[axis]) for axis in 'xyz'])
    volume = float32(math.prod(high - low for low, high in zip(*corners)))
    if volume == header[field][0]:
        return {}
    path = f'{layout.header_path}/{field}'
    return {f'{path}/0': volume, f'{path}/1': float32(triangles / volume) if volume else header[field][1]}


def nfsu_texture_refs(
    hashes: List[Optional[int]], resource_id: str, linked_files: list, own_file: bool = False
) -> List:
    """The textures of the name hashes `hashes` of a mesh of the resource `resource_id`, found in the texture packs of
    its file (`own_file`), then of the files of `linked_files` (library/texture_refs.py)"""
    from library.utils.id import path_to_name, split_id
    from serializers.blackbox_textures import blackbox_texture_refs

    files = [split_id(resource_id)[0]] if own_file else []
    for linked in linked_files:
        try:
            path = linked.path(resource_id)
        except Exception:
            path = None
        files.append(path_to_name(path) if path else None)
    return blackbox_texture_refs(hashes, files)


def nfsu_solid_polygon_properties(layout: _NfsuSolidLayout, triangle: int) -> Optional[Dict[str, Any]]:
    """The properties of a mesh's triangle for the GUI: its material, texture and light material hashes, flags, effect"""
    k = layout.triangle_materials[triangle]
    if k < 0:
        return None
    material = layout.materials[k]
    texture_index = material['texture_index'] & 0xFF
    light_index = material['light_material_index'] & 0xFF
    return {
        'material': k,
        'texture_hash': layout.textures[texture_index] if texture_index < len(layout.textures) else None,
        'light_material_hash': layout.light_materials[light_index]
        if light_index < len(layout.light_materials)
        else None,
        'flags': material['flags'],
        'effect': nfsmw_material_effect(material) if layout.nfsmw else nfsu_mesh_effect(layout.flags),
    }


class NfsuSolidSpatialEditable(VertexRecordSpatialEditable):
    """Vertex, triangle and normal edits of an NFSU / NFSU2 / NFSMW mesh descriptor (`NfsuMeshDescriptorChunk`, the
    model editor): a vertex is a place of the mesh (`_NfsuSolidLayout`, `VertexRecordSpatialEditable`; NFSMW: of all
    its vertex buffers); a move writes the positions of its records and the bounding boxes of the mesh header and of
    the materials it is in (their vertices' extent + 0.01: a side moves with the extent); the normals are those of the
    vertices that have one (NFSU / NFSU2: 36-byte car effect and 60-byte worldbone vertices; NFSMW: 44 and 60 bytes;
    the tangents of NFSMW's 60-byte vertices stay as read), the 24-byte ones of the world effects have none; a
    triangle's corners have their records' texture coordinates, its effect is the mesh's (NFSMW: its material's).
    Export space: the mesh's own coordinates (`NfsuSolidSerializer`); one mesh, the handles have no part"""

    def record_layout(self, read_data) -> _NfsuSolidLayout:
        return _NfsuSolidLayout(read_data)

    def _record(self, read_data, record: int) -> dict:
        return data_at_path(read_data, self._layout(read_data).record_paths[record])

    def record_position(self, read_data, mesh: int, record: int) -> List[float]:
        p = self._record(read_data, record)['position']
        return [p['x'], p['y'], p['z']]

    def record_normal(self, read_data, mesh: int, record: int) -> Optional[List[float]]:
        n = self._record(read_data, record).get('normal')
        return [n['x'], n['y'], n['z']] if n is not None else None

    def record_position_values(self, read_data, mesh: int, records: List[int], position: List[float]) -> Dict[str, Any]:
        return nfsu_solid_position_values(read_data, self._layout(read_data), records, position)

    def record_normal_values(self, read_data, mesh: int, records: List[int], normal: List[float]) -> Dict[str, Any]:
        layout = self._layout(read_data)
        if self.record_normal(read_data, mesh, records[0]) is None:
            return {}
        value = {axis: float32(c) for axis, c in zip('xyz', normal)}
        return {f'{layout.record_paths[r]}/normal': value for r in records}

    def mesh_vertex_part(self, read_data, index: int) -> Optional[str]:
        return None

    def mesh_polygon_part(self, read_data, index: int) -> Optional[str]:
        return None

    def mesh_vertex_data_path(self, read_data, index: int) -> Optional[str]:
        layout = self._layout(read_data)
        return layout.record_paths[layout.records(index)[0]]

    def mesh_vertex_label(self, read_data, index: int) -> str:
        records = self._layout(read_data).records(index)
        return f'Vertex {records[0]}' + (f', {len(records)} records' if len(records) > 1 else '')

    def mesh_polygon_label(self, read_data, index: int) -> str:
        layout = self._layout(read_data)
        _, triangle, _, _ = layout.polygons[index]
        return f'Triangle {triangle} of material {layout.triangle_materials[triangle]}'

    def mesh_polygon_uvs(self, read_data, index: int) -> Optional[List[Optional[Dict[str, Any]]]]:
        layout = self._layout(read_data)
        _, _, _, records = layout.polygons[index]
        uvs = []
        for r in records:
            vertex = self._record(read_data, r)
            uvs.append(
                {
                    'path': layout.record_paths[r],
                    'u': vertex['u'],
                    'v': vertex['v'],
                    'shared': layout.record_users[0][r] > 1,
                }
            )
        return uvs

    def mesh_polygon_properties(self, read_data, index: int) -> Optional[Dict[str, Any]]:
        layout = self._layout(read_data)
        _, triangle, _, _ = layout.polygons[index]
        return nfsu_solid_polygon_properties(layout, triangle)

    def mesh_polygon_textures(self, read_data, indices: List[int], resource_id: str) -> List:
        # by name hash, in the texture packs of the file holding the mesh, then of the linked ones
        # (`NFSU_PROP_TEXTURE_PACKS`), as the export finds them
        from serializers.geometries import NFSU_PROP_TEXTURE_PACKS

        hashes = [(self.mesh_polygon_properties(read_data, i) or {}).get('texture_hash') for i in indices]
        return nfsu_texture_refs(hashes, resource_id, NFSU_PROP_TEXTURE_PACKS, own_file=True)


class NfsuMeshDescriptorChunk(NfsuSolidSpatialEditable, ChunkBlock):
    block_description = (
        'Mesh descriptor (Black Box "solid"): everything about a single mesh (a car part, a scenery object, a prop). '
        'Contains the mesh header chunk, lists of hashes and the mesh data container with vertices and faces. The '
        'converter exports every descriptor as a separate mesh, named after `mesh_name` of the header'
    )

    CHUNK_ID = 0x80_13_40_10
    serializer = 'NfsuSolidSerializer'

    def peek_label(self, ctx):
        header = peek_sub_chunk_bytes(ctx, [0x00134011], alignment=0x10)
        return nfsu_mesh_header_name(header) if header is not None else None

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [
                NfsmwMeshHeaderChunk(),
                Chunk00134011(),
                Chunk00134012(),
                Chunk00134013(),
                Chunk80134100(),
                NfsuMeshMarkers(),
                Chunk001340XX(),
            ],
            'Child chunks, read until the payload is exhausted. Block class picked according to the chunk id',
        )


class Chunk80134001(ChunkBlock):
    block_description = (
        'File info container: the first meaningful chunk of the file. Holds file info, '
        'the list of mesh ids and a per-mesh table'
    )

    CHUNK_ID = 0x80_13_40_01

    class Fields(ChunkBlock.Fields):
        # always 3 or 4 blocks
        sub_chunks = chunks_field(
            [
                Chunk00134002(),
                Chunk00134003(),
                NfsuMeshLocations(),
                Nfsu2MeshLocations(),
                Chunk001340XX(),
                Chunk80134008(),
            ],
            'Child chunks (always 3 or 4), read until the payload is exhausted. Block class '
            'picked according to the chunk id',
        )


class Chunk80134020(ChunkBlock):
    block_description = 'Unknown top-level chunk, kept as raw bytes'

    CHUNK_ID = 0x80_13_40_20

    class Fields(ChunkBlock.Fields):
        payload = (BytesBlock(length='chunk_length'), {'is_unknown': True})


# top-level chunks of a geometry pack, and of the rest of a car GEOMETRY.BIN after it
NFSU_GEOMETRY_PACK_CHUNK_BLOCKS = [ZeroChunk(), NfsuMeshDescriptorChunk(), Chunk80134001(), Chunk80034020()]


class NfsuGeometryPack(DeclarativeCompoundBlock):
    block_description = (
        'Geometry pack: car geometry file (GEOMETRY.BIN), also a chunk of track bundles. '
        'A sequence of chunks, each having 32-bit id and 32-bit payload length; chunks with id '
        'starting with 0x80 are containers of other chunks. The pack starts with a file info '
        'container, followed by a mesh descriptor per mesh (car part, scenery object), '
        'interleaved with zero-id padding chunks'
    )

    def __init__(self, whole_file: bool = True, **kwargs):
        # car GEOMETRY.BIN: the chunks after the pack (e.g. 0x80034020) are read as `trailing_chunks`, up to the end
        # of the file
        super().__init__(**kwargs)
        self.whole_file = whole_file

    def write(self, data, ctx=None, name: str = '') -> bytes:
        # the mesh locations (`NfsuMeshLocations`, `Nfsu2MeshLocations`) and the place of the chunks loaded with the
        # pack (`unk_4` / `unk_5` of `Chunk00134002`) are where the chunks are written: an edit changing the length
        # of a mesh moves the chunks after it, then the pack is written again with them
        res = super().write(data, ctx, name)
        fixed = self._with_chunk_locations(data, res)
        return res if fixed is None else super().write(fixed, ctx, name)

    @staticmethod
    def _with_chunk_locations(data, written: bytes) -> Optional[dict]:
        """A copy of `data` with the locations of its meshes and of the chunks loaded with it as `written` has them;
        None when they are already"""
        from io import BytesIO

        buffer = BytesIO(written)
        headers = walk_chunks(buffer, 8, 8 + int.from_bytes(written[4:8], 'little'))
        if len(headers) != len(data['chunks']):
            return None
        # the places of the mesh chunks by mesh id, in the file's order: a car can hold one mesh twice (NFSMW COPSUVL's
        # and RX8SPEEDT's KIT00_DRIVER_A), its n-th location the n-th chunk
        places = {}
        info_i = None
        for i, (header, chunk) in enumerate(zip(headers, data['chunks'])):
            chunk_data = chunk['data']
            if header.id == 0x80134001:
                info_i = i
            elif header.id == 0x80134010:
                mesh_header = next(
                    (x['data'] for x in chunk_data['sub_chunks'] if 'mesh_id' in x['data']),
                    None,
                )
                if mesh_header is not None:
                    places.setdefault(mesh_header['mesh_id'], []).append((header.offset - 8, header.length + 8))
        if info_i is None:
            return None
        loaded = None
        if data.get('trailing_chunks'):
            trailing = walk_chunks(buffer, 8 + int.from_bytes(written[4:8], 'little'), len(written))
            loaded = next(((h.offset - 8, h.length + 8) for h in trailing if h.id == 0x80034020), None)
        info = data['chunks'][info_i]['data']
        sub_chunks = []
        changed = False
        for sub in info['sub_chunks']:
            sub_data = sub['data']
            if 'locations' in sub_data:
                locations = []
                for location in sub_data['locations']:
                    mesh_id = location.get('mesh_id', location.get('name_hash'))
                    queue = places.get(mesh_id)
                    place = queue.pop(0) if queue else None
                    # an NFSU2 compressed mesh is stored as it was read
                    if place is not None and not location.get('flags', 0) & 1:
                        new = {'offset': place[0], 'size' if 'mesh_id' in location else 'compressed_size': place[1]}
                        if 'name_hash' in location:
                            new['size'] = place[1]
                        if any(location[k] != v for k, v in new.items()):
                            location = {**location, **new}
                            changed = True
                    locations.append(location)
                sub = {**sub, 'data': {**sub_data, 'locations': locations}}
            elif (
                'unk_4' in sub_data
                and sub_data['unk_5']
                and loaded
                and (sub_data['unk_4'], sub_data['unk_5']) != loaded
            ):
                sub = {**sub, 'data': {**sub_data, 'unk_4': loaded[0], 'unk_5': loaded[1]}}
                changed = True
            sub_chunks.append(sub)
        if not changed:
            return None
        chunks = list(data['chunks'])
        chunks[info_i] = {**chunks[info_i], 'data': {**info, 'sub_chunks': sub_chunks}}
        return {**data, 'chunks': chunks}

    def peek_label(self, ctx):
        # the file of the path in the file info (`Chunk00134002` in `Chunk80134001`, after 4 values), after the group
        # name unless that is "DEFAULT" (NFSU2 stream files: the section whose scenery the pack's meshes are of)
        name = file_label(peek_sub_chunk_text(ctx, [0x80134001, 0x00134002], 16, 56))
        group = peek_sub_chunk_text(ctx, [0x80134001, 0x00134002], 72, 32)
        return f'{group} {name}' if name and group and group != 'DEFAULT' else name

    class Fields(DeclarativeCompoundBlock.Fields):
        header = (
            IntegerBlock(length=4, value_validator=Eq(0x80134000)),
            {'description': 'Resource ID (chunk id of the whole file)'},
        )
        data_length = (
            IntegerBlock(length=4, programmatic_value=SizeOf('chunks')),
            {'description': "Length of the pack's chunks (`chunks`) in bytes"},
        )
        chunks = chunks_field(
            NFSU_GEOMETRY_PACK_CHUNK_BLOCKS,
            'Chunks of the pack: the file info container, mesh descriptors and zero-id padding chunks. Block class '
            'picked according to the chunk id',
            byte_length=('data_length', 'up to data_length bytes'),
        )
        trailing_chunks = chunks_field(
            NFSU_GEOMETRY_PACK_CHUNK_BLOCKS,
            'Car GEOMETRY.BIN: the chunks after the pack, up to the end of the file (zero-id padding, 0x80034020; '
            'none in a pack of a bundle)',
            byte_length=(
                lambda ctx: ctx.read_bytes_remaining if ctx.block.whole_file else 0,
                'up to the end of the file (car GEOMETRY.BIN), else 0',
            ),
        )


# the endings of NFSU2's car mesh names other than NFSU's slot names (the names of the model table of the part database,
# `Nfsu2CarPartModel`: a part's meshes per side, unlit and carbon fibre copies...)
NFSU2_CAR_MESH_ENDINGS = [
    'BRAKELIGHT_TRUNK',
    'DOOR_LEFT',
    'DOOR_RIGHT',
    'DOOR_PANEL_LEFT',
    'DOOR_PANEL_RIGHT',
    'DOOR_SILL_LEFT',
    'DOOR_SILL_RIGHT',
    'ENGINE_UNLIT',
    'FRONT_BRAKE',
    'REAR_BRAKE',
    'FRONT_WHEEL',
    'FULLROOF',
    'HEADLIGHT_LEFT',
    'HEADLIGHT_RIGHT',
    'HOOD_CF',
    'HOOD_LEFT',
    'HOOD_RIGHT',
    'HOOD_UNDER',
    'HOOD_UNDER_LEFT',
    'HOOD_UNDER_RIGHT',
    'SPOILER_SIDE',
    'TRUNK_AUDIO',
    'TRUNK_AUDIO_UNLIT',
    'TRUNK_UNDER',
    # the shared parts' (CARS/MIRRORS_*, AUDIO, WHEELS): carbon fibre copies, painted parts, spinners, a level of
    # detail after a cut at an underscore
    'CF',
    '_CF',
    'PAINT',
    'SPIN',
    *[f'{size}{paint}' for size in ('SMALL', 'MEDIUM', 'LARGE') for paint in ('', '_PAINT')],
    '',
]


@functools.cache
def _nfsu_car_name_tails() -> Dict[str, List[str]]:
    """The endings of car mesh names (a slot name, a decal's shape and size, a level of detail) by their beginnings
    (made once, whole: requests of several threads may ask for it at once)"""
    from resources.blackbox.nfsu_cars import NFSU_CAR_PART_SLOTS

    tails = {}
    shapes = [''] + [
        f'_{shape}_{size}' for shape in ('RECT', 'WIDE', 'SQUARE') for size in ('SMALL', 'MEDIUM', 'LARGE')
    ]
    for slot in NFSU_CAR_PART_SLOTS + NFSU2_CAR_MESH_ENDINGS:
        for shape in shapes:
            for lod in 'ABCDE':
                tail = f'{slot}{shape}_{lod}'
                for k in range(1, len(tail)):
                    tails.setdefault(tail[:k], []).append(tail[k:])
    # a name cut after a whole word (MIRROR_HUMMER_RIGHT_STYLE01_A)
    tails[''] = [f'{cf}_{lod}' for cf in ('', '_CF') for lod in 'ABCDE']
    return tails


def nfsu_car_mesh_names(read_data) -> Dict[int, str]:
    """The names of the meshes of a car GEOMETRY.BIN by mesh id, as the export names them: the stored `mesh_name`, or
    the full name of one cut to 27 characters ("350Z_KIT00_LEFT_SIDE_MIRROR" for 350Z_KIT00_LEFT_SIDE_MIRROR_A and
    _B) found by its mesh id (the hash of the full name) among the stored name completed by a slot name
    (`NFSU_CAR_PART_SLOTS`, `NFSU2_CAR_MESH_ENDINGS`), a decal's shape and size and a level of detail; a name still
    repeated gets its mesh id"""
    from serializers.geometries import bin_hash

    headers = []
    for chunk in read_data['chunks']:
        data = chunk['data']
        if isinstance(data, dict) and data.get('chunk_id') == 0x80134010:
            header = next((x['data'] for x in data['sub_chunks'] if x['data'].get('chunk_id') == 0x00134011), None)
            if header is not None:
                headers.append((header['mesh_id'], header['mesh_name']))
    names = {}
    for mesh_id, name in headers:
        if bin_hash(name) != mesh_id:
            tails = _nfsu_car_name_tails()
            name = next(
                (
                    name + rest
                    for j in range(len(name))
                    for rest in tails.get(name[len(name) - j :], [])
                    if bin_hash(name + rest) == mesh_id
                ),
                name,
            )
        names[mesh_id] = name
    repeated = {x for x in names.values() if list(names.values()).count(x) > 1}
    return {mesh_id: f'{name}_{mesh_id:08X}' if name in repeated else name for mesh_id, name in names.items()}


def nfsu_car_markers(read_data) -> List[Tuple[str, int, dict]]:
    """The markers of a car GEOMETRY.BIN's meshes (`NfsuMeshMarkers`, chunk 0x0013401A): (path of the marker, mesh id
    of its mesh, marker), in the order of the meshes"""
    markers = []
    for i, chunk in enumerate(read_data['chunks']):
        data = chunk['data']
        if not isinstance(data, dict) or data.get('chunk_id') != 0x80134010:
            continue
        mesh_id = None
        for k, sub_chunk in enumerate(data['sub_chunks']):
            sub = sub_chunk['data']
            if sub.get('chunk_id') == 0x00134011:
                mesh_id = sub.get('mesh_id')
            elif 'markers' in sub:
                for m, marker in enumerate(sub['markers']):
                    markers.append((f'chunks/{i}/data/sub_chunks/{k}/data/markers/{m}', mesh_id, marker))
    return markers


# the meshes of a car pack the viewer draws elsewhere than they are stored (at the wheels, at the exhaust markers;
# NFSU2: also the spoiler at its marker, the brakes at the wheels; NFSMW: the tyres and brakes at the wheels): edited in
# their own mesh's editor
_NFSU_CAR_PLACED_MESHES = re.compile(r'_(WHEEL|EXHAUST|TIRE_FRONT|TIRE_REAR)_[A-E]$')
_NFSU2_CAR_PLACED_MESHES = re.compile(r'_(SPOILER|SPOILER_SIDE|FRONT_BRAKE|REAR_BRAKE)_[A-E]$')
_NFSMW_CAR_PLACED_MESHES = re.compile(r'_(FRONT_TIRE|REAR_TIRE|FRONT_BRAKE|REAR_BRAKE)_[A-E]$')


class _NfsuCarLayout(VertexRecordLayout):
    """The vertices and triangles of a car GEOMETRY.BIN's meshes as the model editor edits them
    (`NfsuCarSpatialEditable`): a `_NfsuSolidLayout` per mesh descriptor (`solids`: the path of the descriptor, its
    exported name, its layout), every mesh's places grouped at once; but the meshes the viewer draws elsewhere
    (`_NFSU_CAR_PLACED_MESHES`, NFSU2's `_NFSU2_CAR_PLACED_MESHES`, NFSMW's `_NFSMW_CAR_PLACED_MESHES`)"""

    def __init__(self, read_data: dict):
        names = nfsu_car_mesh_names(read_data)
        self.solids: List[Tuple[str, str, _NfsuSolidLayout]] = []
        for i, chunk in enumerate(read_data['chunks']):
            data = chunk['data']
            if not isinstance(data, dict) or data.get('chunk_id') != 0x80134010:
                continue
            header = next((x['data'] for x in data['sub_chunks'] if x['data'].get('chunk_id') == 0x00134011), None)
            name = names.get(header['mesh_id']) if header else None
            if name is None or _NFSU_CAR_PLACED_MESHES.search(name):
                continue
            solid = _NfsuSolidLayout(data, grouped=False)
            if solid.nfsmw and _NFSMW_CAR_PLACED_MESHES.search(name):
                continue
            if not solid.nfsmw and header.get('version') == 0x16 and _NFSU2_CAR_PLACED_MESHES.search(name):
                continue
            if solid.record_paths:
                self.solids.append((f'chunks/{i}/data', name, solid))
        super().__init__([solid.mesh for _, _, solid in self.solids])


class NfsuCarSpatialEditable(VertexRecordSpatialEditable):
    """Vertex, triangle and normal edits of a car GEOMETRY.BIN (`NfsuBinGeometry`, the model editor): each mesh as
    `NfsuSolidSpatialEditable` edits it (`nfsu_solid_position_values`: its records and bounding boxes; the normals of
    its 36 / 60-byte vertices), every mesh of the pack at once but the wheel and exhaust (`_NfsuCarLayout`); export
    space: the meshes' coordinates (the export's); the handles' parts are the meshes' exported names (shown with their
    mesh)"""

    def record_layout(self, read_data) -> _NfsuCarLayout:
        return _NfsuCarLayout(read_data)

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
        """The handles of the meshes of the pack chunks `chunks` (the meshes the viewer draws: a car's every mesh is
        too much to send at once), all without"""
        if kind not in ('vertex', 'polygon') or chunks is None:
            return super().spatial_handles(read_data, kind, chunks)
        layout = self._layout(read_data)
        wanted = {m for m, (prefix, _, _) in enumerate(layout.solids) if int(prefix.split('/')[1]) in chunks}
        vertices = self.mesh_vertices(read_data)
        if kind == 'vertex':
            normals, split_normals = self._normals(read_data)
            return [
                self._vertex_handle(read_data, i, p, normals, split_normals)
                for i, p in enumerate(vertices)
                if layout.vertex_mesh[i] in wanted
            ]
        return [
            self._polygon_handle(read_data, i, polygon, vertices)
            for i, polygon in enumerate(self.mesh_polygons(read_data))
            if polygon is not None and layout.polygons[i][0] in wanted
        ]

    def _solid(self, read_data, mesh: int) -> Tuple[str, str, _NfsuSolidLayout]:
        return self._layout(read_data).solids[mesh]

    def _record(self, read_data, mesh: int, record: int) -> dict:
        prefix, _, solid = self._solid(read_data, mesh)
        return data_at_path(read_data, f'{prefix}/{solid.record_paths[record]}')

    def record_position(self, read_data, mesh: int, record: int) -> List[float]:
        p = self._record(read_data, mesh, record)['position']
        return [p['x'], p['y'], p['z']]

    def record_normal(self, read_data, mesh: int, record: int) -> Optional[List[float]]:
        n = self._record(read_data, mesh, record).get('normal')
        return [n['x'], n['y'], n['z']] if n is not None else None

    def record_position_values(self, read_data, mesh: int, records: List[int], position: List[float]) -> Dict[str, Any]:
        prefix, _, solid = self._solid(read_data, mesh)
        values = nfsu_solid_position_values(data_at_path(read_data, prefix), solid, records, position)
        return {f'{prefix}/{path}': value for path, value in values.items()}

    def record_normal_values(self, read_data, mesh: int, records: List[int], normal: List[float]) -> Dict[str, Any]:
        if self.record_normal(read_data, mesh, records[0]) is None:
            return {}
        prefix, _, solid = self._solid(read_data, mesh)
        value = {axis: float32(c) for axis, c in zip('xyz', normal)}
        return {f'{prefix}/{solid.record_paths[r]}/normal': value for r in records}

    def mesh_vertex_part(self, read_data, index: int) -> Optional[str]:
        return self._solid(read_data, self._layout(read_data).vertex_mesh[index])[1]

    def mesh_polygon_part(self, read_data, index: int) -> Optional[str]:
        return self._solid(read_data, self._layout(read_data).polygons[index][0])[1]

    def mesh_vertex_data_path(self, read_data, index: int) -> Optional[str]:
        layout = self._layout(read_data)
        prefix, _, solid = layout.solids[layout.vertex_mesh[index]]
        return f'{prefix}/{solid.record_paths[layout.records(index)[0]]}'

    def mesh_vertex_label(self, read_data, index: int) -> str:
        layout = self._layout(read_data)
        records = layout.records(index)
        name = layout.solids[layout.vertex_mesh[index]][1]
        return f'Vertex {records[0]} of {name}' + (f', {len(records)} records' if len(records) > 1 else '')

    def mesh_polygon_label(self, read_data, index: int) -> str:
        layout = self._layout(read_data)
        mesh, triangle, _, _ = layout.polygons[index]
        _, name, solid = layout.solids[mesh]
        return f'Triangle {triangle} of {name}, material {solid.triangle_materials[triangle]}'

    def mesh_polygon_uvs(self, read_data, index: int) -> Optional[List[Optional[Dict[str, Any]]]]:
        layout = self._layout(read_data)
        mesh, _, _, records = layout.polygons[index]
        prefix, _, solid = layout.solids[mesh]
        uvs = []
        for r in records:
            vertex = self._record(read_data, mesh, r)
            path = f'{prefix}/{solid.record_paths[r]}'
            uvs.append({'path': path, 'u': vertex['u'], 'v': vertex['v'], 'shared': layout.record_users[mesh][r] > 1})
        return uvs

    def mesh_polygon_properties(self, read_data, index: int) -> Optional[Dict[str, Any]]:
        layout = self._layout(read_data)
        mesh, triangle, _, _ = layout.polygons[index]
        prefix, _, solid = layout.solids[mesh]
        properties = nfsu_solid_polygon_properties(solid, triangle)
        return {**properties, 'mesh': prefix} if properties else None

    def mesh_polygon_textures(self, read_data, indices: List[int], resource_id: str) -> List:
        # by name hash, in the car's TEXTURES.BIN, the shared one, GLOBALB (`NFSU_CAR_TEXTURE_FILES`), as the export
        # finds them
        from serializers.geometries import NFSU_CAR_TEXTURE_FILES

        hashes = [(self.mesh_polygon_properties(read_data, i) or {}).get('texture_hash') for i in indices]
        return nfsu_texture_refs(hashes, resource_id, NFSU_CAR_TEXTURE_FILES)


class NfsuBinGeometry(DummySpatialEditable, NfsuCarSpatialEditable, NfsuGeometryPack):
    """A car GEOMETRY.BIN: the geometry pack of the car's meshes and what follows it; its vertices, triangles and
    normals edited (`NfsuCarSpatialEditable`); its dummies
    (`DummySpatialEditable`) are the markers of the meshes (`nfsu_car_markers`: the lights, exhausts, side mirrors...),
    in the meshes' coordinates (the export's), each of its mesh (`part`: the exported name, `nfsu_car_mesh_names`:
    shown with it)"""

    serializer = 'NfsuBinGeometrySerializer'
    dummy_spatial_edit_description = (
        'Move the markers of the car parts: the points the game draws the lights, the exhaust effects... at'
    )

    def dummy_handles(self, read_data) -> List[SpatialHandle]:
        from serializers.geometries import nfsu_car_marker_name

        names = nfsu_car_mesh_names(read_data)
        handles = []
        for index, (path, mesh_id, marker) in enumerate(nfsu_car_markers(read_data)):
            mesh_name = names.get(mesh_id)
            handles.append(
                {
                    'id': str(index),
                    # the pack chunk of its mesh (`spatial_handles` of the meshes asked for)
                    'chunk': int(path.split('/')[1]),
                    'position': marker['matrix'][12:15],
                    'rotation': None,
                    'label': f'{nfsu_car_marker_name(marker["name_hash"])} of {mesh_name}',
                    'data_path': path,
                    'part': mesh_name,
                }
            )
        return handles

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
        if kind == 'dummy':
            return [h for h in self.dummy_handles(read_data) if chunks is None or h['chunk'] in chunks]
        return super().spatial_handles(read_data, kind, chunks)

    def dummy_values(self, read_data, handle_id: str, position: List[float]) -> Dict[str, Any]:
        path, _, marker = nfsu_car_markers(read_data)[int(handle_id)]
        matrix = list(marker['matrix'])
        matrix[12:15] = [float32(x) for x in position]
        return {f'{path}/matrix': matrix}


class NfsuSolidPack(NfsuGeometryPack):
    """A geometry pack in a chunk bundle (NFSU INGAMEB.BUN, the sections of the stream files STREAML1R*.BUN)"""

    def __init__(self, **kwargs):
        super().__init__(whole_file=False, **kwargs)

    @property
    def schema(self):
        return {
            **super().schema,
            'block_description': 'Geometry pack (Black Box "solid list") of a chunk bundle: the props of INGAMEB.BUN, '
            'the scenery objects of a section of a stream file. A sequence of chunks: the file info container, then '
            'a mesh descriptor per mesh, interleaved with zero-id padding chunks',
        }
