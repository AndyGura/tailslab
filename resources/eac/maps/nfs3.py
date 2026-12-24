from typing import Dict, List

from library.linked_files import LinkedFile
from library.read_blocks import (
    FittedBytesBlock,
    REMAINING,
    DeclarativeCompoundBlock,
    IntegerBlock,
    BytesBlock,
    ArrayBlock,
    EnumByteBlock,
    DelegateBlock,
    LengthPrefixedArrayBlock,
    DecimalBlock,
    FixedPointBlock,
    OptionalBlock,
    SubByteCompoundBlock,
    CountOf,
    OwnSize,
)
from library.read_blocks.misc.value_validators import Eq
from resources.eac.fields.misc import Point3D, Quaternion
from resources.eac.maps.nfs3_spatial import FRD_SPATIAL_EDIT_KINDS, FrdSpatialEditable, Nfs3SpeedsSpatialEditable


class FrdPositionBlock(DeclarativeCompoundBlock):
    block_description = (
        'A track slice: the row of consecutive high-res track polygons (chunk 4) across '
        'the road at one slice, one COL collision_data record each ([Nfs3CollisionExtraDataRecord]'
        '(#nfs3collisionextradatarecord), the same index among all blocks of the track). A track block usually '
        'has 8 of them, together covering all polygons of the high-res track chunk'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        polygon = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Index of the first polygon of this group in the high-res track polygon chunk '
                '(`polygons[4]` of the corresponding [FrdPolyBlock](#frdpolyblock))'
            },
        )
        num_polygons = (IntegerBlock(length=1, is_signed=False), {'description': 'Amount of polygons in this group'})
        unk = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'The interactive music event of the slice, 4..9 in the NFS3 tracks: when it changes '
                'under the car the music follows, nfs3.exe sends the new value to the music map (SNDpathevent '
                '0x4e70fc, from 0x412d60 through 0x4211c0) as an event of its events table ([EaMusicMap](#eamusicmap))',
            },
        )
        alt_slice_1 = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'The slice at the other end of a shortcut starting at this slice, -1 (0xFFFF) when '
                'none. A shortcut (a connecting road, a corner cut, the neck of a turnaround) has no slices of its '
                'own: the slices at its two ends name each other, a run of neighbouring slice pairs per shortcut '
                '(TR02: 854..856 <-> 966..964). When a car is on no polygon of the slices around its own, nfs3.exe '
                'searches the polygons around the nearer of the two slices of the slice and its neighbours '
                '(BWorld_FindPolygonForks 0x41f330), so the car keeps a track position on a shortcut. The AI follows '
                'the slices in order and never takes one'
            },
        )
        alt_slice_2 = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'The slice at the other end of another shortcut, -1 when none, used like `alt_slice_1` '
                '(the shortcuts of a track use either field, a slice where two meet both)'
            },
        )


class FrdBlockPolygonData(DeclarativeCompoundBlock):
    block_description = (
        'Per-polygon data of the high-res track polygons: one record per polygon of '
        '`polygons[4]` chunk of the corresponding [FrdPolyBlock](#frdpolyblock)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        vroad_idx = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Index of entry in `vroad` array of the block: orientation of the road surface '
                'at this polygon'
            },
        )
        flags = (
            SubByteCompoundBlock(
                length=1,
                schema=[
                    (1, 'barriers', 'boolean', [], 'The barrier / wall check runs on this polygon (nfs3.exe 0x4304b0)'),
                    (1, 'objects', 'boolean', [], 'Track objects on this polygon are tested (0x4311d0)'),
                    (
                        6,
                        'surface',
                        'number',
                        [],
                        'Road surface type, the index in the grip table (0x55ed30). Polygons whose low 4 bits are '
                        '0xe are never found by the road search (0x41e990)',
                    ),
                ],
            ),
            {
                'description': 'Road surface byte: bits 0x3f `surface` the surface type, the index in the grip table '
                '(nfs3.exe 0x55ed30); bit 0x40 `objects`: objects on this polygon are tested (0x4311d0); bit 0x80 '
                '`barriers`: the barrier / wall check (0x4304b0). The road search (0x41e990) never finds a polygon '
                'with flags & 0xf == 0xe'
            },
        )
        unk = (BytesBlock(length=6), {'is_unknown': True})


class FrdBlockVroadData(DeclarativeCompoundBlock):
    block_description = (
        'Virtual road entry: orientation of the road surface, referenced by index from '
        '`polygons[].vroad_idx` of the block'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        normal = (
            Point3D(child=FixedPointBlock(length=2, fraction_bits=15, is_signed=True)),
            {'description': 'A normal vector of the surface, unit length (or zero)'},
        )
        forward = (
            Point3D(child=FixedPointBlock(length=2, fraction_bits=15, is_signed=True)),
            {'description': 'A forward vector of the surface, unit length (or zero)'},
        )


class FrdXobjRef(DeclarativeCompoundBlock):
    block_description = (
        'Reference to an extra object (XOBJ) placed in the block. Animated extra objects are not always listed'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Position of the object, equals to its reference point (`pt_ref`)'},
        )
        radius = (
            FixedPointBlock(length=2, fraction_bits=8, is_signed=True),
            {
                'description': 'Collision radius in meters, unit 1/256 m (nfs3.exe reads it as a signed 16-bit value '
                '`<< 8`, 16.16), halved for `type` 1 and doubled for `type` 2 (the low nibble of `type`; 0x41ff20). '
                'The object collision (0x41d350, 0x430da0) uses the result'
            },
        )
        global_no = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Sequence number of the object among all extra objects of the track: the index in '
                "the game's object state table (0x5dd230, 512 entries of 3 bytes: standing / knocked away)"
            },
        )
        unk1 = (IntegerBlock(length=2, is_signed=False), {'is_unknown': True})
        cross_index = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Index of the object in `polyobj` of the block (the first POLYOBJ chunk), 0 if '
                'the object is in another chunk'
            },
        )
        type = (
            EnumByteBlock(enum_names=[(1, 'solid'), (2, 'knockable'), (3, 'no_collision')]),
            {
                'description': 'Object type (nfs3.exe 0x41d350): knockable (2) is knocked away when the car hits it '
                'at round(abs(vx) + abs(vz)) >= 11 m/s and is a solid wall otherwise; 3: no collision response, '
                '0x41d350 returns 2 for it and the hit counts as a crash when the car speed is above 2; other '
                'values (1) are solid. The low nibble also scales `radius` (0x41ff20). The NFS3 tracks have 1, 2 and 3'
            },
        )


