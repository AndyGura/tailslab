from typing import List

from library.context import ReadContext, WriteContext
from library.linked_files import LinkedFile
from library.read_blocks import (
    REMAINING,
    DeclarativeCompoundBlock,
    IntegerBlock,
    UTF8Block,
    BytesBlock,
    ArrayBlock,
    FixedPointBlock,
    Padding,
    CountOf,
    OwnSize,
    ItemOffsetsOf,
)
from library.read_blocks.archives import pack_items_at_offsets, read_items_at_offsets
from library.read_blocks.misc.value_validators import Eq
from resources.eac.fields.misc import Point3D
from resources.eac.maps.nfs_common import (
    ColPolygon,
    ColExtraBlock,
    CollisionExtraDataRecord,
    TexturesMapExtraDataRecord,
)
from resources.eac.maps.nfs2_spatial import NFS2_TRACK_SPATIAL_EDIT_KINDS, Nfs2TrackSpatialEditable


class TrkBlock(DeclarativeCompoundBlock):
    block_description = (
        'Track block (NFS2, NFS2 SE): a segment of the track (8 slices of the COL '
        'collision data) with its terrain at 3 levels of detail and extrablocks (props, road lines, road vectors '
        'etc.). Vertex coordinates are relative to the block position, defined in `block_positions` of the '
        'track file. The polygon records after the vertices are 6 consecutive sets, a main and an extra set '
        '(rails, fences) per level of detail: `low_polygons`, `low_extra_polygons`, `medium_polygons`, '
        '`medium_extra_polygons`, `high_polygons` (also the road surface of the physics), '
        '`high_extra_polygons` (the NFS2 SE slot loader 0x437420 sets their pointers one after the other, '
        'slot +0x484..+0x498). The block drawing (0x4361a0) picks the level by distance (0x437ee0: 2 the '
        'nearest, 0 the farthest) and draws its main set, then its extra set. NFS2 SE keeps the raw block '
        'bytes in memory (track reader nfs2sen.exe 0x461b00..)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        block_size = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=OwnSize()),
            {'description': 'Block size in bytes'},
        )
        block_size_2 = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=OwnSize()),
            {'description': 'Block size in bytes (duplicated)'},
        )
        num_extrablocks = (IntegerBlock(length=2, is_signed=False), {'description': 'Number of extrablocks'})
        first_slice = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': "Index of the block's first slice (track collision spline point) in the "
                '`collision_data` extrablock of the COL file: `block_idx` * 8 in every NFS2 and NFS2 SE track. '
                'NFS2 SE reads it as a signed 16-bit value (nfs2sen.exe 0x461b30)'
            },
        )
        block_idx = (IntegerBlock(length=4, is_signed=False), {'description': 'Block index (serial number)'})
        bounds = (
            ArrayBlock(child=Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)), length=4),
            {'description': 'Block bounding rectangle'},
        )
        extrablocks_offset = (
            IntegerBlock(length=4, is_signed=False),
            {'description': 'An offset to "extrablock_offsets" block from here'},
        )
        nv8 = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Number of stick-to-next vertices: vertices shared with the next block, stored '
                'relative to the position of the next block. Every level of detail uses them'
            },
        )
        nv4 = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Number of own vertices of the low level of detail: `low_polygons` and '
                "`low_extra_polygons` use the vertices below nv8 + nv4 (vertex count of level 0 in nfs2sen.exe's "
                'level table 0x4c515c; a few polygons of the NFS2 tracks use one or more past it, none in NFS2 SE)'
            },
        )
        nv2 = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Number of own vertices of the medium level of detail: `medium_polygons` and '
                '`medium_extra_polygons` use the vertices below nv8 + nv2 (level 1 of the table 0x4c515c)'
            },
        )
        nv1 = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Number of own vertices of the high level of detail: `high_polygons` and '
                '`high_extra_polygons` use every vertex (level 2 of the table 0x4c515c). The vertices of lower '
                'levels come first: nv4 <= nv2 <= nv1'
            },
        )
        num_low_polygons = (
            IntegerBlock(length=2, is_signed=False),
            {'description': 'Number of polygons in `low_polygons` (polygon set 0)'},
        )
        num_low_extra_polygons = (
            IntegerBlock(length=2, is_signed=False),
            {'description': 'Number of polygons in `low_extra_polygons` (polygon set 1)'},
        )
        num_medium_polygons = (
            IntegerBlock(length=2, is_signed=False),
            {'description': 'Number of polygons in `medium_polygons` (polygon set 2)'},
        )
        num_medium_extra_polygons = (
            IntegerBlock(length=2, is_signed=False),
            {'description': 'Number of polygons in `medium_extra_polygons` (polygon set 3)'},
        )
        num_high_polygons = (
            IntegerBlock(length=2, is_signed=False),
            {'description': 'Number of polygons in `high_polygons` (polygon set 4)'},
        )
        num_high_extra_polygons = (
            IntegerBlock(length=2, is_signed=False),
            {
                'description': 'Number of polygons in `high_extra_polygons` (polygon set 5; 0..16 in the NFS2 and '
                'NFS2 SE tracks)'
            },
        )
        vertices = (
            ArrayBlock(
                child=Point3D(child=FixedPointBlock(length=2, fraction_bits=8, is_signed=True)),
                length=lambda ctx: ctx.data('nv8') + ctx.data('nv1'),
            ),
            {
                'description': 'Vertices. The first nv8 items are relative to the position of the next block '
                '(`block_positions[block_idx + 1]`, or of block 0 for the last block), the '
                'remaining nv1 items are relative to the position of this block'
            },
        )
        low_polygons = (
            ArrayBlock(child=ColPolygon(), length='num_low_polygons'),
            {
                'description': 'Polygon set 0: the terrain of the low level of detail (level 0, the farthest blocks), '
                'drawn with `low_extra_polygons` (block drawing nfs2sen.exe 0x4361a0: set 2 * level, then set 2 * '
                'level + 1, through BWorld_AddTrackPolys 0x436ba0). Vertex indexes point to `vertices`, below nv8 '
                '+ nv4 (see `nv4`)'
            },
        )
        low_extra_polygons = (
            ArrayBlock(child=ColPolygon(), length='num_low_extra_polygons'),
            {
                'description': 'Polygon set 1: what the low level of detail draws over its terrain: guard rails, '
                'trusses, fences (textures such as RGRA, TRUS, FENC), about a tenth of `low_polygons`. Vertex '
                'indexes below nv8 + nv4'
            },
        )
        medium_polygons = (
            ArrayBlock(child=ColPolygon(), length='num_medium_polygons'),
            {
                'description': 'Polygon set 2: the terrain of the medium level of detail (level 1), twice as many '
                'polygons as `low_polygons`, drawn with `medium_extra_polygons`. Vertex indexes below nv8 + nv2'
            },
        )
        medium_extra_polygons = (
            ArrayBlock(child=ColPolygon(), length='num_medium_extra_polygons'),
            {
                'description': 'Polygon set 3: rails, trusses and fences of the medium level of detail, like '
                '`low_extra_polygons`. Vertex indexes below nv8 + nv2'
            },
        )
        high_polygons = (
            ArrayBlock(child=ColPolygon(), length='num_high_polygons'),
            {
                'description': 'Polygon set 4: the terrain of the high level of detail (level 2, the nearest '
                'blocks, full detail), twice as many polygons as `medium_polygons`, drawn with '
                '`high_extra_polygons` and the road lines of the `road_lines` extrablock (0x436d70). It is also the road '
                'surface the physics searches for the polygon under a car (NFS2 SE: nfs2sen.exe 0x4384c0): '
                '`median_polygons` records point to runs of them per slice, `polygon_map` has one record per '
                'polygon of this set (road vector and surface). Vertex indexes point to `vertices`, so indexes '
                'below nv8 are vertices of the next block'
            },
        )
        high_extra_polygons = (
            ArrayBlock(child=ColPolygon(), length='num_high_extra_polygons'),
            {
                'description': 'Polygon set 5: rails, trusses and fences of the high level of detail, like '
                '`low_extra_polygons`'
            },
        )
        padding = (
            Padding(to=(lambda ctx: 64 + ctx.data('extrablocks_offset'), 'extrablocks_offset + 64')),
            {
                'description': '0 or 2 bytes up to `extrablock_offsets`. In NFS2 SE zeros, which align '
                '`extrablock_offsets` to 4 bytes from the block start; some NFS2 blocks have other bytes here'
            },
        )
        extrablock_offsets = (
            ArrayBlock(child=IntegerBlock(length=4, is_signed=False), length='num_extrablocks'),
            {'description': 'Offset to each of the extrablocks'},
        )
        extrablocks = (
            ArrayBlock(length=(0, 'num_extrablocks'), child=ColExtraBlock()),
            {
                'description': 'Extrablocks of the block. Typically: polygon_map, block_numbers, '
                'prop_descriptions + props_18 (props placed in this block), median_polygons, '
                'road_vectors, road_lines. The NFS2 SE slot loader (nfs2sen.exe 0x437420) looks up the types 5, 6, 7, '
                '8, 10, 11, 13, 17, 18 and 19',
                'usage': 'ui',
            },
        )
        extrablocks_bytes = (
            BytesBlock(length=lambda ctx: ctx.data('block_size') - ctx.local_buffer_pos),
            {
                'description': 'A part of block, where extrablocks data is located. Offsets to the entries '
                'are defined in `extrablock_offsets` block. Item type:'
                '<br/>- [ColExtraBlock](#colextrablock)',
                'usage': 'io,doc',
            },
        )

    def read(self, ctx: ReadContext, name: str = '', read_bytes_amount=None):
        data = super().read(ctx, name, read_bytes_amount)
        self_ctx = ctx.get_or_create_child(name, self, read_bytes_amount, data)
        array_ctx = self_ctx.get_or_create_child('extrablocks', self, read_bytes_amount, data)
        child = self.field_blocks_map['extrablocks'].child
        data['extrablocks'] = read_items_at_offsets(
            array_ctx, child, data['extrablock_offsets'], self_ctx.read_start_offset
        )
        return data

    def write(self, data, ctx: WriteContext = None, name: str = '') -> bytes:
        # the extrablocks as edited, in place of the bytes read (offsets from the block start)
        extrablocks = data['extrablocks']
        written = {**data, 'num_extrablocks': len(extrablocks), 'extrablock_offsets': [0] * len(extrablocks)}
        raw, offsets = pack_items_at_offsets(
            self.field_blocks_map['extrablocks'].child,
            extrablocks,
            data['extrablock_offsets'],
            data['extrablocks_bytes'],
            self.offset_to_child_when_packed(data, 'extrablocks_bytes'),
            self.offset_to_child_when_packed(written, 'extrablocks_bytes'),
        )
        return super().write({**written, 'extrablock_offsets': offsets, 'extrablocks_bytes': raw}, ctx, name)


