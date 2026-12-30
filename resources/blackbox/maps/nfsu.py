import struct
from typing import Dict, Optional

from library.read_blocks import (
    REMAINING,
    ArrayBlock,
    BitFlagsBlock,
    BytesBlock,
    DeclarativeCompoundBlock,
    DecimalBlock,
    FittedBytesBlock,
    FixedPointBlock,
    IntegerBlock,
    CountOf,
)
from library.read_blocks.strings import UTF8Block
from resources.blackbox.bitmaps.nfsu import NfsuTexturePack
from resources.blackbox.bitmaps.texture_anims import TextureAnimPack
from library.lazy import unloaded_slot
from resources.blackbox.geometries.nfsu import Chunk80034020, NfsuSolidPack
from resources.blackbox.effects import (
    Nfsu2EmitterDefinitions,
    Nfsu2EmitterInstances,
    NfsuEmitterDefinitions,
    NfsuEmitterInstances,
)
from resources.blackbox.nfsu_cars import (
    Nfsu2CarPartDatabase,
    Nfsu2CarSlotGroups,
    Nfsu2CarTypeInfos,
    NfsmwCarPartDatabase,
    NfsmwCarSlotGroups,
    NfsmwCarTypeInfos,
    NfsmwLightMaterial,
    NfsuCarPartDatabase,
    NfsuCarSkins,
    NfsuCarTypeInfos,
    NfsuLightMaterial,
)
from resources.blackbox.maps.nfs6_ps2 import (
    Nfs6Ps2TopologyTreeIndexes,
    Nfs6Ps2TopologyTreeNodes,
    Nfs6Ps2TrackPathHeader,
    Nfs6Ps2TrackPathPoints,
)
from resources.blackbox.maps.scenery import SceneryTreeNodes
from resources.blackbox.maps.nfsu2 import Nfsu2Roads
from resources.blackbox.maps.nfsmw import NfsmwRoadNetwork
from resources.blackbox.maps.blackbox_world_spatial import (
    NFSMW_WORLD_SPATIAL_EDIT_KINDS,
    NFSU2_WORLD_SPATIAL_EDIT_KINDS,
    NFSU_WORLD_SPATIAL_EDIT_KINDS,
    BlackBoxWorldSpatialEditable,
)
from resources.eac.fields.misc import Point2D, Point3D
from resources.eac.fields.numbers import IntegerAngleBlock
from resources.blackbox.chunks import (
    ChunkBlock,
    RecordsChunk,
    ZeroChunk,
    chunk_rest,
    chunks_field,
    is_name_bytes,
    peek_chunk_length,
    peek_chunk_payload,
    peek_sub_chunk_bytes,
    peek_sub_chunk_payload,
    peek_sub_chunks,
    records_to_chunk_end,
)


_SCENERY_RT = 'Run time slot (written by the game at load), 0 in the files'


class NfsuScenerySectionHeader(ChunkBlock):
    block_description = (
        'Scenery header: number of the section it belongs to. NFSU (Speed1.exe 0x4457c0) and NFSU2 (speed2.exe '
        "0x5df8a0) use it in place as the section's run time record"
    )

    CHUNK_ID = 0x00034101
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        unk0 = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {
                'description': _SCENERY_RT + ': links of the list of loaded sections (0x77a978; sections Z.. first), '
                'a loaded flag (NFSU2: byte 0 set after the first load, byte 1 mirrored for reverse races)'
            },
        )
        section_number = (
            IntegerBlock(length=4),
            {
                'description': 'Number of the section: letter index (A = 1) * 100 + number, e.g. 2617 for "Z17". '
                'Matches `number` in the streaming sections table; the game keeps the loaded sections by it (0x72a008). '
                'NFSU2: a drivable section (number % 100 in 20..39) also holds the scenery of number - 20 (its props)'
            },
        )
        unk1 = (
            BytesBlock(length=44),
            {
                'description': '8 zero bytes (no reader found), the pointers and amounts of the definitions, instances '
                'and cull nodes (run time slots), 12 zero bytes (NFSU: no reader found; NFSU2: the pointer and amount '
                'of the preculler records, then 4 bytes no reader found)'
            },
        )


class NfsuSceneryInfo(DeclarativeCompoundBlock):
    block_description = (
        'Scenery object definition: which mesh to draw, by level of detail and view. NFSU (Speed1.exe 0x445ec0) draws '
        'in the main views the first of slots 0..3 with a mesh whose `min_pixel_sizes` is at most the projected size '
        'of the object (none below the last one), slot 4 in the road reflection, slot 5 in the rear-view mirror and '
        'the environment map'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        mesh_ids = (
            ArrayBlock(child=IntegerBlock(length=4), length=6),
            {
                'description': 'Mesh ids (hashes of mesh names, `mesh_id` of mesh header chunks), 0 for none: slot 0 '
                "the full detail mesh, 1..3 lower levels of detail, 4 the road reflection's, 5 the rear-view mirror's "
                "and environment map's (none: the last of 0..3). SKYDOME and SKYDOME_ENVMAP mark where the sky is"
            },
        )
        min_pixel_sizes = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=6),
            {
                'description': 'Per slot, the least projected size in pixels the mesh is drawn at: K x R / max(d - R, '
                'R), R = `radius` + 4, d the distance of the camera to the instance, K = half the screen width / '
                'tan(half the field of view) (0x445e10); slot 0 mostly 16. 0 for slots 4 and 5'
            },
        )
        model_pointers = (
            ArrayBlock(child=IntegerBlock(length=4), length=6),
            {'description': _SCENERY_RT + ': the model of each slot', 'is_unknown': True},
        )
        facade_flags = (
            BytesBlock(length=6),
            {'description': 'No reader found; byte 0 is 1 for 8 definitions (mannequins), else 0', 'is_unknown': True},
        )
        unk1 = (IntegerBlock(length=2), {'description': '0 in every file, no reader found', 'is_unknown': True})
        radius = (
            DecimalBlock(length=4),
            {
                'description': 'Bounding sphere radius around the mesh origin (meshes in world coordinates: around the '
                'world origin), for the level of detail'
            },
        )


class NfsuSceneryInfos(ChunkBlock):
    block_description = 'Scenery object definitions'

    CHUNK_ID = 0x00034102

    class Fields(ChunkBlock.Fields):
        infos = (
            records_to_chunk_end(NfsuSceneryInfo(), 72),
            {'description': 'Definitions'},
        )


# what NFSU does with an instance of these `exclude_flags` (Speed1.exe 0x445ec0 tests view mask & (flags ^ 0x60))
NFSU_INSTANCE_FLAGS = [
    (0x01, 'hidden in split screen'),
    (0x02, 'hidden in the main views (drawn in the road reflection only)'),
    (0x04, 'hidden in reverse races'),
    (0x08, 'hidden in forward races'),
    (0x10, 'hidden (a smackable object stands in for it, set at run time)'),
    (0x20, 'drawn in the rear-view mirror and the environment map'),
    (0x40, 'drawn in the road reflection'),
    (0x100, 'raised by 2 in the environment map'),
    (0x200, 'no matrix: the mesh is in world coordinates'),
    (0x400, 'mirrored in reverse races'),
]


class NfsuSceneryInstance(DeclarativeCompoundBlock):
    block_description = 'Placed scenery object'

    class Fields(DeclarativeCompoundBlock.Fields):
        bounding_box_min = (
            Point3D(child=IntegerBlock(length=2, is_signed=True)),
            {
                'description': "Minimum corner of the bounding box in world coordinates (the placed mesh's, rounded "
                'outward): the view test of an instance of a partly visible cull node (Speed1.exe 0x40db20)'
            },
        )
        bounding_box_max = (
            Point3D(child=IntegerBlock(length=2, is_signed=True)),
            {'description': 'Maximum corner of the bounding box in world coordinates'},
        )
        info_index = (IntegerBlock(length=2), {'description': 'Index of the object definition in this scenery'})
        exclude_flags = (
            IntegerBlock(length=2),
            {
                'description': 'Flags: '
                + ', '.join(f'0x{bit:x} {meaning}' for bit, meaning in NFSU_INSTANCE_FLAGS)
                + ' (Speed1.exe 0x445ec0, 0x4462a0, smackables 0x5962e0)'
            },
        )
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Position in world coordinates, the centre of the level of detail size'},
        )
        rotation = (
            ArrayBlock(child=FixedPointBlock(length=2, fraction_bits=13, is_signed=True), length=9),
            {
                'description': 'Rotation and scale matrix 3x3, row by row. World position of a mesh vertex v is '
                'v.x * row0 + v.y * row1 + v.z * row2 + position'
            },
        )
        padding = (
            IntegerBlock(length=2),
            {'description': _SCENERY_RT + ': render flags of the frame (0x200: in the headlights)'},
        )


class NfsuSceneryInstances(ChunkBlock):
    block_description = 'Placed scenery objects'

    CHUNK_ID = 0x00034103
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        instances = (
            records_to_chunk_end(NfsuSceneryInstance(), 48),
            {'description': 'Instances'},
        )


def nfsu_section_name(number: int) -> str:
    """Name of an NFSU streaming section by its number (letter index, A = 1, * 100 + number): 2617 -> Z17"""
    letter = number // 100
    return f'{chr(ord("A") + letter - 1) if 1 <= letter <= 26 else "?"}{number % 100}'


class NfsuScenery(ChunkBlock):
    block_description = (
        'Scenery of a section: object definitions referencing meshes by id, their placements in the world and a cull '
        'tree of them (Speed1.exe 0x4457c0)'
    )

    CHUNK_ID = 0x80034100

    def peek_label(self, ctx):
        # the section of the header (`NfsuScenerySectionHeader`, aligned to 16 bytes: its number after 12 bytes)
        header = peek_sub_chunk_bytes(ctx, [0x00034101], 12, 4, alignment=0x10)
        return nfsu_section_name(int.from_bytes(header, 'little')) if header and len(header) == 4 else None

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [
                NfsuScenerySectionHeader(),
                NfsuSceneryInfos(),
                NfsuSceneryInstances(),
                SceneryTreeNodes(),
                ZeroChunk(),
            ],
            'Header, instances, definitions and the cull tree (in this order in every file)',
        )


def _nfsu2_scenery_info_names_ok(infos_payload: bytes) -> bool:
    return (
        len(infos_payload) % 68 == 0
        and len(infos_payload) > 0
        and all(is_name_bytes(infos_payload[i : i + 32]) for i in range(0, len(infos_payload), 68))
    )


class Nfsu2SceneryInfo(DeclarativeCompoundBlock):
    block_description = (
        'NFSU2 scenery object definition: which mesh to draw, by level of detail and view (speed2.exe 0x5d6570). In '
        'the main views slot 0 when the projected size of the object (K x R / max(d - R, R), R = `radius` + 6) is at '
        'least 17 pixels and its mesh has fewer than 40 triangles or size / its triangle density (the mesh header) is '
        'at least 4, else slot 1 (none below 17 pixels; split screen: slot 1 from 23). In the road reflection, the '
        'rear-view mirror and the environment map slot 2, slot 1 for instances with flag 0x400, from 32 pixels; the '
        "environment map's faces size the objects from the cube's centre (0.95 m above the car) with a focal length of "
        '256 pixels, and the road reflection never draws those of flag 0x400 (Scenery_DrawView 0x5d6ad0 with 8 skips '
        'them)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (UTF8Block(length=32), {'description': 'Object name, e.g. "SKYDOME" (not read)'})
        mesh_ids = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {
                'description': 'Mesh ids (hashes of mesh names, `mesh_id` of mesh header chunks), 0 for none: slot 0 '
                'the full detail mesh ("*_1A_*"), 1 the lower detail one ("*_1B_*", often the same), 2 the one of the '
                'reflections ("*_1Z_*"). SKYDOME and SKYDOME_ENVMAP get no model'
            },
        )
        unk_counts = (
            ArrayBlock(child=IntegerBlock(length=2), length=2),
            {
                'description': 'Never read; at most the triangle counts of the slot 0 and slot 1 meshes (the same in '
                '47 %)',
                'is_unknown': True,
            },
        )
        model_pointers = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {'description': _SCENERY_RT + ': the model of each slot (one for equal ids)'},
        )
        radius = (
            DecimalBlock(length=4),
            {'description': "Bounding sphere radius around the instances' positions, for the level of detail"},
        )
        hierarchy_key = (
            IntegerBlock(length=4),
            {
                'description': 'Never read; never 0, the same for definitions of the same meshes (a key of the tool)',
                'is_unknown': True,
            },
        )


class Nfsu2SceneryInfos(ChunkBlock):
    block_description = 'NFSU2 scenery object definitions'

    CHUNK_ID = 0x00034102

    class Fields(ChunkBlock.Fields):
        infos = (
            records_to_chunk_end(Nfsu2SceneryInfo(), 68),
            {'description': 'Definitions'},
        )


# what NFSU2 does with an instance of these `flags` (speed2.exe 0x5d6570 tests the view mask & (flags ^ 0x60))
NFSU2_INSTANCE_FLAGS = [
    (0x01, 'hidden in split screen'),
    (0x02, "hidden in the players' main views"),
    (0x04, 'hidden in reverse races'),
    (0x08, 'hidden in forward races'),
    (0x10, 'hidden; shown and hidden at run time through the scenery overrides (race barriers, smackables)'),
    (0x20, 'drawn in the rear-view mirror (with 0x40)'),
    (0x40, 'drawn in the reflections: the road, the environment map, the rear-view mirror'),
    (0x100, 'no matrix: the mesh is in world coordinates'),
    (0x200, 'mirrored on its local X in reverse races (0x5db4b0)'),
    (0x400, 'the reflections draw mesh slot 1 instead of 2; not in the road reflection'),
    (0x8000, 'run time: lit by the headlights this frame'),
]


class Nfsu2SceneryInstance(DeclarativeCompoundBlock):
    block_description = 'NFSU2 placed scenery object'

    class Fields(DeclarativeCompoundBlock.Fields):
        bounding_box_min = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': "Minimum corner of the bounding box in world coordinates (the placed mesh's): the view "
                'test of an instance of a partly visible cull node'
            },
        )
        bounding_box_max = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Maximum corner of the bounding box in world coordinates'},
        )
        info_index = (IntegerBlock(length=2), {'description': 'Index of the object definition in this scenery'})
        flags = (
            IntegerBlock(length=2),
            {
                'description': 'Flags: '
                + ', '.join(f'0x{bit:x} {meaning}' for bit, meaning in NFSU2_INSTANCE_FLAGS)
                + ' (speed2.exe 0x5d6570, 0x5d6ad0)'
            },
        )
        preculler_index = (
            IntegerBlock(length=4, is_signed=True),
            {'description': 'Index of its record in the preculler chunk 0x00034106: where the camera does not see it'},
        )
        position = (Point3D(child=DecimalBlock(length=4)), {'description': 'Position in world coordinates'})
        rotation = (
            ArrayBlock(child=FixedPointBlock(length=2, fraction_bits=13, is_signed=True), length=9),
            {
                'description': 'Rotation and scale matrix 3x3, row by row. World position of a mesh vertex v is '
                'v.x * row0 + v.y * row1 + v.z * row2 + position'
            },
        )
        padding = (IntegerBlock(length=2), {'description': '0 in every file, not read'})


