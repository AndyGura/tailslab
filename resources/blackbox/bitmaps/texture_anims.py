from library.read_blocks import ArrayBlock, DeclarativeCompoundBlock, IntegerBlock
from library.read_blocks.misc.value_validators import Eq
from library.read_blocks.strings import UTF8Block
from resources.blackbox.chunks import ChunkBlock, ZeroChunk, chunks_field, records_to_chunk_end

# Animated textures of the Black Box games, the same layout in NFS HP2 PS2 (SLUS_203.62: LoaderTexturePack 0x100820,
# TextureAnimPack::InitAnims 0x1abc78, UpdateTextureAnimations 0x1abd80; the names of its symbol build) and NFSU
# (Speed1.exe 0x545d50 / 0x545ea0): texture packs, bundles and the track texture files carry one chunk 0xB0300100


class TextureAnimPackHeader(ChunkBlock):
    block_description = 'Animated textures header'

    CHUNK_ID = 0x30300101

    class Fields(ChunkBlock.Fields):
        version = (
            IntegerBlock(length=4, value_validator=Eq(1)),
            {'description': '1: the game ignores the chunk otherwise'},
        )
        runtime = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {
                'description': "Run time slots, 0 in the files: the animations' object (TextureAnimPack), a loaded flag, 0"
            },
        )


class TextureAnim(DeclarativeCompoundBlock):
    block_description = 'An animated texture (TextureAnim): its frames are textures shown one after the other'

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (UTF8Block(length=24), {'description': 'Name: the texture of frame 0 (not read)'})
        name_hash = (IntegerBlock(length=4), {'description': 'Hash of the name (GetTextureAnim looks it up by it)'})
        num_frames = (IntegerBlock(length=4), {'description': 'Amount of frames in the frames chunk'})
        frames_per_second = (
            IntegerBlock(length=4),
            {'description': 'Frames per second; 0: always frame 0 (SMOKE of NFS HP2 PS2 INGAMEB)'},
        )
        time_base = (
            IntegerBlock(length=4),
            {
                'description': "Clock of the animation, 60 Hz frame counters: 0 the game's (PS2 0x330c84: the race's), "
                "1 the other one (PS2 0x330c60: the water of NFS HP2 PS2's location 2; NFSU: 0 in every file)"
            },
        )
        runtime = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {'description': 'Run time slots, 0 in the files: its frames, whether they were all found, the frame shown'},
        )


class TextureAnimEntry(DeclarativeCompoundBlock):
    block_description = 'A frame of an animated texture (TextureAnimEntry)'

    class Fields(DeclarativeCompoundBlock.Fields):
        texture_hash = (IntegerBlock(length=4), {'description': "Name hash of the frame's texture"})
        runtime = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {
                'description': 'Run time slots, 0 in the files: its texture info and what the game copies from one '
                "frame's texture to another (PS2: the texture info's GS words at +0x90 / +0x94, NFSU: the Direct3D "
                'texture)'
            },
        )


class _TextureAnimRecords(ChunkBlock):
    block_description = 'Animated textures'

    CHUNK_ID = 0x30300102

    class Fields(ChunkBlock.Fields):
        animations = (records_to_chunk_end(TextureAnim(), 52), {'description': 'Animations'})


class _TextureAnimEntries(ChunkBlock):
    block_description = 'Frames of the animated textures'

    CHUNK_ID = 0x30300103

    class Fields(ChunkBlock.Fields):
        frames = (records_to_chunk_end(TextureAnimEntry(), 16), {'description': 'Frames'})


class TextureAnimPack(ChunkBlock):
    block_description = (
        'Animated textures (TextureAnimPack): every animation shows frame trunc(fps x time) % `num_frames` (the '
        "texture of a mesh drawing frame j's texture is replaced by frame (j + that) % `num_frames`'s), when every "
        'frame was loaded when the chunk was (any texture pack: NFS HP2 PS2 SLUS_203.62 TextureAnimPack::InitAnims '
        '0x1abc78, UpdateTextureAnimations 0x1abd80; NFSU Speed1.exe 0x545d50 / 0x545ea0: in the pack loaded last, '
        'with the option "animate textures")'
    )

    CHUNK_ID = 0xB0300100

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [TextureAnimPackHeader(), _TextureAnimRecords(), _TextureAnimEntries(), ZeroChunk()],
            "Header, animations (52-byte records) and their frames (16-byte records, every animation's back to back "
            'in record order)',
        )
