"""NFS Underground car data of GLOBAL/GLOBALB.BUN, field meanings from Speed1.exe v1.4 (nfs-web `decomp/nfsu`): the
light materials (chunk 0x135200, also NFSU2's), the car types (0x34600) and the car part database (0x80034602)"""

from typing import Optional

from library.read_blocks import ArrayBlock, BytesBlock, DeclarativeCompoundBlock, DecimalBlock, IntegerBlock
from library.read_blocks.misc.value_validators import Eq
from library.read_blocks.strings import UTF8Block
from resources.blackbox.chunks import (
    ChunkBlock,
    chunk_rest,
    chunks_field,
    peek_chunk_length,
    peek_chunk_payload,
    peek_sub_chunks,
    records_to_chunk_end,
)

# the slots of a car's parts (Speed1.exe table 0x6f0970): part record `slot` -> name
NFSU_CAR_PART_SLOTS = [
    'BASE',
    'FRONT_BUMPER',
    'REAR_BUMPER',
    'LEFT_SIDE_MIRROR',
    'RIGHT_SIDE_MIRROR',
    'BODY',
    'WIDE_BODY',
    'ROOF',
    'HOOD',
    'TRUNK',
    'SKIRT',
    'SPOILER',
    'ENGINE',
    'HEADLIGHT',
    'BRAKELIGHT',
    'EXHAUST',
    'BRAKE',
    'WHEEL',
    'LICENSE_PLATE',
    'DECAL_HOOD',
    'DECAL_FRONT_WINDOW',
    'DECAL_REAR_WINDOW',
    'DECAL_LEFT_DOOR',
    'DECAL_RIGHT_DOOR',
    'DECAL_LEFT_QUARTER',
    'DECAL_RIGHT_QUARTER',
    'WIDEBODY_DECAL_LEFT_DOOR',
    'WIDEBODY_DECAL_RIGHT_DOOR',
    'WIDEBODY_DECAL_LEFT_QUARTER',
    'WIDEBODY_DECAL_RIGHT_QUARTER',
    'BASE_PAINT',
    'VINYL_LAYER0',
    'VINYL_LAYER1',
    'VINYL_LAYER2',
    'VINYL_LAYER3',
    'VINYL_HOOD',
    'VINYL_SPOILER',
    'PAINT_ENGINE',
    'PAINT_SPOILER',
    'PAINT_BRAKE',
    'PAINT_EXHAUST',
    'PAINT_RIM',
    *[f'VINYL_COLOUR{layer}_{n}' for layer in range(4) for n in range(4)],
    'DECAL_TEX',
    *[f'DECAL_{place}_TEX{n}' for place in ('HOOD', 'FRONT_WINDOW', 'REAR_WINDOW') for n in range(8)],
    *[
        f'DECAL_{place}_TEX{n}'
        for place in ('LEFT_DOOR', 'RIGHT_DOOR', 'LEFT_QUARTER', 'RIGHT_QUARTER')
        for n in range(8)
    ],
    'WINDOW_TINT',
    'NEON',
    'CV',
    'WHEEL_MANUFACTURER',
    'MISC',
]

# the attribute keys of the parts (`NfsuCarPartAttribute.key`, name hashes) and what their values are
NFSU_CAR_PART_ATTRIBUTES = {
    'TEXTURE_NAME': 'hash of the name of the textures of a light part (`<name>_LEFT_ON`...) or of a vinyl',
    'TEXTURE': "vinyl: offset of the name of its textures (`<CAR>_<name>` and `<CAR>_<name>_MASK` of the car's "
    'VINYLS.BIN) in the names chunk',
    'REMAP': "vinyl: 1 when the R, G, B of its texels are the weights of the player's colours, 0 when they are drawn "
    'as they are',
    'NUMREMAPCOLOURS': 'vinyl: number of colours the player picks (1..3)',
    'NUMCOLOURS': 'vinyl: 16 or 64, the colours of its 8-bit texture',
    'RED': 'paint: red 0..255',
    'GREEN': 'paint: green 0..255',
    'BLUE': 'paint: blue 0..255',
    'GLOSS': 'paint: gloss 0..255, the alpha of the car skin (its specular and environment map mask)',
    'LIGHT_MATERIAL_NAME': 'paint: hash of the name of the light material it draws with (`NfsuLightMaterial`)',
    'EXCLUDEDECAL': 'hash of the name of the slot the part hides (`NFSU_CAR_PART_SLOTS`: the hood decal for a hood)',
    'INNER_RADIUS': 'wheel: rim size in inches',
    'OUTER_RADIUS': 'wheel: tyre size in inches',
    'NAME': 'hash of a name',
    'CV': 'hash of the collision volume mesh of a body',
}

# NFSU2's part slots (`Nfsu2CarPart.slot`; speed2.exe table 0x803338)
NFSU2_CAR_PART_SLOTS = [
    'BASE',
    'FRONT_BUMPER',
    'REAR_BUMPER',
    'LEFT_SIDE_MIRROR',
    'RIGHT_SIDE_MIRROR',
    'BODY',
    'WIDE_BODY',
    'ROOF',
    'TOP',
    'HOOD',
    'TRUNK',
    'SKIRT',
    'SPOILER',
    'ENGINE',
    'HEADLIGHT',
    'BRAKELIGHT',
    'EXHAUST',
    'DOOR_LEFT',
    'DOOR_RIGHT',
    'DOOR_PANEL_LEFT',
    'DOOR_PANEL_RIGHT',
    'DOOR_SILL_LEFT',
    'DOOR_SILL_RIGHT',
    'FENDER',
    'QUARTER',
    'HOOD_UNDER',
    'TRUNK_UNDER',
    'BRAKE',
    'WHEEL',
    'SPINNER',
    'WING_MIRROR',
    'LICENSE_PLATE',
    'DAMAGE_FRONT',
    'DAMAGE_REAR',
    'DAMAGE_LEFT',
    'DAMAGE_RIGHT',
    'DAMAGE_TOP',
    'DECAL_HOOD',
    'DECAL_FRONT_WINDOW',
    'DECAL_REAR_WINDOW',
    'DECAL_LEFT_DOOR',
    'DECAL_RIGHT_DOOR',
    'DECAL_LEFT_QUARTER',
    'DECAL_RIGHT_QUARTER',
    'WIDEBODY_DECAL_LEFT_DOOR',
    'WIDEBODY_DECAL_RIGHT_DOOR',
    'WIDEBODY_DECAL_LEFT_QUARTER',
    'WIDEBODY_DECAL_RIGHT_QUARTER',
    'PAINT',
    'VINYL_PAINT',
    'VINYL',
    'CARBON_FIBRE',
    'DECAL_TEXTURE',
    'WINDOW_TINT',
    'NEON',
    'CABIN_NEON_FRAME',
    'HEADLIGHT_BULB',
    'DOOR_STYLE',
    'HYDRAULICS',
    'NOS_PURGE',
    'TRUNK_AUDIO',
    'TRUNK_AUDIO_COMP_SMALL',
    'TRUNK_AUDIO_COMP_MEDIUM',
    'TRUNK_AUDIO_COMP_LARGE',
    'CUSTOM_HUD',
    'CUSTOM_HUD_PAINT',
    'CV',
    'WHEEL_MANUFACTURER',
    'MISC',
]
# NFSU2's car slots, the parts a car has installed (speed2.exe table 0x802de8), and the part slot of each (0x802960)
NFSU2_CAR_SLOTS = [
    *NFSU2_CAR_PART_SLOTS[:27],
    'FRONT_BRAKE',
    'REAR_BRAKE',
    'FRONT_WHEEL',
    'REAR_WHEEL',
    'SPINNER',
    'WING_MIRROR',
    'LICENSE_PLATE',
    'TRUNK_AUDIO',
    *[f'TRUNK_AUDIO_COMP_{n}' for n in range(12)],
    *NFSU2_CAR_PART_SLOTS[32:48],
    'BASE_PAINT',
    *[f'VINYL_LAYER{n}' for n in range(4)],
    *[f'PAINT_{x}' for x in ('ENGINE', 'SPOILER', 'BRAKE', 'EXHAUST', 'AUDIO', 'RIM', 'SPINNER', 'ROOF', 'MIRROR')],
    *[f'VINYL_COLOUR{layer}_{n}' for layer in range(4) for n in range(4)],
    'KIT_CARBON',
    'HOOD_CARBON',
    'DOOR_CARBON',
    'TRUNK_CARBON',
    *[
        f'DECAL_{place}_TEX{n}'
        for place in ('HOOD', 'FRONT_WINDOW', 'REAR_WINDOW', 'LEFT_DOOR', 'RIGHT_DOOR', 'LEFT_QUARTER', 'RIGHT_QUARTER')
        for n in range(8)
    ],
    'WINDOW_TINT',
    'NEON',
    'NEON_ENGINE',
    'NEON_CABIN',
    'NEON_TRUNK',
    'CABIN_NEON_FRAME',
    'HEADLIGHT_BULB',
    'DOOR_STYLE',
    'HYDRAULICS',
    'NOS_PURGE',
    'CUSTOM_HUD',
    'HUD_BACKING_COLOUR',
    'HUD_NEEDLE_COLOUR',
    'HUD_CHARACTER_COLOUR',
    'CV',
    'WHEEL_MANUFACTURER',
    'MISC',
]
NFSU2_CAR_SLOT_PART_SLOTS = [
    *range(27),
    27,
    27,
    28,
    28,
    29,
    30,
    31,
    60,
    61,
    61,
    62,
    62,
    63,
    63,
    61,
    61,
    61,
    61,
    62,
    62,
    *range(32, 49),
    50,
    50,
    50,
    50,
    *[48] * 9,
    *[49] * 16,
    *[51] * 4,
    *[52] * 56,
    53,
    54,
    54,
    54,
    54,
    55,
    56,
    57,
    58,
    59,
    64,
    65,
    65,
    65,
    66,
    67,
    68,
]