class Nfsu2SceneryInstances(ChunkBlock):
    block_description = 'NFSU2 placed scenery objects'

    CHUNK_ID = 0x00034103
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        instances = (
            records_to_chunk_end(Nfsu2SceneryInstance(), 64),
            {'description': 'Instances'},
        )


class Nfsu2SceneryTreeNode(DeclarativeCompoundBlock):
    block_description = 'A node of the NFSU2 cull tree: a box holding instances or other nodes'

    class Fields(DeclarativeCompoundBlock.Fields):
        bounding_box_min = (Point3D(child=DecimalBlock(length=4)), {'description': 'Minimum corner of the box'})
        bounding_box_max = (Point3D(child=DecimalBlock(length=4)), {'description': 'Maximum corner of the box'})
        children_amount = (IntegerBlock(length=2), {'description': 'Amount of children used (1..5)'})
        children = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=5),
            {'description': 'Children: an instance index (>= 0) or minus a node index; 0 when unused'},
        )


class Nfsu2SceneryTree(ChunkBlock):
    block_description = (
        'NFSU2 cull tree of the scenery (speed2.exe 0x5d69b0): node 0 the root, every instance in one node; a node out '
        "of the view is skipped with what it holds, a partly visible one's instances are tested by their boxes"
    )

    CHUNK_ID = 0x00034104

    class Fields(ChunkBlock.Fields):
        nodes = (records_to_chunk_end(Nfsu2SceneryTreeNode(), 36), {'description': 'Nodes'})


class Nfsu2SceneryHookups(ChunkBlock):
    block_description = (
        'NFSU2 hookups of the scenery overrides: pairs (override index in the location bundle chunk 0x00034107, '
        'instance index). On the first load of the section the overrides set their flags to the instances, so a '
        'section read again shows what it showed before (speed2.exe 0x5df8a0)'
    )

    CHUNK_ID = 0x00034105

    class Fields(ChunkBlock.Fields):
        hookups = (
            records_to_chunk_end(ArrayBlock(child=IntegerBlock(length=2), length=2), 4),
            {'description': 'Override index, instance index'},
        )


class Nfsu2SceneryPreculler(ChunkBlock):
    block_description = (
        'NFSU2 preculler of the scenery: 128-byte records, each a 32 x 32 bit grid of 32 m cells (wrapping every 1024 '
        'm; bit ((y >> 5) & 31) x 32 + ((x >> 5) & 31), lowest bit first): an instance (`preculler_index`) is not '
        'drawn while the camera is in a cell whose bit is set (speed2.exe 0x5d6570; off at low camera speeds and in '
        'the cells of TRACKS/PrecullerBooBooScript.hoo)'
    )

    CHUNK_ID = 0x00034106

    class Fields(ChunkBlock.Fields):
        records = (records_to_chunk_end(BytesBlock(length=128), 128), {'description': 'Bit grids'})


class Nfsu2Scenery(ChunkBlock):
    block_description = (
        'NFSU2 scenery of a section (speed2.exe 0x5df8a0): header, instances (float bounding box), object '
        'definitions (named, 3 mesh slots), the cull tree, the override hookups, the preculler. Told apart from NFSU '
        'scenery by the definitions: every NFSU2 one starts with a name. A drivable section (number % 100 in 20..39) '
        'holds two sceneries: its own and the props scenery of number - 20'
    )

    CHUNK_ID = 0x80034100

    peek_label = NfsuScenery.peek_label

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [
                NfsuScenerySectionHeader(),
                Nfsu2SceneryInfos(),
                Nfsu2SceneryInstances(),
                Nfsu2SceneryTree(),
                Nfsu2SceneryHookups(),
                Nfsu2SceneryPreculler(),
                ZeroChunk(),
            ],
            'Header, instances, definitions, cull tree, override hookups (some sections), preculler',
        )

    def matches_chunk(self, ctx) -> bool:
        infos = peek_sub_chunk_payload(ctx, 0x00034102)
        return infos is not None and _nfsu2_scenery_info_names_ok(infos)


def _nfsmw_scenery_info_names_ok(infos_payload: bytes) -> bool:
    return (
        len(infos_payload) % 72 == 0
        and len(infos_payload) > 0
        and all(is_name_bytes(infos_payload[i : i + 24]) for i in range(0, len(infos_payload), 72))
        and not _nfsu2_scenery_info_names_ok(infos_payload)
    )


class NfsmwSceneryInfo(DeclarativeCompoundBlock):
    block_description = (
        'NFSMW scenery object definition: which mesh to draw, by level of detail and view (speed.exe 0x729120): in the '
        'main views slot 0 at world detail 2 or 3 when its mesh has fewer than 40 triangles, is nearer than 25 or its '
        'projected size (K x R / max(d - R, R), R = `radius` + 6) / its triangle density is at least 8.7, else slot 2 '
        '(none below 18 pixels; split screen: slot 2 from 23); in the reflections (the road, the rear-view mirror, the '
        'environment map) slot 3 (slot 2 for instances with flag 0x80, slot 0 with 0x100 or 0x1000000) from 32 pixels'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (UTF8Block(length=24), {'description': 'Object name, e.g. "XO_StreetLightCb_1b_00" (not read)'})
        mesh_ids = (
            ArrayBlock(child=IntegerBlock(length=4), length=4),
            {
                'description': 'Mesh ids (hashes of mesh names, `mesh_id` of mesh header chunks), 0 for none: slot 0 '
                'the full detail mesh ("*_1A_*"), 1 the fallback of an empty slot 0 or 2 (never picked itself, mostly '
                'the same as 0), 2 the lower detail one ("*_1C_*"), 3 the one of the reflections ("*_1Z_*"). SKYDOME '
                'and SKY_SPECULAR get no model'
            },
        )
        model_pointers = (
            ArrayBlock(child=IntegerBlock(length=4), length=4),
            {'description': _SCENERY_RT + ': the model of each slot (one for equal ids)'},
        )
        radius = (
            DecimalBlock(length=4),
            {'description': "Bounding sphere radius around the instances' positions, for the level of detail"},
        )
        mesh_checksum = (
            IntegerBlock(length=4),
            {
                'description': 'Never read; never 0, the same for definitions of the same meshes (a key of the tool)',
                'is_unknown': True,
            },
        )
        hierarchy_name_hash = (
            IntegerBlock(length=4),
            {
                'description': 'Key of its hierarchy in the location bundle chunk 0x8003410B (the mesh id of its root, '
                "e.g. slot 0's), 0 for none: the parts a smackable breaks into"
            },
        )
        hierarchy_pointer = (IntegerBlock(length=4), {'description': _SCENERY_RT + ': the hierarchy'})


class NfsmwSceneryInfos(ChunkBlock):
    block_description = 'NFSMW scenery object definitions'

    CHUNK_ID = 0x00034102

    class Fields(ChunkBlock.Fields):
        infos = (
            records_to_chunk_end(NfsmwSceneryInfo(), 72),
            {'description': 'Definitions'},
        )


# what NFSMW does with an instance of these `exclude_flags` (speed.exe 0x729120 tests (flags ^ 0xffffff60) & the view
# mask & 0x80000ff)
NFSMW_INSTANCE_FLAGS = [
    (0x1, 'hidden in split screen'),
    (0x2, "hidden in the players' views, the rear-view mirror and the environment map (drawn in the road reflection)"),
    (0x4, 'hidden while racing'),
    (0x10, 'hidden; shown and hidden at run time through the scenery overrides (race barriers, groups, smackables)'),
    (0x20, 'drawn in the rear-view mirror (with 0x40)'),
    (0x40, 'drawn in the reflections (as 0x8000000)'),
    (0x80, 'the reflections draw mesh slot 2; not in the road reflection'),
    (0x100, 'a baked shadow mesh (SHD_*): left out at shadow detail 2 and above; the reflections draw slot 0'),
    (0x200, 'no matrix: the mesh is in world coordinates'),
    (0x400, 'run time: flipped by its group (with 0x800000: mirrored on its local X)'),
    (0x10000, 'run time: lit by the headlights this frame'),
    (0x40000, 'hidden at world detail 3'),
    (0x80000, 'drawn at world detail 3 only'),
    (0x100000, "casts a shadow (static: merged into the section's shadow mesh at load)"),
    (0x200000, 'casts a shadow (as 0x100000)'),
    (0x800000, 'flipped with its race barrier group'),
    (0x1000000, 'the reflections draw mesh slot 0'),
    (0x2000000, 'projected size + 10 for the level of detail'),
    (0x8000000, 'drawn in the reflections (as 0x40)'),
    (0x40000000, 'a smackable (its group SMOKEABLE): casts a shadow in every shadow pass'),
]


class NfsmwSceneryInstance(DeclarativeCompoundBlock):
    block_description = 'NFSMW placed scenery object'

    class Fields(DeclarativeCompoundBlock.Fields):
        bounding_box_min = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': "Minimum corner of the bounding box in world coordinates (the placed mesh's): the view "
                'test of an instance of a partly visible cull node'
            },
        )
        bounding_box_max = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Maximum corner of the bounding box in world coordinates'},
        )
        exclude_flags = (
            IntegerBlock(length=4),
            {
                'description': 'Flags: '
                + ', '.join(f'0x{bit:x} {meaning}' for bit, meaning in NFSMW_INSTANCE_FLAGS)
                + '; 0x8000 (on 95 %), 0x10000000, 0x20000000 no reader found (speed.exe 0x729120, 0x723fa0)'
            },
        )
        preculler_info_index = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'Index of its record in the preculler chunk 0x00034107: where the camera does not see it'},
        )
        lighting_context_number = (
            IntegerBlock(length=2, is_signed=True),
            {'description': '-1 in every file, no reader found', 'is_unknown': True},
        )
        position = (Point3D(child=DecimalBlock(length=4)), {'description': 'Position in world coordinates'})
        rotation = (
            ArrayBlock(child=FixedPointBlock(length=2, fraction_bits=13, is_signed=True), length=9),
            {
                'description': 'Rotation and scale matrix 3x3, row by row. World position of a mesh vertex v is '
                'v.x * row0 + v.y * row1 + v.z * row2 + position'
            },
        )
        info_index = (IntegerBlock(length=2), {'description': 'Index of the object definition in this scenery'})


class NfsmwSceneryInstances(ChunkBlock):
    block_description = 'NFSMW placed scenery objects'

    CHUNK_ID = 0x00034103
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        instances = (
            records_to_chunk_end(NfsmwSceneryInstance(), 64),
            {'description': 'Instances'},
        )


class NfsmwSceneryTree(Nfsu2SceneryTree):
    block_description = (
        "NFSMW cull tree of the scenery (speed.exe 0x729640): NFSU2's (`Nfsu2SceneryTree`) as 0x00034105"
    )

    CHUNK_ID = 0x00034105


class NfsmwSceneryHookups(Nfsu2SceneryHookups):
    block_description = (
        'NFSMW hookups of the scenery overrides (the location bundle chunk 0x00034108): applied at every load of the '
        "section; NFSU2's (`Nfsu2SceneryHookups`) as 0x00034106"
    )

    CHUNK_ID = 0x00034106


class NfsmwSceneryPreculler(Nfsu2SceneryPreculler):
    block_description = (
        "NFSMW preculler of the scenery: NFSU2's 32 x 32 bit grids (`Nfsu2SceneryPreculler`) as 0x00034107; on by "
        'default (speed.exe 0x729120)'
    )

    CHUNK_ID = 0x00034107


class NfsmwScenery(ChunkBlock):
    block_description = (
        'NFSMW scenery of a section (speed.exe 0x7311f0): header, instances, object definitions (named, 4 mesh slots), '
        'the cull tree, the override hookups, the preculler (some sections). Told apart from NFSU and NFSU2 scenery by '
        'the definitions: every one starts with a 24-byte name. A drivable section without a props section of its own '
        'holds two sceneries: its own and the props scenery of number - 40'
    )

    CHUNK_ID = 0x80034100

    peek_label = NfsuScenery.peek_label

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [
                NfsuScenerySectionHeader(),
                NfsmwSceneryInfos(),
                NfsmwSceneryInstances(),
                NfsmwSceneryTree(),
                NfsmwSceneryHookups(),
                NfsmwSceneryPreculler(),
                ZeroChunk(),
            ],
            'Header, instances, definitions, cull tree, override hookups, preculler',
        )

    def matches_chunk(self, ctx) -> bool:
        infos = peek_sub_chunk_payload(ctx, 0x00034102)
        return infos is not None and _nfsmw_scenery_info_names_ok(infos)


