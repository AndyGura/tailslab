from library.read_blocks import (
    ArrayBlock,
    BytesBlock,
    DeclarativeCompoundBlock,
    EnumByteBlock,
    IntegerBlock,
)
from library.read_blocks.misc.value_validators import Eq
from library.read_blocks.strings import UTF8Block
from resources.blackbox.chunks import (
    ChunkBlock,
    ZeroChunk,
    chunk_rest,
    chunks_field,
    peek_chunk_length,
    peek_chunk_payload,
    peek_sub_chunk_text,
    records_to_chunk_end,
)

# Image compression types (TEXCOMP_* of the game), as found in texture info entries
NFSU_TEXTURE_COMPRESSION_TYPES = [
    (0x00, 'DEFAULT'),
    (0x04, '4BIT'),
    (0x08, '8BIT'),
    (0x10, '16BIT'),
    (0x18, '24BIT'),
    (0x20, '32BIT'),
    (0x21, 'DXT'),
    (0x22, 'DXTC1'),
    (0x24, 'DXTC3'),
    (0x26, 'DXTC5'),
]


_RT = 'Run time slot (written by the game), 0 in the files'


class NfsuTexturePackHeader(ChunkBlock):
    block_description = (
        "Texture pack header: name and original file path. NFSU (Speed1.exe 0x5453d0) uses it in place as the pack's "
        'record'
    )

    CHUNK_ID = 0x33310001

    class Fields(ChunkBlock.Fields):
        chunk_length = (IntegerBlock(length=4, value_validator=Eq(124)), {'usage': 'io,doc'})
        version = (
            IntegerBlock(length=4),
            {'description': 'Texture pack version, not checked: 4 in NFSU, 5 in NFSU2 (4 in a few car VINYLS.BIN)'},
        )
        name = (UTF8Block(length=28), {'description': 'Texture pack name, e.g. "TRACK"'})
        file_path = (
            UTF8Block(length=64),
            {'description': 'Path of the texture pack in the original development environment'},
        )
        hash = (
            IntegerBlock(length=4),
            {
                'description': 'Black Box hash of `file_path` (`bin_hash`): NFSU pairs the info container with its data '
                'container by it (the data header 0x33320001 holds it too)'
            },
        )
        unk = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': '0 in every NFSU and NFSU2 file, no reader found', 'is_unknown': True},
        )
        loaded = (IntegerBlock(length=4), {'description': _RT + ': 1 when the pack is loaded'})
        pack = (IntegerBlock(length=4), {'description': _RT + ": the pack's object (Speed1.exe 0x5457f0)"})
        hashes_pointer = (IntegerBlock(length=4), {'description': _RT + ': the hashes chunk'})
        locations_pointer = (IntegerBlock(length=4), {'description': _RT + ": the car pack's texture locations chunk"})


class NfsuTextureHashes(ChunkBlock):
    block_description = (
        'Hashes of texture names, one per texture, sorted: NFSU finds a texture by binary search of them '
        '(Speed1.exe 0x5461c0)'
    )

    CHUNK_ID = 0x33310002

    class Fields(ChunkBlock.Fields):
        hashes = (
            records_to_chunk_end(ArrayBlock(child=IntegerBlock(length=4), length=2), 8),
            {
                'description': 'Texture name hash and a run time slot (the texture info once loaded, 0 in the files), per texture'
            },
        )


