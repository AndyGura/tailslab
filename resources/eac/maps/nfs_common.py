from library.context import ReadContext, WriteContext
from library.read_blocks import (
    DeclarativeCompoundBlock,
    UTF8Block,
    IntegerBlock,
    ArrayBlock,
    EnumByteBlock,
    EnumLookupDelegateBlock,
    BytesBlock,
    DecimalBlock,
    FixedPointBlock,
    SubByteCompoundBlock,
    CountOf,
    OwnSize,
    Padding,
)
from library.read_blocks.archives import pack_items_at_offsets, read_items_at_offsets
from library.read_blocks.misc.value_validators import Eq
from resources.eac.fields.misc import RGBBlock, Point3D, Quaternion
from resources.eac.maps.nfs2_spatial import Nfs2ColSpatialEditable
from resources.eac.maps.nfs3_spatial import Nfs3ColSpatialEditable


# Bits of the NFS2 COL textures_map `alignment` byte (record byte +3), most significant first, as nfs2sen.exe's
# BWorld_SetupTextureOrders (0x4356e0) reads them: a mirror (`mirror_u`, else `mirror_v`), then a turn (`rotate_90`,
# else `rotate_180`, else `rotate_270`) of the texture corners, Tex_OrientCorners (0x475164) ops 0 .. 4.
# The serializer computes the UVs from it (`nfs2_texture_uvs`, serializers/maps.py)
NFS2_TEXTURE_ALIGNMENT_BITS = [
    (0x80, 'unk_80', 'Unknown, not read by nfs2sen.exe (BWorld_SetupTextureOrders 0x4356e0)'),
    (
        0x40,
        'mirror_v',
        'Texture mirrored top to bottom (Tex_OrientCorners 0x475164 op 1: corner order [o3, o2, o1, o0]), unless '
        '`mirror_u` is set. Not set in the NFS2 and NFS2 SE tracks',
    ),
    (0x20, 'unk_20', 'Unknown, not read by nfs2sen.exe (BWorld_SetupTextureOrders 0x4356e0)'),
    (
        0x10,
        'mirror_u',
        'Texture mirrored left to right (Tex_OrientCorners 0x475164 op 0: corner order [o1, o0, o3, o2])',
    ),
    (
        0x08,
        'rotate_270',
        'Texture turned a quarter turn counterclockwise after the mirror (Tex_OrientCorners 0x475164 op 4), unless '
        '`rotate_90` or `rotate_180` is set',
    ),
    (
        0x04,
        'rotate_180',
        'Texture turned a half turn after the mirror (Tex_OrientCorners 0x475164 op 3: corner order [o2, o3, o0, '
        'o1]), unless `rotate_90` is set',
    ),
    (
        0x02,
        'rotate_90',
        'Texture turned a quarter turn clockwise after the mirror (Tex_OrientCorners 0x475164 op 2)',
    ),
    (0x01, 'unk_01', 'Unknown, set in most records, not read by nfs2sen.exe (BWorld_SetupTextureOrders 0x4356e0)'),
]


class TexturesMapExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        'Texture reference of the NFS2 / NFS2 SE COL file (10 bytes). Polygons of the track '
        '(TRK) and of the props refer to items of this table by index; the item names the image in the track '
        'QFS archive and its orientation on the polygon. nfs2sen.exe reads the table at 0x4358c0 '
        '(BWorld_ReadTextureMap: count u16 at extrablock +6, records from +8), makes the texture entries of '
        'every record and animation frame at 0x4356e0 (BWorld_SetupTextureOrders) and draws the polygons with '
        'them (BWorld_AddTrackPolys 0x436ba0: road blocks of every level of detail and the props)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        texture_number = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Index of the image in the track QFS file (<track>0.QFS): an index into the SHPI '
                'items, whose names repeat (NFS2 SE TR060.QFS has 16 images named `CLIF`, ignoring case). An '
                'animated texture is this image and the next `animation_frames` - 1 ones'
            },
        )
        flags = (
            SubByteCompoundBlock(
                length=1,
                schema=[
                    (1, 'unk_80', 'boolean', [], 'Unknown, not set in the NFS2 and NFS2 SE tracks'),
                    (
                        1,
                        'cull_mode_0',
                        'boolean',
                        [],
                        'Draw record field +0xa = 0 instead of 1 (meaning not verified), unless `double_sided` is set',
                    ),
                    (1, 'color_keyed', 'boolean', [], 'Drawn color keyed (polygon type 9 instead of 8)'),
                    (
                        1,
                        'double_sided',
                        'boolean',
                        [],
                        'Drawn without back face culling (draw record field +0xa = 2)',
                    ),
                    (1, 'unk_08', 'boolean', [], 'Unknown, not set in the NFS2 and NFS2 SE tracks'),
                    (
                        1,
                        'animated',
                        'boolean',
                        [],
                        'Animated: frame (simulation tick / `animation_delay`) % `animation_frames`',
                    ),
                    (1, 'unk_02', 'boolean', [], 'Unknown, not set in the NFS2 and NFS2 SE tracks'),
                    (1, 'unk_01', 'boolean', [], 'Unknown, not set in the NFS2 and NFS2 SE tracks'),
                ],
            ),
            {
                'description': 'Drawing flags, as nfs2sen.exe reads them (BWorld_AddTrackPolys 0x436ba0): 0x04 '
                '`animated`, 0x10 `double_sided` (draw record +0xa = 2: no back face culling), else 0x40 '
                '`cull_mode_0` (+0xa = 0), otherwise +0xa = 1; 0x20 `color_keyed` (polygon type 9 instead of 8)'
            },
        )
        alignment = (
            SubByteCompoundBlock(
                length=1,
                schema=[(1, name, 'boolean', [], description) for _, name, description in NFS2_TEXTURE_ALIGNMENT_BITS],
            ),
            {
                'description': 'Orientation of the texture on the polygon (the game has no UVs), as nfs2sen.exe '
                'reads it (BWorld_SetupTextureOrders 0x4356e0): without any bit of 0x5e the texture corners k0 (0, 0), '
                'k1 (1, 0), k2 (1, 1), k3 (0, 1) (image space, v down) go to the polygon slots in order o = [0, 1, 2, '
                '3], else the order is first mirrored (0x10 `mirror_u`, else 0x40 `mirror_v`), then turned (0x02 '
                '`rotate_90`, else 0x04 `rotate_180`, else 0x08 `rotate_270`) by Tex_OrientCorners (0x475164). Slot '
                'o[k] gets corner k (renderer 0x472290, 0x471540, 0x471710); slots 0..3 are the polygon vertices [v1, '
                'v0, v3, v2] (BWorld_AddTrackPolys 0x436ba0), so polygon vertex j gets corner k where o[k] = j ^ 1. '
                'Bits 0x01, 0x20, 0x80 are not read there',
            },
        )
        luminosity = (RGBBlock(), {'description': 'Luminosity color'})
        animation_frames = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Frame count of an animated texture (`flags.animated`): the images `texture_number` '
                '.. `texture_number` + this - 1. nfs2sen.exe makes the texture entries of at least one frame '
                '(BWorld_SetupTextureOrders 0x4356e0). 0 when not animated, 2..12 in the NFS2 and NFS2 SE tracks'
            },
        )
        animation_delay = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Duration of a frame of an animated texture in simulation ticks (NFS2 simulates 64 '
                'ticks per second): frame = (tick / this) % `animation_frames` (BWorld_AddTrackPolys 0x436ba0). 0 '
                'when not animated, 1..20 in the NFS2 and NFS2 SE tracks'
            },
        )
        unk = (IntegerBlock(length=1, is_signed=False), {'description': 'Always 0', 'is_unknown': True})


class PolygonMapExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        'A record of the polygon_map extrablock (NFS2, NFS2 SE TRK blocks): road vector and '
        "surface of a polygon of the block's `high_polygons`, one record per polygon (in every block of the NFS2 "
        'and NFS2 SE tracks)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        vectors_idx = (
            IntegerBlock(length=1, is_signed=False),
            {'description': 'An index of entry in road_vectors extrablock'},
        )
        surface = (
            SubByteCompoundBlock(
                length=1,
                schema=[
                    (1, 'barriers', 'boolean', [], 'The car checks barriers while on this polygon'),
                    (1, 'objects', 'boolean', [], 'Track objects are checked while a car is on this polygon'),
                    (
                        6,
                        'type',
                        'number',
                        [],
                        'Surface type (0..15 in the NFS2 and NFS2 SE tracks), indexes the grip / surface tables of '
                        'the physics. 0 = barrier / wall',
                    ),
                ],
            ),
            {
                'description': 'Road surface byte, as NFS2 SE uses it: low 6 bits `type` the surface type, which '
                "indexes the physics' grip / surface tables; bit 0x80 `barriers`: a car standing on the polygon checks "
                'barriers (nfs2sen.exe 0x44e8e0), bit 0x40 `objects`: track objects are checked. Value 0x0e is not '
                'road: the road polygon search (0x4384c0) skips it. A polygon whose `type` is 0 is a barrier / wall '
                'for the barrier check',
            },
        )


class MedianExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        'A record of the median_polygons extrablock (NFS2, NFS2 SE TRK blocks): the road '
        "polygons of a slice, one record per slice of the block (record index = slice - the block's "
        '`first_slice`). NFS2 SE searches the run of `high_polygons` for the polygon under a car (nfs2sen.exe '
        '0x4384c0)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        first_polygon = (
            IntegerBlock(length=2, is_signed=False),
            {'description': "Index of the slice's first polygon in the block's `high_polygons`"},
        )
        num_polygons = (
            IntegerBlock(length=1, is_signed=False),
            {'description': "Number of the slice's polygons in `high_polygons`, from `first_polygon` on"},
        )
        unk = (
            IntegerBlock(length=1, is_signed=False),
            {'description': '2..6 in the NFS2 and NFS2 SE tracks', 'is_unknown': True},
        )
        alt_slice_1 = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'A slice of an alternative route (track fork), -1 when none. When no polygon is found '
                'under a car, NFS2 SE retries the search from the nearer of `alt_slice_1` and `alt_slice_2` '
                '(nfs2sen.exe 0x438d80)'
            },
        )
        alt_slice_2 = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'A slice of another alternative route, -1 when none, used like `alt_slice_1`'},
        )


class AnimatedPropPositionFrame(DeclarativeCompoundBlock):
    block_description = 'A single keyframe of animated prop movement'

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Object position in 3D space'},
        )
        orientation = (
            Quaternion(child=FixedPointBlock(length=2, fraction_bits=14, is_signed=True)),
            {
                'description': "Object orientation at this keyframe. Prop vertices are rotated by it (v' = q v "
                'q^-1), then moved to `position`'
            },
        )


class AnimatedPropPosition(DeclarativeCompoundBlock):
    block_description = 'Animation of prop position: a sequence of keyframes'

    class Fields(DeclarativeCompoundBlock.Fields):
        num_frames = (
            IntegerBlock(length=2, is_signed=False, programmatic_value=CountOf('frames')),
            {'description': 'An amount of frames'},
        )
        anim_delay = (
            IntegerBlock(length=2),
            {
                'description': 'Delay between frames (animation speed): sim ticks (64 per second) per keyframe, 6 '
                'when 0 or above 400 (nfs2sen.exe Anim_Play 0x42f700, which the prop drawing 0x435d10 calls with the '
                'record itself as a CAN script, looped at the sim tick; nfs3.exe 0x40f4b0 alike). The sim tick is 0 '
                'at the race start (0x45f400) and a restart: the animations run from the race start, none waits for a '
                "trigger (the ships and planes of the tracks too: where they are depends on the race's time)",
            },
        )
        frames = (
            ArrayBlock(length='num_frames', child=AnimatedPropPositionFrame()),
            {
                'description': 'Animation frames, played in a loop. NFS2 SE plays keyframe k to k + 1 for k = (sim '
                'tick / `anim_delay`) % (`num_frames` - 1), position and quaternion components lerped (not '
                'normalised): the last keyframe ends the last interval, then the animation jumps to the first'
            },
        )


