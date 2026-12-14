from typing import List, Optional

from library.read_blocks import (
    REMAINING,
    DeclarativeCompoundBlock,
    CompoundBlock,
    IntegerBlock,
    BytesBlock,
    ArrayBlock,
    DecimalBlock,
    FixedPointBlock,
    OptionalBlock,
    SubByteCompoundBlock,
    CountOf,
)
from resources.eac.fields.misc import Point3D, Quaternion
from resources.eac.maps.nfs4_spatial import (
    NFS4_SPATIAL_EDIT_KINDS,
    Nfs4SpeedFileSpatialEditable,
    Nfs4TrackSpatialEditable,
)

# NFS4 (High Stakes) uses the same overall "TRK" family of formats as NFS3, but the file layout
# differs in several places: virtual road (vroad) data moved from per-block to a single global
# array referenced by index, block headers are stored in one contiguous array followed by a
# separate contiguous array of block bodies (rather than being interleaved per block like NFS3),
# and each block's own polygon/extra-object chunks are sized from counts already read as part of
# its header instead of being self-length-prefixed. See `library/loader.py`'s `.FRD` detection
# branch for how NFS3 vs NFS4 files (same extension) are told apart.


def _ancestor(ctx, levels: int):
    # Guards against the standalone, parent-less `DocumentationContext()` used when rendering a
    # criteria/length lambda's string representation for the auto-generated docs (see
    # `OptionalBlock.schema`/`ArrayBlock.length_doc_str`) - real read/write contexts always have
    # enough real parents for the `levels` this module calls with.
    for _ in range(levels):
        if ctx is None or ctx.parent is None:
            return ctx
        ctx = ctx.parent
    return ctx


def _block_header_field(*path: str):
    # For use inside Nfs4TrkBlock.Fields: looks up a field of the corresponding entry (same
    # array index) of the top-level `blocks_headers` array, 2 context levels above this block
    # (Nfs4TrkBlock's own context -> the `blocks` array context -> FrdMap's own context).
    suffix = '/'.join(path)
    return lambda ctx: _ancestor(ctx, 2).data(f'blocks_headers/{ctx.name}/{suffix}')


def _block_header_chunk_count(chunk_index: int):
    # For use as the `length` of a Nfs4XObjChunk nested directly inside Nfs4TrkBlock.Fields:
    # looks up `object_chunk_counts[chunk_index].num` of the enclosing block's header. 3 levels
    # above the chunk's own context: Nfs4XObjChunk's context -> Nfs4TrkBlock's own context (whose
    # name is the block index) -> the `blocks` array context -> FrdMap's own context.
    return lambda ctx: _ancestor(ctx, 3).data(f'blocks_headers/{ctx.parent.name}/object_chunk_counts/{chunk_index}/num')


def _object_header_field(*path: str):
    # For use inside Nfs4ExtraObject.Fields: looks up a field of the corresponding entry (same
    # array index) of the enclosing Nfs4XObjChunk's own `object_headers` array, 2 context levels
    # above this object (Nfs4ExtraObject's own context -> the `objects` array context ->
    # Nfs4XObjChunk's own context).
    suffix = '/'.join(path)
    return lambda ctx: _ancestor(ctx, 2).data(f'object_headers/{ctx.name}/{suffix}')


class Nfs4VRoadBlock(DeclarativeCompoundBlock):
    block_description = (
        'Virtual road record of a track slice: the slice centre on the road with the road '
        'frame, distances to the road edges, lanes and side types. One per slice, 8 slices per track block: block '
        'b has the slices b * 8 .. b * 8 + `num_slices` - 1 of its header (nfs4.exe 0x439d60). nfs4.exe reads '
        'these records in place from the loaded file (0x64f1a4); NFS4 has no COL file, this is its '
        '`collision_data`'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        ref_point = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'The slice centre on the road (nfs4.exe 0x4f63d0, 0x4395f0): the road frame origin, '
                'the point a car is placed from (0x4f4590)'
            },
        )
        normal = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Road normal (up), row 1 of the road frame (0x4395f0, 0x4f63d0)'},
        )
        forward = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Road forward vector, row 2 of the road frame (0x4395f0, 0x4f4590)'},
        )
        right = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'Road right vector, row 0 of the road frame. A point p is left of the centre when '
                'right . (p - ref_point) <= 0 (nfs4.exe 0x4399d0, the wall type choice of 0x45cf20)'
            },
        )
        left_wall = (
            DecimalBlock(length=4),
            {
                'description': 'Distance from the slice centre to the left wall/edge in meters: the left border of '
                "the road for the AI. An AI car's target lateral offset is kept at least its half width inside it "
                '(nfs4.exe 0x41ad10), the lane choice scores an edge lane down when the shoulder (this - '
                '`left_lanes` x `left_lane_width`) is narrower than the half width (0x41a290), and the lateral offset '
                'of an AI lane is kept at least a margin (2 m for the AI line the game makes when the speed file is '
                'short) inside it (0x41e0d0)'
            },
        )
        right_wall = (
            DecimalBlock(length=4),
            {
                'description': 'Distance from the slice centre to the right wall/edge in meters: the right border of '
                'the road for the AI, as `left_wall` (0x41ad10, 0x41a290 with `right_lanes` x `right_lane_width`, '
                '0x41e0d0)'
            },
        )
        left_lane_width = (
            DecimalBlock(length=4),
            {
                'description': 'Width of the lanes left of the centre in meters (0..10 in the NFS4 tracks). Lane '
                'centres: -i x width - width / 2 (nfs4.exe 0x448c20, the car reset), the grid (0x444700); a lateral '
                'offset < 0 is lane 6 + round((width / 2 + offset) / width) (0x41cce0)'
            },
        )
        right_lane_width = (
            DecimalBlock(length=4),
            {
                'description': 'Width of the lanes right of the centre in meters (2..10): lane centres i x width + '
                'width / 2 (0x448c20, 0x444700), offset >= 0 is lane 7 + round((offset - width / 2) / width) '
                '(0x41cce0)'
            },
        )
        left_link = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'The slice across the open left side of this one, -1 for none: where a shortcut or '
                'cut-through leaves the road on the left, the slice where it joins the road again (the records of '
                'both ends link each other, a run of consecutive slices to a run of consecutive ones), or the other '
                'part of a hairpin running side by side without a wall. Only tracks NFS4 shares with NFS3 have links '
                '(8 of the 9, not Hometown; Empire 32 / 33 <-> 75 / 76, Redrock 608..614 <-> 634..640...). No reader '
                'found in nfs4.exe; the track viewer draws them as roads on the minimap'
            },
        )
        right_link = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'The slice across the open right side of this one, -1 for none, as `left_link` '
                '(Atlantic 854..856 <-> 964..966: the road joining blocks 106 / 107 and 120). The open side often has '
                'side type 0 there'
            },
        )
        left_lanes = (
            IntegerBlock(length=4, is_signed=True),
            {
                'description': 'Number of lanes left of the centre (0..4): the car reset tries their centres for a '
                'free spot (nfs4.exe 0x448c20). AI lane 6 - this, the first past them, is an edge lane for 0x41e0d0 '
                '(its offset is the boundary of the outer lane minus the margin instead of a lane centre)'
            },
        )
        right_lanes = (
            IntegerBlock(length=4, is_signed=True),
            {
                'description': 'Number of lanes right of the centre (1..4), as `left_lanes` (0x448c20); AI lane 7 + '
                'this is the edge lane on the right (0x41e0d0)'
            },
        )
        lane_open_bits = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Usable lanes: lane i (0..13, 6 and 7 the lanes either side of the centre, see '
                '`left_lane_width`) is open when bit 15 - clamp(i + 1, 0, 15) is set (nfs4.exe 0x41cc00); '
                'a car is reset only onto an open lane (0x448870). 0x3c0 (lanes 5..8) the most common'
            },
        )
        left_side_type = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Type of the road side left of the centre (0..5). Code-verified uses of this byte: '
                '2 = covered (tunnel, roof: no weather there, the ceiling of heights.sim applies; nfs4.exe 0x4399d0 / '
                "0x439ab0, with polygon surface bit 0x20; the AI's slice table flags the slice covered when either "
                'side is 2, runs of fewer than 21 such slices left out, 0x41bd90, tested by 0x41e6b0); and the wall '
                'crash type of a wall hit on this side, crash type 0x40000 | value, 0 or above 7 counting as 4 '
                '(0x45cf20)'
            },
        )
        right_side_type = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Type of the road side right of the centre, as `left_side_type` (0x4399d0, 0x41bd90, '
                '0x45cf20)'
            },
        )
        unk1 = (
            ArrayBlock(child=IntegerBlock(length=1, is_signed=False), length=2),
            {'description': 'Values 0..5, often equal to each other', 'is_unknown': True},
        )