class NfsuTextureInfo(DeclarativeCompoundBlock):
    block_description = (
        'Texture info: name, size, format, location of its data and how it is drawn. NFSU, NFSU2 and NFSMW use it in '
        'place: Speed1.exe 0x40f3d0 / speed2.exe 0x5bcc30 / speed.exe 0x6c68b0 set the draw states from it, 0x407db0 '
        '/ 0x5ce170 / 0x6ddd90 create the Direct3D texture'
    )
    serializer = 'PackTextureSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        unk0 = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {
                'description': "Run time slots, 0 in the files: the texture's format record (0x33310005, set by "
                '0x545900), then two values no code was found to use'
            },
        )
        name = (UTF8Block(length=24), {'description': 'Texture name'})
        name_hash = (
            IntegerBlock(length=4),
            {'description': 'Hash of the name (`bin_hash`): texture id used by meshes; the infos are sorted by it'},
        )
        class_name_hash = (
            IntegerBlock(length=4),
            {
                'description': 'Hash of a class name of the tool, not read: 0x001a93cf for 96 % of the NFSU textures, '
                '0x1b81e7b0 for roads and sidewalks',
                'is_unknown': True,
            },
        )
        image_parent_hash = (
            IntegerBlock(length=4),
            {
                'description': 'Name hash of the texture holding the image (0: this one), resolved at load '
                '(0x545900); 0 in every NFSU file'
            },
        )
        image_placement = (IntegerBlock(length=4), {'description': 'Offset of image data in the data chunk'})
        palette_placement = (IntegerBlock(length=4), {'description': 'Offset of palette in the data chunk'})
        image_size = (IntegerBlock(length=4), {'description': 'Size of image data, including mipmaps'})
        palette_size = (IntegerBlock(length=4), {'description': 'Size of palette, 0 if there is no palette'})
        base_image_size = (IntegerBlock(length=4), {'description': 'Size of the full-size image (without mipmaps)'})
        width = (IntegerBlock(length=2), {'description': 'Image width: a power of two, or NFSU creates no texture'})
        height = (IntegerBlock(length=2), {'description': 'Image height: a power of two'})
        shift_width = (IntegerBlock(length=1), {'description': 'Log2 of width (not read by NFSU)'})
        shift_height = (IntegerBlock(length=1), {'description': 'Log2 of height (not read by NFSU)'})
        image_compression_type = (
            EnumByteBlock(enum_names=NFSU_TEXTURE_COMPRESSION_TYPES),
            {
                'description': "Image format of the tool. NFSU creates the texture of the format chunk's Direct3D "
                'format, not of this; it sets it to 0x20 when it expands an 8-bit texture to A8R8G8B8 at load '
                "(0x407db0), and the car skin composite reads the target DUMMY_SKIN's (0x5a8a50: 32-bit). 0x80 and 0x81 "
                "(not named): a car vinyl's 8-bit indexes of at most 16 / 64 colours (its part's NUMCOLOURS, read only "
                'by the 8-bit composite 0x5a8e90, which the PC files never take)'
            },
        )
        palette_compression_type = (
            IntegerBlock(length=1),
            {'description': '0 in every NFSU file, not read', 'is_unknown': True},
        )
        num_palette_entries = (
            IntegerBlock(length=2),
            {'description': 'Amount of palette colors (256 for every 8-bit texture of NFSU; not read)'},
        )
        num_mipmap_levels = (
            IntegerBlock(length=1),
            {
                'description': 'Amount of mipmap levels, the full-size image included: NFSU creates the texture with as '
                'many (0x407db0)'
            },
        )
        tilable_uv = (
            IntegerBlock(length=1),
            {
                'description': 'Repeats: bit 0 in S, bit 1 in T (every scrolling texture has it). NFSU and NFSU2 do '
                'not read it (their effects wrap every texture); NFSMW wraps where the bit is set, else clamps '
                '(speed.exe 0x6c68b0)',
            },
        )
        bias_level = (
            IntegerBlock(length=1),
            {'description': 'Not read by NFSU (no mipmap bias is set); 1 only on SHADOWRAMP', 'is_unknown': True},
        )
        rendering_order = (
            IntegerBlock(length=1),
            {
                'description': 'Draw order 0..7: the games draw the triangles of its textures in buckets by this '
                'order, then by effect (Speed1.exe 0x40f0f0, 0x40ed50; speed2.exe 0x5ceb30: bucket order x 23 + '
                'effect; NFSMW speed.exe 0x6e0200: order 0 sorted by effect and shadow level, the others after it in '
                'ascending order)'
            },
        )
        scroll_type = (
            IntegerBlock(length=1),
            {
                'description': 'Texture scrolling (option "animate textures"; Speed1.exe 0x40f3d0: world effects only; '
                'speed2.exe 0x5bcc30, 0x48b450 and speed.exe 0x6c68b0: every effect with a TEXTUREOFFSET: NFSU2 world, '
                'skymorph, runwaylight; NFSMW world, worldreflect, worldnormalmap, sky): '
                '0 none, 1 smooth (offset = fraction of time x speed / unit, time in s), 2 in steps of '
                '`scroll_time_step` / 256 s, 3 fixed offset (-`offset_s` / unit, -`offset_t` / unit); the unit is '
                '32768 in NFSU, 1024 in NFSU2 and NFSMW; the offset is added to the texture coordinates'
            },
        )
        used_flag = (IntegerBlock(length=1), {'description': _RT + ': set when a mesh uses the texture, never read'})
        apply_alpha_sorting = (
            IntegerBlock(length=1),
            {
                'description': '1: drawn in a second set of buckets after all the others (NFSU 0x40f0f0); no depth sort. '
                'NFSMW reads 2 only (by depth after the others), set at load for SFX_TRACKBARRIER textures'
            },
        )
        alpha_usage_type = (
            IntegerBlock(length=1),
            {
                'description': '1: alpha test, drawn where the shaded alpha is above 0xAA in NFSU (D3DCMP_GREATER, '
                'Speed1.exe 0x40f3d0, 0x408b20), 0x5f in NFSU2 and NFSMW (speed2.exe 0x5bcc30, speed.exe 0x6c68b0); '
                'other values (0, 2) no alpha test'
            },
        )
        alpha_blend_type = (
            IntegerBlock(length=1),
            {
                'description': 'Blending (Speed1.exe 0x40f3d0, speed2.exe 0x5bcc30, speed.exe 0x6c68b0): 0 none, depth '
                'written; 2 added (SRCALPHA, ONE); NFSMW 3 (ZERO, INVSRCCOLOR); NFSU2 / NFSMW 5 (DESTALPHA, '
                'INVDESTALPHA: the race maps) and 6 (DESTALPHA, ONE); others alpha blended (SRCALPHA, INVSRCALPHA). '
                "Blended textures write no depth (but with NFSU's car effect), and meshes of the worldheadlight effect "
                'draw them with the world effect (NFSU2: added ones with worldnofog). NFSMW culls the back faces of '
                'opaque textures without alpha test and `flags` bit 1, and of blended car parts'
            },
        )
        flags = (
            IntegerBlock(length=1),
            {'description': 'NFSMW: bit 1 drawn from both sides; NFSU and NFSU2 do not read it', 'is_unknown': True},
        )
        scroll_time_step = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'Step of `scroll_type` 2 in 1/256 s (256 in every NFSU file; NFSU2 also 38..76)'},
        )
        scroll_speed_s = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'Scrolling speed in S, in 1/32768 (NFSU) or 1/1024 (NFSU2: speed2.exe 0x78d964) of the '
                'texture per second; per step of `scroll_time_step` for `scroll_type` 2 (Speed1.exe 0x40ec20: the '
                'number of whole steps x speed)'
            },
        )
        scroll_speed_t = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'Scrolling speed in T, in 1/32768 (NFSU) or 1/1024 (NFSU2) of the texture per second; '
                'per step for `scroll_type` 2'
            },
        )
        offset_s = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'Offset of `scroll_type` 3, 1/32768 (NFSU) or 1/1024 (NFSU2)'},
        )
        offset_t = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'Offset of `scroll_type` 3, 1/32768 (NFSU) or 1/1024 (NFSU2)'},
        )
        scale_s = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'Not read by NFSU (256)', 'is_unknown': True},
        )
        scale_t = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'Not read by NFSU (256)', 'is_unknown': True},
        )
        unk1 = (
            BytesBlock(length=22),
            {
                'description': 'Padding (2 bytes), then run time slots, 0 in the files: the pack, the parent texture, '
                'the image and palette data, a value set by movie textures',
            },
        )


