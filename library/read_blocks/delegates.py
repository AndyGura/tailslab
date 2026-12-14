import traceback
from typing import List, Dict, Tuple, Any, Optional

from library.context import ReadContext, WriteContext, DocumentationContext
from library.exceptions import BlockDefinitionException, DataIntegrityException
from library.lazy import lazy_unpack, unloaded_slot
from library.read_blocks.basic import BytesBlock, DataBlock
from library.read_blocks.references import is_static_param, param_value
from library.read_blocks.strings import UTF8Block
from library.utils.id import join_id


class DelegateBlock(DataBlock):
    serializer = 'DelegateBlockSerializer'

    # `part_length(ctx) -> int`: exact amount of bytes the delegated data takes, known before reading it. When given,
    # the data is read as an unloaded `LazyDict` in lazy read context (see library/lazy.py), seeded with values from
    # `part_seed(ctx, block) -> dict`, named by `part_label(ctx, block) -> str | None` (`Slot.label`)
    def __init__(
        self,
        possible_blocks: List[DataBlock],
        choice_index=None,
        part_length=None,
        part_seed=None,
        part_label=None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.possible_blocks = possible_blocks
        self.choice_index = choice_index
        self.part_length = part_length
        self.part_seed = part_seed
        self.part_label = part_label

    @property
    def schema(self) -> Dict:
        choice_index_doc = self.choice_index
        if isinstance(choice_index_doc, tuple):
            (_, choice_index_doc) = choice_index_doc
        if callable(choice_index_doc):
            try:
                choice_index_doc = str(choice_index_doc(DocumentationContext()))
            except:
                choice_index_doc = 'custom_func'
        return {
            **super().schema,
            'possible_resource_schemas': [block.schema for block in self.possible_blocks],
            'choice_index': choice_index_doc,
        }

    # For auto-generated documentation only
    @property
    def size_doc_str(self):
        int_min = None
        int_max = 0
        possible_size_docs = [x.size_doc_str for x in self.possible_blocks]
        if len(possible_size_docs) > 0 and all(x == possible_size_docs[0] for x in possible_size_docs):
            return possible_size_docs[0]
        for size_doc in possible_size_docs:
            try:
                size = int(size_doc)
                int_min = min(int_min, size) if int_min is not None else size
                int_max = max(int_max, size)
            except ValueError:
                splt = size_doc.split('..')
                if len(splt) == 2:
                    try:
                        int_min = min(int_min, int(splt[0])) if int_min is not None else int(splt[0])
                    except ValueError:
                        return '?'
                    if int_max < float('Inf'):
                        try:
                            int_max = max(int_max, int(splt[1]))
                        except ValueError:
                            int_max = float('Inf')
                else:
                    return '?'
        if int_min == int_max:
            return str(int_min)
        if int_max == float('Inf'):
            if int_min == 0:
                return '?'
            return f'{int_min}..?'
        return f'{int_min}..{int_max}'

    def get_child_block_with_data(self, unpacked_data, name: str) -> Tuple['DataBlock', Any]:
        # data path should always contain definition of selected delegate option and data for selected option.
        # The only valid name provided to get_child_block_with_data here is data
        assert name == 'data'
        return self.possible_blocks[unpacked_data['choice_index']], unpacked_data['data']

    def get_choice_index_by_class_name(self, class_name):
        return [x.__class__.__name__ for x in self.possible_blocks].index(class_name)

    def new_data(self, patch=None):
        if patch is None:
            patch = {}
        choice_index = patch.get('choice_index', 0)
        return {'choice_index': choice_index, 'data': self.possible_blocks[choice_index].new_data()}

    def read(self, ctx: ReadContext, name: str = '', read_bytes_amount=None):
        delegated_block_index = self.choice_index
        if isinstance(delegated_block_index, tuple):
            # cut off the documentation
            (delegated_block_index, _) = delegated_block_index
        if callable(delegated_block_index):
            delegated_block_index = delegated_block_index(ctx, name=name, read_bytes_amount=read_bytes_amount)
        delegated_block = self.possible_blocks[delegated_block_index]
        if self.part_length is not None and ctx.lazy:
            data = lazy_unpack(
                delegated_block,
                ctx,
                name,
                length=self.part_length(ctx),
                read_bytes_amount=read_bytes_amount,
                seed=self.part_seed(ctx, delegated_block) if self.part_seed else None,
                label=self.part_label(ctx, delegated_block) if self.part_label else None,
            )
        else:
            data = delegated_block.unpack(ctx, name, read_bytes_amount)
        return {'choice_index': delegated_block_index, 'data': data}

    def estimate_packed_size(self, data, ctx: WriteContext = None):
        delegated_block, data = self.possible_blocks[data['choice_index']], data['data']
        slot = unloaded_slot(data)
        if slot is not None:
            return slot.length
        return delegated_block.estimate_packed_size(data, ctx=ctx)

    def write(self, data, ctx: WriteContext = None, name: str = '') -> bytes:
        delegated_block, data = self.possible_blocks[data['choice_index']], data['data']
        slot = unloaded_slot(data)
        if slot is not None:
            return slot.raw()
        return delegated_block.write(data, ctx=ctx, name=name)

    def validate_after_read(self, value, ctx: ReadContext = DataBlock.root_read_ctx, name: str = ''):
        delegated_block, data = self.possible_blocks[value['choice_index']], value['data']
        if unloaded_slot(data) is not None:
            # validated when loaded
            return
        return delegated_block.validate_after_read(data, ctx=ctx, name=name)


class AutoDetectBlock(DelegateBlock):
    """Reads the first of `possible_blocks` of the class the loader picks for the bytes (`probe_block_class`), the
    `BytesBlock` one when it picks none. `exact_class`: a block of that very class first, before one subclassing it"""

    def __init__(self, exact_class=False, **kwargs):
        super().__init__(choice_index=self.detect, **kwargs)
        self.exact_class = exact_class

    @property
    def schema(self) -> Dict:
        return {**super().schema, 'choice_index': 'Auto-detect'}

    def detect(self, ctx, name=None, read_bytes_amount=None):
        from library import probe_block_class

        file_path = ctx.ctx_path
        if name and not file_path.endswith(name):
            file_path = join_id(file_path, name)
        try:
            block_class = probe_block_class(
                ctx.buffer,
                file_path=file_path,
                length=read_bytes_amount,
                resources_to_pick=[x.__class__ for x in self.possible_blocks],
            )
        except NotImplementedError:
            block_class = None
        if self.exact_class and block_class is not None:
            for i, block in enumerate(self.possible_blocks):
                if type(block) is block_class:
                    return i
        for i, block in enumerate(self.possible_blocks):
            # we match BytesBlock by class name, because some blocks like TargeImage are subclasses of BytesBlock
            if isinstance(block, block_class) if block_class else block.__class__.__name__ == 'BytesBlock':
                return i
        raise DataIntegrityException(
            ctx=ctx, message='Expectation failed for auto-detect block while reading: class not found'
        )


def _read_size(block: DataBlock) -> Optional[int]:
    """Bytes the block reads for any value: its fixed size, or the static length of a string / bytes block"""
    if block.fixed_size is not None:
        return block.fixed_size
    if isinstance(block, (BytesBlock, UTF8Block)) and is_static_param(block._length):
        return param_value(block._length, None)
    return None


def _has_validated_field(block: DataBlock, field: str) -> bool:
    field_block = getattr(block, 'field_blocks_map', {}).get(field)
    return field_block is not None and field_block.value_validator is not None


# distinct peeked byte strings a `MagicDispatchBlock` keeps the choice of
_MAX_CACHED_HEADS = 0x10000


class MagicDispatchBlock(DelegateBlock):
    """One of `possible_blocks`: the first in order whose field `field` (a magic id with a value validator, e.g.
    `identifier = UTF8Block(length=2, value_validator=Eq('tv'))`, after fields of fixed size only) accepts the bytes
    at its offset. `fallback`: the index of the block read when none does (an unknown record of raw bytes, it needs
    no such field); None: reading raises"""

    def __init__(self, possible_blocks: List[DataBlock], field: str = 'identifier', fallback: int = None, **kwargs):
        super().__init__(
            possible_blocks=possible_blocks,
            choice_index=(self.dispatch, f'the first block whose `{field}` accepts the bytes there'),
            **kwargs,
        )
        self.field = field
        self.fallback = fallback
        # (block index, offset, size, field block) of the magic id of each block
        self._magics = []
        for index, block in enumerate(possible_blocks):
            if index == fallback and not _has_validated_field(block, field):
                continue
            offset = 0
            for name, field_block in block.io_field_blocks:
                size = _read_size(field_block)
                if size is None:
                    raise BlockDefinitionException(f'{type(block).__name__}.{name}: no fixed size before `{field}`')
                if name == field:
                    if field_block.value_validator is None:
                        raise BlockDefinitionException(f'{type(block).__name__}.{field} has no value validator')
                    self._magics.append((index, offset, size, field_block))
                    break
                offset += size
            else:
                raise BlockDefinitionException(f'{type(block).__name__} has no field `{field}`')
        self._peek_size = max(offset + size for _, offset, size, _ in self._magics)
        # block index by the peeked bytes
        self._choices = {}

    def dispatch(self, ctx, **_) -> int:
        position = ctx.buffer.tell()
        head = ctx.buffer.read(self._peek_size)
        ctx.buffer.seek(position)
        choice = self._choices.get(head)
        if choice is None:
            choice = self._choose(head)
            if len(self._choices) < _MAX_CACHED_HEADS:
                self._choices[head] = choice
        if choice < 0:
            raise BlockDefinitionException(ctx=ctx, message=f'No block for the `{self.field}` in {head!r}')
        return choice

    def _choose(self, head: bytes) -> int:
        for index, offset, size, field_block in self._magics:
            raw = head[offset : offset + size]
            if len(raw) < size:
                continue
            try:
                field_block.unpack_from_bytes(raw)
            except Exception:
                # not decodable, or the validator refuses it
                continue
            return index
        return -1 if self.fallback is None else self.fallback


def _enum_lookup(ctx, enum_field, fallback_index):
    try:
        return [name for (_, name) in ctx.relative_block(enum_field).enum_names].index(ctx.data(enum_field))
    except Exception:
        traceback.print_exc()
        return fallback_index


class EnumLookupDelegateBlock(DelegateBlock):
    def __init__(self, enum_field: str, blocks: List[DataBlock], **kwargs):
        super().__init__(
            possible_blocks=blocks,
            choice_index=(
                lambda ctx, **_: _enum_lookup(ctx, enum_field, len(blocks) - 1),
                f'According to enum {enum_field}',
            ),
            **kwargs,
        )
        self.enum_field = enum_field

    @property
    def schema(self) -> Dict:
        # the sibling field picking the block: a GUI changing it alone would leave this data in another block's layout
        return {**super().schema, 'enum_field': self.enum_field}

    def estimate_packed_size(self, data, ctx: WriteContext = None):
        data['choice_index'] = _enum_lookup(ctx, self.enum_field, len(self.possible_blocks) - 1)
        return super().estimate_packed_size(data, ctx)

    def write(self, data, ctx: WriteContext = None, name: str = '') -> bytes:
        data['choice_index'] = _enum_lookup(ctx, self.enum_field, len(self.possible_blocks) - 1)
        return super().write(data, ctx, name)