class Nfs4BlockCount(DeclarativeCompoundBlock):
    block_description = (
        "Amount of items of an array of the track block and the slot the loader writes the array's address into"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        num = (IntegerBlock(length=4, is_signed=False), {'description': 'Amount of items'})
        pointer = (
            IntegerBlock(length=4),
            {
                'description': "Run-time pointer slot: nfs4.exe's FRD loader (0x4327b0, 0x4325f0) writes the "
                "items' address here (when `num` is not 0). The files hold leftovers of the tool's memory"
            },
        )


class Nfs4NeighbourData(DeclarativeCompoundBlock):
    block_description = 'Reference to a neighbouring track block'

    class Fields(DeclarativeCompoundBlock.Fields):
        block = (IntegerBlock(length=2, is_signed=True), {'description': 'Neighbouring block index, or -1'})
        unk = (IntegerBlock(length=2, is_signed=True), {'description': '-1, 0, 1 or 2', 'is_unknown': True})


class Nfs4TrkBlockHeader(DeclarativeCompoundBlock):
    block_description = (
        'Metadata of a track block (segment of the track): position, bounds, neighbours '
        'and the counts which define sizes of all arrays in the [Nfs4TrkBlock]'
        '(#nfs4trkblock) with the same index. nfs4.exe copies the 0x5e8 bytes as they are (0x4327b0, 300 blocks '
        'at most) and writes the addresses of the block arrays into the pointer slots'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        polygon_chunk_sizes = (
            ArrayBlock(child=IntegerBlock(length=4, is_signed=False), length=11),
            {
                'description': 'Amount of polygons in each of the 11 polygon chunks (see Nfs4TrkBlock) of this block. '
                'Chunk 4 (high-res track) holds the road polygons of the track position search (nfs4.exe 0x439fe0)'
            },
        )
        polygon_chunk_pointers = (
            ArrayBlock(child=IntegerBlock(length=4, is_signed=False), length=11),
            {
                'description': "Run-time pointer slots: the loader (nfs4.exe 0x4327b0) writes each polygon chunk's "
                "address here, 0 for an empty chunk. The files hold leftovers of the tool's memory"
            },
        )
        num_vertices = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Total amount of vertices stored for this block. They are in this order: the '
                'vertices of the block objects (`num_vertices_obj`), then of the low, medium and high-res terrain '
                '(each level of detail uses the first `num_vertices_low` / `num_vertices_med` / `num_vertices_high` '
                'vertices), then of the `lanes`'
            },
        )
        num_vertices_high = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Amount of the first vertices used by the high-res terrain and the objects (the '
                '`lanes` come after them)'
            },
        )
        num_vertices_low = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Amount of the first vertices used by the low-res terrain and the objects: nfs4.exe '
                'transforms that many vertices to draw the block at the far level of detail (0x437770, LOD table '
                '0x5aef48)'
            },
        )
        num_vertices_med = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Amount of the first vertices used by the medium-res terrain and the objects, '
                'transformed for the middle level of detail (nfs4.exe 0x437770)'
            },
        )
        num_vertices_dup = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Equals to `num_vertices`: the vertices nfs4.exe transforms for the near level of '
                'detail, `lanes` included (0x437770)'
            },
        )
        num_vertices_obj = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Amount of vertices of the block objects (polygon chunks 7..10, '
                '`polygons_objects_0` .. `polygons_objects_3`), at the start of `vertices`'
            },
        )
        vertex_pointers = (
            ArrayBlock(child=IntegerBlock(length=4, is_signed=False), length=2),
            {
                'description': 'Run-time pointer slots of `vertices` and `vertex_shading`, written by the loader '
                '(nfs4.exe 0x4327b0); leftovers in the files'
            },
        )
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'Position of the block in the world: near the middle of its slices (closest to slice '
                '3 or 4, a few meters, up to 30, off the road centre line). The track viewer places the chunks here; '
                'its road spline is the `vroad` slice centres'
            },
        )
        bounds = (
            ArrayBlock(child=Point3D(child=DecimalBlock(length=4)), length=4),
            {'description': 'Block bounding rectangle'},
        )
        neighbour_data = (
            ArrayBlock(child=Nfs4NeighbourData(), length=300),
            {'description': 'Neighbouring blocks. Unused items have block index -1'},
        )
        object_chunk_counts = (
            ArrayBlock(child=Nfs4BlockCount(), length=4),
            {
                'description': 'Amount of extra objects in each of the 4 per-block '
                'extra object chunks (see Nfs4TrkBlock)'
            },
        )
        num_polygons = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Amount of items in `polygon_vroad_data` (0x18-byte polygon records, nfs4.exe '
                'block +0x584)'
            },
        )
        bounds_min = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'Minimum corner of the axis-aligned bounding box of the block. Its x / z range is the '
                "block test of the track position search and the span of the polygon records' cells (nfs4.exe "
                '0x439fe0); also the box centre of the nearest block (0x439ea0)'
            },
        )
        bounds_max = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Maximum corner of the axis-aligned bounding box of the block, see `bounds_min`'},
        )
        polygon_vroad_data_pointer = (
            IntegerBlock(length=4),
            {
                'description': 'Run-time pointer slot of `polygon_vroad_data`, written by the loader (nfs4.exe '
                '0x4327b0); leftovers in the files'
            },
        )
        num_slices = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Number of track slices (`vroad` records) of the block: 8, the last block fewer. '
                'Block b owns the vroad records b * 8 .. b * 8 + this - 1 (nfs4.exe 0x439d60); the sum over all '
                'blocks is `num_vroad`'
            },
        )
        num_xobj = (Nfs4BlockCount(), {'description': 'Amount of items in `xobj`'})
        num_polyobj = (Nfs4BlockCount(), {'description': 'Amount of items in `xobj2`'})
        num_soundsrc = (Nfs4BlockCount(), {'description': 'Amount of items in `soundsrc`'})
        num_lightsrc = (Nfs4BlockCount(), {'description': 'Amount of items in `lightsrc`'})
        neighbors = (
            ArrayBlock(child=IntegerBlock(length=4, is_signed=True), length=8),
            {
                'description': 'Neighbouring block numbers, -1 unused (4 to 6 of them in the NFS4 tracks): a block '
                'is near another when it is that block or one of its 8 neighbours (nfs4.exe 0x4392d0: the wall '
                'test of the car collisions, 0x45cde0)'
            },
        )