# NFSMW's car slots, the parts a car has installed (speed.exe table 0x9044d8)
NFSMW_CAR_SLOTS = [
    'BASE',
    *[
        f'DAMAGE_{x}'
        for x in (
            'FRONT_WINDOW',
            'BODY',
            'COP_LIGHTS',
            'COP_SPOILER',
            'FRONT_WHEEL',
            'LEFT_BRAKELIGHT',
            'RIGHT_BRAKELIGHT',
            'LEFT_HEADLIGHT',
            'RIGHT_HEADLIGHT',
            'HOOD',
            'BUSHGUARD',
            'FRONT_BUMPER',
            'RIGHT_DOOR',
            'RIGHT_REAR_DOOR',
            'TRUNK',
            'REAR_BUMPER',
            'REAR_LEFT_WINDOW',
            'FRONT_LEFT_WINDOW',
            'FRONT_RIGHT_WINDOW',
            'REAR_RIGHT_WINDOW',
            'LEFT_DOOR',
            'LEFT_REAR_DOOR',
        )
    ],
    'BODY',
    'FRONT_BRAKE',
    'FRONT_LEFT_WINDOW',
    'FRONT_RIGHT_WINDOW',
    'FRONT_WINDOW',
    'INTERIOR',
    'LEFT_BRAKELIGHT',
    'LEFT_BRAKELIGHT_GLASS',
    'LEFT_HEADLIGHT',
    'LEFT_HEADLIGHT_GLASS',
    'LEFT_SIDE_MIRROR',
    'REAR_BRAKE',
    'REAR_LEFT_WINDOW',
    'REAR_RIGHT_WINDOW',
    'REAR_WINDOW',
    'RIGHT_BRAKELIGHT',
    'RIGHT_BRAKELIGHT_GLASS',
    'RIGHT_HEADLIGHT',
    'RIGHT_HEADLIGHT_GLASS',
    'RIGHT_SIDE_MIRROR',
    'DRIVER',
    'SPOILER',
    'UNIVERSAL_SPOILER_BASE',
    *[f'DAMAGE0_{x}' for x in ('FRONT', 'FRONTLEFT', 'FRONTRIGHT', 'REAR', 'REARLEFT', 'REARRIGHT')],
    *[f'ATTACHMENT{n}' for n in range(10)],
    'ROOF',
    'HOOD',
    'HEADLIGHT',
    'BRAKELIGHT',
    'FRONT_WHEEL',
    'REAR_WHEEL',
    'SPINNER',
    'LICENSE_PLATE',
    'DECAL_FRONT_WINDOW_WIDE_MEDIUM',
    'DECAL_REAR_WINDOW_WIDE_MEDIUM',
    'DECAL_LEFT_DOOR_RECT_MEDIUM',
    'DECAL_RIGHT_DOOR_RECT_MEDIUM',
    'DECAL_LEFT_QUARTER_RECT_MEDIUM',
    'DECAL_RIGHT_QUARTER_RECT_MEDIUM',
    'BASE_PAINT',
    'VINYL_LAYER0',
    'PAINT_RIM',
    *[f'VINYL_COLOUR0_{n}' for n in range(4)],
    *[
        f'DECAL_{place}_TEX{n}'
        for place in ('FRONT_WINDOW', 'REAR_WINDOW', 'LEFT_DOOR', 'RIGHT_DOOR', 'LEFT_QUARTER', 'RIGHT_QUARTER')
        for n in range(8)
    ],
    'WINDOW_TINT',
    'CUSTOM_HUD',
    'HUD_BACKING_COLOUR',
    'HUD_NEEDLE_COLOUR',
    'HUD_CHARACTER_COLOUR',
    'CV',
    'WHEEL_MANUFACTURER',
    'MISC',
]
# NFSMW's part slots (`Nfsu2CarPart.slot`; speed.exe table 0x9053e0, filled at start by 0x88b960)
NFSMW_CAR_PART_SLOTS = [
    *NFSMW_CAR_SLOTS[:66],
    'BRAKE',
    'WHEEL',
    'SPINNER',
    'LICENSE_PLATE',
    *NFSMW_CAR_SLOTS[70:76],
    'PAINT',
    'VINYL_PAINT',
    'RIM_PAINT',
    'VINYL',
    'DECAL_TEXTURE',
    'WINDOW_TINT',
    'CUSTOM_HUD',
    'CUSTOM_HUD_PAINT',
    'CV',
    'WHEEL_MANUFACTURER',
    'MISC',
]
# the part slot of each NFSMW car slot (speed.exe 0x9036a0)
NFSMW_CAR_SLOT_PART_SLOTS = [
    *range(66),
    67,
    67,
    *range(68, 77),
    79,
    78,
    *[77] * 4,
    *[80] * 48,
    81,
    82,
    83,
    83,
    83,
    84,
    85,
    86,
]

# NFSU2's attribute keys besides NFSU's (`NfsuCarPartAttribute.key`, name hashes)
NFSU2_CAR_PART_ATTRIBUTES = {
    'HOODUNDER': 'hood: hash of the hood under part it shows',
    'RED2': 'paint: red of the second colour',
    'GREEN2': 'paint: green of the second colour',
    'BLUE2': 'paint: blue of the second colour',
    'ALPHA': 'paint: alpha',
    'ALPHA2': 'paint: alpha of the second colour',
    'DISPRED': 'paint: red of its swatch in the shop',
    'DISPGREEN': 'paint: green of its swatch in the shop',
    'DISPBLUE': 'paint: blue of its swatch in the shop',
    'SPINNER_TEXTURE': 'spinner rim: hash of its texture',
    'SPINNEROFFSET': 'spinner rim: offset',
    'HUDINDEX': 'HUD: index',
    'TIREHUE': 'tire hue',
    'TIRESAT': 'tire saturation',
    'TIRELUM': 'tire luminance',
    'HOODHUE': 'hood hue',
    'HOODSAT': 'hood saturation',
    'HOODLUM': 'hood luminance',
    'HOODEMITTER': 'hood: hash of an emitter',
    'WHEELEMITTER': 'wheel: hash of an emitter',
    'HOODLEFT': 'hood: left',
    'HOODRIGHT': 'hood: right',
    'WHEELLEFT': 'wheel: left',
    'WHEELRIGHT': 'wheel: right',
    'NUM_DECALS': 'decal place: number of decals',
    'ANIMSTYLE': 'animation style',
    'SIZE': 'size',
    'SHAPE': 'shape',
    'CARBONFIBRE': '1: carbon fibre',
    'EXCLUDE_SUV': '1: not offered for the SUVs (NAVIGATOR, HUMMER, ESCALADE)',
    'EXCLUDE_UG1': "1: not offered for the cars of NFSU's (`NFSU2_UG1_CARS`)",
    'EXCLUDE_UG2': '1: not offered for the cars new in NFSU2 (`NFSU2_UG2_CARS`)',
    'VERTSPLIT': '1: a two-piece hood splitting vertically',
    'BRAND_NAME': 'hash of a brand (rims: the start of their mesh names, BBS...) or of a paint category',
    'KITNUMBER': "NFSMW body kit: its number (the kit's damage zones and decal places, the wheels' track)",
    'DAMAGELEVEL': 'NFSMW: 0 the intact part, 1 the damaged one',
    'USEMARKER2': 'NFSMW spoiler: drawn at the BASE marker SPOILER2',
    'SPOKE_COUNT': 'NFSMW rim: number of spokes',
    'LANGUAGEHASH': 'hash of the shown text',
}
# the shared part groups among NFSMW's car hashes (folders of CARS\ loaded at start, speed.exe 0x664780: CARS\PLATES
# is never loaded)
NFSMW_CAR_PART_GROUPS = [
    'WHEELS',
    'BRAKES',
    'SPOILER',
    'SPOILER_CARRERA',
    'SPOILER_HATCH',
    'SPOILER_PORSCHES',
    'ROOF',
    'PAINT',
    'VINYL',
    'WINDOW_TINT',
]
# the cars of NFSU2 found in NFSU (EXCLUDE_UG1) and new in NFSU2 (EXCLUDE_UG2), speed2.exe 0x610020 / 0x6100a0
NFSU2_UG1_CARS = [
    'MIATA',
    'GOLF',
    'RSX',
    'RX7',
    '350Z',
    '240SX',
    'CIVIC',
    'FOCUS',
    'PEUGOT',
    'SUPRA',
    'TIBURON',
    'CELICA',
    'ECLIPSE',
    'SENTRA',
    'SKYLINE',
]
NFSU2_UG2_CARS = [
    'IS300',
    'GTO',
    'A3',
    'TT',
    'G35',
    'RX8',
    'CORSA',
    'PEUGOT106',
    'LANCEREVO8',
    '3000GT',
    'MUSTANGGT',
    'IMPREZAWRX',
    'COROLLA',
]
NFSU2_SUV_CARS = ['NAVIGATOR', 'HUMMER', 'ESCALADE']
# the shared part groups among NFSU2's car hashes (folders of CARS\ with the meshes of their parts, and groups of
# parts that are no meshes)
NFSU2_CAR_PART_GROUPS = [
    'WHEELS',
    'BRAKES',
    'EXHAUST',
    'PLATES',
    'SPOILER',
    'SPOILER_HATCH',
    'SPOILER_SUV',
    'MIRRORS_BODY',
    'MIRRORS_POST',
    'MIRRORS_SUV',
    'MIRRORS_HUMMER',
    'ROOF',
    'AUDIO',
    'NEON',
    'PAINT',
]