class NfsuStreamingSection(DeclarativeCompoundBlock):
    block_description = (
        "Location of a streamed section in the STREAM*.BUN file. NFSU's streamer (Speed1.exe 0x4442a0..0x445450) "
        'uses the record in place'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (UTF8Block(length=8), {'description': 'Section name, e.g. "A37"'})
        number = (
            IntegerBlock(length=4),
            {
                'description': 'Section number (low 16 bits: letter index (A = 1) * 100 + number); byte 2 the preload '
                "flag (0x10000: loaded while the race loads, 0x444b50: the race's route and texture sections), "
                'byte 3 a run time slot (wanted)'
            },
        )
        unk0 = (
            IntegerBlock(length=4),
            {'description': 'Run time slot, 0 in the files: the state (1 memory, 2 reading, 3 loaded)'},
        )
        unk1 = (
            IntegerBlock(length=4),
            {
                'description': 'File of the section: 1 TRACKS\\STREAM<location>.BUN, 2 TRACKS\\STREAM<location>_<race>.BUN '
                '(section Y0), 0 the placeholder "--" (never loaded)'
            },
        )
        offset = (IntegerBlock(length=4), {'description': 'Offset of the section in the stream file (0x800-aligned)'})
        size = (IntegerBlock(length=4), {'description': 'Size of the section in the stream file, read at once'})
        size2 = (
            IntegerBlock(length=4),
            {
                'description': 'Size the section keeps in memory: `size` without the pixel data of its texture packs, '
                'which the game loads into the textures and frees (0x447d90)'
            },
        )
        hash = (
            IntegerBlock(length=4),
            {
                'description': 'Byte sum of the section (scenery sections: without the lengths of their padding chunks); no reader found'
            },
        )
        unk2 = (
            BytesBlock(length=20),
            {'description': 'Run time slots, 0 in the files: when it was last wanted, its read and memory'},
        )


class NfsuStreamingSections(ChunkBlock):
    block_description = (
        'Table of streamed sections: where the world sections of the race lie in the '
        'STREAM*.BUN file. NFSU2 keeps its scenery overrides under this id (`Nfsu2SceneryOverrides`)'
    )

    CHUNK_ID = 0x00034107

    class Fields(ChunkBlock.Fields):
        sections = (
            records_to_chunk_end(NfsuStreamingSection(), 56),
            {'description': 'Sections'},
        )

    def matches_chunk(self, ctx) -> bool:
        # NFSU2's scenery overrides have this id (8-byte records), its sections table is chunk 0x00034110
        if peek_chunk_length(ctx) % 56:
            return False
        name = peek_chunk_payload(ctx, 8)
        return len(name) == 8 and name[0] != 0 and is_name_bytes(name)


class Nfsu2StreamingSection(DeclarativeCompoundBlock):
    block_description = (
        'NFSU2: location of a streamed section in the STREAM*.BUN file (speed2.exe 0x5da7a0 and the track streamer '
        '0x5e6230...). Kinds by name: X geometry, Y textures, Z0 always drawn, A..T with number % 100 in 20..39 the '
        'drivable sections (terrain, their props scenery number - 20, topology, lights, triggers), 1..19 more props, '
        '40..99 extras and panoramas (unloaded first)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (UTF8Block(length=8), {'description': 'Section name, e.g. "A37"'})
        number = (
            IntegerBlock(length=2),
            {'description': 'Section number: letter index (A = 1) * 100 + number, as the scenery header'},
        )
        unused = (IntegerBlock(length=1), {'description': '0 in every file'})
        wanted = (IntegerBlock(length=1), {'description': _SCENERY_RT + ': one bit per player wanting it'})
        unk0 = (
            IntegerBlock(length=4),
            {'description': _SCENERY_RT + ': state, 0 none, 1 memory, 2 reading, 3 read, 4 loaded'},
        )
        unk1 = (
            IntegerBlock(length=4),
            {'description': 'File: 1 the STREAM<location>.BUN file, 0 none (the section "--")'},
        )
        offset = (IntegerBlock(length=4), {'description': 'Offset of the section in the stream file (2048-aligned)'})
        size = (
            IntegerBlock(length=4),
            {'description': 'Size of the section in the stream file, without padding to 2048 bytes: read in one piece'},
        )
        size2 = (
            IntegerBlock(length=4),
            {
                'description': 'Size kept in memory: `size` without the payload of the texture pixel data chunk '
                '0xB3320000 (moved into textures at load)'
            },
        )
        unk2 = (
            IntegerBlock(length=4),
            {
                'description': 'Key of the file order, not read: X0 10, Z0 20, Y0 30, Yn 2000 + n, Xn 3000 + n, the '
                'drivable sections 10000 + number, the others 20000 + number; the stream file lays the sections out '
                'in this order'
            },
        )
        center = (
            Point2D(child=DecimalBlock(length=4)),
            {
                'description': 'About the centre (X, Y) of what the section holds, 0 for X, Y, Z and "--"; no reader '
                "found (the world editor's node of the section)"
            },
        )
        radius = (DecimalBlock(length=4), {'description': 'Radius of what the section holds; no reader found'})
        hash = (IntegerBlock(length=4), {'description': 'No reader found', 'is_unknown': True})
        unk3 = (
            BytesBlock(length=28),
            {'description': _SCENERY_RT + ': frames wanted and read, the memory, its group and size'},
        )


class Nfsu2StreamingSections(ChunkBlock):
    block_description = (
        'NFSU2 table of streamed sections: where the world sections of the location lie in the STREAM*.BUN file'
    )

    CHUNK_ID = 0x00034110

    class Fields(ChunkBlock.Fields):
        sections = (
            records_to_chunk_end(Nfsu2StreamingSection(), 80),
            {'description': 'Sections'},
        )


class Nfsu2SceneryOverride(DeclarativeCompoundBlock):
    block_description = (
        'NFSU2 override of a scenery instance: flags the game writes to it (speed2.exe 0x5d6430, 0x5db0e0), kept loaded '
        'with the location while sections come and go'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        section_number = (IntegerBlock(length=2), {'description': 'Number of the scenery (its header)'})
        instance_index = (IntegerBlock(length=2), {'description': 'Index of the instance in that scenery'})
        flags = (
            IntegerBlock(length=2),
            {'description': 'Flags of the instance (`Nfsu2SceneryInstance.flags`): its group shown clears 0x10'},
        )
        groups = (
            IntegerBlock(length=1),
            {'description': 'Amount of scenery groups (0x00034108) listing it; a smackable takes one of 1'},
        )
        unused = (IntegerBlock(length=1), {'description': '0 in every file'})


class Nfsu2SceneryOverrides(ChunkBlock):
    block_description = (
        'NFSU2 scenery overrides of the location bundle (TRACKS/L4RA.BUN): the instances the race barriers, groups and '
        'smackables show and hide'
    )

    CHUNK_ID = 0x00034107

    class Fields(ChunkBlock.Fields):
        overrides = (records_to_chunk_end(Nfsu2SceneryOverride(), 8), {'description': 'Overrides'})

    def matches_chunk(self, ctx) -> bool:
        # empty in L4RR.BUN (no overrides); NFSU's sections table of this id has named records
        return peek_chunk_length(ctx) % 8 == 0


class Nfsu2SceneryGroup(DeclarativeCompoundBlock):
    block_description = (
        'NFSU2 scenery group: overrides shown together (race barriers BARRIERS_<race>, PLAYER_BARRIERS_<race>, '
        'FREE_ROAM, SMOKEABLE...): enabling it clears flag 0x10 of its overrides (speed2.exe 0x5710a0)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (ArrayBlock(child=IntegerBlock(length=4), length=2), {'description': _SCENERY_RT + ': list links'})
        name = (UTF8Block(length=32), {'description': 'Group name'})
        name_hash = (IntegerBlock(length=4), {'description': 'Hash of the name (`bin_hash`)'})
        enabled = (IntegerBlock(length=4), {'description': _SCENERY_RT + ': whether it is shown'})
        num_overrides = (
            IntegerBlock(length=4, programmatic_value=CountOf('overrides')),
            {'usage': 'io,doc', 'description': 'Amount of overrides'},
        )
        overrides = (
            ArrayBlock(child=IntegerBlock(length=2), length='num_overrides'),
            {'description': 'Indexes of its overrides in the overrides chunk 0x00034107'},
        )
        padding = (
            FittedBytesBlock(length=(lambda ctx: 2 * (len(ctx.data('overrides')) % 2), 'to a multiple of 4 bytes')),
            {'description': '0'},
        )


class Nfsu2SceneryGroups(RecordsChunk):
    block_description = 'NFSU2 scenery groups of the location bundle (speed2.exe 0x5db2e0)'

    CHUNK_ID = 0x00034108
    RECORD_HEADER_SIZE = 0x34

    @staticmethod
    def record_size(payload: bytes, pos: int) -> Optional[int]:
        return (0x34 + 2 * int.from_bytes(payload[pos + 0x30 : pos + 0x34], 'little') + 3) & ~3

    class Fields(RecordsChunk.Fields):
        groups = (records_to_chunk_end(Nfsu2SceneryGroup()), {'description': 'Groups'})


class BlackBoxDataMapHeader(ChunkBlock):
    block_description = 'Header of a data map (speed2.exe 0x5fa3b0)'

    CHUNK_ID = 0x0003B602

    class Fields(ChunkBlock.Fields):
        name_hash = (
            IntegerBlock(length=4),
            {
                'description': '`bin_hash` of the name the game binds it by (speed2.exe 0x77f750..0x77f810, 0x77e940): '
                '"Normal Fog", "Night Normal Fog", "Night Raining Fog", "Fog Blend Distance", "Horizon Fog '
                'Visibility", "Sunrise Screen Tint", "Night Screen Tint", "Rain", "Wind"'
            },
        )
        min_x = (DecimalBlock(length=4), {'description': 'West edge of the area the quad tree covers'})
        min_y = (DecimalBlock(length=4), {'description': 'South edge'})
        max_x = (DecimalBlock(length=4), {'description': 'East edge'})
        max_y = (DecimalBlock(length=4), {'description': 'North edge'})
        num_nodes = (IntegerBlock(length=4), {'description': 'Nodes of the quad tree (0: none, the first record)'})
        num_records = (IntegerBlock(length=4), {'description': 'Records'})
        record_size = (IntegerBlock(length=4), {'description': 'Bytes of a record'})
        num_fields = (IntegerBlock(length=4), {'description': 'Fields of a record'})


class BlackBoxDataMapFieldTypes(ChunkBlock):
    block_description = 'Types of the fields of a data map'

    CHUNK_ID = 0x0003B603

    class Fields(ChunkBlock.Fields):
        types = (
            records_to_chunk_end(IntegerBlock(length=4), 4),
            {
                'description': "Per field: 0 a float blended towards the new place's value by the distance moved "
                '(0x5fa570: the share of "Fog Blend Distance" the camera moved since the last sample), 1 taken as it '
                'is'
            },
        )


class BlackBoxDataMapFieldOffsets(ChunkBlock):
    block_description = 'Offsets of the fields in a record of a data map'

    CHUNK_ID = 0x0003B604

    class Fields(ChunkBlock.Fields):
        offsets = (records_to_chunk_end(IntegerBlock(length=4), 4), {'description': 'Byte offset of each field'})


class BlackBoxDataMapRecords(ChunkBlock):
    block_description = 'Records of a data map'

    CHUNK_ID = 0x0003B605

    class Fields(ChunkBlock.Fields):
        records = (
            chunk_rest(),
            {'description': '`num_records` records of `record_size` bytes, each field a float at its offset'},
        )


class BlackBoxDataMapSmallTree(ChunkBlock):
    block_description = 'Quad tree of a data map with byte indexes (speed2.exe 0x5f0930)'

    CHUNK_ID = 0x0003B607

    class Fields(ChunkBlock.Fields):
        nodes = (
            records_to_chunk_end(ArrayBlock(child=IntegerBlock(length=1), length=4), 4),
            {
                'description': "Nodes from the root, over the header's area halved at each level: a node whose first "
                'value is 0 is a leaf, its second the record of the place; else the nodes of (x < middle, y < middle), '
                '(x < middle, y >= middle), (x >= middle, y < middle), (x >= middle, y >= middle)'
            },
        )


class BlackBoxDataMapTree(ChunkBlock):
    block_description = 'Quad tree of a data map with 16-bit indexes (speed2.exe 0x5f0a30)'

    CHUNK_ID = 0x0003B608

    class Fields(ChunkBlock.Fields):
        nodes = (
            records_to_chunk_end(ArrayBlock(child=IntegerBlock(length=2), length=4), 8),
            {'description': "Nodes as the byte tree's (0x0003B607)"},
        )


class BlackBoxDataMap(ChunkBlock):
    block_description = (
        'A data map: records of values by the place on the ground plane, found by a quad tree (speed2.exe 0x5fa4e0); '
        'the fog of NFSU2 (speed2.exe 0x614300) samples "Normal Fog" and "Night Normal Fog" at the camera'
    )

    CHUNK_ID = 0x8003B601

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [
                BlackBoxDataMapHeader(),
                BlackBoxDataMapFieldTypes(),
                BlackBoxDataMapFieldOffsets(),
                BlackBoxDataMapRecords(),
                BlackBoxDataMapSmallTree(),
                BlackBoxDataMapTree(),
            ],
            'Header, field types and offsets, records, quad tree',
        )


class BlackBoxDataMaps(ChunkBlock):
    block_description = (
        'Data maps of the location bundle (NFSU2 `TRACKS/L4R<x>.BUN`, NFSMW `TRACKS/L2RA.BUN`; speed2.exe loader '
        "0x60b810): values by place, bound by name to the game's users (the fog, screen tints, rain, wind)"
    )

    CHUNK_ID = 0x8003B600

    class Fields(ChunkBlock.Fields):
        maps = chunks_field([BlackBoxDataMap()], 'Data maps')


class Nfsu2StreamerBarriers(ChunkBlock):
    block_description = (
        'NFSU2 streamer barriers: 2D segments; the track streamer drops a predicted section whose path crosses one '
        '(speed2.exe 0x5e4f20)'
    )

    CHUNK_ID = 0x00034112

    class Fields(ChunkBlock.Fields):
        barriers = (
            records_to_chunk_end(ArrayBlock(child=DecimalBlock(length=4), length=4), 16),
            {'description': 'Segments x0, y0, x1, y1'},
        )


class NfsmwSceneryOverride(DeclarativeCompoundBlock):
    block_description = (
        'NFSMW override of a scenery instance: the low 16 bits of its flags the game writes to it (speed.exe 0x723c90, '
        '0x728850; with flag 0x800000 and 0x400 changed, the matrix mirrored on local X)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        section_number = (IntegerBlock(length=2), {'description': 'Number of the scenery (its header)'})
        instance_index = (IntegerBlock(length=2), {'description': 'Index of the instance in that scenery'})
        flags = (
            IntegerBlock(length=2),
            {'description': 'Low 16 bits of the flags (`NfsmwSceneryInstance.exclude_flags`)'},
        )


class NfsmwSceneryOverrides(ChunkBlock):
    block_description = (
        'NFSMW scenery overrides of the location bundle (TRACKS/L2RA.BUN), sorted by the low byte of the section '
        'number: the instances the race barriers, groups and smackables show, hide and flip'
    )

    CHUNK_ID = 0x00034108

    class Fields(ChunkBlock.Fields):
        overrides = (records_to_chunk_end(NfsmwSceneryOverride(), 6), {'description': 'Overrides'})

    def matches_chunk(self, ctx) -> bool:
        length = peek_chunk_length(ctx)
        return length > 0 and length % 6 == 0


class NfsmwSceneryGroup(DeclarativeCompoundBlock):
    block_description = (
        'NFSMW scenery group: overrides shown together (SMOKEABLE, SCENERY_GROUP_DOOR, the race barriers named by the '
        'race attributes, "*" first: flipped). Enabling it clears 0x10 and 0x400 of its overrides, sets 0x400 when '
        'flipped (speed.exe 0x72b9c0); disabling sets 0x10'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (ArrayBlock(child=IntegerBlock(length=4), length=2), {'description': 'List links (11, 11 in the file)'})
        name_hash = (IntegerBlock(length=4), {'description': 'Hash of the name'})
        state_index = (IntegerBlock(length=2), {'description': 'Index of its state in the group state table'})
        num_overrides = (
            IntegerBlock(length=2, programmatic_value=CountOf('overrides')),
            {'usage': 'io,doc', 'description': 'Amount of overrides'},
        )
        unk = (IntegerBlock(length=1), {'description': '1 in most, no reader found', 'is_unknown': True})
        flag = (IntegerBlock(length=1), {'description': 'Copied to the state and the 0x0003414D records'})
        padding0 = (IntegerBlock(length=2), {'description': '0'})
        overrides = (
            ArrayBlock(child=IntegerBlock(length=2), length='num_overrides'),
            {'description': 'Indexes of its overrides in the overrides chunk 0x00034108'},
        )
        padding = (
            FittedBytesBlock(length=(lambda ctx: 2 * (len(ctx.data('overrides')) % 2), 'to a multiple of 4 bytes')),
            {'description': '0'},
        )


class NfsmwSceneryGroups(RecordsChunk):
    block_description = 'NFSMW scenery groups of the location bundle (speed.exe 0x728c00)'

    CHUNK_ID = 0x00034109
    RECORD_HEADER_SIZE = 0x14

    @staticmethod
    def record_size(payload: bytes, pos: int) -> Optional[int]:
        return (0x14 + 2 * int.from_bytes(payload[pos + 0xE : pos + 0x10], 'little') + 3) & ~3

    class Fields(RecordsChunk.Fields):
        groups = (records_to_chunk_end(NfsmwSceneryGroup()), {'description': 'Groups'})


class NfsmwSceneryHierarchyNode(DeclarativeCompoundBlock):
    block_description = 'A part of an NFSMW scenery hierarchy'

    class Fields(DeclarativeCompoundBlock.Fields):
        name_hash = (IntegerBlock(length=4), {'description': 'Hash of the node name (0x9756df79 at the root)'})
        mesh_id = (IntegerBlock(length=4), {'description': 'Mesh id of the part'})
        model = (IntegerBlock(length=4), {'description': _SCENERY_RT + ': its model'})
        depth = (IntegerBlock(length=1), {'description': 'Depth in the hierarchy'})
        parent = (IntegerBlock(length=1, is_signed=True), {'description': 'Index of the parent node, -1 at the root'})
        children_amount = (IntegerBlock(length=1), {'description': 'Amount of children'})
        unk = (
            IntegerBlock(length=1),
            {'description': '1 at the root, mostly the node amount elsewhere', 'is_unknown': True},
        )


class NfsmwSceneryHierarchy(DeclarativeCompoundBlock):
    block_description = (
        'NFSMW scenery hierarchy: the parts of an object, those a smackable breaks into (speed.exe 0x72e9b0, 0x681455)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        key = (
            IntegerBlock(length=4),
            {'description': 'Key: the mesh id of node 0 (`hierarchy_name_hash` of definitions)'},
        )
        num_nodes = (
            IntegerBlock(length=1, programmatic_value=CountOf('nodes')),
            {'usage': 'io,doc', 'description': 'Amount of nodes'},
        )
        padding = (BytesBlock(length=3), {'description': '0'})
        nodes = (ArrayBlock(child=NfsmwSceneryHierarchyNode(), length='num_nodes'), {'description': 'Nodes'})


class NfsmwSceneryHierarchyChunk(RecordsChunk):
    block_description = 'An NFSMW scenery hierarchy'

    CHUNK_ID = 0x0003410C
    RECORD_HEADER_SIZE = 8

    @staticmethod
    def record_size(payload: bytes, pos: int) -> Optional[int]:
        return 8 + 16 * payload[pos + 4]

    class Fields(RecordsChunk.Fields):
        hierarchies = (records_to_chunk_end(NfsmwSceneryHierarchy()), {'description': 'Hierarchy'})


class NfsmwSceneryHierarchies(ChunkBlock):
    block_description = 'NFSMW scenery hierarchies of the location bundle, one chunk 0x0003410C each'

    CHUNK_ID = 0x8003410B

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field([NfsmwSceneryHierarchyChunk()], 'Hierarchies')


def _section_names_ok(ctx, record_size: int) -> bool:
    length = peek_chunk_length(ctx)
    if length == 0 or length % record_size:
        return False
    payload = peek_chunk_payload(ctx, length)
    return all(is_name_bytes(payload[i : i + 8]) for i in range(0, length, record_size))


class NfsmwStreamingSection(DeclarativeCompoundBlock):
    block_description = (
        'NFSMW: location of a streamed section in the STREAM*.BUN file (speed.exe 0x72bd60 and the track streamer '
        '0x72dac0...). Kinds by name: X geometry, Y textures, V shared props (geometry and textures), Z0 always drawn, '
        'A..T with number % 100 in 40..79 the drivable sections (their props scenery number - 40, smackables, camera '
        'ground, sound triggers, emitters), the others props'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (UTF8Block(length=8), {'description': 'Section name, e.g. "T26"'})
        number = (
            IntegerBlock(length=2),
            {'description': 'Section number: letter index (A = 1) * 100 + number, as the scenery header'},
        )
        unused = (IntegerBlock(length=1), {'description': '0 in every file'})
        wanted = (IntegerBlock(length=1), {'description': _SCENERY_RT + ': one bit per player wanting it'})
        unk0 = (
            IntegerBlock(length=4),
            {'description': _SCENERY_RT + ': state, 0 none, 1 memory, 2 reading, 3 read, 4 loaded'},
        )
        unk1 = (IntegerBlock(length=4), {'description': 'File: 1 the STREAM<location>.BUN file'})
        offset = (IntegerBlock(length=4), {'description': 'Offset of the section in the stream file (2048-aligned)'})
        size = (
            IntegerBlock(length=4),
            {'description': 'Size of the section in memory, without padding to 2048 bytes'},
        )
        size2 = (
            IntegerBlock(length=4),
            {
                'description': 'Size of the section in the file: read through a decompressing reader when it differs '
                'from `size` (equal in every file)'
            },
        )
        size3 = (
            IntegerBlock(length=4),
            {
                'description': 'Size kept in memory: `size` without the payloads of the texture pixel data chunks '
                '0xB3320000'
            },
        )
        unk2 = (
            IntegerBlock(length=4),
            {
                'description': 'Key of the load order: X0 10, Z0 20, Y0 30, Yn 2000 + n, Xn 3000 + n, Vn 4000 + n, the '
                'drivable sections 10000 + number, the others 20000 + number; the priority is the distance class x '
                '100000 + it, and the stream file lays the sections out in this order'
            },
        )
        center = (
            Point2D(child=DecimalBlock(length=4)),
            {'description': 'Centre (X, Y) of the section, for its distance class; 0 for U..Z sections'},
        )
        radius = (DecimalBlock(length=4), {'description': 'Radius of the section, not read'})
        hash = (IntegerBlock(length=4), {'description': 'Not read', 'is_unknown': True})
        unk3 = (
            BytesBlock(length=36),
            {
                'description': _SCENERY_RT + ': frames wanted and read, its priority, the memory, its group, the size '
                'kept, the boundary'
            },
        )


class NfsmwStreamingSections(ChunkBlock):
    block_description = (
        'NFSMW table of streamed sections: where the world sections of the location lie in the STREAM*.BUN file'
    )

    CHUNK_ID = 0x00034110

    class Fields(ChunkBlock.Fields):
        sections = (
            records_to_chunk_end(NfsmwStreamingSection(), 92),
            {'description': 'Sections'},
        )

    def matches_chunk(self, ctx) -> bool:
        return _section_names_ok(ctx, 92) and not _section_names_ok(ctx, 80)


# a scenery of a drivable section number n + this also holds the props scenery n (NFSMW: the first value of the
# visible sections header, g_SectionNumberOffset 0x903164)
NFSMW_DRIVABLE_SECTION_OFFSET = 40


class NfsmwVisibleSectionsHeader(ChunkBlock):
    block_description = 'NFSMW header of the visible sections (speed.exe 0x731e70)'

    CHUNK_ID = 0x00034151

    class Fields(ChunkBlock.Fields):
        section_number_offset = (
            IntegerBlock(length=4),
            {
                'description': 'g_SectionNumberOffset (40): a drivable section n + it also holds the props scenery n, '
                'its boundary and visible list are numbered n'
            },
        )
        num_sections = (
            IntegerBlock(length=4, programmatic_value=CountOf('sections')),
            {'usage': 'io,doc', 'description': 'Amount of section numbers'},
        )
        sections = (
            ArrayBlock(child=IntegerBlock(length=2), length='num_sections'),
            {'description': 'Section numbers of the props sceneries (no reader found)'},
        )
        padding = (chunk_rest(), {'usage': 'io,doc', 'description': 'Zero bytes up to the end of chunk'})


class NfsmwSectionBoundary(DeclarativeCompoundBlock):
    block_description = (
        "NFSMW boundary of a section: a polygon on the ground plane; the camera's drivable section is the one whose "
        'boundary holds its position, else the one of the nearest boundary (speed.exe VisibleSections_FindDrivableSection '
        '0x72ca00)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': _SCENERY_RT + ': list links (11, 11 in the file)'},
        )
        section_number = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': "Number of the section, a drivable one lowered by the header's `section_number_offset`"
                ' (101: A41)'
            },
        )
        num_points = (
            IntegerBlock(length=1, programmatic_value=CountOf('points')),
            {'usage': 'io,doc', 'description': 'Amount of points'},
        )
        unk = (
            IntegerBlock(length=1),
            {'description': '1 on 49 of 515 boundaries, no reader found', 'is_unknown': True},
        )
        bounding_box_min = (Point2D(child=DecimalBlock(length=4)), {'description': 'Minimum x, y of the points'})
        bounding_box_max = (Point2D(child=DecimalBlock(length=4)), {'description': 'Maximum x, y of the points'})
        centre = (Point2D(child=DecimalBlock(length=4)), {'description': 'Centre of the bounding box'})
        points = (
            ArrayBlock(child=Point2D(child=DecimalBlock(length=4)), length='num_points'),
            {'description': 'Points of the polygon, world x, y'},
        )


class NfsmwSectionBoundaries(RecordsChunk):
    block_description = 'NFSMW boundaries of the sections (speed.exe 0x731e70)'

    CHUNK_ID = 0x00034152
    RECORD_HEADER_SIZE = 0x24

    @staticmethod
    def record_size(payload: bytes, pos: int) -> Optional[int]:
        return 0x24 + 8 * payload[pos + 0xA]

    class Fields(RecordsChunk.Fields):
        boundaries = (records_to_chunk_end(NfsmwSectionBoundary()), {'description': 'Boundaries'})


class NfsmwVisibleSectionList(DeclarativeCompoundBlock):
    block_description = (
        'NFSMW visible list of a drivable section: the sceneries drawn and the sections loaded while the camera is in '
        'it, besides the Z sections (speed.exe 0x731870, the track streamer 0x72dd70)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': _SCENERY_RT + ': list links (11, 11 in the file)'},
        )
        boundary = (IntegerBlock(length=4), {'description': _SCENERY_RT + ': its boundary'})
        section_number = (
            IntegerBlock(length=2, is_signed=True),
            {'description': "Number of the drivable section, lowered by the header's `section_number_offset`"},
        )
        unk = (
            IntegerBlock(length=1),
            {'description': '`num_sections` in 421 of 435 lists, no reader found', 'is_unknown': True},
        )
        capacity = (
            IntegerBlock(length=1, programmatic_value=CountOf('sections')),
            {'usage': 'io,doc', 'description': 'Amount of places of the list'},
        )
        num_sections = (IntegerBlock(length=2), {'description': 'Amount of sections listed (the first places)'})
        sections = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length='capacity'),
            {
                'description': 'Scenery numbers (a props one n is in the drivable section n + 40) and the X, Y and V '
                'sections of the shared geometry and textures; 0 in the places after `num_sections`'
            },
        )
        padding = (IntegerBlock(length=2), {'description': '0'})