class Nfs4PolygonVroadData(DeclarativeCompoundBlock):
    block_description = (
        'Road data of a high-res track polygon (chunk 4) of the block, 0x18 bytes: where '
        "the polygon lies in the block's cell grid, its wall edges and surface, its normal and forward vectors. "
        "nfs4.exe's track position search (0x439fe0) scans these records for the one whose cell range holds the "
        'point and whose polygon holds it'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        cell_z_min = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Lowest z cell of the polygon: the x / z box of the block (`bounds_min` .. '
                '`bounds_max` of its header) is split into 256 cells per axis, cell = trunc((p - min) x 255 / (max - '
                'min)) (nfs4.exe 0x439fe0). The ranges do not always hold every corner of the polygon (30..105 '
                'corners per NFS4 track lie in a cell outside them): the search misses a point there'
            },
        )
        cell_z_max = (IntegerBlock(length=1, is_signed=False), {'description': 'Highest z cell of the polygon'})
        cell_x_min = (IntegerBlock(length=1, is_signed=False), {'description': 'Lowest x cell of the polygon'})
        cell_x_max = (IntegerBlock(length=1, is_signed=False), {'description': 'Highest x cell of the polygon'})
        edge_walls = (
            ArrayBlock(child=IntegerBlock(length=1, is_signed=False), length=4),
            {
                'description': 'Wall flag of each polygon edge: corners 0-1, 1-2, 2-3, 3-0 (edge bits 1, 2, 4, 8 of '
                'nfs4.exe 0x4393e0). 0 or 255 (rarely 1) in the NFS4 tracks. A car box point beyond the edges of '
                'its polygon is pushed back by the mean of the normals of those edges whose flag is not 0 (the road '
                'edge walls, 0x45cf20, on polygons with `surface.walls`)'
            },
        )
        surface = (
            SubByteCompoundBlock(
                length=1,
                schema=[
                    (1, 'walls', 'boolean', [], 'The road edge wall check runs on this polygon (nfs4.exe 0x45cf20)'),
                    (1, 'objects', 'boolean', [], 'Track objects of the block are tested here (0x45d8c0)'),
                    (1, 'covered', 'boolean', [], 'Covered (tunnel, roof): no weather, heights.sim ceiling (0x439ab0)'),
                    (
                        5,
                        'surface_type',
                        'number',
                        [],
                        'Road surface type, the index in the grip table (32 entries, nfs4.exe 0x5c0820); 0 and 0xe '
                        'are not drivable: off the road for the walls (0x45cde0), the car is put back (0x4f3e40)',
                    ),
                ],
            ),
            {
                'description': 'Surface byte: bits 0x1f `surface_type` (the grip table index of nfs4.exe 0x5c0820, '
                '0 and 0xe not drivable: 0x45cde0, 0x4f3e40), bit 0x20 `covered` (0x439ab0), bit 0x40 `objects` (the '
                'track object collisions, 0x45e2b0), bit 0x80 `walls` (the road edge walls, 0x45e2b0). The car keeps '
                'it as car+0x1d4'
            },
        )
        unk = (IntegerBlock(length=1), {'is_unknown': True})
        polygon = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Number of the polygon in the high-res track chunk (`polygons_high_res_track`, chunk '
                '4) of the block, which this record describes (nfs4.exe 0x439fe0)'
            },
        )
        normal = (
            Point3D(child=FixedPointBlock(length=2, fraction_bits=15, is_signed=True)),
            {
                'description': 'Normal vector of the polygon, unit 1/32768: the road frame on this polygon (nfs4.exe '
                '0x439fe0, 0x4395f0)'
            },
        )
        forward = (
            Point3D(child=FixedPointBlock(length=2, fraction_bits=15, is_signed=True)),
            {'description': 'Forward vector of the polygon, unit 1/32768 (0x439fe0)'},
        )


class Nfs4RefExtraObject(DeclarativeCompoundBlock):
    block_description = (
        'Reference to an extra object (XOBJ) placed in the track block: what the car '
        'collisions test (nfs4.exe 0x45d8c0)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        pt = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Position of the object, file units (see [Nfs4FrdMap](#nfs4frdmap))'},
        )
        radius = (
            FixedPointBlock(length=2, fraction_bits=8, is_signed=True),
            {
                'description': 'Collision radius in meters, unit 1/256 m (nfs4.exe 0x439520 reads it as a signed '
                '16-bit value, `<< 8` makes it 16.16), halved for `collision.type` 1 and doubled for 2. The object '
                'collision (0x45d8c0) uses the result: within the car radius + it, taller (2 x radius) than the car '
                'is above the ground'
            },
        )
        global_index = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Sequence number of this object among all extra objects of the track: the index in '
                "the game's object state table (nfs4.exe 0x64f3c8, 512 entries of 3 bytes: standing / knocked away)"
            },
        )
        unk1 = (BytesBlock(length=3), {'is_unknown': True})
        collision = (
            SubByteCompoundBlock(
                length=1,
                schema=[
                    (6, 'unk', 'number', [], 'Unknown (0, 5, 8, 10, 30, 44...)'),
                    (
                        2,
                        'type',
                        'enum',
                        ['none', 'solid', 'knockable', 'crash_only'],
                        'Collision type (nfs4.exe 0x45d8c0, 0x437ed0)',
                    ),
                ],
            ),
            {
                'description': 'Collision byte. Bits 0..1 `type` (nfs4.exe 0x45d8c0, 0x437ed0): 0 none (skipped); 1 '
                'solid; 2 knockable: knocked away when the car (not AI) hits it at round(|vx| + |vz|) >= 11 m/s, '
                'played along CAN path 2 below 25 m/s, else 3 (a solid wall slower); 3 crash only: no response, a '
                'crash of 15 above 2 m/s. Type 1 also halves `radius`, 2 doubles it (0x439520). Other bits: unknown'
            },
        )


class Nfs4RefExtraObject2(DeclarativeCompoundBlock):
    block_description = 'Reference to a per-block object (POLYOBJ) placed in the track block'

    class Fields(DeclarativeCompoundBlock.Fields):
        unk0 = (IntegerBlock(length=2), {'is_unknown': True})
        type = (IntegerBlock(length=1, is_signed=False), {'is_unknown': True})
        id = (IntegerBlock(length=1, is_signed=False), {'is_unknown': True})
        pt = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=24, is_signed=True)),
            {'description': 'Position of the object'},
        )
        crossindex = (IntegerBlock(length=1, is_signed=False), {'is_unknown': True})
        unk1 = (BytesBlock(length=3), {'is_unknown': True})


class Nfs4SoundSource(DeclarativeCompoundBlock):
    block_description = (
        'A sound source placed in the track block, 0x10 bytes (nfs4.exe block +0x5bc). nfs4.exe plays only the first '
        "sound source of a block (0x435180): of each block of the listener's block's neighbour list that has one, it "
        'plays `sound` of the track sound bank at the volume min(127, 262144 / d²) (d: the distance in file units, '
        'about 45 at full volume) x the ambient volume of the track and of the options, panned by the direction '
        '(0x437d00)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Position of the sound source, file units (see [Nfs4FrdMap](#nfs4frdmap))'},
        )
        sound = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'The sound: a patch index of the track sound bank `Data/Audio/SFX/tram<nn>.bnk` (by '
                'night `tram<nn>N.bnk`, with weather `W`, both `NW`; nn by the track, table 0x5aed20: Hometown 00, '
                'Redrock 01 .. Empire 08, Coastal 10, Snowy 11, Hills 12, Park 13, Uk 14, Germany 15, France 16, the '
                'GT tracks 17), loaded as bank slot 3 (0x42b920) and played on the sound channels 0x12 / 0x13 '
                "(0x42ce90). An index the loaded bank lacks plays nothing: the banks of a track's conditions hold "
                'different sounds'
            },
        )
        mode = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': '1: the sound is played once at random moments (channel 0x13: when (frame & 0x3f) >> 3 '
                'is a random 0..7); else it loops (channel 0x12, one loop at a time: of the first block in the '
                'neighbour list with a looping source) (nfs4.exe 0x437d00). 0 or 1 in the NFS4 tracks'
            },
        )


