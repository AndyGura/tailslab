---
name: nfs-resource-formats
description: Use when adding support for a new NFS game file format, or new/unknown fields to an existing one, by composing existing library/read_blocks primitives into resources/*.py block definitions — plus wiring file-type detection, serializers, docs and tests for it. Includes a cheat-sheet of every existing reusable block, so check here before inventing a new primitive. NOT for extending the parsing framework itself — use read-block-framework for that.
---

# NFS resource format development

> Keep this file in sync with the codebase: if something here is wrong, stale, or missing (a block
> that no longer matches its description, a new reusable block worth adding to the cheat-sheet,
> a directory that moved), fix it as part of your change. Describe only the current state, dry and
> reference-like — never change-log prose ("used to be X", "was migrated", "no longer exists"). If
> something's gone, remove its mention instead of noting its removal.

Adding or fixing a file format here almost always means **composing existing blocks**, not writing
new parsing primitives. Skim the cheat-sheet below before reaching for `read-block-framework`.

## Where things live

| Path | Contents |
|---|---|
| `resources/eac/` | EA Canada formats shared across many NFS titles: `bitmaps.py` (EacImage/EacPalette), `psx_bitmaps.py` (PSX TNFS PsxImage/PsxClut; PSX TNFS models are `OrixGeometry` in `geometries/tnfs.py`, the ORIP blocks with PSX polygons / materials, CLAUDE.md "TNFS PlayStation"), `psx.py` (PSX `CRCF` footer, TNFS PSX `.INF` horizon settings, the Japanese disc's car Gouraud colours `.GRO`), `psx_audios.py` (PSX TNFS sound banks `.VH` / `.VB` and "VAGp" samples, decoded with `decode_spu_sample` of `library/utils/audio_ps_adpcm_codec.py`; CLAUDE.md "TNFS PlayStation"), `horizons.py` (sky settings as text + a `parse` function to a NamedTuple, exported as JSON by `EacHorizonSettingsSerializer`: NFS2 / NFS2 SE / NFS3 `.HRZ`, NFS4 `Tr.ini`; their `spherical.png`: CLAUDE.md "NFS2 SE sky".."NFS4 sky"), `archives/` (SHPI/SHPP (PSX)/WWWW/BIGF/C0FB (compact BIGF, a `BigfBlock` subclass: its header sizes are `HEADER_FIELDS_LENGTH` / `DESCRIPTION_FIELDS_LENGTH`)/SoundBank (TNFS)/EaSoundBank (NFS2-NFS6 `BNKl`)/compressed), `fonts.py`, `audios.py`, `videos.py`, `geometries/`, `maps/`, `car_specs.py` (TNFS PC PBS/PDN, TNFS 3DO `.BigSpecsFam`, NFS2 SE `p<car>.DAT`, `simtune.dat`, car AI `<car>.dat`, AI `TRAFCFG.DAT` / `PRSONAL.DAT`, NFS5 `.sim` / `.ais` / `nfs5.prt` / `nfs5.car` (NFS5's career files `nfs5.fac` / `nfs5.trn` / `nfs5.per` in `nfs5_career.py`), NFS3 / NFS4 `carp.txt`: a text format whose top-level block reads / writes the text itself, its fields typed by text value blocks for the GUI and docs, CLAUDE.md "NFS3 car physics" / "NFS4 car physics"), `field_descriptions.py` (EA's developers' field descriptions `.DES`, `EaFieldDescriptions`: records nested by `Chain` groups, built per depth as `CompoundBlock` instances; fixed-size text fields with garbage after the zero as `DesTextBlock` + `DesTextRestBlock`; `block_layout` lists the leaves of any fixed-size block with their offsets), `fedata.py` (NFS3 / NFS4 `fedata.<lang>` car showroom data, `FeDataTextTable` for an offset table of null-terminated texts, CLAUDE.md "NFS3 / NFS4 car showroom data"), `ini.py` (typed INI text files), `nfs6_car_specs.py` (NFS HP2 PC car `.ini` files, `cartable.viv` CRDl tables), `configs.py`, `replays.py` (TNFS SE `.RPL` race replay, NFS2 SE `replay.rpy`: `Nfs2ReplayPlane` is a local `ArrayBlock` subclass reading / writing a packed record as its unpacked values), `misc.py`, `compressions/` (RefPack, QFS2, QFS3, JDLZ, HUFF, COMP decompressors and compressors; porting new ones from disassembly → skill `asm-runner-porting`). |
| `resources/eac/maps/{tnfs,nfs2,nfs3,nfs4,nfs5,nfs5_sky,nfs6,nfs_common}.py`, `resources/eac/geometries/{tnfs,nfs2,nfs3,nfs4,nfs5,nfs6}.py` | Per-game specializations of a shared concept. |
| `resources/common/bitmaps/targa_image.py`, `pcx_image.py`, `resources/common/audios/saturn_tone_bank.py` | Vendor-neutral formats: TGA (an `AutoDetectBlock` fallback), PCX (`PcxImage`, a `TargaImage` subclass: bytes decoded by Pillow), Sega Saturn sound driver tone banks (`SaturnToneBank`). |
| `resources/blackbox/` | Blackbox-studio (NFS Underground) chunk bundles: every file is a tree of u32 id + u32 length chunks (bit 0x80000000 = container), payloads padded with 0x11 bytes to 16-byte (vertices, textures: 128-byte) absolute file offsets. `chunks.py` is the chunk kit (cheat-sheet below): `ChunkBlock`, `chunk_delegate`/`chunks_field` to dispatch chunks by id (unknown ids fall back to raw bytes; chunks are lazy parts seeded with their `chunk_id`/`header` id and `chunk_length`, so code picking chunks by id parses only the matches), chunk walks and peeks; its `walk_nfsu_chunk_ids` is what the loader uses to recognise a bundle. GUI: a plain bundle (`NfsuChunkBundle`, `Nfs6Ps2ChunkBundle`; a track bundle shows it under its track viewer, the car bundles have a viewer of their own) opens as an archive of its chunks (`ChunkBundleBlockUiComponent`, `frontend/.../editor/blackbox/chunk-bundle.block-ui/`, a subclass of `ArchiveBlockUiComponent`; also the meshes of a pack in a bundle: an NFS HP2 PS2 mesh pack's `sub_chunks`, an NFSU geometry pack's `chunks`, `NfsuSolidPack`; a class name ending in "Bundle" is a bundle, else a pack): each chunk labelled by its name (`chunk_delegate` gives a chunk the `Slot.label` of its block's `peek_label(ctx)`, read from the header bytes without parsing: `peek_sub_chunk_bytes` / `peek_sub_chunk_text`, `file_label`; a bundle may rename them after reading, NFSU stream files by section, `label_stream_sections`; the GUI gets it as `__label__`, also for a loaded chunk, `lazyLabel`; else the `name` / `file_path` of a loaded header sub-chunk, a block named `...Header`) and the first phrase of its block's description (up to `: `, ` (`, `, `, `. `: write it as the chunk's name, "Mesh pack (...)", "Collision volumes: ..."), its size; `ZeroChunk`s not listed, `UnknownChunk`s ("Undecoded chunk", with the id) on demand ("Show n undecoded"); the selected chunk in its own editor, the first with a bespoke editor selected first; moved and removed, not renamed or added. A new chunk with a name in its header gets a `peek_label`. Texture packs (`NfsuTexturePack`, `Nfs6Ps2TexturePack`) open as image archives (`TexturePackBlockUiComponent`: the textures listed by `texture_pack_textures`, the selected one in the image viewer as a resource of its own). A texture's resource is its record (`NfsuTextureInfo`, `NfsuCompressedTexture`, `Nfs6Ps2TextureInfo`; `serializers/misc/pack_textures.py`, `PackTextureSerializer`): exported as an `EacImage` (PNG, indexed for a palette, mipmaps `_mm_<n>.png`), imported from an image of its size into its stored format (DXT1/3/5 `encode_dxt`, A8R8G8B8, P8 (the stored palette kept when it holds the image's colours) / PS2 4 and 8-bit palettes `quantize_images_to_8bit`, PS2 32-bit, swizzled `swizzle` in `library/utils/ps2.py`, alpha halved on the PS2), the mipmaps made again from it (box filter), the pack's data changed with it (`deserialize_related`); an import of the image the texture shows changes nothing. Level layouts: NFSU keeps `num_mipmap_levels` levels (the full-size one counted) back to back; the PS2 `num_mipmaps` + 1, level n > 0 at `levels[n - 1].next_level_offset` 256-byte blocks, swizzled by `levels[n].swizzled` (six level records: a seventh level is unswizzled). A compressed texture's new data takes the old one's place, the textures after it moved by a multiple of 0x80 when it does not fit. A car `GEOMETRY.BIN` (`NfsuBinGeometry`) is the geometry pack chunk (`chunks`, `data_length` = their size) and the chunks after it (`trailing_chunks`: padding, 0x80034020). Geometry packs (`geometries/nfsu.py`), texture packs (`bitmaps/nfsu.py`), scenery and streaming sections (`maps/nfsu.py`); blocks of the same layout in NFSU and NFS HP2 PS2 live in shared modules under the game's own class names: the animated textures `TextureAnimPack` (`bitmaps/texture_anims.py`), the scenery cull tree `SceneryTreeNodes` (`maps/scenery.py`); NFSU race bundles also the track paths 0x80034147 (`NfsuTrackPath`, sub-chunks of NFS HP2 PS2's layout) and roads 0x34121 (`NfsuRoads`). NFSU2 reuses the chunk ids with other layouts: the geometry blocks branch on the mesh header version (0x13 NFSU, 0x16 NFSU2) and chunk lengths; when one id has two layouts (scenery 0x80034100, section table 0x34107), `chunk_delegate` asks each candidate block's `matches_chunk(ctx)` (peek helpers in `chunks.py`). NFSU2 section table is chunk 0x34110 of `TRACKS/LxRA.BUN`; NFSU2 roads 0x34121 (`maps/nfsu2.py` `Nfsu2Roads`, in `TRACKS/ROUTESLxRy/Routes*.bin`); NFSU2 and NFSMW car `TEXTURES.BIN` packs compress every texture separately (0x33310003 entries, JDLZ or HUFF, texture info + format in the last 156 bytes, 0x40-aligned); NFSU car packs keep 20-byte locations under that id (`NfsuTextureLocations`, told apart by `matches_chunk`, in the order of the infos) of every texture JDLZ-compressed apart, back to back, the infos' placements counting in the textures uncompressed (`nfsu_texture_pack_textures`: each texture's own uncompressed bytes); the other NFSU packs keep plain data. NFS Most Wanted (`Nfsmw*` blocks) keeps the ids again: mesh header with null-terminated name (also version 0x16, told from NFSU2 by its fixed 28-byte name at offset 164), 48-byte mesh info, 104-byte materials with an effect id, one vertex buffer chunk per run of materials with the same effect (`nfsmw_vertex_buffer_materials`; vertex size 36/44/60 by effect), material names (0x134C02), scenery with 24-byte-named definitions and 64-byte instances, 92-byte section table entries, the road network chunk 0x3b800 of `L2RA.BUN` (`maps/nfsmw.py` `NfsmwRoadNetwork`, a "CARP" pack; CLAUDE.md section). In geometry packs the vertex/faces/materials chunks match when the container's first chunk is an NFSMW mesh info. NFSMW car meshes reference run time texture slots (`HEADLIGHT_LEFT`, `WINDOW_LEFT_FRONT`, ...): `nfsmw_car_runtime_texture` in `serializers/geometries.py` maps them to the car's textures; the body paint `<CAR>_SKIN1` stays untextured. Texture and mesh ids are `bin_hash` of the name. NFS Hot Pursuit 2 PS2 (`Nfs6Ps2*` in the `nfs6_ps2.py` modules, own bundle classes; CLAUDE.md section) is the same chunk tree for the PS2: meshes are VIF packets for the VU1, textures GS-swizzled (`library/utils/ps2.py`); its music `SOUND/JUKEBOXM.JBC` is no chunk bundle (`audios/nfs6_ps2.py`, an `ArchiveBlock` of PS-ADPCM songs, `library/utils/audio_ps_adpcm_codec.py`). |
| `resources/eac/fields/misc.py`, `resources/eac/fields/numbers.py` | Small reusable domain blocks: `Point2D`/`Point3D`/`RGBBlock`, `Nfs1Angle8`/`Nfs1Angle14`, `Nfs1TimeField`. Check here before writing a new one. |

## Cheat-sheet: existing blocks (import from `library.read_blocks` unless noted)

**Leaves**
- `IntegerBlock(length, is_signed=False, byte_order='little')` — fixed-width int. A struct mapped from decompiled
  code uses the C-type shorthands of `resources/eac/fields/numbers.py`: `u8()`, `u16()`, `s16()`, `u32()`, `s32()`,
  `f32()`, `fixed16()` / `ufixed16()` (16.16), `fixed8()` (24.8), keyword arguments passed on (`byte_order='big'`).
- `FixedPointBlock(length, fraction_bits, ...)` — int with N fractional bits, read/written as float.
- `DecimalBlock(length ∈ {4,8}, byte_order)` — IEEE float/double.
- `EnumByteBlock(enum_names=[(int, str), ...], raise_error_on_unknown=False)` — 1-byte enum, unknown
  values pass through as their stringified number unless `raise_error_on_unknown`.
- `UTF8Block(length, encoding='utf-8')` / `NullTerminatedUTF8Block(length)` / `LengthPrefixedUtf8Block(length_block)`
  (`library.read_blocks.strings`) — fixed/null-terminated/length-prefixed text; `encoding='latin-1'` for 8-bit
  characters (`Coupé`). `FittedBytesBlock(length)`: the rest of a fixed-size name field after a
  `NullTerminatedUTF8Block` name (`length=(lambda ctx: 31 - len(ctx.data('name').encode('utf-8')), '31 - len(name)')`):
  leftovers kept for byte-exact writes, cut or zero-padded when the name changes length, no write override needed.
- `BytesBlock(length, allow_negative_length=False)` — raw bytes; `length` may be an int, a field
  path (`length='data_size'`), a `lambda ctx: ...`, `REMAINING` (the bytes the block is read with:
  an archive item's slot, else the rest of the parent; also `UTF8Block`'s length, and an array's
  `byte_length`), or any of these as `(length, "doc string")` to control what `size_doc_str` shows.
  Never `lambda ctx: ctx.read_bytes_remaining` for "the rest": that is `REMAINING`.
  `Padding(to, is_global=False)` — `BytesBlock` subclass that pads up to an absolute/local offset
  (`to='vertices_ptr'`: up to the offset an earlier pointer field holds).
- A new leaf storing a value as an integer (angle, scaled number, code) subclasses `IntegerBlock` and
  overrides `from_raw(raw)` / `to_raw(value)` (see `resources/eac/fields/numbers.py`), not `read` /
  `write`: records made only of integer / float leaves (nested records and int-length arrays of them
  included, no value validator or programmatic value inside) are then read and written with one
  `struct` call per record, several times faster (skill `read-block-framework`, struct records).

**Containers**
- `CompoundBlock(fields=[(name, block, extras), ...])` / `DeclarativeCompoundBlock` (fields declared
  as a nested `Fields` class — the pattern almost everything uses, see below).
- `ArrayBlock(child, length)` — `length` int, field path (`length='num_items'`) or `lambda ctx: ...`.
  Arrays whose count is not stored never count their items in a pre-scan of the bytes:
  `byte_length=...` (a block parameter): the items take that many bytes, fixed-size ones as many as fit (the
  rest goes to the next field), others read one by one, raising if they run past it;
  `byte_length=(REMAINING, 'file size')` = records up to the end of the file / item (documented as
  `file size / <item size>` items). `stop_after=(lambda item: ..., 'doc')`: a terminator that is the last item
  (EA sound patch tags up to tag `end`); `stop_before=(lambda ctx: ctx.peek(2) == b'\xff\xff', 'doc')`: a
  terminator read by the next field (the PSX `.GRO` records). Both also stop at `ctx.read_end`.
  `LengthPrefixedArrayBlock(length_block, child)` — length read from a leading field (`LengthPrefixedUtf8Block` /
  `LengthPrefixedBytesBlock(length_block)`: the byte length of a text / of raw bytes).
  `SubByteArrayBlock(length, bits_per_value, value_deserialize_func=None, value_serialize_func=None)`
  — packed sub-byte values (e.g. 4-bit-per-pixel bitmaps).
- `SubByteCompoundBlock(schema=[(bits, alias, type, details, description), ...])` — bitfields packed
  into an integer; `type` is `'boolean' | 'number' | 'enum'`. `BitFlagsBlock(flag_names=[(bit, name), ...], length)`
  — convenience subclass, one boolean per bit.
- `OptionalBlock(child, criteria, default_value=None)` — reads `child` only if
  `criteria(ctx)` is true (or `(criteria, "doc label")`), else `default_value` (defaults to
  `child.new_data()`). For presence gated by data available identically on read and write (a
  version field, a flag, a pointer being non-zero) - see `GlyphDefinition`/`FfnFont` in
  `resources/eac/fonts.py`.
  `TrailingOptionalBlock(child, criteria=None)` (`library.read_blocks.optional`) — same idea for
  presence only observable while reading: leftover space at the end of a structure/file (default
  criteria: `ctx.read_bytes_remaining > 0`), or a custom `criteria(ctx)` that peeks at upcoming
  bytes (`ctx.peek(n)`: up to n bytes ahead, the buffer position kept) and checks
  whether they look like the expected format - the way to parse a sequence of same-shaped,
  independently-optional trailing chunks in a known order (stack one `TrailingOptionalBlock` per
  chunk, each sniffing its own signature). When the chunks link to each other (an offset to the
  next one), follow the links in the criteria instead of sniffing, and recompute them on write:
  `EacImage` reads the blocks attached to an SHPI image (palette, hot spots, text) along its
  `next_offset` chain (`chained_block_criteria`, `_chain_next_pos`) and relinks them in
  `_link_chained_blocks`; only its mipmaps are still gated on leftover space.
  Absence reads back as `None` rather than a fabricated `child.new_data()`, and writing skips the
  field whenever the value is `None` - presence lives in the value itself since, unlike
  `OptionalBlock`, the criteria can't be recomputed while writing. Renders as its own GUI
  component (a presence checkbox wrapping the child's editor), not the child's, since `None` has
  to be toggleable by hand.
- `DelegateBlock(possible_blocks, choice_index, part_length=None, part_seed=None)` — reads one of
  several block types, storing `{'choice_index', 'data'}`. With `part_length(ctx)` (exact byte length
  known before parsing) `data` is a lazy part in lazy read context, seeded by `part_seed(ctx, block)`. `AutoDetectBlock(possible_blocks)` — auto-detect via
  `library.probe_block_class` (used e.g. inside `ShpiBlock` item slots).
  `EnumLookupDelegateBlock(enum_field, blocks)` — picks by looking up a sibling enum field's value (its schema's
  `enum_field`: the GUI's compact fields show that enum read-only, a code changing it converts the data too).
  `MagicDispatchBlock(possible_blocks, field='identifier', fallback=None)` — picks by a magic id: the first block in
  order whose `field` (an `Eq` / `Or` validator on it, after fixed-size fields only) accepts the bytes at its offset;
  `fallback` = index of an unknown-record block (it needs no such field), else an unknown id raises. NFS5 CRP parts
  (`resources/eac/geometries/nfs5.py`, 2-char ids after a 16-bit index and 4-char ids in one list).
- `ArchiveBlock` (`library.read_blocks.archives`) — base for name/offset-indexed archives; see the
  ShpiBlock walkthrough below.

**Value validators** (`library.read_blocks.misc.value_validators`): `Eq(value)`,
`Or([values])`, `Lt(value)`, `Lte(value)`, `Gt(value)`, `Gte(value)`, `And(*validators)` — pass as
`value_validator=` to any leaf block to assert/document a fixed or enumerated value (e.g. a magic-number field) or a
range (`Lte(60)` for a count of a 60-item array; an unsigned int needs no `Gte(0)`). Reading a value that fails the
validator raises `DataIntegrityException`. The GUI shows `Eq` fields read-only and hides them with the hidden fields,
`Or` as a select, and limits number inputs to the comparison bounds (`frontend/.../editor/value-validators.ts`).

**Field references** (`library.read_blocks`, module `references.py`) — the `programmatic_value` of a
header field that a writer recomputes from other fields of the same compound block:
- `CountOf('polygons')` — number of items (or bytes, or characters) of a field; any `ctx.data` path
  (`'vertices/data'`).
- `OffsetOf('vertices')` — offset of a field from the start of the compound block.
- `SizeOf('sub_chunks')`, `SizeOf('header', 'header_padding')` — packed size of fields together.
- `ItemOffsetsOf('blocks')` — the offset of each item of an array field (an offset table:
  `ArrayBlock(child=IntegerBlock(length=4), length='num_blocks', programmatic_value=ItemOffsetsOf('blocks'))`).
- `OwnSize()` — packed size of the whole compound block.
- `+ n` / `- n` adds a constant: a chunk length counting what follows it is `OwnSize() - 8`, a size
  counting itself `SizeOf('dashboard') + 4`.

The writer fills offsets and sizes in after writing the other fields, without the estimate pass a
lambda calling `estimate_packed_size` / `offset_to_child_when_packed` costs (several per nesting
level). They refer to fields by their name in the same compound; a value from another block, a
condition or arithmetic beyond a constant stays a lambda (`lambda ctx: len(ctx.data('items')) * 8`).

**Domain helpers** (`resources.eac.fields`): `Point2D(child, normalized=False)`,
`Point3D(child, normalized=False)`, `Quaternion(child)` (x, y, z, w; NFS2/NFS3 animation keyframes use 2.14 fixed
point), all `VectorBlock(child, axes='xyz', normalized=False)` (another vector: a subclass with its
`description_prefix`), `RGBBlock()`, `Nfs1Angle8()`/`Nfs1Angle14()` (8/14-bit angle → radians float), `IntegerAngleBlock(full_turn, length=...)` (angle
kept as the stored integer, `full_turn` units per 360°; the GUI shows it in degrees / radians), `Nfs1TimeField()` (ticks →
seconds float). `normalized=True` rescales the vector to unit length on write, which breaks a byte-exact round trip
of stored vectors that are slightly off unit length or zero; leave it off for data read from game files.

**Black Box chunks** (`resources/blackbox/chunks.py`; NFSU, NFSU2, NFSMW, NFS HP2 PS2): a chunk block is a
`ChunkBlock`: `CHUNK_ID = 0x34103` gives the `chunk_id` field (`Eq` id: `chunk_delegate` picks the block by it; a
block taking a range of ids lists them in `chunk_ids`) and the `chunk_length` field (`OwnSize() - 8`, filled in on
write), `ALIGNMENT = 0x10` (`0x80` for vertices and textures) the `elevens` 0x11 filler when the data starts at an
aligned offset (`CHECK_ELEVENS = True` refuses other bytes), then come the fields of its `Fields(ChunkBlock.Fields)`
class (a header field declared there, e.g. a length with a validator, replaces the generated one).
`records_to_chunk_end(child, size)` is an array of fixed-size records up to the end of the payload,
`records_to_chunk_end(child)` of records of any size (read one by one up to there), `chunk_rest()` the raw bytes up
to it. A container's `sub_chunks = chunks_field([...], description)` holds its sub-chunks (lazy parts, unknown ids as
`UnknownChunk`); a bundle's top level is `chunks_field(blocks, 'Chunks', byte_length=(REMAINING, ...))`.
Several layouts of one id: give the blocks `matches_chunk(ctx)`, checked before the others, peeking with
`peek_chunk_payload`, `peek_sub_chunks` / `peek_sub_chunk_payload` (seek over sub-chunk headers, never copy a
container payload) or `peek_bytes`; a chunk of variable-size records filling its payload is a `RecordsChunk`
(`RECORD_HEADER_SIZE`, `record_size(payload, pos)`, `MIN_RECORDS`: its `matches_chunk` counts them with
`count_records`), names are checked with `is_name_bytes`. A chunk parsed as a lazy part may read its siblings'
values (`ctx.data('../0/data/faces_amount')`), never how many siblings were read before it: use its index
(`int(ctx.name)`) for that. Serializers find chunk data in a parsed chunk list with `find_chunk(chunks, id)` /
`find_chunks` (their places `find_chunk_index` / `find_chunk_indices`) and walk the chunk headers of raw bytes (a
mapped stream file) with `iter_chunks`; a chunk its block did not take stays raw (`UnknownChunk`): readers take its
fields with `get`.

**PSX `CRCF` footer** (`resources/eac/psx.py`): a block of a file ending with one has `crc_footer =
crc_footer_field()` as its last field and mixes in `PsxCrcFooterMixin` (written with the CRC of the bytes before it);
a block whose footer follows it only in a file of its own or a BIGF item, not in a FAM, mixes in
`PsxItemCrcFooterMixin` (`ShppBlock`, `OrixGeometry`; its length fields take `size_without_footer`).

**Typed INI text files** (`resources/eac/ini.py`): `IniFile` + `ini_fields_class([...])` with `IniSection(section,
fields)` / `IniSectionGroup(IniGroupSection(fields, ...), name_regex, new_name)` of `IniInt` / `IniFloat` /
`IniString` / `IniArray(child, n, 'key_%d')` values (`default` = the game's value for a missing key); the file block
reads / writes the text itself and keeps it byte-exact. A group item is written under its `section` name, else
`new_name(i)`; a name the group's regex does not take (an unnamed item of a group without `new_name`) is a
`DataIntegrityException` on write, as it would not read back as the group's item. Parsing rules are NFSHP2.exe's CINI parser (`parse_ini`): for
another game's INI reader, check its rules first (NFS5's: `parse_porsche_ini`). Exported / imported as JSON by
`IniFileSerializer`. Code reading keys by name looks them up as the game does with `IniLookup(parse_...(raw))`
(`ConfigParser`'s method names). Example: `resources/eac/nfs6_car_specs.py`.

## If no existing block fits: ask before adding a generic one

If the cheat-sheet above has nothing that fits and you conclude the field needs a genuinely new
`DataBlock` subclass in `library/read_blocks` (not just a one-off block local to this format's
`resources/*.py` file), that's a `read-block-framework` change with project-wide reach — don't make
that call unilaterally. Stop and ask the user first, via `AskUserQuestion`, with concrete detail:

- **The field/pattern itself**: byte layout, size (fixed or how computed), and a couple of concrete
  example values from the file(s) you're parsing.
- **The proposed block**: class name, constructor parameters, and what `read`/`write` would do —
  spelled out precisely enough that the user could implement it from your description alone.
- **Why it's generic**, not a one-off: point to the actual other places (which formats/games,
  which existing fields) that share this exact shape today, or the concrete external reason you
  expect it to recur (e.g. it's a known EA-wide convention, not specific to this file). "I think it
  might be useful elsewhere" is not sufficient justification by itself — cite real occurrences.
- Offer the alternative plainly: a block scoped to just this format's file (e.g. a small
  `CompoundBlock`/subclass next to the rest of that format's definitions, or a helper alongside
  `resources/eac/fields/`) instead of a `library/read_blocks` addition.

Only proceed to actually add the generic block (following `read-block-framework`) after the user
picks that option.

## The declarative pattern

```python
class SomeThing(DeclarativeCompoundBlock):
    block_description = 'Some file of some game: ...'

    class Fields(DeclarativeCompoundBlock.Fields):
        magic = (UTF8Block(length=4, value_validator=Eq('ABCD')), {'description': 'Magic header'})
        size = (
            IntegerBlock(length=4, programmatic_value=OwnSize()),
            {'usage': 'io,doc', 'description': 'Size of the file in bytes'},
        )
        count = (
            IntegerBlock(length=4, programmatic_value=CountOf('items')),
            {'usage': 'io,doc', 'description': 'Number of items'},
        )
        items_ptr = (
            IntegerBlock(length=4, programmatic_value=OffsetOf('items')),
            {'usage': 'io,doc', 'description': 'Offset of `items`'},
        )
        unk_items = (Padding(to='items_ptr'), {'description': 'Bytes up to `items_ptr`, normally none'})
        items = (ArrayBlock(child=IntegerBlock(length=2), length='count'), {'description': 'The items'})
```

- `block_description` (class attribute) is the block's description in the docs and the GUI; a
  small record whose description goes in the type column of the fields using it (instead of a link
  to its section) sets `inline_description` instead (`RGBBlock`, `NamedIndex`). A `schema` override
  is only for a description computed from the instance (`super().schema['block_description']`,
  `self` values) or other schema keys.
- `Fields` takes the fields of its own class body only (`CompoundBlockFields.fields` reads `cls.__dict__`), not
  inherited ones: a variant of a block redeclares every field (it can reuse the parent's tuples,
  `ShppBlock.Fields`), except an archive's `children` array, which `ArchiveBlock.__init__` mutates: always a new one.
- Descriptions (`description`, `block_description`, section texts, and the GUI editors' notes, hints and
  tooltips) are for people (players, modders): short plain sentences saying what the value does, its unit, its
  default and a real caveat; no executable addresses, offsets or instruction detail (those go into code comments,
  the game's skill and nfs-web's verification reports). When a fact changes, rewrite the whole description from
  scratch as if it were new, never patch it: appending a correction, a caveat or a "but" to the old text is what
  turns descriptions into long unreadable walls.
- Extras dict keys: `description`, `is_unknown` (mark purpose not understood — still shows up in
  docs, flagged), `custom_offset` (docs only, for non-sequential layouts), `usage` — comma-separated
  subset of `ui`/`io`/`doc` (default = everywhere; e.g. `'io,doc'` hides a redundant length field
  from the editable GUI while keeping it in docs and round-trip I/O).
- `programmatic_value=...` — field is still *read* normally, but on `write` its value is
  recomputed from the rest of the tree instead of trusting stored data (use for lengths/counts that
  must stay consistent after edits): a field reference (`CountOf`, `OffsetOf`, `SizeOf`, `OwnSize`,
  cheat-sheet) where one fits, else `lambda ctx: ...`.
- A length that is a sibling field is its path (`length='count'`, `length='../num_items'`), not
  `lambda ctx: ctx.data('count')`. Length/condition lambdas can reach any already-parsed
  sibling/ancestor via `ctx.data('path')` / `ctx.data('../parent_field')` — see
  `read-block-framework`'s context section; keep them documentation-safe (pure
  arithmetic/comparisons).

### Another platform's variant of an existing layout

When a console version stores the same structure in another byte order, with a few fields missing or reused
(TNFS 3DO `.BigSpecsFam` vs PC `.PBS`), subclass the existing block and build its `Fields` class from the
existing one with `derive_fields(Base.Fields, transform=big_endian_copy, replace={name: (block, extras)},
drop={...})` (`resources/eac/fields/byte_order.py`: deep copies of the blocks with `byte_order` switched, in order,
retyped ones replaced in place, missing ones left out; Sega Saturn: `TnfsSaturnCarPhysics`,
`TnfsSaturnCarAiAndCrashBody` in `resources/eac/tnfs_saturn.py`, `TnfsSaturnOrixGeometry`). Renamed fields and the
platform's own descriptions for every field: a `type('Fields', (DeclarativeCompoundBlock.Fields,), {...})` of its
own (`_tnfs_3do_car_physics_fields` in `resources/eac/car_specs.py`). A format variant of the same byte order
takes the fields it shares as they are: `num_parts = Fce3Geometry.Fields.num_parts` in the new `Fields` class body
(not inherited: `CompoundBlockFields.fields` reads the class's own attributes). The subclass
keeps the parent in `block_class_mro`, so the parent's bespoke GUI component renders it; let the component branch on
`block_class_mro` for the differences. Give the variant its own `EXPORT_RESOURCES` game entry when the platform has
its own doc.

### Post-processing raw bytes into a nicer shape

When the on-disk representation is awkward (e.g. packed color bitness, indexed rows), override
`read`/`write` around `super()`: call `super().read(...)`, transform `data[...]` in place
(`_native_to_internal`), return it; in `write`, **`deepcopy(data)` first** (the same dict backs the
GUI's live/unsaved-edits state — mutating it directly corrupts that), transform the copy
(`_internal_to_native`), then `super().write(copied, ...)`. See `EacImage`/`EacPalette` in
`resources/eac/bitmaps.py` for the full pattern; colours convert with `decode_colors` / `encode_colors`
(`library/utils/colors.py`: whole numpy arrays of packed ARGB formats, BGR555, DOS 6-bit, never pixel by pixel).
Such a block is read and written field by field: keep the overrides off small records repeated
thousands of times (vertices, polygons), or they lose the struct path.

If a field's native bytes are actually a *concatenation of several same-format chunks of differing
size* (e.g. `EacImage.mipmaps`: w/2×h/2, w/4×h/4, ..., 1×1 bitmaps back to back), don't feed the
whole blob through the single-instance converter with the base dimensions — slice it per chunk and
convert each with its own dimensions (`EacImage._mipmaps_native_to_internal`/
`_mipmaps_internal_to_native`). Reusing the base dimensions happens to work for formats whose
conversion is elementwise/shape-independent, but silently corrupts sub-byte-packed formats (4-bit)
whose decoding depends on row width.

### JSON every field, reversible

`JsonSerializer` (`serializers/json.py`) leaves unknown and editor-hidden fields out and cannot import.
`ReversibleJsonSerializer` writes the same file and imports it back: its values over the data loaded under the id
(`current_resource`) or over new data (`merge_json_values`); a subclass overrides `json_value(data, block)` (what the
file holds) or `json_to_data(block, value, current)` (the import), `with_bin = True` also writes `<name>.bin`, the
bytes. `CompleteJsonSerializer` (`serializers/complete_json.py`) writes every field (bytes as `{"$bytes": [...]}`, NaN
as "NaN") and imports it back (`complete_json_value`: missing compound fields from `new_data()`, the result packed
once to refuse what cannot be written), so a record file round-trips byte-exact through JSON (NFS5 car data). Switching
a block to it keeps its JSON keys (a superset).

### Custom GUI actions

Add a `custom_actions` list to the block's `schema` (method name, title, description, `is_pure`,
`args` — each arg has `id`/`title`/`type` where `type` ∈ `'string' | 'number' | 'bool' | 'enum_string'
(+ 'choices') | 'file_output'`, optional `default`). Implement `action_<method>(self, read_data,
**kwargs)` mutating `read_data` in place. See `convert_to_4bit`/`convert_to_8bit`/`convert_to_rgba`
on `EacImage`, `invert_colors`/`convert_format` on `EacPalette`. An arg can declare
`'visible_when': {'arg': '<other id>', 'value': <value>}` to only show/require it in the run-action
dialog while that sibling arg currently holds `value` (e.g. `convert_to_8bit`'s `palette_type` only
matters when `channel == 'generate embedded palette'`) — the dialog handles the rest generically.

A block whose *format* changes on write (an enum `resource_id`-like field picking how a payload is
encoded) typically has other fields whose shape or presence depends on that same format - a
same-shaped secondary chunk (`EacImage.mipmaps`, encoded the same way as `bitmap`) and/or trailing
fields only ever populated for one format (`EacImage.embedded_palette*`, 8Bit-only). A conversion
action must keep *all* of them in sync, not just the primary field: convert the secondary chunk
through the identical transform, and null out now-inapplicable trailing fields - their write-time
presence check may only look at "is it set", not at the new format, so stale data gets written
anyway and misaligns everything read after it. `EacImage.action_convert_to_8bit`/`_to_4bit`/`_to_rgba`
share `_clear_8bit_palette_fields` for the latter.

`resources.eac.utils.quantize_images_to_8bit`/`build_8bit_palette` quantize one or more RGBA
`PIL.Image`s onto one shared palette (reserving a genuinely-transparent entry for alpha-0 pixels;
with `keep_alpha`, for 32-bit palettes, the images' colours kept exactly when they fit, the first image's
when the mipmaps after it blend them, a `palette_hint` kept in its order when it holds them, a transparent
pixel mapped to the nearest transparent entry: an NFSU vinyl mask's grey levels are stored with alpha 0)
and build the resulting `EacPalette` - reuse them for any new from-RGBA-to-8Bit action instead of
re-deriving a quantizer; `ShpiBlock.action_convert_to_8bit` and `EacImage.action_convert_to_8bit`
both do.

### Archives (name/offset-indexed containers)

`ArchiveBlock` (`library/read_blocks/archives.py`) reads, writes and sizes an archive: a header with a
directory of items (`items_descr`), the items in `data_bytes`; the data has `children` (entries of `item`,
`post_offset_payload`, `alias`) instead. To build one (references: `WwwwBlock`, `BigfBlock`, `ShpiBlock`,
`Nfs6Ps2Jukebox`):
1. Pass `item_block=` (typically an `AutoDetectBlock` of the possible item types, its last choice
   `BytesBlock(length=(REMAINING, 'item_length'))`: an item no other block reads takes its slot) to
   `super().__init__()`.
2. Declare your own header fields normally (magic, length, item count, offset table, ...), marking
   `items_descr` and `data_bytes` (the last io field) `usage: 'io,doc'` (hidden from the edit UI).
3. Add `children = (ArrayBlock(child=None, length=None), {'usage': 'ui'})` to `Fields` — this is the
   GUI-facing reconstructed item list.
4. Declare `pre_items_payload` (a `BytesBlock` sized with `pre_items_payload_length(ctx, offsets)`) right
   before `data_bytes`: the bytes between the item descriptions and the first item (padding, or data no
   offset points to).
5. Implement `item_descriptions(header)`: one `ItemDescription(index, offset, alias, item_length, name)` per
   entry, offsets relative to the archive start (None: an entry without data), in the order to read them,
   and `make_items_descr(data, layouts, heap_offset)`: `items_descr` of the entries written at the
   `EntryLayout`s (offset in `data_bytes`, item and slot length; add `heap_offset`). Each entry owns its
   slot (up to the next item offset): bytes after the item's own end are its `post_offset_payload`; an
   entry never has bytes before its item. Entries at one offset share the slot: the longest item (the
   description's `item_length`) owns it, the others keep only their item (BIGF entries of length 0 at the
   next item's offset). Hooks for other layouts: `heap_order` (the order item data is
   stored in, SHPI keeps the read one), `is_empty_entry` (WWWW offset 0), `slots_end` (BIGF: the length of
   the header), `after_read` (more data from the header), `heap_offset` (a header whose estimate is not
   its written size).
In a lazy read context entries are unloaded `LazyDict`s (see "Lazy parts" in skill `read-block-framework`),
written back as their original slot bytes, so item blocks must not depend on bytes outside their slot
except via header values (`ctx.data('items_descr')` etc. are kept for them). Header fields sizing the
archive (`OwnSize()`, a length) take the sizes of the entries `write` packed. `archive.items(data,
EacImage)` iterates the entries of one item class (index, entry, block, item data); `parse_item_id(id)`
(`library/utils/id.py`) gives the archive id and index of an item id.

Items at the offsets of an offset table, kept as raw bytes plus a parsed "ui" array (TRK blocks, COL
files: `extrablocks`), are read with `read_items_at_offsets` and written back from the parsed items with
`pack_items_at_offsets` (an unchanged item keeps its bytes and the bytes after it).

## Registering a brand-new top-level file format

1. **Detect it**: add a branch to `_find_block_class` in `library/loader.py`, matching on file
   extension (`file_path.endswith/upper().endswith`) and/or magic bytes (`header_str`/`resource_id`
   from the first bytes). Import the block class **locally inside the branch** (perf convention —
   see root `CLAUDE.md`).
2. **Define it** under `resources/<vendor>/...py` using the blocks above. Give the top-level block
   class a name that's unique **across every game's module**, not just within its own file - the
   GUI picks a viewer component by walking `schema['block_class_mro']`, which is built from the
   Python class's own `__name__` (`DataBlock.schema`, `library/read_blocks/basic.py`), with no
   awareness of which module it came from. A same-named class in another game's module (e.g. two
   different `class FrdMap(...)` for two different track formats, one per game) collides silently:
   whichever viewer is registered for that name in `DATA_BLOCK_COMPONENTS_MAP` renders for *both*
   formats, even though their `schema`/field shapes differ - no error, just a viewer fed data it
   doesn't expect. Prefix per-game top-level classes that share a concept name with another game
   (`Nfs4FrdMap`, not `FrdMap`, alongside NFS3's `FrdMap`) and verify with
   `SomeBlock().schema['block_class_mro']` that it doesn't match an existing one before wiring up
   a bespoke viewer for it.
3. **Serialize it**: add a serializer class (subclass `BaseFileSerializer` from
   `serializers/base.py`) under `serializers/<area>.py`, implement `serialize()` (and `deserialize()`, the GUI convert
   panel entry is the class attribute `ui = UiSerialization(...)`, e.g. `REVERSIBLE_JSON_UI`), name it
   in the block's `serializer` class attribute (`serializer = 'SomeThingSerializer'`), and import the
   new serializer class in `serializers/__init__.py` (the attribute is looked up there).
   For 3D formats, give each `SubMesh` a `texture_id`, list those ids in `Scene.mtl_texture_names`
   and set `Scene.mtl_texture_path_func`; the exported `.mtl` then carries the textures to every
   consumer (GUI OBJ preview, Blender, glb). `Scene.mtl_texture_alpha_modes` (texture name ->
   `'blend'` for translucent textures, `'cutout'` for alpha masks; `texture_alpha_mode(image)` in
   `serializers/geometries.py` picks one from pixels) is written as an `alpha_mode` MTL statement,
   which tells the GUI preview whether to blend the material; without it the preview blends
   every textured material. `SubMesh.morph_targets` (target name -> relative delta per vertex,
   kept in sync by `change_axes` only) reach the gg-web-engine GLB as glTF morph targets, added after the
   Blender export (`glb_morph_targets.py`, TNFS car steering); `Scene.object_properties` (mesh name ->
   custom properties) become glTF node extras; `SubMesh.vertex_byte_attributes` (glTF name -> unsigned bytes per vertex) become application-specific unsigned byte normalized GLB attributes (`_PSX_GOURAUD`, the Japanese PSX cars' Gouraud colours; `add_glb_vertex_attributes`, matched by position and UV, a warning where that is ambiguous); `Scene.export_normals=False` writes the GLB without NORMAL / TANGENT
   (TNFS terrain, cars and props, drawn unlit by nfs-web). `ImageSerializer().to_image(data, block, id)` returns a
   PIL image of any `EacImage` (palette resolved from `id`), e.g. to compose texture atlases (see
   `compose_texture_page` in `serializers/geometries.py` for NFS5 CRP texture pages). A file the export reads besides
   the resource's own one (track `.fsh`, car `.tpg`, the QFS of a GEO, a folder of TGAs) is a linked file
   (`library/linked_files.py`): a module-level `LinkedFile(key, label, description, find, folder=, applies=, offer=,
   optional=, formats=)` next to the serializer (`find(id)`: the path(s) the game's names give, with
   `find_file_case_insensitive`; `formats`: the block classes the loader reads the file as, `file_format`, e.g.
   `('Nfs3MapColFile',)`, the shared `SHPI_IMAGES` / `BLACKBOX_BUNDLES` / `NFS6_PS2_BUNDLES`, or `accepts=` its
   reader's check for a file the loader does not read: a file of another format, another game's of the same name, is
   never found, offered or picked, the panel names it; every file declares one, `test_linked_files.py`; a format the
   loader recognises in its game's folder only (NFS4 `Tr.ini`, NFS HP2 PC `drvpath.ini`) is probed there too for a
   file outside it, `game_folder_path` of `library/loader.py`, a new such format goes into its `_GAME_FOLDERS`; an
   empty file, a game's placeholder, is taken; `resource_formats(id)`: the formats of `formats` one resource reads,
   a linked file of several games, `EAC_SKY_SETTINGS`;
   `applies(id)`: whether this resource reads it at all; `offer(id)`: more files the GUI offers, never read unless
   picked; `optional`: a file read when one is picked, with no automatic choice, which the GUI does not count as
   missing: the race location of the NFS HP2 PS2 props; texture packs listed only while they hold textures the
   resource's own bundle lacks: `linked_texture_pack_applies`), listed in the serializer's `linked_files` (a block's `linked_files` for files its GUI editor reads, the
   NFS5 `nfs5.car` / `nfs5.prt`), and read with `LINKED.path(id)` only, never looked up by hand: the GUI's linked
   files panel then shows it and a file picked there is what the preview and the GUI export read. An item of the
   resource's own archive (the SHPI after an ORIP in a CFM, `car.fce`'s TGAs in `car.viv`) is no linked file. An
   SHPI is loaded with `require_resource_as(path_to_name(<path>), ShpiBlock)` (through an `EacCompressedBlock`). Textures exported on
   first use: `TextureExporter(path, image_of, name_of)` (`.name(key)`, `.alpha_modes`); images of an FSH by alias:
   `fsh_images_by_alias` + `fsh_image` (`export_fsh_textures`: into `textures/`); WAVs:
   `write_wav_with_meta` + `loop_meta` (`serializers/audios.py`); archive items: `export_child`, `write_skipped`,
   `unique_name` (`serializers/base.py`); track scenes: `track_map_scene`, `terrain_chunk_scene`, `road_path_curve`,
   `write_terrain_chunks_json`. NFS5 car atlases overlap alternative image variants (roof, decals, ...):
   `nfs5_image_rule_passes` (of each image's `nfs5_image_rule`, R3DCar_IsImageUsed) keeps those of the car's default
   `.tpg` `[styleN]`. CRP alpha is not
   transparency except for `CarWheel`/`CarWindow` materials, so other pages are written opaque
   (`page_<n>.png` vs `page_<n>_alpha.png`). Meshes without a texture still need a material
   (`untextured`), otherwise OBJ readers carry over the previous `usemtl`.
   NFS3 `car.fce` (`Fce3Geometry`) textures are the TGA siblings in the same BIGF archive (`car.viv`) or folder
   (`_find_fce_siblings`, the folder: linked file `FCE_TEXTURES_FOLDER`), written opaque plus `<name>_paint_mask.png` (TGA alpha < 255 marks paintable pixels,
   used by the GUI color pickers); part roles come from part index (`fce_part_lod_prefix`). NFS4 `car.fce`
   (`Fce4Geometry`, version `0x00101014`/`0x00101015` in the first 4 bytes, which is how the `.FCE` loader branch tells
   it from FCE3) goes through `Fce4GeometrySerializer`, a subclass that takes part roles from part names
   (`fce4_part_lod_prefix`), exports a `<mesh>_damaged` copy of every mesh from `damaged_vertices`, reads texture V
   top-down (FCE3: bottom-up) and keeps TGA alpha 0 as transparency. Texture page N of `<name>.fce` is
   `<name>0N.tga` (NFS4 upgrade models `car1.fce`..`car3.fce` use `car100.tga`..`car300.tga`, `dash.fce` uses
   `dash00.tga`), falling back to all sibling TGAs in alphabetical order. Both versions
   share the GUI viewer `eac/fce-geometry.block-ui` (`FceCarMeshController`, `frontend/src/nfs-three-lib/`), which picks FCE3/FCE4 behavior (wheels,
   paint colors by texture alpha, chrome, light dummies, damage filter) from `block_class_mro`.
   NFS6 track geometry (`compNN.o`, `levelG.o`, `trackg.o`, `skyg.o`) is an EAGL MIPS ELF object (`EaglModel` in
   `resources/eac/geometries/nfs6.py`, detected by the `\x7fELF` magic): the block keeps the raw sections, and
   `read_eagl_meshes` walks `__RenderMethod` symbols and `.data` relocations to vertex/index buffers (format notes in
   that file's header comment). Textures are FSH aliases looked up by `find_eagl_texture_archive` (same BIGF, else the
   linked file `NFS6_MODEL_TEXTURES`: sibling file, then `persist.viv`); FSH images there are DXT1/DXT3/DXT5 (`library/utils/dxt.py`, which caches decoded
   pixels so unchanged images write back byte-exact). The model `__Model:::<name>` header points (+0xCC) to a command
   list `a000ffff, <render method + 0x30>` per render method: their draw order (`skyfs_0` first in `skyg.o`).
   Skies (`spherical.png` of NFS6 `persist.viv` `sky.fsh`, NFS5 `Track/Sky/<track>.fsh` + `.txt` + `.bin`
   `Nfs5SkyBin`): skills `nfs6-pc-formats` / `nfs5-formats`.
   NFS6 cars (`cars/<car>/car.viv`: `car.o`, `carRigid.o`, `carM.o`, `carRigidM.o`, `shadow.o`, `skeleton.o`,
   `car.fsh`; paint in `skin.viv` next to it: `skin00.fsh`.. with a "skin" image each, labels from `[skinNN]
   color_id` of `vehicle.ini`) are the same EAGL objects, recognised by `EASVehicle*` shaders (`is_eagl_car_model`):
   `EaglModelSerializer._serialize_car` / `nfs6_car_scene` name meshes `<lod>_<index>_<geometry name>` (names from
   the model's geometry table, `nfs6_car_part_lod_prefix`), write car textures opaque (their alpha is a reflection
   mask), every skin to `textures/skins/` plus `skins.json`, skeleton bones as dummies, and give meshes with one
   non-white vertex color (glass: black, alpha 0x85) a tinted translucent texture copy. Car space is right-handed
   (X right, Y up, front at -Z): exported with a rotation (`new_y='-z'`) and reversed winding; a mirrored export
   shows the "ND 4 SPD" license plate of the McLaren F1 sample mirrored. The GUI viewer is `eagl-model.block-ui`
   with `Nfs6CarMeshController` (skin switcher, wheels/brakes by name and position, light bones), active when the
   serializer returns `skins.json`.
   Mesh names `<name>_ai<frame>` mark morph animation frames: the GUI model editor collapses them
   into one list entry with a play button via `visibilityGroupFunction`/`animationFrameFunction`.
   Track props: with `maps__add_props_to_obj` a track serializer bakes props into the terrain meshes; without it
   (the GUI track viewer, and nfs-web, which loads the gg-web-engine export) every prop is a dummy of its terrain
   chunk scene (`_extra.json` / `.meta`; position relative to the chunk, `properties.is_prop`, `type`,
   `model_ref_id`) and the props controllers of the frontend spawn them (see the track viewer section below).
   TNFS (`TriMapSerializer`) dummies reference FAM props (`model`, `bitmap`, `two_sided_bitmap`). NFS2
   (`TrkMapSerializer`), NFS3 (`FrdMapSerializer`) and NFS4 (`Nfs4FrdMapSerializer`) share
   `EacTrackSerializer._export_track`: terrain chunks plus `TrackProp`s (model id, keyframes of position +
   quaternion in game coordinates, optional animation delay); their polygons name textures by SHPI index through
   `shpi_texture_names` (the export's file names: QFS aliases repeat, see skill `track-viewer-and-3d-export`). Baked props
   are meshes `prop_<n>__<texture>`; a dummy has `quaternion` [w, x, y, z] and `type: "model"`. Every model is exported once (identical ones deduplicated,
   `_deduplicate_models`) to its own folder `props/<model id>/` with the converter's single-model names
   (`geometry.obj` + `material.mtl`, gg-web-engine `body.glb` + `.meta` without materials: the game assigns track
   textures by mesh name), all in one `export_scenes` call through `Scene.directory`. An animated prop carries
   `properties.animation`, a JSON string `{"delay", "frame_duration", "frames": [{"position", "quaternion"}]}` in
   the same coordinates as the dummy (`frame_duration` in seconds, assuming 64 delay units per second); baked
   animated meshes get it through `Scene.object_properties` (custom properties of the imported Blender objects).
   Prop sources: TRK block `props_7`/`props_18` + `prop_descriptions`, COL file `props_7` + `prop_descriptions`
   (NFS2, NFS3; an NFS3 COL is `Nfs3MapColFile`, its own textures_map and collision_data records, picked by the
   loader with `is_nfs3_col_file`: 8-byte textures_map records, 10 in NFS2), NFS3 and NFS4 extra objects (XOBJ; NFS4 special objects are rotated by their transform matrix, as
   row vectors). NFS3 terrain is the high-res chunks (`FRD_TERRAIN_POLYGON_CHUNKS`) plus the block's POLYOBJ
   objects; the low/medium-res chunks are LODs of it. NFS5 (CRP) and NFS6 tracks have no prop dummies yet: NFS5
   bakes every article into the chunks, NFS6 routes don't include `levelG.o` props (`level.dat` is not parsed).
   `Nfs4FrdMapSerializer` also writes, whatever the settings, `vroad.json` next to the chunks: the FRD's `vroad`
   array as parsed (`Nfs4VRoadBlock` fields, unknown ones included, game axes, Y up), the NFS4 counterpart of NFS3's
   COL `collision_data`. nfs-web builds the NFS4 race route and road surface from it: keep its keys stable (it reads
   `ref_point`, `normal`, `forward`, `right`, `left_wall`, `right_wall`).
4. **OS integration** (optional): add the extension to `file_associations.py` if it should get a
   file-manager association/icon in the installers.
5. **Docs**: add/extend an entry in `generate_resource_doc.py`'s `EXPORT_RESOURCES[<game>]`
   — a one-line `file_list` entry using `render_type(SomeBlock())`, and add relevant block instances
   to the right category under `['blocks']`. Then run `python generate_resource_doc.py` to
   regenerate `resources/<GAME>.md`. **Never hand-edit the generated `.md` files.** The docs website
   (`generate_docs_site.py`) titles a block's page by the `file_list` entry whose first block link is it: start the
   entry with the file names in bold (`**\\*.FRD**`, `**GameData/.../SIMHTS.DAT**`), then a short label ended by
   `.` or `,` (`main track file`): the page is "FRD main track file format". A description's item list line
   `<br/>- [SomeBlock](#someblock), a note` is left out, note included, from the docs that don't list `SomeBlock`
   (`render_description`): keep each note on the line of its block, without a `<` in it (the note ends at the next `<`: a `<car>` leaves its rest in the docs that drop the line).
6. **Test it**: `test/resources/eac/test_<area>.py` — build minimal bytes with `BytesIO`,
   `block.unpack(ReadContext(buf))`, assert fields, then assert `block.pack(data)` round-trips (see
   `test/resources/eac/test_bitmaps.py`). For a full read/write round-trip of a *top-level* block,
   use `block.unpack_from_bytes(data)` rather than building a bare `ReadContext` and calling
   `.read()`/`.unpack()` directly — the latter skips `read_bytes_amount` propagation, so anything
   gated on `ctx.read_bytes_remaining` (e.g. `TrailingOptionalBlock`'s default criteria) silently
   reads as absent. When a conversion is genuinely lossy (e.g. any format down to 4Bit, which only
   keeps 4 bits per channel), don't assert the round-tripped value equals the pre-write one -
   assert it's stable after one write/read cycle instead (`twice = unpack(pack(once))`). Backend
   suite: `./.venv/bin/python -m unittest`. A test that needs a real file reads a small copy committed
   to `test/samples/`, never `games/<game>/` (gitignored, empty in CI: the test would be skipped or
   break there); `test/resources/test_games_directory.py` is the only test that reads `games/`.
7. **Smoke test** (optional but valuable for archive/container formats): drop a small real sample
   into `test/golden_corpus/` and run `test/test_gui_golden_corpus.sh`, which opens every corpus
   file through `run.py` — a cheap way to catch crashes across the whole known file zoo.

## Working out an undocumented format

- Check for a standard container before reading hex: `file <sample>` and the first bytes. NFS6 `.o` is a
  plain ELF object, so a short `struct` parser of its symbol table and relocations named every
  structure and turned every pointer into a known target; guessing offsets would have taken far longer.
- A structure from a decompiled executable (a Ghidra / IDA struct, a loader reading members one by
  one) becomes one field per member, in order, and its header members map onto field references:
  - `int num_x;` + `X *x;` / `int x_offset;` (relative to the struct start) → `CountOf('x')`,
    `OffsetOf('x')`, then `Padding(to='x_offset')` before `x` (bytes the file may hold there) and
    `ArrayBlock(child=..., length='num_x')`;
  - a `size` / `length` member of the whole struct → `OwnSize()` (minus what it does not count:
    `OwnSize() - 8` for a chunk length after an id and itself), of some members → `SizeOf(...)`;
  - a byte count of a raw member → `BytesBlock(length='x_size')` with `CountOf('x')` on `x_size`.

  Offsets relative to something else (the file start, another struct) or counts the loader derives
  with more arithmetic are lambdas. A Black Box chunk's struct (the loader skips 8 bytes of chunk header, often
  aligns to 16 bytes) is a `ChunkBlock` (cheat-sheet, "Black Box chunks").
- A union picked by a type tag or magic id (`switch (chunk->id)`, a table of handlers by id) is a
  `MagicDispatchBlock` of one block per case, each with the id field validated (`Eq('tv')`, `Or([...])` for a case
  taking several ids), listed in the order the loader tests them; the validators then document the ids too.
- Field groups many structs share (a chunk header, an index bit field): one module-level `(block, extras)` tuple per
  field, assigned in each `Fields` class (`offset = _PART_OFFSET`); a run of fields, from a helper returning the
  tuples, unpacked in the class body (`unk0, len, num_data, offset, data = crp_array_part_fields(...)`), so the field
  names stay in the class.
- Write throwaway probe scripts (in the scratchpad) that run over every file of that kind in
  `games/<game>/` or the samples, and print value ranges and counts per field rather than dumping
  one file. Field descriptions like "always 44.703" or "values from 35 to 60" come from that.
- Where a command stream and a metadata table both give a count, trust the metadata: draw commands
  pad index counts (NFS6 rounds up to even), which adds a garbage triangle at the end of a strip.
- Triangle strips: flip the winding of every odd triangle and skip degenerate ones.
- Look at geometry early. Export one model to OBJ, open it in the GUI and take a screenshot
  (`QA/TEST_ENVIRONMENT.md`); a wrong axis, winding or UV-set-to-texture mapping is obvious in a
  picture and invisible in numbers.
- Round-trip every real sample (`blk.pack(data) == original bytes`). When one differs, check
  whether it also differs on the base branch before suspecting your change, and record a real
  game quirk in `QA/KNOWN_ISSUES.md`.
- Lossy codecs (DXT): keep a cache from decoded pixels to the original bytes so an image the user
  didn't touch is written back unchanged.
- Changing a block shared by every game (an `EacImage` enum value, `BigfBlock.possible_blocks`)
  rewrites every game's `resources/*.md` when regenerated; that diff is expected.

## GUI: usually nothing to build

The generic components (compound/array/number/string/enum/delegate/binary/sub-byte-compound/archive)
render any new block automatically from its `schema` — this covers the large majority of new
fields and even whole new formats built from existing primitives. Only add a bespoke
`*.block-ui` component (under `frontend/.../editor/eac/` or `.../editor/common/`, e.g. for an
image/3D-model/map/audio preview) when a rich visualization genuinely earns its keep — and note
that a bespoke one is a standalone component registered in `editor.component.ts`'s
`LAZY_DATA_BLOCK_COMPONENTS_MAP` (a dynamic import, loaded on first use); see skill `read-block-framework`
for the how-to.

### Reusing an existing 3D map/terrain viewer for a new per-game format

TNFS (`TriMap`), NFS2 (`TrkMap`), NFS3 (`FrdMap`), NFS4 (`Nfs4FrdMap`), NFS6 (`Nfs6AiPaths`), NFS6 PS2 (`Nfs6Ps2TrackBundle`) and NFSU (`NfsuTrackBundle`) tracks all render through
one component, `TrackMapBlockUiComponent` in `frontend/.../editor/eac/track-map.block-ui/`, registered
for each block class in `LAZY_DATA_BLOCK_COMPONENTS_MAP`. Its world entity `TrackMapEntity`
(`frontend/src/nfs-three-lib/track-map-entity.ts`, a per-game subclass `*-track-map-entity.ts` next to it) with its
chunk source `ObjTrackChunkSource` (`obj-track-chunk-source.ts`) is generic chunk-graph-of-OBJs-plus-texture-archive
machinery.
Per-game differences live in a `TrackMapAdapter` (`track-map-adapters.ts`): chunk positions, the road
spline used by the minimap and "Spline item" fly-to (with orientation), whether the track is closed,
texture archive kind (QFS/FAM), glob patterns for finding it, serializer settings for it, skybox,
terrain texture wrapping, the props controller (`propsController`), and optional panels
showing the selected spline point's data. For another game's chunked track, add an adapter and a
`TRACK_MAP_ADAPTERS` entry keyed by the block class name, and map that class to
`TrackMapBlockUiComponent`; don't fork the component.

Props are spawned by props controllers, which are copied into nfs-web as they are (like the car mesh controllers),
so they depend only on three.js, gg-web-engine and rxjs (plus `setupNfs1Texture`): `TrackPropsController`
(`track-props-controller.ts`; NFS2-NFS4 models from `props/<model>/`, keyframe animation as the games play it,
`trackPropPose`, at the track's race time `TrackPropsAssets.animationTime`) and
`TnfsTrackPropsController` (`tnfs-track-props-controller.ts`; FAM models and bitmaps with frame animation, mirrored
tracks). They take dummies in gg-web-engine meta format (`GgDummy`) and a `TrackPropsAssets` (model by folder,
texture, terrain material by texture name), which `TrackMapEntity` implements with OBJ/MTL files and nfs-web
with its gg-web-engine loader; the viewer reads a chunk's dummies from its `_extra.json`.

`chunkPositions` and the texture archive settings are optional. Without `chunkPositions` the
component reads chunk pivots from the `terrain_chunks.json` the serializer writes next to the chunk
OBJs; with `bundledTextures` the serializer writes the textures itself (`<chunks dir>/textures/`)
and there is no texture archive. NFS6 uses both: a route is `levelNN/aipaths.dat`, its serializer's
`serialize_chunks` (`Nfs6AiPathsSerializer`) exports every compartment of the location with their textures, and the
route (`race_route.json`) is the road paths the game's race distances follow (skill `nfs6-pc-formats`).

Chunks are loaded around the camera along a graph: by default a chain in chunk order (a road), up to
`loadDepth` (40) hops. A city sets `chunkGraph: proximityChunkGraph` (k nearest chunks, clusters joined)
and a small `loadDepth`. Without `splinePoints`/`chunkPositions` the spline is the chunk positions from
`terrain_chunks.json`, drawn as dots on the minimap (as with `minimapPointsOnly` or a layout's `pointsOnly`). NFS HP2
PS2 uses all of these: `Nfs6Ps2TrackBundleSerializer` (a `BlackBoxTrackBundleSerializer`) writes one chunk per scenery
of the track bundle, in game coordinates (Z up), with its textures; its `track_paths(data)` gives the race route and the
other roads (`BlackBoxRoad`, a height None = from the world: `nfsu_ground_heights`), which `_serialize_route` writes to
`track_route.json`, read by `loadTrackRouteLayout` (no route: chunk centres as dots). The Black Box open worlds (an NFSU
race bundle `TRACKBnnnn.lzc`, NFSU2 / NFSMW location bundles `LxRA.BUN`: the streamed sections of the `STREAM*.BUN` next
to them, linked file `NFSU_TRACK_STREAM`, `find_nfsu_stream_file`) have a world editor of their own (skill
`blackbox-formats`: `BlackBoxWorldSerializer`, the world adapters of `blackbox-world.ts`).

When the block data that reaches the GUI doesn't carry the layout (NFS5 `CrpGeometry` tracks: the
mesh parts are `io,doc`-only), the adapter implements `loadLayout(serializedPaths)` instead: the
serializer, called with `maps__save_as_chunked`, writes the chunks plus a `track_layout.json` (chunk
positions, road headings, loop flag), and the viewer reads it after serializing. `CrpGeometry` is
shared by cars and tracks, so `CrpGeometryBlockUiComponent` embeds `app-track-map-block-ui` for
"karT" data instead of being re-registered (with the schema without the model's `spatial_edit` kinds). NFS5 chunking (`CrpGeometrySerializer._serialize_track_chunks`)
relies on article names `<RD|CNK|OBJ><road piece number><L|C|R> (<section> ...)`: one chunk per "RD"
piece of the race route, in driving order; roads off the route and unnamed articles go to the nearest chunk, the
instance bundle's template articles to `template_<tag>` scenes of their own (skill `nfs5-formats`);
`terrain_chunk_<i>.articles.json` maps each chunk mesh name to its article (index and name).

The texture archive is a linked file of the track serializer (`library/linked_files.py`), named by the adapter's
`textureArchive` key: the viewer loads the file the backend reads (`linkedFiles`), the track's linked files panel
(`LinkedFilesComponent`, over the viewport) shows it and the serializer's other linked files (COL, HRZ, ...) and picks
others (the other QFS / FAM / FSH files of the folder are its `offer`, "Browse" any file). After a pick the viewer
exports the track again (`onLinkedFilesChanged`): the serializer's texture names and the loaded textures come from
the same archive. Files are looked up with `find_files_case_insensitive` (`library/utils/file_utils.py`: wildcards
in the file name only, letter case ignored, since game files ship as "tr0.qfs", "TRN0.qFS" etc.).

In `TrackMapBlockUiComponent.loadTextureArchive`, the `serializeResource(path)` call is needed
even when the adapter has no skybox and nothing reads its return value. The call has a load-bearing
**side effect**: it's what makes the backend actually write the archive's texture PNGs (and, for
FAM, props) to disk (under `resources/<path>/`, which the dev-server proxy and production static
server both serve), which `TrackMapEntity.getTerrainMaterial` then loads by predicting that same
path from the string alone - it never receives the call's return value. Drop the call and every
terrain material silently falls back to the checkerboard placeholder texture with no error anywhere;
the only symptom is a `console.warn('Problem with loading terrain material ...')` per texture, easy
to miss unless you're watching the dev-server log (`read_console_messages`) while checking the live
preview, not just the build/compile step.

Don't assume the texture archive's path can always be derived purely from the track file's own
name, either. NFS4 has a reverse-direction track ("Trn.FRD") that doesn't always ship its own
archive; its polygons reference the forward track's ("Tr.FRD") "Tr0.QFS" instead (see
the linked file `NFS4_TRACK_TEXTURES` in `serializers/maps.py`, which the FRD serializer uses to resolve texture
names and the viewer loads): it tries the derived path first and falls back to the forward track's archive, ignoring
letter case.

### Overriding a few fields inside an existing bespoke viewer

A bespoke `*.block-ui` component doesn't have to render every field generically: exclude specific
ones from `<app-compound-block-ui>`'s generic list via its `[fieldBlacklist]` input, then render
custom interaction for them directly in the parent component/template instead. To gate visibility
the same way `is_unknown` fields are (hidden unless the user toggles "show hidden fields"), check
`mainService.hideHiddenFields$` yourself. See `ImageBlockUiComponent`
(`frontend/src/app/components/editor/eac/image.block-ui/`), which replaces its `mipmaps` field with
a plain checkbox (unchecking just clears the field generically; checking runs a custom GUI action -
see "Custom GUI actions" above - to have the backend compute it) and presents three fixed `TrailingOptionalBlock`
fields (`embedded_palette_2/3/4`) as a single max-3-length pseudo-array.

When one user interaction should change several *discrete, independently-addressed* fields as one
undo step (e.g. reordering across those three fixed fields), don't call `onValueSet`/
`emitNewChange` once per field - each call is its own undo entry. Build a `ChangeEntry[]` of `'set'`
ops (each with its own `id` from `joinId`) and emit them together as
`emitNewChange({op: 'bundle', changes})` (see `font.block-ui.component.ts` for another example, and
`ImageBlockUiComponent`'s `applyEmbeddedPaletteSlots`). To programmatically flip a
`TrailingOptionalBlock` field from absent to present outside its own checkbox component, fetch
`child.new_data()` via `mainService.getTrailingOptionalFieldData(fieldId)` rather than fabricating
a value.

### Shared widgets for bespoke viewers: editable curves and key figures

`frontend/.../editor/common/` holds widgets any bespoke viewer can reuse (standalone: add them to the viewer's `imports`):

- `app-curve-editor` (`curve-editor/`): an SVG chart of `CurveSeries` (line, step, bars or points; left or
  right y axis; `activeCount` dims the unused tail of a fixed-length table and keeps it out of the axis range
  and the edits) with draggable `CurveMarker`s (vertical or horizontal lines for a scalar field). Series with
  `editable` `'y'`, `'x'` or `'xy'` are edited by dragging any of their points (falloff on neighbours, freehand
  draw and smooth brushes for dense tables), arrow-key nudges or the selected point's inputs; `constrain` moves
  a dragged point along a derived line. It never touches block data: it emits `seriesChange` /
  `markerChange` once per finished gesture (plus `seriesPreview` / `markerPreview` while dragging), and the host
  turns that into one `'set'` change (or a `'bundle'`), i.e. one undo step. Pure geometry / brush code is in
  `curve-editor.utils.ts`.
- `app-stat-tiles` (`stat-tiles/`): a row of key figures (`StatTile`: label, value, sub line, hint). A tile with
  `id` + `edit` shows an inline number input and emits `tileChange`; the host maps it onto fields (e.g. a peak
  torque that scales the torque table).
- `app-entry-list` (`entry-list/`): the list of every container editor (archives and chunk bundles, texture packs,
  sound banks, `app-record-list`). Its rows are `EntryListItem`s (label, detail, sub line, icon, badge, muted, group
  headers, `EntryListAction` buttons disabled per row) the host makes once per change of its data, never per row in a
  template; only the rows in view are in the page (CDK virtual scrolling, rows of a fixed `itemSize`); arrows, page
  up / down, home and end move the selection; its width fits its names (the rows with the longest texts laid out out
  of view). A new list of entries uses it.
- `app-list-panel` (`list-panel/`) and `app-detail-pane` (`detail-pane/`): the two sides of a container editor
  (archives and chunk bundles, texture packs, sound banks); the pane holds the selected entry's editor in a card and
  gives the nesting depth. The list panel is as wide as its content, up to a third of the editor, or as dragged at its
  edge (kept for the session per nesting depth; a double click fits it again). `app-list-hide-button`, in the list's
  title row, hides the list and the lists outside it (`HiddenLists`: a stack of hides); a tab laid over the editor's
  left edge takes back the last hide. A 3D editor's maximize button hides the lists around it the same way.
- `app-record-list` (`record-list/`): a filterable, grouped list of a record file's records (cars, parts...) for
  editors that show one record beside it (`RecordListItem`: index, label, sub line, tag, group), in `app-entry-list`. The NFS5 database editors (`nfs5-cars.block-ui`, `nfs5-car-parts.block-ui`, `nfs5-career.block-ui`) use
  it, with the record's own tabs and an "All fields" `<app-compound-block-ui>` on the array's `child_schema`.
- `app-slider-field` (`slider-field/`): a number with a slider over its usual range (`SliderSpec`: min, max, step,
  display `scale` and unit), for bounded factors and fractions; emits `valueChange` on release or a typed value.
- Angle fields (`Nfs1Angle8`, `Nfs1Angle14`, `IntegerAngleBlock`) render through `AngleBlockUiComponent`
  (`editor/eac/angle.block-ui/`): a dial plus a number in degrees or radians, the unit shared by all angle fields
  and kept in `localStorage`.

`PlayerCarPhysicsBlockUiComponent` (PBS) and `CarAiAndCrashBodyBlockUiComponent` (PDN) in
`editor/eac/` are the reference users: each chart's series are derived from the block data in a `refresh()`
that runs on every change under the resource (`CarSpecEditorBase` in `car-specs.ts` listens to
`ChangesService.change$`, since an embedded array editor would otherwise take the change notification), the
remaining scalar fields are grouped through `<app-compound-block-ui [fieldWhitelist]>`, and an "All fields" tab
keeps the generic editor. A table of records (NFS HP2 PS2 car types, `Nfs6Ps2CarTypesBlockUiComponent`) is edited the
same way with a record list: paths `[array, index, ...]` through `setValue`, nested parts through
`<app-compound-block-ui>` with `joinId(resourceId, array, index, sub)` and the array's `child_schema`; the game's
formulas in a plain `.ts` next to it, tested by the spec.

A format whose values should reach other tools as JSON gets a serializer writing them (every field, bytes through
`convert_bytes` as `{"$bytes": [...]}`) and, where it can, an import putting them back so unchanged JSON writes the file
byte-exact (`Nfs6Ps2ChunkBundleSerializer.apply_json`, `revert_bytes`; keys a file lacks keep their values).

## Roadmap awareness

The README's "Games and formats" table summarizes coverage game-by-game; keep it in step when a game gains a
format.
