from io import SEEK_CUR
from typing import Callable, Dict, Iterator, List, NamedTuple, Optional, Tuple

from library.read_blocks import (
    ArrayBlock,
    BytesBlock,
    DataBlock,
    DeclarativeCompoundBlock,
    DelegateBlock,
    IntegerBlock,
    OwnSize,
)
from library.read_blocks.misc.value_validators import Eq, ValueValidator

# Black Box bundles (NFS Underground *.BUN, *.BIN, uncompressed *.lzc; NFS Hot Pursuit 2 PS2) are trees of chunks:
# 32-bit chunk id, 32-bit payload length, payload. Chunks with the highest bit of id set are containers of other
# chunks. A payload often starts with 0x11 bytes up to an offset aligned to 16 (vertices, textures: 128) bytes from the
# beginning of the file.
#
# A chunk block is a `ChunkBlock`: its `CHUNK_ID` and `ALIGNMENT` give the header fields (id, length, 0x11 filler),
# its `Fields` the rest, often records up to the end of the payload (`records_to_chunk_end`) or raw bytes
# (`chunk_rest`). `chunk_delegate` / `chunk_choice_index` pick the block of a chunk by its id.

CHUNK_ID_DESCRIPTION = 'Chunk ID'
CHUNK_LENGTH_DESCRIPTION = 'Length of the chunk payload in bytes (everything after this field)'
ELEVENS_DESCRIPTION = (
    'Alignment filler: a run of 0x11 bytes before the actual payload, so that the payload starts at an aligned offset'
)


def elevens_length(ctx, alignment: int = 0x10):
    """Length of 0x11 alignment filler: chunk payloads start at an offset aligned to 16 (vertices: 128) bytes from
    the beginning of the file"""
    return -ctx.buffer.tell() % alignment


class ElevensValidator(ValueValidator):
    """The filler holds 0x11 bytes only"""

    def validate(self, value) -> bool:
        return value == b'\x11' * len(value)

    def schema(self):
        return {'type': 'elevens'}

    def new_data(self):
        return b''

    def __str__(self):
        return 'only 0x11 bytes'


def chunk_id_field(chunk_id: int = None, description: str = CHUNK_ID_DESCRIPTION):
    """`chunk_id` field: the 32-bit id, `Eq(chunk_id)` (`chunk_delegate` picks the block by it)"""
    return (
        IntegerBlock(length=4, value_validator=Eq(chunk_id) if chunk_id is not None else None),
        {'description': description},
    )


def chunk_length_field(description: str = CHUNK_LENGTH_DESCRIPTION):
    """`chunk_length` field: length of the payload (everything after it), written from the written fields"""
    return (
        IntegerBlock(length=4, programmatic_value=OwnSize() - 8),
        {'usage': 'io,doc', 'description': description},
    )


def elevens_field(alignment: int = 0x10, check: bool = False):
    """`elevens` field: 0x11 filler up to the next offset aligned to `alignment` bytes from the beginning of the file;
    `check`: reading other bytes there raises"""
    return (
        BytesBlock(
            length=(lambda ctx: elevens_length(ctx, alignment), f'up to {alignment}-bytes alignment'),
            value_validator=ElevensValidator() if check else None,
        ),
        {'usage': 'io,doc', 'description': ELEVENS_DESCRIPTION},
    )


def chunk_payload_remaining(ctx) -> int:
    """Payload bytes of the chunk after the buffer position; `ctx`: the chunk block's read context"""
    return ctx.data('chunk_length') + 8 - ctx.local_buffer_pos


