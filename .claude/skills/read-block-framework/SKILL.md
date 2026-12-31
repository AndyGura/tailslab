---
name: read-block-framework
description: Use when extending the core parsing framework itself — adding a new generic DataBlock subclass to library/read_blocks, a new generic Angular *.block-ui component, or new cross-cutting serializer behavior in serializers/base.py. NOT for defining a new game file format or adding fields to an existing one — use nfs-resource-formats for that (it composes this framework's existing blocks instead of extending it).
---

# Read-block framework development

> Keep this file in sync with the codebase: if something here is wrong, stale, or missing, fix it
> as part of your change. Describe only the current state, dry and reference-like — never
> change-log prose ("used to be X", "was migrated", "no longer exists"). If something's gone,
> remove its mention instead of noting its removal.

This project's whole parsing/serialization/GUI/docs pipeline is driven by one class hierarchy:
`DataBlock` (`library/read_blocks/basic.py`). This skill covers changing that hierarchy or its
generic Angular counterparts. If you just want to describe a new file format using blocks that
already exist, use skill `nfs-resource-formats` instead — read its cheat-sheet first, since the
block you need very likely already exists.

## The `DataBlock` contract

Required (abstract):
- `read(self, ctx: ReadContext, name='', read_bytes_amount=None) -> value` — parse from `ctx.buffer`.
- `write(self, data, ctx: WriteContext=None, name='') -> bytes` — serialize back.

Never override `unpack()`/`pack()` — they're final wrappers: `unpack` calls `read` then
`validate_after_read` (which checks `value_validator` if set); `pack` substitutes
`programmatic_value(ctx)` for `data` when that kwarg was given, then calls `write`.

Commonly overridden:
- `estimate_packed_size(data, ctx) -> int` — byte length `write(data)` would produce, without
  actually writing. Needed by containers to compute offsets/lengths ahead of time.
- `new_data(patch=None)` — default/empty value used by the GUI "create new item" flow and by
  container blocks building placeholder children. Fall back to `value_validator.new_data()` when
  a validator is set (see existing blocks for the pattern).
- `schema` (property) — `{**super().schema, 'block_description': ..., ...}`. Feeds both docs and
  GUI. `DataBlock.schema` already includes `block_class_mro` (the `__`-joined class name chain,
  most specific first — see "GUI dispatch" below), `value_validator`, `is_programmatic`, and
  `serialization` (from `serializer_class()`). A fixed description is a class attribute
  `block_description = '...'` instead: `DataBlock.__init_subclass__` gives a class defining it a
  `schema` that sets it over the one of the class (or its base classes), as such an override would;
  subclasses inherit it, a subclass's own `schema` override still wins. Framework classes in
  `library/read_blocks` don't define it (their descriptions depend on the instance).
  `CompoundBlock.inline_description` (the constructor argument, or a class attribute of a subclass)
  renders a compound block inline in the docs with that description.
- `size_doc_str` (property) — a short string used only for documentation (`"4"`, `"0..4"`,
  `"width*height"`, `"?"` if unknowable). Must tolerate being evaluated with a
  `DocumentationContext` (see below) — arithmetic/comparison ops only, no branching on real values.
- `serializer` (class attribute) — the name of a `ResourceSerializer` subclass in the `serializers`
  package (`serializer = 'ImageSerializer'`) to make this block convertible from the GUI/CLI; `None`
  (default) if it isn't independently convertible. `DataBlock.serializer_class()` resolves the name
  (`BytesBlock`: `PlainBinarySerializer`, `DelegateBlock`: `DelegateBlockSerializer`); override
  `serializer_class()` only for a serializer that depends on the block's settings.
- `fixed_size` (cached property) — the packed size of every value (what `estimate_packed_size`
  returns for any data), `None` (default) when it depends on the data. `IntegerBlock` / `DecimalBlock`:
  their length; `CompoundBlock`: the sum of its io fields; `ArrayBlock` with a positive int length:
  length × child (0 marks arrays filled by custom code). Compound and array estimates return it
  without walking the data; `ArrayBlock.estimate_packed_size` is `len(data) × child.fixed_size`.
- Struct records — `struct_format` (cached: byte order `'<'` / `'>'` or `''`, and the `struct`
  format characters), `struct_raw` (the value is the unpacked value as it is), `from_struct(values,
  index)` / `to_struct(data, values)`, `struct_record` (the compiled `StructRecord`,
  `library/read_blocks/struct_record.py`). Integer / float leaves, compounds of them (nested ones
  too) and arrays of a positive int length of them have one when no block in them has a value
  validator or programmatic value and the byte orders agree. `CompoundBlock.read` / `write` and the
  items of `ArrayBlock.read` / `write` (`struct.iter_unpack`, one `struct.pack` per item) then go
  through it, without a context per field; on any exception (end of buffer, a value out of range,
  a wrong array length) they fall back to the field by field path, which raises the error with its
  context. Caches are left out of copies (`DataBlock.__getstate__`): `big_endian_copy` changes the
  byte order of a copy.
- Number leaves storing another value as an integer (fixed point, enum, angle, time, bit fields:
  `SubByteCompoundBlock`) override `IntegerBlock.from_raw(raw)` / `to_raw(value)`, never `read` /
  `write`: a leaf class overriding `read` / `write` has no struct format, and neither has a record
  holding it.
- `CompoundBlock.field_by_field_io` — the class's `read` / `write` / `estimate_packed_size` are
  `CompoundBlock`'s; only then do `fixed_size` and `struct_format` come from the fields. A subclass
  whose override changes nothing (`Point3D` without `normalized`) overrides it
  (`ArrayBlock.item_by_item_io` likewise). `CompoundBlock.io_field_blocks` = the `(name, block)` of
  the fields with io usage (`is_io_usage`), computed in `__init__`: use it instead of filtering
  `field_blocks` by `usage`.
- `DeclarativeCompoundBlock.declared_fields()` (classmethod) builds the field list from the `Fields` class (the
  fields of its own body: `CompoundBlockFields.fields`, cached per class); a base class adding fields to every
  subclass overrides it (`ChunkBlock` in `resources/blackbox/chunks.py`: the chunk header).
- Text files (`library/read_blocks/text.py`): `TextFileBlock` reads the file whole into values (`parse_text(raw)`)
  and writes it with `render(data)` -> (bytes, {field: offset}), which also gives its size and field offsets; the
  file as read is its hidden `source_text_field(kept)`, the value blocks of its fields mix in `ParsedByParent`
  (`parsed_by`, `size_doc`: they type the field for the GUI and docs, their own read / write raise). `f32_text(value,
  min_decimals)`: the shortest fixed-point text a game reads back as the same 32-bit float. Users: `Nfs3CarPhysics`
  (carp.txt), `IniFile`.
- `LengthPrefixed` (`library/read_blocks/basic.py`): mixin of a block stored after a length field
  (`LengthPrefixedArrayBlock`, `LengthPrefixedUtf8Block`, `LengthPrefixedBytesBlock`): reads the field and passes it
  as `resolved_length`, writes `prefix_value(data, packed_size)` before the value.
- `ArrayBlock(child, byte_length=...)` (a block parameter): the items take that many bytes. A child with a
  `fixed_size` is read as a counted array of as many as fit (struct fast path; the rest is left to the next field),
  other children one by one until they took them (`DataIntegrityException` past them); documented by the
  parameter's doc text (size) and, for children with a numeric `size_doc_str`, `<doc> / <item size>` items.
  `stop_before(ctx)` / `stop_after(item)` (functions or `(function, doc)`): items one by one up to
  `ReadContext.read_end`, ended before an item (`ctx.peek(n)`) or after one; the doc text is the length,
  the size is length x item size. `fixed_items=True`: the items are the file's own (the schema's `fixed_items`: the
  GUI's array editor offers no add, remove or move; an NFS5 scene's elements, written over their text in order).