class FrdPolyObjRef(DeclarativeCompoundBlock):
    block_description = (
        'Reference to an object of the first POLYOBJ chunk of the block '
        '(`polyobj[0]` of the corresponding [FrdPolyBlock](#frdpolyblock)), same order. '
        'Variable size: 16 bytes, or 20 for an extra object (XOBJ)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        size = (
            IntegerBlock(length=2, is_signed=False, programmatic_value=OwnSize()),
            {'description': 'Record size in bytes'},
        )
        type = (
            IntegerBlock(length=1, is_signed=False),
            {'description': 'Object type: 1 - polygons of the block, 4 - extra object (XOBJ)'},
        )
        objno = (IntegerBlock(length=1, is_signed=False), {'description': 'Object number', 'is_unknown': True})
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Reference point of the object'},
        )
        xobj_idx = (
            OptionalBlock(
                child=IntegerBlock(length=4, is_signed=False),
                criteria=(lambda ctx: ctx.data('type') == 4, 'type == 4'),
            ),
            {
                'description': 'Index of the extra object in its chunk (`extraobject_blocks[4 * block_index]` of '
                'the track file)'
            },
        )


class FrdSoundSource(DeclarativeCompoundBlock):
    block_description = (
        "A sound source placed in the block: a sound of the track's sound bank played around it. nfs3.exe (0x41bb50, "
        "each frame) goes through the blocks visible from the car's block (`neighbour_data`) and plays the FIRST "
        'sound source of each block having one (0x41d210; a second one of a block is never played), at the volume '
        'min(127, 262144 / d²), d the distance in metres (full up to 45 m, 1 at 512 m), panned by its direction'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Position of the sound source'},
        )
        sound = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': "The sound: a slot of the track's sound bank, bank slot 3 (0x413bc0 loads "
                '`GameData/Audio/SFX/TR3D<nn>.BNK` with 3D sound, else `TRAM<nn>.BNK`, `TRAMB<nn>.BNK` for tracks '
                'from 9 on, with the suffix `N` at night, `W` in the rain, `NW` both; 0x417080 plays from the bank '
                'of slot 3 for the voices 0x12 / 0x13). Slots 0..20 in the NFS3 tracks. On Hometown (track 0) sound '
                '4 starts only half of the times (0x416fc0)'
            },
        )
        mode = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'How the sound plays (0x41d210): 1 at random moments (voice 0x13: when bits 3..5 of '
                'the frame counter 0x5f1fa8 equal a random 0..7, drawn again after each start: about once every 64 '
                'frames), any other value continuously (voice 0x12: one sound at a time, of the first block in the '
                'list having one; stopped when no block has one). 0 or 1 in the NFS3 tracks'
            },
        )


# The light types of the NFS3 track light sources, the table at nfs3.exe 0x55e3dc (12 bytes each: colour 0xAARRGGBB,
# u16 blinking, u8 bit, u8 phase, float size), indexed by the type's low 4 bits: name, colour, size (of the two glows:
# `glw0` of half diagonal 0.025 x size of the focal length, a fixed size on the screen; `glw3` of 0.2625 x size metres),
# blinking (bit, phase in sim ticks: lit while bit `bit` of sim tick + phase is 0) or None
NFS3_TRACK_LIGHT_TYPES = [
    ('white', 0xFFDEEAEB, 5.0, None),
    ('white_dim', 0xB9FFFFFF, 4.5, None),
    ('warm_white', 0xFFFFFFD2, 5.0, None),
    ('cyan', 0xFF80E5F0, 4.5, None),
    ('amber', 0xFFD9C45E, 5.0, None),
    ('red_blinking', 0xFFDF1616, 5.0, (6, 0)),
    ('red_blinking_fast', 0xFFDF1616, 5.0, (5, 27)),
    ('bright_red_blinking', 0xFFFF0000, 3.125, (6, 0)),
    ('grey_blue', 0xFFA3B1BE, 3.75, None),
    ('red', 0xFFDF1616, 3.125, None),
    ('red_dim', 0xBADF1616, 2.5, None),
    ('blue', 0xFF1E95E3, 2.5, None),
    ('blue_blinking', 0xFF1E95E3, 3.125, (6, 0)),
    ('yellow', 0xFFE0E027, 3.75, None),
    ('white_2', 0xFFDEEAEB, 5.0, None),
    ('white_3', 0xFFDEEAEB, 5.0, None),
]


def _nfs3_light_type_description(index: int) -> str:
    name, color, size, blink = NFS3_TRACK_LIGHT_TYPES[index]
    rgb = f'#{color & 0xFFFFFF:06X}' + (f' alpha {color >> 24}' if color >> 24 != 0xFF else '')
    blinking = (
        f', blinking {(1 << blink[0]) / 64:g} s on / off' + (f' (phase {blink[1]})' if blink[1] else '')
        if blink
        else ''
    )
    return f'{index} `{name}`: {rgb}, size {size:g}{blinking}'


