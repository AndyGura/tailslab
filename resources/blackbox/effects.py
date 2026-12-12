"""The particle emitter library of NFS Underground's and NFS Underground 2's GLOBAL/GLOBALB: emitter definitions (chunk
0x35021) and their instances (0x35020), the car effects (nitrous flames, the NOS purge, glass) among them. Field
meanings from Speed1.exe (spawn 0x402d30, update 0x403a60, draw 0x404110) and speed2.exe (loader 0x491c70, spawn
0x491e50, update 0x492e10, draw 0x48bdf0); research notes in nfs-web `decomp/nfsu/port-work/cars-nos-damage.md`,
`decomp/nfsu2/port-work/cars-nos-damage.md`"""

import struct

from library.read_blocks import ArrayBlock, BytesBlock, CountOf, DeclarativeCompoundBlock, DecimalBlock, IntegerBlock
from library.read_blocks.misc.value_validators import Eq
from library.read_blocks.strings import UTF8Block
from resources.blackbox.chunks import ChunkBlock, peek_bytes, peek_chunk_length

# "a range": the value v x (1 - f x rand), between v (1 - f) and v
_RANGE = ', its random fraction f (the value is v x (1 - f x rand): between v (1 - f) and v)'


def _floats(count: int) -> ArrayBlock:
    return ArrayBlock(child=DecimalBlock(length=4), length=count)


def _is_nfsu2_layout(ctx) -> bool:
    """Whether the emitter definitions chunk at the buffer position has NFSU2's layout: the same version and record size
    in both games (and NFSU2's location bundles have no instances after it), so the layout whose records have more
    plausible values wins: a life of 0..60 s, its random fraction and the speed's in 0..1 (NFSU's at +0x38, NFSU2's 4
    bytes further)"""
    start = ctx.buffer.tell()
    payload = peek_bytes(ctx, 8 + peek_chunk_length(ctx), start)[8:]
    pos = 0
    while pos < len(payload) and payload[pos] == 0x11 and (start + 8 + pos) % 16:
        pos += 1
    if pos + 16 > len(payload):
        return False
    count = int.from_bytes(payload[pos + 12 : pos + 16], 'little')

    def plausible(shift: int) -> int:
        found = 0
        for k in range(count):
            at = pos + 16 + k * 0x220 + 0x38 + shift
            if at + 16 > len(payload):
                break
            life, life_fraction, speed, speed_fraction = struct.unpack_from('<4f', payload, at)
            found += 0 < life <= 60 and 0 <= life_fraction <= 1 and 0 <= speed_fraction <= 1 and speed >= 0
        return found

    return plausible(4) > plausible(0)


class _EmitterDefinitionHead(DeclarativeCompoundBlock):
    class Fields(DeclarativeCompoundBlock.Fields):
        list_links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slot (the list of the loaded definitions), leftovers'},
        )
        name_hash = (IntegerBlock(length=4), {'description': '`bin_hash` of `name`'})
        texture_hash = (IntegerBlock(length=4), {'description': '`bin_hash` of `texture_name`'})
        group_hash = (
            IntegerBlock(length=4),
            {'description': '`bin_hash` of `group_name`: the car effects fire the emitters of their group'},
        )
        texture_pointer = (IntegerBlock(length=4), {'description': 'Run time slot (the texture, found at load)'})
        circle = (
            IntegerBlock(length=1),
            {
                'description': "Emission direction: 0 along the emitter's Z axis, turned by random angles of +-"
                '`spread` / 2 about X, Y and Z; else in any direction around Z (a ring), turned by +- `spread` / 2'
            },
        )
        atlas_columns_log2 = (IntegerBlock(length=1), {'description': 'The texture atlas has 2^n columns of frames'})
        atlas_rows_log2 = (IntegerBlock(length=1), {'description': 'The texture atlas has 2^n rows of frames'})
        frames_per_second = (
            IntegerBlock(length=1, is_signed=True),
            {'description': 'Atlas frames per second (0: a particle keeps its first frame)'},
        )
        random_frame = (IntegerBlock(length=1), {'description': '1: a random first frame, else frame 0'})
        random_spin = (
            IntegerBlock(length=1),
            {'description': "A random spin direction (the low bit of the particle's angle; rotated quads only)"},
        )
        carried = (
            IntegerBlock(length=1),
            {
                'description': "1: each update moves the particles by a random share of the car's velocity "
                '(`owner_velocity`), they go along with it; 0: that share is added to their velocity at birth'
            },
        )