- `REMAINING` (`library/read_blocks/basic.py`): a length parameter taking the bytes the block is read with
  (`read_bytes_amount`, `read_length(param, ctx, read_bytes_amount)`), else `ctx.read_bytes_remaining` of the
  parent: `BytesBlock` (the raw choice of archive items), `UTF8Block`, `ArrayBlock(byte_length=REMAINING)`.
- Block parameters (`library/read_blocks/references.py`): the `length` of `BytesBlock` / `ArrayBlock`
  / `SubByteArrayBlock` / `UTF8Block` and `Padding(to=...)` are a number, a field path (`'num_items'`,
  `'../count'`: `ctx.data` of it, documented as the path), a `lambda ctx: ...`, or one of these with
  its doc text `(param, 'doc')`. A new block taking such a parameter resolves it with
  `param_value(param, ctx)`, documents it with `param_doc(param)` and tells a fixed one with
  `is_static_param(param)`, instead of unwrapping it itself.
- Field references (same module), programmatic values computed from other fields of the compound:
  `CountOf(path)` (`len(ctx.data(path))`), and the `LayoutReference`s `OffsetOf(name)`,
  `SizeOf(*names)`, `OwnSize()`, `ItemOffsetsOf(name)` (an offset table: the offset of each item of an
  array field; `CompoundBlock.write` packs that array item by item, `ArrayBlock.write_items`); `+ n` /
  `- n` adds a constant. `CompoundBlock.write` writes a
  fixed-size field holding a `LayoutReference` as zeros, writes the other fields, then fills it from
  where they were written (`back_patched_fields`, `from_spans`): no `estimate_packed_size` pass, so
  nested size fields cost nothing extra. `ctx.result` holds those zeros until the end of the
  compound's write. Called like any programmatic value (another block's `write` packing the field,
  a class overriding `estimate_packed_size` for `OwnSize` or `offset_to_child_when_packed` for
  `OffsetOf`, a reference to a non-io field), a reference estimates instead.
- For container blocks, subclass `DataBlockWithChildren` too and implement
  `get_child_block(name)`, `get_child_block_with_data(unpacked_data, name)`, and
  `offset_to_child_when_packed(data, child_name, ctx)` — these back the GUI's per-field navigation
  and the "jump to byte offset" feature.