class FrdLightSource(DeclarativeCompoundBlock):
    block_description = (
        'A light source placed in the block: a glow nfs3.exe draws (0x41c9f0 -> 0x491190, for every block drawn, day '
        'and night, unless the effects detail is off) as two additive squares (polygon flags 1, SRCALPHA / ONE) made on '
        'the screen around its centre, both turned by (x / z + 1) / 4 turns as it moves across the screen: `SFX.FSH` '
        "image `glw0` of the type's colour faded by (256 - z) / 256 and of a fixed size on the screen (half diagonal "
        "0.025 x size x the focal length), and `glw3` of the type's colour and of a fixed size in the world (half "
        "diagonal 0.2625 x size metres: the vertices' rhw 1.05 / z x size x 0.25). z is the depth in metres, drawn "
        'from 1 to 256 m with the centre on the screen; both are z tested as if at z / 1.05 (rhw 1.05 / z, the '
        "track's 1 / z), in front of the lamp they sit in. A car within 16 m of a light of the slices around it gets "
        'its colour added to its ambient light (0x4b9550)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Position of the light source'},
        )
        type = (
            EnumByteBlock(enum_names=[(i, t[0]) for i, t in enumerate(NFS3_TRACK_LIGHT_TYPES)]),
            {
                'description': 'The light type: its colour, size and blinking, of the table at nfs3.exe 0x55e3dc '
                '(type & 15; blinking at 64 sim ticks per second):<br/>- '
                + '<br/>- '.join(_nfs3_light_type_description(i) for i in range(len(NFS3_TRACK_LIGHT_TYPES)))
            },
        )
        unk = (
            IntegerBlock(length=3, is_signed=False),
            {'description': 'The high bytes of the type: 0 in every NFS3 track, never read (0x491190 takes type & 15)'},
        )


class FrdBlock(DeclarativeCompoundBlock):
    block_description = (
        'Track block: a segment of the track. Contains terrain vertices with shading, '
        'road orientation data and references to objects placed in this segment. '
        'Polygons of the block are stored separately, in the [FrdPolyBlock](#frdpolyblock) '
        'with the same index'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'Position of the block in the world: the mean of its terrain vertices (`vertices` from '
                '`num_vertices_obj` up to `num_vertices_high`) truncated to whole numbers, in every block of the NFS3 '
                'tracks. Not on the road centre line (the COL slices are): 4 m from the middle of its slices and '
                '5 m above them on average'
            },
        )
        bounds = (
            ArrayBlock(child=Point3D(child=DecimalBlock(length=4)), length=4),
            {'description': 'Block bounding rectangle'},
        )
        num_vertices = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('vertices')),
            {'description': 'Total amount of vertices'},
        )
        num_vertices_high = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'End of the vertices used by high-res terrain polygons. `vertices` are ordered: '
                'POLYOBJ object vertices (up to `num_vertices_obj`), terrain vertices of low-res, then '
                'medium-res, then high-res polygons (up to `num_vertices_low`, `num_vertices_med`, '
                '`num_vertices_high`), then vertices of the lanes polygons'
            },
        )
        num_vertices_low = (
            IntegerBlock(length=4, is_signed=False),
            {'description': 'End of the vertices used by low-res terrain polygons'},
        )
        num_vertices_med = (
            IntegerBlock(length=4, is_signed=False),
            {'description': 'End of the vertices used by medium-res terrain polygons'},
        )
        num_vertices_dup = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('vertices')),
            {'description': 'Equals to `num_vertices`'},
        )
        num_vertices_obj = (
            IntegerBlock(length=4, is_signed=False),
            {'description': 'Amount of vertices used by POLYOBJ objects of the block, they go first in `vertices`'},
        )
        vertices = (
            ArrayBlock(child=Point3D(child=DecimalBlock(length=4)), length='num_vertices'),
            {'description': 'Vertices. Coordinates are global (not relative to block position)'},
        )
        vertex_shading = (
            ArrayBlock(child=IntegerBlock(length=4, is_signed=False), length='num_vertices'),
            {
                'description': 'Per-vertex shading colour 0xAARRGGBB, one item per vertex (alpha 0xFF but for 206 '
                'of the 414749 vertices of the NFS3 tracks). nfs3.exe draws texel x colour: the block render '
                "0x41cdc0 passes the block's vertices (+0x70) and shading (+0x74) to the vertex transform 0x41a970 "
                '(terrain and POLYOBJ objects), its Direct3D driver D3DA.DLL blends with D3DTBLEND_MODULATEALPHA '
                '(0x6000410c, never changed: the alpha is texel alpha x shading alpha). At load '
                "(0x419750 -> 0x419660) each channel c becomes c * p / 100 (integer division), p the day HRZ's ambient "
                'light percentage of the channel (100 in every NFS3 day HRZ; 0x419870 greys it for software '
                "rendering). The export's vertex colours (OBJ `v` colours, GLB COLOR_0: RGB / 255, not linearized)"
            },
        )
        neighbour_data = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=False), length=2 * 0x12C),
            {
                'description': '300 pairs of 16-bit values: (neighbouring block index, unknown). '
                'Unused pairs have index 0xFFFF'
            },
        )
        num_start_pos = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Index of the first `positions` entry of this block among all blocks of the '
                'track (sum of `num_positions` of all previous blocks): its first slice, the index of its COL '
                'collision_data record'
            },
        )
        num_positions = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('positions')),
            {'description': 'Amount of items in `positions`'},
        )
        num_polygons = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('polygons')),
            {
                'description': 'Amount of items in `polygons`. Equals to the amount of high-res track '
                'polygons (`polygons[4]` chunk of the [FrdPolyBlock](#frdpolyblock))'
            },
        )
        num_vroad = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('vroad')),
            {'description': 'Amount of items in `vroad`'},
        )
        num_xobj = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('xobj')),
            {'description': 'Amount of items in `xobj`'},
        )
        num_polyobj = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('polyobj')),
            {'description': 'Amount of items in `polyobj`'},
        )
        num_soundsrc = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('soundsrc')),
            {'description': 'Amount of items in `soundsrc`'},
        )
        num_lightsrc = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('lightsrc')),
            {'description': 'Amount of items in `lightsrc`'},
        )
        positions = (
            ArrayBlock(child=FrdPositionBlock(), length='num_positions'),
            {'description': 'Groups of high-res track polygons ("rows" across the road)'},
        )
        polygons = (
            ArrayBlock(child=FrdBlockPolygonData(), length='num_polygons'),
            {'description': 'Per-polygon data (road orientation reference + flags) for the high-res track polygons'},
        )
        vroad = (
            ArrayBlock(child=FrdBlockVroadData(), length='num_vroad'),
            {'description': 'Virtual road: orientation vectors of the road surface, referenced from `polygons`'},
        )
        xobj = (
            ArrayBlock(child=FrdXobjRef(), length='num_xobj'),
            {'description': 'References to extra objects (XOBJ) placed in this block'},
        )
        polyobj = (
            ArrayBlock(child=FrdPolyObjRef(), length='num_polyobj'),
            {'description': 'References to the objects of the first POLYOBJ chunk of the block'},
        )
        polyobj_unused = (
            FittedBytesBlock(
                length=(
                    lambda ctx: sum(4 for x in ctx.data('polyobj') if x['type'] != 4),
                    '4 * (amount of `polyobj` items with type != 4)',
                ),
            ),
            {
                'description': 'Unused space: `polyobj` area is 20 * `num_polyobj` bytes long, 16-byte records '
                'leave 4 bytes each at the end',
                'is_unknown': True,
            },
        )
        soundsrc = (
            ArrayBlock(child=FrdSoundSource(), length='num_soundsrc'),
            {'description': 'Sound sources'},
        )
        lightsrc = (
            ArrayBlock(child=FrdLightSource(), length='num_lightsrc'),
            {'description': 'Light sources'},
        )