class _EmitterDefinitionTail(DeclarativeCompoundBlock):
    class Fields(DeclarativeCompoundBlock.Fields):
        spawn_offset = (_floats(3), {'description': 'Centre of the spawn box, emitter axes (m)'})
        padding_0 = (BytesBlock(length=4), {'description': 'Unused'})
        spawn_box = (_floats(3), {'description': 'Size of the spawn box (m): a particle starts at a random point'})
        padding_1 = (BytesBlock(length=4), {'description': 'Unused'})
        view_distance = (
            DecimalBlock(length=4),
            {'description': 'Particles spawn only within this distance of a view (m)'},
        )
        gravity = (DecimalBlock(length=4), {'description': 'Gravity (m/s², down the world Z; negative rises)'})
        drag = (
            DecimalBlock(length=4),
            {'description': 'Quadratic drag: per axis v -= sign(v) x drag x v² x dt'},
        )
        max_pixels = (
            DecimalBlock(length=4),
            {'description': 'NFSU2: the largest billboard on screen in pixels (0: 512); NFSU: unused'},
        )
        key_times = (
            _floats(4),
            {'description': "The times of the 4 keys x 3 (0..3), the tool's: the cubics below pass through the keys"},
        )
        color_keys = (_floats(16), {'description': "The tool's 4 colour keys RGBA (0..255): the colour cubic's"})
        size_keys = (_floats(4), {'description': "The tool's 4 size keys (m): the size cubic's"})
        spin_keys = (_floats(4), {'description': "The tool's 4 spin keys (degrees / s)"})
        color_cubic = (
            _floats(16),
            {
                'description': 'Colour of a particle of age t (1 - life left / `life`; a particle of a shorter '
                'random life starts later): (t³, t², t, 1) x these rows, columns R, G, B, A (0..255), clamped. Drawn: '
                'texel x min(1, RGB / 127.5), alpha texel x A / 255 (fx\\world.efx); NFSU2 skips alpha <= 20'
            },
        )
        size_cubic = (
            _floats(16),
            {
                'description': '(t³, t², t, 1) x these rows: column 0 the side of the camera-facing square (m), '
                'column 1 (NFSU2) the spin; the others are not read'
            },
        )
        name = (UTF8Block(length=64), {'description': 'Name, e.g. "XES_NOS_FlameA"'})
        texture_name = (
            UTF8Block(length=48),
            {
                'description': 'Texture (GLOBAL/INGAMEB.BUN; NFSU2: GLOBAL/InGameCommon.bun), its `alpha_blend_type` '
                'the blending: 0 none, 1 alpha, 2 added'
            },
        )
        group_name = (
            UTF8Block(length=48),
            {'description': 'Group: the car effect firing it (CARFX_NITRO, CARFX_NOS_BLOWOFF...)'},
        )


