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


class NfsuCarTypeWheel(DeclarativeCompoundBlock):
    block_description = (
        'A wheel of a car type (copied to the car configuration, Speed1.exe 0x57f2b0): X forward, Y left, Z up. The '
        'wheel mesh is scaled across by width / 0.184, the left wheels turned around'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (ArrayBlock(child=DecimalBlock(length=4), length=3), {'description': 'Centre (x, y, z)'})
        unused_w = (IntegerBlock(length=4), {'description': '0'})
        radius = (DecimalBlock(length=4), {'description': 'Radius'})
        width = (DecimalBlock(length=4), {'description': 'Width'})
        right = (IntegerBlock(length=4), {'description': '1 for the right wheels'})
        outer_edge = (DecimalBlock(length=4), {'description': 'Y of the outer edge'})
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