class FrdPolygonRecord(DeclarativeCompoundBlock):
    block_description = 'A single quad polygon of terrain or object'

    class Fields(DeclarativeCompoundBlock.Fields):
        vertices = (
            ArrayBlock(child=IntegerBlock(length=2), length=4),
            {
                'description': 'Indexes of the 4 vertices in the vertex table of the enclosing track block '
                '(terrain polygons) or extra object (object polygons). nfs3.exe draws a track block polygon (terrain, '
                'lanes, POLYOBJ: 0x41b300) with its vertices in this order, an extra object polygon (0x41b640) in the '
                'order 1, 0, 3, 2: its texture corners and its front side go by that order (`texture_blocks` '
                '`corners`)'
            },
        )
        tex_id = (
            IntegerBlock(length=2),
            {
                'description': 'Index of entry in `texture_blocks` table of the track file, which defines the real '
                'texture index in the QFS archive and UV coordinates of polygon corners'
            },
        )
        tex_flags = (
            IntegerBlock(length=2),
            {
                'description': 'Texture flags. Zero for terrain polygons, non-zero only in the lanes chunk. With '
                "`flags` 0x04 the `texture_blocks` item of the animation's first frame (nfs3.exe 0x41b300), equal to "
                '`tex_id` in every NFS3 track',
                'is_unknown': True,
            },
        )
        flags = (
            IntegerBlock(length=1),
            {
                'description': 'Bits, as nfs3.exe draws the polygon (0x41b300, 0x41b640): 0x10 seen from both sides '
                '(no back face test), 0x04 animated texture (`animation`), 0x01 not fogged (the quad drawing 0x433bb0 turns '
                'fog off for it). 0x20 and 0x40 are seen too (trees, signs)',
                'is_unknown': True,
            },
        )
        animation = (
            IntegerBlock(length=1),
            {
                'description': 'The animation of a polygon with `flags` 0x04: the low 3 bits the number of frames, '
                'the others the sim ticks per frame; nfs3.exe (0x41b300, 0x41b640) draws the `texture_blocks` item '
                '`tex_flags` + (sim tick / ticks per frame) % frames (2..4 frames of 10..15 ticks in the NFS3 '
                'tracks). 0xF9 on other polygons',
            },
        )


class FrdPolygonsBlock(DeclarativeCompoundBlock):
    block_description = 'A chunk of terrain polygons of a track block'

    class Fields(DeclarativeCompoundBlock.Fields):
        sz = (
            IntegerBlock(length=4),
            {'description': 'Amount of polygons in this chunk. 0 means the chunk is absent and no data follows'},
        )
        data = (
            DelegateBlock(
                possible_blocks=[
                    LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=FrdPolygonRecord()),
                    BytesBlock(length=0),
                ],
                choice_index=lambda ctx, **_: 0 if ctx.data('sz') != 0 else 1,
            ),
            {
                'description': 'Polygons. This data is presented only if sz != 0. The array length prefix '
                'duplicates `sz`'
            },
        )


class FrdPolyObjPolygonsBlock(DeclarativeCompoundBlock):
    block_description = 'Polygons of a single per-block object (POLYOBJ)'

    class Fields(DeclarativeCompoundBlock.Fields):
        type = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Object type: 1 - polygons follow; 4 - the object is an extra object (XOBJ), its '
                'geometry is stored in the corresponding chunk of `extraobject_blocks` and nothing '
                'follows here'
            },
        )
        data = (
            DelegateBlock(
                possible_blocks=[
                    LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=FrdPolygonRecord()),
                    BytesBlock(length=0),
                ],
                choice_index=lambda ctx, **_: 0 if ctx.data('type') == 1 else 1,
            ),
            {'description': 'Polygons of the object. This data is presented only if type == 1'},
        )