## Context objects (`library/context.py`)

- `ReadContext` wraps the buffer and builds a tree of children mirroring the block tree as you
  read, so a lambda deep in one field can read siblings/ancestors: `ctx.data('other_field')`,
  `ctx.data('../parent_field')`, `ctx.relative_block('other_field')`. Also
  `ctx.local_buffer_pos`, `ctx.read_bytes_remaining` (None when the block was read without an amount: array
  items), `ctx.read_end` (absolute end offset of the closest context read with an amount, else the buffer end)
  and `ctx.peek(n)` (bytes ahead up to `read_end`, position kept).
- `WriteContext` mirrors the same API against the data being written.
- `DocumentationContext` is a **fake** context fed to length/condition lambdas at doc-generation
  time, so e.g. `lambda ctx: ctx.data('width') * ctx.data('height')` degrades to the *string*
  `"width*height"` (via `DocumentationCtxData`, whose arithmetic / bit / comparison operators come from the
  `_DOC_OPERATORS` table: symbol and the characters that put each operand in brackets) instead of crashing. **Implication:** keep length/condition/choice-index lambdas pure arithmetic
  or comparisons on `ctx.data(...)` — no `if`/branching logic that assumes a real number, no
  Python built-ins that don't work on `DocumentationCtxData`. If a lambda can't be made doc-safe,
  it's fine — `size_doc_str` swallows exceptions and shows `'?'`/`'custom_func'`.

## Lazy parts (`library/lazy.py`)

`require_file(path, lazy=None)` reads lazily by default (`lazy_loading` setting in the General config
section, env `NFS_RESOURCES_CONVERTER_GENERAL_LAZY_LOADING`); `ReadContext.lazy` carries the flag down
the context tree (`unpack_from_bytes` and bare `ReadContext`s are eager).
- Lazy parts are archive entries (`ArchiveBlock.read_entry`) and `DelegateBlock` data with
  `part_length` (NFSU bundle chunks). Each is an unloaded `LazyDict` (a real `dict`) with a `Slot`
  (source, absolute offset, length, parse function, parent context) and seeded values (alias, chunk
  id). First access to another key parses the part with
  `slot.parent_ctx.detached(buffer)` — same name, data, parent chain and offsets as the eager read,
  over a reopened buffer — and fills the same object. Whole-dict readers (iteration, `items()`,
  `dict()`, `json.dumps`, `==`, `copy`, `pickle`) load first; `deepcopy` of an unloaded part is an
  unloaded twin, equal to the original without parsing; `clear()` marks it loaded without parsing.
- Writing: a block holding a lazy part writes `slot.raw()` while it is unloaded (`unloaded_slot(data)`),
  so untouched parts round-trip byte for byte. Validation of a part runs when it loads.
- Unloading: `unload()` drops a part's parsed content and its changes. A reader that parses a part only to read it
  (an export) unloads it with `unload_unedited(parts, since)` (or `transient`), which keeps it while an edit was made
  since `edit_count()` was taken: every edit of parsed data runs in `tree_edit()` (the changes service's apply and
  undo, spatial edits' values, custom actions, imports), counted under `LOAD_LOCK`, so no part is unloaded meanwhile.
- Sources: `FileSource` per file (`open_file_source` in `require_file`, `close_file_source` in
  `clear_file_cache` and before saving over a file; a changed or closed file raises
  `FileChangedError`/`SourceClosedError`; `release_file_source` when the file cache evicts a file: trees
  still holding the source keep reading, its handle closes with the last of them), `MemorySource` for a
  `BytesIO` buffer (decompressed data). `source_for_buffer` maps a context buffer to its source; a part
  over any other buffer is read eagerly.
- File cache (`library/loader.py`): `files_cache` keeps at most `file_cache_size` (General settings,
  default 16) least recently required files, never dropping the one just read (pinned files filling the cache, it
  stays until the next file is read); `pin_file` / `unpin_file` exempt a file (the GUI pins the
  files open in its tabs, `FileAPI.open_files`, and the files with unsaved changes; `FileAPI.close_file` drops one;
  a spatial edit pins every file it changes while it is made, `_ValueChanges.hold`: an edit of more compartments than
  the cache holds keeps all of them).
  `clear_file_cache` forgets a file and closes its source. A write of a file besides the GUI's save ("Save as race /
  track") goes through `write_game_file` / `copy_game_file`: never over a file open in a tab (`refuse_open_files` of
  every file a save writes before it writes any: a refused save writes none), a copy of one open in a tab is its data
  in memory.