class SpecialPropPosition(DeclarativeCompoundBlock):
    block_description = (
        'Positioning of a special prop: a static prop which is also a track object the car '
        'collides with (NFS2, NFS2 SE TRK blocks). NFS2 SE (nfs2sen.exe 0x435d10) draws its model unrotated at '
        '`position` while the object stands; knocked away, the model flies along the CAN script the knock started '
        '(TR<nn>02.CAN / TR<nn>03.CAN, see Nfs3CanAnimation: drawn at `position` + the script position with the '
        "matrix RotY(-(H (1 - P) + S P)) Q RotY(H), H the heading of the car's velocity, S the model's rest angle "
        'atan2(x1 - x0, z1 - z0) - 90 degrees of its first two vertices, P the keyframe / (num_keyframes - 1), Q '
        'the script quaternion), then lies at `position` with RotY(-S) RotX(90 degrees) RotY(H) (row vectors)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Object position in 3D space'},
        )
        special_idx = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Index of a record in the track_objects extrablock (type 11) of the same TRK block: '
                'the object the car collides with, at the same position (nfs2sen.exe 0x435d10 reads only the low '
                'byte). In the NFS2 and NFS2 SE tracks every track_objects record is referenced by exactly one '
                "special_prop of the block's props_7, and no other prop list has special_props"
            },
        )


class PropExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        '3D model placement (prop). Same 3D model can be used few times on the track. '
        'Records of props_7 (in TRK blocks and COL file) and props_18 (in TRK blocks) extrablocks have this '
        'structure; the 3D model itself is in the prop_descriptions extrablock of the same block/file'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        block_size = (
            IntegerBlock(length=2, is_signed=False, programmatic_value=OwnSize()),
            {'description': 'Block size in bytes'},
        )
        type = (
            EnumByteBlock(
                enum_names=[
                    (1, 'static_prop'),
                    (3, 'animated_prop'),
                    (4, 'special_prop'),
                ]
            ),
            {'description': 'Object type. special_prop is a static prop with a reference to a track_objects record'},
        )
        prop_descr_idx = (
            IntegerBlock(length=1, is_signed=False),
            {'description': 'An index of 3D model in "prop_descriptions" extrablock'},
        )
        position = (
            EnumLookupDelegateBlock(
                enum_field='type',
                blocks=[
                    Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
                    AnimatedPropPosition(),
                    SpecialPropPosition(),
                    BytesBlock(length=lambda ctx: ctx.data('block_size') - 4),
                ],
            ),
            {
                'description': 'Object positioning in 3D space: a single point for static_prop, a sequence of '
                'keyframes for animated_prop. Block class picked according to `type`'
            },
        )


class ColPolygon(DeclarativeCompoundBlock):
    block_description = 'A single polygon of terrain or prop'

    class Fields(DeclarativeCompoundBlock.Fields):
        texture = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Texture number. It is not a number of texture in QFS file. Instead, it is an index '
                'of mapping entry in corresponding COL file, which contains real texture number'
            },
        )
        texture2 = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'Corner shades of a TRK / prop polygon: nfs2sen.exe copies it into the draw record '
                '(BWorld 0x448357), whose slot k (vertices v1, v0, v3, v2) takes the 3 bits at 4 + 3k, grey s x 0x18 + '
                '0x32 (R3dfx_PolyQuad 0x42b6b0); bits 0..3 are not read. Not read on an animated texture or a special '
                'prop (every corner 218). NFS2 (not SE) tracks have -1 (0xffff: every corner 218)'
            },
        )
        vertices = (
            ArrayBlock(child=IntegerBlock(length=1, is_signed=False), length=4),
            {
                'description': 'Polygon vertices (indexes from vertex table). NFS2 SE reads them at bytes +4..+7 of '
                'TRK road polygons (nfs2sen.exe 0x439130, 0x439200)'
            },
        )


class PropDescriptionExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        '3D model of a prop. Placed on the track by records of props_* extrablocks, which reference this model by index'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        block_size = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=OwnSize()),
            {'description': 'Block size in bytes'},
        )
        num_vertices = (
            IntegerBlock(length=2, is_signed=False, programmatic_value=CountOf('vertices')),
            {'description': 'Amount of vertices'},
        )
        num_polygons = (
            IntegerBlock(length=2, is_signed=False, programmatic_value=CountOf('polygons')),
            {'description': 'Amount of polygons'},
        )
        vertices = (
            ArrayBlock(
                child=Point3D(child=FixedPointBlock(length=2, fraction_bits=8, is_signed=True)), length='num_vertices'
            ),
            {'description': 'Vertices, relative to the prop position'},
        )
        polygons = (
            ArrayBlock(child=ColPolygon(), length='num_polygons'),
            {
                'description': 'Polygons. Textures are referenced through the textures_map of the COL file, '
                'the same way as for terrain polygons'
            },
        )
        padding = (
            BytesBlock(length=lambda ctx: ctx.data('block_size') - ctx.local_buffer_pos),
            {'description': 'Unused space'},
        )


class RoadLineExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        'A record of the road_lines extrablock (type 9, NFS2, NFS2 SE TRK blocks): a point '
        'of the road lines (lane and edge lines) nfs2sen.exe paints over the road of the nearest blocks '
        '(BWorld_AddExtrablock9Strips 0x436d70, called by the block drawing 0x4361a0 at the highest level of '
        "detail only). Record k and record k + 1 make the strip quad k, unless record k's `line_type` is 0xff: "
        "from the slices' vectors (COL collision_data, units 1/128) the game places P0 = vertex A - forward A / "
        '2, P1 = vertex A + right A - forward A / 2, P2 = vertex B + forward A / 2, P3 = vertex B + right B + '
        'forward A / 2 (vertex units 1/256: the forward bytes are halved, the right bytes taken as they are), '
        'and the line drawing (0x44a510) cuts the quad into the shapes of the line type. The converter exports '
        'them with the track (`nfs2_road_lines`, serializers/maps.py)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        vertex_idx = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': "Index of a vertex of the block's `vertices` (0 .. nv8 + nv1 - 1; one below nv8 is "
                'relative to the next block, as for the polygons)'
            },
        )
        slice = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': "Slice of the point, relative to the block's `first_slice` (0 to 7): its forward and "
                'right vectors place the strip'
            },
        )
        line_type = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Line of the strip quad from this record to the next one, 0xff for none (ends a '
                'strip). nfs2sen.exe 0x44a510 draws types 0..4 yellow (lin2, lin4, lin6 of RENDER/PC/DTEXTURE.FSH) '
                'and 5..9 white (lin3, lin5, lin7) with the shape of type % 5: 0 a line in the middle 6/16 of the '
                'strip, 1 its second half only (dashes), 2 two lines on the outer 5/16 of each side, 3 the right '
                "line whole and the left one's second half, 4 the left whole and the right one's second half (handlers "
                "0x44bb00, 0x44b6e0, 0x44b250, 0x44a760, 0x44ace0; right = the side of the slice's right vector). "
                'All ten in the NFS2 and NFS2 SE tracks (TR04, TR06, TR07, TR08 have no road lines). Far from the '
                'camera a single quad of the whole strip (lin0 / lin1)'
            },
        )
        polygon_idx = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': "Index of a polygon of the block's `high_polygons`: nfs2sen.exe copies its `texture2` "
                'into the strip record (+4, 0x436d70), which the line drawing (0x44a510 and its handlers) does not '
                'read. Some records of the NFS2 SE tracks point past the set'
            },
        )


class TrackObjectExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        'A record of the track_objects extrablock (type 11, NFS2, NFS2 SE TRK blocks): a '
        'track object the car collides with, placed by a special_prop of the block (`special_idx` = record '
        'index). NFS2 SE reads the records (nfs2sen.exe 0x4383f0), collides cars with them (0x441ec0), knocks '
        'them over (0x435160) and resets their state table of 256 objects (0x435310)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {
                'description': 'Global position of the object in meters, the same as the position of the '
                'special_prop referencing it'
            },
        )
        radius = (
            FixedPointBlock(length=2, fraction_bits=8, is_signed=False),
            {
                'description': 'Collision radius in meters (NFS2 SE reads it as a signed 16-bit value `<< 8`, '
                '16.16). A car hits the object when it is closer than its bounding radius + `radius`, and only if '
                "2 * `radius` is more than the car's height above the ground. 0.035..14.09 m in the NFS2 and NFS2 "
                'SE tracks; for most knockable objects (947 of 980) the horizontal extent of the prop model'
            },
        )
        object_idx = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': "Object number, the index in the game's object state table (standing / knocked "
                'away, 256 entries). In the NFS2 and NFS2 SE tracks the objects of a track are numbered 0..n-1 in '
                'block order'
            },
        )
        height = (
            FixedPointBlock(length=1, fraction_bits=1, is_signed=False),
            {
                'description': 'The top of the prop model (its highest vertex) in meters, unit 0.5 m rounded down, '
                'in every record of the NFS2 and NFS2 SE tracks (0.5..26 m). Its use in the game is unknown',
                'is_unknown': True,
            },
        )
        unk0 = (IntegerBlock(length=1, is_signed=False), {'description': 'Always 0', 'is_unknown': True})
        unk1 = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': "0..16. Mostly the index of the referencing special_prop in the block's props_7 "
                '(all but 21 of the 1504 records of the NFS2 and NFS2 SE tracks, the others in TR06)',
                'is_unknown': True,
            },
        )
        type = (
            EnumByteBlock(enum_names=[(1, 'solid'), (2, 'knockable')]),
            {
                'description': 'Object behaviour (NFS2 SE: nfs2sen.exe 0x441ec0, 0x435160): knockable (2) is knocked '
                'away when hit at abs(vx) + abs(vz) >= 11 m/s and stops being solid then; every other value is solid. '
                'The NFS2 and NFS2 SE tracks have 1 and 2 only'
            },
        )


class RoadVectorsExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        'Orientation of the road surface: normal + forward vectors pair. Referenced by index from polygon_map records'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        normal = (
            Point3D(child=FixedPointBlock(length=2, fraction_bits=15, is_signed=True)),
            {'description': 'A normal vector of the road surface'},
        )
        forward = (
            Point3D(child=FixedPointBlock(length=2, fraction_bits=15, is_signed=True)),
            {'description': 'A forward vector of the road (direction of the track)'},
        )


class CollisionExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        'A point of the track collision spline (road centre line) with road orientation '
        'vectors and distances to the road borders, 8 points per track block. These are the track slices the '
        'car physics walks: NFS2 SE keeps the array at `DAT_004dec18` (count `DAT_004dec10`, 0x24 bytes per '
        'record) and finds the slice of a car as the one with the nearest centre by xz distance (nfs2sen.exe '
        '0x439470)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'A global position of track collision spline point (slice centre). The unit is meter'},
        )
        normal = (
            Point3D(child=FixedPointBlock(length=1, fraction_bits=7, is_signed=True)),
            {'description': 'A normal vector of road surface. NFS2 SE reads each signed byte as `value << 9` (16.16)'},
        )
        forward = (
            Point3D(child=FixedPointBlock(length=1, fraction_bits=7, is_signed=True)),
            {'description': 'A forward vector, read like `normal`'},
        )
        right = (
            Point3D(child=FixedPointBlock(length=1, fraction_bits=7, is_signed=True)),
            {'description': 'A right vector, read like `normal`'},
        )
        unk0 = (IntegerBlock(length=1), {'is_unknown': True})
        block_idx = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Index of the TRK block (chunk) this point belongs to (NFS2 SE: nfs2sen.exe 0x438f90, '
                '0x4395c0)'
            },
        )
        open_lanes = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Open lanes of the slice, one bit per lane: lane l (0..13, the numbering of `lanes`: '
                '0..6 left of the slice line, 6 the nearest, 7..13 right of it, 7 the nearest) is bit `1 << (14 - l)` '
                '(AI_LaneBit 0x42c000; bits 15 and 0 stand for the lanes -1 and 14 just outside). A clear bit closes '
                'the lane for the AI racers (AI_LanesOpen 0x428050: lane rules 8, closed, and 6, closing ahead), '
                'e.g. the lanes on the central divider of TR02 and TR05',
            },
        )
        left_border = (
            FixedPointBlock(length=2, is_signed=False, fraction_bits=8),
            {
                'description': 'Distance to left track border in meters (NFS2 SE reads it as `value * 0x100`, '
                '16.16). The NFS2 SE physics takes the larger of the two borders (nfs2sen.exe 0x441720)'
            },
        )
        right_border = (
            FixedPointBlock(length=2, is_signed=False, fraction_bits=8),
            {'description': 'Distance to right track border in meters, read like `left_border`'},
        )
        flags = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Two 4-bit wall types (NFS2, NFS2 SE: 0x11, 0x44, 0x22 most often, 0..7 in the files): '
                'high nibble the left road edge, low nibble the right one. NFS2 SE (nfs2sen.exe Physics_SliceWalls '
                '0x458650): 0 = no wall on that side, otherwise the car hits a wall at `left_border` / `right_border` '
                '(0.25 m inside) and the nibble becomes its crash type (event 0x40000 | type), which picks the sounds '
                'in the crash handler (0x43fde0) from two tables of 8: the scrape of a fast hit (0x4c56c8: 0, 4, 4, '
                '6, 4, 8, 0, 6 for types 0..7, sound 4 with crash event 0xc) and the crash of a hard one (0x4c56e8: '
                '4, 4, 4, 10, 4, 11, 10, 10). So 1, 2 and 4 are the same wall (sound set A), 3 and 7 sound alike '
                '(set B), 5 has its own (set C, TR04 only). 6 = a car more than 3 m above the ground gets a tumble '
                'kick instead; 7 = a fast car is thrown up (tracks 6 and 7 only, switched off in the shipped game). '
                'When either nibble is 2 the vertical dynamics (newton, 0x44e170) treat the slice as having a '
                'ceiling: a car more than 10 m above the ground hits it. 8..15 would read past the tables',
            },
        )
        lanes = (
            SubByteCompoundBlock(
                length=1,
                schema=[
                    (
                        4,
                        'left_count',
                        'number',
                        [],
                        'Number of lanes left of the slice line (nfs2sen.exe reads `(byte >> 4) & 0xf`), each '
                        '`left_lane_width` wide',
                    ),
                    (
                        4,
                        'right_count',
                        'number',
                        [],
                        'Number of lanes right of the slice line (`byte & 0xf`), each `right_lane_width` wide',
                    ),
                ],
            ),
            {
                'description': 'The lanes of the slice: high nibble `left_count` lanes left of the slice line, low '
                'nibble `right_count` right of it. NFS2 SE numbers them 7 - left_count .. 6 (left, 6 the nearest '
                'to the line) and 7 .. 6 + right_count (right): the AI lane choice and target (AI_LaneTarget '
                '0x4284e0), the AI speed (AI_RacerSpeed 0x427010), the traffic (AI_TrafficSpawn 0x42ae80: right '
                'lane n (0 the nearest) at `right_lane_width` x (n + 1) - `right_lane_width` / 2 from the line, '
                'left lane n at -`left_lane_width` x (n + 1) + `left_lane_width` / 2), the start grid (0x43ea40: '
                'on tracks with the grid side flag around (right_count / 2) right lane widths right of the line). The side a '
                "race drives on and the grid side flag come from the executable's track records (nfs2sen.exe "
                '0x42f350, field 3: 1 the right lanes, -1 the left ones (TR02); the grid side flag set on TR00, '
                'TR06 and TR08: no left lanes, no oncoming traffic); tracks from 9 on have no record: the grid '
                'side flag is set when slice 1 has no left lanes (TrackRecord_GridSide 0x42c4b0)',
            },
        )
        left_lane_width = (
            FixedPointBlock(length=1, is_signed=False, fraction_bits=1),
            {
                'description': 'Width of the lanes left of the slice line in meters, unit 0.5 m: NFS2 SE reads it as '
                '`value << 15` (16.16; AI lanes, traffic, start grid)',
            },
        )
        right_lane_width = (
            FixedPointBlock(length=1, is_signed=False, fraction_bits=1),
            {
                'description': 'Width of the lanes right of the slice line in meters, read like `left_lane_width`',
            },
        )
        unk3 = (IntegerBlock(length=2), {'is_unknown': True})


class Nfs3TexturesMapExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        'Texture reference of the NFS3 COL file (8 bytes; NFS2 and NFS2 SE have 10-byte '
        'records): polygons of the COL props refer to items of this table by index. nfs3.exe reads the '
        'textures_map extrablock at load (0x41dcc0) and sets byte 7 to 0x1f where it is 0 and byte 6 to 1 '
        'where it is 0'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        texture_number = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Index of the texture in the track QFS file (TR<nn>0.QFS): below its image count in '
                'every NFS3 COL'
            },
        )
        unk0 = (IntegerBlock(length=2, is_signed=False), {'description': 'Always 0', 'is_unknown': True})
        unk1 = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': '0 mostly, else 4, 16, 32, 48, 64, 80 or 96: the values of the NFS2 textures_map '
                '`flags` (not verified in nfs3.exe)',
                'is_unknown': True,
            },
        )
        alignment = (
            EnumByteBlock(
                enum_names=[
                    (1, 'rotate_180'),
                    (3, 'rotate_270'),
                    (5, 'normal'),
                    (9, 'rotate_90'),
                    (16, 'flip_v'),
                    (18, 'rotate_270_2'),
                    (20, 'flip_h'),
                    (24, 'rotate_90_2'),
                ]
            ),
            {
                'description': 'Orientation of the texture on the polygon, not verified in nfs3.exe. The values are '
                'those of the NFS2 textures_map `alignment` (a bit field in nfs2sen.exe, see the NFS2 '
                '`TexturesMapExtraDataRecord`), also 64, 66, 68, 72, 82 (0x40 with 0, 2, '
                '4, 8, 0x12). The converter keeps these names and gives the COL props the UVs (0,1), (1,1), (1,0), '
                '(0,0) for the 4 polygon vertices shifted by 1, 2 or 3 vertices for rotate_* or mirrored for '
                'flip_h / flip_v, the identity for other values: for 1, 3, 5, 9, 16, 20 the UVs nfs2sen.exe gives '
                'these values, for 18 and 24 not (no mirror)',
                'is_unknown': True,
            },
        )
        unk2 = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Mostly 0; nfs3.exe makes 0 a 1 at load (0x41dcc0). Possibly the animation frame '
                'count, like NFS2 textures_map `animation_frames` (not verified)',
                'is_unknown': True,
            },
        )
        unk3 = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Mostly 0; nfs3.exe makes 0 a 0x1f at load (0x41dcc0). Possibly the animation frame '
                'delay, like NFS2 textures_map `animation_delay` (not verified)',
                'is_unknown': True,
            },
        )