class NfsuStreamEntry(DeclarativeCompoundBlock):
    block_description = (
        'NFSU2 / NFSMW location of an item a pack loads on its own (a texture of a streamed texture pack 0x33310003, a '
        'mesh of a car GEOMETRY.BIN 0x00134004): NFSU2 reads it into a buffer of `size` bytes and decompresses a '
        'compressed one (JDLZ, HUFF, COMP; speed2.exe 0x48d100, 0x48cf90)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name_hash = (IntegerBlock(length=4), {'description': 'Hash of the name: the texture or mesh id'})
        offset = (
            IntegerBlock(length=4),
            {
                'description': 'Offset of the stored item in the file (absolute: the first one is the start of the '
                'data chunk payload; a mesh: from the start of its pack)'
            },
        )
        compressed_size = (IntegerBlock(length=4), {'description': 'Size of the stored item'})
        size = (IntegerBlock(length=4), {'description': 'Size of the uncompressed item'})
        unused = (IntegerBlock(length=1), {'description': '0 in every file, not read'})
        flags = (
            IntegerBlock(length=1),
            {'description': '1: compressed; run time bits 0x10 loading, 0x20 unloading'},
        )
        references = (IntegerBlock(length=2), {'description': _RT + ': reference count'})
        data = (IntegerBlock(length=4), {'description': _RT + ': the loaded item'})


class NfsuCompressedTexture(NfsuStreamEntry):
    block_description = 'Location of a compressed texture in the texture pack file (`NfsuStreamEntry`)'
    serializer = 'PackTextureSerializer'


class NfsuCompressedTextures(ChunkBlock):
    block_description = (
        'NFSU2 compressed texture pack: locations of textures, one per texture. Every '
        'texture is compressed separately (JDLZ or HUFF) and holds its image data and palette, followed by its texture '
        'info (124 bytes, at size - 0x9c) and pixel format (32 bytes, at size - 0x20; speed2.exe 0x494c10). Such a '
        'pack has no texture infos and formats chunks'
    )

    CHUNK_ID = 0x33310003

    class Fields(ChunkBlock.Fields):
        textures = (
            records_to_chunk_end(NfsuCompressedTexture(), 24),
            {'description': 'Compressed textures'},
        )


class NfsuTextureLocation(DeclarativeCompoundBlock):
    block_description = 'Where the compressed data of a texture is in the texture data chunk (NFSU car packs, 20 bytes)'

    class Fields(DeclarativeCompoundBlock.Fields):
        name_hash = (IntegerBlock(length=4), {'description': 'Hash of the texture name'})
        offset = (
            IntegerBlock(length=4),
            {
                'description': 'File offset of the texture data (JDLZ: its levels and palette): the data of the next '
                'texture starts at `offset + size`'
            },
        )
        size = (IntegerBlock(length=4), {'description': 'Size of the compressed texture data in bytes'})
        flags = (
            IntegerBlock(length=4),
            {
                'description': '0x100 in every file: byte 1 the flags (bit 0 compressed; 0x10 loading, 0x20 unloading '
                'at run time), the high half a run time reference count (Speed1.exe 0x53e6c0)'
            },
        )
        unk = (IntegerBlock(length=4), {'description': _RT + ': the loaded texture data'})


class NfsuTextureLocations(ChunkBlock):
    block_description = (
        'NFSU car texture pack: where the compressed data of each texture is, in the order of the texture infos (20-byte '
        'records; NFSU2 and NFSMW keep their compressed textures table under this id, `NfsuCompressedTextures`). Each '
        "texture is JDLZ-compressed apart, the infos' placements count in the textures uncompressed back to back"
    )

    CHUNK_ID = 0x33310003

    class Fields(ChunkBlock.Fields):
        textures = (records_to_chunk_end(NfsuTextureLocation(), 20), {'description': 'Texture data locations'})

    def matches_chunk(self, ctx) -> bool:
        # NFSU2's 24-byte records have other values there
        payload = peek_chunk_payload(ctx, peek_chunk_length(ctx))
        return (
            len(payload) > 0
            and len(payload) % 20 == 0
            and all(payload[i + 12 : i + 20] == b'\0\1\0\0\0\0\0\0' for i in range(0, len(payload), 20))
        )


class NfsuTextureInfos(ChunkBlock):
    block_description = 'Texture infos, one per texture'

    CHUNK_ID = 0x33310004

    class Fields(ChunkBlock.Fields):
        textures = (
            records_to_chunk_end(NfsuTextureInfo(), 124),
            {'description': 'Texture infos'},
        )


class NfsuTextureFormat(DeclarativeCompoundBlock):
    block_description = 'Exact pixel format of a texture (the "platform info" NFSU keeps the Direct3D texture in)'

    class Fields(DeclarativeCompoundBlock.Fields):
        unk0 = (
            ArrayBlock(child=IntegerBlock(length=4), length=5),
            {
                'description': 'Two run time slots (links of the list of created textures, 0x78daa0), then the blend '
                'states of the tool, not read: alpha blending on (= `alpha_blend_type` != 0), source 5 (SRCALPHA), '
                'destination 6 (INVSRCALPHA) or 2 (ONE: `alpha_blend_type` 2)'
            },
        )
        format = (
            IntegerBlock(length=4),
            {
                'description': 'Direct3D format: FourCC "DXT1" (0x31545844), "DXT3", "DXT5", 0x15 (A8R8G8B8) or 0x29 '
                '(8-bit with palette)'
            },
        )
        unk1 = (
            BytesBlock(length=8),
            {'description': 'Run time slots, 0 in the files: the IDirect3DTexture9, the draw bucket of the frame'},
        )


class NfsuTextureFormats(ChunkBlock):
    block_description = (
        'Pixel formats of textures, one per texture; NFSU ignores a pack with fewer or more of them than infos '
        '(Speed1.exe 0x5453d0)'
    )

    CHUNK_ID = 0x33310005

    class Fields(ChunkBlock.Fields):
        formats = (
            records_to_chunk_end(NfsuTextureFormat(), 32),
            {'description': 'Formats'},
        )


class NfsuTexturePackInfo(ChunkBlock):
    block_description = 'Texture pack info container: header, hashes, infos, formats'

    CHUNK_ID = 0xB3310000

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [
                NfsuTexturePackHeader(),
                NfsuTextureHashes(),
                NfsuCompressedTextures(),
                NfsuTextureInfos(),
                NfsuTextureFormats(),
                ZeroChunk(),
                NfsuTextureLocations(),
            ],
            'Child chunks',
        )