class NfsmwVisibleSectionLists(RecordsChunk):
    block_description = 'NFSMW visible lists of the drivable sections (speed.exe 0x731e70)'

    CHUNK_ID = 0x00034153
    RECORD_HEADER_SIZE = 0x14

    @staticmethod
    def record_size(payload: bytes, pos: int) -> Optional[int]:
        return 0x14 + 2 * payload[pos + 0xF]

    class Fields(RecordsChunk.Fields):
        lists = (records_to_chunk_end(NfsmwVisibleSectionList()), {'description': 'Visible lists'})


class NfsmwVisibleSections(ChunkBlock):
    block_description = (
        'NFSMW visible sections of the location bundle (TRACKS/L2RA.BUN, speed.exe VisibleSections_LoadInto '
        '0x731e70): the boundaries of the sections and the visible list of each drivable one. Chunk 0x00034155 (named '
        'section sets, "CP1"...) is not decoded'
    )

    CHUNK_ID = 0x80034150

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [NfsmwVisibleSectionsHeader(), NfsmwSectionBoundaries(), NfsmwVisibleSectionLists()],
            'Header, boundaries, section sets (0x00034155), visible lists',
        )

    def matches_chunk(self, ctx) -> bool:
        # NFSU2's (offset 20) lays its records out otherwise
        header = peek_sub_chunk_payload(ctx, 0x00034151)
        if header is None or len(header) < 8:
            return False
        offset, count = struct.unpack_from('<II', header)
        return offset == NFSMW_DRIVABLE_SECTION_OFFSET and 8 + 2 * count <= len(header)


# a scenery of a drivable section number n + this also holds the props scenery n (NFSU2: the first value of the visible
# sections header, g_SectionNumberOffset 0x800dfc)
NFSU2_DRIVABLE_SECTION_OFFSET = 20


class Nfsu2VisibleSectionsHeader(ChunkBlock):
    block_description = 'NFSU2 header of the visible sections (speed2.exe 0x5e9c10)'

    CHUNK_ID = 0x00034151

    class Fields(ChunkBlock.Fields):
        section_number_offset = (
            IntegerBlock(length=4),
            {
                'description': 'g_SectionNumberOffset (20): a drivable section n + it also holds the props scenery n, '
                'its boundary and visible list are numbered n'
            },
        )
        num_sections = (
            IntegerBlock(length=4, programmatic_value=CountOf('sections')),
            {'usage': 'io,doc', 'description': 'Amount of section numbers'},
        )
        sections = (
            ArrayBlock(child=IntegerBlock(length=2), length='num_sections'),
            {'description': 'Section numbers of the props sceneries and the panoramas (no reader found)'},
        )
        padding = (chunk_rest(), {'usage': 'io,doc', 'description': 'Zero bytes up to the end of chunk'})


class Nfsu2SectionBoundary(DeclarativeCompoundBlock):
    block_description = (
        "NFSU2 boundary of a section: a polygon on the ground plane; the camera's drivable section is the one whose "
        'boundary holds its position (VisibleSections_FindDrivableSection 0x5e00d0; within 0.1 m of the nearest one '
        'else, none further: the game draws the loaded sections of number % 100 below 10)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': _SCENERY_RT + ': list links (11, 11 in the file)'},
        )
        section_number = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': "Number of the section, a drivable one lowered by the header's `section_number_offset`"
                ' (101: A21); the boundaries of the others (198: A98...) are kept in a list of their own, not read'
            },
        )
        num_points = (
            IntegerBlock(length=2, programmatic_value=CountOf('points')),
            {'usage': 'io,doc', 'description': 'Amount of points'},
        )
        bounding_box_min = (Point2D(child=DecimalBlock(length=4)), {'description': 'Minimum x, y of the points'})
        bounding_box_max = (Point2D(child=DecimalBlock(length=4)), {'description': 'Maximum x, y of the points'})
        centre = (Point2D(child=DecimalBlock(length=4)), {'description': 'Centre of the bounding box'})
        points = (
            ArrayBlock(child=Point2D(child=DecimalBlock(length=4)), length='num_points'),
            {'description': 'Points of the polygon, world x, y'},
        )


class Nfsu2SectionBoundaries(RecordsChunk):
    block_description = 'NFSU2 boundaries of the sections (speed2.exe 0x5e9c10)'

    CHUNK_ID = 0x00034152
    RECORD_HEADER_SIZE = 0x24

    @staticmethod
    def record_size(payload: bytes, pos: int) -> Optional[int]:
        return 0x24 + 8 * int.from_bytes(payload[pos + 0xA : pos + 0xC], 'little')

    class Fields(RecordsChunk.Fields):
        boundaries = (records_to_chunk_end(Nfsu2SectionBoundary()), {'description': 'Boundaries'})