- Changes (`library/changes_service.py`, frontend `services/changes.service.ts`): one history for the window, of every
  file open in a tab. A change is the edit of one or several files (a bundle: an NFSU2 / NFSMW world's section and its
  stream file); Undo / Redo take the last one whatever its file (the GUI then shows the tab of its file). Each file
  has a saved point (`saved_revisions`: the revision its disk data is; None after a new change dropped the redo
  changes it was saved with): it has unsaved changes while a change of it lies between that point and the revision in
  memory (`unsaved_files`, endpoint `changes_state`; `unsaved_changes(name)`: those changes, what an export cache of
  a linked file keys on besides its state on disk). A change the backend makes (`append_changes`: spatial edits,
  imports) is added to the history before it is sent to the GUI, which asks for the history's state on getting it; one
  that can't be sent is undone, the history left as it was (the files it pinned let go), and the error raised. `FileAPI.save_file` writes one
  file, its tree in the cache; `close_file` and a reload (`open_file(force_reload)`) drop the file's changes (`forget_file`: a bundle keeps the
  other files' parts, still undoable). The GUI opens a tab for every file a change changes (`filesToOpen$`), beside
  the active one: a file is never saved by another tab's save. The native windows ask before quitting while a file has
  unsaved changes (`ChangesService.unsaved_listener` sets pywebview's `confirm_close`), the browser window (Linux) by
  `beforeunload`, which asks there only (the production build's page outside pywebview: eel's `on_close` exits when
  the page closes or reloads); a reload of a native window or of the dev server's page keeps the files (`API.frontend_ready`
  opens the tabs' files again with `open_arg_file(path, True)`: restored tabs, which the page doesn't add to Recent
  files; a file handed over, `open_arg_file(path, False)`, is).
- GUI: `convert_bytes` (`serializers/misc/json_utils.py`) renders an unloaded part as its seeded values
  plus `"__lazy__": true` (`LAZY_MARKER`, `unloaded_items`), so `open_file` sends no parsed entries or
  chunks. The frontend (`utils/lazy.ts`, `MainService.ensureLoaded`) calls `load_lazy_part(id)`
  (`ResourceAPI`) when a stub is about to be shown (`EditorComponent`, archive list selection / edit /
  remove) and fills the stub object in place; `retrieve_value` returns a whole value with every part
  loaded. A part's `Slot.label` goes with it as `__label__`, loaded or not (`serialize_exceptions`, `part_label`:
  the GUI names a loaded chunk as before; JSON exports through `convert_bytes` alone get none).
- Helpers: `is_loaded`, `load_all(tree)`, `transient(node)` (parse, use, drop again), `lazy_unpack`
  (generic deferred `block.unpack`), `stats['parses']` (counter used by tests).
- Parse of a part may depend only on its own bytes, fixed file offsets and header values, never on
  where a previous part's parse stopped. `test/library/test_lazy.py` checks lazy vs eager reads of
  every archive/bundle/compressed sample.
- `EacCompressedBlock` data is `CompressedData` (dict remembering the compressed bytes and a digest of
  the uncompressed ones): written back as the original compressed bytes while the inner bytes are
  unchanged; `estimate_packed_size` is the compressed size. `EacCompressedBlock(possible_blocks, compression=...)`:
  one algorithm for every read and write (JDLZ, COMP). `AutoDetectBlock` reads the possible block of the loader's
  very class, before an earlier one subclassing it.

## Adding a new generic block class