class TrkSuperBlock(DeclarativeCompoundBlock):
    block_description = 'A group of up to 8 consecutive track blocks'

    class Fields(DeclarativeCompoundBlock.Fields):
        block_size = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=OwnSize()),
            {'description': 'Superblock size in bytes'},
        )
        num_blocks = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('blocks')),
            {'description': 'Number of blocks in this superblock. Usually 8 or less in the last superblock'},
        )
        unk = (IntegerBlock(length=4), {'is_unknown': True})
        block_offsets = (
            ArrayBlock(
                child=IntegerBlock(length=4, is_signed=False),
                length='num_blocks',
                programmatic_value=ItemOffsetsOf('blocks'),
            ),
            {'description': 'Offset to each of the blocks from the superblock start'},
        )
        blocks = (ArrayBlock(child=TrkBlock(), length='num_blocks'), {'description': 'Blocks'})


def _nfs2_speeds_files(id: str, patterns) -> List[str]:
    """The files of GAMEDATA/TRACKS/SPEEDS (next to the folder of the track) named by `patterns(track file name)`"""
    import os

    from library.utils import path_join
    from library.utils.file_utils import find_files_case_insensitive
    from library.utils.id import id_to_path

    path = id_to_path(id)
    folder = path_join(os.path.dirname(os.path.dirname(path)) or '.', 'SPEEDS')
    track = os.path.splitext(os.path.basename(path))[0]
    return find_files_case_insensitive([path_join(folder, x) for x in patterns(track)])