class FrdPolyObjBlock(DeclarativeCompoundBlock):
    block_description = 'A chunk of per-block objects (POLYOBJ)'

    class Fields(DeclarativeCompoundBlock.Fields):
        sz = (
            IntegerBlock(length=4),
            {
                'description': 'Total amount of polygons of all objects in this chunk. 0 means the chunk is absent and '
                'no data follows'
            },
        )
        data = (
            DelegateBlock(
                possible_blocks=[
                    LengthPrefixedArrayBlock(child=FrdPolyObjPolygonsBlock(), length_block=IntegerBlock(length=4)),
                    BytesBlock(length=0),
                ],
                choice_index=lambda ctx, **_: 0 if ctx.data('sz') > 0 else 1,
            ),
            {
                'description': 'Objects. This data is presented only if sz > 0. The array length prefix is the '
                'amount of objects, including the XOBJ references (type == 4)'
            },
        )


class FrdPolyBlock(DeclarativeCompoundBlock):
    block_description = (
        'Polygons of a track block (the [FrdBlock](#frdblock) with the same index): 7 '
        'chunks of terrain polygons + 4 chunks of per-block objects'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        polygons = (
            ArrayBlock(child=FrdPolygonsBlock(), length=7),
            {
                'description': 'Terrain polygon chunks: 0 - low-res track, 1 - low-res misc (non-track), '
                '2 - medium-res track, 3 - medium-res misc, 4 - high-res track, 5 - high-res misc, '
                '6 - lanes: the lane markings (textures `lin<n>` of `SFX.FSH`: `lane` items of `texture_blocks`), '
                'drawn with the high-res chunks only (nfs3.exe Render_TrackBlocks 0x41cdc0). Low/medium/high-res '
                'chunks are alternative levels of detail of the same terrain (roughly 1/4, 1/2 and full amount of '
                'polygons)'
            },
        )
        polyobj = (
            ArrayBlock(child=FrdPolyObjBlock(), length=4),
            {
                'description': '4 chunks of per-block objects. Extra objects (XOBJ) referenced from chunk N are '
                'stored in `extraobject_blocks[4 * block_index + N]` of the track file. nfs3.exe draws chunk 3 and '
                'its extra objects neither at night nor with weather (Render_TrackBlocks 0x41cdc0)'
            },
        )


class ExtraObjectDataCrossType4(DeclarativeCompoundBlock):
    block_description = 'Extra data of a static extra object (cross_type == 4)'

    class Fields(DeclarativeCompoundBlock.Fields):
        pt_ref = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Reference point: position of the object in the world. Object vertices are relative to it'},
        )
        animation_size = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('animation')),
            {
                'description': 'Size of `animation` in bytes. nfs3.exe reads every extra object as `pt_ref`, this '
                'size and that many bytes. 0 in every static object of the NFS3 tracks'
            },
        )
        animation = (
            BytesBlock(length=('animation_size', '`animation_size`')),
            {'description': 'Animation data, empty in every static object of the NFS3 tracks'},
        )


class AnimData(DeclarativeCompoundBlock):
    block_description = 'Animation keyframe of an extra object'

    class Fields(DeclarativeCompoundBlock.Fields):
        pt = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Object position at this keyframe'},
        )
        orientation = (
            Quaternion(child=FixedPointBlock(length=2, fraction_bits=14, is_signed=True)),
            {
                'description': "Object orientation at this keyframe. Object vertices are rotated by it (v' = q v "
                'q^-1), then moved to `pt`'
            },
        )


class ExtraObjectDataCrossType3(DeclarativeCompoundBlock):
    block_description = 'Extra data of an animated extra object (cross_type == 3)'

    class Fields(DeclarativeCompoundBlock.Fields):
        pt_ref = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'Reference point, read like the one of static objects (`pt_ref` of '
                '[ExtraObjectDataCrossType4](#extraobjectdatacrosstype4)). The animated objects of the NFS3 tracks '
                'hold no position here (six 16-bit values, or zeros), the keyframes place them',
                'is_unknown': True,
            },
        )
        animation_size = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=lambda ctx: 8 + 20 * len(ctx.data('animdata'))),
            {
                'description': 'Size of the animation (the fields after this one) in bytes: 8 + 20 * `num_animdata`. '
                'nfs3.exe reads every extra object as `pt_ref`, this size and that many bytes'
            },
        )
        animation_size_2 = (
            IntegerBlock(length=2, is_signed=False, programmatic_value=lambda ctx: 8 + 20 * len(ctx.data('animdata'))),
            {
                'description': 'The animation header (like the NFS2 animated prop record) starts with its size '
                'again: equals `animation_size` in every animated object of the NFS3 tracks'
            },
        )
        type = (IntegerBlock(length=1, value_validator=Eq(3)), {'description': 'Animation type, always 3'})
        objno = (IntegerBlock(length=1), {'description': 'Object number', 'is_unknown': True})
        num_animdata = (
            IntegerBlock(length=2, programmatic_value=CountOf('animdata')),
            {'description': 'Amount of keyframes'},
        )
        anim_delay = (
            IntegerBlock(length=2),
            {
                'description': 'Delay between keyframes (animation speed): sim ticks (64 per second, 0 at the race '
                "start) per keyframe, 6 when 0 or above 400 (nfs3.exe Anim_Keyframe 0x40f4b0, from the extra objects' "
                'drawing 0x41ca40 at g_sim_tick 0x7d3684, looping)'
            },
        )
        animdata = (
            ArrayBlock(child=AnimData(), length='num_animdata'),
            {
                'description': 'Animation keyframes, played in a loop: key k = (t / per) % (n - 1) blended with key '
                'k + 1 by (t % per) / per (0x4b70f0), from key 0 to key n - 1, then key 0 again. Object vertices are '
                'relative to the position and orientation of the current keyframe'
            },
        )