class NfsuTextureData(ChunkBlock):
    block_description = (
        'Pixel data of all textures of the pack, from the payload aligned to 0x80 bytes. Texture infos point to it. '
        'NFSU copies the mipmap levels back to back (`base_image_size` >> 2 per level) into the Direct3D texture and '
        'turns 8-bit textures into A8R8G8B8 by their palettes (B, G, R, A) (Speed1.exe 0x407db0)'
    )

    CHUNK_ID = 0x33320002
    ALIGNMENT = 0x80

    class Fields(ChunkBlock.Fields):
        data = (
            chunk_rest(),
            {'description': 'Image data and palettes'},
        )


class NfsuTexturePackDataContainer(ChunkBlock):
    block_description = (
        "Texture pack data container: a header 0x33320001 (run time links, 1, the header's `hash`, run time slots; "
        'kept as raw bytes), a zero chunk, the pixel data'
    )

    CHUNK_ID = 0xB3320000

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field([NfsuTextureData(), ZeroChunk()], 'Child chunks')


class NfsuTexturePack(ChunkBlock):
    block_description = (
        'Texture pack (TPK): a container of texture infos and their pixel data. Standalone '
        'in car TEXTURES.BIN and TRACKS/TEXnnnnTRACK.BIN, embedded in track bundles'
    )
    serializer = 'NfsuTexturePackSerializer'

    CHUNK_ID = 0xB3300000

    def peek_label(self, ctx):
        # the name of the header (`NfsuTexturePackHeader` in the info container, after the version)
        return peek_sub_chunk_text(ctx, [0xB3310000, 0x33310001], 4, 28)

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field([NfsuTexturePackInfo(), NfsuTexturePackDataContainer(), ZeroChunk()], 'Child chunks')
