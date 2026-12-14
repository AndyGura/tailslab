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


class NfsuCarTypeWheel(DeclarativeCompoundBlock):
    block_description = (
        'A wheel of a car type (copied to the car configuration, Speed1.exe 0x57f2b0): X forward, Y left, Z up. The '
        'wheel mesh is scaled across by width / 0.184, the left wheels turned around. NFSU2 (speed2.exe 0x620ae0) puts '
        "the wheel mesh's outer face at the outer edge, an aftermarket rim scaled across by width / 0.184"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (ArrayBlock(child=DecimalBlock(length=4), length=3), {'description': 'Centre (x, y, z)'})
        unused_w = (IntegerBlock(length=4), {'description': '0'})
        radius = (DecimalBlock(length=4), {'description': 'Radius'})
        width = (DecimalBlock(length=4), {'description': 'Width'})
        right = (IntegerBlock(length=4), {'description': "1 for the right wheels (NFSU2: the wheel's index 0..3)"})
        outer_edge = (DecimalBlock(length=4), {'description': 'Y of the outer edge (+ left, - right)'})
        wide_body_outer_edge = (DecimalBlock(length=4), {'description': 'Y of the outer edge with a wide body kit'})
        unused = (BytesBlock(length=12), {'description': 'Zeros'})


class NfsuCarTypeInfo(DeclarativeCompoundBlock):
    block_description = 'A car type: its names, files, wheels, default paint (Speed1.exe 0x57c8b0, the table 0x734588)'

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (UTF8Block(length=32), {'description': 'Name, e.g. "350Z": the folder of its files'})
        base_model_name = (UTF8Block(length=32), {'description': 'Name of the model'})
        geometry_path = (UTF8Block(length=32), {'description': 'Path of GEOMETRY.BIN'})
        compressed_geometry_path = (UTF8Block(length=32), {'description': 'Path of GEOMETRY.LZC'})
        unk0 = (BytesBlock(length=0x40), {'is_unknown': True})
        manufacturer = (UTF8Block(length=16), {'description': 'Manufacturer, e.g. "NISSAN"'})
        name_hash = (IntegerBlock(length=4), {'description': 'Hash of `name`: the `car` of its parts'})
        unk1 = (BytesBlock(length=0x4C), {'is_unknown': True})
        wheels = (
            ArrayBlock(child=NfsuCarTypeWheel(), length=4),
            {'description': 'Wheels: front left, front right, rear right, rear left'},
        )
        unk2 = (BytesBlock(length=0xA74), {'is_unknown': True})
        vinyls = (
            IntegerBlock(length=4),
            {'description': '2: no CARS\\<car>\\VINYLS.BIN loaded (traffic cars; Speed1.exe 0x58bb50)'},
        )
        unk3 = (IntegerBlock(length=4), {'is_unknown': True})
        default_paint = (
            IntegerBlock(length=4),
            {'description': 'Hash of the part (`NfsuCarPart.part`) of its default BASE_PAINT (0x4bca40)'},
        )
        unk4 = (BytesBlock(length=0x30), {'is_unknown': True})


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