class ExtraObjectBlock(DeclarativeCompoundBlock):
    block_description = (
        'Extra object (XOBJ): a standalone mesh placed on the track, e.g. a billboard, a building or an animated object'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        cross_type = (IntegerBlock(length=4), {'description': 'Object type: 4 - static object, 3 - animated object'})
        cross_no = (
            IntegerBlock(length=4),
            {
                'description': 'Static objects: the index of their xobj reference in the block whose chunk holds '
                'them (block 0 for the last chunk), whose global number is the object state the drawing reads '
                '(nfs3.exe 0x41ca40: standing, knocked away along a CAN path, lying)',
            },
        )
        facing = (
            IntegerBlock(length=4, is_signed=True),
            {
                'description': "The object's facing in 1/256 turns, -128..127 (the game reads the low byte as a "
                'signed one; its vertices are stored turned; multiples of 1/8 turn for most cones and signs). Read '
                'only by the drawing of a knocked object (0x41ca40 -> 0x41d510 / 0x41d5a0): its turn goes from the '
                "car's heading to this facing while the CAN path plays, then it lies turned by RotY(-facing) "
                'RotX(1/4) RotY(heading)',
            },
        )
        data = (
            DelegateBlock(
                possible_blocks=[ExtraObjectDataCrossType4(), ExtraObjectDataCrossType3()],
                choice_index=lambda ctx, **_: 0 if ctx.data('cross_type') == 4 else 1,
            ),
            {'description': 'Type-specific data (position or animation), block class picked according to `cross_type`'},
        )
        num_vertices = (
            IntegerBlock(length=4, programmatic_value=CountOf('vertices')),
            {'description': 'Amount of vertices'},
        )
        vertices = (
            ArrayBlock(child=Point3D(child=DecimalBlock(length=4)), length='num_vertices'),
            {
                'description': 'Vertices, relative to the object position (reference point for static objects, '
                'current keyframe for animated ones)'
            },
        )
        vertex_shading = (
            ArrayBlock(child=IntegerBlock(length=4), length='num_vertices'),
            {
                'description': 'Per-vertex shading colour 0xAARRGGBB (alpha 0xFF in every NFS3 track), one item per '
                "vertex, drawn and tinted as the block `vertex_shading`; the export's vertex colours of the object's "
                'model'
            },
        )
        polygons = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=FrdPolygonRecord()),
            {
                'description': 'Polygons of the object. Vertex indexes point to `vertices` of this object. nfs3.exe '
                '(0x41b640) draws them with their vertices in the order 1, 0, 3, 2, see FrdPolygonRecord `vertices`'
            },
        )


class TextureBlock(DeclarativeCompoundBlock):
    block_description = (
        'Texture reference. Polygons refer to items of this table by `tex_id`, the item '
        'defines the actual texture in the QFS archive and UV coordinates of the polygon '
        'corners'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        width = (IntegerBlock(length=2, is_signed=False), {'description': 'Texture width'})
        height = (IntegerBlock(length=2, is_signed=False), {'description': 'Texture height'})
        unk0 = (
            IntegerBlock(length=4),
            {
                'description': "Overwritten by nfs3.exe at load with the handle of the item's texture "
                '(BWorld_LoadTextureBlocks 0x419ab0): leftovers in the files',
                'is_unknown': True,
            },
        )
        corners = (
            ArrayBlock(child=DecimalBlock(length=4), length=8),
            {
                'description': 'UV coordinates of the 4 polygon corners (u0, v0, u1, v1, u2, v2, u3, v3), '
                "in the order nfs3.exe draws the polygon's vertices (the quad drawing 0x433bb0, 0x4332b0 gives the "
                "k-th drawn vertex corner k): a track block polygon's vertices 0, 1, 2, 3 (terrain, lanes, POLYOBJ: "
                "0x41b300), an extra object polygon's 1, 0, 3, 2 (XOBJ: 0x41b640). Hometown's trees are quads around "
                'the trunk, each a half tree picture as it is or mirrored, drawn with u = 1 at the trunk by both orders'
            },
        )
        flags = (
            IntegerBlock(length=1),
            {
                'description': 'Bits, as nfs3.exe draws the polygons of the item (0x41b300, 0x41b640, the flush '
                '0x4c7790): 0x02 additive (blended source alpha, one, the corners drawn 0x7f7f7f7f: half the texel, '
                "sorted back to front with the scene's translucent polygons; the `<additive>` images of the QFS), "
                '0x04 drawn back to front after the opaque polygons (polygons with a corner of vertex alpha below 255 '
                'too). Every polygon is blended (source alpha, inverse source alpha) and alpha tested (greater than 0)',
            },
        )
        draw_group = (
            IntegerBlock(length=1),
            {
                'description': "The group nfs3.exe draws the item's opaque polygons in (0x4c7790; the groups in "
                'order, 0 first): 0xFF in most items',
            },
        )
        unk1 = (IntegerBlock(length=2), {'is_unknown': True})
        is_lane = (
            EnumByteBlock(
                enum_names=[
                    (0, 'default'),
                    (1, 'lane'),
                ]
            ),
            {
                'description': "`lane`: the item's texture is the image `lin<texture_id>` of the game's "
                '`GameData/Render/Pc/SFX.FSH` (BWorld_LoadTextureBlocks 0x419ab0, Sfx_LoadTextures 0x4d5370), not '
                "one of the track's QFS: the lane markings",
            },
        )
        texture_id = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Index of the texture in the track QFS archive (<track>0.QFS); of a `lane` item the n '
                'of `lin<n>` in `SFX.FSH`'
            },
        )


def _nfs3_track_sound_banks(id: str, patterns: List[str]) -> List[str]:
    """The files `patterns` (`{nn}`: the number of the track `TR<nn>.FRD`, 2 hex digits as nfs3.exe 0x413bc0 names the
    banks) of `Audio/SFX` in a folder above the track's (`GameData/Tracks/TRK<nnn>/` -> `GameData/Audio/SFX/`)"""
    import os
    import re

    from library.utils.file_utils import find_files_case_insensitive
    from library.utils.id import id_to_path

    path = id_to_path(id)
    match = re.match(r'tr(\d+)\.frd$', os.path.basename(path), re.IGNORECASE)
    if not match:
        return []
    number = f'{int(match.group(1)):02X}'
    folder = os.path.dirname(path)
    for _ in range(4):
        folder = os.path.dirname(folder)
        found = find_files_case_insensitive(
            [os.path.join(folder, 'Audio', 'SFX', p.format(nn=number)) for p in patterns]
        )
        if found:
            return found
    return []