class Nfsu2VisibleSectionList(DeclarativeCompoundBlock):
    block_description = (
        'NFSU2 visible list of a drivable section: the sceneries drawn and the sections loaded while the camera is in '
        'it, besides the Z sections (speed2.exe Scenery_GetDrawnSections 0x5e96b0, TrackStreamer_BuildWantedList '
        '0x5e5110)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': _SCENERY_RT + ': list links (11, 11 in the file)'},
        )
        section_number = (
            IntegerBlock(length=2, is_signed=True),
            {'description': "Number of the drivable section, lowered by the header's `section_number_offset`"},
        )
        padding = (IntegerBlock(length=2), {'description': '0 in every file, not read'})
        boundary = (IntegerBlock(length=4), {'description': _SCENERY_RT + ': its boundary'})
        num_sections = (IntegerBlock(length=4), {'description': 'Amount of sections listed (the first places)'})
        sections = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=72),
            {
                'description': 'Scenery numbers (a props one n is in the drivable section n + 20) and the X and Y '
                'sections of the shared geometry and textures; 0 in the places after `num_sections`'
            },
        )


class Nfsu2VisibleSectionLists(ChunkBlock):
    block_description = 'NFSU2 visible lists of the drivable sections (speed2.exe 0x5e9c10)'

    CHUNK_ID = 0x00034153

    class Fields(ChunkBlock.Fields):
        lists = (records_to_chunk_end(Nfsu2VisibleSectionList(), 0xA4), {'description': 'Visible lists'})


class Nfsu2VisibleSections(ChunkBlock):
    block_description = (
        'NFSU2 visible sections of the location bundle (TRACKS/L4RA.BUN..., speed2.exe VisibleSections_LoadInto '
        '0x5e9c10): the boundaries of the sections and the visible list of each drivable one. Chunks 0x00034154 '
        '(32-byte records) and 0x00034155 (named section sets, "CC1"...) are not decoded'
    )

    CHUNK_ID = 0x80034150

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [Nfsu2VisibleSectionsHeader(), Nfsu2SectionBoundaries(), Nfsu2VisibleSectionLists()],
            'Header, boundaries, visible lists, 0x00034154, section sets (0x00034155)',
        )

    def matches_chunk(self, ctx) -> bool:
        header = peek_sub_chunk_payload(ctx, 0x00034151)
        if header is None or len(header) < 8:
            return False
        offset, count = struct.unpack_from('<II', header)
        return offset == NFSU2_DRIVABLE_SECTION_OFFSET and 8 + 2 * count <= len(header)


class NfsuSectionBoundary(DeclarativeCompoundBlock):
    block_description = (
        "NFSU boundary of a drivable section: a polygon on the ground plane. The camera's section is the one whose "
        "boundary holds its position (Speed1.exe 0x446fd0, through the visible lists), unless the race's zones of the "
        'track paths (0x3414a) give one first (0x444870)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': _SCENERY_RT + ': list links (11, 11 in the file)'},
        )
        section_number = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'Number of the section (101: A1). Those of A..T with number % 100 in 1..9 (the drivable '
                'sections) are kept in one list, the others in another (Speed1.exe 0x446db0)'
            },
        )
        num_points = (IntegerBlock(length=2), {'description': 'Amount of points used (the first ones), up to 16'})
        points = (
            ArrayBlock(child=Point2D(child=DecimalBlock(length=4)), length=16),
            {'description': 'Points of the polygon, world x, y; 0 in the places after `num_points`'},
        )


class NfsuSectionBoundaries(ChunkBlock):
    block_description = 'NFSU boundaries of the drivable sections (Speed1.exe 0x446db0)'

    CHUNK_ID = 0x00034151

    class Fields(ChunkBlock.Fields):
        boundaries = (records_to_chunk_end(NfsuSectionBoundary(), 0x8C), {'description': 'Boundaries'})


class NfsuVisibleSectionList(DeclarativeCompoundBlock):
    block_description = (
        'NFSU visible list of a drivable section: the sections loaded and drawn while a view is in it, besides the '
        "always loaded ones (X0, X99, Y0, Z0) and the race's (Speed1.exe 0x444b50)"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': _SCENERY_RT + ': list links (11, 11 in the file)'},
        )
        section_number = (IntegerBlock(length=2, is_signed=True), {'description': 'Number of the drivable section'})
        padding = (IntegerBlock(length=2), {'description': '0 in every file, not read'})
        boundary = (IntegerBlock(length=4), {'description': _SCENERY_RT + ': its boundary'})
        num_sections = (IntegerBlock(length=4), {'description': 'Amount of sections listed (the first places)'})
        sections = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=64),
            {
                'description': 'Section numbers: the drivable section itself, the props and geometry sections around '
                'it, the X and Y sections of the shared geometry and textures; numbers no section of the table has '
                '(A0, X3...) are skipped; 0 in the places after `num_sections`'
            },
        )


class NfsuVisibleSectionLists(ChunkBlock):
    block_description = 'NFSU visible lists of the drivable sections (Speed1.exe 0x446db0)'

    CHUNK_ID = 0x00034152

    class Fields(ChunkBlock.Fields):
        lists = (records_to_chunk_end(NfsuVisibleSectionList(), 0x94), {'description': 'Visible lists'})


class NfsuRaceDrivableSectionList(DeclarativeCompoundBlock):
    block_description = 'NFSU drivable sections of a race'

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': _SCENERY_RT + ': list links (11, 11 in the file)'},
        )
        race = (
            IntegerBlock(length=4),
            {'description': "Race: the track number of GLOBALB's track infos (0x34201, +0x6c), e.g. 1001"},
        )
        num_sections = (IntegerBlock(length=4), {'description': 'Amount of sections listed (the first places)'})
        sections = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=128),
            {'description': 'Section numbers; 0 in the places after `num_sections`'},
        )


class NfsuRaceDrivableSections(ChunkBlock):
    block_description = (
        "NFSU drivable sections of a race (the bundle's, the sections of its route): a view's look-ahead points "
        "(0x444870) take a boundary's section only when it is in the race's list (picked by the race at 0x4445c0)"
    )

    CHUNK_ID = 0x00034153

    class Fields(ChunkBlock.Fields):
        lists = (records_to_chunk_end(NfsuRaceDrivableSectionList(), 0x110), {'description': 'Lists'})


class NfsuRaceLoadedSectionList(DeclarativeCompoundBlock):
    block_description = 'NFSU sections a race loads'

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': _SCENERY_RT + ': list links (11, 11 in the file)'},
        )
        race = (
            IntegerBlock(length=4),
            {'description': "Race: the track number of GLOBALB's track infos (0x34201, +0x6c), e.g. 1001"},
        )
        num_sections = (IntegerBlock(length=4), {'description': 'Amount of sections listed (the first places)'})
        sections = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=8),
            {'description': 'Section numbers; 0 in the places after `num_sections`'},
        )


class NfsuRaceLoadedSections(ChunkBlock):
    block_description = (
        "NFSU sections a race loads besides the views' visible lists (Speed1.exe 0x444b50: the race's, then Y0, X0, "
        "Z0, X99 always): the bundle's race's Z section (the city races' Z1..Z17: its barriers and start markers; "
        'every loaded Z section is drawn, 0x446400)'
    )

    CHUNK_ID = 0x00034154

    class Fields(ChunkBlock.Fields):
        lists = (records_to_chunk_end(NfsuRaceLoadedSectionList(), 0x20), {'description': 'Lists'})


class NfsuVisibleSections(ChunkBlock):
    block_description = (
        'NFSU visible sections of a race bundle (Speed1.exe 0x446db0): the boundaries of the drivable sections, their '
        'visible lists, the sections of the races'
    )

    CHUNK_ID = 0x80034150

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [NfsuSectionBoundaries(), NfsuVisibleSectionLists(), NfsuRaceDrivableSections(), NfsuRaceLoadedSections()],
            'Boundaries, visible lists, the drivable and the loaded sections of the races',
        )

    def matches_chunk(self, ctx) -> bool:
        # NFSU2's and NFSMW's start with a header of the section number offset (20, 40)
        lengths = _sub_chunk_lengths(ctx)
        return (
            bool(lengths)
            and set(lengths) <= {0x00034151, 0x00034152, 0x00034153, 0x00034154}
            and lengths.get(0x00034151, 0) % 0x8C == 0
            and lengths.get(0x00034152, 0) % 0x94 == 0
            and lengths.get(0x00034153, 0) % 0x110 == 0
            and lengths.get(0x00034154, 0) % 0x20 == 0
        )


# NFS Underground race paths (TRACKS/TRACKBnnnn.lzc): the race route is path 0 of the track paths chunk 0x80034147,
# laid out as NFS Hot Pursuit 2 (PS2)'s; the roads of the race (with heights and lanes) are chunk 0x34121


def _sub_chunk_lengths(ctx) -> Dict[int, int]:
    """Sub-chunk id -> payload length of the container chunk at the buffer position, empty if its payload is not a
    whole number of chunks"""
    chunks = peek_sub_chunks(ctx)
    end = ctx.buffer.tell() + 8 + peek_chunk_length(ctx)
    if (chunks[-1].end if chunks else end - peek_chunk_length(ctx)) != end:
        return {}
    return {chunk.id: chunk.length for chunk in chunks}


class NfsuTrackPathZone(DeclarativeCompoundBlock):
    block_description = (
        "NFSU zone of the race's track paths (0xb4 bytes, used in place): a polygon on the ground plane with route "
        'distances, looked up by kind at a point (Speed1.exe 0x4436d0: the zones of the kind whose direction is the '
        "race's or both, the point in the box, then in the polygon)"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        kind = (
            IntegerBlock(length=4),
            {
                'description': 'Kind (the records sorted by it, 0..10; the loader 0x4434d0 indexes the first record of '
                "each): 0..3 the wrong way detector's (Player::DetectWrongWay 0x430e00 at the car's position): 0 no "
                "wrong way here, 1 the right heading is `direction` (not the route's), 2 a car in it is reset "
                '(Car::ZoneReset 0x427ed0), 3 a car in it is put at `position` facing `direction` at 8 m/s; 10 the '
                'sections to stream ahead along the route (0x444870, before the boundaries), 5 read by 0x52b2d0 and '
                'the cameras (0x538360), 9 one-shot triggers (0x43fb50); 4 and 8 not traced'
            },
        )
        position = (Point2D(child=DecimalBlock(length=4)), {'description': 'A point of the zone, world x, y'})
        direction = (
            Point2D(child=DecimalBlock(length=4)),
            {'description': 'Unit direction: kind 1 the right heading, kind 3 the heading a car is put back with'},
        )
        value = (
            DecimalBlock(length=4),
            {
                'description': 'Height: kinds 2 and 3 apply to a car below it, or always when 0 (Car::ZoneReset '
                '0x427ed0); 40 on the kind 3 zones, else 0'
            },
        )
        race_direction = (
            IntegerBlock(length=1, is_signed=True),
            {'description': 'The race direction it applies in: 0 forward, 1 backward, -1 both'},
        )
        padding = (IntegerBlock(length=1), {'description': '0 in every file'})
        triggered = (
            IntegerBlock(length=2),
            {
                'description': 'Run time slot: a kind 9 zone already triggered (0x43fb50; the World ctor 0x41f6e0 clears '
                'it in every zone), 0 in the files'
            },
        )
        route_distances = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {
                'description': 'Distances along the race route (the backward races take the route length minus them, '
                '0x4435e0)'
            },
        )
        bounding_box_min = (Point2D(child=DecimalBlock(length=4)), {'description': 'Minimum x, y of the polygon'})
        bounding_box_max = (Point2D(child=DecimalBlock(length=4)), {'description': 'Maximum x, y of the polygon'})
        num_points = (IntegerBlock(length=4), {'description': 'Amount of points of the polygon (the first places)'})
        points = (
            ArrayBlock(child=Point2D(child=DecimalBlock(length=4)), length=8),
            {'description': 'Points of the polygon, world x, y; 0 in the places after `num_points`'},
        )
        number = (
            IntegerBlock(length=4),
            {'description': 'Kind 10: the section number to stream; kind 5: read by 0x52b2d0; else 0 or a hash'},
        )
        values = (
            ArrayBlock(child=IntegerBlock(length=4), length=13),
            {
                'description': 'Kind 10: the races it applies to (track numbers, 0 after the last); kind 4 five values '
                '(95, 50, 65, 35, 45); else 0',
                'is_unknown': True,
            },
        )


class NfsuTrackPathZones(ChunkBlock):
    block_description = 'NFSU zones of the track paths (Speed1.exe 0x4434d0)'

    CHUNK_ID = 0x0003414A

    class Fields(ChunkBlock.Fields):
        zones = (records_to_chunk_end(NfsuTrackPathZone(), 0xB4), {'description': 'Zones'})

    def matches_chunk(self, ctx) -> bool:
        # NFSMW's zones have another size
        return peek_chunk_length(ctx) % 0xB4 == 0


class NfsuTrackPath(ChunkBlock):
    block_description = (
        'Track paths of a race: the race route (path 0) on the ground plane, a point every '
        '20..300 m, in the layout of NFS Hot Pursuit 2 (PS2), and its zones (Speed1.exe 0x4434d0: the points of the '
        'race route made a Catmull-Rom spline, 0x4432a0, which the race progress, the laps and the timing lines '
        'follow)'
    )

    CHUNK_ID = 0x80034147

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [Nfs6Ps2TrackPathHeader(), Nfs6Ps2TrackPathPoints(), NfsuTrackPathZones()], 'Header, points and zones'
        )

    def matches_chunk(self, ctx) -> bool:
        # NFSMW keeps other sub-chunks in it: fine as long as the path records and points have their sizes
        lengths = _sub_chunk_lengths(ctx)
        return bool(lengths) and lengths.get(0x00034148, 0) % 40 == 0 and lengths.get(0x00034149, 0) % 20 == 0


class NfsuRoadLane(DeclarativeCompoundBlock):
    block_description = 'Lane record of a road (meaning unknown)'

    class Fields(DeclarativeCompoundBlock.Fields):
        unk0 = (IntegerBlock(length=4), {'is_unknown': True})
        flags = (BytesBlock(length=4), {'is_unknown': True})
        value = (DecimalBlock(length=4), {'is_unknown': True, 'description': '999 in unused records'})
        name = (
            UTF8Block(length=40),
            {'is_unknown': True, 'description': 'Text padded with spaces ("GUHLER2KW207023"), empty in unused records'},
        )