class Nfs3CollisionExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        'A track slice of NFS3 (the collision_data extrablock of the COL file, 0x24 '
        'bytes, another layout than the NFS2 one): a point of the road centre line with the road orientation '
        'vectors, the distances to the road borders, walls and lanes. One slice per FRD '
        'position record ([FrdPositionBlock](#frdpositionblock)) and per float of SIMHTS.DAT '
        '([Nfs3SimHeights](#nfs3simheights)). nfs3.exe loads the array at 0x41e370 and reads it in 0x420230, '
        '0x420bf0, 0x4a0140, 0x428d60, 0x4304b0, 0x4a2690'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Global position of the slice centre in meters (16.16)'},
        )
        open_lanes = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Open lanes of the slice, one bit per lane: lane l (0..13, the numbering of `lanes`: '
                '0..6 left of the slice centre, 6 the nearest, 7..13 right of it, 7 the nearest) is bit '
                '`1 << (14 - l)` (nfs3.exe 0x40e220 / 0x40e270: bit 15 - clamp(l + 1, 0, 15) of the u16 at +0xc). '
                "A clear bit closes the lane for the AI (0x40d1f0: a lane closed at the car's slice scores -1000, "
                'closed ahead -65) and for placing a car (0x428ad0). In the NFS3 tracks the set bits are a run '
                'covering the marked lanes (`lanes`) and lanes beside them (0x03c0 = lanes 5..8, TR00 starts with '
                '0x0ff8 = lanes 3..11); on a few slices of most tracks a marked lane is closed',
            },
        )
        walls = (
            SubByteCompoundBlock(
                length=1,
                schema=[
                    (4, 'left', 'number', [], 'Wall type of the left border (where right · (p - centre) <= 0)'),
                    (4, 'right', 'number', [], 'Wall type of the right border'),
                ],
            ),
            {
                'description': 'Two 4-bit wall types: high nibble `left` the left border (the side where `right` · '
                '(p - centre) <= 0), low nibble `right` the right one. Non-zero: a wall at that border '
                '(`left_border` / `right_border`), the nibble is its crash type (0x40000 OR the nibble; nfs3.exe '
                '0x4a0140, 0x4304b0). 2: the slice is covered on that side (tunnel): the ceiling height comes from '
                "SIMHTS.DAT and no weather falls (0x420bf0, which takes the other side's nibble when the car's side "
                'has 0)',
            },
        )
        unk1 = (
            IntegerBlock(length=1, is_signed=False),
            {'description': '0, or 3 in every record of TR04', 'is_unknown': True},
        )
        normal = (
            Point3D(child=FixedPointBlock(length=1, fraction_bits=7, is_signed=True)),
            {'description': 'Normal vector of the road surface, signed bytes, unit 1/128'},
        )
        lanes = (
            SubByteCompoundBlock(
                length=1,
                schema=[
                    (4, 'left', 'number', [], 'Lane count on the left side'),
                    (4, 'right', 'number', [], 'Lane count on the right side'),
                ],
            ),
            {'description': 'Lane counts: high nibble `left` the left side, low nibble `right` the right side'},
        )
        forward = (
            Point3D(child=FixedPointBlock(length=1, fraction_bits=7, is_signed=True)),
            {'description': 'Forward vector (direction of the track), read like `normal`'},
        )
        left_lane_width = (
            FixedPointBlock(length=1, is_signed=False, fraction_bits=1),
            {'description': 'Lane width on the left side in meters, unit 0.5 m (read as `value << 15`, 16.16)'},
        )
        right = (
            Point3D(child=FixedPointBlock(length=1, fraction_bits=7, is_signed=True)),
            {'description': 'Right vector (up x forward), read like `normal`'},
        )
        right_lane_width = (
            FixedPointBlock(length=1, is_signed=False, fraction_bits=1),
            {'description': 'Lane width on the right side in meters, read like `left_lane_width`'},
        )
        left_border = (
            FixedPointBlock(length=4, fraction_bits=16, is_signed=True),
            {'description': 'Distance from the centre to the left road border in meters (16.16)'},
        )
        right_border = (
            FixedPointBlock(length=4, fraction_bits=16, is_signed=True),
            {'description': 'Distance from the centre to the right road border in meters (16.16)'},
        )


class SoundSourceExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        'A record of the sound_sources extrablock (type 17, NFS2, NFS2 SE TRK blocks: TR03 to TR07): a sound source '
        'of the track, one per block. Every sim tick nfs2sen.exe (0x436980) goes through the blocks around the '
        "one the view is in (its slot's neighbour list) and plays the first record of each one's sound_sources "
        '(0x435b40): volume 127 up to about 45 m, then falling as 1 / distance squared (0x10000 / ((d >> 12)^2 >> '
        "10), d the distance in 16.16), panned by the source's direction; with no source near the ambient channel "
        'stops (0x433260)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Global position of the sound source in meters'},
        )
        sound = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': "The sound played: a sample of the track's ambient sound bank "
                '(GAMEDATA/AUDIO/SFX/PC/TRAMB<nn>.BNK, loaded by 0x433ba0; the tracks use samples 0 to 4, below '
                'the sample count of their bank)'
            },
        )
        mode = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': '1: played now and then (when (frame & 0x3f) >> 3 equals a random number 0..7, '
                'drawn again after each play); else played all the time, the first such source of the blocks '
                'around the view only'
            },
        )


class PointExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        'A record of the extrablock type 10 (NFS2 SE TR04, TR05, TR08; NFS2 TR05, TR08): a point with a number, '
        'the layout of a sound source. nfs2sen.exe and nfs2sea.exe load the extrablock with its block (slot +0x480, '
        '0x437420) and never read it: what it is for is not known. Some stand next to a sound source (TR04 block '
        '100, TR05 blocks 78 and 222), others in a row 30 m above the road (TR08 blocks 103 to 108)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Global position of the point in meters'},
        )
        value = (
            IntegerBlock(length=2, is_signed=False),
            {'description': '1, 2 or 4 in the tracks', 'is_unknown': True},
        )
        unk = (IntegerBlock(length=2, is_signed=False), {'description': '0 in the tracks', 'is_unknown': True})


class Unknown14ExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        'A record of the extrablock type 14 (NFS2 TR07 only, blocks 150 to 220; not in NFS2 SE). No code of '
        'nfs2sen.exe or nfs2sea.exe asks for this type (their extrablock lookups, 0x461b50, are of the types 4 to '
        '13 and 17 to 19): the game does not read it'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        distances = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=False), length=4),
            {'description': '0, 100, 200, 250 in every record', 'is_unknown': True},
        )
        values = (
            ArrayBlock(child=IntegerBlock(length=1, is_signed=False), length=4),
            {'description': '15, 15, 13, 10 or 15, 13, 16, 18', 'is_unknown': True},
        )