class Nfs4LightSource(DeclarativeCompoundBlock):
    block_description = (
        'A light source placed in the track block, 0x10 bytes (nfs4.exe block +0x5c4). nfs4.exe draws a glow at it '
        '(0x436980 from Render_TrackBlocks 0x437770, every visible block, day and night: 0x4e1f10) and at night adds to '
        "a car's ambient light the mean colour of the lit light sources within 16 of the car, each x (1 - distance / "
        '16), of the blocks 3 slices back and forward (CarDraw_TrackLightsNear 0x50c200). The glow: two additive '
        'squares of `Data/GameArt/SFX.FSH` (polygon flags 0x81: SRCALPHA / ONE, no z write) made on the screen around '
        'its centre: `glw0` of half diagonal 0.025 x size x the focal length at any distance, turned by -(vx / vz + vy '
        '/ vz) / 8 turns (v: the view position, y down), its colour (alpha too) x (256 - z) / 256, and `glw3` of half '
        'diagonal 0.2625 x size file units in the world, turned the other way, its colour as it is. z is the view '
        'depth in file units, drawn for 1 <= z <= 256 with the centre on the screen; both are z tested as if at z / '
        "1.05 (the vertices' rhw 1.05 / z, the track's 1 / z: 0x454100), in front of the lamp they sit in"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {'description': 'Position of the light source, file units (see [Nfs4FrdMap](#nfs4frdmap))'},
        )
        glow = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': "The light's glow: `glow<n>` of the `[track glows]` section of the track's `.ini` "
                '([Nfs4TrackIni](#nfs4trackini), read by 0x4e1a40 over the defaults of 0x5bcaf8): colour, size, '
                'blinking (`parse_nfs4_track_glows`). Above 31 the light is off: no glow, no car light (0x4e1db0; '
                '100 in some NFS4 tracks)'
            },
        )
        unk = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Not read by nfs4.exe (0x50c200 and 0x4e1f10 read the position and `glow` only): 0xffff, '
                '0x19, 0x1d, 0x5a, 0x64... in the NFS4 tracks',
                'is_unknown': True,
            },
        )


# the sim ticks per second of nfs4.exe (Sim_Tick 0x51bbe0 at 64 Hz): the glows blink by them
NFS4_SIM_TICKS_PER_SECOND = 64

# nfs4.exe's glows before the `[track glows]` of the track's .ini (0x5bcaf8, 32 entries of 0x18 bytes): alpha, red,
# green, blue, blinks, blink shift, blink phase, size, on seconds, off seconds, start light stage
NFS4_DEFAULT_TRACK_GLOWS = [
    (255, 222, 234, 235, 0, 0, 0, 5.0, 0, 0, 0),
    (185, 255, 255, 255, 0, 0, 0, 4.5, 0, 0, 0),
    (255, 255, 255, 210, 0, 0, 0, 5.0, 0, 0, 0),
    (255, 128, 229, 240, 0, 0, 0, 4.5, 0, 0, 0),
    (255, 217, 196, 94, 0, 0, 0, 5.0, 0, 0, 0),
    (255, 223, 22, 22, 1, 6, 0, 5.0, 0, 0, 0),
    (255, 223, 22, 22, 1, 5, 27, 5.0, 0, 0, 0),
    (255, 255, 0, 0, 1, 6, 0, 3.125, 0, 0, 0),
    (255, 163, 177, 190, 0, 0, 0, 3.75, 0, 0, 0),
    (255, 223, 22, 22, 0, 0, 0, 3.125, 0, 0, 0),
    (186, 223, 22, 22, 0, 0, 0, 2.5, 0, 0, 0),
    (255, 30, 149, 227, 0, 0, 0, 2.5, 0, 0, 0),
    (255, 30, 149, 227, 1, 6, 0, 3.125, 0, 0, 0),
    (255, 224, 224, 39, 0, 0, 0, 3.75, 0, 0, 0),
    (255, 222, 234, 235, 0, 0, 0, 5.0, 0, 0, 0),
    (255, 222, 234, 235, 0, 0, 0, 5.0, 0, 0, 0),
    (255, 222, 234, 235, 0, 0, 0, 5.0, 0, 0, 0),
    (185, 255, 255, 255, 0, 0, 0, 4.5, 0, 0, 0),
    (255, 255, 255, 210, 0, 0, 0, 5.0, 0, 0, 0),
    (255, 128, 229, 240, 0, 0, 0, 4.5, 0, 0, 0),
    (255, 217, 196, 94, 0, 0, 0, 5.0, 0, 0, 0),
    (255, 223, 22, 22, 1, 6, 0, 5.0, 0, 0, 0),
    (255, 223, 22, 22, 1, 5, 27, 5.0, 0, 0, 0),
    (255, 255, 0, 0, 1, 6, 0, 3.125, 0, 0, 0),
    (255, 163, 177, 190, 0, 0, 0, 3.75, 0, 0, 0),
    (255, 223, 22, 22, 0, 0, 0, 3.125, 0, 0, 0),
    (186, 223, 22, 22, 0, 0, 0, 2.5, 0, 0, 0),
    (255, 30, 149, 227, 0, 0, 0, 2.5, 0, 0, 0),
    (255, 30, 149, 227, 1, 6, 0, 3.125, 0, 0, 0),
    (255, 224, 224, 39, 0, 0, 0, 3.75, 0, 0, 0),
    (255, 222, 234, 235, 0, 0, 0, 5.0, 0, 0, 0),
    (255, 222, 234, 235, 0, 0, 0, 5.0, 0, 0, 0),
]

NFS4_TRACK_GLOW_KEYS = (
    'alpha',
    'red',
    'green',
    'blue',
    'blinks',
    'blink_shift',
    'blink_phase',
    'size',
    'on_seconds',
    'off_seconds',
    'start_stage',
)

# `glow<n>=[a,r,g,b], blinks, shift, phase, size, (on, off), T<stage>` as sscanf reads it (0x599f66): the values
# before the first one that does not match are read, the others keep the defaults
_GLOW_LINE_PARTS = [
    r'\s*\[\s*([-+]?\d+)',
    r'\s*,\s*([-+]?\d+)',
    r'\s*,\s*([-+]?\d+)',
    r'\s*,\s*([-+]?\d+)',
    r'\s*\]\s*,\s*([-+]?\d+)',
    r'\s*,\s*([-+]?\d+)',
    r'\s*,\s*([-+]?\d+)',
    r'\s*,\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)',
    r'\s*,\s*\(\s*([-+]?\d+)',
    r'\s*,\s*([-+]?\d+)',
    r'\s*\)\s*,\s*T([-+]?\d+)',
]


def parse_nfs4_track_glow(value: str, default: tuple) -> dict:
    """A `glow<n>` value of `[track glows]` (nfs4.exe 0x4e1a40) over the glow's `default`: a dict of
    `NFS4_TRACK_GLOW_KEYS`. nfs4.exe 0x4e1db0 lights it (its colour, else 0: off) unless `blinks` is not 0 and bit
    `blink_shift` of (sim tick + `blink_phase`) is 1, or `on_seconds` and `off_seconds` are both above 0 and the tick %
    (on + off) is at least on (x 64 ticks), or `start_stage` n is 1..4 and the start light stage is not n - 1 (0x5aebf0,
    Sim_Tick 0x51bc50: 3, 2, 1 the last 3, 2, 1 seconds before the start, 0 from the start: 1 is lit in the race)"""
    import re

    values = list(default)
    position = 0
    for i, part in enumerate(_GLOW_LINE_PARTS):
        match = re.compile(part).match(value, position)
        if not match:
            break
        values[i] = float(match.group(1)) if i == 7 else int(match.group(1))
        position = match.end()
    return dict(zip(NFS4_TRACK_GLOW_KEYS, values))


def parse_nfs4_track_glows(ini_text: Optional[str]) -> List[dict]:
    """The 32 glows of the light sources (`Nfs4LightSource.glow`): `[track glows]` of the track's .ini over the
    defaults (`NFS4_DEFAULT_TRACK_GLOWS`), see `parse_nfs4_track_glow`. The game reads the section with
    GetPrivateProfileString (case-insensitive names, the first line of a key)"""
    import re

    lines = {}
    section = None
    # GetPrivateProfileString reads the first section of a name only (nfs4.exe 0x4e1ac6: "glow%d" of "track glows")
    sections_seen = 0
    for line in (ini_text or '').splitlines():
        stripped = line.strip()
        header = re.match(r'\[([^\]]*)\]', stripped)
        if header:
            section = header.group(1).strip().lower()
            if section == 'track glows':
                sections_seen += 1
            continue
        if section == 'track glows' and sections_seen == 1 and '=' in stripped:
            key, _, value = stripped.partition('=')
            lines.setdefault(key.strip().lower(), value.strip())
    return [
        parse_nfs4_track_glow(lines[f'glow{i}'], default)
        if f'glow{i}' in lines
        else dict(zip(NFS4_TRACK_GLOW_KEYS, default))
        for i, default in enumerate(NFS4_DEFAULT_TRACK_GLOWS)
    ]