1. Add it to the right file under `library/read_blocks/` (new file if it's a new concern), and
   export it from `library/read_blocks/__init__.py`.
2. Implement `read`/`write`/`estimate_packed_size` and a `schema` override.
3. Add unit tests in `test/library/read_blocks/test_<name>.py`, following the existing pattern:
   `ReadContext(BytesIO(...))` → `block.unpack(ctx)`, assert the value, then assert
   `block.pack(value)` round-trips, plus a `size_doc_str` assertion.
4. Decide whether it needs new GUI support (next section) — most concrete blocks don't.

## GUI dispatch and adding a generic `*.block-ui` component

`frontend/src/app/components/editor/editor.component.ts` keeps two maps keyed by Python class name:
`DATA_BLOCK_COMPONENTS_MAP` (the generic `library/` components and the angle field, imported statically,
rendered synchronously) and `LAZY_DATA_BLOCK_COMPONENTS_MAP` (every bespoke editor as
`() => import('...').then((m) => m.X)`: its own chunk, loaded on first use with a spinner, which keeps
three.js and the chart editors out of the initial bundle and under the `initial` budget of `angular.json`).
To render a field `EditorComponent.findComponent` walks `schema.block_class_mro.split('__')`
(most-specific class first) and uses the **first** name found in either map. All editor components are
standalone (their own `imports`); `EditorModule` only exports `EditorComponent`, `SidenavResListComponent`
and `BlockActionsComponent` to the app. Consequences:

- A brand-new *concrete* block class (e.g. a new format-specific `CompoundBlock` subclass) needs
  **no** new UI as long as some ancestor (`CompoundBlock`, `ArrayBlock`, `IntegerBlock`, ...) is
  already mapped — which is true for anything built from `library/read_blocks` primitives. It just
  renders generically, driven by `schema`.
- Add a new generic component only when a whole *category* of blocks needs different generic
  interaction (not a one-off custom viewer — that belongs to `nfs-resource-formats` instead, under
  `editor/eac/` or `editor/common/`).
- To add one: create
  `frontend/src/app/components/editor/library/<name>.block-ui/{<name>.block-ui.component.ts,.html,.scss}`,
  implementing the `GuiComponent` inputs (copy `number.block-ui` or `string.block-ui` as the
  simplest templates; `compound.block-ui`/`array.block-ui`/`delegate.block-ui` show the
  container/recursive pattern), standalone with its own `imports`. Register it in `editor.component.ts`'s
  `DATA_BLOCK_COMPONENTS_MAP` keyed by the **Python class name** (a bespoke editor goes into
  `LAZY_DATA_BLOCK_COMPONENTS_MAP` as a dynamic import instead, never imported statically by eager code, or it
  lands back in the initial bundle). A component of the eager map that renders `<app-editor>` imports it as
  `forwardRef(() => EditorComponent)`: `editor.component.ts` imports it back, and without the `forwardRef` its
  compiled `dependencies` capture `EditorComponent` before the class exists (the map is built on first use for
  the same reason).
- `ArchiveBlockUiComponent` (`library/archive.block-ui/`, `ArchiveBlock`) lists entries (`entriesField`: an
  archive's `children`) beside the selected one's editor; a subclass shows another list the same way by overriding
  the entry methods (`isShownEntry`, `isCollapsedEntry` + `collapsedEntriesLabel`: entries listed on demand,
  `entryLabel` / `entryDetail` / `entryIcon`, `lazyPart`, `makeEntryResource`, `defaultEntry`, `canEditEntries` /
  `canAddEntries`; `entriesField` / `entriesLabel` may be set in `setupSchema`) with the base's template and styles:
  the Black Box chunk bundles' `ChunkBundleBlockUiComponent` (`editor/blackbox/chunk-bundle.block-ui/`, skill
  `nfs-resource-formats`). The list is `app-entry-list` in `app-list-panel`, the selected entry's editor is in
  `app-detail-pane` (skill `nfs-resource-formats`): `entryRow` makes an entry's
  row from the entry methods once per change of the entries (`rows`), a loaded or edited entry's row alone
  (`refreshRow`), so files of thousands of entries stay fast.
- A lazy part's name known without parsing it: `Slot.label` (`lazy_part(..., label=)`, a `DelegateBlock`'s
  `part_label(ctx, block)`), rendered as `__label__` next to `__lazy__`; the GUI keeps it after loading the part
  (`lazyLabel`, `keepLazyLabel` in `MainService.ensureLoaded`, `utils/lazy.ts`).

## Adding cross-cutting serializer behavior