class NfsuRoadNode(DeclarativeCompoundBlock):
    block_description = (
        'Node of a road: a point of its centre line, 4..25 m apart (0x88 bytes; Speed1.exe Road_FindNearestNode '
        '0x442690, 0x4422b0, 0x4423b0, 0x442590, 0x456e90; offsets sure, the meanings from their use)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (Point3D(child=DecimalBlock(length=4)), {'description': 'Position in world coordinates (Z up)'})
        forward = (
            Point2D(child=DecimalBlock(length=4)),
            {'description': 'Unit direction to the next node on the ground plane'},
        )
        backward = (
            Point2D(child=DecimalBlock(length=4)),
            {'description': 'Unit direction to the previous node on the ground plane'},
        )
        next_length = (DecimalBlock(length=4), {'description': 'Distance to the next node, 4 at the last node'})
        previous_length = (
            DecimalBlock(length=4),
            {'description': 'Distance from the previous node, 4 at the first node'},
        )
        extents = (
            ArrayBlock(child=DecimalBlock(length=4), length=2),
            {'description': 'Extents of the road to either side of the centre line, m'},
        )
        slopes = (
            ArrayBlock(child=DecimalBlock(length=4), length=2),
            {'description': 'Height change per metre across the road and along it'},
        )
        unk0 = (DecimalBlock(length=4), {'is_unknown': True})
        route_distance = (
            DecimalBlock(length=4),
            {
                'description': 'Distance along the race route (from 0 again after the finish line of a circuit, '
                'negative before the start)'
            },
        )
        lane_offsets = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=23),
            {
                'description': 'Offsets of the lanes from the centre line, in 1/256 m (v << 8 / 65536), -1 none '
                '(0x442590: a drag race car on its lane); lanes 11..16 one direction, 17..22 the other'
            },
        )
        unk3 = (BytesBlock(length=23), {'is_unknown': True})
        unk4 = (BytesBlock(length=2), {'is_unknown': True})
        road_id = (IntegerBlock(length=1), {'description': 'Low byte of the road id'})
        flags = (
            IntegerBlock(length=4),
            {'description': 'Flags: 0x40, 0x2000000, 0x8000000 tested by the code (meanings not traced)'},
        )


NFSU_ROAD_HEADER_SIZE = 0x27C
NFSU_ROAD_NODE_SIZE = 136


class NfsuRoad(DeclarativeCompoundBlock):
    block_description = (
        'Road of a race: a polyline of nodes with heights. The roads of the race route '
        'follow it (several roads one after another, an end of a road lies on another road), with its shortcuts '
        'and parallel lanes (drag races); roads with id 100 and above are side streets reaching or crossing them'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slot: list links (Roads_LinkChunk 0x442b70), 11, 11 in the files'},
        )
        unk1 = (IntegerBlock(length=2), {'is_unknown': True, 'description': 'Always 1'})
        road_id = (
            IntegerBlock(length=2),
            {'description': 'Id of the road in the race (not in the city): its place in the table of 128 (max 114)'},
        )
        is_side_road = (
            IntegerBlock(length=4),
            {
                'description': 'The list the road goes into (0 or 1, Roads_LinkChunk 0x442b70): 1 on roads with id 100 '
                'and above, side streets reaching or crossing the roads of the race'
            },
        )
        num_nodes = (
            IntegerBlock(length=2, programmatic_value=CountOf('nodes')),
            {'usage': 'io,doc', 'description': 'Amount of nodes'},
        )
        unk2 = (IntegerBlock(length=2), {'is_unknown': True, 'description': 'Always `num_nodes`'})
        from_file = (
            IntegerBlock(length=4),
            {
                'description': 'Low byte 1 in every road of the files: the unloader Roads_Unload 0x442bd0 frees the '
                'roads with 0 (made at run time)'
            },
        )
        unk4 = (BytesBlock(length=8), {'is_unknown': True})
        bounding_box_min = (
            Point2D(child=DecimalBlock(length=4)),
            {'description': 'Minimum x, y of the node positions'},
        )
        bounding_box_max = (
            Point2D(child=DecimalBlock(length=4)),
            {'description': 'Maximum x, y of the node positions'},
        )
        lanes = (
            ArrayBlock(child=NfsuRoadLane(), length=11),
            {'is_unknown': True, 'description': 'Lane records: 4, a separator, 4, a separator, an end'},
        )
        unk5 = (BytesBlock(length=4), {'is_unknown': True, 'description': '0 in every file'})
        lanes_present = (
            ArrayBlock(child=IntegerBlock(length=1), length=12),
            {'description': '1: lane 11 + i is there (+0x265 + lane; lanes 11..16 one direction, 17..22 the other)'},
        )
        nodes = (ArrayBlock(child=NfsuRoadNode(), length='num_nodes'), {'description': 'Nodes'})


class NfsuRoads(RecordsChunk):
    block_description = 'Roads of a race (AI and traffic roads?): the race route and its shortcuts, side streets'

    CHUNK_ID = 0x00034121
    RECORD_HEADER_SIZE = NFSU_ROAD_HEADER_SIZE

    @staticmethod
    def record_size(payload: bytes, pos: int) -> Optional[int]:
        if payload[pos : pos + 8] != b'\x0b\0\0\0\x0b\0\0\0':
            return None
        return NFSU_ROAD_HEADER_SIZE + NFSU_ROAD_NODE_SIZE * int.from_bytes(payload[pos + 16 : pos + 18], 'little')

    class Fields(RecordsChunk.Fields):
        roads = (records_to_chunk_end(NfsuRoad()), {'description': 'Roads'})


# The names of the position markers the game looks up (bStringHash), by hash
NFSU_POSITION_MARKER_NAMES = {
    0x8E55C895: 'ForwardStartingPosition',
    0x8F90F7BF: 'BackwardStartingPosition',
    0x6A56B90A: 'ForwardStartLine',
    0xEEC70374: 'BackwardStartLine',
    0xC96CD7FD: 'ForwardFinishLine',
    0xDBE66FA7: 'BackwardFinishLine',
    0xE5FAE1CF: 'SplitTimeBoundary1',
    0xE5FAE1D0: 'SplitTimeBoundary2',
    0xE5FAE1D1: 'SplitTimeBoundary3',
}


class NfsuPositionMarker(DeclarativeCompoundBlock):
    block_description = (
        'A named position of a race (48 bytes, used in place: a list of the markers, Speed1.exe 0x441ed0)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': _SCENERY_RT + ': list links (11, 11 in the file)'},
        )
        name_hash = (
            IntegerBlock(length=4),
            {
                'description': 'Name hash (bStringHash: h = -1, h = h x 33 + byte): "ForwardStartingPosition" '
                '(0x8e55c895) and "BackwardStartingPosition" (0x8f90f7bf) indexes 0..7, the grid of the race direction '
                '(0x422580: car i starts at the marker of index i, whatever the list order; with fewer than 4 markers '
                'every car is put on the route instead, 100 + 17 x (i / 2) m along it, 3 m to the left (even i) or '
                'right (odd i), 0x443c90); the timing lines (0x434640, 0x434810: a line is its route distance, the '
                'marker projected on the race route, its lap share x 100; a missing one is put at a share of the lap: '
                "start 5 %, splits start + 33 % and + 66 %, a sprint's finish start + 95 %; SplitTimeBoundary3 only "
                'from a marker, none in the files): "ForwardStartLine" (0x6a56b90a), "BackwardStartLine" (0xeec70374), '
                '"SplitTimeBoundary1" (0xe5fae1cf), "SplitTimeBoundary2" (0xe5fae1d0), "SplitTimeBoundary3" '
                '(0xe5fae1d1), the sprints\' "ForwardFinishLine" (0xc96cd7fd) and "BackwardFinishLine" (0xdbe66fa7)'
            },
        )
        index = (
            IntegerBlock(length=4),
            {
                'description': "Index of the marker of its name: a starting position's grid place (0-based); a line's "
                'variant: the game takes the one the race options name (0x78a340, 0x434640); 1 on the finish lines (a '
                'second ForwardFinishLine of index 5 in one race)'
            },
        )
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': "Position, world coordinates (z up): a grid place's z is replaced by the ground height "
                "under it (0x440a40); a timing line's x, y are projected on the route (0x443a10)"
            },
        )
        unk = (DecimalBlock(length=4), {'description': '0 in every file', 'is_unknown': True})
        heading = (
            IntegerAngleBlock(full_turn=0x10000, length=2),
            {
                'description': "Heading, 0x10000 a full turn counter-clockwise from +x (0x564db0): a starting car's; "
                "a line's is its car's heading - 90 degrees"
            },
        )
        leftovers = (BytesBlock(length=14), {'description': 'Leftover bytes of the tool that wrote it, not read'})


class NfsuPositionMarkers(ChunkBlock):
    block_description = (
        'Named positions of a race (NFSU races, NFSU2 TrackPosMarkers*.bin, the NFSMW location): its start grids and '
        'timing lines (Speed1.exe 0x441ed0)'
    )

    CHUNK_ID = 0x00034146
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        markers = (records_to_chunk_end(NfsuPositionMarker(), 48), {'description': 'Markers'})

    def matches_chunk(self, ctx) -> bool:
        start = ctx.buffer.tell() + 8
        return (peek_chunk_length(ctx) - (-start % 0x10)) % 48 == 0


class NfsuTopologyTreeNodes(Nfs6Ps2TopologyTreeNodes):
    block_description = (
        "NFSU nodes of the quad tree over the race's ground (Speed1.exe 0x441380, 0x441530: node 0 the root over "
        '-16384..16384 m in x and y, 10 levels down to 32 m squares)'
    )

    def matches_chunk(self, ctx) -> bool:
        start = ctx.buffer.tell() + 8
        return (peek_chunk_length(ctx) - (-start % 0x10)) % 8 == 0


class NfsuTopologyTreeSquare(DeclarativeCompoundBlock):
    block_description = "A 32 m square of the race's ground, a leaf of the quad tree: the polygons over it"

    class Fields(DeclarativeCompoundBlock.Fields):
        centre = (
            Point2D(child=DecimalBlock(length=4)),
            {
                'description': "The square's centre (its corner + 16 m), not read by the physics (GetIntersectingPolygons "
                '0x441660 reads the indexes only). Square 0 is a dummy at (999999, 999999)'
            },
        )
        first_index = (
            IntegerBlock(length=4),
            {'description': 'First of its entries in the polygon indexes chunk 0x34133 (0x441660)'},
        )
        num_indexes = (IntegerBlock(length=4), {'description': 'Amount of its polygon indexes'})


class NfsuTopologyTreeSquares(ChunkBlock):
    block_description = "NFSU squares of the quad tree over the race's ground (Speed1.exe 0x441380)"

    CHUNK_ID = 0x00034131
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        squares = (records_to_chunk_end(NfsuTopologyTreeSquare(), 16), {'description': 'Squares'})

    def matches_chunk(self, ctx) -> bool:
        start = ctx.buffer.tell() + 8
        payload = peek_chunk_payload(ctx, 16 + (-start % 0x10))[-start % 0x10 :]
        return (
            (peek_chunk_length(ctx) - (-start % 0x10)) % 16 == 0
            and len(payload) == 16
            and struct.unpack_from('<f', payload)[0] == 999999
        )


class NfsuTopologyTreePolygon(DeclarativeCompoundBlock):
    block_description = (
        'A polygon of the ground or of a wall for the physics (TopologyTreePolygon, 32 bytes, laid out as NFS Hot '
        "Pursuit 2 PS2's `Nfs6Ps2TopologyTreePolygon`; Speed1.exe 0x441660 tests its box, the height query 0x440a40 its "
        'plane). The game makes a TrackPolygon of it (0x43ff30): vertex i = (x[i], y[i], z_base + z[i]), the whole '
        'height times 4 with `heights_x4`, the unit normal (v1 - v0) x (v2 - v0). For the collisions it is a wafer: '
        'the polygon extruded 1 m (0x6b7270) along its normal into the ground or the wall (TrackPolygonCollisionBody '
        '0x46a440, made for the polygons near a car, 0x469810); the collisions take a polygon of |normal z| < 0.1 for a '
        'wall (0x466500, the bounciness 0x46c620), whatever its flags'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        visited = (
            IntegerBlock(length=1),
            {'description': 'Written by the game while gathering the polygons of several squares once, 0 in the files'},
        )
        bbox_select = (
            IntegerBlock(length=1),
            {
                'description': 'Vertex indexes of the bounding box: bits 0-1 the vertex of the smallest x, 2-3 smallest '
                'y, 4-5 largest x, 6-7 largest y (0x441660)'
            },
        )
        terrain = (
            IntegerBlock(length=1),
            {
                'description': 'Terrain type: index of the TerrainTypeInfoTable (Speed1.exe 0x6ef2d0, its grips, noise '
                'and effects; the wheel on it reads it): 0 NONE, 1 ROAD, 2 ROAD_WET, 3 ROAD_DRIFT, 4..6 '
                'ROAD_SMOKE_1..3, 7 ROAD_BRIDGE, 8 DIRT, 9 GRAVEL, 10 ROUGH_ROAD, 11 COBBLESTONE, 12 STAIRS, 13 '
                'PUDDLE, 14 DEEP_WATER, 15 GRASS, 16 SIDEWALK, 17 WOOD, 18 PLASTIC, 19 GLASS, 20 SOLID_WALL, 21 '
                'SEE_THROUGH_WALL, 22 PLANT, 23 POST, 24 PILLAR, 25 METAL_GRATE, 26 METAL, 27 CHAINLINK, 28 CAR '
                '(the walls mostly 20, 23, 26; the ground 1, 16)'
            },
        )
        flags = (
            BitFlagsBlock(
                length=1,
                flag_names=[(0, 'not_last_ground'), (1, 'wall'), (2, 'heights_x4'), (3, 'ceiling'), (4, 'quad')],
            ),
            {
                'description': "As NFS Hot Pursuit 2 PS2's: not_last_ground (never kept as the last ground of a "
                "car's topology coordinate), wall (a quad standing over every height; gathered with the walls by "
                'the ground query, friction 0.3 with wall or ceiling, else 0.6), heights_x4 (only on walls: they '
                'span -508..508 m), ceiling (a tunnel or bridge deck over the ground), quad (4 vertices, else 3). '
                'Every wall has a normal of |z| < 0.1, so do about 500 polygons of the 31 races without the flag'
            },
        )
        z_base = (IntegerBlock(length=2, is_signed=True), {'description': 'Height base, m (x 4 with heights_x4)'})
        slot = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'Written by the game: its TrackPolygon slot, -1 none (set to -1 by the loader 0x441380)'},
        )
        x = (
            ArrayBlock(child=FixedPointBlock(length=2, fraction_bits=3, is_signed=True), length=4),
            {'description': 'X of the vertices, m (stored in 1/8 m)'},
        )
        y = (
            ArrayBlock(child=FixedPointBlock(length=2, fraction_bits=3, is_signed=True), length=4),
            {'description': 'Y of the vertices, m (stored in 1/8 m)'},
        )
        z = (
            ArrayBlock(child=FixedPointBlock(length=2, fraction_bits=8, is_signed=True), length=4),
            {'description': 'Heights of the vertices above z_base, m (stored in 1/256 m; x 4 with heights_x4)'},
        )


class NfsuTopologyTreePolygons(ChunkBlock):
    block_description = (
        "NFSU polygons of the race's ground and walls for the physics (Speed1.exe 0x441380). A race's polygons cover "
        'the ground around its own streets only: its cars drive nowhere else'
    )

    CHUNK_ID = 0x00034132

    class Fields(ChunkBlock.Fields):
        polygons = (records_to_chunk_end(NfsuTopologyTreePolygon(), 32), {'description': 'Polygons'})

    def matches_chunk(self, ctx) -> bool:
        return peek_chunk_length(ctx) % 32 == 0


class NfsuTopologyTreeIndexes(Nfs6Ps2TopologyTreeIndexes):
    block_description = "NFSU polygon indexes of the squares of the race's ground (Speed1.exe 0x441660)"