class Nfs4XObjHeader(DeclarativeCompoundBlock):
    block_description = (
        'Header of an extra object: type, position and the counts which define the '
        'sizes of the corresponding [Nfs4ExtraObject](#nfs4extraobject) arrays. nfs4.exe keeps the 0x34 bytes '
        'in place and writes the addresses of the object data into the pointer slots (0x4325f0)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        type = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Object type, as nfs4.exe draws the objects (0x436a20): 1 the vertices are where '
                'they are drawn (`pt` is 0 in every NFS4 track); 2 a billboard (trees): drawn at `pt`, turned '
                'around the vertical axis to face the camera; 3 animated: drawn where the keyframes of `anim_data` '
                'put it at the sim tick (0x41ec50, looping; `pt` holds leftover values in many of them). The type 3 '
                'objects with vertices of `global_objects_0` are the moving props: the track loader 0x432bc0 turns '
                'their type into 5 and keeps a 0x60-byte record for every object of that chunk (the keyframes, half '
                'the bounds of the vertices as half extents; colliding only on track 3 of the game setup), which the '
                'props task 0x4391b0 moves along the keyframes every tick; 4 drawn at `pt` unless knocked away (the '
                'object state of its `xobj` reference); 6 special/physics prop, has `special_data`: drawn at its '
                'rigid body. '
                'Objects of type 6 are placed in global chunks of the track file, not in track blocks: nfs4.exe '
                'makes rigid bodies of them (0x432e40, 0x431550; 306 in the NFS4 tracks, all in `global_objects_1`)'
            },
        )
        index = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Type 4: the index of its [Nfs4RefExtraObject](#nfs4refextraobject) in the xobj '
                'references of the block whose chunk holds it (block 0 for the global chunks), whose global number '
                'is the state the drawing reads (0x436a20: standing, knocked away, lying)'
            },
        )
        facing = (
            IntegerBlock(length=4, is_signed=True),
            {
                'description': "The object's facing in 1/256 turns, -128..127 (the game reads the low byte as a "
                'signed one; its vertices are stored turned). Read only by the drawing of a knocked object (0x436a20 '
                "-> 0x4380e0 / 0x4381a0): its turn goes from the car's heading to this facing while the CAN path "
                'plays, then it lies turned by RotY(-facing) RotX(1/4) RotY(heading)',
            },
        )
        pt = (Point3D(child=DecimalBlock(length=4)), {'description': 'Object position'})
        size = (
            IntegerBlock(length=4, is_signed=False),
            {
                'description': 'Size in bytes of the type data at the start of the object (`anim_data`: 8 + 20 x '
                'keyframes for type 3, `special_data`: 0x48 for type 6, 0 for the others): nfs4.exe 0x4325f0 reads '
                'that many bytes before the vertices'
            },
        )
        data_pointer = (
            IntegerBlock(length=4),
            {
                'description': 'Run-time pointer slot of the type data (0 when `size` is 0), written by the loader '
                '(nfs4.exe 0x4325f0); leftovers in the files. A moving prop (type 5 at run time, see `type`) has its '
                'prop record there (0x432bc0), the record +0x5c the type data'
            },
        )
        num_vertices = (
            IntegerBlock(length=4, is_signed=False),
            {'description': 'Amount of vertices of the corresponding entry in `objects`'},
        )
        vertex_pointers = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {
                'description': 'Run-time pointer slots of `vertices` and `vertex_shading`, written by the loader '
                '(nfs4.exe 0x4325f0); leftovers in the files'
            },
        )
        num_polygons = (
            IntegerBlock(length=4, is_signed=False),
            {'description': 'Amount of polygons of the corresponding entry in `objects`'},
        )
        polygons_pointer = (
            IntegerBlock(length=4),
            {
                'description': 'Run-time pointer slot of `polygons`, written by the loader (nfs4.exe 0x4325f0); '
                'leftovers in the files'
            },
        )


class Nfs4AnimKeyframe(DeclarativeCompoundBlock):
    block_description = 'Animation keyframe of an extra object, 0x14 bytes (nfs4.exe 0x41ec50)'

    class Fields(DeclarativeCompoundBlock.Fields):
        pt = (
            Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)),
            {
                'description': 'Object position at this keyframe, file units (+0 x, +4 y, +8 z: int32 x 2^-16 in '
                'nfs4.exe 0x41ec50)'
            },
        )
        orientation = (
            Quaternion(child=FixedPointBlock(length=2, fraction_bits=14, is_signed=True)),
            {
                'description': 'Object orientation at this keyframe (+0xc, int16 x, y, z, w: nfs4.exe 0x41ec50 takes '
                'each value << 2, x 2^-16, i.e. value / 16384), turned into the rotation matrix by 0x5072d0. '
                "Presumably the same as in NFS3: object vertices are rotated by it (v' = q v q^-1), then moved to `pt`"
            },
        )


class Nfs4AnimExtra(DeclarativeCompoundBlock):
    block_description = (
        'Keyframe animation of an extra object of type 3, read by nfs4.exe 0x41ec50 with the sim tick t as time: '
        'from the moving props task 0x4391b0 (every tick, the objects of `global_objects_0`) and from the object '
        'drawing 0x436a20 (the others), mode 1 (looping) in both. With per = `delay` and n = `num_keyframes`, the '
        'object is between key k = (t / per) % (n - 1) and key k + 1, its position and quaternion blended linearly '
        'by (t % per) / per (0x506ca0): it goes from key 0 to key n - 1, then starts again at key 0 (the last key '
        'differs from the first in nearly every NFS4 track)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        unk0 = (
            IntegerBlock(length=2),
            {
                'is_unknown': True,
                'description': 'Not read by 0x41ec50. 4 in the NFS4 tracks (3 in a few block objects)',
            },
        )
        anim_type = (
            IntegerBlock(length=1, is_signed=False),
            {'is_unknown': True, 'description': 'Not read by 0x41ec50. 3 in every NFS4 track'},
        )
        anim_id = (
            IntegerBlock(length=1, is_signed=False),
            {
                'is_unknown': True,
                'description': "Not read by 0x41ec50. The object's index in the chunk in `global_objects_0`, other "
                'numbers in the block chunks',
            },
        )
        num_keyframes = (
            IntegerBlock(length=2, is_signed=False, programmatic_value=CountOf('keyframes')),
            {'usage': 'io,doc', 'description': 'Amount of keyframes (+4)'},
        )
        delay = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Sim ticks per key (+6; 64 ticks per second): values outside 1..400 are taken as 6 '
                '(nfs4.exe 0x41ec50). 6, 12, 19, 25, 32, 38 or 64 in the NFS4 tracks'
            },
        )
        keyframes = (
            ArrayBlock(child=Nfs4AnimKeyframe(), length='num_keyframes'),
            {'description': 'Animation keyframes, from +8'},
        )


class Nfs4SpecialExtra(DeclarativeCompoundBlock):
    block_description = (
        'Physics properties of a special extra object (movable prop, e.g. a barrel or a '
        "cone), 0x48 bytes: nfs4.exe 0x431550 makes the object's rigid body of them"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        location = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Position of the object. Equals to `pt` of the object header'},
        )
        mass = (DecimalBlock(length=4), {'description': 'Mass of the object'})
        transform = (
            ArrayBlock(child=DecimalBlock(length=4), length=9),
            {
                'description': "3x3 rotation matrix of the object. Rotates its vertices as row vectors: v' = v M "
                '(verified by roadside boards facing the oncoming traffic)'
            },
        )
        collision_dimensions = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': "Half extents of the object's collision box (its body, nfs4.exe 0x431550)"},
        )
        slice = (
            IntegerBlock(length=4),
            {
                'description': 'Track slice (`vroad` record) the object stands at: its track position is searched '
                'from there and it is placed with its offset from the slice centre (nfs4.exe 0x431550)'
            },
        )
        shape = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': '0 or 2: 2 gives the body shape 2 (body+0xa0: the ground tests of 0x4f5320 / '
                '0x4f52c0 instead of the box tests; nfs4.exe 0x431550)'
            },
        )
        material = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Material 0..3 of the body (nfs4.exe 0x431550): the elasticity and body+0x30 value: '
                '0 (0.87, 0), 1 (0.67, 2), 2 (0.75, 1), 3 (0.8, 3), others as 0'
            },
        )