class NfsuLightMaterial(ChunkBlock):
    block_description = (
        'Light material: how the car effect (fx\\car.efx) lights the triangles of a mesh material naming it (paints, '
        'chrome, rubber, glass...). Speed1.exe 0x540f10 loads it, 0x40fae0 sets the effect parameters from it per '
        'draw: DiffuseMin = (diffuse_min_scale x diffuse_min, diffuse_min_alpha), DiffuseRange = (diffuse_max_scale x '
        'diffuse_max, diffuse_max_alpha) - DiffuseMin, SpecularMin / SpecularRange alike (alpha 0), EnvmapMin = '
        'envmap_min_scale x envmap_min x 0.5, EnvmapRange = envmap_max_scale x envmap_max x 0.5 - EnvmapMin, '
        'SpecularPower = 1.1 x specular_power, EnvmapPower = envmap_power; "min" at a grazing view, "max" head-on. '
        'The environment map terms are 0 for a mesh material without flag 0x100, only they are drawn with 0x100 '
        'without 0x80'
    )

    CHUNK_ID = 0x00135200

    def matches_chunk(self, ctx) -> bool:
        # NFSMW's light materials have 168 bytes
        payload = peek_chunk_payload(ctx, 0x14)
        return peek_chunk_length(ctx) == 160 and payload[0x10:0x14] == b'\x03\x00\x00\x00'

    def peek_label(self, ctx):
        return peek_chunk_payload(ctx, 0x30)[0x14:].split(b'\0')[0].decode('latin-1') or None

    class Fields(ChunkBlock.Fields):
        platform_info = (
            IntegerBlock(length=4),
            {'description': "Run time slot (the material's platform info, made at load), the tool's leftover"},
        )
        list_links = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'Run time slot (the list of the loaded materials), leftovers'},
        )
        name_hash = (
            IntegerBlock(length=4),
            {
                'description': 'Hash of the name (`bin_hash`): mesh materials name their light material by it; DEFAULT '
                '(0x2c420d64) is the one of an unknown hash'
            },
        )
        version = (IntegerBlock(length=4, value_validator=Eq(3)), {'description': 'Version: the game loads 3 only'})
        name = (UTF8Block(length=28), {'description': 'Name, e.g. "METPAINTRED"'})
        diffuse_min_scale = (DecimalBlock(length=4), {'description': 'Scale of `diffuse_min`'})
        diffuse_min = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {'description': 'Diffuse colour (RGB) at a grazing view'},
        )
        diffuse_max_scale = (DecimalBlock(length=4), {'description': 'Scale of `diffuse_max`'})
        diffuse_max = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {'description': 'Diffuse colour (RGB) seen head-on'},
        )
        diffuse_min_alpha = (
            DecimalBlock(length=4),
            {
                'description': 'Alpha at a grazing view (the factor of the specular and environment map terms and of the '
                'texel alpha). Replaced at load for some materials by name (0x40c4b0: windows, clear plastic, tints)'
            },
        )
        diffuse_max_alpha = (DecimalBlock(length=4), {'description': 'Alpha seen head-on, replaced as the other'})
        specular_power = (DecimalBlock(length=4), {'description': 'Specular exponent / 1.1'})
        specular_min_scale = (DecimalBlock(length=4), {'description': 'Scale of `specular_min`'})
        specular_min = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {'description': 'Specular colour (RGB) at a grazing view'},
        )
        specular_max_scale = (DecimalBlock(length=4), {'description': 'Scale of `specular_max`'})
        specular_max = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {'description': 'Specular colour (RGB) seen head-on'},
        )
        envmap_power = (DecimalBlock(length=4), {'description': 'Exponent of the environment map term'})
        envmap_min_scale = (DecimalBlock(length=4), {'description': 'Scale of `envmap_min`'})
        envmap_min = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {'description': 'Environment map colour (RGB) at a grazing view'},
        )
        envmap_max_scale = (DecimalBlock(length=4), {'description': 'Scale of `envmap_max`'})
        envmap_max = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {'description': 'Environment map colour (RGB) seen head-on'},
        )


class NfsmwLightMaterial(NfsuLightMaterial):
    block_description = "NFSMW's light material: NFSU's (`NfsuLightMaterial`, 168 bytes) and two more values"

    def matches_chunk(self, ctx) -> bool:
        payload = peek_chunk_payload(ctx, 0x14)
        return peek_chunk_length(ctx) == 168 and payload[0x10:0x14] == b'\x03\x00\x00\x00'

    @classmethod
    def declared_fields(cls):
        # NFSU's fields, then those of this `Fields` class
        own = [x for x in super().declared_fields() if x[0] not in ('chunk_id', 'chunk_length')]
        return NfsuLightMaterial.declared_fields() + own

    class Fields(ChunkBlock.Fields):
        unk0 = (DecimalBlock(length=4), {'is_unknown': True})
        unk1 = (DecimalBlock(length=4), {'is_unknown': True})


def _floats(n: int) -> ArrayBlock:
    return ArrayBlock(child=DecimalBlock(length=4), length=n)


# NFSU car types: the physics block (+0x110, 0x2b0 bytes) and the upgrade tables (+0x3c0..+0x9bc) as Speed1.exe reads
# them (nfs-web decomp/nfsu/port-work/physics/map: data.md, upgrades.md, parts/*.notes.md). The layouts of the tyre,
# suspension, drive train, engine, aero and control records are NFS Hot Pursuit 2's (`Nfs6Ps2CarTypeInfo`). The game
# never uses the block in place: RideInfo_ApplyUpgrades 0x57f2b0 -> PhysicsInfo_ApplyUpgrades 0x575960 copies it to the
# car's ride (RideInfo + 0x60, "the physics info"), applies the ride's upgrade levels (1..3 of each category, a level
# outside 1..3 applies nothing) and unique parts to the copy, and the physics (PhysicsMover 0x476840..) reads the copy
_RIDE = 'the ride (RideInfo + 0x60, PhysicsInfo_ApplyUpgrades 0x575960)'
_NO_READER = 'no reader found in the physics'


class NfsuCarTypeWheel(DeclarativeCompoundBlock):
    block_description = (
        'A wheel of a car type (WheelInfo, 0x30 bytes; NFS Hot Pursuit 2: 0x20): X forward, Y left, Z up. The wheel '
        'mesh is scaled across by width / 0.184, the left wheels turned around. Read by Speed1.exe Wheel 0x5868e0.., '
        'Suspension::Calibrate 0x588520, TwoWheelAckermanSteering::SetSteering 0x588240 (wheelbase = wheels[0].x - '
        "wheels[3].x, track = wheels[0].y - wheels[1].y). NFSU2 (speed2.exe 0x620ae0) puts the wheel mesh's outer face "
        'at the outer edge, an aftermarket rim scaled across by width / 0.184'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {
                'description': 'Centre (x, y, z), m: the suspension rest position is it - the centre of gravity '
                '(Suspension::Calibrate 0x588520); the SUSPENSION upgrade raises z (`NfsuSuspensionUpgrade`)'
            },
        )
        unused_w = (IntegerBlock(length=4), {'description': 'W of `position`, 0 in every car type'})
        radius = (
            DecimalBlock(length=4),
            {
                'description': 'Radius, m (racers 0.288..0.338, the BUS 0.545): Wheel::GetDerivative 0x587170, '
                'ExchangeZForces 0x586f10, GuessGroundForce 0x587330 (slip = radius x angular velocity - speed), '
                'CheckForBrakeLock 0x587220, FinalizeGroundForce 0x587830, Suspension::ComputeAuxiliaries 0x588580 '
                '(height = ground + it); a reset wheel spins at speed / it (Car::ResetCore 0x427c50)'
            },
        )
        width = (
            DecimalBlock(length=4),
            {'description': 'Tyre width, m (0.165..0.305): the skid marks (Wheel::MaybeMakeSkids 0x587e90)'},
        )
        index = (
            IntegerBlock(length=4),
            {
                'description': 'Index of the wheel: 0 front left, 1 front right, 2 rear right, 3 rear left (> 1 a rear '
                'wheel: Wheel::GetPilotFactor 0x5872b0; bit 1 << it of the flat tyre mask car + 0x86c: '
                'MaybeMakeSkids 0x587e90). The same in NFSU2'
            },
        )
        outer_edge = (DecimalBlock(length=4), {'description': 'Y of the outer edge (+ left, - right)'})
        wide_body_outer_edge = (DecimalBlock(length=4), {'description': 'Y of the outer edge with a wide body kit'})
        unused = (BytesBlock(length=12), {'description': 'Zeros'})


class NfsuCarTypeTire(DeclarativeCompoundBlock):
    block_description = (
        "Tyres of an axle of a car type (TireInfo, 0x20 bytes, NFS Hot Pursuit 2's layout and roles): read by Speed1.exe "
        'Wheel::GuessGroundForce 0x587330 (+0, +0x10), GetLateralForce 0x587740 (+0, +4, +8), FinalizeGroundForce '
        "0x587830 (+0xc). The friction limits are also scaled by the wheel's traction boost, catch-up and third grip "
        'factor (Wheel +0x178, +0x17c, +0x180)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        max_slip_angle = (
            DecimalBlock(length=4),
            {
                'description': '12 in every car type, degrees: GetLateralForce 0x587740 picks the lateral force table '
                '(one per 2 degrees) by slip angle in degrees / it x 12 x 0.5; GuessGroundForce 0x587330 compares the '
                'slip angle in radians with it (at most pi: that test never fires)'
            },
        )
        load_scale = (
            DecimalBlock(length=4),
            {'description': 'Load scale of the lateral force tables (x = load x 0.8 / it; 1, 4 on the BUS)'},
        )
        lateral_scale = (
            DecimalBlock(length=4),
            {'description': 'Lateral force = it x 2.5 x the table value (1, 2 on the BUS)'},
        )
        lateral_grip = (
            DecimalBlock(length=4),
            {
                'description': "Lateral grip: friction circle radius = load x it x the terrain's lateral grip x .. "
                '(FinalizeGroundForce 0x587830; racers 1.6..2.05, traffic 2..3)'
            },
        )
        longitudinal_grip = (
            DecimalBlock(length=4),
            {
                'description': "Sliding grip: sliding force = load x it x the terrain's longitudinal grip x .. "
                '(GuessGroundForce 0x587330; racers 1.3..1.75, traffic 1.6..2.8)'
            },
        )
        unused = (_floats(3), {'description': f'0 in every car type, {_NO_READER}'})


class NfsuCarTypeRigidBody(DeclarativeCompoundBlock):
    block_description = (
        'Mass and inertia of a car type (RigidBodyInfo, 0x60 bytes; RigidBody ctor Speed1.exe 0x584800, '
        'CalculateInertiaTensor 0x584b10)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        mass = (
            DecimalBlock(length=4),
            {
                'description': 'Mass, tonnes (racers 1.04 MIATA .. 1.55 SUPRA, traffic 1.8, the BUS 6.5); the WEIGHT '
                'upgrade scales it (`NfsuWeightUpgrade`); the drift races re-scale from it (0x57f2b0)'
            },
        )
        dimensions = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {
                'description': 'Length, width and height of the body, m (350Z 4.3, 1.787, 1.29): the inertia tensor '
                'of the ride is made of them (PhysicsInfo_ApplyWeightUpgrade 0x576250)'
            },
        )
        inertia_tensor = (
            _floats(16),
            {
                'description': 'Inertia tensor, 4x4 row by row, t m^2, car coordinates (X forward, Y left, Z up). '
                'Diagonal in every car type: mass / 12 x (width^2 + height^2), mass / 12 x (length^2 + height^2), '
                'mass / 12 x (length^2 + width^2), 1 (NFS Hot Pursuit 2 doubles the yaw term). Never used as stored: '
                'PhysicsInfo_ApplyWeightUpgrade 0x576250 writes the same formula with the upgraded mass into the ride'
            },
        )
        yaw_inertia_scale = (
            DecimalBlock(length=4),
            {
                'description': 'The yaw term of the alternate inverse inertia tensor is scaled by it (RigidBody + '
                '0x190, used while RigidBody + 0x138 is set by PhysicsMover::Move; 1.88..2). The WEIGHT upgrade '
                'replaces it (`NfsuWeightUpgrade`)'
            },
        )
        unused = (_floats(3), {'description': f'0 in every car type, {_NO_READER}'})