def records_to_chunk_end(child: DataBlock, record_size: int = None, doc: str = 'until the end of chunk') -> ArrayBlock:
    """Records from the field up to the end of the chunk payload: `record_size` bytes each, or read one by one until
    the end (records of any size)"""
    if record_size is None:
        return ArrayBlock(child=child, byte_length=(chunk_payload_remaining, doc))
    return ArrayBlock(child=child, length=(lambda ctx: chunk_payload_remaining(ctx) // record_size, doc))


def chunk_rest() -> BytesBlock:
    """Bytes from the field up to the end of the chunk payload"""
    return BytesBlock(length=(chunk_payload_remaining, 'up to the end of chunk'))


class ChunkBlock(DeclarativeCompoundBlock):
    """A chunk: the fields `chunk_id` (`Eq(CHUNK_ID)`, none for None), `chunk_length` (written from the written
    fields) and, with `ALIGNMENT`, `elevens` (0x11 filler up to that alignment, `CHECK_ELEVENS`: other bytes raise)
    come before the fields of its `Fields` class. A header field the `Fields` class declares itself (a length with a
    validator) is taken from it"""

    CHUNK_ID: Optional[int] = None
    ALIGNMENT: Optional[int] = None
    CHECK_ELEVENS = False

    @classmethod
    def declared_fields(cls):
        declared = super().declared_fields()
        by_name = {field[0]: field for field in declared}
        header = [
            by_name.get('chunk_id') or ('chunk_id', *chunk_id_field(cls.CHUNK_ID)),
            by_name.get('chunk_length') or ('chunk_length', *chunk_length_field()),
        ]
        if 'elevens' in by_name:
            header.append(by_name['elevens'])
        elif cls.ALIGNMENT:
            header.append(('elevens', *elevens_field(cls.ALIGNMENT, cls.CHECK_ELEVENS)))
        return header + [field for field in declared if field[0] not in _CHUNK_HEADER_FIELDS]


_CHUNK_HEADER_FIELDS = ('chunk_id', 'chunk_length', 'elevens')


class ZeroChunk(ChunkBlock):
    block_description = (
        'Padding chunk with id 0: filler between meaningful chunks, used for alignment. Payload has no meaning'
    )
    CHUNK_ID = 0

    class Fields(ChunkBlock.Fields):
        payload = (BytesBlock(length='chunk_length'), {'usage': 'io,doc', 'description': 'Filler bytes'})


class UnknownChunk(ChunkBlock):
    block_description = 'A chunk not decoded by the parser: header + raw payload'

    class Fields(ChunkBlock.Fields):
        payload = (BytesBlock(length='chunk_length'), {'description': 'Raw chunk payload'})


class ChunkHeader(NamedTuple):
    id: int
    # absolute offset of the payload
    offset: int
    length: int

    @property
    def end(self) -> int:
        return self.offset + self.length


def iter_chunks(buffer, start: int, end: int) -> Iterator[ChunkHeader]:
    """Headers of the chunks stored back to back from `start` up to `end` (absolute offsets): every chunk whose 8-byte
    header lies before `end` (the last payload may run past it). Seeks from header to header without reading
    payloads; leaves the buffer anywhere"""
    pos = start
    while pos + 8 <= end:
        buffer.seek(pos)
        header = buffer.read(8)
        if len(header) < 8:
            return
        chunk = ChunkHeader(int.from_bytes(header[:4], 'little'), pos + 8, int.from_bytes(header[4:], 'little'))
        yield chunk
        pos = chunk.end


def walk_chunks(buffer, start: int, end: int) -> List[ChunkHeader]:
    """`iter_chunks` as a list (check `headers[-1].end` against `end` for chunks filling the range exactly)"""
    return list(iter_chunks(buffer, start, end))


def walk_nfsu_chunk_ids(buffer, length: int) -> Optional[List[int]]:
    """Ids of the top-level chunks if the `length` bytes at the buffer position are a chunk bundle (chunk lengths add
    up to `length` exactly), else None. Buffer position is not changed"""
    pos = buffer.tell()
    try:
        chunks = walk_chunks(buffer, pos, pos + length)
        return [chunk.id for chunk in chunks] if (chunks[-1].end if chunks else pos) == pos + length else None
    finally:
        buffer.seek(pos)


def peek_chunk_id(ctx) -> int:
    chunk_id = int.from_bytes(ctx.buffer.read(4), 'little')
    ctx.buffer.seek(-4, SEEK_CUR)
    return chunk_id


def peek_chunk_length(ctx) -> int:
    pos = ctx.buffer.tell()
    try:
        ctx.buffer.seek(4, SEEK_CUR)
        return int.from_bytes(ctx.buffer.read(4), 'little')
    finally:
        ctx.buffer.seek(pos)


def peek_bytes(ctx, length: int, offset: int = None) -> bytes:
    """Up to `length` bytes at `offset` (absolute, default the buffer position). Buffer position is not changed"""
    pos = ctx.buffer.tell()
    try:
        if offset is not None:
            ctx.buffer.seek(offset)
        return ctx.buffer.read(length)
    finally:
        ctx.buffer.seek(pos)


def peek_chunk_payload(ctx, length: int) -> bytes:
    """Up to `length` first bytes of payload of the chunk at the buffer position. Buffer position is not changed"""
    return peek_bytes(ctx, min(length, peek_chunk_length(ctx)), ctx.buffer.tell() + 8)


def peek_sub_chunks(ctx) -> List[ChunkHeader]:
    """`walk_chunks` over the payload of the container chunk at the buffer position. Buffer position is not changed"""
    pos = ctx.buffer.tell()
    try:
        return walk_chunks(ctx.buffer, pos + 8, pos + 8 + peek_chunk_length(ctx))
    finally:
        ctx.buffer.seek(pos)


def _peek_sub_chunk_range(ctx, path: List[int]) -> Optional[Tuple[int, int]]:
    """Absolute start and end of the payload of the sub-chunk of the container chunk at the buffer position reached by
    the chunk ids of `path` (the first of each id among the sub-chunks of the one before; cut at the end of its
    container), None if there is none. Leaves the buffer anywhere"""
    start = ctx.buffer.tell() + 8
    end = start + peek_chunk_length(ctx)
    for chunk_id in path:
        chunk = next((c for c in iter_chunks(ctx.buffer, start, end) if c.id == chunk_id), None)
        if chunk is None:
            return None
        start, end = chunk.offset, min(chunk.end, end)
    return start, end


def peek_sub_chunk_payload(ctx, chunk_id: int) -> Optional[bytes]:
    """Payload of the first sub-chunk with `chunk_id` of the container chunk at the buffer position (cut at the end of
    the container), None if there is none. Buffer position is not changed"""
    pos = ctx.buffer.tell()
    try:
        found = _peek_sub_chunk_range(ctx, [chunk_id])
        if found is None:
            return None
        ctx.buffer.seek(found[0])
        return ctx.buffer.read(found[1] - found[0])
    finally:
        ctx.buffer.seek(pos)


def count_records(
    payload: bytes, header_size: int, record_size: Callable[[bytes, int], Optional[int]]
) -> Optional[int]:
    """Number of variable-size records back to back in `payload`: `record_size(payload, pos)` is the size of the record
    at `pos` (at least `header_size` bytes left there), None if it is not one. None unless they fill the payload"""
    pos = count = 0
    while pos + header_size <= len(payload):
        size = record_size(payload, pos)
        if size is None:
            return None
        pos += size
        count += 1
    return count if pos == len(payload) else None


def is_name_bytes(b: bytes, leftovers: bool = False) -> bool:
    """Fixed-length text field: printable ASCII, then zero bytes only (`leftovers`: a zero, then any bytes)"""
    text = b.split(b'\0', 1)[0]
    if leftovers:
        return len(text) < len(b) and all(0x20 <= x < 0x7F for x in text)
    return all(0x20 <= x < 0x7F for x in text) and not any(b[len(text) :])


def chunk_blocks_by_id(blocks: List[DataBlock]) -> Dict[int, List[int]]:
    """Chunk id -> indexes of blocks, from `Eq` validators of `chunk_id` fields, or the block's `chunk_ids` (a block
    taking a range of ids)"""
    blocks_by_id = {}
    for i, block in enumerate(blocks):
        ids = getattr(block, 'chunk_ids', None)
        if ids is None:
            # NfsuBinGeometry names its chunk id field "header"
            fields = getattr(block, 'field_blocks_map', {})
            chunk_id_block = fields.get('chunk_id') or fields.get('header')
            validator = chunk_id_block.value_validator if chunk_id_block else None
            ids = [validator.expected_value] if validator is not None and hasattr(validator, 'expected_value') else []
        for chunk_id in ids:
            blocks_by_id.setdefault(chunk_id, []).append(i)
    return blocks_by_id


def chunk_choice_index(blocks: List[DataBlock], fallback: Optional[int]):
    """`choice_index` of a `DelegateBlock` of chunks: the block for the chunk id at the buffer position. Blocks with
    `matches_chunk(ctx)` (peeks the chunk) are tried first and picked only if it returns True: that's how chunks with
    the same id but different layout (NFSU, NFSU2, NFSMW) are told apart. Unknown ids: `fallback`, or an exception"""
    blocks_by_id = {
        chunk_id: sorted(indexes, key=lambda i: getattr(blocks[i], 'matches_chunk', None) is None)
        for chunk_id, indexes in chunk_blocks_by_id(blocks).items()
    }

    def choice_index(ctx, **_) -> int:
        chunk_id = peek_chunk_id(ctx)
        for i in blocks_by_id.get(chunk_id, []):
            matches_chunk = getattr(blocks[i], 'matches_chunk', None)
            if matches_chunk is None or matches_chunk(ctx):
                return i
        if fallback is None:
            raise Exception(f'Unknown chunk: Chunk{chunk_id:08X}')
        return fallback

    return choice_index


def _chunk_seed(ctx, block: DataBlock) -> Dict:
    # chunk id and payload length are known without parsing: lets code pick chunks by id without loading all of them,
    # the GUI's chunk list shows them
    fields = getattr(block, 'field_blocks_map', {})
    id_field = 'chunk_id' if 'chunk_id' in fields else 'header' if 'header' in fields else None
    seed = {id_field: peek_chunk_id(ctx)} if id_field else {}
    if id_field == 'chunk_id' and 'chunk_length' in fields:
        seed['chunk_length'] = peek_chunk_length(ctx)
    return seed


def peek_sub_chunk_bytes(ctx, path: List[int], offset: int = 0, length: Optional[int] = None, alignment: int = 0):
    """Bytes of a sub-chunk of the chunk at the buffer position, read without parsing it: the sub-chunk reached by the
    chunk ids of `path` (the first of each id among the sub-chunks of the one before), `length` bytes (None: up to its
    end) at `offset` of its fields (after the 0x11 filler of `alignment`). None when missing. The buffer position is
    kept"""
    pos = ctx.buffer.tell()
    try:
        found = _peek_sub_chunk_range(ctx, path)
        if found is None:
            return None
        start, end = found
        if alignment:
            start += -start % alignment
        ctx.buffer.seek(start + offset)
        return ctx.buffer.read(max(0, (end - start - offset) if length is None else min(length, end - start - offset)))
    finally:
        ctx.buffer.seek(pos)


def peek_sub_chunk_text(ctx, path: List[int], offset: int = 0, length: Optional[int] = None, alignment: int = 0):
    """Text in a sub-chunk of the chunk at the buffer position (`peek_sub_chunk_bytes`), up to the first zero,
    Latin-1. None when missing or empty. The buffer position is kept"""
    raw = peek_sub_chunk_bytes(ctx, path, offset, length, alignment)
    return (raw.split(b'\0', 1)[0].decode('latin-1').strip() or None) if raw is not None else None


def file_label(path: Optional[str]) -> Optional[str]:
    """A file path as a chunk's label: the file name without folders and extension"""
    name = (path or '').replace('\\', '/').split('/')[-1]
    return name.rsplit('.', 1)[0] if '.' in name else name or None


def _chunk_label(ctx, block: DataBlock) -> Optional[str]:
    peek_label = getattr(block, 'peek_label', None)
    try:
        return peek_label(ctx) if peek_label else None
    except Exception:
        return None


def chunk_delegate(possible_blocks: List[DataBlock]) -> DelegateBlock:
    """One chunk of any of given kinds, picked by chunk id. Unknown chunks are read as `UnknownChunk`. Chunks are
    lazy parts: in lazy read context, the chosen block is parsed on first access, named by its block's
    `peek_label(ctx)` (the name in its header, read without parsing it) for the GUI"""
    blocks = list(possible_blocks) + [UnknownChunk()]
    return DelegateBlock(
        possible_blocks=blocks,
        choice_index=(
            chunk_choice_index(blocks[:-1], fallback=len(blocks) - 1),
            'by chunk id (and layout, if several kinds share the id), `UnknownChunk` for unknown ids',
        ),
        part_length=lambda ctx: 8 + peek_chunk_length(ctx),
        part_seed=_chunk_seed,
        part_label=_chunk_label,
    )


def chunks_field(
    possible_blocks: List[DataBlock],
    description: str,
    byte_length=(chunk_payload_remaining, 'until the end of chunk'),
):
    """Field with chunks (`chunk_delegate`) back to back up to the end of the chunk payload (sub-chunks of a container
    chunk), or in `byte_length` bytes (a block parameter)"""
    return (
        ArrayBlock(byte_length=byte_length, child=chunk_delegate(possible_blocks)),
        {'description': description},
    )


class RecordsChunk(ChunkBlock):
    """A chunk of variable-size records back to back up to the end of its payload (its field:
    `records_to_chunk_end(child)`). `RECORD_HEADER_SIZE` and `record_size(payload, pos)` measure them
    (`count_records`): `matches_chunk` takes a payload they fill exactly, with at least `MIN_RECORDS` records"""

    RECORD_HEADER_SIZE: int = None
    MIN_RECORDS = 0

    @staticmethod
    def record_size(payload: bytes, pos: int) -> Optional[int]:
        raise NotImplementedError

    @classmethod
    def records_amount(cls, payload: bytes) -> Optional[int]:
        return count_records(payload, cls.RECORD_HEADER_SIZE, cls.record_size)

    def matches_chunk(self, ctx) -> bool:
        amount = self.records_amount(peek_chunk_payload(ctx, peek_chunk_length(ctx)))
        return amount is not None and amount >= self.MIN_RECORDS


def find_chunk_indices(chunks: list, chunk_id: int) -> List[int]:
    """The indices of the chunks `chunk_id` in a chunk list of parsed data (a `chunks_field`, `sub_chunks`: delegate
    values), in order; the id of an unloaded lazy chunk is read without parsing it"""
    return [i for i, x in enumerate(chunks) if isinstance(x['data'], dict) and x['data'].get('chunk_id') == chunk_id]


def find_chunks(chunks: list, chunk_id: int) -> List[dict]:
    """The data of the chunks `chunk_id` in a chunk list of parsed data (`find_chunk_indices`), in order"""
    return [chunks[i]['data'] for i in find_chunk_indices(chunks, chunk_id)]


def find_chunk_index(chunks: list, chunk_id: int) -> Optional[int]:
    """The index of the first chunk `chunk_id` in a chunk list of parsed data (`find_chunks`), None without one"""
    return next(
        (i for i, x in enumerate(chunks) if isinstance(x['data'], dict) and x['data'].get('chunk_id') == chunk_id), None
    )


def find_chunk(chunks: list, chunk_id: int) -> Optional[dict]:
    """The data of the first chunk `chunk_id` in a chunk list of parsed data (`find_chunks`), None without one"""
    index = find_chunk_index(chunks, chunk_id)
    return None if index is None else chunks[index]['data']