class Nfs4Polygon(DeclarativeCompoundBlock):
    block_description = (
        'A single quad polygon of terrain or extra object, 13 bytes. UV coordinates are '
        "not stored: `tex_flags` picks the polygon's corner UV-s from a table of the executable (nfs4.exe "
        '0x434690 terrain, 0x434c20 objects)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        vertices = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=False), length=4),
            {
                'description': 'Indexes of the 4 vertices in the vertex table of the enclosing track block '
                '(terrain polygons) or extra object (object polygons)'
            },
        )
        texture = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': "Slot in nfs4.exe's track texture table (0x64f9d0, 12 bytes per slot; drawing "
                '0x434690): the index of the texture in the track QFS archive (<file>0.QFS), not counting the '
                'archive\'s mirrored texture copies (images with a "<mirrored>" text attachment; the "Mirrored" track '
                'option takes them instead of the "<nonmirrored>" ones, 0x438790). Slots 0..6 are the first 7 images '
                '(1x1 placeholders in the NFS4 tracks, not loaded by the track texture loader). `lanes` polygons '
                'have 0x800 + n: `lin<n>` of `Data/GameArt/SFX.FSH` (0, 2, 5 or 6). An image of SHPI type 0x7d '
                "(32-bit) is drawn blended and sorted back to front with the scene's translucent polygons, one with a "
                '"<additive>" text attachment added (source alpha, one) at half its colour without depth writes; the '
                'others (8-bit, 1-bit alpha) with the opaque polygons (0x438790, 0x5334f0, 0x523520)'
            },
        )
        tex_flags = (
            SubByteCompoundBlock(
                length=2,
                schema=[
                    (1, 'two_sided', 'boolean', [], 'Drawn from both sides: no back face test (nfs4.exe 0x434690)'),
                    (
                        1,
                        'no_fog',
                        'boolean',
                        [],
                        'Drawn without fog (render flag 8: the Direct3D polygon handlers 0x46ac50 / 0x46afa0 turn the '
                        'fog off for it); set on no polygon of the NFS4 tracks',
                    ),
                    (
                        1,
                        'scrolling',
                        'boolean',
                        [],
                        'With `anim_flags` not 0: the texture scrolls along v with time instead of playing frames',
                    ),
                    (4, 'unk', 'number', [], 'Not read by the polygon drawing'),
                    (
                        3,
                        'uv_tiling',
                        'enum',
                        ['none', 'u2', 'v2', 'u4', 'v4', 'clamped', 'u2_', 'v2_'],
                        'Texture repeats over the polygon: u x 2, v x 2, u x 4, v x 4 (u, v: texture axes, after the '
                        'orientation bits); 5 (`clamped`) maps it 0..0.99; 6 and 7 as 1 and 2. Lower levels of detail '
                        'use v x 2 (medium) and v x 4 (low): their polygons span 2 and 4 high-res ones along the road',
                    ),
                    (1, 'flip_v', 'boolean', [], 'Flips the texture vertically'),
                    (1, 'mirror_u', 'boolean', [], 'Mirrors the texture horizontally'),
                    (
                        2,
                        'rotation',
                        'number',
                        [],
                        'UV pair i of the table entry is texture corner (i + rotation) % 4 (corners: (0, 0), (1, 0), '
                        '(1, 1), (0, 1), v down); the pairs go to the polygon corners 1, 0, 3, 2',
                    ),
                    (2, 'unk2', 'number', [], 'Not read by the polygon drawing'),
                ],
            ),
            {
                'description': "UV-s of the polygon corners: bits 2..8 pick an entry of nfs4.exe's UV table 0x5aef6c "
                '(tex_flags & 0x1fc, 4 u, v pairs each, given to the corners 1, 0, 3, 2): bits 2, 3 `rotation`, bit 4 '
                '`mirror_u`, bit 5 `flip_v`, bits 6..8 `uv_tiling`. The table has 80 entries (tiling 0..4); entries '
                '80..127 read the next table (0x5af96c, the same 80 entries with every texture inset, used instead on '
                'some 3D cards): 0..0.99, u x 2, v x 2. Repeating textures are inset by 1/128 (0.0078125 .. 1.9922 '
                'for a texture repeated twice). '
                "Bit 13 `scrolling`, bit 14 `no_fog`, bit 15 `two_sided` (0x434690). The polygon's texture is clamped "
                '(Direct3D CLAMP) unless it repeats (`uv_tiling` not 0) or scrolls: wrapped (render flag 0x40)'
            },
        )
        anim_flags = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Animated texture, 0 for none (nfs4.exe 0x434690): bits 0..2 the number of frames, '
                'bits 3..7 the sim ticks per frame (64 ticks per second). Frame = (tick / ticks per frame) % frames, '
                'the texture slot is `texture` + frame. With `tex_flags.scrolling` the texture scrolls along v '
                "instead: a block polygon by (tick & 0x3ff) / 1024 x 15 (0x434690), an extra object's by (tick & "
                '0xff) / 256 x (bits 3..7) (0x434c20)'
            },
        )