def _num_data_records(ctx) -> int:
    # records of an unknown type are kept as raw bytes: their number stays as read
    records = ctx.data('data_records/data')
    return len(records) if isinstance(records, list) else ctx.data('num_data_records')


class ColExtraBlock(DeclarativeCompoundBlock):
    block_description = (
        'A typed container of data records. The same structure is used for extrablocks '
        'inside TRK blocks and in the COL file; record type is defined by `type`'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        block_size = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=OwnSize()),
            {'description': 'Block size in bytes'},
        )
        type = (
            EnumByteBlock(
                enum_names=[
                    (2, 'textures_map'),
                    (4, 'block_numbers'),
                    (5, 'polygon_map'),
                    (6, 'median_polygons'),
                    (7, 'props_7'),
                    (8, 'prop_descriptions'),
                    (9, 'road_lines'),
                    (10, 'points_10'),
                    (11, 'track_objects'),
                    (13, 'road_vectors'),
                    (14, 'unknown_14'),
                    (15, 'collision_data'),
                    (17, 'sound_sources'),
                    (18, 'props_18'),
                    (19, 'props_19'),
                ]
            ),
            {
                'description': 'Type of the data records. textures_map, props_7, prop_descriptions and '
                'collision_data are found in COL file; polygon_map, block_numbers, median_polygons, '
                'props_18, prop_descriptions, road_lines, track_objects and road_vectors in TRK blocks. NFS2 and NFS2 SE '
                'TRK blocks also have sound_sources (type 17), points_10 (type 10, not read by the game) and, NFS2 TR07 '
                'only, unknown_14 (type 14, not read by the game)'
            },
        )
        unk = (IntegerBlock(length=1, value_validator=Eq(0)), {'is_unknown': True})
        num_data_records = (
            IntegerBlock(length=2, programmatic_value=lambda ctx: _num_data_records(ctx)),
            {'description': 'Amount of data records'},
        )
        data_records = (
            EnumLookupDelegateBlock(
                enum_field='type',
                blocks=[
                    ArrayBlock(child=TexturesMapExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=IntegerBlock(length=2), length='num_data_records'),
                    ArrayBlock(child=PolygonMapExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=MedianExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=PropExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=PropDescriptionExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=RoadLineExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=PointExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=TrackObjectExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=RoadVectorsExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=Unknown14ExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=CollisionExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=SoundSourceExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=PropExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=PropExtraDataRecord(), length='num_data_records'),
                    BytesBlock(length=lambda ctx: ctx.data('block_size') - 8),
                ],
            ),
            {
                'description': 'Data records, block class picked according to `type`. Records of unknown '
                'types are kept as raw bytes'
            },
        )


class MapColFile(DeclarativeCompoundBlock, Nfs2ColSpatialEditable):
    block_description = (
        'Track additional data (COL file), a list of extrablocks: textures map (used by '
        'polygons of the TRK file), track-wide props with their 3D models and collision '
        'data (road centre line for the physics engine)'
    )
    serializer = 'JsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        resource_id = (UTF8Block(length=4, value_validator=Eq('COLL')), {'description': 'Resource ID'})
        unk = (IntegerBlock(length=4, value_validator=Eq(11)), {'is_unknown': True})
        block_size = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=OwnSize()),
            {'description': 'File size in bytes'},
        )
        num_extrablocks = (IntegerBlock(length=4, is_signed=False), {'description': 'Number of extrablocks'})
        extrablock_offsets = (
            ArrayBlock(child=IntegerBlock(length=4, is_signed=False), length='num_extrablocks'),
            {'description': 'Offset to each of the extrablocks'},
        )
        extrablocks_bytes = (
            BytesBlock(length=lambda ctx: ctx.data('block_size') - 16 - 4 * ctx.data('num_extrablocks')),
            {
                'description': 'A part of block, where extra blocks data is located. Offsets are defined in '
                'previous "extrablock_offsets" field. Item type:'
                '<br/>- [ColExtraBlock](#colextrablock)',
                'usage': 'io,doc',
            },
        )
        extrablocks = (
            ArrayBlock(length=(0, 'num_extrablocks'), child=ColExtraBlock()),
            {
                'description': 'Extrablocks. The first one is always textures_map, which TRK polygons refer '
                'to. Then typically prop_descriptions, props_7 and collision_data',
                'usage': 'ui',
            },
        )

    # extrablock offsets count from the end of the first 16 bytes
    OFFSETS_BASE = 16

    def read(self, ctx: ReadContext, name: str = '', read_bytes_amount=None):
        data = super().read(ctx, name, read_bytes_amount)
        self_ctx = ctx.get_or_create_child(name, self, read_bytes_amount, data)
        child = self.field_blocks_map['extrablocks'].child
        data['extrablocks'] = read_items_at_offsets(
            self_ctx, child, data['extrablock_offsets'], self_ctx.read_start_offset + self.OFFSETS_BASE
        )
        return data

    def write(self, data, ctx: WriteContext = None, name: str = '') -> bytes:
        # the extrablocks as edited, in place of the bytes read
        extrablocks = data['extrablocks']
        written = {**data, 'num_extrablocks': len(extrablocks), 'extrablock_offsets': [0] * len(extrablocks)}
        raw, offsets = pack_items_at_offsets(
            self.field_blocks_map['extrablocks'].child,
            extrablocks,
            data['extrablock_offsets'],
            data['extrablocks_bytes'],
            self.offset_to_child_when_packed(data, 'extrablocks_bytes') - self.OFFSETS_BASE,
            self.offset_to_child_when_packed(written, 'extrablocks_bytes') - self.OFFSETS_BASE,
        )
        return super().write({**written, 'extrablock_offsets': offsets, 'extrablocks_bytes': raw}, ctx, name)


class Nfs3ColVertex(DeclarativeCompoundBlock):
    block_description = 'A vertex of an NFS3 COL prop model: the vertex of an FRD extra object with its shading'

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (Point3D(child=DecimalBlock(length=4)), {'description': 'Position, relative to the prop position'})
        shading = (
            IntegerBlock(length=4, is_signed=False),
            {'description': 'Vertex shading colour 0xAARRGGBB, as `vertex_shading` of the FRD extra object'},
        )