NFS3_TRACK_SOUNDS = LinkedFile(
    'nfs3_track_sounds',
    'Sound bank',
    "`GameData/Audio/SFX/TR3D<nn>.BNK`: the sounds of the track's sound sources (`FrdSoundSource.sound`), which the "
    "GUI's area panel lists and plays. The game takes `TRAM<nn>.BNK` without 3D sound, the banks with the suffix `N`, "
    '`W`, `NW` at night, in the rain, both',
    lambda id: _nfs3_track_sound_banks(id, ['TR3D{nn}.BNK', 'TRAMB{nn}.BNK', 'TRAM{nn}.BNK']),
    offer=lambda id: _nfs3_track_sound_banks(id, ['TR3D{nn}*.BNK', 'TRAM{nn}*.BNK', 'TRAMB{nn}*.BNK']),
    formats=('EaSoundBank',),
)


class FrdMap(DeclarativeCompoundBlock, FrdSpatialEditable):
    block_description = (
        'Main track file. The track is split into blocks (segments). Each block has its '
        'own vertex table ([FrdBlock](#frdblock)) and polygons at 3 levels of detail '
        '([FrdPolyBlock](#frdpolyblock)). Standalone objects (billboards, animated '
        'objects) are stored as extra objects. Polygon textures are referenced through '
        'the `texture_blocks` table, which points to images in <track>0.QFS'
    )
    serializer = 'FrdMapSerializer'
    # the GUI's track editor reads them (not the export)
    linked_files = [NFS3_TRACK_SOUNDS]

    @property
    def schema(self) -> Dict:
        return {
            **super().schema,
            'spatial_edit': FRD_SPATIAL_EDIT_KINDS,
            # the light source types (`FrdLightSource.type`) for the GUI's area panel
            'light_types': [
                {
                    'name': name,
                    'color': f'#{color & 0xFFFFFF:06x}',
                    'alpha': round((color >> 24) / 255, 4),
                    'size': size,
                    'blink_seconds': (1 << blink[0]) / 64 if blink else None,
                }
                for name, color, size, blink in NFS3_TRACK_LIGHT_TYPES
            ],
        }

    class Fields(DeclarativeCompoundBlock.Fields):
        unk = (BytesBlock(length=28), {'description': 'Unknown header', 'is_unknown': True})
        num_blocks = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=lambda ctx: len(ctx.data('blocks')) - 1),
            {'description': 'Number of blocks. Block arrays below have `num_blocks + 1` items'},
        )
        blocks = (
            ArrayBlock(child=FrdBlock(), length=lambda ctx: ctx.data('num_blocks') + 1),
            {'description': 'Track blocks: vertices, road data and object references of each track segment'},
        )
        polygon_blocks = (
            ArrayBlock(child=FrdPolyBlock(), length=lambda ctx: ctx.data('num_blocks') + 1),
            {'description': 'Polygons of the track blocks, same index as in `blocks`'},
        )
        extraobject_blocks = (
            ArrayBlock(
                child=LengthPrefixedArrayBlock(child=ExtraObjectBlock(), length_block=IntegerBlock(length=4)),
                length=lambda ctx: 4 * (ctx.data('num_blocks') + 1) + 1,
            ),
            {
                'description': 'Chunks of extra objects (XOBJ): 4 chunks per track block (matching '
                'the 4 `polyobj` chunks of the block), followed by one global chunk with '
                'objects not attached to any block. Each chunk is prefixed with the '
                'amount of objects in it'
            },
        )
        texture_blocks = (
            LengthPrefixedArrayBlock(child=TextureBlock(), length_block=IntegerBlock(length=4)),
            {
                'description': 'Texture references table, used by all polygons of the track. Texture '
                'images are in <track>0.QFS'
            },
        )


class Nfs3SimHeights(DeclarativeCompoundBlock):
    block_description = (
        'Ceiling heights of the track slices (GameData/Tracks/TRK<nnn>/SIMHTS.DAT, loaded '
        'by nfs3.exe 0x41e2f0): one float per COL collision_data record ([Nfs3CollisionExtraDataRecord]'
        '(#nfs3collisionextradatarecord)), the file is 4 bytes per slice in every NFS3 track'
    )
    serializer = 'JsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        heights = (
            ArrayBlock(
                child=DecimalBlock(length=4),
                byte_length=(REMAINING, 'file size'),
            ),
            {
                'description': 'Ceiling height of each slice in meters, used where the slice is covered (wall '
                'type 2 in its collision_data record; newton, nfs3.exe 0x4a21a0). 4.25..33.75 in the NFS3 tracks'
            },
        )


def _speeds_num_slices(size: int) -> int:
    """Slices of a SPEEDSF.BIN / SPEEDSR.BIN of `size` bytes: size = n // 2 + 1 + n (3k + 1 bytes for n = 2k slices,
    3k + 2 for n = 2k + 1)"""
    return (2 * size - 1) // 3


def is_nfs3_speeds_file_size(size: int) -> bool:
    n = _speeds_num_slices(size)
    return n > 0 and n // 2 + 1 + n == size