class Nfs4ExtraObject(DeclarativeCompoundBlock):
    block_description = (
        'Extra object mesh: a standalone object placed on the track (billboard, animated '
        'object, physics prop). Type, position and array sizes are defined by the '
        '[Nfs4XObjHeader](#nfs4xobjheader) with the same index in the enclosing chunk'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        anim_data = (
            OptionalBlock(
                child=Nfs4AnimExtra(), criteria=lambda ctx: _object_header_field('type')(ctx) == 3, default_value=None
            ),
            {'description': 'Present when the corresponding `object_headers` entry has type == 3 (animated)'},
        )
        special_data = (
            OptionalBlock(
                child=Nfs4SpecialExtra(),
                criteria=lambda ctx: _object_header_field('type')(ctx) == 6,
                default_value=None,
            ),
            {'description': 'Present when the corresponding `object_headers` entry has type == 6 (special)'},
        )
        vertices = (
            ArrayBlock(child=Point3D(child=DecimalBlock(length=4)), length=_object_header_field('num_vertices')),
            {
                'description': 'Vertices, relative to the object position `pt` of the header (rotated by '
                '`special_data.transform` for special objects; type 1 objects have `pt` 0), file units'
            },
        )
        vertex_shading = (
            ArrayBlock(child=IntegerBlock(length=4, is_signed=False), length=lambda ctx: len(ctx.data('vertices'))),
            {
                'description': 'Per-vertex shading colour 0xAARRGGBB (alpha 0xFF in every NFS4 track), one item per '
                "vertex: nfs4.exe Render_XobjChunk 0x436a20 copies it into the transformed vertex's colour before "
                "drawing the object, tinted at load as the block `vertex_shading`; the export's vertex colours of the "
                "object's model"
            },
        )
        polygons = (
            ArrayBlock(child=Nfs4Polygon(), length=_object_header_field('num_polygons')),
            {'description': 'Polygons of this object'},
        )


class Nfs4XObjChunk(CompoundBlock):
    def __init__(self, length, **kwargs):
        super().__init__(
            fields=[
                ('object_headers', ArrayBlock(child=Nfs4XObjHeader(), length=length), {}),
                (
                    'objects',
                    ArrayBlock(child=Nfs4ExtraObject(), length=lambda ctx: len(ctx.data('object_headers'))),
                    {},
                ),
            ],
            inline_description='A group of extra (out-of-terrain) objects: e.g. billboards, animated '
            'objects, physics props',
            **kwargs,
        )


class Nfs4TrkBlock(DeclarativeCompoundBlock):
    block_description = (
        'Track block body: terrain vertices and polygons at 3 levels of detail, plus '
        'objects placed in this segment of the track. All array sizes come from the '
        '[Nfs4TrkBlockHeader](#nfs4trkblockheader) with the same index. nfs4.exe draws a block (0x437770) at '
        'one level of detail by the distance (LOD table 0x5aef48: chunks 4 + 5 near, 2 + 3, 0 + 1 up to 600 '
        'units), and at every level the object chunks 7, 8, 9 and 10 (10 not at night (0x7c4cf8) or with '
        'weather (0x7c4cfc)); the `lanes` only at the near level, then the extra object chunks 0, 1, 2 and 3 '
        '(3 not at night or with weather)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        vertices = (
            ArrayBlock(child=Point3D(child=DecimalBlock(length=4)), length=_block_header_field('num_vertices')),
            {
                'description': 'Vertices, global coordinates in file units (see [Nfs4FrdMap](#nfs4frdmap)): the '
                'block objects first, then the terrain, then the lanes (see `num_vertices` of the header)'
            },
        )
        vertex_shading = (
            ArrayBlock(child=IntegerBlock(length=4, is_signed=False), length=lambda ctx: len(ctx.data('vertices'))),
            {
                'description': 'Per-vertex shading colour 0xAARRGGBB (alpha 0xFF in every NFS4 track), one item per '
                "vertex. nfs4.exe draws texel x colour: Render_TrackBlocks 0x437770 copies each vertex's shading "
                "(header `vertex_pointers[1]`, +0x74) into the transformed vertex's colour (+0x10) before drawing the "
                'terrain polygon chunks and the block object chunks; the Direct3D driver d3da.dll (THRASH_setstate, '
                'default texture blend) sets stage 0 COLOROP D3DTOP_MODULATE of TEXTURE and DIFFUSE. At load '
                "(0x4323f0 -> 0x432230: every block's `num_vertices` values, the extra objects of the blocks and the "
                'global ones) each channel c is tinted by p, the `[light]` `AmbientRed` / `AmbientGreen` / '
                "`AmbientBlue` percentage of the track's ini (Tr_ReadIni 0x4c70a0): below 100 c * p / 100, above 100 "
                'c + (p - 100) * (255 - c) / 100 (integer divisions); 0x432560 greys it for software rendering. The '
                "export's vertex colours (OBJ `v` colours, GLB COLOR_0: RGB / 255, not linearized; `Tr.ini` for "
                '`Tr.frd`, `TrN.ini` for the night track `Trn.frd`)'
            },
        )
        polygon_vroad_data = (
            ArrayBlock(child=Nfs4PolygonVroadData(), length=_block_header_field('num_polygons')),
            {
                'description': 'Road data of the high-res track polygons (chunk 4): cell range, wall edges, surface, '
                'normal and forward vectors'
            },
        )
        xobj = (
            ArrayBlock(child=Nfs4RefExtraObject(), length=_block_header_field('num_xobj/num')),
            {'description': 'References to extra objects placed in this block'},
        )
        xobj2 = (
            ArrayBlock(child=Nfs4RefExtraObject2(), length=_block_header_field('num_polyobj/num')),
            {'description': 'References to per-block objects placed in this block'},
        )
        soundsrc = (
            ArrayBlock(child=Nfs4SoundSource(), length=_block_header_field('num_soundsrc/num')),
            {'description': 'Sound sources of the block'},
        )
        lightsrc = (
            ArrayBlock(child=Nfs4LightSource(), length=_block_header_field('num_lightsrc/num')),
            {'description': 'Light sources of the block (the ambient light of the cars near them at night)'},
        )
        polygons_low_res_track = (
            ArrayBlock(child=Nfs4Polygon(), length=_block_header_field('polygon_chunk_sizes/0')),
            {'description': 'Chunk 0: low-res track polygons, the far level of detail of chunk 4'},
        )
        polygons_low_res_misc = (
            ArrayBlock(child=Nfs4Polygon(), length=_block_header_field('polygon_chunk_sizes/1')),
            {'description': 'Chunk 1: low-res misc (non-track) polygons, the far level of detail of chunk 5'},
        )
        polygons_med_res_track = (
            ArrayBlock(child=Nfs4Polygon(), length=_block_header_field('polygon_chunk_sizes/2')),
            {'description': 'Chunk 2: medium-res track polygons, the middle level of detail of chunk 4'},
        )
        polygons_med_res_misc = (
            ArrayBlock(child=Nfs4Polygon(), length=_block_header_field('polygon_chunk_sizes/3')),
            {'description': 'Chunk 3: medium-res misc (non-track) polygons, the middle level of detail of chunk 5'},
        )
        polygons_high_res_track = (
            ArrayBlock(child=Nfs4Polygon(), length=_block_header_field('polygon_chunk_sizes/4')),
            {
                'description': 'Chunk 4: high-res track polygons (the road surface: `polygon_vroad_data`). The track '
                'position search (nfs4.exe 0x439fe0) finds a point in a polygon inside all its edges 0 -> 1 .. 3 -> 0 '
                'with the corners counter-clockwise seen from above (x right, z forward): the road polygons are; the '
                'few wound the other way (walls standing on their edge, mostly not drivable) are never found'
            },
        )
        polygons_high_res_misc = (
            ArrayBlock(child=Nfs4Polygon(), length=_block_header_field('polygon_chunk_sizes/5')),
            {'description': 'Chunk 5: high-res misc (non-track) polygons'},
        )
        lanes = (
            ArrayBlock(child=Nfs4Polygon(), length=_block_header_field('polygon_chunk_sizes/6')),
            {
                'description': 'Chunk 6: the lane markings, drawn on the road at the highest level of detail only '
                '(0x437770), without depth writes (render flag 0x80), after the opaque polygons from back to front. '
                'Their `texture` 0x800 + n is slot 0x800 + n of the texture table: `lin<n>` of `Data/GameArt/SFX.FSH` '
                '(Sfx_LoadTextures 0x533a80)'
            },
        )
        polygons_objects_0 = (
            ArrayBlock(child=Nfs4Polygon(), length=_block_header_field('polygon_chunk_sizes/7')),
            {
                'description': 'Chunk 7: polygons of the block objects (buildings, bridges, signs...), drawn at '
                'every level of detail (nfs4.exe 0x437770). Vertices are the first `num_vertices_obj` of the block'
            },
        )
        polygons_objects_1 = (
            ArrayBlock(child=Nfs4Polygon(), length=_block_header_field('polygon_chunk_sizes/8')),
            {'description': 'Chunk 8: polygons of the block objects, as chunk 7'},
        )
        polygons_objects_2 = (
            ArrayBlock(child=Nfs4Polygon(), length=_block_header_field('polygon_chunk_sizes/9')),
            {'description': 'Chunk 9: polygons of the block objects, as chunk 7'},
        )
        polygons_objects_3 = (
            ArrayBlock(child=Nfs4Polygon(), length=_block_header_field('polygon_chunk_sizes/10')),
            {
                'description': 'Chunk 10: polygons of the block objects, as chunk 7, but not drawn at night '
                '(0x7c4cf8) or with weather (0x7c4cfc) (nfs4.exe 0x437770)'
            },
        )
        extra_objects_0 = (
            Nfs4XObjChunk(length=_block_header_chunk_count(0)),
            {
                'description': 'Extra objects chunk #0 of this block. Amount of objects is '
                '`object_chunk_counts[0].num` of the block header'
            },
        )
        extra_objects_1 = (
            Nfs4XObjChunk(length=_block_header_chunk_count(1)),
            {
                'description': 'Extra objects chunk #1 of this block. Amount of objects is '
                '`object_chunk_counts[1].num` of the block header'
            },
        )
        extra_objects_2 = (
            Nfs4XObjChunk(length=_block_header_chunk_count(2)),
            {
                'description': 'Extra objects chunk #2 of this block. Amount of objects is '
                '`object_chunk_counts[2].num` of the block header'
            },
        )
        extra_objects_3 = (
            Nfs4XObjChunk(length=_block_header_chunk_count(3)),
            {
                'description': 'Extra objects chunk #3 of this block, not drawn at night or with weather (nfs4.exe '
                '0x437770). Amount of objects is `object_chunk_counts[3].num` of the block header'
            },
        )


class Nfs4FrdMap(DeclarativeCompoundBlock, Nfs4TrackSpatialEditable):
    block_description = (
        'Main track file (NFS4 High Stakes). The track is split into blocks (segments): '
        'block headers with all counts come first, then block bodies with vertices, '
        'polygons at 3 levels of detail and objects. Polygon textures index the track '
        'QFS archive (<track>0.QFS), skipping its mirrored texture copies; UV-s are not stored, texture orientation '
        'is defined by polygon flags. Units: nfs4.exe simulates the file units as meters (m/s, gravity 9.81) '
        'with real-size cars, but EA made the tracks 1 / 1.3 of their real size: the nine tracks NFS4 shares '
        'with NFS3 are exactly the NFS3 ones / 1.3 (Hometown: 4393 / 5713 along the block positions) and every '
        'NFS4 track lays its slices 4.61 apart (6.0 / 1.3, as TNFS and NFS3 do in meters). The converter exports '
        'tracks in meters: every position and distance of the file x 1.3 (`NFS4_TRACK_SCALE`). Cars are not '
        'scaled: their FCE models have real sizes in both games'
    )
    serializer = 'Nfs4FrdMapSerializer'

    @property
    def schema(self):
        return {**super().schema, 'spatial_edit': NFS4_SPATIAL_EDIT_KINDS}

    class Fields(DeclarativeCompoundBlock.Fields):
        unk = (
            BytesBlock(length=28),
            {
                'description': 'Unknown header, not read by nfs4.exe (the FRD loader 0x4327b0 reads only '
                '`num_blocks` and `num_vroad` of the first 36 bytes)',
                'is_unknown': True,
            },
        )
        num_blocks = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=lambda ctx: len(ctx.data('blocks_headers')) - 1),
            {'description': 'Number of the last track block: the number of blocks - 1'},
        )
        num_vroad = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('vroad')),
            {'description': 'Number of virtual road records: the number of track slices'},
        )
        vroad = (
            ArrayBlock(child=Nfs4VRoadBlock(), length='num_vroad'),
            {
                'description': 'Virtual road: one record per track slice, 8 slices per block (`num_slices` of the '
                'block headers). heights.sim, spdFA.bin and spdRA.bin have one value per record'
            },
        )
        blocks_headers = (
            ArrayBlock(child=Nfs4TrkBlockHeader(), length=lambda ctx: ctx.data('num_blocks') + 1),
            {
                'description': 'Metadata for every track block, incl. the counts used to size '
                'the corresponding entry of `blocks`'
            },
        )
        blocks = (
            ArrayBlock(child=Nfs4TrkBlock(), length=lambda ctx: ctx.data('num_blocks') + 1),
            {'description': 'Track block geometry and extra data'},
        )
        num_global_objects_0 = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('global_objects_0/object_headers')),
            {'usage': 'io,doc', 'description': 'Amount of objects in `global_objects_0`'},
        )
        global_objects_0 = (
            Nfs4XObjChunk(length=lambda ctx: ctx.parent.data('num_global_objects_0')),
            {'description': 'Extra objects not attached to any track block'},
        )
        num_global_objects_1 = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('global_objects_1/object_headers')),
            {'usage': 'io,doc', 'description': 'Amount of objects in `global_objects_1`'},
        )
        global_objects_1 = (
            Nfs4XObjChunk(length=lambda ctx: ctx.parent.data('num_global_objects_1')),
            {'description': 'Extra objects not attached to any track block. Special/physics props (type 6) live here'},
        )