`serializers/base.py` defines the serializer contract:
- `ResourceSerializer` (ABC): `serialize(data, path, id=None, block=None, **kwargs) -> List[str]`,
  optional `deserialize(...)`, `ui` (class attribute, a `UiSerialization`), `patch_settings(dict)`, `linked_files`
  (class attribute: the `LinkedFile`s of `library/linked_files.py` the export reads besides the resource's own file;
  `DataBlock.linked_files`: those the block's GUI editor reads; skill `nfs-resource-formats`).
- `BaseFileSerializer`: adds `is_dir` (file vs directory output) and `output_path(path, id)` (a file output in a
  folder path named after the resource).
- Shared helpers there: `current_resource(id, block)` (the data an import replaces), `export_child` /
  `write_skipped` / `unique_name` (archive items and `skipped.txt`).
- An import changing other resources too sets `deserialize_related` ({resource id: new data}) on the serializer:
  `SerializationAPI.deserialize_resource` applies them in the same undoable change. The changes are diffs of the old
  and new data (`ResourceAPI._diff_to_changes`): a changed bytes field is one 'binary_delta' of the range between
  their common start and end (a texture in a pack's megabytes of data), not the whole field; a dict whose keys
  changed (a record of another type at an index) is one 'set' of the whole dict (changes of single keys cannot
  remove a key on undo), except the resource's root, which has no parent to be set in (a file's id): its keys are set
  one by one, a key gone set to None (a 'set' may set a key the data lacks); a list of numbers with fewer than a third
  of its items changed is a 'set' per item. The data an import returns replaces the loaded data's values (`resource.clear()`, then
  `update`): never return the loaded dict itself. `ChangeExecutor.revision` counts the changes applied or reverted
  (undo, redo, the GUI's edits): a block caching what it derives from its data's structure checks it (an NFS5 CRP's
  mesh layout).
- `DelegateBlockSerializer`: dispatches to the serializer of whichever block a `DelegateBlock`
  actually resolved to at read time — the pattern to follow if you add another
  dispatch/composition-style block.

Only extend these classes here for behavior that should apply across many resource kinds.
Format-specific serializers (PNG export, OBJ export, WAV export, ...) belong in
`nfs-resource-formats`. `ui = UiSerialization(file_type, is_directory, suffix, reversible, settings_patch,
import_guide)` drives the GUI "convert" panel (common ones: `JSON_UI`, `REVERSIBLE_JSON_UI`, `PNG_UI`,
`REVERSIBLE_PNG_UI`, `DIRECTORY_UI`, `MODEL_UI` for 3D models and tracks; a variant `dataclasses.replace(Base.ui,
...)`); `ui_serialization()` sends it
as `{file_type, is_directory, output_file_name_suffix, reversible, reversible_settings_patch[, import_guide]}` in
`schema['serialization']` (`ui = None` hides the block from the convert UI). The only wiring point back into the system is a
`DataBlock` subclass's `serializer` attribute naming your class — `get_serializer()` in
`serializers/__init__.py` calls `serializer_class()`, which looks the name up in the `serializers`
package — so a new serializer class needs an import in `serializers/__init__.py`, but no separate
registry.

## Spatial edits and partial chunk export (3D track viewer, model editor)

- `library/spatial_edit.py`: a block whose positions the GUI shows in 3D declares kinds in its schema
  (`spatial_edit`: `kind`, `title`, `description`, `translate_axes` / `rotate_axes` like `'xyz'` / `'z'` / `''`,
  optional `deforms_mesh`, `pick_entities`, `polygons_of`, `see_through`: points inside a model, markers drawn and
  picked through it, never hidden with meshes; `moves_others`: a move changes other handles too, the track viewer
  reads every chunk's handles again) and mixes in `SpatialEditable`: `spatial_handles(data, kind, chunks)`,
  `spatial_handle(data, kind, id)`, `spatial_move(data, kind, id, position, rotation)` returning
  `{relative data path: new value}` without changing the data; a key `ResourcePath(resource_id, path)` changes another
  resource (of another file) in the same change (an NFSU2 / NFSMW world's section: its objects in the stream file, its
  centre in the location bundle). Everything is in the serializer's export space (the
  axes / units of the files the viewer loads). `stored_value(block, value)` = the value as the file holds it (write +
  read back): use it so the handle read back after the move is what the file will contain. A track's terrain vertex
  takes its copies along (the EAC tracks keep a vertex once per block using it): `vertices_at(place, (key, position)
  pairs)` (within `SAME_PLACE` on every axis) over `track_blocks_near(b, count, drawn_with)` (the block, the blocks
  before and after it, its visibility list; NFS2, NFS3, NFS4), each position as it was before the change
  (`value_before_batch(data, path, current)`: two vertices changing places in one change keep their copies apart). A
  block keeping its
  positions in raw bytes returns `BytesAt(offset, data)` values (a list of them per bytes field): `_ValueChanges`
  writes them in place as 'binary_delta' changes, one per field and range, which `ChangeExecutor` undoes in place too
  (`BytesEdits` of `library/changes_service.py`: a field is a bytearray during one change, bytes again after it, so the
  data holds bytes, as read, and a bundle of thousands of deltas copies the field twice).
  `ResourceAPI.spatial_move` takes the moves of all selected handles and applies them as one undoable bundle
  (`apply_spatial_moves`: each move on the data the earlier ones left, a value changed twice is one change; values
  following all the moves made once after them, `after_batch(key, item, values)`: an NFS6 compartment's floor, a race
  route made again once for every point moved (`RouteSpatialEditable.route_move_values`); what the moves and the
  handles read back share made once, `batch_value(key, make)` (values the moves leave as they are: an NFS5 track's
  article spheres), what the handles read back share made once, `read_back_value(key, make)` (an NFS5 track's chunk
  layout and slices, the handles of a route, `route_handle`, and of NFS6's kinds); a move or
  handle read back that raises puts back every value the earlier moves changed, as `apply_spatial_action` and
  `apply_mesh_normals` do) and returns the handles read back; the GUI snaps to them and shows the difference. A block implements single moves only.
  Example: `TriMap` (props, terrain vertices, road points). An edit other than a move (a `route` kind's point added,
  inserted, deleted, the route closed or reversed) is `SpatialEditable.spatial_action(data, kind, action, args)`:
  (values as a move's, what the GUI gets back: the `ids` to select), applied by `apply_spatial_action` as one change
  (endpoint `spatial_action`; a list of another length is one 'set' value). The textures handles draw (a track's props, the polygons at terrain vertices, a model's polygons): `SpatialEditable.spatial_textures(data, kind, ids, resource_id)` (endpoint `spatial_textures`, the GUI's "Edit texture"), a list of `TextureRef` (library/texture_refs.py: `name`, `resource_id` of the texture in the file holding it, `missing` (why not found), `watch_id` (the resource whose changes change it: a Black Box texture's pack)); `MeshSpatialEditable` answers the kinds `polygon` and `vertex` (the polygons at it) from `mesh_polygon_textures(data, indices, resource_id)`. A texture exported into an archive's folder is found by its path in the export (`exported_resource(id, path)`: each serializer's `ResourceSerializer.exported_resource`, the archives' (SHPI, WWWW with a TNFS FAM's / CFM's folder names and an ORIP's `assets`, BIGF, the compressed wrappers) by their item names; `archive_textures(archive_id, names, label)`), a Black Box texture by its name hash (`serializers/blackbox_textures.py` `blackbox_texture_refs`: the packs' hashes chunks, a compressed bundle's packs searched; its resource the record of the pack, `pack_texture_of_hash`; a file's packs `blackbox_texture_packs`). The models a track's props draw: `SpatialEditable.spatial_models(data, kind, ids, resource_id)` (endpoint `spatial_models`, the GUI's "Edit model"), `ModelRef`s of the same fields: a model only where an editor opens it (a TNFS FAM's ORIP / `Z<track>_POR.FAM`'s ORIX, `TriMapSerializer.prop_models`; a Black Box world object's meshes, mesh chunks of the stream file's geometry packs), none for model data of the track's own records. What the track viewer watches besides: `ResourceSerializer.asset_sources(data, block, id)` (endpoint `asset_sources`), the resources whose changes change the textures or models an export draws (a Black Box world's texture and geometry packs, a PlayStation TNFS track's files; none by default). What the game reads that is derived from an edited thing follows
the edit in the same change, as values of the other files (`ResourcePath`s: those files open in their own tabs): the
game's spatial editable adds them (the NFS5 track's wall edges and racing lines, the floors of an NFS HP2 PC
compartment, a Black Box world's stream file data of a moved section and preculler record of a moved object). Warnings about game data an edit left out of date are an add-on, `library/edit_warnings/` (checkers by
block class name, `checker` / `CHECKERS`, each returning `{'title', 'detail', 'file'}` items or None: not checked;
endpoint `edit_warnings`, its failures logged and None), shown by `common/edit-warnings/` (`EditWarningsComponent`,
the track viewer's "Game data" section, checked again a second after every change). Nothing calls it: removing it
deletes the package and the folder, then `bridge.expose(edit_warnings)` and its import (api/api.py), `editWarnings` of
both API delegates and `<app-edit-warnings>` with its import in the track viewer. A block keeping a race route mixes in
  `RouteSpatialEditable` (library/spatial_edit.py: the kind `route_point` of `route_spatial_edit_kind`, its handles,
  moves and actions from the hooks `race_route`, `race_route_values`, `race_route_reversed_values`,
  `race_route_heights`, `race_route_distances`, `race_route_chunks`) and saves its race as another race of the game:
  the block's `track_slots` / `save_track` (endpoints of the same names; NFSU's race bundle, NFS HP2 PS2's track
  bundle, skill `blackbox-formats`; NFS HP2 PC's `aipaths.dat`, its values of the level's other files as
  `ResourcePath`s, skill `nfs6-pc-formats`).
- A model (vertices and polygons) mixes in `MeshSpatialEditable` instead, listed before the block class (its `schema`
  adds `mesh_spatial_edit_kinds` as `spatial_edit`): kinds `vertex` (moved, several turned around their centre) and `polygon` (`polygons_of: 'vertex'`: its
  handles carry `corners` in the drawn side's counter-clockwise order, `vertices` = the vertex handle ids,
  `two_sided`; the GUI picks them by their faces and moves their vertices, sent as `vertex` moves). The block writes
  `mesh_vertices(data)` (export space position per vertex index, None for a morph delta or other non-vertex),
  `mesh_polygons(data)` (`{'vertices', 'two_sided'}` or None for a line) and `mesh_vertex_values(data, index,
  position)` (the data values, through `stored_value`), optionally the data paths and labels of a handle index
  (`mesh_vertex_data_path`, `mesh_polygon_data_path`, `mesh_vertex_label`, `mesh_polygon_label`, given the data) and
  the part of the model it belongs to (`mesh_vertex_part`, `mesh_polygon_part`: the model editor matches it to the
  meshes of the component's `meshPartFunction` only, for parts sharing vertex positions). More kinds go after them
  (override `schema` and the three `spatial_*` methods for those kinds, `super()` for the others).
- A track's terrain declares after its vertex kind `terrain_polygon_spatial_edit_kind(vertex_kind, description)` (the
  kind `terrain_polygon`, `polygons_of` the vertex kind) and gives per chunk `track_polygon_handle`s: `corners` in the
  drawn side's counter-clockwise order from the corner the export's triangles fan from, `vertices` = ids of the vertex
  kind's handles (of another chunk too), `lods`, `data_path` / `properties`, `uvs`; `spatial_move` of it refuses (its
  vertices move). `spatial_textures` of it and the serializer's `area_textures` (the images of the texture values) feed
  the track viewer's polygon panel. Example: `TriMap`. A model's dummies
  (the points a game draws its lights at) mix in `DummySpatialEditable` before the other bases: the kind `dummy`
  (`see_through`, after theirs) from `dummy_handles(data)` and `dummy_values(data, id, position)` (FCE, CRP glares, NFS6
  skeleton bones, NFS HP2 PS2 position markers). A kind may be another resource's of the same file:
  `SpatialEditable.spatial_edit_resource(resource_id, kind)` names it (an NFS6 car.o's `dummy`: its skeleton.o), the
  API's `spatial_handles` / `spatial_move` call that resource's block (its handles have no `data_path` of this one). A model storing vertex normals sets
  `mesh_has_normals` (the kinds get `normals`, vertex handles `normal`) and writes `mesh_vertex_normals(data)` (export
  space) and `mesh_normal_values(data, index, normal)`; `mesh_auto_normals(data, vertices)` (the mean of the unit
  normals of the polygons using a vertex) and `apply_mesh_normals` (one change, as `apply_spatial_moves`) are
  generic. A vertex keeping a normal per group of its corners (split normals) comes from
  `mesh_vertex_split_normals(data)` (handles get `normals`, `normal` = the first), is set by
  `mesh_split_normal_values(data, index, normals)` (None: unchanged; `mesh_normals` and `apply_mesh_normals` take a
  vertex's list) and its `mesh_auto_normals` returns per vertex the list of its groups. A model whose corners take
  their texture coordinates from items of their own writes `mesh_polygon_uvs` (polygon handles get `uvs`: per corner
  the data path of its {u, v} item, or a bytes field's `bytes_path` / `offset` / `order` ("vu": v stored first) / `u`
  / `v`, and whether other polygons use it; `PolygonPropertiesBase.texelUvs` / `setTexelUv` show and write both
  kinds in texels, `cornerUv` reading a data item from the GUI's data while its part is loaded, else the handle's
  values); a polygon without data of its own (no data path: a triangle of a strip) gets `properties` from
  `mesh_polygon_properties`, which the format's polygon properties show.
  Examples: `TnfsModelSpatialEditable` (`OripGeometry`, `OrixGeometry`), `GeoGeometry` (the vertices and polygons of
  its 32 parts numbered on from part to part), `FceMeshSpatialEditable` (`Fce3Geometry`, `Fce4Geometry`: the vertex
  and triangle tables, parts by the header's ranges; FCE4 overrides `mesh_vertex_values` / `mesh_normal_values` to
  write the copies of a vertex too), `CrpMeshSpatialEditable` (`CrpGeometry`: the vertex parts of every article,
  level and frame through their transformation, its layout built once per loaded file, `spatial_handle` of one
  vertex without the whole mesh). A model of vertex records (a position, normal and texture coordinates each, in raw
  bytes) is a `VertexRecordSpatialEditable` over a `VertexRecordLayout` (built once per loaded model from each mesh's
  record positions, normals and triangles: a vertex is a place of a mesh, its records grouped by their normal = split
  normals, "Auto normals" per group, each triangle's side the one its corners' normals face; parts: the mesh indices),
  the block giving `record_layout`, `record_position` / `record_normal` (export space) and `record_position_values` /
  `record_normal_values`: `EaglMeshSpatialEditable` (`EaglModel`, `BytesAt`s of `sections_data`),
  `Nfs6Ps2MeshSpatialEditable` (`Nfs6Ps2Mesh`: the VIF data, `vif_field_offsets`), `NfsuSolidSpatialEditable`
  (`NfsuMeshDescriptorChunk`: values of the parsed records). Bounding boxes stored as the extent of the vertices plus
  a margin follow a move with `moved_bounding_boxes` (each side by the change of the extent on it; `float32` rounds
  as the files store).
- `serializers/common/chunk_export.py`: a track serializer may add `serialize_chunks(data, path, id, block, chunks)`
  (via `export_chunks`: per-chunk fingerprints of the data a chunk's files are made of, `chunks_state.json` in the
  output folder; `files`: the whole track's files besides the chunks, written on every call: the layout of a track
  whose road is in a linked file). The track viewer then asks for the chunks it loads only and, after any change, reloads the loaded
  chunks whose fingerprint changed; changed chunks not loaded get their files deleted. Every track the viewer shows
  (`track-map-adapters.ts`) is exported so. Example: `TriMapSerializer`.
- GUI: `frontend/.../editor/common/spatial-edit/` (`SpatialEditController`: markers, picking, multi-selection,
  polygons of a `polygons_of` kind (outlines over the model, picked by their faces where the occluders draw them,
  `polygonSelection$`, `selection$` = their vertices), `TransformControls` gizmo with the declared axes at the
  selection's centre, preview / commit through a `SpatialEditHost`; `SelectionOrbit`: the orbit camera (around the
  selection; pan with Shift; left button too where nothing is selected with it); `MeshVertexLookup`: the copies of a
  handle's vertex in the loaded meshes, for the drag preview; `app-spatial-edit-toolbar`: edit modes and gizmo modes;
  `app-spatial-selection-panel`: the selection's transform, snap, actions). Hosts: the track viewer and the model editor (`common/model-editor/`, skill
  `track-viewer-and-3d-export`; its `handlesPreview` output gives a drag's positions to the component, which draws
  what the model has there: the FCE lights).

## Testing & verification

- Backend: `./.venv/bin/python -m unittest` (whole suite) or target a module, e.g.
  `./.venv/bin/python -m unittest test.library.read_blocks.test_array`.
- Frontend: `cd frontend && KARMA_REQUIRE_WEBGL=1 npm run test -- --watch=false --no-progress
  --browsers=ChromeHeadlessGL`.
- CI (`.github/workflows/pull_request_build.yml`) runs exactly those two — keep both green.
- For UI changes, `python run.py --dev` + Angular dev server (see root `CLAUDE.md`/`README.md`)
  is the fastest way to eyeball a new/changed component against a real file.