class NfsuEmitterDefinition(DeclarativeCompoundBlock):
    block_description = (
        'A particle emitter of NFSU (0x220 bytes, Speed1.exe): a fired effect makes 1 + rate x intensity particles per '
        'position at once, each a camera-facing textured square of the size and colour of the cubics of its age'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        head = (_EmitterDefinitionHead(), {'description': 'Names, texture atlas, emission'})
        padding_0 = (BytesBlock(length=1), {'description': 'Unused'})
        phases = (
            _floats(4),
            {'description': 'On / off times (s) of a continuous instance and their random fractions'},
        )
        rate = (DecimalBlock(length=4), {'description': 'Particles per unit of trigger (<= 0: 0.1)' + _RANGE})
        rate_fraction = (DecimalBlock(length=4), {'description': 'Random fraction of `rate`'})
        life = (DecimalBlock(length=4), {'description': 'Life (s, at most 60)' + _RANGE})
        life_fraction = (DecimalBlock(length=4), {'description': 'Random fraction of `life`'})
        speed = (DecimalBlock(length=4), {'description': 'Speed (m/s)' + _RANGE})
        speed_fraction = (DecimalBlock(length=4), {'description': 'Random fraction of `speed`'})
        angle_range = (
            DecimalBlock(length=4),
            {'description': 'Range of the random start angle (degrees; not read by the PC draw)'},
        )
        spread = (DecimalBlock(length=4), {'description': 'Direction spread (degrees)'})
        owner_velocity = (
            DecimalBlock(length=4),
            {'description': "The share of the car's velocity the particles take (0..1)" + _RANGE},
        )
        owner_velocity_fraction = (DecimalBlock(length=4), {'description': 'Random fraction of `owner_velocity`'})
        position_kind = (
            IntegerBlock(length=4),
            {
                'description': "The car's position list it is fired at: 1 the front axle's centre, 9 ENGINE, 10 the "
                'exhaust markers, 11 RADIATOR, 12..17 the windows, 20..23 the lights...'
            },
        )
        padding_1 = (BytesBlock(length=4), {'description': 'Unused'})
        tail = (_EmitterDefinitionTail(), {'description': 'Spawn box, motion, look, names'})


class Nfsu2EmitterDefinition(DeclarativeCompoundBlock):
    block_description = (
        "A particle emitter of NFSU2 (0x220 bytes, speed2.exe): NFSU's with the billboard's aspect and orientation, "
        'its fields from `phases` on 4 bytes further'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        head = (_EmitterDefinitionHead(), {'description': 'Names, texture atlas, emission'})
        aspect = (
            IntegerBlock(length=1),
            {'description': 'Billboard aspect (width, height): 0 (1, 1), 1 (1, 0.5), 2 (0.5, 1)'},
        )
        orientation = (
            IntegerBlock(length=1),
            {
                'description': '0: a camera-facing square, unrotated; else a quad rotated by its angle and spin, low '
                'nibble 0 facing the camera, 1 in the XY plane, 2 XZ, 3 YZ'
            },
        )
        always = (IntegerBlock(length=1), {'description': '1: spawns even with the particles option off'})
        padding_0 = (BytesBlock(length=2), {'description': 'Unused'})
        phases = (
            _floats(4),
            {'description': 'On / off times (s) of a continuous instance and their random fractions'},
        )
        rate = (DecimalBlock(length=4), {'description': 'Particles per unit of trigger' + _RANGE})
        rate_fraction = (DecimalBlock(length=4), {'description': 'Random fraction of `rate`'})
        life = (DecimalBlock(length=4), {'description': 'Life (s, at most 60)' + _RANGE})
        life_fraction = (DecimalBlock(length=4), {'description': 'Random fraction of `life`'})
        speed = (DecimalBlock(length=4), {'description': 'Speed (m/s)' + _RANGE})
        speed_fraction = (DecimalBlock(length=4), {'description': 'Random fraction of `speed`'})
        angle_range = (
            DecimalBlock(length=4),
            {'description': 'Range of the random start angle (degrees; rotated quads only)'},
        )
        spread = (DecimalBlock(length=4), {'description': 'Direction spread (degrees)'})
        owner_velocity = (
            DecimalBlock(length=4),
            {'description': "The share of the car's velocity the particles take (0..1)" + _RANGE},
        )
        owner_velocity_fraction = (DecimalBlock(length=4), {'description': 'Random fraction of `owner_velocity`'})
        position_kind = (
            IntegerBlock(length=4),
            {
                'description': "The car's position list it is fired at: 1 the front axle's centre, 10 the exhaust "
                "markers, 12..17 the windows, 20..23 the lights, 28 the NOS purge markers, 29 the front wheels' "
                'front edges...'
            },
        )
        tail = (_EmitterDefinitionTail(), {'description': 'Spawn box, motion, look, names'})


def _instance_fields(extra: int):
    class Fields(DeclarativeCompoundBlock.Fields):
        list_links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slot (the list of the active instances), leftovers'},
        )
        definition_hash = (IntegerBlock(length=4), {'description': "`bin_hash` of its definition's name"})
        definition_pointer = (
            IntegerBlock(length=4),
            {'description': 'Run time slot (the definition, found at load; NFSU2: its hash again in the file)'},
        )
        kind = (
            IntegerBlock(length=4),
            {'description': '3: fired by code (the car effects); 0 / 1: continuous, off / on phases; 2: off'},
        )
        run_time_slots = (
            BytesBlock(length=0x1C + extra),
            {'description': 'Run time slots (time accumulators, phase), zeros'},
        )
        matrix = (
            _floats(16),
            {
                'description': "4x4 matrix (row vectors): rows 0..2 the emitter's axes in its owner's space (a car's); "
                "row 3 where the artist placed it, replaced by the car's position"
            },
        )
        padding = (BytesBlock(length=0x10), {'description': 'Unused'})
        name = (UTF8Block(length=64), {'description': "Name, the definition's"})

    return Fields


class NfsuEmitterInstance(DeclarativeCompoundBlock):
    block_description = 'An instance of an emitter definition (NFSU, 0xc0 bytes): its axes'

    Fields = _instance_fields(0)


class Nfsu2EmitterInstance(DeclarativeCompoundBlock):
    block_description = 'An instance of an emitter definition (NFSU2, 0xd0 bytes): its axes'

    Fields = _instance_fields(0x10)


class NfsuEmitterDefinitions(ChunkBlock):
    block_description = (
        'The particle emitter definitions of NFSU (Speed1.exe 0x402820): read in place, linked into a list; the car '
        'effects (CARFX table 0x6f1bc8) fire those of their group'
    )

    CHUNK_ID = 0x00035021
    ALIGNMENT = 0x10
    NFSU2 = False

    def matches_chunk(self, ctx) -> bool:
        return _is_nfsu2_layout(ctx) == self.NFSU2

    class Fields(ChunkBlock.Fields):
        list_links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slots, leftovers'},
        )
        version = (IntegerBlock(length=4, value_validator=Eq(4)), {'description': 'Version: 4'})
        num_definitions = (
            IntegerBlock(length=4, programmatic_value=CountOf('definitions')),
            {'description': 'Number of definitions'},
        )
        definitions = (
            ArrayBlock(child=NfsuEmitterDefinition(), length='num_definitions'),
            {'description': 'Definitions'},
        )