# The AI files of a track the GUI's track editor shows and edits with the slices (the arcade ones by default; the
# simulation and backward ones offered)
NFS2_AI_SPEEDS = LinkedFile(
    'nfs2_ai_speeds',
    'AI speeds',
    "`SPEEDS/<track>.QAS` (arcade; .QPS simulation, B: backward): the AI racers' target speed of every two slices",
    lambda id: _nfs2_speeds_files(id, lambda t: [f'{t}.QAS', f'{t}.ASP']),
    offer=lambda id: _nfs2_speeds_files(id, lambda t: [f'{t}*.Q?S', f'{t}*.?SP']),
    formats=('Nfs2AiSpeeds', 'EacCompressedBlock'),
)
NFS2_AI_LANES = LinkedFile(
    'nfs2_ai_lanes',
    'AI lanes',
    '`SPEEDS/<track>.QAL` (arcade; .QPL simulation, B: backward): the lane the AI racers prefer at every slice',
    lambda id: _nfs2_speeds_files(id, lambda t: [f'{t}.QAL', f'{t}.ALN']),
    offer=lambda id: _nfs2_speeds_files(id, lambda t: [f'{t}*.Q?L', f'{t}*.?LN']),
    formats=('Nfs2AiLanes', 'EacCompressedBlock'),
)