class Nfs3ColPolygon(DeclarativeCompoundBlock):
    block_description = 'A polygon of an NFS3 COL prop model'

    class Fields(DeclarativeCompoundBlock.Fields):
        texture = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': "Index of the textures_map item of the COL file (the FRD extra object's polygon has "
                'the `texture_blocks` item of the same QFS image)'
            },
        )
        vertices = (
            ArrayBlock(child=IntegerBlock(length=1, is_signed=False), length=4),
            {'description': 'Indexes of the 4 vertices, as the FRD extra object polygon'},
        )


class Nfs3PropDescriptionExtraDataRecord(DeclarativeCompoundBlock):
    block_description = (
        '3D model of an NFS3 COL prop: in every NFS3 track the model of props_7 record i (its `prop_descr_idx`) is a '
        'copy of the model of the FRD global extra object i (the last chunk of `extraobject_blocks`: its vertices, '
        'shading and polygons, the textures by the COL textures_map), as its keyframes are; TR02 has two models no '
        'record uses. nfs3.exe loads the extrablock (0x41dcc0) and never reads it: it draws the FRD extra objects'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        block_size = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=OwnSize()),
            {'description': 'Block size in bytes'},
        )
        num_vertices = (
            IntegerBlock(length=2, is_signed=False, programmatic_value=CountOf('vertices')),
            {'description': 'Amount of vertices'},
        )
        num_polygons = (
            IntegerBlock(length=2, is_signed=False, programmatic_value=CountOf('polygons')),
            {'description': 'Amount of polygons'},
        )
        vertices = (ArrayBlock(child=Nfs3ColVertex(), length='num_vertices'), {'description': 'Vertices'})
        polygons = (ArrayBlock(child=Nfs3ColPolygon(), length='num_polygons'), {'description': 'Polygons'})
        padding = (
            Padding(to='block_size'),
            {'description': 'Unused space: 2 bytes after an odd number of polygons (a size of whole 4 bytes)'},
        )


class Nfs3ColExtraBlock(ColExtraBlock):
    block_description = (
        'A typed container of data records of the NFS3 COL file: the extrablock of NFS2 '
        '(ColExtraBlock), with the NFS3 layouts of textures_map and collision_data records'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        block_size = ColExtraBlock.Fields.block_size
        type = (
            EnumByteBlock(enum_names=ColExtraBlock.Fields.type[0].enum_names),
            {
                'description': 'Type of the data records. The NFS3 COL files have textures_map, prop_descriptions, '
                'props_7, collision_data and (TR02) props_18; nfs3.exe loads only types 2 (textures_map), 7 '
                '(props_7), 8 (prop_descriptions) and 15 (collision_data) (0x41dcc0). It never reads '
                'prop_descriptions; props_7 present, it draws the FRD global extra objects (0x41cdc0) and plays their '
                'sounds along the props_7 keyframes (0x410e30)'
            },
        )
        unk = ColExtraBlock.Fields.unk
        num_data_records = ColExtraBlock.Fields.num_data_records
        data_records = (
            EnumLookupDelegateBlock(
                enum_field='type',
                blocks=[
                    ArrayBlock(child=Nfs3TexturesMapExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=IntegerBlock(length=2), length='num_data_records'),
                    ArrayBlock(child=PolygonMapExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=MedianExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=PropExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=Nfs3PropDescriptionExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=RoadLineExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=PointExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=TrackObjectExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=RoadVectorsExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=Unknown14ExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=Nfs3CollisionExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=SoundSourceExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=PropExtraDataRecord(), length='num_data_records'),
                    ArrayBlock(child=PropExtraDataRecord(), length='num_data_records'),
                    BytesBlock(length=lambda ctx: ctx.data('block_size') - 8),
                ],
            ),
            {
                'description': 'Data records, block class picked according to `type`. Records of unknown '
                'types are kept as raw bytes'
            },
        )


class Nfs3MapColFile(Nfs3ColSpatialEditable, MapColFile):
    block_description = (
        'Track additional data of NFS3 (COL file), a list of extrablocks: textures map '
        '(used by the polygons of the COL props), track-wide props with their 3D models and the track slices '
        '(collision_data). The layout of the NFS2 COL file (MapColFile), with the NFS3 records: the textures_map '
        'records are 8 bytes long (10 in NFS2), which tells the two apart (`is_nfs3_col_file`)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        resource_id = MapColFile.Fields.resource_id
        unk = MapColFile.Fields.unk
        block_size = MapColFile.Fields.block_size
        num_extrablocks = MapColFile.Fields.num_extrablocks
        extrablock_offsets = MapColFile.Fields.extrablock_offsets
        extrablocks_bytes = (
            MapColFile.Fields.extrablocks_bytes[0],
            {
                'description': 'A part of block, where extra blocks data is located. Offsets are defined in '
                'previous "extrablock_offsets" field. Item type:'
                '<br/>- [Nfs3ColExtraBlock](#nfs3colextrablock)',
                'usage': 'io,doc',
            },
        )
        extrablocks = (
            ArrayBlock(length=(0, 'num_extrablocks'), child=Nfs3ColExtraBlock()),
            {
                'description': 'Extrablocks: textures_map first, then typically prop_descriptions, props_7 and '
                'collision_data',
                'usage': 'ui',
            },
        )


def is_nfs3_col_file(buffer) -> bool:
    """A COL file of NFS3: its first extrablock (textures_map) has 8-byte records (NFS2, NFS2 SE: 10 bytes). Peeks at
    the buffer and seeks back"""
    pos = buffer.tell()
    try:
        header = buffer.read(20)
        if len(header) < 20 or header[:4] != b'COLL':
            return False
        num_extrablocks = int.from_bytes(header[12:16], 'little')
        if num_extrablocks == 0:
            return False
        first_offset = int.from_bytes(header[16:20], 'little')
        buffer.seek(pos + 16 + first_offset)
        extrablock_header = buffer.read(8)
        if len(extrablock_header) < 8 or extrablock_header[4] != 2:
            return False
        block_size = int.from_bytes(extrablock_header[0:4], 'little')
        num_records = int.from_bytes(extrablock_header[6:8], 'little')
        return num_records > 0 and block_size == 8 + 8 * num_records
    finally:
        buffer.seek(pos)