class Nfs3SpeedsFile(DeclarativeCompoundBlock, Nfs3SpeedsSpatialEditable):
    block_description = (
        'AI speeds and lanes of the track slices (GameData/Tracks/TRK<nnn>/SPEEDSF.BIN '
        'forward, SPEEDSR.BIN reversed track), loaded whole by nfs3.exe 0x40e000: two arrays over the n track '
        'slices (COL collision_data records, [Nfs3CollisionExtraDataRecord](#nfs3collisionextradatarecord)), the '
        'file is n / 2 + 1 + n bytes (integer division) in every NFS3 track; n is not in the file, it is '
        '(2 x file size - 1) / 3. Without the file the game uses 64 m/s and lane 7 for every slice (flag '
        '0x56f22c). The game finds the lanes at (n + 1) / 2, not at n / 2 + 1 where the file has them: the same '
        'place for an odd n, one byte earlier for an even n (TRK005, TRK006, TRK008), see `lanes`'
    )
    serializer = 'JsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        speeds = (
            ArrayBlock(
                child=IntegerBlock(length=1, is_signed=False),
                length=(
                    lambda ctx: _speeds_num_slices(ctx.read_bytes_remaining) // 2 + 1,
                    'n / 2 + 1, n = (2 x file size - 1) / 3',
                ),
            ),
            {
                'description': 'AI target speed in m/s, one byte per two slices: slice s reads byte s / 2 (nfs3.exe '
                '0x40e080, as a float). An even n has one byte more than the slices read, 0 in the NFS3 tracks, which '
                'the game reads as the lane of slice 0. 17..88 in the NFS3 tracks'
            },
        )
        lanes = (
            ArrayBlock(
                child=SubByteCompoundBlock(
                    length=1,
                    schema=[
                        (4, 'lane', 'number', [], 'AI lane of the slice (nfs3.exe 0x40e0c0)'),
                        (4, 'unk', 'number', [], '0 in every NFS3 file; never read (0x40e0c0 shifts it out)'),
                    ],
                ),
                byte_length=(REMAINING, 'n'),
            ),
            {
                'description': 'A byte per slice: the high 4 bits are the recommended lane of the slice for the AI '
                '(nfs3.exe 0x40e0c0 returns byte >> 4, 7 without the file; 3..11 in the NFS3 tracks), the low 4 bits '
                'are 0 and never read. The game reads the lane of slice s at byte (n + 1) / 2 + s of the file: this '
                'array for an odd n; for an even n the byte before it, so slice 0 gets the last `speeds` byte (0), '
                "slice s this array's byte s - 1, and the last byte is never read"
            },
        )


class Nfs3CanKeyframe(DeclarativeCompoundBlock):
    block_description = 'A keyframe of a CAN animation path, 20 bytes'

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Position in meters (16.16)'},
        )
        orientation = (
            Quaternion(child=FixedPointBlock(length=2, fraction_bits=14, is_signed=True)),
            {
                'description': 'Orientation quaternion, signed 16-bit values read as `(v << 2) / 65536` '
                '(unit 1/16384); unit length in every keyframe of the NFS2, NFS2 SE, NFS3 and NFS4 files'
            },
        )


def _can_size(ctx):
    return 8 + 20 * len(ctx.data('keyframes'))


class Nfs3CanAnimation(DeclarativeCompoundBlock):
    block_description = (
        'Animation path (GameData/Tracks/TRK<nnn>/TR<nn><k>.CAN, TR<nn>00A.CAN). '
        'nfs3.exe plays them as the paths of knocked-away objects (TR<nn>00A.CAN as path 1, TR<nn>0<k>.CAN as '
        'path k + 1; the renderer 0x41ca40 -> 0x40f940 -> 0x40f4b0). NFS4 (Data/Tracks/<track>/Tr<nn>.can, any '
        'case) has the same files: nfs4.exe 0x41e760 loads `Tr00a.can` as path 0 and `Tr01.can` .. `Tr06.can` '
        'as paths 1..6 (`Tr00.can` is not loaded) and multiplies their positions by 1 / 1.3 (rounded to 16.16 '
        'again); a knocked object (`collision.type` 2 of [Nfs4RefExtraObject](#nfs4refextraobject)) plays path 2 '
        'below 25 m/s, else path 3 (0x437ed0). The `.CAN` files of NFS2 and NFS2 SE (GAMEDATA/TRACKS/DATA/PC) have '
        'the same layout: nfs2sen.exe 0x42f980 loads `Tr<nn>00.can` .. `Tr<nn>06.can` as paths 0..6 (stopping at '
        'the first missing file; `TR<nn>00A.CAN` is not loaded) into 32 animation slots played from a sim tick (64 '
        'Hz); a knocked-away track object plays path 2 below 25 m/s, else path 3 (0x435160), once, keyframe k to '
        'k + 1 for k = (ticks / ticks_per_frame) % (num_keyframes - 1), position and quaternion components lerped '
        "(not normalised, 0x42f700, 0x459cf0), its position relative to the object's place; the cameras play paths "
        '0, 1 and 6 (0x43b0f4). Paths 2 and 3 are the same bytes on every track'
    )
    serializer = 'JsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        size = (
            IntegerBlock(length=2, is_signed=False, programmatic_value=_can_size),
            {'description': 'File size in bytes, 8 + 20 * `num_keyframes` in every NFS2, NFS2 SE, NFS3 and NFS4 file'},
        )
        unk = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'The same in the same file of every NFS3 track (01: 0x0164, 02: 0x828e, 03: 0x8357, '
                '04, 05: 0x8320, 06: 0x0269, 00A: 0 but TR0200A 0x41), other values in the 00 files; the same values '
                'in the NFS4 files (00A: 0 or 0x41)',
                'is_unknown': True,
            },
        )
        num_keyframes = (
            IntegerBlock(length=2, is_signed=False, programmatic_value=CountOf('keyframes')),
            {'description': 'Number of keyframes'},
        )
        ticks_per_frame = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Game ticks per keyframe; the game uses 6 when it is 0 or above 400 (nfs3.exe; '
                'nfs2sen.exe 0x42f700: sim ticks, 64 per second). 6 in every file'
            },
        )
        keyframes = (
            ArrayBlock(child=Nfs3CanKeyframe(), length='num_keyframes'),
            {'description': 'Keyframes'},
        )