class NfsuTopologyTreeBounds(ChunkBlock):
    block_description = (
        "NFSU bounds of the race's ground and walls (Speed1.exe TopologyTree::Loader 0x441380 keeps it at the tree's "
        '+0x30 / +0x40; no reader found in the physics)'
    )

    CHUNK_ID = 0x00034134
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        minimum = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': "Minimum x, y of the polygons' vertices; z -127 in every race"},
        )
        minimum_w = (DecimalBlock(length=4), {'description': '0 in every race'})
        maximum = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': "Maximum x, y of the polygons' vertices; z 127 in every race (the walls' heights / 4)"},
        )
        maximum_w = (DecimalBlock(length=4), {'description': '0 in every race'})

    def matches_chunk(self, ctx) -> bool:
        start = ctx.buffer.tell() + 8
        return peek_chunk_length(ctx) - (-start % 0x10) == 32


class Nfsu2TopologyHeader(ChunkBlock):
    block_description = (
        'NFSU2 header of the ground topology of a drivable section (speed2.exe Topology_ParseSubChunks 0x5d8140): its '
        'grid of 32 m cells over the polygons'
    )

    CHUNK_ID = 0x00034131
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        section_number = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'Number of the drivable section (g_SectionNumberOffset 20 included)'},
        )
        loaded = (IntegerBlock(length=1), {'description': 'Set to 1 by the loader, 0 in the files'})
        unk = (IntegerBlock(length=1), {'description': 'Copied by the loader, no reader found', 'is_unknown': True})
        columns = (IntegerBlock(length=2, is_signed=True), {'description': 'Columns of the grid (cells along x)'})
        rows = (IntegerBlock(length=2, is_signed=True), {'description': 'Rows of the grid (cells along y)'})
        origin = (
            Point2D(child=DecimalBlock(length=4)),
            {
                'description': "The grid's corner: cell (column, row) covers origin + 32 x (column, row) up to 32 m "
                'more (multiples of 32 m in the files)'
            },
        )
        bounding_box_min = (Point3D(child=DecimalBlock(length=4)), {'description': 'Minimum corner of the polygons'})
        bounding_box_min_w = (DecimalBlock(length=4), {'description': '0'})
        bounding_box_max = (Point3D(child=DecimalBlock(length=4)), {'description': 'Maximum corner of the polygons'})
        bounding_box_max_w = (DecimalBlock(length=4), {'description': '0'})


class Nfsu2TopologyPolygons(ChunkBlock):
    block_description = (
        "NFSU2 polygons of the ground and walls of a drivable section for the physics, laid out as NFSU's "
        '(`NfsuTopologyTreePolygon`; speed2.exe Topology_ParseSubChunks 0x5d8140)'
    )

    CHUNK_ID = 0x00034134

    class Fields(ChunkBlock.Fields):
        polygons = (records_to_chunk_end(NfsuTopologyTreePolygon(), 32), {'description': 'Polygons'})


class Nfsu2TopologyEntries(ChunkBlock):
    block_description = (
        "NFSU2 entries of the topology grid's cells: a polygon index (low 24 bits) and flags (high 8 bits, not traced)"
    )

    CHUNK_ID = 0x00034136

    class Fields(ChunkBlock.Fields):
        entries = (records_to_chunk_end(IntegerBlock(length=4), 4), {'description': 'Entries'})


class Nfsu2TopologyCells(ChunkBlock):
    block_description = (
        'NFSU2 cells of the topology grid, row by row: (count << 16) | first, a run of the cell entries (0x34136)'
    )

    CHUNK_ID = 0x00034137

    class Fields(ChunkBlock.Fields):
        cells = (records_to_chunk_end(IntegerBlock(length=4), 4), {'description': 'Cells'})


class Nfsu2Topology(ChunkBlock):
    block_description = (
        'NFSU2 ground topology of a drivable section of the stream file (speed2.exe Topology_LoadChunk 0x5e78a0): what '
        'the cars drive on and hit, the polygons found through a grid of 32 m cells'
    )

    CHUNK_ID = 0x80034130

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [Nfsu2TopologyHeader(), Nfsu2TopologyPolygons(), Nfsu2TopologyEntries(), Nfsu2TopologyCells()],
            'Header, polygons, cell entries, cells',
        )


def _vec4(description: str):
    return (ArrayBlock(child=DecimalBlock(length=4), length=4), {'description': description})


class Nfsu2Smackable(DeclarativeCompoundBlock):
    block_description = 'An NFSU2 smackable (0x70 bytes, speed2.exe Smackables_Load 0x5b0e30): a knockable object'

    class Fields(DeclarativeCompoundBlock.Fields):
        definition_hash = (
            IntegerBlock(length=4),
            {'description': 'Hash of its definition (the location bundle chunk 0x34026)'},
        )
        override_index = (IntegerBlock(length=2, is_signed=True), {'description': 'Its scenery override'})
        unk0 = (BytesBlock(length=6), {'description': 'No reader found', 'is_unknown': True})
        live_object = (IntegerBlock(length=4), {'description': 'Run time slot'})
        bounding_box_min = _vec4('Minimum corner of its box in world coordinates (x, y, z, 0)')
        bounding_box_max = _vec4('Maximum corner of its box in world coordinates (x, y, z, 0)')
        matrix = (
            ArrayBlock(child=DecimalBlock(length=4), length=16),
            {'description': 'Matrix 4x4 (row vectors): rows 0..2 its axes, row 3 its position, world coordinates'},
        )


class NfsmwSmackable(DeclarativeCompoundBlock):
    block_description = 'An NFSMW smackable (0x40 bytes, speed.exe Smackables_Load 0x6829d0): a knockable object'

    class Fields(DeclarativeCompoundBlock.Fields):
        orientation = _vec4('Orientation quaternion in the physics frame')
        position = _vec4('Position in the physics frame (-world y, world z, world x, 1)')
        shape_hashes = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Hashes of its collision shape (the second looked up, 0x681340)'},
        )
        attribute_key = (IntegerBlock(length=4), {'description': 'Attribute key of the smackable'})
        override_index = (IntegerBlock(length=4), {'description': 'Its scenery override (0x34108)'})
        running_number = (IntegerBlock(length=4), {'description': 'Running number'})
        flags = (IntegerBlock(length=4), {'description': "Its instance's flags (a copy)"})
        live_object = (IntegerBlock(length=4), {'description': 'Run time slot'})
        unk0 = (IntegerBlock(length=4), {'description': 'No reader found', 'is_unknown': True})


class Nfsu2Smackables(ChunkBlock):
    block_description = (
        'NFSU2 smackables of a drivable section of the stream file (speed2.exe Smackables_Load 0x5b0e30): knockable '
        'objects (signs, cones, benches)'
    )

    CHUNK_ID = 0x00034027
    ALIGNMENT = 0x10
    RECORD = Nfsu2Smackable
    RECORD_SIZE = 0x70

    def matches_chunk(self, ctx) -> bool:
        start = ctx.buffer.tell() + 8
        filler = -start % 0x10
        payload = peek_chunk_payload(ctx, filler + 0x10)
        if len(payload) < filler + 0x10:
            return False
        count = int.from_bytes(payload[filler + 0xC : filler + 0xE], 'little')
        return peek_chunk_length(ctx) == filler + 0x10 + count * self.RECORD_SIZE

    class Fields(ChunkBlock.Fields):
        list_links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slots, leftovers'},
        )
        section_number = (IntegerBlock(length=2), {'description': 'Section number (props numbering)'})
        first_number = (IntegerBlock(length=2), {'description': 'Running number of its first smackable'})
        num_smackables = (
            IntegerBlock(length=2, programmatic_value=CountOf('smackables')),
            {'description': 'Number of smackables'},
        )
        done = (IntegerBlock(length=1), {'description': 'Run time: set once created'})
        padding = (IntegerBlock(length=1), {'description': '0'})
        smackables = (
            ArrayBlock(child=Nfsu2Smackable(), length='num_smackables'),
            {'description': 'Smackables'},
        )


class Nfsu2LightFlareHeader(ChunkBlock):
    block_description = (
        "NFSU2 header of a section's light flares (speed2.exe Lights_LoadChunk 0x48e070: version 3, else the chunk is "
        'ignored), used in place as their run time record'
    )

    CHUNK_ID = 0x00135101
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        list_links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slots (list 0x830ae8), leftovers'},
        )
        version = (IntegerBlock(length=4), {'description': 'Version: 3'})
        unk0 = (BytesBlock(length=0x24), {'description': 'No reader found, 0 in every file', 'is_unknown': True})
        bounding_box_min = _vec4('Minimum corner of the box of its flares (x, y, z, 0): drawn when the box is in view')
        bounding_box_max = _vec4('Maximum corner of the box of its flares (x, y, z, 0)')
        num_flares = (IntegerBlock(length=2), {'description': 'Number of flares (0x00135102)'})
        loaded = (IntegerBlock(length=2), {'description': 'Run time slot: set once loaded'})
        section_number = (
            IntegerBlock(length=4),
            {'description': 'Number of its section (props numbering: the drivable section - 20)'},
        )
        flare_list = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slots: the list head of its flares, leftovers'},
        )


class Nfsu2LightFlare(DeclarativeCompoundBlock):
    block_description = (
        'An NFSU2 light flare of the world (0x30 bytes): a sprite LightFlare_Draw (speed2.exe 0x490920) draws by its '
        'type, the street lamps of the city'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        list_links = (ArrayBlock(child=IntegerBlock(length=4), length=2), {'description': 'Run time slots'})
        name_hash = (IntegerBlock(length=4), {'description': 'Hash of its name'})
        color = (IntegerBlock(length=4), {'description': '0x00FFFFFF in every file: not read by the draw'})
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Position in world coordinates'},
        )
        ground_height = (
            DecimalBlock(length=4),
            {
                'description': 'Run time cache of the ground height under it, for its road reflection: 999 in the '
                'files (not computed yet), 9999 none (Topology_GetGroundHeight on its first draw)'
            },
        )
        direction = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Direction it shines to (0, 0, -1: down); weighs its layers with flag 4'},
        )
        type = (
            IntegerBlock(length=1),
            {
                'description': 'Index of its layers in the table 0x7f3cc8: 9 (a street lamp: HEADLIGHTGLOW, 30 '
                "pixels, RGBA 110, 100, 75, 110) for every flare of the files; 0 / 1 the cars' head and brake lights"
            },
        )
        flags = (
            IntegerBlock(length=1),
            {
                'description': 'Flags: 4 the layers weighted by the cosine of its direction to the camera (^ the '
                "layer's exponent), else full; 1 not tested against the view's facing; 2 in most of the files"
            },
        )
        section_number = (IntegerBlock(length=2, is_signed=True), {'description': 'Number of its section'})


class Nfsu2LightFlares(ChunkBlock):
    block_description = 'NFSU2 light flares of the world (records 0x30 bytes, speed2.exe Lights_LoadChunk 0x48e070)'

    CHUNK_ID = 0x00135102
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        flares = (records_to_chunk_end(Nfsu2LightFlare(), 0x30), {'description': 'Flares'})


class Nfsu2LightFlareSection(ChunkBlock):
    block_description = (
        'NFSU2 light flares of a section of the stream file: drawn when the section is in the visible list of the '
        "camera's drivable section and their box is in view (LightFlares_DrawSections 0x491860)"
    )

    CHUNK_ID = 0x80135100

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field([Nfsu2LightFlareHeader(), Nfsu2LightFlares()], 'Header, flares')

    def matches_chunk(self, ctx) -> bool:
        # NFSU's (race bundles) has a header of 64 bytes, version 3 too, and other records
        header = peek_sub_chunk_bytes(ctx, [0x00135101], alignment=0x10)
        return header is not None and len(header) == 0x60 and int.from_bytes(header[8:12], 'little') == 3


class Nfsu2WorldLightHeader(ChunkBlock):
    block_description = (
        "NFSU2 header of a section's world lights (speed2.exe Lights_LoadChunk 0x48e070: version 4, else ignored), "
        'used in place as their run time record'
    )

    CHUNK_ID = 0x00135001
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        list_links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slots (list 0x830d14), leftovers'},
        )
        version = (IntegerBlock(length=2), {'description': 'Version: 4'})
        loaded = (IntegerBlock(length=2), {'description': 'Run time slot: set once loaded'})
        section_number = (IntegerBlock(length=4), {'description': 'Number of its section'})
        runtime_pointers = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {'description': 'Run time slots: its box tree (0x00135002), a pointer not read, its lights (0x00135003)'},
        )
        num_lights = (IntegerBlock(length=4), {'description': 'Number of lights'})


class Nfsu2WorldLightTree(ChunkBlock):
    block_description = (
        'NFSU2 box tree of the world lights of a section: the lights of the leaf holding a point (BoxTree_FindLeaf, '
        'Lights_GatherAt 0x48e3d0); kept as bytes'
    )

    CHUNK_ID = 0x00135002
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        data = (chunk_rest(), {'description': 'The tree, not decoded'})


class Nfsu2WorldLight(DeclarativeCompoundBlock):
    block_description = (
        'An NFSU2 world light (0x60 bytes): up to 10 at a point light an instance of a mesh with header flag 0x40 '
        '(Lights_GatherAt 0x48e3d0, Lights_ComputeInstanceLighting 0x48f600: not drawn by the viewer)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name_hash = (IntegerBlock(length=4), {'description': 'Hash of its name'})
        kind = (
            ArrayBlock(child=IntegerBlock(length=1), length=4),
            {'description': 'Four bytes, 2, 2, 2, 1 in most of the files; not traced', 'is_unknown': True},
        )
        unk0 = (IntegerBlock(length=4), {'description': '0 in most of the files; not traced', 'is_unknown': True})
        color = (IntegerBlock(length=4), {'description': 'Colour, bytes R, G, B, A'})
        position = (Point3D(child=DecimalBlock(length=4)), {'description': 'Position in world coordinates'})
        unk1 = (DecimalBlock(length=4), {'description': '30 in most of the files; not traced', 'is_unknown': True})
        direction = (Point3D(child=DecimalBlock(length=4)), {'description': 'Direction (0, 0, -1: down)'})
        unk2 = (
            ArrayBlock(child=DecimalBlock(length=4), length=4),
            {'description': '1, 10, 30, 65354 in most of the files; not traced', 'is_unknown': True},
        )
        section_number = (IntegerBlock(length=2), {'description': 'Number of its section'})
        name = (UTF8Block(length=34), {'description': 'Name (EL_XO_StreetLightC_08...)'})


class Nfsu2WorldLights(ChunkBlock):
    block_description = 'NFSU2 world lights of a section (records 0x60 bytes)'

    CHUNK_ID = 0x00135003
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        lights = (records_to_chunk_end(Nfsu2WorldLight(), 0x60), {'description': 'Lights'})


class Nfsu2WorldLightSection(ChunkBlock):
    block_description = (
        'NFSU2 world lights of a section of the stream file (speed2.exe Lights_LoadChunk 0x48e070): the per-instance '
        'lighting of the meshes with header flag 0x40 (not drawn by the viewer)'
    )

    CHUNK_ID = 0x80135000

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [Nfsu2WorldLightHeader(), Nfsu2WorldLightTree(), Nfsu2WorldLights()], 'Header, box tree, lights'
        )

    def matches_chunk(self, ctx) -> bool:
        # NFSU's (race bundles) has a header of 28 bytes, version 3, and other records
        header = peek_sub_chunk_bytes(ctx, [0x00135001], alignment=0x10)
        return header is not None and len(header) == 0x20 and int.from_bytes(header[8:10], 'little') == 4