class Nfsu2EmitterDefinitions(NfsuEmitterDefinitions):
    block_description = (
        'The particle emitter definitions of NFSU2 (speed2.exe 0x491c70): the car effects (CARFX names, table '
        '0x8027c0) fire those of their group'
    )

    NFSU2 = True

    class Fields(ChunkBlock.Fields):
        list_links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slots, leftovers'},
        )
        version = (IntegerBlock(length=4, value_validator=Eq(4)), {'description': 'Version: 4'})
        num_definitions = (
            IntegerBlock(length=4, programmatic_value=CountOf('definitions')),
            {'description': 'Number of definitions'},
        )
        definitions = (
            ArrayBlock(child=Nfsu2EmitterDefinition(), length='num_definitions'),
            {'description': 'Definitions'},
        )


class NfsuEmitterInstances(ChunkBlock):
    block_description = 'The emitter instances of NFSU (version 5): one per definition, its axes'

    CHUNK_ID = 0x00035020
    ALIGNMENT = 0x10
    VERSION = 5

    def matches_chunk(self, ctx) -> bool:
        head = peek_bytes(ctx, 48)
        pos = 8
        while pos < len(head) and head[pos] == 0x11 and (ctx.buffer.tell() + pos) % 16:
            pos += 1
        return int.from_bytes(head[pos + 8 : pos + 12], 'little') == self.VERSION

    class Fields(ChunkBlock.Fields):
        list_links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slots, leftovers'},
        )
        version = (IntegerBlock(length=4, value_validator=Eq(5)), {'description': 'Version: 5 (NFSU2: 6)'})
        num_instances = (
            IntegerBlock(length=4, programmatic_value=CountOf('instances')),
            {'description': 'Number of instances'},
        )
        instances = (
            ArrayBlock(child=NfsuEmitterInstance(), length='num_instances'),
            {'description': 'Instances'},
        )


class Nfsu2EmitterInstances(NfsuEmitterInstances):
    block_description = 'The emitter instances of NFSU2 (version 6): one per definition, its axes'

    VERSION = 6

    class Fields(ChunkBlock.Fields):
        list_links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slots, leftovers'},
        )
        version = (IntegerBlock(length=4, value_validator=Eq(6)), {'description': 'Version: 6'})
        num_instances = (
            IntegerBlock(length=4, programmatic_value=CountOf('instances')),
            {'description': 'Number of instances'},
        )
        instances = (
            ArrayBlock(child=Nfsu2EmitterInstance(), length='num_instances'),
            {'description': 'Instances'},
        )