class TrkMap(DeclarativeCompoundBlock, Nfs2TrackSpatialEditable):
    block_description = (
        'Main track file. The track is split into blocks (segments), grouped by 8 into '
        'superblocks. Each block has a terrain mesh at 3 resolutions and extrablocks '
        'with props. Polygon texture values index the textures_map extrablock of the '
        'accompanying COL file, which points to images in <track>0.QFS'
    )
    serializer = 'TrkMapSerializer'
    # the GUI's track editor reads them (not the export)
    linked_files = [NFS2_AI_SPEEDS, NFS2_AI_LANES]

    @property
    def schema(self):
        return {
            **super().schema,
            'spatial_edit': NFS2_TRACK_SPATIAL_EDIT_KINDS,
            # the records of the linked files the GUI's track editor shows (their fields' descriptions)
            'linked_schemas': {
                'col_slice': CollisionExtraDataRecord().schema,
                'col_texture': TexturesMapExtraDataRecord().schema,
                'ai_speed': Nfs2AiSpeedRecord().schema,
                'ai_lanes': Nfs2AiLanes().schema,
            },
        }

    class Fields(DeclarativeCompoundBlock.Fields):
        resource_id = (UTF8Block(length=4, value_validator=Eq('TRAC')), {'description': 'Resource ID'})
        unk0 = (BytesBlock(length=20), {'is_unknown': True})
        num_superblocks = (
            IntegerBlock(length=4, is_signed=False, programmatic_value=CountOf('superblock_offsets')),
            {'description': 'Number of superblocks (nsblk)'},
        )
        num_blocks = (IntegerBlock(length=4, is_signed=False), {'description': 'Number of blocks (nblk)'})
        superblock_offsets = (
            ArrayBlock(
                child=IntegerBlock(length=4, is_signed=False),
                length='num_superblocks',
                programmatic_value=ItemOffsetsOf('superblocks'),
            ),
            {'description': 'Offset to each of the superblocks from the file start'},
        )
        block_positions = (
            ArrayBlock(
                child=Point3D(child=FixedPointBlock(length=4, fraction_bits=16, is_signed=True)), length='num_blocks'
            ),
            {
                'description': 'Positions of blocks in the world: a point on the road at the start of each '
                'block. Block vertices are relative to these points, and all positions '
                'together form the track path (closed loop)'
            },
        )
        skip_bytes = (
            Padding(to=('superblock_offsets/0', 'superblock_offsets[0]')),
            {'description': 'Useless padding'},
        )
        superblocks = (
            ArrayBlock(child=TrkSuperBlock(), length='num_superblocks'),
            {'description': 'Superblocks'},
        )


# NFS2 / NFS2 SE AI speeds and lanes files of GAMEDATA/TRACKS/SPEEDS: raw name -> packed name. nfs2sen.exe loads the
# packed ones (AiSpeeds_Load 0x42f120: TR<nn>.QAS / .QAL in arcade and Wild, .QPS / .QPL in simulation, TR<nn>B.* for a
# backward race), the raw ones are the same bytes without compression (not every one is on the disc, TR04's differ)
NFS2_AI_SPEEDS_FILES = {'ASP': 'QAS', 'PSP': 'QPS'}
NFS2_AI_LANES_FILES = {'ALN': 'QAL', 'PLN': 'QPL'}


def nfs2_ai_track_file_kind(name: str) -> str | None:
    """'speeds' or 'lanes' for the name of an NFS2 / NFS2 SE AI speeds or lanes file (`TR<nn>[B].<ext>`, any case):
    a raw one (ASP, PSP / ALN, PLN), or the data of a packed one (`<name>.QAS__uncompressed` ...); None otherwise"""
    upper = name.upper()
    packed = upper.endswith('__UNCOMPRESSED')
    if packed:
        upper = upper[: -len('__UNCOMPRESSED')]
    base, _, ext = upper.rpartition('.')
    if not (len(base) in (4, 5) and base.startswith('TR') and base[2:4].isdigit() and base[4:] in ('', 'B')):
        return None
    for kind, files in (('speeds', NFS2_AI_SPEEDS_FILES), ('lanes', NFS2_AI_LANES_FILES)):
        if ext in (files.values() if packed else files.keys()):
            return kind
    return None