class Nfs4HeightsSim(DeclarativeCompoundBlock):
    block_description = (
        'Ceiling heights of the track slices (Data/Tracks/<track>/heights.sim, loaded by '
        'nfs4.exe 0x439c10): one float per `vroad` record of the FRD ([Nfs4VRoadBlock](#nfs4vroadblock)), the '
        'file is 4 bytes per slice in every NFS4 track. Without the file the game uses 10.0 for every slice'
    )
    serializer = 'JsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        heights = (
            ArrayBlock(
                child=DecimalBlock(length=4),
                byte_length=(REMAINING, 'file size'),
            ),
            {
                'description': 'Ceiling height above the ground of each slice in meters, used where the car is '
                'covered (polygon surface bit 0x20, or side type 2 of its slice): a car higher than the slice centre '
                '+ this hits the plane of the reversed road normal there (newton, nfs4.exe 0x4f5fd0). 3.27..25.96 in '
                'the NFS4 tracks'
            },
        )


def _spd_num_slices(size: int) -> int:
    """Slices of a speed file of `size` bytes: size = ceil(n / 2) + 5 n"""
    return 2 * size // 11


def is_nfs4_speed_file_size(size: int) -> bool:
    n = _spd_num_slices(size)
    return n > 0 and (n + 1) // 2 + 5 * n == size


class Nfs4SpeedFile(DeclarativeCompoundBlock, Nfs4SpeedFileSpatialEditable):
    block_description = (
        'AI line of the track (Data/Tracks/<track>/spdFA.bin forward, spdRA.bin reversed '
        'track; any case on disk), loaded by nfs4.exe 0x41c360 (0x41c4c0 picks the file): three arrays over the '
        'n track slices (`vroad` records of the FRD), the file is ceil(n / 2) + 5 n bytes in every NFS4 track. A '
        'shorter file is "Invalid speed file in track": the game then makes the AI line offsets itself from the '
        '(missing) lanes, 0x41c550 / 0x41e0d0; without the file it uses speed 64, lane 7 and offset 0. France also '
        'has a `spdB.bin` of the same layout that nfs4.exe does not load'
    )
    serializer = 'JsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        speeds = (
            ArrayBlock(
                child=IntegerBlock(length=1, is_signed=False),
                length=(
                    lambda ctx: (_spd_num_slices(ctx.read_bytes_remaining) + 1) // 2,
                    'ceil(n / 2), n = 2 x file size // 11',
                ),
            ),
            {
                'description': 'AI target speed, one byte per two slices (slice s reads byte s / 2; nfs4.exe '
                '0x41c500), in m/s by its uses (the AI and the unused driving aid 0x4fd580 compare it with the car '
                "speed; 0x41d3c0 keeps the track's highest). 17..119 in the NFS4 tracks (one 254 in Summit's spdRA)"
            },
        )
        lanes = (
            ArrayBlock(
                child=SubByteCompoundBlock(
                    length=1,
                    schema=[
                        (4, 'lane', 'number', [], 'AI lane (nfs4.exe 0x41c550)'),
                        (4, 'unk', 'number', [], '0 in every NFS4 file; not read'),
                    ],
                ),
                length=(lambda ctx: ctx.read_bytes_remaining // 5, 'n'),
            ),
            {
                'description': 'A byte per slice: the high 4 bits are the AI lane of the slice (nfs4.exe 0x41c550, 7 '
                'without the file; 1..10 in the NFS4 tracks), lanes numbered as in [Nfs4VRoadBlock](#nfs4vroadblock) '
                '(6 and 7 either side of the centre). When the file is short the game makes `line_offsets` from them '
                '(0x41e0d0: the lane centre, (lane - 6) x left lane width - width / 2 or (lane - 7) x right width + '
                'width / 2, kept 2 m inside the walls). The low 4 bits are 0 and not read'
            },
        )
        line_offsets = (
            ArrayBlock(child=DecimalBlock(length=4), length=(lambda ctx: len(ctx.data('lanes')), 'n')),
            {
                'description': 'Lateral offset of the AI line from the slice centre in meters (along the `right` '
                'vector of the vroad record), a float per slice (nfs4.exe 0x41c590, 0 without the file): read by the '
                'AI cars and by the car reset when no lane of the slice is free (0x448c20)'
            },
        )