class NfsuCarTypeSuspension(DeclarativeCompoundBlock):
    block_description = (
        "Suspension of an axle of a car type (SuspensionInfo, 0x20 bytes, NFS Hot Pursuit 2's layout and roles; "
        'Suspension::ComputeAuxiliaries Speed1.exe 0x588580 reads +0..+0x18). The force: ((damping x velocity + '
        "(max(height, 0) x progression + 1) x stiffness x height) + static load) + ((height - the other wheel's "
        'height) x sway bar stiffness + 0 x the excess over max_height), at least 0 (the excess, at most 0.15 '
        '(0x6f0740), is scaled by a global without a writer, 0x734538)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        progression = (DecimalBlock(length=4), {'description': 'Spring progression (racers 4..6.2, traffic 1)'})
        stiffness = (DecimalBlock(length=4), {'description': 'Spring rate (racers 30..56, traffic 75..100)'})
        bump_damping = (
            DecimalBlock(length=4),
            {'description': 'Damping while compressing (velocity = d height / dt > 0; ComputeAuxiliaries 0x588a21)'},
        )
        rebound_damping = (DecimalBlock(length=4), {'description': 'Damping while extending (velocity <= 0)'})
        sway_bar_stiffness = (
            DecimalBlock(length=4),
            {'description': "Force per metre of height difference to the axle's other wheel"},
        )
        max_height = (
            DecimalBlock(length=4),
            {
                'description': 'Bump stop, m (0.11..0.175): at it PhysicsMover::BottomOut 0x477300 applies the ground '
                'penalty impulse (0x588ab0)'
            },
        )
        min_height = (
            DecimalBlock(length=4),
            {'description': 'Full droop, m (-0.15..-0.115): below it the wheel is in the air'},
        )
        compression_hack = (
            DecimalBlock(length=4),
            {'description': 'The drawn wheel compresses at most this far, m (the car module; not read by the wheels)'},
        )


class NfsuCarTypeDriveTrain(DeclarativeCompoundBlock):
    block_description = (
        "Clutch, differentials and gearbox of a car type (DriveTrainInfo, 0x40 bytes, NFS Hot Pursuit 2's layout; "
        'DriveTrain ctor Speed1.exe 0x46d390, CalculateShiftPoints 0x46d1c0)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        shift_up_fraction = (
            DecimalBlock(length=4),
            {
                'description': 'Automatic shift up at idle + it x (redline - idle) rpm when the optimal shift points '
                '(0x700030, 1) are off (CalculateShiftPoints 0x46d1c0). 0.8 in every car type'
            },
        )
        unused_4 = (DecimalBlock(length=4), {'description': f'500 in every car type, {_NO_READER}'})
        front_final_drive = (
            DecimalBlock(length=4),
            {'description': 'Front differential ratio (GetDifferentialAngularVelocity 0x46d680, ApplyClutchTorque)'},
        )
        rear_final_drive = (DecimalBlock(length=4), {'description': 'Rear differential ratio'})
        rear_torque_split = (
            DecimalBlock(length=4),
            {
                'description': 'Share of the clutch torque sent to the rear axle (0 front wheel drive, 0.5 ECLIPSE, '
                'IMPREZA, SKYLINE and traffic, 1 rear wheel drive): rear wheels driven when >= 0.001, front ones when '
                '< 0.999; the drive type table 0x6f0fc0 by < 0.2 / <= 0.8 / above (0x473fc0). The unique '
                'transmission replaces it (`NfsuUniqueUpgrades`), so do drift races (0x57f2b0). Car 0x42aa10 takes a '
                'driven wheel on the ground by 0.1 / 0.9 thresholds of it'
            },
        )
        clutch_stiffness = (
            DecimalBlock(length=4),
            {'description': 'Clutch torque per rad/s of slip (0.037..0.05; GuessClutchTorque 0x46e270, Finalize)'},
        )
        num_gears = (
            IntegerBlock(length=4),
            {
                'description': 'Number of forward gears (5 or 6): the top gear is it + 1 (CalculateShiftPoints, '
                'SetDesiredGear 0x46e5b0). In a TRANSMISSION upgrade row the game recounts it before copying it: the '
                'non-zero ratios from gear_ratios[2] on, at most 6 (PhysicsInfo_ApplyTransmissionUpgrade 0x576360)'
            },
        )
        clutch_rate = (
            DecimalBlock(length=4),
            {
                'description': 'Speed of the clutch (GetDerivative 0x46dfa0; 2..4 stock, the TRANSMISSION rows raise '
                'it: 350Z 2, 4.04, 6.02, 8)'
            },
        )
        gear_ratios = (
            _floats(8),
            {
                'description': 'Gear ratios: [0] reverse (negative), [1] neutral (0), [2] first .. [num_gears + 1] top, 0 after'
            },
        )


class NfsuCarTypeEngine(DeclarativeCompoundBlock):
    block_description = (
        'Engine of a car type (EngineInfo, 0x70 bytes; NFS Hot Pursuit 2 has no turbo curve: 0x40 bytes; Engine ctor '
        'Speed1.exe 0x46c7c0, GetTotalEngineTorque 0x46cff0). The curves are tables over evenly spaced rpm from '
        'idle_rpm to max_rpm, linear between the points (Table::GetValue 0x583ea0). Torques in kN m (0.09..0.3 on '
        'the racers)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        idle_rpm = (DecimalBlock(length=4), {'description': 'Idle rpm (800..1000): the lower limit'})
        redline_rpm = (
            DecimalBlock(length=4),
            {'description': 'Redline rpm (5000..9000): shift points, the end of the nitrous curve, the drag race heat'},
        )
        max_rpm = (
            DecimalBlock(length=4),
            {'description': 'Maximum rpm (6000..10000): the upper limit and the end of the curves; rev limiter'},
        )
        inertia = (
            DecimalBlock(length=4),
            {'description': 'Moment of inertia of the engine (0.00018..0.000345; GetDerivative 0x46cf80)'},
        )
        torque_curve = (
            _floats(9),
            {
                'description': 'Full throttle torque at 9 rpm points, idle_rpm..max_rpm (GetTotalEngineTorque '
                '0x46cff0). The ride adds turbo_torque_curve to it (PhysicsInfo_ApplyEngineUpgrades 0x575bc0)'
            },
        )
        turbo_torque_curve = (
            _floats(9),
            {
                'description': 'Turbo torque at the same points: added to torque_curve by 0x575bc0 (whatever the '
                'TURBO level, which replaces it first: `NfsuTurboUpgrade`); the Engine builds a table of it only for '
                'the turbo gauge (its maximum, 0x46c6d0). Non-zero stock on the ECLIPSE, RX7 and SKYLINE'
            },
        )
        friction_curve = (
            _floats(3),
            {'description': 'Engine braking torque at 3 rpm points, idle_rpm..max_rpm (GetTotalEngineTorque 0x46cff0)'},
        )
        unused = (_floats(3), {'description': f'0 in every car type, {_NO_READER}'})


class NfsuCarTypeAero(DeclarativeCompoundBlock):
    block_description = (
        "Aerodynamics of a car type (AeroInfo, 0x10 bytes, NFS Hot Pursuit 2's layout; Aerodynamics Speed1.exe "
        '0x462f90, PhysicsMover::Calibrate 0x477100)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        drag = (
            DecimalBlock(length=4),
            {'description': 'Drag coefficient (0.0003..0.000455): drag = -v x |v| x it x (2 - throttle)'},
        )
        front_downforce = (
            DecimalBlock(length=4),
            {'description': 'Front downforce per m/s of speed (0.12..0.17), pushed at (1, 0, 0) of the car'},
        )
        rear_downforce = (
            DecimalBlock(length=4),
            {'description': 'Rear downforce per m/s of speed (0.135..0.19), pushed at (-1, 0, 0) of the car'},
        )
        downforce_factor = (
            DecimalBlock(length=4),
            {'description': "Share of the downforce in the suspensions' static load (0..0.03; Calibrate 0x477100)"},
        )


class NfsuCarTypeControls(DeclarativeCompoundBlock):
    block_description = (
        "Steering, brakes and limits of a car type (ControlInfo, 0x30 bytes, NFS Hot Pursuit 2's layout; "
        'PhysicsMover::Move Speed1.exe 0x4774a0, Wheel::CheckForBrakeLock 0x587220)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        steering_scale = (
            DecimalBlock(length=4),
            {
                'description': 'Steering angle x it (1..1.25; PlayerSteering_ComputeAngle 0x460970, the AI '
                'PsychoDriver::Drive 0x45e970)'
            },
        )
        brake_torque = (
            DecimalBlock(length=4),
            {
                'description': "Wheel brake torque = 4 x the wheel's brake x it (0.3..1): the wheel locks when 1.2 x "
                '(brake + hand brake torque) > |angular velocity| x 0.1 + radius x ground force and > 1 '
                '(CheckForBrakeLock 0x587220)'
            },
        )
        handbrake_torque = (
            DecimalBlock(length=4),
            {'description': "Hand brake torque of the rear wheels = 10 x the wheel's e-brake x it (0.3..0.6)"},
        )
        brake_balance = (
            DecimalBlock(length=4),
            {
                'description': 'Share of the brakes on the rear wheels (0.5..0.6): front wheel brake = 2 x pedal x '
                '(1 - it), rear 2 x pedal x it (PhysicsMover::Move 0x47792a; NFS Hot Pursuit 2 the other way round)'
            },
        )
        yaw_boost = (
            DecimalBlock(length=4),
            {'description': 'Argument of YawFrictionBoost 0x4773f0 (PhysicsMover::Move; 0 in every car type)'},
        )
        yaw_boost_ebrake = (
            DecimalBlock(length=4),
            {'description': 'E-brake argument of YawFrictionBoost 0x4773f0 (2.5 in every car type)'},
        )
        max_moment_z = (
            DecimalBlock(length=4),
            {'description': "The rigid body's maximum yaw moment in driving style 0 (PhysicsMover::Move; 17)"},
        )
        max_moment_z_sim = (
            DecimalBlock(length=4),
            {
                'description': "The rigid body's maximum yaw moment in the other driving styles (0 in every car type: "
                '20 while counter-steering with |yaw| > 0.1, else none)'
            },
        )
        speed_limiter = (
            DecimalBlock(length=4),
            {
                'description': "Top speed, mph: the rigid body's speed limiter (PhysicsMover ctor 0x476840, Move: x "
                'the health, 60 with a flat tyre, none while the nitrous is on); 0 (none) in every car type'
            },
        )
        unused = (_floats(3), {'description': f'0 in every car type, {_NO_READER}'})


class NfsuCarTypeNitrous(DeclarativeCompoundBlock):
    block_description = (
        'Nitrous of a car type (NitrousInfo, 0x10 bytes, NFSU only): the tank is filled once, when the car state is made '
        '(Speed1.exe 0x464c80: round(tank_seconds x 4000) world ticks), and used while the button is held (NitroHoldMode '
        '0x7000e8 = 1; StartNitro 0x4654f0, EndNitro 0x465530): no refill in a race'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        tank_seconds = (DecimalBlock(length=4), {'description': 'Nitrous in the tank, seconds (0: none)'})
        shots = (
            IntegerBlock(length=4),
            {'description': 'Number of shots: shot length = tank / it (0x464c80), unused in the hold mode'},
        )
        unused_8 = (DecimalBlock(length=4), {'description': f'0 in every car type and row, {_NO_READER}'})
        torque_factor = (
            DecimalBlock(length=4),
            {
                'description': "Extra engine torque while the nitrous is on = the exe's nitrous curve (0x6fff34: 0.3 .. "
                '1, idle_rpm..redline_rpm) x it (GetTotalEngineTorque 0x46cff0)'
            },
        )


class NfsuWeightUpgrade(DeclarativeCompoundBlock):
    block_description = (
        'A WEIGHT_REDUCTION level of a car type (PhysicsInfo_ApplyWeightUpgrade Speed1.exe 0x576250). The mass is '
        'scaled by mass_scale (1 at level 0), minus the unique weight (`NfsuUniqueUpgrades.mass_scale`)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        mass_scale = (DecimalBlock(length=4), {'description': 'Mass x it (350Z 0.949, 0.8995, 0.85; 1 on traffic)'})
        center_of_gravity_x = (
            DecimalBlock(length=4),
            {'description': 'Added to the centre of gravity x, m (350Z -0.034, -0.067, -0.1)'},
        )
        yaw_inertia_scale = (
            DecimalBlock(length=4),
            {'description': 'Replaces `NfsuCarTypeRigidBody.yaw_inertia_scale` (350Z 1.932, 1.866, 1.8)'},
        )
        unused = (DecimalBlock(length=4), {'description': f'0 in every car type, {_NO_READER}'})


class NfsuEngineUpgrade(DeclarativeCompoundBlock):
    block_description = (
        'An ENGINE or ECU level of a car type: every value is added to the engine of the ride '
        '(PhysicsInfo_ApplyEngineUpgrades Speed1.exe 0x575bc0)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        idle_rpm = (DecimalBlock(length=4), {'description': 'Added to the idle rpm'})
        redline_rpm = (DecimalBlock(length=4), {'description': 'Added to the redline rpm (350Z ECU: 500, 500, 1000)'})
        max_rpm = (DecimalBlock(length=4), {'description': 'Added to the maximum rpm (350Z ECU: 500, 500, 1000)'})
        inertia = (DecimalBlock(length=4), {'description': 'Added to the engine inertia (0 but on the S2000)'})
        torque_curve = (_floats(9), {'description': 'Added to the torque curve'})
        friction_curve = (_floats(3), {'description': 'Added to the friction curve'})


class NfsuTurboUpgrade(DeclarativeCompoundBlock):
    block_description = (
        'A TURBO level of a car type (PhysicsInfo_ApplyEngineUpgrades Speed1.exe 0x575bc0): replaces the turbo torque '
        'curve of the ride, which is then added to its torque curve'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        turbo_torque_curve = (_floats(9), {'description': '`NfsuCarTypeEngine.turbo_torque_curve` of the level'})
        unused = (_floats(3), {'description': f'0 in every car type, {_NO_READER}'})


class NfsuTireUpgrade(DeclarativeCompoundBlock):
    block_description = (
        'A TIRES level of a car type: replaces both tyres of the ride (PhysicsInfo_ApplyTiresUpgrade Speed1.exe '
        '0x575a90). Drift races scale the grips again (0x57f2b0)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        front = (NfsuCarTypeTire(), {'description': 'Front tyres'})
        rear = (NfsuCarTypeTire(), {'description': 'Rear tyres'})


class NfsuAeroUpgrade(DeclarativeCompoundBlock):
    block_description = (
        'A level of the aero categories 9 and 10 of a car type (no garage menu; PhysicsInfo_ApplyAeroUpgrades '
        'Speed1.exe 0x575b30 adds a row to the aero of the ride, but RideInfo_ApplyUpgrades 0x57f2b0 sets those levels '
        'to 0 first). What the game applies: the level 3 rows of both, x (the SUSPENSION + TIRES + WEIGHT_REDUCTION '
        "levels) / 9, in drift races also x the drive type table's t[17] (0.35) (0x57f2b0)"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        front_downforce = (DecimalBlock(length=4), {'description': 'Added to the front downforce (0 in category 9)'})
        rear_downforce = (DecimalBlock(length=4), {'description': 'Added to the rear downforce'})
        downforce_factor = (
            DecimalBlock(length=4),
            {'description': 'Added to the downforce factor (CIVIC, PEUGOT, INTEGRA, 240SX, SKYLINE; else 0)'},
        )
        unused = (DecimalBlock(length=4), {'description': f'0 in every car type, {_NO_READER}'})


class NfsuBrakeUpgrade(DeclarativeCompoundBlock):
    block_description = (
        'A BRAKES level of a car type: replaces the brake values of the ride (PhysicsInfo_ApplyUpgrades Speed1.exe '
        '0x575960)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        brake_torque = (DecimalBlock(length=4), {'description': '`NfsuCarTypeControls.brake_torque`'})
        handbrake_torque = (DecimalBlock(length=4), {'description': '`NfsuCarTypeControls.handbrake_torque`'})
        brake_balance = (DecimalBlock(length=4), {'description': '`NfsuCarTypeControls.brake_balance`'})
        unused = (DecimalBlock(length=4), {'description': f'0 in every car type, {_NO_READER}'})


class NfsuSuspensionUpgrade(DeclarativeCompoundBlock):
    block_description = (
        'A SUSPENSION level of a car type (PhysicsInfo_ApplySuspensionUpgrade Speed1.exe 0x575a10): replaces both '
        'suspensions of the ride and lowers the body'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        front = (NfsuCarTypeSuspension(), {'description': 'Front suspension'})
        rear = (NfsuCarTypeSuspension(), {'description': 'Rear suspension'})
        lowering = (
            DecimalBlock(length=4),
            {'description': 'Subtracted from the centre of gravity z, m (350Z 0.034, 0.067, 0.1)'},
        )
        front_wheel_raise = (DecimalBlock(length=4), {'description': "Added to the front wheels' z, m"})
        rear_wheel_raise = (DecimalBlock(length=4), {'description': "Added to the rear wheels' z, m"})
        unused = (DecimalBlock(length=4), {'description': f'0 in every car type, {_NO_READER}'})


class NfsuUniqueUpgrades(DeclarativeCompoundBlock):
    block_description = (
        "The unique parts of a car type: their deltas, applied by Speed1.exe 0x575960.. when the ride's unique flag of "
        'the category is set (RideInfo + 0x34 + 4 x category), whatever its level. No SUSPENSION part (nor a reader of its '
        'flag); the traffic cars have no ENGINE, ECU and TURBO deltas'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        mass_scale = (
            DecimalBlock(length=4),
            {
                'description': 'Subtracted from the mass scale (WEIGHT_REDUCTION; PhysicsInfo_ApplyWeightUpgrade '
                '0x576250; 0.015 in every car type)'
            },
        )
        rear_torque_split = (
            DecimalBlock(length=4),
            {
                'description': 'Replaces the rear torque split (TRANSMISSION; PhysicsInfo_ApplyTransmissionUpgrade '
                '0x576360): 0.199 on the front wheel drive cars and traffic, 0.6 on the four wheel drive ones, 0.801 on '
                'the rear wheel drive ones and the PEUGOT (front wheel drive stock: its part sends 80 % of the torque to the rear)'
            },
        )
        nitrous_torque_factor = (
            DecimalBlock(length=4),
            {'description': 'Added to the nitrous torque factor (NITROUS; 0x575bc0)'},
        )
        brake_torque = (DecimalBlock(length=4), {'description': 'Added to the brake torque (BRAKES; 0x575960)'})
        front_lateral_grip = (
            DecimalBlock(length=4),
            {'description': 'Added to the front lateral grip (TIRES; PhysicsInfo_ApplyTiresUpgrade 0x575a90)'},
        )
        rear_lateral_grip = (DecimalBlock(length=4), {'description': 'Added to the rear lateral grip (TIRES)'})
        front_longitudinal_grip = (
            DecimalBlock(length=4),
            {'description': 'Added to the front longitudinal grip (TIRES)'},
        )
        rear_longitudinal_grip = (
            DecimalBlock(length=4),
            {'description': 'Added to the rear longitudinal grip (TIRES)'},
        )
        engine_torque_curve = (
            _floats(9),
            {'description': 'Added to the torque curve (ENGINE; PhysicsInfo_ApplyEngineUpgrades 0x575bc0)'},
        )
        ecu_torque_curve = (_floats(9), {'description': 'Added to the torque curve (ECU)'})
        turbo_torque_curve = (
            _floats(9),
            {'description': 'Added to the torque curve and to the turbo torque curve (TURBO)'},
        )


def _levels(child, what: str):
    return (
        ArrayBlock(child=child, length=3),
        {'description': f'{what}: levels 1, 2, 3 (Speed1.exe RideInfo_ApplyUpgrades 0x57f2b0)'},
    )


class NfsuCarTypeInfo(DeclarativeCompoundBlock):
    block_description = (
        'A car type: its names, files, physics, upgrades, default paint (Speed1.exe 0x57c8b0, the table 0x734588). '
        'The physics (+0x110..+0x3c0) and the upgrade levels (+0x3c0..+0x9bc) make the physics of a ride: copied to '
        'it with the levels applied (RideInfo_ApplyUpgrades 0x57f2b0); the 20 racing cars have levels in every '
        'category, the 15 traffic cars in WEIGHT_REDUCTION, SUSPENSION, NITROUS, TRANSMISSION, TIRES and BRAKES only'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (UTF8Block(length=32), {'description': 'Name, e.g. "350Z": the folder of its files'})
        base_model_name = (
            UTF8Block(length=32),
            {
                'description': 'Name of the model; its collision hull is the `NfsuCollisionHull` "<it>_CV" of '
                'GEOMETRY.BIN (CarCollisionBody 0x469b00, 0x57f020); CarDamage::CarDamage 0x58d750 keeps its hash (h = '
                "-1, h = h x 33 + byte) at the damage object's +4"
            },
        )
        geometry_path = (UTF8Block(length=32), {'description': 'Path of GEOMETRY.BIN'})
        compressed_geometry_path = (UTF8Block(length=32), {'description': 'Path of GEOMETRY.LZC'})
        unk0 = (BytesBlock(length=0x40), {'is_unknown': True, 'description': '0 in every car type'})
        manufacturer = (UTF8Block(length=16), {'description': 'Manufacturer, e.g. "NISSAN"'})
        name_hash = (
            IntegerBlock(length=4),
            {'description': 'Hash of `name`: the `car` of its parts; a saved garage car is matched by it (0x4ac5a0)'},
        )
        unk1 = (DecimalBlock(length=4), {'is_unknown': True, 'description': '1.92 in every car type'})
        is_hp = (
            IntegerBlock(length=1, is_signed=True),
            {
                'description': 'Not 0: the engine torque x 1.05 (Engine + 0x74) and the speed limit x 1.03 (RigidBody '
                "+ 0x13c), NFS Hot Pursuit 2's HP versions (PhysicsMover ctor 0x476c26). 0 in every car type"
            },
        )
        unk2 = (BytesBlock(length=0x37), {'is_unknown': True})
        center_of_gravity = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {
                'description': "Centre of gravity in the model's coordinates (X forward, Y left, Z up), m (racers x "
                '0.1..0.3, z 0.22..0.3): RigidBody + 0x1d0, copied from the ride every frame by '
                'PhysicsMover::Calibrate 0x477100 (x: the axle load split, with wheels 0 and 3); z: the height a car '
                'is put on the road at (FindFlatOnTrackPosition 0x4273d0: (the mean of radius - wheel z + it) / up z '
                '+ the mean ground height); the WEIGHT and SUSPENSION upgrades move it'
            },
        )
        center_of_gravity_w = (
            DecimalBlock(length=4),
            {'description': 'W of the centre of gravity, 0 in every car type'},
        )
        wheels = (
            ArrayBlock(child=NfsuCarTypeWheel(), length=4),
            {'description': 'Wheels: front left, front right, rear right, rear left'},
        )
        tires = (ArrayBlock(child=NfsuCarTypeTire(), length=2), {'description': 'Tyres: front, rear'})
        rigid_body = (NfsuCarTypeRigidBody(), {'description': 'Mass and inertia'})
        suspensions = (ArrayBlock(child=NfsuCarTypeSuspension(), length=2), {'description': 'Suspensions: front, rear'})
        drive_train = (NfsuCarTypeDriveTrain(), {'description': 'Clutch, differentials and gears'})
        engine = (NfsuCarTypeEngine(), {'description': 'Engine'})
        aero = (NfsuCarTypeAero(), {'description': 'Aerodynamics'})
        controls = (NfsuCarTypeControls(), {'description': 'Steering, brakes and speed limiter'})
        nitrous = (
            NfsuCarTypeNitrous(),
            {'description': 'Nitrous: 0 in every car type (no nitrous without the upgrade)'},
        )
        weight_upgrades = _levels(NfsuWeightUpgrade(), 'WEIGHT_REDUCTION (category 0)')
        transmission_upgrades = _levels(
            NfsuCarTypeDriveTrain(),
            'TRANSMISSION (category 6): replaces the drive train of the ride, `num_gears` recounted (0x576360)',
        )
        engine_upgrades = _levels(NfsuEngineUpgrade(), 'ENGINE (category 2)')
        ecu_upgrades = _levels(NfsuEngineUpgrade(), 'ECU (category 5), after ENGINE')
        turbo_upgrades = _levels(NfsuTurboUpgrade(), 'TURBO (category 3)')
        tire_upgrades = _levels(NfsuTireUpgrade(), 'TIRES (category 7)')
        nitrous_upgrades = _levels(
            NfsuCarTypeNitrous(),
            'NITROUS (category 4): replaces the nitrous of the ride (0x575bc0; 350Z 2 s / 2 shots, 4 / 4, 6 / 6, '
            'torque factor 0.5)',
        )
        aero_upgrades_9 = _levels(NfsuAeroUpgrade(), 'Aero category 9 (rear downforce)')
        aero_upgrades_10 = _levels(NfsuAeroUpgrade(), 'Aero category 10 (front and rear downforce)')
        brake_upgrades = _levels(NfsuBrakeUpgrade(), 'BRAKES (category 8)')
        suspension_upgrades = _levels(NfsuSuspensionUpgrade(), 'SUSPENSION (category 1)')
        unique_upgrades = (NfsuUniqueUpgrades(), {'description': 'Unique parts'})
        unk3 = (BytesBlock(length=0x294), {'is_unknown': True})
        car_type_index = (
            IntegerBlock(length=4),
            {'description': 'Its own index in the table: a ride is made of the car type of this index (RideInfo + 0)'},
        )
        kind = (
            IntegerBlock(length=4),
            {
                'description': '2 for the traffic cars, 0 for the racers: no CARS\\<car>\\VINYLS.BIN loaded '
                '(Speed1.exe 0x58bb50), no CarDamage made (Car ctor 0x425350), performance rating 3 and no rating '
                'loop (0x57f2b0); 0: in the '
                "menus' performance ranges (0x581d30)"
            },
        )
        unk4 = (IntegerBlock(length=4), {'is_unknown': True})
        default_paint = (
            IntegerBlock(length=4),
            {'description': 'Hash of the part (`NfsuCarPart.part`) of its default BASE_PAINT (0x4bca40)'},
        )
        unk5 = (BytesBlock(length=0x30), {'is_unknown': True})


class NfsuCarTypeInfos(ChunkBlock):
    block_description = 'Car types: 35 records of 0xc90 bytes, read in place (Speed1.exe 0x57c8b0)'

    CHUNK_ID = 0x00034600
    ALIGNMENT = 0x10

    def matches_chunk(self, ctx) -> bool:
        # NFSU2's and NFSMW's car types have other sizes
        return peek_chunk_length(ctx) == 8 + 35 * 0xC90

    class Fields(ChunkBlock.Fields):
        car_types = (records_to_chunk_end(NfsuCarTypeInfo(), 0xC90), {'description': 'Car types'})


class Nfsu2CarTypeInfo(DeclarativeCompoundBlock):
    block_description = "An NFSU2 car type: NFSU's fields up to the wheels (0x890 bytes)"

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (UTF8Block(length=32), {'description': 'Name, e.g. "SKYLINE": the folder of its files'})
        base_model_name = (UTF8Block(length=32), {'description': 'Name of the model: the start of its mesh names'})
        geometry_path = (UTF8Block(length=32), {'description': 'Path of GEOMETRY.BIN'})
        compressed_geometry_path = (UTF8Block(length=32), {'description': 'Path of GEOMETRY.LZC'})
        unk0 = (BytesBlock(length=0x40), {'is_unknown': True})
        manufacturer = (UTF8Block(length=16), {'description': 'Manufacturer, e.g. "NISSAN"'})
        name_hash = (IntegerBlock(length=4), {'description': 'Hash of `name`: the `car` of its parts'})
        unk1 = (BytesBlock(length=8), {'is_unknown': True})
        tyre_size = (
            IntegerBlock(length=1),
            {'description': 'Tyre size (inches): the rims fitting have it as OUTER_RADIUS (speed2.exe 0x632de0)'},
        )
        min_rim_size = (IntegerBlock(length=1), {'description': 'Smallest rim size (inches, INNER_RADIUS)'})
        max_rim_size = (IntegerBlock(length=1), {'description': 'Largest rim size (inches, INNER_RADIUS)'})
        unk2 = (BytesBlock(length=0x41), {'is_unknown': True})
        wheels = (
            ArrayBlock(child=NfsuCarTypeWheel(), length=4),
            {
                'description': 'Wheels: front left, front right, rear right, rear left (the outer edge places the rims, '
                'the wide body one with a wide body kit)'
            },
        )
        unk3 = (BytesBlock(length=0x664), {'is_unknown': True})
        kind = (IntegerBlock(length=4), {'description': '2: a traffic car (no VINYLS.BIN)'})
        unk4 = (IntegerBlock(length=4), {'is_unknown': True})
        default_paint = (
            IntegerBlock(length=4),
            {'description': 'Hash of the part of its default paint (speed2.exe 0x637040)'},
        )
        other_paint = (IntegerBlock(length=4), {'description': 'Hash of the part of its other paint'})
        unk5 = (BytesBlock(length=0x3C), {'is_unknown': True})


class Nfsu2CarTypeInfos(ChunkBlock):
    block_description = 'NFSU2 car types: records of 0x890 bytes'

    CHUNK_ID = 0x00034600
    ALIGNMENT = 0x10

    def matches_chunk(self, ctx) -> bool:
        length = peek_chunk_length(ctx)
        return length > 8 and (length - 8) % 0x890 == 0 and (length - 8) % 0xC90 != 0

    class Fields(ChunkBlock.Fields):
        car_types = (records_to_chunk_end(Nfsu2CarTypeInfo(), 0x890), {'description': 'Car types'})


class NfsuCarPartDatabaseHeader(ChunkBlock):
    block_description = 'Header of the car part database: its counts (the loader 0x57c8b0 puts run time pointers in it)'

    CHUNK_ID = 0x00034603

    class Fields(ChunkBlock.Fields):
        list_links = (ArrayBlock(child=IntegerBlock(length=4), length=2), {'description': 'Run time slot (a list)'})
        version = (IntegerBlock(length=4, value_validator=Eq(5)), {'description': 'Version: 5 (NFSU2 and NFSMW: 6)'})
        parts_pointer = (IntegerBlock(length=4), {'description': 'Run time slot (pointer to the parts)'})
        num_parts = (IntegerBlock(length=4), {'description': 'Number of parts'})
        attributes_pointer = (IntegerBlock(length=4), {'description': 'Run time slot (pointer to the attributes)'})
        num_attributes = (IntegerBlock(length=4), {'description': 'Number of attributes'})
        names_pointer = (IntegerBlock(length=4), {'description': 'Run time slot (pointer to the names)'})


class NfsuCarPartNames(ChunkBlock):
    block_description = 'Names of the car parts: null-terminated Latin-1 texts, found by offset'

    CHUNK_ID = 0x00034606

    class Fields(ChunkBlock.Fields):
        names = (chunk_rest(), {'description': 'Null-terminated texts back to back'})


class NfsuCarPartAttribute(DeclarativeCompoundBlock):
    block_description = 'An attribute of a car part'

    class Fields(DeclarativeCompoundBlock.Fields):
        key = (
            IntegerBlock(length=4),
            {'description': 'Hash of the attribute\'s name (`NFSU_CAR_PART_ATTRIBUTES`: "TEXTURE_NAME", "RED"...)'},
        )
        value = (IntegerBlock(length=4), {'description': 'Value: a number, a hash or the offset of a name'})


class NfsuCarPartAttributes(ChunkBlock):
    block_description = 'Attributes of the car parts, a run of them per part'

    CHUNK_ID = 0x00034605

    class Fields(ChunkBlock.Fields):
        attributes = (records_to_chunk_end(NfsuCarPartAttribute(), 8), {'description': 'Attributes'})


class NfsuCarPart(DeclarativeCompoundBlock):
    block_description = (
        'A car part: a choice for one slot of a car (geometry with its meshes, a paint, a vinyl...). The stock car has '
        'the first part of level 0 of each slot (Speed1.exe 0x57d340); a wide body kit hides the body, bumpers, '
        'skirt and their decals, a part with EXCLUDEDECAL the slot it names (0x57ea80)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name_offset = (IntegerBlock(length=4), {'description': 'Offset of its shown name in the names chunk'})
        car = (
            IntegerBlock(length=4),
            {
                'description': 'Hash of the car (`NfsuCarTypeInfo.name`) or of a shared group (WHEELS, BRAKES, EXHAUST, '
                'PLATES, ANY)'
            },
        )
        part = (
            IntegerBlock(length=4),
            {'description': 'Hash of the part\'s name, e.g. of "350Z_KIT01_FRONT_BUMPER" (vinyls: of their texture)'},
        )
        brand = (
            IntegerBlock(length=4),
            {'description': 'Hash of its brand or group (BBS, GLOSS, METAL, PEARL...; paints: their category)'},
        )
        slot = (IntegerBlock(length=1), {'description': 'Slot (`NFSU_CAR_PART_SLOTS`)'})
        level = (IntegerBlock(length=1), {'description': 'Upgrade level, 0 stock'})
        index = (
            IntegerBlock(length=1),
            {
                'description': 'Index in its level (the number of a wide body kit, of its decals `<CAR>_WIDE<n>_...`); '
                'vinyls: their group'
            },
        )
        unused = (IntegerBlock(length=1), {'description': '0'})
        attributes_index = (IntegerBlock(length=4), {'description': 'Index of its first attribute'})
        attributes2_index = (IntegerBlock(length=4), {'description': 'Index of the first of its second attributes'})
        num_attributes = (IntegerBlock(length=2), {'description': 'Number of its attributes'})
        num_attributes2 = (IntegerBlock(length=2), {'description': 'Number of its second attributes'})
        meshes = (
            ArrayBlock(child=IntegerBlock(length=4), length=4),
            {
                'description': 'Mesh ids (`bin_hash` of the full mesh names) of levels of detail A, B, C, D, 0 for none; '
                'the game draws a missing one by the last found'
            },
        )


class NfsuCarParts(ChunkBlock):
    block_description = 'Car parts, sorted by car'

    CHUNK_ID = 0x00034604

    class Fields(ChunkBlock.Fields):
        parts = (records_to_chunk_end(NfsuCarPart(), 0x30), {'description': 'Parts'})


class NfsuCarPartDatabase(ChunkBlock):
    block_description = (
        'Car part database: the parts of every car (geometry, paints, vinyls, decals...), Speed1.exe 0x57c8b0'
    )

    CHUNK_ID = 0x80034602

    def matches_chunk(self, ctx) -> bool:
        # NFSU2's and NFSMW's (version 6) have other sub-chunks
        sub_chunks = peek_sub_chunks(ctx)
        return [x.id for x in sub_chunks] == [0x34603, 0x34606, 0x34605, 0x34604] and sub_chunks[0].length == 32

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [NfsuCarPartDatabaseHeader(), NfsuCarPartNames(), NfsuCarPartAttributes(), NfsuCarParts()],
            'Header, names, attributes, parts',
        )


def nfsu_car_part_name(names: bytes, offset: int) -> Optional[str]:
    """The text at `offset` of the names chunk, None outside it"""
    if not 0 <= offset < len(names):
        return None
    end = names.find(b'\0', offset)
    return names[offset : end if end >= 0 else len(names)].decode('latin-1')


class Nfsu2CarSlotGroupsOverride(DeclarativeCompoundBlock):
    block_description = 'The part groups of one car slot of one car, instead of the default ones'

    class Fields(DeclarativeCompoundBlock.Fields):
        car = (IntegerBlock(length=4), {'description': 'Hash of the car type name'})
        slot = (IntegerBlock(length=4), {'description': 'Car slot (`NFSU2_CAR_SLOTS`)'})
        groups = (ArrayBlock(child=IntegerBlock(length=4), length=2), {'description': 'Hashes of the two groups'})


class Nfsu2CarSlotGroups(ChunkBlock):
    block_description = (
        'The part groups each car slot offers (speed2.exe 0x6101e0): the parts of the first group, then of the second '
        '(0x61b980)'
    )

    CHUNK_ID = 0x00034607

    def matches_chunk(self, ctx) -> bool:
        return peek_chunk_length(ctx) >= 170 * 8 and (peek_chunk_length(ctx) - 170 * 8) % 16 == 0

    class Fields(ChunkBlock.Fields):
        groups = (
            ArrayBlock(child=ArrayBlock(child=IntegerBlock(length=4), length=2), length=170),
            {
                'description': 'Per car slot (`NFSU2_CAR_SLOTS`) the hashes of its two groups (the folders of '
                'CARS\\ with their meshes): 0xFFFFFFFF the car itself, 0 none'
            },
        )
        overrides = (
            records_to_chunk_end(Nfsu2CarSlotGroupsOverride(), 16),
            {'description': "Groups of a slot of one car (the hatchbacks' spoilers, the SUVs' mirrors...)"},
        )


class Nfsu2CarPartDatabaseHeader(ChunkBlock):
    block_description = 'Header of the NFSU2 car part database (version 6): the counts of its tables'

    CHUNK_ID = 0x00034603

    class Fields(ChunkBlock.Fields):
        list_links = (ArrayBlock(child=IntegerBlock(length=4), length=2), {'description': 'Run time slot (a list)'})
        version = (IntegerBlock(length=4, value_validator=Eq(6)), {'description': 'Version: 6 (NFSU: 5)'})
        run_time_slots = (
            ArrayBlock(child=IntegerBlock(length=4), length=4),
            {'description': 'Run time slots (pointers to the names and attribute lists, made at load)'},
        )
        attributes_pointer = (IntegerBlock(length=4), {'description': 'Run time slot (pointer to the attributes)'})
        num_attributes = (IntegerBlock(length=4), {'description': 'Number of attributes'})
        car_hashes_pointer = (IntegerBlock(length=4), {'description': 'Run time slot (pointer to the car hashes)'})
        num_car_hashes = (IntegerBlock(length=4), {'description': 'Number of car hashes'})
        models_pointer = (IntegerBlock(length=4), {'description': 'Run time slot (pointer to the model table)'})
        num_models = (IntegerBlock(length=4), {'description': 'Number of model table entries'})
        parts_pointer = (IntegerBlock(length=4), {'description': 'Run time slot (pointer to the parts)'})
        num_parts = (IntegerBlock(length=4), {'description': 'Number of parts'})


class Nfsu2CarPartAttributeLists(ChunkBlock):
    block_description = (
        "Attribute lists of the car parts (u16 values): at a part's `attributes` index its count, then the indices of "
        'its attributes'
    )

    CHUNK_ID = 0x0003460C

    class Fields(ChunkBlock.Fields):
        values = (records_to_chunk_end(IntegerBlock(length=2), 2), {'description': 'Counts and attribute indices'})


class Nfsu2CarPartModel(DeclarativeCompoundBlock):
    block_description = (
        'Model table entry: the mesh ids of a part, 2 meshes x levels of detail A..D. Templated: the mesh names are '
        '`<CAR>` + the text of `base` + the text of each value + `_<level of detail letter>`'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        templated = (IntegerBlock(length=1), {'description': '1: the values are names to complete, 0: mesh ids'})
        unk = (IntegerBlock(length=1), {'is_unknown': True})
        base = (IntegerBlock(length=2), {'description': 'Templated: offset / 4 of the middle of the names (`_KIT01`)'})
        values = (
            ArrayBlock(child=IntegerBlock(length=4), length=8),
            {
                'description': 'Per mesh and level of detail A..D: the mesh id, or templated the offset / 4 of the '
                "name's end (`_FRONT_BUMPER`) in the low 16 bits; 0xFFFFFFFF none"
            },
        )


class Nfsu2CarPartModels(ChunkBlock):
    block_description = 'Model table of the car parts'

    CHUNK_ID = 0x0003460A

    class Fields(ChunkBlock.Fields):
        models = (records_to_chunk_end(Nfsu2CarPartModel(), 36), {'description': 'Entries'})


class Nfsu2CarHashes(ChunkBlock):
    block_description = "Name hashes of the cars and shared part groups (WHEELS, SPOILER...), sorted: a part's `car`"

    CHUNK_ID = 0x0003460B

    class Fields(ChunkBlock.Fields):
        hashes = (records_to_chunk_end(IntegerBlock(length=4), 4), {'description': '`bin_hash` of the names'})


class Nfsu2CarPart(DeclarativeCompoundBlock):
    block_description = 'An NFSU2 car part: a choice for one slot of a car (geometry, paint, vinyl...)'

    class Fields(DeclarativeCompoundBlock.Fields):
        part = (IntegerBlock(length=4), {'description': 'Hash of the part'})
        slot = (IntegerBlock(length=1), {'description': 'Slot (`NFSU2_CAR_PART_SLOTS`)'})
        level_group = (
            IntegerBlock(length=1),
            {'description': 'Upgrade level x 32 + group number (0: the stock part; decals: their index)'},
        )
        templated = (
            IntegerBlock(length=1),
            {'description': "1: its model's mesh names start with the car's name (`Nfsu2CarPartModel`)"},
        )
        car = (IntegerBlock(length=1), {'description': 'Index of its car or part group among the car hashes'})
        name_offset = (IntegerBlock(length=2), {'description': 'Offset / 4 of its shown name in the names chunk'})
        attributes = (
            IntegerBlock(length=2),
            {'description': 'Index of its attribute list in the attribute lists, 0xFFFF none'},
        )
        model = (IntegerBlock(length=2), {'description': 'Index of its model table entry, 0xFFFF none'})


class Nfsu2CarParts(ChunkBlock):
    block_description = 'Car parts, sorted by car'

    CHUNK_ID = 0x00034604

    class Fields(ChunkBlock.Fields):
        parts = (records_to_chunk_end(Nfsu2CarPart(), 14), {'description': 'Parts'})
        padding = (chunk_rest(), {'description': 'Zeros up to a 4-byte boundary'})

    def write(self, data, ctx=None, name: str = '') -> bytes:
        # parts added or removed: the zeros up to a 4-byte boundary again
        if (len(data['parts']) * 14 + len(data['padding'])) % 4:
            data = {**data, 'padding': bytes(-len(data['parts']) * 14 % 4)}
        return super().write(data, ctx, name)


class Nfsu2CarPartDatabase(ChunkBlock):
    block_description = (
        'NFSU2 car part database (version 6): the parts of every car (geometry, paints, vinyls, decals...)'
    )

    CHUNK_ID = 0x80034602

    # the size of the model table entries (NFSMW's: 24)
    MODEL_SIZE = 36

    def matches_chunk(self, ctx) -> bool:
        sub_chunks = peek_sub_chunks(ctx)
        if [x.id for x in sub_chunks] != [0x34603, 0x34606, 0x3460C, 0x34605, 0x3460A, 0x3460B, 0x34604]:
            return False
        header = peek_chunk_payload(ctx, 8 + 60)[8:]
        count = int.from_bytes(header[0x30:0x34], 'little')
        return len(header) == 60 and count * self.MODEL_SIZE == sub_chunks[4].length

    # the counts of the header (`Nfsu2CarPartDatabaseHeader`) by the field of the sub-chunk with the items counted
    COUNTS = {'num_attributes': 'attributes', 'num_models': 'models', 'num_car_hashes': 'hashes', 'num_parts': 'parts'}

    def write(self, data, ctx=None, name: str = '') -> bytes:
        # items added to or removed from a table: the header counts them again
        sub_chunks = data['sub_chunks']
        header = sub_chunks[0]['data']
        lengths = {
            field: len(x['data'][field]) for x in sub_chunks[1:] for field in self.COUNTS.values() if field in x['data']
        }
        counts = {k: lengths[v] for k, v in self.COUNTS.items() if v in lengths and header.get(k) != lengths[v]}
        if counts:
            header = {**sub_chunks[0], 'data': {**header, **counts}}
            data = {**data, 'sub_chunks': [header, *sub_chunks[1:]]}
        return super().write(data, ctx, name)

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [
                Nfsu2CarPartDatabaseHeader(),
                NfsuCarPartNames(),
                Nfsu2CarPartAttributeLists(),
                NfsuCarPartAttributes(),
                Nfsu2CarPartModels(),
                Nfsu2CarHashes(),
                Nfsu2CarParts(),
            ],
            'Header, names, attribute lists, attributes, model table, car hashes, parts',
        )


class NfsmwCarPartModel(DeclarativeCompoundBlock):
    block_description = (
        "NFSMW's model table entry: the mesh ids of a part's levels of detail A..E (one mesh), templated as NFSU2's "
        '(`Nfsu2CarPartModel`)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        templated = (IntegerBlock(length=1), {'description': '1: the values are names to complete, 0: mesh ids'})
        unk = (IntegerBlock(length=1), {'is_unknown': True})
        base = (IntegerBlock(length=2), {'description': 'Templated: offset / 4 of the middle of the names (`_KIT00`)'})
        values = (
            ArrayBlock(child=IntegerBlock(length=4), length=5),
            {
                'description': "Per level of detail A..E: the mesh id, or templated the offset / 4 of the name's end "
                '(`_DAMAGE0_BODY`); 0xFFFFFFFF none'
            },
        )


class NfsmwCarPartModels(ChunkBlock):
    block_description = "Model table of NFSMW's car parts"

    CHUNK_ID = 0x0003460A

    class Fields(ChunkBlock.Fields):
        models = (records_to_chunk_end(NfsmwCarPartModel(), 24), {'description': 'Entries'})


class NfsmwCarPartDatabase(Nfsu2CarPartDatabase):
    block_description = (
        "NFSMW car part database (version 6): NFSU2's tables (`Nfsu2CarPartDatabase`), model entries of 5 levels of "
        'detail'
    )

    MODEL_SIZE = 24

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [
                Nfsu2CarPartDatabaseHeader(),
                NfsuCarPartNames(),
                Nfsu2CarPartAttributeLists(),
                NfsuCarPartAttributes(),
                NfsmwCarPartModels(),
                Nfsu2CarHashes(),
                Nfsu2CarParts(),
            ],
            'Header, names, attribute lists, attributes, model table, car hashes, parts',
        )


class NfsmwCarTypeInfo(DeclarativeCompoundBlock):
    block_description = (
        'An NFSMW car type (0xD0 bytes): its names and file, kind, default paint (no wheels: the attrib database '
        "`ecar` collection of its base model's, GLOBAL/attributes.bin)"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (UTF8Block(length=16), {'description': 'Name, e.g. "BMWM3GTRE46": the folder of its files'})
        base_model_name = (UTF8Block(length=16), {'description': 'Name of the model: the start of its mesh names'})
        geometry_path = (UTF8Block(length=32), {'description': 'Path of GEOMETRY.BIN'})
        manufacturer = (UTF8Block(length=16), {'description': 'Manufacturer, e.g. "BMW"'})
        name_hash = (IntegerBlock(length=4), {'description': 'Hash of `name`: the `car` of its parts'})
        unk0 = (BytesBlock(length=8), {'is_unknown': True})
        tyre_size = (
            IntegerBlock(length=1),
            {'description': 'Tyre size (inches): the rims fitting have it as OUTER_RADIUS'},
        )
        min_rim_size = (IntegerBlock(length=1), {'description': 'Smallest rim size (inches, INNER_RADIUS)'})
        max_rim_size = (IntegerBlock(length=1), {'description': 'Largest rim size (inches, INNER_RADIUS)'})
        unk1 = (BytesBlock(length=0x31), {'is_unknown': True})
        index = (IntegerBlock(length=4), {'description': 'Index of the car type'})
        kind = (IntegerBlock(length=4), {'description': '0 a racer, 1 a cop, 2 a traffic car'})
        class_hash = (
            IntegerBlock(length=4),
            {'description': 'Hash of its class (Racing, Cop, Traffic, BigTraffic, HugeTraffic)'},
        )
        unk2 = (BytesBlock(length=0x2B), {'is_unknown': True})
        skinned = (
            IntegerBlock(length=1),
            {'description': "1: the car skin is composited (the paint, a vinyl); 0: the car's own <CAR>_SKIN1"},
        )
        unk3 = (IntegerBlock(length=4), {'is_unknown': True})
        default_paint = (
            IntegerBlock(length=4),
            {'description': 'Hash of the part of its default paint (speed.exe 0x7594a0)'},
        )


class NfsmwCarTypeInfos(ChunkBlock):
    block_description = 'NFSMW car types: records of 0xD0 bytes'

    CHUNK_ID = 0x00034600
    ALIGNMENT = 0x10

    def matches_chunk(self, ctx) -> bool:
        length = peek_chunk_length(ctx) - 8
        return length > 0 and length % 0xD0 == 0 and length % 0x890 != 0 and length % 0xC90 != 0

    class Fields(ChunkBlock.Fields):
        car_types = (records_to_chunk_end(NfsmwCarTypeInfo(), 0xD0), {'description': 'Car types'})


class NfsmwCarSlotGroups(ChunkBlock):
    block_description = (
        "NFSMW's part groups of each car slot (speed.exe 0x7399f0): NFSU2's (`Nfsu2CarSlotGroups`) for 139 car slots"
    )

    CHUNK_ID = 0x00034607

    def matches_chunk(self, ctx) -> bool:
        length = peek_chunk_length(ctx) - 139 * 8
        return length >= 0 and length % 16 == 0 and (peek_chunk_length(ctx) - 170 * 8) % 16 != 0

    class Fields(ChunkBlock.Fields):
        groups = (
            ArrayBlock(child=ArrayBlock(child=IntegerBlock(length=4), length=2), length=139),
            {
                'description': 'Per car slot (`NFSMW_CAR_SLOTS`) the hashes of its two groups: 0xFFFFFFFF the car '
                'itself, 0 none'
            },
        )
        overrides = (
            records_to_chunk_end(Nfsu2CarSlotGroupsOverride(), 16),
            {
                'description': 'Groups of a slot of one car (the spoilers of the Porsches, the Carrera GT, the hatchbacks)'
            },
        )