class Nfs2AiSpeedRecord(DeclarativeCompoundBlock):
    block_description = 'AI target speed of two track slices (NFS2, NFS2 SE speeds files), 2 bytes'

    class Fields(DeclarativeCompoundBlock.Fields):
        speed = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'AI target speed of slices 2i and 2i + 1 in m/s: nfs2sen.exe reads byte (slice / 2) * 2 '
                "`<< 16` (16.16): the AI racers' target speed (AI_RacerSpeed 0x427010, AI_SkillFactor 0x427350), "
                "0.4 of it the traffic's (AI_TargetSpeed 0x427800); Wild's slides of the human cars compare 0.9 of "
                'it with the car (Physics_Wild 0x4520e0). 50 m/s without the file (0x42f0a0). 1..126 in the records the '
                'game reads of the NFS2 and NFS2 SE files (the unread last record of an even slice count: 0..255)',
            },
        )
        unk = (
            IntegerBlock(length=1, is_signed=False),
            {
                'description': 'Never read by nfs2sen.exe (every read takes the even byte), not written by its '
                'default fill (0x42f0a0). 1 in the forward files of the NFS2 and NFS2 SE tracks (but the unread '
                'last records of TR07: 255, TR08: 0), TR04.QAS aside; other values, which look like leftovers of '
                'other data, in TR04.QAS and in the backward files',
                'is_unknown': True,
            },
        )


class Nfs2AiSpeeds(DeclarativeCompoundBlock):
    block_description = (
        'AI target speeds of the track slices (NFS2, NFS2 SE GAMEDATA/TRACKS/SPEEDS/TR<nn>.ASP (arcade), .PSP '
        '(simulation); TR<nn>.QAS / .QPS the same RefPack or QFS3 packed, which nfs2sen.exe loads, AiSpeeds_Load '
        '0x42f120, into 0x4c4cf4: .QPS in the simulation style, .QAS in the others, as the lanes files). TR<nn>B.* are the backward versions, loaded instead of TR<nn>.* when the track '
        'is driven backward (GameSetup `backward`; the name built with "%sTr%02d%s.%s" and "b"). One record per two slices of the COL collision_data ([CollisionExtraDataRecord]'
        '(#collisionextradatarecord)): (n / 2) * 2 + 2 bytes for n slices (integer division), the size the game '
        'allocates when the file is missing; for an even n the last record is never read'
    )
    serializer = 'JsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        speeds = (
            ArrayBlock(child=Nfs2AiSpeedRecord(), byte_length=(REMAINING, 'file size')),
            {'description': 'Record i: the speed of slices 2i and 2i + 1'},
        )


class Nfs2AiLanes(DeclarativeCompoundBlock):
    block_description = (
        'Lanes the AI racers prefer per track slice (NFS2, NFS2 SE GAMEDATA/TRACKS/SPEEDS/TR<nn>.ALN (arcade), .PLN '
        '(simulation); TR<nn>.QAL / .QPL the same QFS3 packed, which nfs2sen.exe loads, AiSpeeds_Load 0x42f120, '
        'into 0x4c4cf8: .QPL in the simulation style (g_gs_style 0), .QAL in the others (arcade 1; AiSpeeds_Init '
        '0x42f070, the extensions stored one letter lower at 0x4c4cfc, "pok" / "p`k"); the raw copies are not read). '
        "TR02.QAL is all 0: in TR02's arcade races the racers vote for no lane. TR<nn>B.* are the backward "
        'versions, loaded instead of TR<nn>.* when the track is driven backward (GameSetup `backward`; the name built with "%sTr%02d%s.%s" and "b"). One byte per slice of the COL collision_data '
        '([CollisionExtraDataRecord](#collisionextradatarecord)), all 0 without the file (0x42f0f0)'
    )
    serializer = 'JsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        lanes = (
            ArrayBlock(child=IntegerBlock(length=1, is_signed=False), byte_length=(REMAINING, 'file size')),
            {
                'description': "A lane number per slice, the game's lane numbering: 0..6 the lanes left of the slice "
                'line (6 the nearest), 7..13 those right of it (7 the nearest); 0 = no preference (the vote is '
                'skipped, lane 0 cannot be asked for). An AI racer votes for the lane of the slice speed x 0.3 / '
                '65536 slices ahead (behind in a backward race) (AI_VoteFileLane 0x42a9d0): left, stay or right of '
                'its own lane. 0..13 and 16 (TR08.QPL) in the '
                'NFS2 and NFS2 SE files',
            },
        )