class NfsmwSmackables(Nfsu2Smackables):
    block_description = (
        'NFSMW smackables of a drivable section of the stream file (speed.exe Smackables_Load 0x6829d0): knockable '
        'objects'
    )

    RECORD_SIZE = 0x40

    class Fields(ChunkBlock.Fields):
        list_links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slots, leftovers'},
        )
        section_number = (IntegerBlock(length=2), {'description': 'Section number (props numbering)'})
        first_number = (IntegerBlock(length=2), {'description': 'Running number of its first smackable'})
        num_smackables = (
            IntegerBlock(length=2, programmatic_value=CountOf('smackables')),
            {'description': 'Number of smackables'},
        )
        done = (IntegerBlock(length=1), {'description': 'Run time: set once created'})
        padding = (IntegerBlock(length=1), {'description': '0'})
        smackables = (
            ArrayBlock(child=NfsmwSmackable(), length='num_smackables'),
            {'description': 'Smackables'},
        )


class NfsuTrackInfo(DeclarativeCompoundBlock):
    block_description = (
        'NFSU settings of a race (0xfc bytes, used in place; Speed1.exe GetTrackInfoByNumber 0x441fe0 finds one by '
        'number, RaceCoordinator_InitForRace 0x421f00)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (UTF8Block(length=32), {'description': 'Name, e.g. "CT1 - Market St."'})
        folder = (
            UTF8Block(length=32),
            {'description': 'Folder, e.g. "Location1\\Track_1001" (the race bundle is TRACKS\\TRACKB<number>.lzc)'},
        )
        unk0 = (BytesBlock(length=0x29), {'is_unknown': True})
        point_to_point = (
            IntegerBlock(length=1),
            {
                'description': 'Copied to the race options (0x78a318) by the front end: 1 on the sprints and drag '
                'races, 0 on the circuits and drift races'
            },
        )
        unk1 = (BytesBlock(length=2), {'is_unknown': True})
        number = (
            IntegerBlock(length=2),
            {
                'description': 'Race number: 10xx circuits, 11xx sprints, 12xx drag, 13xx drift races, 1099 the test '
                'track'
            },
        )
        unk2 = (BytesBlock(length=0x3A), {'is_unknown': True})
        ai_start_roads = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=8),
            {
                'description': "The AI racers' start road (index into the race's roads, 0x77af30) by grid kind + race "
                'direction x 4, -1 none (0x435d30)'
            },
        )
        rest = (BytesBlock(length=0x44), {'description': 'The rest of the settings, not decoded'})


class NfsuTrackInfos(ChunkBlock):
    block_description = "NFSU races' settings (GLOBAL/GLOBALB, Speed1.exe 0x442040)"

    CHUNK_ID = 0x00034201

    class Fields(ChunkBlock.Fields):
        tracks = (records_to_chunk_end(NfsuTrackInfo(), 0xFC), {'description': 'Races'})

    def matches_chunk(self, ctx) -> bool:
        # NFSU2's and NFSMW's records are of other sizes
        payload = peek_chunk_payload(ctx, 0x30)
        return peek_chunk_length(ctx) % 0xFC == 0 and payload[0x20:0x28] == b'Location'


class NfsuRaceMessage(DeclarativeCompoundBlock):
    block_description = (
        "A message of the races' HUD (0x20 bytes; PlayerMessages::PlayerMessages Speed1.exe 0x4367e0: message i uses "
        'record i)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        unk0 = (IntegerBlock(length=4), {'is_unknown': True, 'description': 'A different value in every record'})
        unk1 = (
            ArrayBlock(child=IntegerBlock(length=1), length=3),
            {'is_unknown': True, 'description': "The first two the record's index in most records"},
        )
        race_types = (
            BitFlagsBlock(length=1, flag_names=[(0, 'circuit'), (1, 'drag'), (2, 'drift'), (3, 'sprint')]),
            {'description': 'The race types the message is enabled in'},
        )
        values = (
            ArrayBlock(child=DecimalBlock(length=4), length=5),
            {
                'is_unknown': True,
                'description': 'Floats in every record (0.1, 0.3, 50, 120 ...); not read by the physics',
            },
        )
        unk2 = (BytesBlock(length=4), {'is_unknown': True})


class NfsuRaceMessages(ChunkBlock):
    block_description = (
        "The races' HUD messages (GLOBAL/GLOBALB chunk 0x34a07, 31 records from the 16-aligned data; loader 0x436000, "
        'entry 21 of the chunk loader table, keeps it at 0x736198; unloader 0x436020)'
    )

    CHUNK_ID = 0x00034A07
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        messages = (records_to_chunk_end(NfsuRaceMessage(), 0x20), {'description': 'Messages'})

    def matches_chunk(self, ctx) -> bool:
        start = ctx.buffer.tell() + 8
        return (peek_chunk_length(ctx) - (-start % 0x10)) % 0x20 == 0


NFSU_BUNDLE_CHUNK_BLOCKS = [
    ZeroChunk(),
    NfsuSolidPack(),
    NfsuTexturePack(),
    TextureAnimPack(),
    NfsmwScenery(),
    Nfsu2Scenery(),
    NfsuScenery(),
    NfsuStreamingSections(),
    Nfsu2SceneryOverrides(),
    Nfsu2SceneryGroups(),
    BlackBoxDataMaps(),
    Nfsu2StreamerBarriers(),
    NfsmwSceneryOverrides(),
    NfsmwSceneryGroups(),
    NfsmwSceneryHierarchies(),
    NfsmwStreamingSections(),
    NfsmwVisibleSections(),
    Nfsu2VisibleSections(),
    NfsuVisibleSections(),
    Nfsu2StreamingSections(),
    NfsuTrackPath(),
    NfsuRoads(),
    NfsuPositionMarkers(),
    NfsuTopologyTreeNodes(),
    NfsuTopologyTreeSquares(),
    NfsuTopologyTreePolygons(),
    NfsuTopologyTreeIndexes(),
    NfsuTopologyTreeBounds(),
    Nfsu2Topology(),
    Nfsu2Smackables(),
    Nfsu2LightFlareSection(),
    Nfsu2WorldLightSection(),
    NfsmwSmackables(),
    NfsuTrackInfos(),
    NfsuRaceMessages(),
    Nfsu2Roads(),
    NfsmwRoadNetwork(),
    NfsuLightMaterial(),
    NfsmwLightMaterial(),
    NfsuCarTypeInfos(),
    Nfsu2CarTypeInfos(),
    NfsmwCarTypeInfos(),
    NfsuCarSkins(),
    Nfsu2CarSlotGroups(),
    NfsmwCarSlotGroups(),
    NfsuCarPartDatabase(),
    Nfsu2CarPartDatabase(),
    NfsmwCarPartDatabase(),
    NfsuEmitterDefinitions(),
    Nfsu2EmitterDefinitions(),
    NfsuEmitterInstances(),
    Nfsu2EmitterInstances(),
    Chunk80034020(),
]


def label_stream_sections(chunks: list, blocks: list):
    """Names the unloaded chunks of an NFSU stream file (`NfsuChunkBundle` with sceneries: TRACKS/STREAML1R*.BUN) after
    the section they belong to: a section is its scenery chunk (named by `NfsuScenery.peek_label`) and the chunks up to
    the next one (its geometry pack, its texture pack). NFSU2 and NFSMW sections end with their sceneries (a drivable
    one with two: its own and its props): their packs keep their labels (`NfsuGeometryPack.peek_label`: the section
    whose scenery they serve). `blocks`: the possible blocks of the chunks (their `choice_index`)"""
    if not any(isinstance(blocks[chunk['choice_index']], NfsuScenery) for chunk in chunks):
        return
    section = None
    for chunk in chunks:
        slot = unloaded_slot(chunk['data'])
        if isinstance(chunk['data'], dict) and chunk['data'].get('chunk_id') == 0x80034100:
            section = slot.label if slot is not None else None
        elif slot is not None and section is not None and slot.label is not None:
            slot.label = section


class NfsuChunkBundle(DeclarativeCompoundBlock):
    block_description = (
        'Chunk bundle (*.BUN, *.BIN, uncompressed *.lzc): a sequence of chunks, each '
        'having 32-bit id, 32-bit payload length and payload; chunks with the highest bit '
        'of id set are containers of other chunks. Geometry packs, texture packs, scenery, '
        'streaming sections table, track paths and roads (NFSU races), roads (NFSU2 Routes*.bin), the road '
        'network (NFSMW L2RA.BUN) are decoded, other chunks are kept as raw bytes'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        chunks = chunks_field(NFSU_BUNDLE_CHUNK_BLOCKS, 'Chunks', byte_length=(REMAINING, 'until the end of file'))

    def read(self, ctx, name: str = '', read_bytes_amount=None):
        data = super().read(ctx, name, read_bytes_amount)
        label_stream_sections(data['chunks'], self.field_blocks_map['chunks'].child.possible_blocks)
        return data


class NfsuStreamBundle(NfsuChunkBundle):
    """A chunk bundle with sceneries: the stream file of a world (TRACKS/STREAM<location>.BUN: the sceneries, geometry
    and texture packs of its sections), exported as the world's geometry (`BlackBoxStreamSerializer`)"""

    serializer = 'BlackBoxStreamSerializer'


class NfsuModelBundle(NfsuChunkBundle):
    """A chunk bundle with geometry packs and no sceneries (GLOBAL/INGAMEB.BUN, InGameCommon.bun, InGameA.bun, GLOBALB,
    FRONTEND/PLATFORMS/*.BIN): its meshes exported as props (`NfsuModelBundleSerializer`)"""

    serializer = 'NfsuModelBundleSerializer'


class NfsuTrackBundle(BlackBoxWorldSpatialEditable, NfsuChunkBundle):
    """A chunk bundle with the streaming sections table of a world: an NFSU race bundle (`world_game` "nfsu"), the
    NFSU2 and NFSMW location bundles (subclasses); opened in the world editor (`BlackBoxWorldSpatialEditable`, the
    edit kinds `world_spatial_edit`)"""

    serializer = 'NfsuWorldSerializer'
    world_game = 'nfsu'
    world_instance_block = NfsuSceneryInstance()
    world_instance_flags = NFSU_INSTANCE_FLAGS
    world_spatial_edit = NFSU_WORLD_SPATIAL_EDIT_KINDS
    world_description = (
        'NFSU race bundle (TRACKS/TRACKBnnnn.lzc, uncompressed): the streaming sections table of the world, stored in '
        "TRACKS/STREAM<location>.BUN (the city's STREAML1RA.BUN, every circuit and sprint race lists all its 401 "
        "sections), the drivable sections' boundaries and visible lists, the race's route, roads and markers."
    )

    @property
    def schema(self) -> Dict:
        schema = super().schema
        return {
            **schema,
            'block_description': self.world_description + ' ' + NfsuChunkBundle().schema['block_description'],
            'spatial_edit': [*schema.get('spatial_edit', []), *self.world_spatial_edit],
            # the fields of a placed object of the stream file, for the GUI's section of a selected one
            'world_object_schema': self.world_instance_block.schema,
        }

    # an NFSU race's route (`resources/blackbox/maps/nfsu_race.py`); the NFSU2 and NFSMW locations keep none

    def race_route(self, read_data):
        from resources.blackbox.maps.nfsu_race import has_route, nfsu_route

        return nfsu_route(read_data) if self.world_game == 'nfsu' and has_route(read_data) else None

    def race_route_values(self, read_data, points, closed, start=None):
        from resources.blackbox.maps.nfsu_race import nfsu_route_values, race_heights

        return nfsu_route_values(read_data, points, closed, start, race_heights(read_data))

    def race_route_reversed_values(self, read_data, points, closed):
        from resources.blackbox.maps.nfsu_race import reversed_zone_values

        return {**super().race_route_reversed_values(read_data, points, closed), **reversed_zone_values(read_data)}

    def race_route_heights(self, read_data, points):
        from resources.blackbox.maps.nfsu_race import route_heights

        return route_heights(read_data, points)

    def race_route_distances(self, read_data, points, closed):
        from resources.blackbox.maps.nfsu_race import route_distances

        return route_distances(points, closed)[0]

    def track_slots(self, read_data, resource_id: str):
        from library.linked_files import linked_file
        from library.utils.id import id_to_path
        from resources.blackbox.maps.nfsu_race import race_slots

        if self.race_route(read_data) is None:
            return []
        return race_slots(
            read_data, id_to_path(resource_id), linked_file('nfsu_world_global_textures').path(resource_id)
        )

    def save_track(self, read_data, resource_id: str, race: int):
        """The race as `race` (`race_slots`): its bundle TRACKB<race>.lzc written with this one's compression, the
        race's lists made `race`'s, and this race's textures TEX<race>TRACK.BIN"""
        import os
        from library import require_file
        from library.linked_files import linked_file
        from library.utils.id import id_to_path
        from resources.blackbox.maps.nfsu_race import UncompressedFile, save_race

        slot = next((s for s in self.track_slots(read_data, resource_id) if s['race'] == race), None)
        if slot is None:
            raise ValueError(f'The race cannot be saved as race {race}: not a race of its kind in the city')
        if slot['current'] or os.path.abspath(slot['path']) == os.path.abspath(id_to_path(resource_id)):
            raise ValueError('This is the opened race: save it with Save')
        _, root_block, root_data = require_file(id_to_path(resource_id))
        textures = linked_file('nfsu_world_race_textures').path(resource_id)
        if root_data is read_data:
            # an uncompressed bundle
            return save_race(UncompressedFile(root_block), {'data': read_data}, read_data, race, slot['path'], textures)
        return save_race(root_block, root_data, read_data, race, slot['path'], textures)


class Nfsu2LocationBundle(NfsuTrackBundle):
    serializer = 'Nfsu2WorldSerializer'
    world_game = 'nfsu2'
    world_instance_block = Nfsu2SceneryInstance()
    world_instance_flags = NFSU2_INSTANCE_FLAGS
    world_spatial_edit = NFSU2_WORLD_SPATIAL_EDIT_KINDS
    world_description = (
        'NFSU2 location bundle (TRACKS/L4RA.BUN: Bayview, and the other L4R*.BUN): the streaming sections table of the '
        "world, stored in TRACKS/STREAM<location>.BUN, the sections' boundaries and visible lists, the scenery "
        'overrides and groups, the streamer barriers.'
    )


class NfsmwLocationBundle(NfsuTrackBundle):
    serializer = 'NfsmwWorldSerializer'
    world_game = 'nfsmw'
    world_instance_block = NfsmwSceneryInstance()
    world_instance_flags = NFSMW_INSTANCE_FLAGS
    world_spatial_edit = NFSMW_WORLD_SPATIAL_EDIT_KINDS
    world_description = (
        'NFSMW location bundle (TRACKS/L2RA.BUN): the streaming sections table of the world, stored in '
        "TRACKS/STREAML2RA.BUN, the sections' boundaries and visible lists, the scenery overrides, groups and "
        'hierarchies, the road network.'
    )
