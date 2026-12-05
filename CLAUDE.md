# TailsLab

TailsLab (formerly NFS Resources Converter) is a parser/converter library + GUI app for binary resource files from
EA's **Need For Speed** series (games 1–9, TNFS to NFS Most Wanted). The deepest coverage is **The Need For Speed SE**
(1996, PC / "TNFS"); many EA Canada formats (FSH images, FFN fonts, ...) are shared across later titles too. The repo,
Python packages, settings / log file names, `~/.nfs-resources-converter` cache, Windows ProgIDs / installer `AppId` and
the `NFS_RESOURCES_CONVERTER_*` env vars keep the old name (renaming them would lose users' settings or duplicate
installs). Output feeds
[The Need For Speed Web](https://tnfsw.guraklgames.com/).

It's a "3-in-1" project — a single Python format definition simultaneously provides:
1. **Conversion** of game resources to common formats (obj/blend/glb, wav, png, mp4, fnt+png, json, txt)
2. **Documentation** — `resources/*.md` is auto-generated from the same format definitions
3. A **GUI editor** (Angular + pywebview/eel) to browse/edit/convert resource files

## Read this next

- Extending the *framework itself* (new generic `DataBlock` subclass, new generic Angular UI
  component, new base serializer behavior) → skill `read-block-framework`.
- Adding support for a *new game file format*, or new/unknown fields to an existing one, by
  composing existing blocks → skill `nfs-resource-formats` (has a cheat-sheet of every existing
  building block).
- Porting *game logic* (a decompressor, codec, checksum) from an executable's IDA/Ghidra
  disassembly, or verifying such a port → skill `asm-runner-porting`.

## The core idea

Every supported file format is described **once**, in Python, as a tree of `DataBlock` subclasses
(mostly `DeclarativeCompoundBlock` with a nested `Fields` class — see e.g. `resources/eac/bitmaps.py`).
That single declaration drives, with no separate work:

- binary parsing (`read`) and serialization back to bytes (`write`)
- conversion to/from common formats, via the block's serializer (its `serializer` class attribute)
- the GUI editor: `block.schema` (incl. `block_class_mro`, a `__`-joined class-name chain) picks
  which Angular component renders the field
- the Markdown reference docs in `resources/*.md`, generated from the same `schema`/`description` text

So writing a good field `description` and picking the right existing block type usually gets you
docs and a working GUI editor for free.

## Repo map

| Path | What lives there |
|---|---|
| `library/read_blocks/` | Generic, reusable binary-parsing primitives — the framework. `archives.py`: `ArchiveBlock`, the read / write / size template of offset-table archives (WWWW, BIGF, SHPI, the NFS HP2 PS2 jukebox), skill `nfs-resource-formats`. `text.py`: `TextFileBlock` (a text file parsed and rendered whole, `source_text_field`) and `ParsedByParent` (its value blocks, typing fields for the GUI and docs only). |
| `library/context.py` | `ReadContext`/`WriteContext`/`DocumentationContext` passed through the block tree while reading/writing/documenting. |
| `library/lazy.py` | Lazy parts: `LazyDict` archive entries / bundle chunks parsed on first access, untouched ones written back as original bytes; file and memory sources. `require_file` is lazy by default (`lazy_loading` setting). The GUI receives unloaded parts as `__lazy__` markers and fetches them with `load_lazy_part` when shown. |
| `library/loader.py` | File-type auto-detection (`probe_block_class`) by extension/magic bytes; top-level `require_file`/`require_resource` with an in-process file cache bounded by the `file_cache_size` setting (least recently required files dropped, `pin_file` keeps the GUI's open file). |
| `library/changes_service.py` | Tracks unsaved GUI edits against the loaded data tree. |
| `library/spatial_edit.py` | Spatial edits: blocks declaring `spatial_edit` kinds in their schema (`SpatialEditable`) take "moved handle X to position / rotation" events from a 3D viewer, return the native values to change, and the handle is read back as stored (one undoable change). Skill `read-block-framework`. |
| `library/utils/asm_runner.py` | 32-bit x86 snippet interpreter (IDA syntax) used to execute and progressively port disassembled game routines; production code never uses it, the ASM-driven decompressor twins in `test/resources/eac/archives/test_compressed_block.py` do. |
| `resources/eac/` | EA Canada format definitions built from `read_blocks` primitives (bitmaps, archives, fonts, audio, geometries, maps, car specs, TNFS and NFS2 SE replays). Shared across many NFS titles. `compressions/` holds the pure-Python decompressors and compressors (RefPack, QFS2, QFS3, NFSU's JDLZ, NFSU2's HUFF = QFS3 behind a 16-byte header, NFS HP2 PS2's COMP) behind `EacCompressedBlock`, which writes a resource back with the algorithm it was read with (`compression_flags` in its data, new data gets RefPack); a format of one algorithm passes it as `compression` with its own `possible_blocks` (`NfsuJdlzCompressedBlock`, `Nfs6Ps2CompressedBlock`). Formats, game addresses and compressor notes: `resources/eac_compressions.md`. Compressor output is checked with the games' ASM decoders in `test_compressed_block.py`. |
| `resources/eac/maps/`, `resources/eac/geometries/` | Per-game specializations (`tnfs.py`, `nfs2.py`, `nfs3.py`, `nfs5.py`, ...). |
| `resources/common/` | Vendor-neutral formats: Targa image (also a fallback), PCX image, Sega Saturn sound driver tone banks. |
| `resources/blackbox/` | Blackbox-studio (later NFS titles) formats, NFS Underground 1, 2 and Most Wanted, NFS Hot Pursuit 2 PS2 (`nfs6_ps2.py` modules, see its section below): `chunks.py` (the chunk kit: `ChunkBlock`, chunk walks and peeks, dispatch by chunk id; skill `nfs-resource-formats`), `geometries/` (car and world geometry packs), `bitmaps/` (texture packs, TPK), `maps/` (chunk bundles, scenery, streaming sections; `NfsuTrackBundle` is a race's `TRACKBnnnn.lzc` or an NFSU2/NFSMW location bundle `LxRA.BUN`), `audios/` (NFS HP2 PS2 music `JUKEBOXM.JBC`), `archives.py` (JDLZ-compressed files). |
| `resources/eac/fields/` | Small reusable domain blocks: `Point2D`/`Point3D`/`RGBBlock`, angle/time fields. |
| `resources/*.md` | **Auto-generated** per-game docs (`generate_resource_doc.py`). Never hand-edit — edit the block definitions/descriptions and regenerate. |
| `serializers/` | Turn parsed block data into common output formats and back. One serializer class per resource kind, named by a block's `serializer` class attribute and exported by `serializers/__init__.py`. |
| `api/` | Python↔JS bridge (pywebview/eel) exposing library + serializers to the GUI. |
| `frontend/` | Angular GUI. `.../editor/library/*.block-ui` = generic components, one per `read_blocks` base class. `.../editor/eac/*` and `.../editor/common/*` = bespoke rich viewers (image, 3D geometry, map, audio, font, hex/targa, TNFS / NFS2 / NFS3 car specs) and widgets they share (`curve-editor` = editable SVG charts, `stat-tiles`). `common/obj-viewer/viewer-sky.ts` = the baked gg-web-engine procedural sky every 3D viewer uses as background and environment light (a track's own skybox sphere is drawn over it). `src/nfs-three-lib/` = three.js code shared with nfs-web, copied there as it is. |
| `actions/` | OS-integration entry points (convert all, open in GUI editor, uncompress) wired to file-manager context menus / installers. |
| `test/` | unittest suite mirroring `library/`/`resources/`. `test/golden_corpus/` + `test/test_gui_golden_corpus.sh` = manual smoke test that opens every sample file through `run.py`. |
| `icons/` | App icon source (`tailslab.png`) and the per-platform icons made from it by `icons/generate_icons.py` (also writes the GUI's favicon and `assets/logo.png`). |
| `QA/` | QA knowledge base for testing the GUI application: application/UI maps, test strategy/plan, regression procedure, known issues, environment setup (incl. how to get a browser-automatable instance of the desktop GUI), and test history. Start at `QA/CLAUDE_QA_INSTRUCTIONS.md`. |
| `generate_resource_doc.py` | Regenerates `resources/*.md` from block schemas. |

## Dev environment

- Python **3.14**, venv at `./.venv` (see `AI_AGENTS.md`). Always invoke `./.venv/bin/python`.
- Backend tests: `./.venv/bin/python -m unittest` (target one module with e.g.
  `-m unittest test.library.read_blocks.test_array`).
- Python formatting: `./.venv/bin/ruff format .` (Ruff, config in `pyproject.toml`; dev deps in
  `requirements-dev.txt`). Like prettier for the frontend, `.github/workflows/build-extras.yml` runs it
  on every PR/push to main and commits the result, so it's never a blocking check.
- Frontend: `cd frontend && npm install` once; `npm run start` for the dev server;
  CI-equivalent test run: `npm run test -- --watch=false --no-progress --browsers=ChromeHeadless`.
  Needs Node `^22.22.3 || ^24.15.0 || >=26` (`engines` in `frontend/package.json`); as root or in a
  sandbox, Karma's Chrome needs `--no-sandbox` (point `CHROME_BIN` at a wrapper script). Cloud-container
  setup and headless GUI screenshots: `QA/TEST_ENVIRONMENT.md`.
- `.github/workflows/build-extras.yml` runs on every PR and push to main: `ruff format`, prettier,
  `generate_resource_doc.py`, `generate_build_configs.py` and `npm run build`, then commits the result
  (incl. `frontend/dist`). Regenerating these by hand is only needed for a branch that gets no PR.
- Run the app: `python run.py [path/to/file]`; `python run.py --dev` for the hot-reload GUI
  (see `README.md` "Debugging the Angular frontend" for the full dev-server dance, incl. Linux
  differences).
- GUI log: `~/nfs-resources-converter-logs.log` (`config.LOG_FILE_PATH`), Python logging and stdout/stderr. Every
  save logs "Saved <path> (<n> bytes)"; `save_file` checks the size on disk and returns it, the GUI shows it.
  `frontend/src/assets/js-error-logger.js` (loaded by `index.html` before the Angular bundle) sends uncaught JS
  errors, scripts that fail to load and `console.error` to it through the `log_frontend_message` endpoint, every line
  prefixed `[JS]`. On Windows the GUI needs the Edge WebView2 Runtime: without it pywebview falls back to MSHTML (IE11,
  white window), so `gui_editor_windows.py` shows a message box and exits instead; the installer installs the runtime.
  `gui_editor_windows.py` also maps `.js` / `.mjs` / `.css` to their standard types in `mimetypes`, which takes them from
  the Windows registry (`.js` is often `text/plain` there, and the web view refuses module scripts with it).
- `ffmpeg` and Blender 4+ are required for audio/video/3D conversions.
- The gg-web-engine export (`.glb` + `.meta`) imports gg-web-engine's Blender `exporter.py` in the generated Blender
  script, downloaded from the engine's main branch and cached in `~/.nfs-resources-converter/gg_web_engine_exporter`
  for 24 h (`serializers/common/three_d/gg_web_engine_exporter.py`; delete `.meta.json` there to force a download).
  What the exporter can't write is added to its `.meta` afterwards, keeping the exporter's part byte-identical:
  `Scene.meta_extras` (top level keys, e.g. the FCE3/FCE4 `half_size` as `collisionHalfSize` in the game's axes) and
  curve properties Blender can't carry (`_add_meta_curve_properties`).
- CI (`.github/workflows/pull_request_build.yml`) runs exactly the two test commands above —
  keep both green before considering a change done.

## Releases

- A push to main whose commit message contains `[release]` runs `.github/workflows/release.yml`: it tags
  `v<version>` (`version.py`), builds the Windows installer + portable `.exe` and the macOS `.dmg` (PyInstaller
  `tailslab.spec`; the Linux build is commented out), publishes them as a GitHub release, then commits the patch version
  bump (`chore: bump version to <n> [skip ci]`). `build-extras.yml` skips `[release]` commits.
- Before a release (`QA/REGRESSION.md` derives the full scope from the diff): both test suites; the games round-trip
  (`NFS_GAMES_ROUNDTRIP=1`, "Conventions worth knowing"), its `game_files_stats.txt` / `game_files_failures.txt`
  committed with no regressions; `test/test_gui_golden_corpus.sh` (every sample opens); `run.py convert` of `games/`
  at the previous tag and at HEAD, the outputs differing only by what the release changes. The binaries (installing,
  starting, the version in the menu, opening files from the file manager) are checked by hand on each platform.
- A problem found in a release is fixed on a hotfix branch: a failing test for it first where possible, then that fix
  only, no other changes; merged to main and released.

## Keep this file and the skills current

This file and the two skills (`read-block-framework`, `nfs-resource-formats`) are meant to track
the codebase as it actually is right now. If, while working, you find a statement here that's
wrong, incomplete, or no longer matches the code — or you add something (a block type, a
convention, a directory) that future sessions would benefit from knowing about — update the
relevant file as part of your change, don't just note it in conversation.

When you do:
- Describe **only the current state**, as if it had always been this way. Don't write change-log
  style prose ("used to be X, now Y", "X was migrated/removed/renamed", "previously..."). If
  something is gone, delete its mention instead of noting its absence.
- Keep entries dry and reference-like (what exists, where, what it's for), matching the style
  already used here — not narration of how it got that way.
- Prefer editing the smallest section that's actually stale over rewriting the whole file.

## Conventions worth knowing

- `library/loader.py`'s `_find_block_class` imports resource modules **locally, inside each branch**
  on purpose (one process is spawned per file conversion, so this avoids loading every parser every
  time). Follow that pattern there rather than importing at module top level.
- Field extras dict (third tuple element in `Fields`) keys: `description`, `is_unknown`,
  `custom_offset`, `usage` (comma-separated subset of `ui`/`io`/`doc`, default = everywhere).
- Count, offset and size fields (header members of a structure, from a file or a decompiled struct) use the field
  references `CountOf('x')`, `OffsetOf('x')`, `SizeOf('x', ...)`, `OwnSize()` (`+ n` / `- n`), `ItemOffsetsOf('x')`
  (an offset table of the items of array `x`) as programmatic values,
  and a length that is a sibling field is its path (`ArrayBlock(length='num_x')`, `Padding(to='x_ptr')`), not
  lambdas: offsets and sizes are then filled in after the write instead of estimated (skill `nfs-resource-formats`).
  An array without a stored count takes `byte_length=` (`REMAINING`: up to the end of the file or archive item),
  `stop_before=` / `stop_after=` (a terminator), never a function counting its items in the bytes first; the rest
  of a file is `BytesBlock(length=REMAINING)`.
  A Black Box chunk is a `ChunkBlock` of `resources/blackbox/chunks.py` (`CHUNK_ID`, `ALIGNMENT`: the id, length and
  0x11 filler fields), its records `records_to_chunk_end(child[, size])`, its sub-chunks `chunks_field(...)`.
- A record whose type is a magic id or type tag at a fixed offset (a `switch (id)` over a union in decompiled code) is
  a `MagicDispatchBlock(possible_blocks, field='identifier', fallback=None)` (`library/read_blocks/delegates.py`): each
  block's id field has an `Eq` / `Or` validator, the first block in order accepting the bytes is read (`fallback`: the
  index of an unknown-record block, else an unknown id raises). No hand-written choice function.
- Serializers (`serializers/base.py`): the GUI convert panel entry is a class attribute `ui = UiSerialization(...)`
  (`JSON_UI`, `REVERSIBLE_JSON_UI`, `PNG_UI`, `REVERSIBLE_PNG_UI`, `DIRECTORY_UI`; `ui_serialization()` sends it), a
  file output's path `self.output_path(path, id)`, the data an import replaces `current_resource(id, block)`. JSON:
  `JsonSerializer` (the fields the GUI shows), `ReversibleJsonSerializer` (imports back, `merge_json_values`; hooks
  `json_value` / `json_to_data`, `with_bin` also writes `<name>.bin`), `CompleteJsonSerializer` (every field). Shared
  pieces: archive items `export_child` / `write_skipped` / `unique_name`; WAVs `write_wav_with_meta` + `loop_meta`
  (`serializers/audios.py`); textures written on first use `TextureExporter` (`serializers/geometries.py`); track
  exports `track_map_scene`, `terrain_chunk_scene`, `road_path_curve`, `write_terrain_chunks_json`
  (`serializers/common/three_d/scenes.py`); `Mesh.sub_meshes()`, `change_axes(..., pivot=True)`; vertex colours
  `vertex_colors` (OBJ `v` colours with 4 decimals, which three.js OBJLoader and Blender's OBJ import (the `.blend`'s
  colour attribute "Color", no alpha) decode from sRGB; GLB COLOR_0 float VEC3 / VEC4 as given, not linearized, by
  `add_glb_vertex_attributes`, corners at one place told apart by their triangles (`_match_corner_values`), Blender
  told to write none: `_gg_scene_export_options`; `Mesh` operations keep every per-vertex list in sync). A serializer
  fills `vertex_colors` from the game's colours with `rgba_floats` (`library/utils/colors.py`); the exporter knows no
  game. The GLB steps take the scene's sub-meshes in OBJ order: sub-meshes of one name (Blender's `.001` nodes, in no
  fixed order) are told apart by their positions (`_mesh_nodes`).
  Lookups: `require_resource_as(id, ShpiBlock)` (through compressed wrappers), `find_chunk(s)` (data of chunks by id,
  `resources/blackbox/chunks.py`), `find_file_case_insensitive` / `find_folder_case_insensitive`
  (`library/utils/file_utils.py`). Colours: `library/utils/colors.py` (`decode_colors` / `encode_colors` of whole
  arrays: packed ARGB formats, BGR555, DOS 6-bit; `rgba_channels`, `rgba_floats`, `rgba_image`, `image_rgba`,
  `rgb_palette`), never per pixel.
- Resource ids (`library/utils/id.py`, `frontend/src/app/utils/join-id.ts`, the same rules): a file's id is
  `path_to_name` of its path (`__` escaped as `_%5F`, `:` as `---DRIVE`), a resource in it adds `__` and its path in
  the file's data (`children/3/item/data`), which never contains `__` nor starts with `_`; ids split at their last
  `__` (a file name ending in `_` gives `TRACK___children/0`). Build ids with `path_to_name` + `join_id`, read them
  with `split_id` / `is_file_id` / `id_to_path` / `split_last_id_part` / `parse_item_id` (archive id and index of
  an archive item), never by splitting `__` by hand.
- `frontend/src/nfs-three-lib/` (README there) is copied into the nfs-web game as it is: its files import only each
  other and `three`, `@gg-web-engine/core`, `rxjs`, nothing else of the frontend (a part they need is brought into it),
  and hold no specs (they are tested next to the GUI components using them). It has `TnfsCarMeshController` (and
  `TnfsSkylineMemorialCarMeshController`, the Japanese PSX cars' Gouraud colours; `createTnfsCarMeshController` picks one),
  `Nfs2CarMeshController`, `FceCarMeshController` (NFS3 / NFS4 paint in the fragment shader, by the paint mask's
  alpha; NFS3 / NFS4 chrome), `Nfs5CarMeshController` (NFS5 CRP cars as Porsche.exe draws them, its specular pass
  included, its rules in `nfs5-car-parts.ts`; NFS5 section), `Nfs6Ps2CarMeshController` (NFS HP2 PS2 cars), `Nfs6CarMeshController` (NFS HP2 PC
  cars), `scene-sky.ts` (a scene's sky cube and the sun of a gg-web-engine procedural sky, for car shaders lit by the
  scene; the `scene.userData` keys of NFS4's sky top colour and track light, `SCENE_SKY_TOP_COLOR` and
  `SCENE_TRACK_LIGHT`) and `setupNfs1Texture`; the other car mesh controllers (`*-car-mesh-controller.ts`) and the
  track props controllers (`*track-props-controller.ts`) in `frontend/.../editor/eac/` are copied into nfs-web too,
  with their import paths changed: keep them free of GUI services, depending on three.js, gg-web-engine and rxjs only.
  Meshes of the GUI's OBJ models share a material per MTL material, nfs-web's GLB ones don't: code changing a
  material's shader must change each material once. nfs-web loads the converter's gg-web-engine export with "Add props
  to obj" off, so a track's props must reach it as dummies.
- TNFS GLBs for nfs-web (chunked `*.TRI` terrain chunks and every ORIP model: cars, props) are exported without NORMAL / TANGENT
  (`Scene(export_normals=False)`, the exporter's `export_normals` / `export_tangents` options): nfs-web draws them unlit.
  Blender then splits vertices along texture coordinate seams only. An option that the loaded `exporter.py` does not
  accept yet is dropped (`_gg_export_options` in the Blender script, warning in the converter log) and the GLB keeps
  its normals.
- Track viewer editing (`TrackMapBlockUiComponent` + `common/spatial-edit/`): the viewport's edit panel offers the
  `spatial_edit` kinds of the block (View, then e.g. Props / Terrain / Road for TNFS); left click selects, a left drag
  on empty space selects the visible handles in a box (Shift adds, Ctrl / Cmd removes, for clicks too); the gizmo
  (only the declared axes) sits at the centre of the selection and moves / turns all of it, committed as one change
  (`spatial_move` takes the moves of every selected handle). "To centre" (M) moves every selected handle to the
  centre of the selection, one change, nothing merged. G / R / F / Esc = move / rotate / frame / deselect. Camera:
  while something is selected, `SelectionOrbit` as in Blender (right drag, middle drag, Alt + left drag or a two
  finger touchpad swipe turns around the selection from where the camera is; the mouse wheel or a pinch for the
  distance; `isTouchpadScroll` tells a swipe from a wheel notch; held still while the gizmo or the box takes the
  pointer), else the free camera (right mouse button held looks around,
  WASD flies); the field of view is fixed. Adapters with `chunkExport` (TNFS) get chunk files from `serialize_chunks`
  (`serializers/common/chunk_export.py`): only the chunks the viewer loads are written, and after a change only the
  loaded chunks whose data fingerprint changed are written and reloaded.
  Viewer overlays (the gizmo, the selection marker, the sky sphere) are marked `userData.viewModeIgnore`
  (`VIEW_MODE_IGNORE`): the shading modes (`ViewModeController`) leave them alone; an edge line on a gizmo picking mesh
  would take the gizmo's hits.
- Track viewer minimap (`common/minimap`): the adapter's road spline (the race route: "Spline item" fly-to, track
  length) and its other roads (`TrackLayout.roads` / `TrackMapAdapter.roads`: alternative routes, shortcuts, branches,
  roads of junctions; `TrackRoad`, game coordinates, Y up), drawn thinner; Shift drags the pointer along any of them.
  Serializer-written layouts carry them as `roads` (`[{closed, points: [{x, y, z}]}]`, e.g. `track_route.json`).
  NFS6 (`aipaths.dat`, `nfs6-route.ts`): the race route is chained from road paths, every road path it leaves out
  (any `path_type` = shortcut difficulty) is an other road; helicopter paths are not drawn.
- Track levels of detail (NFS2 TRK, NFS3 / NFS4 FRD, NFS5 CRP tracks): only the highest one is exported, all of them
  with the setting `maps__save_all_lods`, the mesh names then carrying `_lod<n>_` (`block_<i>_lod<n>__<texture>`,
  NFS5 `terrain_chunk_<i>_<j>_lod<n>_<texture>`; meshes drawn at every level have none). The GUI's track viewer
  exports with it and shows one level at a time (LOD radio group in its viewport, `meshLod` in
  `track-map-world.entity.ts`). An NFS2 TRK block's level is its main set and its extra set (rails, trusses, fences),
  as nfs2sen.exe draws it (0x4361a0): `high_polygons` + `high_extra_polygons`, then `medium_*`, `low_*` (`TRK_LODS`).
  The highest level also carries the road lines of the block's `road_lines` extrablock (type 9), ported from
  0x436d70 / 0x44a510 and its five shape handlers (`nfs2_road_lines`, `nfs2_road_line_quads`): meshes
  `block_<i>__lin<n>`, lifted `NFS2_ROAD_LINE_LIFT` (2 cm) along the slice normals; the `lin<n>` images come from the
  game's `RENDER/PC/DTEXTURE.FSH` (two folders up from the track) into the track's `textures/`. The GUI's track viewer
  falls back to that folder for a texture its QFS archive lacks.
- Vertex colours (`vertex_colors`) of the models: NFS3 / NFS4 FRD vertex shading, NFS5 CRP track corner colours
  (`fd`), NFS6 PC EAGL models other than cars (track compartments, props, sky, actors) and car glass, NFS HP2 PS2 tracks
  and cars, NFSU / NFSU2 / NFSMW worlds and cars (RGBA / 255; PS2 alpha / 128). The Skyline Memorial PSX Gouraud
  colours (128 = 1.0) are the GLB attribute `_PSX_GOURAUD` and `geometry_extra.json` `psx_gouraud` instead. Not
  exported: NFS6 PC car parts but glass (its shaders compute the vertex colour). None in TNFS ORIP / TRI / Saturn ORIX,
  NFS2 GEO / TRK, FCE3 / FCE4. The GUI's model and track viewers show them in the view mode `vertex_colors`
  (`ViewModeController`: the colours alone, unlit, meshes without the geometry attribute `color` grey; offered only while
  a mesh has them); in the `material` mode only the NFS3 / NFS4 track viewer draws them (`terrainVertexShading`, texel x
  colour; the model viewer's MTL materials draw none): how the other games blend them is not traced.
- Track textures (NFS2 TRK, NFS3 / NFS4 FRD): polygons pick the image of the track QFS by SHPI index, and the names
  repeat (NFS2 SE TR060.QFS has 16 `CLIF` images): mesh names `<block>__<texture>` carry the file name the image gets
  in `textures/` (`shpi_texture_names` = `ShpiArchiveSerializer.export_file_names`: `CLIF`, `CLIF0` .. `CLIF14`),
  never the raw alias; an index past the archive gets `<index:04>`. NFS4's indexes skip the `<mirrored>` copies.
  NFS2 UVs come from the COL textures_map `alignment` bit field as nfs2sen.exe computes them (`nfs2_texture_uvs`:
  mirror, then turn, Tex_OrientCorners 0x475164); NFS3 COL props keep the enum reading (`nfs3_col_alignment_uvs`,
  not verified in nfs3.exe). Animated textures (`flags.animated`, `animation_frames` / `animation_delay`) are exported
  with their first frame only.
- NFS2 TRK road physics data (`nfs2_collision_json`, `TrkMapSerializer`): every TRK export also writes
  `collision.json` (compact JSON, `format_version` 1, no setting), what nfs2sen.exe's road physics reads from the TRK
  (polygon search 0x4384c0, barriers 0x44e8e0, track objects 0x441ec0), per block in block order: `first_slice`,
  world `vertices` (game axes, meters, resolved as for drawing), `high_polygons` corners in stored order, polygon_map
  `surfaces` (whole byte) and `vectors`, `road_vectors`, `medians` (median_polygons) and `objects` (track_objects:
  position, radius, number, type), flat lists, floats to 4 decimals. nfs-web's Ammo NFS2 mode reads it: keep the
  keys stable, bump `NFS2_COLLISION_FORMAT_VERSION` when they change. The slices stay in the COL export.
- Conversion settings presets (`config.py`): "No preset" is the `[Conversion]` section, a user-defined preset is a
  `[Conversion: <name>]` section with the conversion settings and input / output paths (everything but
  `selected_preset`, see `CONVERSION_NON_PRESET_KEYS`); a setting missing in a preset takes the built-in default.
  `run.py convert --preset "<name>"` (input and `--out` default to the preset's paths) and the GUI converter's preset
  select use them; a new conversion setting goes into `ConfigManager._get_defaults()` and the converter's form.
- The GUI's New file dialog (File → New..., `NewFileDialogComponent`) lists `library/new_files.py` `NEW_FILE_FORMATS`
  (`new_file_formats` endpoint): games on the left (`NEW_FILE_GAMES`, the last one picked kept in the general setting
  `new_file_game`), the picked game's formats on the right in sections (`NEW_FILE_KINDS`), a search over every game, and
  the selected format's description and folder under them. A format is a file the game has on disk (an archive item,
  such as an ORIP of a CFM or a carp.txt of a car.viv, is added in its archive's editor), listed in every game of its
  `games`: the block's `new_data`, or its `template` (the archive with its items, `archive_data`: the CFM's
  ORIP / SHPI `WRAP` / ORIP / SHPI `WRAP`, the FAM's background / foreground / skybox / props), written under a default
  file name; `compressed` = the class name of the data of a compressed block, `folder` = the folder the loader
  recognises the file in only. `create_new_file` refuses a path the loader would not
  read the new file at as the format, before writing. `test/library/test_new_files.py` creates every format and reads
  it back (same block, same bytes): a format whose empty file the loader does not recognise or read back stays out.
- GUI preferences that must survive a restart go in the general settings (`config.py` `_get_defaults()` +
  `general_config()`, `GeneralConfig` in `api-types.ts`, `patchGeneralConfig`), not `localStorage`: macOS / Windows
  run pywebview with its default `private_mode=True`, which forgets web storage when the app closes.
- Nothing repo-specific overrides standard slash commands (`/code-review`, `/simplify`, etc.).
- Real game files for broader validation live under the gitignored `games/<game>/` folders (e.g. every
  QFS3-compressed file across nfs1/nfs2/nfs2se/nfs3), beyond the few samples in `test/samples/`.
  `test/resources/test_games_directory.py` round-trips (read → write → compare) every one of them in
  `cpu_count() // 2` processes, writing `game_files_stats.txt`, `game_files_failures.txt` (both committed) and
  `game_files_regressions.txt` (gitignored) next to it, then fails if any extension has fewer passed files than in
  the `game_files_stats.txt` committed at git HEAD (committing new stats accepts them as the baseline). Extensions
  without a single read file are left out of the stats. It takes more than 10 minutes, so it's opt-in:
  `NFS_GAMES_ROUNDTRIP=1`; `NFS_GAMES_DIR=test/samples` makes it a seconds-long smoke run without the regression
  check, `NFS_GAMES_EXTENSIONS=.FSH,.QFS` limits it to some extensions (both only print the reports, without
  overwriting the files).
- Unit tests never read `games/`: it is gitignored and empty in CI, so such a test is skipped there or breaks.
  `test_games_directory.py` is the only exception. A test that needs a real file uses a copy committed to
  `test/samples/` (keep it small); `games/` is for probe scripts and the opt-in round-trip only.

## TNFS track export (SIMDATA/MISC/*.TRI)

- `TriMapSerializer` writes the road spline as the curve `road_path` of `map.meta` / `map.glb` (gg-web-engine export),
  with one array per point property, in point order: slope, slant, barrier / verge distances, lanes, AI / traffic speeds
  (per chunk of 4 points), `item_mode` (raw byte value), `left_shoulder_surface_type` / `right_shoulder_surface_type`
  and `left_fence` / `right_fence` (the nibbles of `shoulder_surface_type` / `fence_flag`, left = high nibble),
  `side_normal` (`{x, y, z}` unit vectors to the right side of the road, raw / 32768, on the axes of `points`; a list of
  objects or lists can't pass through Blender ID properties, so `export_scenes` adds such curve properties to the
  `.meta` after the export, `_add_meta_curve_properties` in `scenes.py`). nfs-web
  reads these keys and mirrors the track itself (left / right arrays swapped): keep them stable and unmirrored.
- Fences follow the game's `tnfs_render_track_fence` (SE 0x44a2b4, DOS 0x69719, PSX 0x80046484; `TerrainChunk.build_fence`):
  only the chunk's `fence` byte decides them (`fence_flag` of the spline points is collision only). One vertical quad per
  node, 2 m or 0.9 m (`is_low`) high, standing on the terrain vertex picked by the `item_mode` of the chunk's first node
  (`TerrainChunk._fence_columns`: right A2; left A7, or A8 for 1 and 14..18, lane split / merge mixed; tunnels 7, 9, 12,
  13 none). The vertex comes from the rows the terrain polygons use (`_terrain_rows`), so it stays on the rendered
  edge across the lane split / merge vertex shuffling. Texture id `texture_id` + 32; closed tracks use `ga00` / `ga10`
  / `ga20` for the ids of `fence_texture_id` // 3. The name gets the on-disk case of the FAM bitmap (S3 is case
  sensitive; `GA00` in TR3-TR5, `ga00` elsewhere), and a chunk whose texture the FAM lacks gets no fence, as in SE
  (TR4's 109 chunks with texture `18B0`). UV: half a texture width per node, like the terrain along the road.
- Z-buffer workaround (the game paints the fence over its row's terrain): where the terrain rises (nearly) vertically
  outwards from the fence vertex (within `FENCE_WALL_MAX_ANGLE`), the fence bottom moves `FENCE_WALL_SHIFT` towards
  the road along the terrain edge, or the wall and the fence z-fight (TR7, TR4). Mesh names in the single-file map are
  `terrain_chunk_{i}_{0..9}_{texture}` (strips) and `terrain_chunk_{i}_{left|right}fence_{texture}`: nfs-web picks the
  material from the text after the last `_`.
- Chunked export (`maps__save_as_chunked`): files of `maps__tnfs_chunks_per_file` TRI chunks each (TNFS only, default
  1; the last file can hold fewer), named `terrain_chunk_<n>`, or `terrain_block<chunks per file>_<n>` with more than
  one chunk per file, positioned at the first road point of their first chunk (map dummy `chunk_<n>`, `chunk` = the
  file name, `children` = the next file, the last one links to `chunk_0` on closed tracks). Prop dummies / baked props
  of the file's road points go in it, positions relative to it. Strips and fences of a file are merged into one mesh
  per texture, `<file name>_<texture>` (`_merge_meshes_by_texture`). The GUI's track viewer always asks for 1 chunk
  per file.
- `TriMapSerializer.serialize_chunks` (the GUI viewer's partial export) writes the same `terrain_chunk_<i>` files as
  the chunked export with one chunk per file and props as dummies. A chunk's fingerprint (`chunk_fingerprints`)
  covers the previous, own and next terrain entries and their road points (a lane merge changes the next chunk's first
  row, so chunks are built in ascending order, each once), its props and their descriptions, the fence settings and
  the FAM bitmap names; bump `CHUNK_EXPORT_VERSION` when the chunk files change for the same data.
- Spatial edits of `TriMap` (export space = game axes with y / z swapped): `prop` (re-anchored to the nearest road
  point, 8.8 offset, yaw as the 8-bit angle relative to the road heading), `terrain_vertex` (id `<chunk>/<row>/<A
  index>`; rows are offset chains A0 <- road point, A1 / A6 <- A0, A2..A5 / A7..A10 <- the previous one: the next
  vertex's offset is fixed so it stays), `road_point` (its terrain row and props move with it; orientation, slope =
  atan2(dy, horizontal distance) and side normal of the point and the previous one are recomputed, side normal kept
  half-length with its tilt).
- Props are dummies `proxy_<n>` (`_prop_json`) with properties `is_prop`, `type`, `road_index`, `object_index` (index
  in the TRI `props` array, the game's road object index for `get_sign_status`) and `object_rotation` (raw 8-bit
  `rotation` byte; a knocked-down bitmap sign falls the other way when > 64), plus the model / texture keys of the
  prop type. nfs-web reads them: keep them stable.

## TNFS horizon (SIMDATA/*TRACKFM/*.FAM, bitmap `horz`)

- `ShpiArchiveSerializer.serialize_sky` writes `spherical.png` (2048x1024 equirectangular, eye level in the middle, heading 0 at the
  centre) with `library/utils/nfs1_panorama_to_spherical.py`, which places `horz` as Win95 SE draws it: ring type 0
  scrolls it (1280 texels per turn, 2 px rows at 640x480, row `pivot_y` on the horizon line), ring type 1 draws a ring
  of 180 degrees per bitmap (mirrored second half with the mirror flag), texel rows 1..H-2 over
  `ring_y_offset +- ring_height` px. Screen px become angles with the focal length of the 96 degrees chase cameras
  (320 / tan(48 deg)). Settings: `MISC/<track>INFO` for `_T01` FAMs, the executable's table (`SE_HORIZON_SETTINGS`)
  otherwise. nfs-web makes cube map faces of `spherical.png`.

## NFS2 SE sky (`GAMEDATA/TRACKS/SE/3TR<nn>.HRZ`, the first 8 images of `TR<nn>0.QFS`, `SKY.FSH`)

- `serialize_sky` writes `spherical.png` (TNFS layout) next to the PNGs of `TRACKS/SE/TR<nn>0.QFS` / `TR<nn>0M.QFS`,
  so also into `TR<nn>.TRK/textures/` (nfs-web loads that one), with `library/utils/eac_horizon_to_spherical.py`
  (`horizon_archive_kind`, `serialize_horizon_sky`; NFS2 SE, NFS3 and NFS4 share EA's horizon code `hrzsku.c`, the
  module docstring has the drawing order and what is verified). Settings `Nfs2SeHorizonInfo`
  (`resources/eac/horizons.py`, exported as `.HRZ.json`). Verified in nfs2sea.exe (the 3D accelerated build; nfs-web
  `decomp/nfs2/nfs2sea.exe.gzf`, `Hrz_*` names): ring point k at heading angle + k * 22.5 deg (clockwise from +Z),
  every point projected at the flat projection distance D (a height h at elevation atan(h / D) in the texture),
  heights as 16.16 fractions of the Gouraud height, the cloud dome `CLD<track>` (tracks 2..7; one tile per grid cell,
  added with Glide (source alpha, one), track 7 alpha blended at 0x7f). `TRACKS/PC` (`TR<nn>.HRZ`, `Nfs2HorizonInfo`, nfs2sen.exe
  software renderer, other code) keeps the strips pasted side by side (not ported).

## NFS3 sky (`GameData/Tracks/TRK<nnn>/3TR<nn>.HRZ`, the first 8 images of `TR<nn>0.QFS`, `SKY.FSH`)

- `spherical.png` next to the PNGs of `TR<nn>0.QFS`, so also in `TR<nn>.FRD/textures/`; settings `Nfs3HorizonInfo`
  (day file only), clouds `CLDD`, sun `SUND` with its SHPI text (`A<deg> B<deg> R<size / 10>`, `ROTATE`, `NOADD`,
  `INFRONT`). Verified in nfs3.exe (`decomp/nfs3/nfs3.exe.gzf`, `Hrz_*`): the band is a straight wall of 8 sectors
  (2 pi R / 16 wide each) across the view at distance R, scrolled so the view centre shows sector 16 * (heading +
  0.53127 + angle) + 3.5: sector k starts at heading k / 16 + 0.25 - angle; the texture keeps that view centre
  mapping, heights at atan(h / R). Cloud dome: 13 x 13 points of i * 450 - 3000, y = offset + 3 * height *
  cos(2 pi r / 12000), random vertex brightness (fixed seed here), smoothed. Night (`N`), weather (`W`, `NW`): other
  HRZ files and `CLDN` / `CLWD` / `CLWN`, `SUNN` / `SUNW` / `SNNW` of the same `SKY.FSH`, the same strips (not made).

## NFS4 sky (`Data/Tracks/<track>/Tr.ini`, `sky.qfs`)

- `spherical.png` next to the PNGs of `sky.qfs` (strips `HDC0`..`HDC7`, clouds `CLDD`, sun `SUND`); settings
  `Nfs4TrackIni` (`[strip]`, `[clouds]`, `[fog]`, `[sun]`; `hrzAngle`, sun angles in turns). Verified in nfs4.exe
  (`decomp/nfs4/nfs4.exe.gzf`): NFS3's code with 16 sectors from the view centre at 16 * (heading + 0.5 + angle) + 8
  (sector k starts at heading k / 16 - angle), `cloudHeight` already 3x, U / V scale per grid cell, `cloudNimbus`
  0..1; the sun from `[sun]` with `hasSun=1`, else from the `SUND` text. Night and weather: `TrN.ini` / `TrW.ini` /
  `TrNW.ini` with `HNC*` / `HDW*` / `HNW*`, `CLDN` / `CLWD`..., `SUNN` / `SUNW` / `SNNW` (not made).

## NFS6 sky (`tracks/<location>/persist.viv`: `skyg.o` + `sky.fsh`)

- `serialize_sky` writes `persist.viv/sky.fsh/spherical.png` (same layout as TNFS; `library/utils/sky_spherical.py`
  has the shared layout: centre column = +Z, a quarter right = +X, axes of the track data; +X until 2026-11-16, a quarter turn off in nfs-web) with
  `library/utils/nfs6_sky_to_spherical.py`: every pixel casts a ray from the eye against the triangles of the
  `skyg.o` meshes (`read_eagl_meshes`), perspective-correct UVs, texture repeated, times the vertex colour, meshes
  alpha blended in render method order. Verified in NFSHP2.exe (nfs-web `decomp/nfs6/NFSHP2.exe.gzf`, names there):
  the model follows the camera 12.4 below the eye (`Nfs6Persist_DrawSky` 0x4387d0), alpha BLEND
  (`Eagl_SetTrackBlendStates`), one sky per location (all `levelNN` the same), `Tr.ini` / `sun.ini` / `Fog.ini` not
  read. Left out: the sky fog (FogSkyDensity * FogDensity * 0.04 of the compartment's `drvpath.ini` effects, 0 in
  Alpine and Medit), the sun glow flare. Below the meshes: black (every clear colour the executable sets). The painted
  sun of Tropics and Alpine falls on the `lighting.ini` `[sun]` direction.

## NFS5 sky (`GameData/Track/Sky/<track>.fsh`, `.txt`, `.bin`)

- `serialize_sky` writes `Sky/<Track>.fsh/spherical.png` with `library/utils/nfs5_sky_to_spherical.py` (the track
  picks the files by its name, any case: `alps.crp` -> `Alps.*`, `monaco1.crp` -> `Monaco1.*`; `Monaco.*` and
  `default.*` belong to no track). Checked against the unprotected Porsche.exe (nfs-web `decomp/nfs5`, addresses in
  the module docstring): `.txt` layers (HIGH level, weather region A; one layer per texture, `flat` = untextured) on
  the dome, a 16x16 vertex grid of side `dome_size` curved down (`dome_height` - `dome_curvature` (a^2 + b^2)),
  turned by `dome_rotation`, centred on the eye; sky map pixel (j, i) = vertex (i, j) colour, texture UV (j, i) times
  the scale factors; each ray is cast against the paraboloid (nothing beyond the grid square). Horizon: 16 flat quads
  on a cylinder of radius 400 from `horizon_rotation`, between `horizon_bottom` and + `horizon_height`, quad i
  showing cell `horizon_cells[i]` of `horz` (`horizon_cell_columns` x `horizon_cell_rows`, v 0.01..0.98 of the cell,
  high byte = mirrored), tinted by `hzcl` (row 0 top, row 1 bottom vertices, from column `horizon_colour_start`).
  Fields: `Nfs5SkyBin`, `resources/eac/maps/nfs5_sky.py`, exported as `<name>.bin.json`. Not traced: layer blend
  states (alpha blending in file order), the hzcl blend (modulate), region B mixing, wind, warp, sun. Below the
  horizon one flat colour (mean of the band's bottom edge).

## NFS Underground race paths (`TRACKS/TRACKBnnnn.lzc`, `resources/blackbox/maps/nfsu.py`)

- Race ids: 10xx circuits, 11xx sprints, 12xx drag, 13xx drift; 1099 is a test track (`STREAML1RX`, no roads).
  Every race bundle has the track paths chunk 0x80034147 (`NfsuTrackPath`: NFS HP2 PS2's 0x34148 records / 0x34149
  points, one path, the race route, 2D; 0x3414a not decoded) and the roads chunk 0x34121 (`NfsuRoads`: roads of
  0x27c-byte headers and 136-byte nodes with heights, `road_id` >= 100 = side streets; 0x34122 / 0x34124 not
  decoded). `matches_chunk` (record sizes) leaves other layouts of the two ids raw. All 31 race bundles write back byte-exact.
- `NfsuTrackBundleSerializer.track_paths` (the hook for other Black Box games: route + `BlackBoxRoad`s, a height None
  = from the world, `blackbox_road_heights`) gives path 0 (`blackbox_route`) with heights of the nearest road segment
  (`nfsu_heights_from_roads`, the least distance + height difference to the previous point: bridges) and every road
  (`nfsu_roads`); `_serialize_route` writes them to `track_route.json`, read by `NFSU_TRACK_ADAPTER`
  (`loadTrackRouteLayout`, no route: chunk centres as dots). NFSU2 and NFSMW: their own sections below.
- Heights the data lacks (`nfsu_ground_heights`): floor triangles of the world in a grid (`NfsuFloorGrid`, made once
  per world). `NfsuWorld` takes them from the terrain and road meshes `TRN_*` only, facing up (down = tunnel and bridge
  ceilings), road meshes (`*_ROAD*`) over the terrain under the same point; trees, lamps, roofs and the panorama
  `PAN_*` (NFSU2's distant hills and sea, under and over the city) never. Where several floors lie under the points
  (bridges, tunnels), the heights with the least total climb (Viterbi; climb beyond a 15 % slope counted 11 times).
  `Nfs6Ps2World` keeps every mesh, both facings.

## NFS Underground 2 roads (`TRACKS/ROUTESLxRx/`, `resources/blackbox/maps/nfsu2.py`)

- A location bundle `LxRy.BUN` hosts many races; its folder `ROUTESLxRy/` holds `RoutesAll.bin` (every road of the
  location, L4RA: 971), `RoutesFreeRoam.bin`, `Routes<race>F.bin` / `B.bin` (the roads of a race, forward /
  backward), `Paths<race>.bin` (0x80034147 with sub-chunks 0x34148 = 24-byte points of up to 40 path pieces with
  distances, 0x34149 variable records with race ids and names, 0x3414a / 0x3414c / 0x3414d; not decoded, a graph, not one path),
  `TrackPosMarkers*.bin` (0x34146). The road files are chunks 0x34121 / 0x34122 / 0x34123; 0x34121 is
  `Nfsu2Roads` (140-byte headers, 56-byte nodes: x, y, route distance of the race file, direction x 32767; no
  heights; a name with leftover bytes after its null, `name_padding`), the other two stay raw. All 226 `Routes*.bin`
  write back byte-exact.
- `nfsu2_track_paths` (branch of `NfsuTrackBundleSerializer.track_paths`, which gets the bundle path from
  `NfsuWorld.bundle_path`): no route (chunk centres as dots), every road of `ROUTES<bundle>/RoutesAll.bin` as `roads`,
  heights from the world (`nfsu_ground_heights`, about 2 s for L4RA).

## NFS Most Wanted road network (`TRACKS/L2RA.BUN` chunk 0x3b800, `resources/blackbox/maps/nfsmw.py`)

- `NfsmwRoadNetwork`: a "CARP" pack (table of 16-byte entries: tag stored last character first, kind, size, count,
  offset from the entry; then the data blocks, 0xAA-padded to 16 bytes): grid cells `CGcn` (raw), grid `CGrd`, header
  `RNhd`, 4385 nodes `RNnd` (32 bytes: position, profile, up to 7 segments), 710 lane profiles `RNpf`, 1308 roads
  `RNrd` (not decoded), 6538 segments `RNsg` (22 bytes: cubic Bezier between two nodes, length in m * 65.536, handle
  lengths in m * 131.072, directions as signed bytes * 127; units fitted to the stored lengths, 0.03 % median error).
  Positions are simulation axes (Y up): world / scenery axes are (z, -x, y) (checked against the ground under the
  nodes). `matches_chunk` wants this exact 12-tag table; L2RA.BUN writes back byte-exact. Other CARP packs (0x3b811,
  NIS bundles) stay raw.
- `track_paths` of an NFSMW location (`nfsmw_track_paths`, `serializers/misc/nfsmw_road_network.py`): no route (chunk
  centres as dots), every road as `roads`: segments chained through nodes with two segments, sampled every 10 m / 15
  degrees of turn, heights from the nodes, rounded to 1 cm (`track_route.json` about 1.8 MB, 4772 roads). Races keep
  no route: `GLOBAL/gameplay.bin` lists their checkpoints and `BARRIER_SPLINE_*` barriers, the game routes them over
  the network.

## NFS Hot Pursuit 2 PC cars (`Cars/<car>/car.viv`: `car.o`, EAGL models, `resources/eac/geometries/nfs6.py`)

- Car render methods use the microcodes `EASVehiclePaint` (default), `EASVehicleRubber`, `EASVehicleGlass`,
  `EASVehicleGeneric` (the `~<microcode>` suffix of the geometry name). They live in `EAGL/eaglrm.o` as ETT objects
  (`EaglEtt_ReadObject` 0x5688f0: vertex declaration, techniques of 3 slots = the vehicle computation index of the
  graphics detail, `Options_ApplyGraphicsDetail` 0x431280; per slot the first valid technique) with D3D8 vs.1.1 /
  ps.1.1 bytecode. A render method's (count, pointer) parameters bind the named constants (`__COORD4:::gAmbientSky`...)
  to the shader registers in order. The game draws technique 0 of slot 0 (graphics detail 2..4, ps.1.1).
- What that technique does (constants from `VehicleRender_SetLightConstants` 0x412f00 / `SetFrameConstants`
  0x4134c0 / `UpdateHotSpecular` 0x413670, `Vehicle_SetSkinLighting` 0x431d30): no sun diffuse light; per vertex the
  hemisphere ambient (lighting.ini [ambientground] to [ambientsky] by the world normal's height; glass: the vertex
  color instead), Blinn specular with the camera and the lighting.ini sun position (paint: vehicle.ini skin specular
  color + sun intensity x sun color, ^ specular_paint_exponent, plus the hot spot color ^ [effects]
  specular_hotspot_exponent; generic the first only; rubber / glass white ^ their exponent), sphere map coordinates
  of normalize(normal + 0.4 x model position) in view space, 1 - (n.xy x 0.425 + 0.5). Per pixel: (vertex color x
  texture + texture alpha x (environment + specular)) x max(road light level, 0.4); texture alpha = reflection mask.
  Environment map: Cars/common.fsh `refl` (frontend), replaced in a race by the location's `staticenvmap.fsh`
  (first image). Paint, rubber and generic draw opaque; glass blends by the geometry name (`ALPHA_TRANS` alpha,
  `ALPHA_ADD` added, no depth writes, after the opaque ones; `VehicleRender_DrawPasses` 0x413890).
- `EaglModelSerializer` car export (`nfs6_car_scene`): mesh names `<lod>_<index>_<geometry>`, game normals (OBJ `vn`,
  GLB `_GAME_NORMAL`), glass vertex colors (OBJ rgb, GLB COLOR_0 RGBA as stored), textures with their alpha
  (`alpha_mode opaque`), mesh properties `eaglShader`, `eaglBlend`, `eaglVertexAlpha` (glass; an OBJ has no vertex
  alpha) in `geometry_extra.json` `objects` / GLB node extras; `skins.json` (`specular`: the skin's vehicle.ini keys,
  `nfs6_skin_specular`); `lighting.json` (`nfs6_car_lighting`: vehicle type, hot spot exponent, the common.fsh
  environment map, per `tracks/<location>` its lighting.ini values and environment map, textures in
  `textures/environment/`).
- `Nfs6CarMeshController` (`nfs-three-lib`) replaces the materials' lighting with these shaders (helpers
  `nfs6Lit`, `nfs6PixelColor`... tested in `eagl-model.block-ui/nfs6-car-mesh-controller.spec.ts`, also by rendering),
  world up = +z, sun position in the track export's axes (`nfs6TrackToWorld`). `sceneLighting` (a `SceneSun`) lights
  it by the scene instead: the sky / ground colors are means of `scene.background` (`SCENE_SKY_MEAN_GLSL`), the sun
  that one; `sceneReflection` reflects `scene.background` instead of the sphere map. The GUI lights the car with
  Parkland's lighting.ini by default (lighting radio: the locations or the viewer's sky; reflection: track / showroom
  environment map or the viewer's sky; road light level 1). Not
  ported: damage texture, fog, technique sampler states, draw order within a pass, addon visibility. A model whose
  meshes have no `eaglShader` property (an older export) keeps its materials (`hasGameShading` false). `baseUrl`
  gives the skins' folder for a GLB (embedded textures); `speed` can be set every frame, negative in reverse. nfs-web
  (`Nfs6CarModel`) uses it with the location `lighting.json` picks and its environment map, and reads the mesh names,
  properties and JSON files: keep them stable.

## NFS Hot Pursuit 2 PC car specs (`Cars/<car>/*.ini`, `Cars/*.ini`, `Cars/cartable.viv`)

- Typed INI files (`resources/eac/ini.py`): an `IniFile` subclass declares `IniSection`s and `IniSectionGroup`s
  (numbered sections: `[skin00]`.., by a name regex) of typed keys (`IniInt`, `IniFloat`, `IniString`, `IniArray` of
  numbered keys `torqueCurve_%d`); the block (a `TextFileBlock`) reads and writes the whole text itself (`source_text`, `usage: io`): a
  changed number keeps the old one's style, a new key goes after the definition's previous key, a missing key is
  None (an empty GUI input removes the line). Keys the definition lacks go to the section's `other_keys`, sections to
  `other_sections` (repeated sections after the first too). Which line the game reads follows NFSHP2.exe's CINI
  parser (`parse_ini`, 0x5b5180): no comment syntax (key lines starting with `'`, `//`, `#`, `;` are kept as text,
  out of `other_keys`: no lookup can find them), a repeated key spelling replaces the value, lookups ignore case and
  find the first section / key. All 296 car `.ini` files write back byte-exact.
- `resources/eac/nfs6_car_specs.py`: `Nfs6CarIni` (`car.ini`; `Nfs6CarHpIni`, `Nfs6CarCopIni`, `Nfs6CarRacerIni`
  subclass it), `Nfs6VehicleIni`, `Nfs6CarsIni`, `Nfs6BoundsIni`, `Nfs6GeomDataIni`, `Nfs6DamageIni`, `Nfs6LodIni`,
  `Nfs6CamerasIni`, `Nfs6RearViewIni`, `Nfs6ReflectionIni` (picked by name in a `Cars` folder,
  `nfs6_car_ini_class`), every key described from NFSHP2.exe (nfs-web `decomp/nfs6/NFSHP2.exe.gzf`: `CarIni_*`,
  `HCVehicle_*`, `Ini_*`, `Cameras_*`...: reader, default, where it goes, users; keys the game never reads say so).
  Each section block gets a class of its own (`Nfs6CarIniBasic`..., `NFS6_CAR_SPEC_SECTIONS`) so the docs list its
  keys. `Nfs6EngineAudioTable` ("CRDl", the items of `cartable.viv`, also a `BigfBlock` item block): engine sound
  slots, self-relative table offsets, 512-byte volume / pitch tables.
- Conversion: `IniFileSerializer` writes `<file>.json` (the values, sections as objects, groups as lists; no layout)
  and imports it back over the loaded file (layout kept) or as a new file; `Nfs6EngineAudioTable` goes through
  `CompleteJsonSerializer` (every field, imported back byte-exact).
- GUI: `Nfs6CarIniBlockUiComponent` (`frontend/.../editor/eac/nfs6-car-ini.block-ui/`; the exe's formulas in
  `nfs6-car-specs.ts`: torque curve fill and lookup, gearing, drive force, shift speeds, aero, steering limit),
  `IniFileBlockUiComponent` (`editor/common/ini-file.block-ui/`, every `IniFile`: sections, keys with units, defaults
  and descriptions, groups and other keys), `Nfs6EngineAudioBlockUiComponent` (the CRDl tables on charts).

## NFS Hot Pursuit 2 PlayStation 2 (`games/nfs6_ps2`, SLUS-20362, doc `resources/NFS6_PS2.md`)

- The disc keeps its files in `NFSHP2/ZZDATA.BIN`, listed by `NFSHP2/ZDIR.BIN` (12-byte entries: `bin_hash` of the path
  as the executable writes it, e.g. `TRACKS\TRACKB11.LZC`, 2048-byte sector, size). `games/nfs6_ps2/ZZDATA/` has them
  unpacked under the paths found in the executable's strings and the car types table (136 entries without a known path:
  `UNKNOWN/<hash>.BIN`).
  The converter does not read `ZZDATA.BIN` itself. Track = location * 10 + variant (locations 1, 2, 3, 4, 6).
- `*.LZC` = `COMP` (`resources/eac/compressions/comp.py`, `Nfs6Ps2CompressedBlock`): byte-exact port of the game's
  `lzcompress.cpp` (SLUS_203.62 0x1b3dd0 / 0x1b41c8); all 81 `COMP` files of the disc compress back to the same bytes.
- Files are Black Box chunk bundles with NFSU's chunk ids but other layouts (`resources/blackbox/{geometries,bitmaps,maps}/
  nfs6_ps2.py`): the loader picks `Nfs6Ps2ChunkBundle` for a bundle with a mesh pack 0x80034000 or a texture pack
  0xB0300001 (`is_nfs6_ps2_bundle`; NFSU's are 0x80134000 / 0xB3300000), `Nfs6Ps2TrackBundle` with sceneries too. Every
  track and global bundle writes back byte-exact. The bundle blocks subclass `Nfs6Ps2ChunkBundle`: `Nfs6Ps2CompressedBlock`
  takes the loader's class itself (`AutoDetectBlock(exact_class=True)`), so a plain `.LZC` bundle (GLOBALB, INGAMEB, FRONTB) is no track.
- Meshes (`nfs6_ps2_mesh`): VIF packets for the game's VU1 microprogram (layout in its docstring, strips:
  `nfs6_ps2_strip_skips`, the R register LFSR of the VU). Vertices are local: a scenery instance places them
  (`v @ rotation + position`, rotation 2.14 fixed point); the mesh header's matrix is the modelling one, not used.
- Textures (`nfs6_ps2_texture_to_image`, `library/utils/ps2.py`): 4 / 8-bit indexes, GS-swizzled when the level's
  `swizzled` flag is set (whole GS pages), 256-colour palettes in CSM1 order, alpha 0x80 = opaque (doubled).
- `Nfs6Ps2TrackBundleSerializer` (an `NfsuTrackBundleSerializer`): one chunk per scenery (game axes, Z up), the meshes'
  vertex colours as COLOR_0 (`vertex_colors`: RGB / 255, alpha / 128 as the cars'; the game draws texel x colour / 128,
  the textures are stored at half brightness: drawn without the colours a track looks twice too dark; nfs-web reads
  them), the road surface's parts apart (`road_part_prefixes`: meshes RD_ / RDDRT_ / TRN_DRV / LI_RD_, chunk meshes
  `scenery<section>_<n>_road_<texture>`; nfs-web snaps its routes onto them), textures of
  `TEX<track>TRACK.BIN`, `TEX<track>LOCATION.BIN`, `GLOBAL/INGAMEB`, `GLOBAL/DRIVTEX.BIN` (`nfs6_ps2_texture_pack_paths`).
  `textures.json` (`serialize_texture_settings`, the hook of `NfsuTrackBundleSerializer.serialize` after the export):
  the GS settings of every texture written to `textures/`, keyed by its file name without `.png` (`<name_hash:08x>`):
  `name`, `alpha_blend`, `alpha_fix`, `alpha_test`, `vertex_lit_env`, `repeat`, as car.json's (`Nfs6Ps2TextureInfo`).
  The sky dome `SKYDOME` (placed by its scenery instance, 0x11c5f8) is not in the chunks: `spherical.png`
  (`library/utils/nfs6_ps2_sky_to_spherical.py`). `track_route.json`: path 0 of the track paths chunk 0x80034147 (the
  race route, 2D) with heights from the world's floor triangles (`nfsu_ground_heights`), and the other paths as
  `roads` (`nfs6_ps2_roads`: branches, their open ends joined to the nearest of their `near_points` on another path);
  `Nfs6Ps2TrackBundleSerializer.track_paths`, written by NFSU's `_serialize_route`. GUI:
  `NFS6_PS2_TRACK_ADAPTER` (NFSU's `loadTrackRouteLayout`; a bundled-textures adapter with `hasSkybox` takes `spherical.png` from the
  chunk export, `loadBundledSky`).
- Cars: `CARS/<car>/GEOMETRY.LZC` (`Nfs6Ps2CarGeometry`, a bundle starting with chunk 0x34013:
  `is_nfs6_ps2_car_bundle`; 44 models, folder names from the car types table) holds the meshes only. The car types
  table is chunk 0x34600 of `GLOBAL/GLOBALB.LZC` (`Nfs6Ps2CarTypeInfos`, 0x560 bytes per car type, wheels at +0x120:
  X forward, Y left, Z up), the textures are in `CARS/TEXTURES.BIN` (`<car>_SKIN<n>`, lights...) and GLOBALB (windows,
  tyres, brakes, license plates). `Nfs6Ps2CarSerializer`: parts by mesh id (`bin_hash` of the game's part names,
  `nfs6_ps2_car_parts`; stored names are cut to 23 characters), tyres / brakes / blur discs drawn at each wheel (left
  ones turned around), texture slots of the game (`nfs6_ps2_car_texture_slots`: materials `skin`, `skin_b`, `window`,
  `headlight`, `brakelight`), `skins.json` (labels `nfs6_ps2_paint_label`; the game's paint name and lighting material
  of the car skins chunk 0x34601 of GLOBALB, `Nfs6Ps2CarSkins`) and `car.json` (wheels, light textures, GS settings of
  the textures, lighting of every object, lighting materials). Textures are written as stored (half brightness), with
  the vertex colours (OBJ `v` colours, GLB COLOR_0, / 0xFF) and the game normals (/ 127: OBJ `vn`, GLB `_GAME_NORMAL`).
  An object is one part, texture slot, lighting material and VU1 flag set (`__2`, `__3`.. for more on one texture).
- Car shading (VU1 microprogram, `.vutext`, `vu_flags` of the draw groups; `Nfs6Ps2MeshDrawGroup` has the bits): the
  vertex colours are kept for flag-less groups; 0x80 lights the vertex (0x333: ambient + 3 directional lights, diffuse
  and a specular by the float bit pattern power, times the vertex colours) with the material of the draw group
  (`material_index` in the mesh chunk 0x3401D, materials chunk 0x3401E of GLOBALB: `Nfs6Ps2LightingMaterials`, front end
  and race sets, `nfs6_ps2_lighting_vectors` = SLUS_203.62 0x116828; "CARSKIN" = the paint's); 0x100 draws an
  environment map pass (0x42b: sphere map of the reflection, alpha from the material by the reflection's angle, added,
  GS ALPHA 0x48; paints, texture `vertex_lit_env`: tinted by the lit colour, in a race added by the destination
  alpha the lighting wrote). GS: texture * colour >> 7 (TFX modulate), alpha test 0x30 but for blended textures and
  paints, ALPHA from the texture info (`alpha_blend`). Front end lights: 0x1157c0 (camera space, PS2 camera axes
  assumed x right, y down, z forward). GUI: `Nfs6Ps2CarBlockUiComponent` with `Nfs6Ps2CarMeshController`
  (`nfs-three-lib`: this shading in the shaders of the materials, one per object, from car.json; the scene's sky as
  the environment map; `sceneLighting`: the scene's sky as the ambient, its sun as light 0, a GUI radio; paint,
  lights, wheels). Textures are looked up by `bin_hash` of the full name (`nfs6_ps2_texture_by_name`): stored names
  are cut to 23 characters (`MURCIELAGO_BRAKELIGHT_O`). nfs-web reads these names and files: keep them stable.
- Music: `SOUND/JUKEBOXM.JBC` (`resources/blackbox/audios/nfs6_ps2.py`, `Nfs6Ps2Jukebox`, an `ArchiveBlock` of
  `Nfs6Ps2JukeboxTrack`s named by the track table): the 23 songs of the PC game's `audio/music`, stereo PS-ADPCM
  ("VAGp" + "VAGx" header), the channels in blocks of `interleave` (16) sectors, decoded by
  `library/utils/audio_ps_adpcm_codec.py` up to the end flag: 21 of them have the PC files' sample count and correlate
  at 0.999 with them; "Fever for the Flava (Rmx)" is another mix than the PC's instrumental. The 84-byte name fields
  hold leftovers after the name (`name_paddings`, kept for byte-exact writes). `Nfs6Ps2JukeboxSerializer` writes
  `<track name>.wav` + `.meta.json` per track (names stripped: two end with a space); nfs-web loads the race music
  from these files: keep the names stable.
- Physics data (field meanings from nfs-web's port of the physics, `src/nfs6/nfs6-physics/notes/*-formats.md`; exe
  addresses in the descriptions): the car types' wheels, tyres, mass and inertia, suspensions, drive train, engine,
  aerodynamics and controls (`Nfs6Ps2CarTypeInfo`, its sub-blocks `Nfs6Ps2Car*`); in the track bundles the ground and wall polygons of the physics, a quad tree (0x34130 nodes and
  0x34131 squares, 16-byte aligned; 0x34132 polygons, 0x34133 polygon indexes, not aligned: `Nfs6Ps2TopologyTree*`), the
  start grid and race boundary markers 0x34146, the routes 0x34121 (the AI racers' routes 1..49 with the 21 driving
  lines of the car tiers, the traffic's 50..69; back to back, 0x428 bytes + 0x70 per point: the lines' offsets and
  speeds) and signposts 0x34122 (kinds and direction bits as the AI racers and the traffic read them), the track's
  settings 0x34200 (a copy of its GLOBALB record); the collision volumes 0x80034020 (`Nfs6Ps2CollisionVolumes`: V-Clip polyhedra as memory images,
  five sub-chunks each, 16-byte aligned; a car's GEOMETRY has its hull `<model>_CV`, the tracks and INGAMEB the props').
  Records the game uses in place keep their run time fields (list pointers, slots) as read.
- Car types table (`Nfs6Ps2CarTypeInfo`, every byte named): readers found by a register taint scan of the whole
  disassembly (nfs-web `decomp/nfs6_ps2/port-work/car-specs/fieldscan.py`: from the table pointer 0x330868, Car+0xc,
  CarState, PhysicsCar+0x4c, CarRenderInfo+8); a field without a reader is `unused*`, described "not read". Besides the
  physics: dashboard model paths, manufacturer, paints (`num_skins`, `skins`, `default_skin`), `car_class` (performance
  class 0..4: front end, racing line, records), `open_top`, `driver_position`, the engine sound (`Nfs6Ps2CarEngineSound`,
  0x330: region, 12 samples lelo..cxhi, pitches in cents), the camera views (`Nfs6Ps2CarCamera`, 0x3c0: POVs bumper /
  in car / chase, split screen), the HUD gauges (`Nfs6Ps2CarGauges`, 0x4d0), random car weights by location,
  `usage_type` (0 racer, 1 police, 2 traffic), the car selector's statuses until unlocked (eCarStatus), `language_info`
  (run time pointer). The PC game's `Cars/<car>/car.ini` is another physics model: its keys are named in the
  descriptions where a value matches (SpeedGovernor m/s = speed limiter mph / 2.237, NumberOfGears = num_gears + 2).
  Paints (`Nfs6Ps2CarSkin`): `color_bit` is the colour group of the cops' speech and of unique grid colours.
- Car spec JSON: `Nfs6Ps2ChunkBundleSerializer` (`serializers/nfs6_ps2_car_specs.py`, the serializer of a plain bundle)
  writes `car_types.json` (`{"car_types": [...]}`, every field of the 64 car types, bytes as `{"$bytes": [...]}`) and
  `car_skins.json` (`{"skins": [...]}`) into GLOBALB's output folder, nothing for a bundle without these chunks; its
  import (`apply_json`, the GUI's reversible import) puts their values back, unchanged files write byte-exact.
  `Nfs6Ps2CarSerializer` adds `car_types.json` next to `car.json`: the car types of the model (CORVETTE, CORVETTEHP,
  CORVETTECOP), the same entries.
- GUI: `Nfs6Ps2CarTypesBlockUiComponent` (`frontend/.../editor/blackbox/nfs6-ps2-car-types.block-ui/`, on
  `CarSpecEditorBase`, registered for `Nfs6Ps2CarTypeInfos`, the chunk in GLOBALB's chunk list): car type list, key
  figures and tabs per subsystem (engine, gearbox with the automatic's shift points, chassis and tyres with a top view of
  the wheels, aero, steering lock by speed, engine sound, camera views, HUD gauges, front end, all fields). The
  executable's formulas are `nfs6-ps2-car-specs.ts` (CalculateShiftPoints, the speed limiter, the steering tables, the
  grid order...): keep them and the field descriptions in sync.
- GLOBALB's AI and race data (field meanings from nfs-web's port of the AI and traffic, `src/nfs6/nfs6-physics`,
  `decomp/nfs6_ps2/port-work/ai-traffic/`): the track settings 0x34201 (`Nfs6Ps2TrackInfos`, record track - 1),
  the driver characters 0x34300 and their body types 0x34301, the AI's difficulty settings 0x34b00
  (`Nfs6Ps2DifficultyInfo`: catch-up boosts, the skill levels, the AI racers' skill chances).
- Ghidra: nfs-web `decomp/nfs6_ps2/SLUS_203.62.gzf` (R5900 language of the extension `ghidra-emotionengine-reloaded`),
  VU1 microcode: nfs-web `decomp/vu1dis.py`. Not read yet: the engine sound banks, speech, NIS (NisInfo 0x37010), the
  language files `LANGUAGES/FE_<language>.BIN` (one chunk 0x39000: string hash and id tables, LanguageManager::Loader
  0x21e3d0), the 136 unnamed files.

## NFS5 data files (`resources/eac/car_specs.py`, `resources/eac/nfs5_career.py`, `resources/eac/maps/nfs5.py`, `resources/eac/geometries/nfs5.py`)

- Field meanings from Porsche.exe (nfs-web `decomp/nfs5/Porsche.exe.gzf`, addresses in the descriptions; the research
  notes and probe scripts in nfs-web `decomp/nfs5/port-work/car-specs/`): `.sim` `Nfs5CarPhysics` (328 bytes, picked
  by size under `/Simulation/CarData/`; torque in lb·ft), `.ais` `Nfs5CarAi` (304 bytes: corner look-ahead in 6 m
  track slices and target speeds, read only by the AI target speed 0x40b650), `nfs5.prt` `Nfs5CarParts` (360-byte
  records; `sort_key` is the price), `nfs5.car` `Nfs5Cars` (0x670-byte records starting with the car id, no header;
  colours stored A, R, G, B, read as big-endian 0xAARRGGBB; texts are Latin-1: `UTF8Block(length, encoding='latin-1')`), and in
  `nfs5_career.py` `nfs5.fac` `Nfs5FactoryMissions` (0xf0), `nfs5.trn` `Nfs5Tournaments` (0xd40), `nfs5.per`
  `Nfs5Personalities` (0x2c), picked by name and record size; `<track>.jnc` `Nfs5Junctions`, `<track>.edg`
  `Nfs5WallEdges`; in `resources/eac/nfs5_ai.py` the AI files of `GameData/Simulation/AI/` (`prsonal.bin`
  `Nfs5AiPersonalityTraits`, `SCRIPTS.BIN` `Nfs5AiScripts`, `GLUE.BIN` / `hhglue.bin` `Nfs5AiGlue`, `TRAFCFG.DAT`
  `Nfs5TrafficConfig`, picked by name and size; names from the CSV / DES sources next to them) and the racing lines
  `GameData/Track/racer/work/<track><0|1>.lsp` (`Nfs5AiRacingLine`), from nfs-web's port of the AI and traffic
  (`decomp/nfs5/port-work/ai-traffic/`). Every byte is a named field (`padding_*` / `unused_*`: read by no code); the few values with no
  reader whose meaning is unknown stay `is_unknown` (`unk_*`). `nfs5.trk`, `nfs5-1.hud` / `nfs5-2.hud`,
  `tuning.bin`, `SPREAD.BIN` and the track scenes `GameData/Track/<track>*.scn` (text) are not parsed (what they are: the NFS5 doc). All write back byte-exact.
- Conversion: the car data blocks use `CompleteJsonSerializer` (`serializers/complete_json.py`): `<file>.json` with
  every field (unknown ones too), reversible: the JSON imports back and writes the file byte-exact
  (`test/resources/eac/test_nfs5_car_data.py`, samples `test/samples/nfs5/`). nfs-web reads the raw files, not the
  JSON; keep the existing keys stable (`sort_key`, the geometry entries' `a` / `b`).
- GUI (`frontend/.../editor/eac/`): `nfs5-car-physics.block-ui` (`.sim`: dyno, gearing with the automatic gearbox,
  drive against the air drag and an idealized speed run, brakes, downforce, steering lock; formulas in
  `nfs5-car-physics.ts`), `nfs5-car-ai.block-ui` (`.ais`), and the record database editors on the shared
  `common/record-list` (a filterable list beside one record): `nfs5-cars.block-ui` (`nfs5.car`: market with the value
  by year, dealer price and car value, parts by name, paints as colours, dashboard), `nfs5-car-parts.block-ui`
  (`nfs5.prt`: effects of `Cars_ProcessSpecs` 0x49cb50 in `nfs5-parts.ts`, prices with the inflation table, geometry
  switches, the cars listing the part), `nfs5-career.block-ui` (`nfs5.fac`, `nfs5.trn`). They read `nfs5.car` /
  `nfs5.prt` next to the opened file (`nfs5-files.ts`: `find_files` + `retrieve_value`) for names, and link to the
  other files (`.sim`, `.ais`, a car, a part) by opening them (`nfs5PendingSelection` picks the record shown; off
  with unsaved changes). Their derived values follow the field descriptions: keep the two in sync.
- CRP cars (`CrpGeometrySerializer`, `serializers/misc/nfs5_car_model.py`; Porsche.exe R3DCar / R3DCarLOD, nfs-web
  `decomp/nfs5/port-work/car-render/`): mesh names `<article>_a<article index>_LOD<lod>_ai<frame>[_<texture>]
  [_damaged]` (the index: article names repeat). `nfs5Car` in the `.meta` and the OBJ's `_extra.json`
  (`nfs5_car_model_info`): per article the base part's car data (geometry slot and value, draw order, wheel, pivot,
  frames, animation, draw flags, glare light, in-car flags), its levels, `rt` transformations by level (16 floats,
  CRP axes, row vectors) and light glares (effect type 5); the `.tpg` styles (slots, texture slots + 60), header keys
  (driver camera, door axis, hood / trunk / headlight / moving spoiler extents), `[damagezones]`, pages (size,
  format); `packages.ini` paint bands. GLB: the meshes of the first frame without damage carry the morph targets
  `damaged` (the damaged `vt` offsets) and `frame<n>`, and the byte attribute `_NFS5_DAMAGE_ZONE` (the `zd` zone,
  255 none); the OBJ keeps the frame and `_damaged` meshes and has `nfs5DamageZones` (zone per face corner). Every
  car mesh has the game's normals (the `mn` part of the level's first frame, turned by `rt`: OBJ `vn`, GLB
  `_GAME_NORMAL`) and the byte attribute `_NFS5_MATERIAL` (the `tm` index; the corners of two materials are vertices
  of their own, told apart in the GLB by its triangles; OBJ `nfs5Materials` per face corner); `nfs5Car.materials`
  (format 2) holds each material's render method (`desc`, the `htMR` part: `nfs5_render_method`) and its reflection
  layers (`nfs5_car_material`: the specular texture and sky map layers' parameter and pass caps masks). The export
  copies `carcmn.fsh`'s specular textures next to it (`textures/specular/`, `_extra.json` `nfs5SpecularTextures`) for
  the preview's game reflections. The
  texture pages are the race's (`nfs5_race_slots`: style 1, driver 0, roof up, day, no race number; `frontend=0`,
  `testdrive`, `night`, file order with a later image on top, `mirror` copies, the `global=` files of CarModel/);
  their alpha stays the paint band code (`nfs5_paint_band`), `alpha_mode opaque` but on wheels and windows.
  `Nfs5CarMeshController` (nfs-three-lib) draws a car by the race's rules: articles by slot, level and view, pivots,
  animations, dents by zone, lights (glare quads), the paint tinted in the fragment shader, the specular pass
  (`reflectionTextures`: carcmn.fsh SPC1..3 sphere mapped by the view-space game normal; none: the scene's sky
  dimmed to the game's, `nfs5SkySpecularAlpha`; `carChrome`; the rules in `nfs5-car-parts.ts`). nfs-web reads the names,
  `nfs5Car`, the targets and the attribute: keep them stable, bump `NFS5_CAR_MODEL_FORMAT_VERSION` when they change.
  The race composes a page once per model from the style, the night flag and the parts' slots: a viewer switching
  them keeps the default style's pages.
- In the CRP, the track parts `DmiS` / `TmiS` (road spline slices and sections; a slice's lanes, lane bits and widths
  as the AI reads them), `esaB` (`CrpBasePart`: flags, bounds, object tag, levels of detail) and `fd` (colours of the
  triangle corners, by the `fd` rows of the `pr` parts, `idx` = the rows' `level_index`) are parsed. The track export
  gives the corners these colours (RGBA / 255; corners of other colours are vertices of their own), its whole-track
  mesh names are the cars' `<article>_a<article index>_LOD<lod>_ai0[_<texture>]` (article names repeat: `OBJECT01`).
- CRP car parts: `zd` (`CrpDamageZonesPart`: the damage zone of each vertex of the `vt` part of the same index) and
  the base part's car bytes (`CrpBasePartData` `tag` = slot, value, order, id; `car_*` fields, `light`).
- CRP layout (`CrpGeometry`): 16-byte chunks (header, articles, common parts, parts; parts picked by identifier,
  `MagicDispatchBlock`), then the part data at each part's `offset` / `len`: 16-byte aligned, in no fixed order, some at
  4 KB boundaries, zeros between, the file padded to 4 KB. `write` lays the data out again in the order of the offsets
  read (data read at a 4 KB boundary starts at one again; a part writes `len` bytes, the materials and effects read
  past a shorter one): all 63 game CRPs and `test/samples/356b.crp` write back byte-exact. The array parts share their
  fields through `crp_array_part_fields`.
- CRP `pr` parts (`TrianglePartData`): the info row blocks are picked by `row_type` (`vt`, `nm`, `uv`, `fd`, `n$`),
  not by position; one index table per index row (`index_table`, `uv_index_table`), and a row's `index_stream` picks
  the table its indices come from, 0xffff = consecutive (`crp_stream_indices` in `serializers/geometries.py`, as
  Porsche.exe 0x5a0bc0; 1233 parts have no index rows). `crp_primitive_triangles` turns the primitives into
  triangles: lists as they are, strips with every second triangle reversed (Direct3D order, agrees with the shared
  edges of the neighbouring lists), quads 0 1 2 + 0 2 3 (as the collision splits them); triangles repeating a vertex
  are dropped. A track's animated articles have a `vt` part per frame (`ai<n>`): its export keeps `ai0` only.
- Road network (`serializers/misc/nfs5_road_network.py`, port of Porsche.exe 0x480140..0x481910): `DmiS` slices cut
  into sections by the `TmiS` counts, split where another section ends within 16 m, section ends within 16 m joined
  into junctions (as many as the `.jnc` records on every track); the race route is the longest walk from junction 0
  (the game's race length / progress), a circuit when it comes back to junction 0 (Monaco, skidpad). The track
  viewer's chunked export (`_serialize_track_chunks`) writes it to `track_layout.json`: `route` (the route's slices,
  heading of `forward`: the minimap spline and "Spline item"), `closed`, `roads` (every other section between its
  junction centres, as the game's HUD map 0x432230 links them); the chunks (`chunks`, RD road pieces of one article
  section, an open chain) stay the terrain streaming. Next to each chunk's files, `terrain_chunk_<i>.articles.json`
  (`format_version` 1, `meshes`: mesh name -> `article` index and `name`) names the CRP article of every mesh: nfs-web
  tells a track's closures (`GUARDRAIL1B03`, `SAWHORSE_RIGID14`, `R_ARROW38`...) from the rest by it. Keep it in step
  with the mesh names.

## TNFS PlayStation (`games/tnfs_psx`, SLUS-00204, doc `resources/TNFS_PSX.md`)

- `.PSH` = `ShppBlock` (`resources/eac/archives/shpp_block.py`): SHPI header and directory with magic `SHPP` (dir id
  `GIMX`), items `PsxImage` (`resources/eac/psx_bitmaps.py`: id 0x40 / 0x41 / 0x42 = 4 / 8 / 16-bit, rows padded to
  16-bit words, 4-bit low nibble first, `next_offset` to the attached CLUT `PsxClut` 0x23, 4-byte aligned). Bit 0x4000
  of `vram_x` = stored rotated (PSX loader FUN_80044330): `PsxImageSerializer` turns it back (PIL `ROTATE_270`); bit
  0x8000 without 0x4000 = stored transposed (only the Japanese loader 0x80043b54 knows it, only its `ZDS54B.PSH` uses
  it): transposed back (PIL `TRANSPOSE`), so PNGs are as shown (`psx_image_shown_size` for UVs). Color 0x0000 is
  transparent, all others opaque (STP not applied). Also an item of `WwwwBlock` (`Z<track>_PSH.FAM`) and `BigfBlock` /
  `C0fbBlock` (car archives). PNG / folder import is not supported (`reversible` False).
  GUI: `PsxImageBlockUiComponent` (`frontend/.../editor/eac/psx-image.block-ui/`: the image as shown, its color
  model, CLUT size, rotation / transposition and VRAM position in the viewer toolbar; `resource_id` read-only, no
  conversion) and
  `PsxClutBlockUiComponent` (swatches, a click changes a color keeping its STP bit; black is written 0x8000).
  `frontend/src/app/utils/psx-color.ts` converts like `psx_color_to_rgba`: keep the two the same.
- Most PSX files end with a 12-byte `CRCF` footer (`PsxCrcFooter`, `resources/eac/psx.py`): CRC-16 (reflected 0x8005,
  init 0xFBEA) of the bytes before it, recomputed on save: a block of such a file ends with `crc_footer =
  crc_footer_field()` and mixes in `PsxCrcFooterMixin` (the footer written after the other fields, with their CRC).
  `ShppBlock` and `OrixGeometry` (`PsxItemCrcFooterMixin`) read it after themselves in a file of their own and in a
  BIGF / C0FB item, not in a FAM (`in_wwww_archive`): there it stays in the last entry's `post_offset_payload`.
  `with_crc_footer` appends one to packed bytes (`EacCompressedBlock`).
- `Z<car>.VSM` (every car) / `Z<car>.WSM` (the 8 racers and `TRAFFC`: the car in another color, loaded for racers in
  odd car slots, `tnfs_carobj` 0x80039604; `TRAFFC`'s is identical) = `BigfBlock` of `<car>.pbs`, `<car>.pdn` (QFS3-compressed PC PBS / PDN layouts; traffic and cop cars
  have a 16-byte `HI\r\n` placeholder `.pbs`), `<car>.por` / `<car>l.por` (high / low-poly model, `OrixGeometry`),
  `<car>.psh` / `<car>l.psh` (`ShppBlock`, their textures). Every item ends with its own footer, counted in the
  BIGF item length: `EacCompressedBlock` takes a trailing footer off before decompressing (QFS3 reads up to the end)
  and writes it back with a new CRC after recompressing (`CompressedData.crc_footer`). All 31 files write back
  byte-exact.
- `OrixGeometry` (`resources/eac/geometries/tnfs.py`, magic `ORIX`, version 800): the PSX ORIP. Header 120 bytes
  (ORIP's + count and offset of `polygon_textures`), 16-byte polygons (`draw_type` = GPU primitive, always 12 = textured
  quad in the US files), 24-byte materials (`textures` bit field; `color` at +0x10, 0 in the US files), then morphs, partitions, fx points, labels,
  vertices and vmap as in ORIP (their blocks are shared). Cars (buffer name `.VSM` / `.WSM` / `.POR`) have 32:7
  vertices, props (`Z<track>_POR.FAM`, a `WwwwBlock` item) 32:4. Ends with its own CRC footer in a BIGF item, not in
  a FAM. Most polygons have an image of their own (`J000`..): a material with `per_polygon_textures` owns a run of
  `polygon_textures` (polygon index, PSH image name), other materials give `file_name` to their polygons, `frntires`
  / `rertires` without one get the image of material `tire4` (`tyr4`) at run time (`orix_polygon_textures`, as
  `orisetdefaulmaterialtextures` 0x80081e28 and the car setup 0x8004ea54). UVs are texels of the image as shown (a rotated image has width / height exchanged); without `use_uv`
  the image covers the quad. All 62 car models and 39 props write back byte-exact.
- `OrixGeometrySerializer` (subclass of `OripGeometrySerializer`: same mesh names `lbl__<label>__<image>`, partitions
  in the extras, fx dummies, steering morphs, no normals) takes the PSH of the model's name in the car archive
  (`<car>.psh`, any case, `_archive_sibling_id`; else the item after the model), or the item of the same index of
  `Z<track>_PSH.FAM` for a prop, writes its PNGs to `assets/` and every texture as
  `alpha_mode cutout`. No import (`reversible` False).
- `car_colors.json` of a car PSH (`ShppArchiveSerializer` for a PSH inside a `.VSM` / `.WSM`,
  `serializers/misc/tnfs_psx_car_colors.py`), keys of the PC one: the PSX game (texture upload 0x8004e72c) takes the
  CLUT entries (first 16 of each image) of pure green (5-bit r < 2, g > 29, b < 2) of a racer's high-poly textures as
  brake lights and writes 0x0008 / 0x001F to them (`tail_lights`); the cop's pure red and pure blue entries exchange
  red and blue every 16 clock units in a chase (`light_bar`, two colours; other cars keep the texture colours).
  Written only for a model with one such colour (every game file).
- GUI: `OripGeometryBlockUiComponent` renders `OrixGeometry` too (`LAZY_DATA_BLOCK_COMPONENTS_MAP`), with
  `TnfsCarMeshController` for a model of a `.VSM` / `.WSM` (`blackLightBar` off; brake lights and siren controls only
  when `car_colors.json` has them). It sets every texture of an ORIP / ORIX preview to nearest filtering
  (`setupNfs1Texture`): the colour replacement matches exact texel colours.
- `Z<track><A|B|C>.INF` (morning / midday / evening) = `TnfsPsxHorizonInfo`: the text + footer;
  `parse_psx_horizon_settings` gives `PsxHorizonSettings` (PC INFO layout without ring type and time of day values,
  plus dithering flag, ratio of the blend and a last value = mirror flag; ring y offset / height halved by the game).
  Exported as `<name>.INF.json`.
- `ShppArchiveSerializer.serialize_sky` writes `Z<track><time>.PSH/spherical.png` (same format as the PC FAM one) from
  `hrz0`..`hrz7` and the INF of the same name (`ZG*` German files: the `Z*` one), with
  `library/utils/tnfs_psx_horizon_to_spherical.py`, which follows the PSX drawing code (docstring: ring of 16 sectors,
  mirror, 160 px focal length, colour top / gradient above, faded `hrz0` texel below). Converter choice, not the game
  (it draws nothing there): the fade goes to the average color of the ring's bottom line (texel row H - 2 of the 8
  sectors, `bottom_line_average`) instead of black, and everything further down is that average.
- Sound banks `Z<bank>.VH` + `Z<bank>.VB` (`resources/eac/psx_audios.py`): EA's PSX sound library format, not Sony's
  VAB. `.VH` = `TnfsPsxPatchBank` ("BXSP", the game's "PatchBank": sample id -> patch table, 24-byte `TnfsPsxPatch`es:
  `.VB` offsets of the left / right "VAGp", SPU pitch (0x1000 = 44100 Hz), random pitch in cents, channels, volume,
  pan, bend range, reverb), reversible JSON (`CompleteJsonSerializer`). `.VB` = `TnfsPsxVagBank` ("Bgav") of
  `TnfsPsxVagSample`s ("VAGp" header + SPU ADPCM, also a file of its own: `ZSFXLEVL.VAG`): a sample runs up to the next
  "VAGp" header (`leftovers` after its data, never uploaded; `wave_data` cut there when `data_size` runs past it:
  ZCOLLISN `CarHorn`). All 120 bank files of both discs and `ZSFXLEVL.VAG` write back byte-exact. Verified in
  SLUS_002.04 (the same library in SLPS_010.24): a voice plays at patch pitch x 2^(((v - 64) x bend x 100 / 64 + random
  cents) / 1200), v the game's pitch value 0..127 (the engine loops: rpm x 127 / (redline + 2000)), the PC banks' rule;
  the SPU tops out at pitch 0x4000 (176.4 kHz).
- `TnfsPsxVagBankSerializer` (folder `Z<bank>.VB/`, needs the `.VH` next to it, any case; without it each sample at its
  header's rate): a WAV per sample id at pitch x 44100 / 4096 Hz, the samples untouched (nfs-web bends them by
  `bend_range_semitones` as the PC banks), two-channel patches as stereo WAVs; loops from the ADPCM flags
  (`decode_spu_sample`: up to and including the first loop end frame; the loop decoded with the filter history of its
  own end, as the SPU replays it: a plain decode clicks at every loop). Meta: the PC banks' keys (`random_range` = the
  random pitch in cents, no `priority`) plus `random_volume_range`, `random_pan_range`, `reverb`, `pitch`,
  `max_playback_rate` (the SPU limit over the WAV's rate) and `name`. Names (`serializers/misc/tnfs_psx_car_sounds.py`,
  verified in both executables, details in its docstring): car banks `Z<car>` (ids 1, 2, 3, 0x20) and split screen
  banks `ZS<car>` (1, 2, 3) `engine_on`, `engine_off`, `honk`, `gear`; on the Japanese disc (its executable
  `SLPS_010.24` next to the bank, else a Japanese car's name) `engine_low`, `engine_mid`, `engine_high`, `gear`: its
  engine crossfades three rpm layers (no throttle crossfade) and its player car has no horn, the layers' meta carries
  `volume_by_pitch_value` (the executable's per-car volume tables, 128 values); other banks `0x<id>` (`hex`, the PC
  banks' names). nfs-web reads these file names and keys: keep them stable.

### Over Drivin' Skyline Memorial (Japanese PSX disc, `games/tnfs_skyline_memorial`, SLPS-01024)

- The Japanese PSX TNFS (Aug 1997, executable `SLPS_010.24`, no Ghidra project in the repos, addresses from a scratch
  import with the PSX loader; its archive reader is the US one,
  SLUS_002.04 0x800aee94 / 0x800aef04 / 0x800aef68), preset `nfs-web-assets-tnfs-skyline-memorial`, documented in
  `resources/TNFS_PSX.md`. 416 of its 578 files are the US disc's. Its cars replace the US ones: KPGC (KPGC110), BCNR
  (R33, Skyline GT-R BCNR33), KHGC (KHGC211), EHR (HR31), KBNR (R32, Skyline GT-R BNR32), KDR (KDR30), PGC (PGC10),
  S54B (S54B) and TRAFFC (R390: the Nissan R390, a model of its own, in the Warrior's slot), as `ZSTATS.ENG` names them.
- Their `Z<car>.VSM` / `Z<car>.WSM` and `SPEECH.VIV` are `C0fbBlock` archives (`resources/eac/archives/__init__.py`, a
  `BigfBlock` subclass; the loader checks the magic `C0 FB` before the compressed blocks' `xx FB`): u16 BE magic, u16
  BE header length (= first item offset - 4), u16 BE count, per item u24 BE offset, u24 BE length, NUL-terminated
  name; items 4-aligned with zero padding (none after the last). NFS5's `GameData/Track/Data/tr<nn>a.viv` are C0FB too.
  The items are in no particular order (`KHGCL.POR`, `KHGC.PBS`...) and mostly upper case (`KBNR.PBS`, `bcnr.psh`):
  the game finds them by name, ignoring case, and so does `OrixGeometrySerializer` the PSH of a model. Every item ends
  with its own CRC footer.
- `<car>.GRO` (`TnfsPsxGouraudColors`, `resources/eac/psx.py`, exported as JSON): 14-byte records (u16 polygon index of
  the high-poly model, 4 RGB corner colours in the polygon's vertex order) up to a record of index 0xFFFF. The rule
  (`orix_gouraud_polygons`, verified in SLPS_010.24): `oriload` FUN_8007f358 gives every polygon with `mapping` bit
  0x40 or draw type 10 draw type 8 (a triangle: POLY_G3, untextured), 15 (below 12: POLY_G4, untextured) or 16
  (POLY_GT4); FUN_8007fe30 -> FUN_80084944 fill their packets with the first GRO record of the polygon, else the
  material's `color` (+0x10, 0x00RRGGBB: the KHGC211's plate black, the BCNR33's polygon 83 blue, the PGC10's bumpers
  brighter); a record of another polygon is unused; textured: texel x colour / 128 clamped, untextured: the colour.
  None is semi-transparent (polygon type bits 0x78 never 0x10 / 0x18). Only the high-poly models have such polygons.
- Export (`OrixGeometrySerializer`, a model with a GRO next to it): the GLB vertex attribute `_PSX_GOURAUD`
  (`SubMesh.vertex_byte_attributes`, `add_glb_vertex_attributes`: unsigned byte normalized VEC4, three.js
  `_psx_gouraud` = value / 255), per corner (r, g, b, 255) on the Gouraud polygons and (0x80, 0x80, 0x80, 0) on the
  others of a mesh with one; meshes without any have none. A vertex is one polygon corner (no vmap slot is shared;
  `_vertex_values` keys the vertices by their values too). The OBJ cannot hold it: `geometry_extra.json` has
  `psx_gouraud` (mesh name -> hex, 4 bytes per corner of the triangles three.js OBJLoader makes, in their order) for
  the GUI's preview (`addPsxGouraudColors` in `orip-geometry.block-ui.component.ts`). The untextured polygons (the
  windows) keep a `flat_<rrggbb>` material of the mean of their corner colours, for viewers without the colours.
  Models without a GRO export as before. `TnfsSkylineMemorialCarMeshController` (`nfs-three-lib`, created by
  `createTnfsCarMeshController` for a model with `_psx_gouraud` on any mesh, the GUI's and nfs-web's factory) draws
  them in the fragment shader at `#include <color_fragment>`, after the tail light recolour: textured
  sRGB(texel) x colour x 255 / 128, clamped, untextured the colour, alpha 0 the material's own; materials shared with
  meshes without the attribute are copied first.
- Export choices for nfs-web: the tyre images `Tir1`..`Tir4` are exported as `tyr1`..`tyr4`, the names
  `TnfsCarMeshController` loads (`tnfs_tyre_texture_file_name`: PSH PNGs, GLB images, mesh names; the Saturn export
  too); a wheel label on a polygon which is no tyre moves to the nearest tyre polygon of its axle
  (`orix_wheel_labels_on_tyres`: the KDR30's `lt_rear` labels its inner `circ` quad); a PSX image without pixels (the
  BNR32's `J018`, 0 x 0, CLUT all 0x0000) is a transparent 1 x 1 PNG. Not parsed, as on the US disc: `.LGS` /
  `.LGT`, the executable.
- Sound banks (see above): its own car banks `Z<car>` / `ZS<car>` (three engine rpm layers, a gear shift, no horn),
  `ZCOLLISN` (no cop siren: patch 23 is empty, ids 0x62 / 0x64 gone); its opponent banks `ZO<car>` are the US disc's
  byte for byte under the Japanese names (`ZOBCNR` = `ZODIABLO`, `ZOKPGC` = `ZOSUPRA`...), `ZCOLLIS0` (named by no
  executable) and `ZOWAR` too.

## Over Drivin' GT-R (Sega Saturn TNFS, `games/tnfs_saturn_gtr`, doc `resources/TNFS_SATURN_GTR.md`)

- The Japanese Saturn TNFS port with 8 Nissans; files keep the PC cars' names (SUPRA = PGC10, DIABLO = BCNR33, PORSCHE =
  240ZG, VETTE = KPGC110, TESTA = 300ZX, VIPER = BNR32, NSX = 180SX, RX7 = Silvia). Big-endian (SH-2) everywhere. Blocks:
  `resources/eac/tnfs_saturn.py` (bundles, executable, picture lists, menu art, 8-bit pictures), `TnfsSaturnOrix*` in
  `geometries/tnfs.py`, the Sega sound driver tone bank in `resources/common/audios/saturn_tone_bank.py`, `PcxImage` in
  `resources/common/bitmaps`.
  The loader picks them in `_tnfs_saturn_block_class` (by name and content; ORIX by version 800 stored big-endian).
  Big-endian copies of PC layouts are made with `derive_fields` / `big_endian_copy` (`resources/eac/fields/byte_order.py`). The car
  formats are not traced in the Saturn executable: descriptions say what the files show ("checked") and keep the PC /
  PSX meanings. The menu art, the pictures and the in-car view are traced in it (nfs-web's Ghidra project
  `decomp/tnfs_saturn_gtr`, addresses in the descriptions).
- `CARS/<car>.ALL` / `CAR2/<car>.ALL` (`TnfsSaturnCarBundle`, second paint in CAR2): PBS (`TnfsSaturnCarPhysics`, PC
  layout big-endian), two texture banks (high / low-poly: 12-byte entries made of VDP1 command fields, 4-bit pixels high
  nibble first, 16 RGB555 colours per texture; draw mode bit 0x40 (SPD) clear = colour index 0 transparent), then in
  CARS the cockpit (`u32 size` (counting itself) + `TnfsSaturnRleImage`, twice: dashboard 352x240, steering wheel
  176x176; PCX-style RLE, each row encoded on its own, zero padding to 4 bytes). `TnfsSaturnCarBundleSerializer` writes
  `physics.PBS.json`, `textures/` and `low_poly_textures/` (PNGs named as the GLB images, `Tir1`/`Tyr1`.. exported
  `tyr1`.., `car_colors.json`), `dashboard.png`, `steering_wheel.png` (nfs-web reads them: keep them byte-identical).
  How the game draws the cockpit (320x224 race screen; dashboard = VDP2 NBG0 scrolled by the sway, wheel = RBG0
  rotation parameter B, mirror = a VDP1 clipping window) is in the `TnfsSaturnCockpit` descriptions.
- `MODELS/<car>/high.orix` / `low.orix` (sliced from the executable, pointer table 0x84f14): `TnfsSaturnOrixGeometry`, the
  PSX ORIX big-endian without CRC footer; the polygon's first 8 bytes are reversed (draw type word first) and the
  material colour slot holds an RGB value. `TnfsSaturnOrixGeometrySerializer` exports them as the PC / PSX models
  (nfs-web's `TnfsCarMeshController` works unchanged): textures from the car's `CARS/<car>.ALL` bank (high: first,
  low: second), `frntires` / `rertires` get `tyr4`, wheel labels renamed by their polygon's position
  (`tnfs_wheel_labels_by_position`: the PGC10 labels its left front wheel `rt_frnt`). `car_colors.json`
  (`serializers/misc/tnfs_saturn_car_colors.py`, high-poly bank only): colour 0 of the bank's texture 0 is the brake
  light, whatever its colour (green in 5 cars, red in the 300ZX, Silvia, 240ZG; the 300ZX's is J015, not its `bkll`
  texture), off / on 0x8006 / 0x803F: the Saturn code's (0x06041720 at load, the car draw 0x060333bc per frame).
- `0` (`TnfsSaturnGtrExecutable`): the in-car view's 9 cockpit records by car model id (`TnfsSaturnCockpitRecord`,
  0x715b0: needle colour, lengths, centres, angle scale / offset, the steering wheel's place and pivot) and the 8
  speedometer tops (0x71864), model pointers, 9 car AI records (`TnfsSaturnCarAiAndCrashBody`: PDN big-endian, top
  speeds in whole mph 16.16, `gear_count` 16.16) and their pointer table (entry 13 + model id, 21 = Warrior); the bytes
  between them stay raw (`code`, `code_after_*`, `rest`). Exported as PC PDN JSON per car slot (`pc_data`: PC raw top
  speed = mph x 29124); the Warrior's equals PC TRAFFC.PDN.json. The cockpit records are not exported (nfs-web keeps
  its own constants).
- `SOUNDS/*.BIN` (`SaturnToneBank`): one voice; player banks notes 50 (stereo engine on, two layers panned L/R), 51
  (engine off), 52 (horn loop), 53 (gear one-shot); opponent banks 40 (horn, half rate) and 41 (engine). Roles from the
  data only. `SaturnToneBankSerializer` writes the PC car bank names, 16-bit WAVs at 44100 x 2^((note - base note) / 12)
  Hz, loop times from LSA / LEA; priority / random range / unknown_0x16 are the PC banks' values.
- `UIDATA/*.DAT` (`TnfsSaturnPcxList`: big-endian size + PCX, to `<index>.png`), `UIDATA/<maker>/MAIN.PCX` (`PcxImage`).
- Menu art (`tnfs_saturn_dat_block_class`, by content): sprite banks (`TnfsSaturnSpriteBank`: u32 count, 12-byte
  entries `flags`, `width_8`, `height`, VDP1 `draw_mode` (0x10A0 8 bits per pixel, 0x1080 4 bits high nibble first;
  SPD clear: index 0 transparent), `pixel_offset` / 8, `palette`; u32 size, pixels). `UIDATA/FRONTEND.DAT`
  (`TnfsSaturnFrontendArt`, read by 0x060563cc / 0x060568bc): 4 banks, 19 palette-less PCX (u32 size + file), the
  palette table (`TnfsSaturnPaletteTable`: u32 count, 275 palettes of 256 RGB555 colours + 16), the font
  (`TnfsSaturnFontBank`: the glyph width is in pixels, rows padded to 8 pixels, heights stored even), the title
  screen's bank. `UIDATA/SHOWCASE.DAT` (`TnfsSaturnSpriteBanks`): banks to the end, palettes from the sibling
  FRONTEND.DAT. Sprite palette p = table colours p x 256.. (runtime palette p + 1: the table loads at colour 256;
  4-bit sprites take the first 16), 0xFFFF = the screen background's palette (exported with palette 0); PCX palettes
  from the executable's descriptors and screen structs (`TNFS_SATURN_FRONTEND_PCX_PALETTES`, `..._TINTS`: the menu
  background PCX 16 in several tints). `TnfsSaturnFrontendArtSerializer` writes `<bank>_<index>.png` (banks 0..3, 4 =
  font glyphs with palette 6, 5 = title screen), `pcx_<index>.png`, `pcx_16_<palette>.png`; the showcase
  `<bank>_<index>.png`. nfs-web reads these names: keep them stable.
- `UIDATA/ELOAD/<car>/<n>.BIN`, `ELOAD/LOAD.BIN`, `ECREDITS/0<n>.BIN` (`TnfsSaturnRlePicture`): 0x0408, 0, u32 decoded
  size, word RLE (i16 n < 0: -n literal RGB555 words; else the next word n + 2 times) of a 320-wide picture, to
  `<name>.png` (RGB).
- `HORIZON/*.IM`, `DASH/*.IM` (`TnfsSaturnSizedRleImage`: u32 size = the file length + `TnfsSaturnRleImage`; picked by
  the loader by name, size and a complete decode) and `DASH/EMEM3.DAT` (`TnfsSaturnSizedRleImageList`: two of them):
  horizons (512 wide, by time of day), the chase view HUD layouts, the speeding ticket, the backup memory messages.
  `TnfsSaturnSizedRleImageSerializer` writes `<name>.png`, `TnfsSaturnSizedRleImageListSerializer` `<index>.png` (RGBA,
  colour 0 transparent). The game's loader `Vdp2_LoadRleBitmap` 0x0605e83c decodes row by row (a row ends at its width),
  so `tnfs_saturn_rle_pixels` does too; no file has a run across a row end.
- Not parsed: `DASH/EMISC.DAT`, `TRACKS/*.ALL`, the traffic cars `CARS/<car>` (no extension), `REPLAY/*`, the raw PCM
  and driver files of `SOUNDS/`, `IP.BIN`, `PARAMETERS/*`; `TGQ/*.TGQ` (movies) go through `AsfAudio` (their `1SNh`
  sound only).

## SHPI images (`EacImage`, `resources/eac/bitmaps.py`, all games up to NFS6)

- Bytes 1..3 of an image (`next_offset`), and of every block attached to it, link to the next attached block (0 in the
  last): palette (0x22/0x24/0x29/0x2A/0x2D), hot spots (0x7C, `ShpiHotSpots`), text (0x6F), NFS6 0x69 / 0x70 (unparsed,
  kept as raw bytes). Never a block size. The parser follows the links (`chained_block_criteria`), `write` relinks the
  parsed blocks (`_link_chained_blocks`); the `next_offset` fields are programmatic only for the GUI to show them
  read-only. NFS6 0x69 / 0x70 blocks stay in the entry's `post_offset_payload`: an image linking to one without a
  parsed block first has `pad` (empty when the block follows the pixels), and `write` points `next_offset` past the
  pixels + `pad`, so the link survives a size change. TNFS has negative offsets (to `!PAL`) and garbage in some CFM /
  FAM textures without attached blocks: no `pad`, written as read.
- Mipmaps exist only in NFS5: the 4 high bits of `position.y` hold the level count (always the full chain), each level
  is padded with zeros to 16 bytes. `write` sets the count from `mipmaps`.
- Hot spots: TNFS reads them only in the dashboard loader (`dash`, `tach`, `sped`, `gate` of `DASH/*DH|DL.FSH`, it hangs
  without them); point + `pivot` is the pixel of the bitmap. The GUI's image editor draws them over the image
  (`ImageViewerComponent.overlays`, toggled in its viewport toolbar).
- PNG export: 8Bit images (with their mipmaps; also NFSU P8 textures) are saved as indexed PNGs
  (`ImageSerializer.to_png_image` / `indexed_image` / `save_png`): pixels keep their indexes (duplicate colours are not
  merged), PLTE / tRNS hold the palette the image is exported with (`_get_palette_colors`: CFM light colours, the
  transparent last colour), cut after the last index used, so they decode to the RGBA of `to_image`, bytes under alpha
  0 included. Every other format stays RGBA. `to_image` is always RGBA: code that composes, tints or measures images
  uses it, or `.convert('RGBA')` on a PNG it reads back (each image has its own palette). Blender embeds the PNG bytes
  in GLBs as they are. Import converts any PNG to RGBA first.
- PNG import over an image (`ImageSerializer.deserialize` with the image's id) replaces its pixels only: format,
  position, pivot, hot spots, text and palettes stay, 8Bit pixels take the index of their color in the palette the
  image is exported with (the same index where unchanged, else the first exact, else the nearest; a CFM's 250..254 by
  exact color only), mipmaps are made again when the pixels change. Re-importing its own export keeps every game file
  byte-exact. New images come in as 32-bit: `ImageSerializer.new_image_data`, used by SHPI folder import and by the
  archive list's "Import from disk" (`SerializationAPI.new_images_from_files`, several files, one undoable change).
- SHPI folder import (`ShpiArchiveSerializer.deserialize`, not CFM: those go through `car_colors.json`) merges into the
  loaded SHPI: files match items by the names the export gives them (`export_file_names`: escaped name, `0`, `1`...
  appended to a name taken ignoring case, as Windows / macOS file systems would merge them). A matching image replaces
  the pixels as above, a `.pal.txt` the palette, another image file is a new 32-bit item at the end; items without a
  file stay, other files (`skipped.txt`, `.bin`, `spherical.png`, `_mm_n` levels) are ignored. Exporting every game
  SHPI and importing the folder back keeps every file byte-exact. `deserialize_resource` returns the importer's
  `deserialize_report`, shown in a snackbar.
- SHPI "Convert all images to 8Bit" (`ShpiBlock.action_convert_to_8bit`): the images as they look (`to_image`)
  quantized onto one palette, which replaces the palette the images use (`_get_palette_from_shpi`, by the names of
  `SHPI_PALETTE_NAMES` in order: some TNFS FAM horizons have both `!PAL` and `!pal`) in place, or is added at the end
  (NFS2 tracks pick textures by index); images drop their own palettes, mipmaps are made again, other items stay.
  Refused for CFM textures (lights at 250..254) and for 8Bit images without a palette in the file (NFS2 PAUSE).
- Changes the backend makes (imports, custom actions) reach the GUI diffed: entries added to an archive as
  `array_insert`, the rest as `set`; the GUI skips changes inside lazy parts it has not loaded (they come from the
  backend, with the change, when shown), except values an unloaded part already shows (an archive entry's alias).

## TNFS car models (SIMDATA/CARFAMS/*.CFM)

- `OripGeometrySerializer` splits meshes by material and by ORIP `labels` (polygon indices): mesh names
  `lbl__<label>__<material>` (`lbl__lt_frnt`, `lbl__bkll__rsid`...), nfs-web reads them. Material names
  (`orip_material_names`) are the FSH bitmap names, `<bitmap>__cutout` / `<bitmap>__opaque` for a bitmap that polygons
  use with and without the colour key (polygon type bit 0x08), and `flat_<rrggbb>` (MTL `Kd` only) for polygons the
  game fills with the material colour: no textured bit 0x80, or a bitmap name the FSH lacks, empty included (but the
  `frntires` / `rertires` tyres). The GLB images keep the bitmap names. Labels and `fx_polys` with a
  garbage name (DVIPER bytes 80 02, LDIABL e0 01) are left out (`is_orip_name`): `NamedIndex` reads names with
  bytes which are not UTF-8 kept as U+DC80..U+DCFF (`NullTerminatedUTF8Block(errors='surrogateescape')`), so the
  file writes back byte-exact but such a name cannot go to a UTF-8 text file. A `NamedIndex` is always 12 bytes
  (`estimate_packed_size`), whatever the stored padding, so ORIP `block_size` stays right after a rename. ORIP `fx_polys` are vertex
  indices (wheel ground points `FL0`..`RR1` / `fl0`..`rr1`, engine point `smok`, `d`): they go to the meta as dummies
  `fx_<name>` with properties `fx` and `vertex` (`orip_fx_dummies`), at the vertex in mesh space. Field descriptions in
  `resources/eac/geometries/tnfs.py` list what each name marks and which fields the game code reads.
- A mesh holds polygons of one ORIP partition (`inside` / `surface` / `outside`, the game's draw order) only
  (`orip_sub_mesh_names`): when a label + texture group spans several, the partition with most of its polygons keeps
  the name, the others get `__<partition>` (`rsid__inside`; `__none` for polygons in no drawn partition, e.g. only in
  `NON-SORT`). The partition goes to the node extras (`{"partition": "inside"}`, three.js `userData`) through
  `Scene.object_properties`.
- The morphs `left_tur` / `right_tu` (front wheel steering) become glTF morph targets `left_turn` / `right_turn`
  (`mesh.extras.targetNames`, weights 0) of the meshes with moved vertices (`SubMesh.morph_targets`, deltas in mesh
  space). The gg-web-engine Blender exporter writes no morph targets, so `export_scenes` adds them to the written GLB
  (`serializers/common/three_d/glb_morph_targets.py`, glTF vertices matched to sub-mesh vertices by position). The
  delta vectors are the ORIP vertices after `num_shape_vrtx`, which no polygon uses, so they never become geometry.
- Textures use `!PAL` of their SHPI. `!xxx` beside it is the car's slice of the shared 8-bit VGA palette (Win95 SE
  `gfx_car_palettes_setup` 0x4572e0: first 23 colours to entries 0x30 / 0x48 for player / opponent, 8 for traffic), never
  a texture palette; junk in the `M*.CFM` models (single race / tournament opponents, `CARFAMS/CARPAL.FSH` instead), and
  often typed 0x7B (an 8-bit "bitmap" 256x1 / 256x3). `ShpiArchiveSerializer` writes no file for it.
- `car_colors.json` (`serializers/misc/tnfs_car_colors.py`, next to the PNGs of each CFM textures SHPI) lists PNG colours
  the game draws otherwise, with the textures having them, with the same keys for every car (the game, not the file,
  makes a car the cop, so a modded model can be either): `tail_lights` (index 254: `texture_color`, `off` / `on` from the
  executable's per-model tables, the common ones for an unknown model), `light_bar` (250..253: `texture_colors`, the
  cop's `siren_colors` / `siren_colors_swapped`, `swap_interval_ms`; black on other cars), `palette_slice` (the first 24
  `!xxx` colours, when it holds colours). CFM textures are exported with `car_texture_palette`: a colour of 250..254
  shared with another palette entry is moved to the nearest free one (deterministic; no shipped file has one), so
  recolouring a PNG colour hits those pixels only. `ShpiArchiveSerializer.deserialize` of a CFM SHPI
  (`deserialize_tnfs_car_textures`) builds what the game needs from the PNGs + `car_colors.json`: 8-bit textures on one
  256-colour `!PAL` (0x24, `unk1` 3 = shape height), 0..249 the PNG colours (exact up to 250, else median cut without
  dithering, deterministic), 250..254 the JSON's marker colours (pixels of exactly them), 255 alpha 0, `!xxx` (0x22)
  from `palette_slice` or black (always in the high-poly SHPI: the loader looks it up), directory `WRAP`; textures by
  name. Exported PNGs + JSON re-import to the same PNGs + JSON (all shipped CFMs). `TnfsCarMeshController` (`tailLightsOn`, `lightBar` 'black' / 'siren'
  / 'texture', `sirenActive` + `updateLights`) replaces those colours in the fragment shader of the materials drawing
  these textures (not in a canvas copy: anti-fingerprinting browsers add noise to canvas reads), also in models without the wheel labels
  (COPMUST, low-poly: `hasWheels` false, no tyres / steering); the GUI shows the light controls for every CFM model.
  nfs-web reads these keys: keep them stable.
- The game draws a partition's polygons sorted by the depth of their first two corners (Shell sort from list order),
  and its quad / triangle painters depend on the corner order. So the export writes a quad as one face (split along
  0-2 by Blender, three.js and the game alike), the other side of a polygon (`flip_normal`, the back of a two-sided
  one, with vertices of its own: Blender drops a face on the vertices of another) reversed from the second corner,
  and `orip_faces` in `geometry_extra.json` (by mesh, the corner positions of each polygon's first face: polygon
  index, place in its partition list, written reversed), from which the import restores corner order, `flip_normal`
  and both orders for the faces it finds.
- OBJ + MTL import (`OripGeometrySerializer.deserialize`, `serializers/misc/orip_import.py`, CFM cars and FAM props
  alike; OBJ reader `serializers/common/three_d/obj_reader.py`) is the inverse of the export: OBJ axes are ORIP with y
  and z swapped (Blender: export with forward Y, up Z, as the converter imports it), triangle pairs are quads only in
  an OBJ of triangles only (older exports, triangulating editors; the pair order tells `flip_normal`), two-sided polygons in a polygon followed by its
  reverse, corner UVs mean no `use_uv`. Labels and partitions come from the mesh names (`__<partition>` suffix,
  extras `objects`, else the current mesh of that name), textures from MTL material names (FSH bitmap names, 4 bytes
  at most, with the export's suffixes; names with trailing spaces like TR7's `TOP ` found again, OBJ readers strip
  them) or `map_Kd` file names. What an OBJ cannot hold comes from the ORIP being replaced: material fields and
  polygon type bits of the same texture, lookup-only materials (`tire1`..`tire4`, `pal`), non-wheel `fx_polys`
  positions, morphs whose vertices are all still there. Wheel `fx_polys` are the bottom corners of the wheel quads,
  missing steering morphs are rotations by 30 degrees of the front wheel quad and its `circ` quad. UVs are scaled to
  texels with the size of the `map_Kd` / `assets/<name>.png` image. Those textures go to the SHPI next to the ORIP when
  they differ from its own export (`_import_textures`: the SHPI's export with the folder's `assets` files and the
  `map_Kd` images over it, imported with the SHPI folder import, so a CFM's SHPI is made again); the serializer leaves
  it in `deserialize_related`, which `deserialize_resource` applies in the same change bundle. The export of every ORIP of `test/samples/TSUPRA.CFM`
  imports back to the same polygons in the same order, fx points and morphs (`test/serializers/test_orip_import.py`);
  of the 131 ORIPs of TNFS SE's CFMs and FAMs, directly or through Blender's OBJ import / export, all come back as
  the game draws them, but the line polygon of TR6's mine (not exported); textured polygons without a bitmap of the
  FSH (WARIOR, LDIABLO low-poly) come back one-colour, drawn the same.
- The GUI's import (upload) button shows the OBJ import guide before the folder is picked (`import_guide='orip_obj'`
  of the serializer's `UiSerialization`, `ImportGuideDialogComponent` in `frontend/.../editor/common/import-guide.dialog/`): Blender
  steps, material, object and partition naming, the two models of a CFM. "Don't show this again" clears the general
  setting `show_orip_import_guide`, System Configuration sets it again. Keep its rules in sync with the import.

## TNFS car specs (SIMDATA/CARSPECS/*.PBS, SIMDATA/CARFAMS/*.PDN)

- `resources/eac/car_specs.py`, field meanings and readers verified against the DOS, Win95 SE and PSX code
  (tnfs-1995). Value formats follow the game: 16.16 fixed point, 8.8 for `thrust_scale` / `force_to_accel` /
  `unknown_0x320*` / `gear_efficiency`, plain ints for 24-bit angles (`slip_cutoff`, `auto_steer`, PDN
  `handling_factor`; 0x1000000 = full turn; `slip_cutoff` and `handling_factor` are `IntegerAngleBlock`s, so the GUI
  shows them in degrees / radians while the data stays the int), raw u8 grip tables (grip = value / 128). Derived fields (`mass`, inverses,
  `brake_bias_r`, `force_to_accel`) and the PBS `checksum` are programmatic (all 9 PBS and 22 PDN round-trip byte-exact).
- nfs-web (`classic-world/utils/load-pbs.ts`) reads `*.PBS.json` keys: body_len, body_width, brake_bias_f,
  max_brake_force_1, drag, drive_bias, final_drive, force_to_accel, friction_f, friction_r, gear_ratios,
  incar_camera_height, lat_acc_cutoff, mass, max_rpm, min_rpm, mps_to_rpm, num_torques, rpm_acc, rpm_dec, torques,
  upshifts, wheel_base, wheel_track. Renaming one or changing its value format breaks it: tell the nfs-web side.
- GUI: `PlayerCarPhysicsBlockUiComponent` / `CarAiAndCrashBodyBlockUiComponent` (`frontend/.../editor/eac/`)
  edit them on charts (torque / power, gearing, grip tables, pedal ramps, brake caps; PDN AI acceleration, top speed
  markers, corner slowdown). Their derived curves follow the formulas in the field descriptions: keep the two in sync.
  Programmatic fields (`mass`, inverses, `force_to_accel`, checksum) are recomputed on save only, so the charts compute
  from the source fields.
- TNFS 3DO `DriveData/CarData/*.BigSpecsFam` (`Tnfs3doCarPhysics`, doc `resources/TNFS_3DO.md`): a big-endian wwww
  archive of 3 fixed items, the PBS physics fields without `max_brake_force_2` / `gear_efficiency` / checksum, then
  the front and rear grip tables. The block subclasses `PlayerCarPhysics` and builds its `Fields` from the PBS ones
  (big-endian copies, `_TNFS_3DO_REPLACED_FIELDS` for the slots with another meaning on 3DO: `max_brake_force` in m/s²,
  `front_grip_mult` / `rear_grip_mult` and inverses, `burnout_div`); `_TNFS_3DO_DESCRIPTIONS` has a description for
  every field, from the 3DO `LaunchMe` code (tnfs-1995 Ghidra). The PBS editor renders it through the
  `block_class_mro` fallback and switches on `is3do` (no gear efficiency column, one brake cap).

## NFS2 / NFS2 SE car models (`CARMODEL/PC/*.GEO`, `<model>.geo` items of `SIM/CARDATA/CARDATA.VIV`)

- `GeoGeometrySerializer` splits each GEO part by texture (`part_hp_<n>__<texture>`, `part_mp_*`, `part_lp_*`) and
  writes node extras on each sub-mesh (`geo_sub_mesh_properties`, `Scene.object_properties`): `geo_part` (part index
  0..31), `geo_part_pos` (the part's `pos`, its pivot, on the GLB axes: `[x, z, y]` of the GEO), `frames` (texture
  animation frames, >= 1: tyres 4, brake lights 2) and `color_keyed` (polygon flag bit 3). A key whose value differs
  between the polygons of a sub-mesh is left out with a warning (none in the game files). nfs-web reads these keys:
  keep them stable. Flags and part meanings: `resources/eac/geometries/nfs2.py` (verified in nfs2sen.exe).
- Vertex normals (GEO files have none): `geo_vertex_normals` computes them as nfs2sea.exe (the 3Dfx build) does at
  load for its car reflections (`R3DCar_ComputeVoodooNormals` 0x46ed80, nfs-web `decomp/nfs2/nfs2sea.exe.gzf`; the
  rules in its docstring and in `GeoGeometry`'s description), for every GEO, in the game's axes from the raw 8.8
  vertices; written as OBJ `vn` and GLB `_GAME_NORMAL` (`add_glb_vertex_attributes`) on the parts the exe gives them
  (polygons, < 126 vertices, < 66 polygons), none on the others. A vertex of no polygon keeps (0, 0, 0). nfs-web's
  `Nfs2CarMeshController` draws the 3Dfx reflections from them.
- "Fixing Wheels" (nfs2sen.exe `R3DCar_LoadGeo` 0x45b860: the tyre quads of IDGO's front wheels and of every race
  car's rear wheels 5/256 m outward, rules in `GeoGeometry`'s description) is not applied by the export: the GEO's
  vertices are exported as stored, `Nfs2CarMeshController` (GUI viewer, nfs-web) moves those wheel parts at draw time
  by the model of the file name. Applying it in the export too would move them twice.

## NFS2 SE car physics and AI (GAMEDATA/SIM/CARDATA/P*.DAT, GAMEDATA/SIM/AI/*.DAT, their copies in CARDATA.VIV)

- Field meanings, readers (nfs2sen.exe addresses), units, ranges and the model reading them (arcade / Wild /
  simulation / AI) are in the field descriptions, from nfs-web's `decomp/nfs2/nfs2sen.exe.gzf` (readers annotated
  there: `Physics_Sim*`, `Physics_DeriveHumanSpecs`, `Cars_LoadSimTune`, `Race_HumanGlue`...); the simulation model
  `Physics_Sim` 0x455370 is not ported in nfs-web, its readers were traced in the exe. Fields no code reads are named
  and described as such (`gas_increasing_curve` / `gas_decreasing_curve`, SimTune `ground_max_speed_change`, car AI
  `speed_factor`). Reading aids: nfs-web `decomp/nfs2/port-work/car-specs/` (`scan_ptr_fields.py` lists the field reads
  behind a car pointer such as the specs car+0x2ec in a disassembly dump; probes of the game files).
- `Nfs2CarPhysics` (`resources/eac/car_specs.py`), 356 bytes, loaded by 0x459970 into the specs behind car+0x2ec
  (`gas_off_factor` and `g_transfer_factor` swapped there). The loader picks it by name and size
  (`_is_nfs2_car_physics_name` + length 356 in `library/loader.py`; the VIV's `prsonal.dat` also starts with `p`:
  the size tells them apart), and `BigfBlock` lists it among its item blocks.
- `.QDA` files (`SIM/CARDATA/P*.QDA`, `CARMODEL/PC/SIMTUNE.QDA`, NFS2's `SIM/AICARDT/<car>.QDA`) are QFS3- or
  RefPack-compressed copies of the `.DAT` files: `EacCompressedBlock` (its possible blocks include `Nfs2CarPhysics`,
  `Nfs2SimTune`, `Nfs2CarAi`), the inner data picked by the compressed file's name (`_nfs2_data_file_name`: a
  `<name>.QDA__uncompressed` path counts as `<name>.DAT`). NFS2 (not SE) has no `CARDATA.VIV`: its car files are only
  these. nfs2sen.exe reads none of them (CARDATA.VIV only).
- GUI: `Nfs2CarPhysicsBlockUiComponent` (`frontend/.../editor/eac/nfs2-car-physics.block-ui/`, on the PBS editor's
  `CarSpecEditorBase`) edits it on charts: torque / power (`torque_curve` is 16.16 N·m, entry rpm / 256), gearing with
  the arcade automatic gearbox, arcade and simulation drive with the simulation air drag, pedal / brake ramps, braking,
  arcade steering response with the push slide limit, steering ramp, and the simulation model (axle grip, downforce,
  weight transfer, steering lock, slides). The derived curves follow the field descriptions (arcade model ported in
  `../nfs-web/src/nfs2/nfs2-physics`, simulation model from the exe): keep the two in sync.
- `Nfs2SimTune` (same module): `simtune.dat` in CARDATA.VIV (= `GAMEDATA/CARMODEL/PC/SIMTUNE.DAT`), 232 bytes, two
  `Nfs2SimTuneRecord`s (simulation, arcade + Wild) of 21 values + 4 glue logic pairs (the human catch-up), read by
  nfs2sen.exe 0x43e0a0 into 0x4df0a8. Picked by name (any case) and size 232, also a `BigfBlock` item block. GUI:
  `Nfs2SimTuneBlockUiComponent` (`frontend/.../editor/eac/nfs2-sim-tune.block-ui/`).
- `Nfs2CarAi` (same module): the car AI data `<car>.dat` in CARDATA.VIV (17 racing cars, each listed twice as
  identical copies), 524 bytes, read by nfs2sen.exe 0x42b7b0 (`AI_LoadData` in the nfs-web port): shift duration,
  redline, gear top speeds, two `Nfs2CarAiLevers` (simulation, arcade: 112 x 8.8 acceleration table indexed by speed
  in m/s, grip, turn rate), handling and lane values. Field names from `GAMEDATA/SIM/CARDATA/MCF1.DES`. Picked by a
  4-character name `<xxxx>.dat` (`_is_nfs2_car_ai_name`) and size 524, also a `BigfBlock` item block.
  GUI: `Nfs2CarAiBlockUiComponent` (`frontend/.../editor/eac/nfs2-car-ai.block-ui/`, on `CarSpecEditorBase`):
  acceleration tables with the gear top speeds, a speed run from standstill (32 AI steps/s, no drive while a shift
  lasts), the AI gearbox rpm, grip by speed, handling slowdown. The car model comes from the file name (`cala.dat` =
  CALA, or an NFS2 `AICARDT/CALA.QDA`: `nfs2AiCarName`; model 10 in the exe's model names 0x4c5fe0): models below 15 get the exe's table scale (0x4c4e38) and top speed
  (0x4c54cc). Its formulas follow nfs-web's `ai.c` and the field descriptions.
- `Nfs2TrafficConfig` (same module): `GAMEDATA/SIM/AI/TRAFCFG.DAT` (CARDATA.VIV: identical `trafcfg.dat` and
  `TRAFCFG.DAT`), 452 bytes, read by nfs2sen.exe 0x42bb60: general AI / traffic values, three `Nfs2TrafficGlue`
  tables (single race, tournament, knockout = race type 0, 1, 2) of 12 `Nfs2TrafficGluePair`s (speed glue,
  acceleration glue), the AI physics parameters (`Nfs2AiLookAhead` per style, two `Nfs2AiControl`). Names from
  `TRAFCFG.DES`. Picked by name (any case) and size 452: NFS5's `TRAFCFG.DAT` (108 bytes) is another format.
- `Nfs2Personalities` (same module): `GAMEDATA/SIM/AI/PRSONAL.DAT` (CARDATA.VIV: `prsonal.dat`), 3012 bytes, read by
  nfs2sen.exe 0x451bd0: `Nfs2PersonalityGrid` (4 rows of 12 letters) and the personalities `car_a` .. `car_m`
  (`Nfs2Personality`, 0xe4 bytes; field descriptions carry the `.DES` chain names). Names from `PRSONAL.DES`. Picked
  by name (any case) and size 3012. Both are `BigfBlock` item blocks; the exe also has compiled-in copies of both.
- Conversion: all five export to `<name>.json` with every field (`ReversibleJsonSerializer`, `serializers/json.py`:
  JsonSerializer's output, plus import: the JSON's values over the resource, `merge_json_values`); a `.QDA` converts
  through its compressed wrapper to `<name>.QDA__data.json`.
- AI speeds and lanes of the track slices, `GAMEDATA/TRACKS/SPEEDS/TR<nn>[B].*` (`resources/eac/maps/nfs2.py`):
  `Nfs2AiSpeeds` (ASP arcade, PSP sim; `speeds`: one `{speed, unk}` record per two slices, (n / 2) * 2 + 2 bytes for
  n COL slices, nfs2sen.exe reads only `speed`) and `Nfs2AiLanes` (ALN, PLN; `lanes`: a byte per slice). The game
  loads the packed copies (AiSpeeds_Load 0x42f120): QAS / QPS (RefPack or QFS3), QAL / QPL (QFS3), the same blocks
  inside `EacCompressedBlock`, converted to `<name>.QAS__data.json`. Picked by name (`nfs2_ai_track_file_kind`: the
  raw extensions, or a packed one's `__uncompressed` data). The raw files are the packed ones' bytes but TR04's and
  TR04B's (other data; most backward ones have no raw copy). JsonSerializer.
- `Nfs2Replay` (`resources/eac/replays.py`): `replay.rpy`, 124340 bytes, saved by nfs2sen.exe 0x45cf70, loaded by
  0x45cf00 / `Replay_InitReplay` 0x45d6e0. The GameSetup copy (`Nfs2GameSetup`, 0x5b0 bytes = GameSetup_gData
  0x4df518, 16 `Nfs2GameSetupCar`s), the tick count, the packet stream (`Nfs2ReplayStream`, 0x1e000 bytes): chunks of
  32 control packets, 4 packed plane records each (`Nfs2ReplayPlane`, an `ArrayBlock` of the 32 unpacked values that
  reads / writes the game's RLE, `nfs2_replay_pack` / `nfs2_replay_unpack`; a record not packed as the game packs it
  is refused, so the stream writes back byte-exact and its size follows from the values), up to a record length 0,
  then `unused` (fitted to the rest of the 0x1e000 bytes). Picked by the `.rpy` extension. `Nfs2ReplaySerializer`
  (JsonSerializer + `packets`: every packet as the game plays it back, `nfs2_replay_packets`). Sample
  `test/samples/NFS2SE_replay.rpy` (recorded by the exe's own code in nfs-web's lockstep emulator).
- The developers' `.DES` files (`P*.DES`, `SIMTUNE.DES`, `MCF1.DES`, `TRAFCFG.DES`, `PRSONAL.DES`, the smackables'
  `TRACKS/DATA/PC/SM*.DES`; NFS5 `TRAFCFG.DES` too) = `EaFieldDescriptions` (`resources/eac/field_descriptions.py`,
  module docstring has the layout): a body (94 bytes of garbage, int data size, int records size, a copy of the data,
  records), records of type (10 bytes) and name (80 bytes) as text up to the first zero plus garbage (`DesTextBlock` +
  `DesTextRestBlock`, refitted on write), int field size, int n and n bytes (`Chain`: a nested body, `Array` /
  `CArray`: shape, else garbage); bodies nest up to `DES_MAX_DEPTH`. Picked by the `.DES` extension and the body sizes
  adding up to the file length (`is_ea_field_descriptions`). All 60 files write back byte-exact. `des_fields` flattens
  the fields (path, type, offset, size, value), `described_block` / `block_layout` / `des_check` compare them with the
  TailsLab block of the described `.DAT` (checked by `test/resources/eac/test_nfs2_car_specs.py`). `read` adds the GUI-only
  keys `dat_block` / `dat_fields` (`DES_UI_KEYS`). Exported as `<name>.DES.json` (`fields` and the complete `body`, which
  imports back byte-exact; `serializers/misc/ea_field_descriptions.py`). GUI: `EaFieldDescriptionsBlockUiComponent`
  (`frontend/.../editor/eac/ea-field-descriptions.block-ui/`): the fields with their values and the TailsLab fields
  at the same offsets.

## NFS3 car models (`GameData/CarModel/<car>/car.viv`: `car.fce`)

- `Fce3GeometrySerializer` mesh names `<lod>_<part>_<name>[__<texture>[_translucent]][_matte|_high_chrome]`: triangles
  split by their chrome flags, node extras `{"fceChrome": "normal" | "high" | "none"}` (`Scene.object_properties`);
  the FCE vertex normals go to the OBJ as `vn` and to the GLB as the vertex attribute `_GAME_NORMAL`
  (`add_glb_vertex_attributes`, `serializers/common/three_d/glb_morph_targets.py`; three.js `_game_normal`), the GLB
  `NORMAL` stays Blender's. `FceCarMeshController` draws nfs3.exe's chrome pass from them, turned to the camera
  drawing the car in `onBeforeRender` (math and blending in its doc comments: `fce3ChromeEnvMatrix`, `fce3ChromeUv`,
  `fce3ChromeAdd`, verified in nfs3.exe and its Direct3D driver `D3DA.DLL`, nfs-web `decomp/nfs3/`). Its source:
  `chromeTexture` (a track's `SKY.FSH` `CHRD`, the sphere map the game uses for nothing else), else the sky of the
  scene (`scene.background` when it is a cube texture, e.g. gg-web-engine's baked sky: the camera's direction
  reflected by the normal, dimmed by `fce3SkyChromeAlpha` to what the tracks' `CHRD` textures add on average), `chromeEnabled` off for none. The GUI uses the viewer's sky.
  Wheels spin as nfs3.exe spins them (`fce3WheelSpinStep`: per 1/64 s tick, at most 8 turns per second; `handbrake`
  slows the rear ones). nfs-web reads the mesh names, extras and the attribute: keep them stable.
- The OBJ has a `no_cull` triangle twice, the second reversed; Blender's OBJ import drops that copy (a face of the
  same vertices), so the GLB has it once.

## NFS4 car models (`Data/Cars/<car>/car.viv`: `car.fce`, the upgrade levels `car1.fce`..`car3.fce`)

- `Fce4GeometrySerializer`: `Fce3GeometrySerializer` through its hooks (`_vertex_tables`, `_chrome_part`,
  `_glb_game_normals`, `_window_class` / `_window_class_extras`, `_morph_target_tables`, `_vertex_turns`,
  `export_part_positions`; FCE3 output stays as it is), part roles by name (`fce4_part_lod_prefix`). Mesh names
  `<lod>_<part>_<name>__<texture>[_translucent][_window[_front][_left][_back][_right][_breakaway]][_damaged]`: window
  triangles (flag bits 5..9, `fce4_window_class`, nfs4.exe Fce_BreakWindows 0x4ed0e0) split by their sides (bits
  6..9) and bit 10 (the glass breaks away), node extras `{"fceWindow": {"sides": [...], "breaksAway": bool}}`. A model
  with damaged positions gets a `_damaged` copy of every mesh, and the undamaged meshes of `:HB :MB :LB :OL :OT` (the
  parts nfs4.exe damages, `FCE4_DAMAGED_PARTS`) the GLB morph target `damaged` (delta to the damaged position). The
  meshes of `:OD` / `:OH` (not their `_damaged` copies): GLB vertex attribute `_FCE_TURNS` (255: the vertex turns,
  animation flag without bit 2; three.js `_fce_turns`), OBJ: `fceTurns` of `geometry_extra.json` (OBJ object name ->
  1 / 0 per face corner, in file order, as three.js OBJLoader makes its vertices). `fcePartPositions` (mesh name prefix
  `<lod>_<part>_<name>` -> part position [x, y, z] in the export axes) in the `.meta` and in `geometry_extra.json`.
  nfs-web reads the names, extras, target, attribute and keys: keep them stable.
- Chrome (car models `car*.fce`, the parts nfs4.exe draws it over, `FCE4_CHROME_PARTS`: `:HB :MB :LB :OC :ODL :OLM
  :ORM :OS :OT :OL`; Render_CarParts 0x50dd60, never `:TB`, the wheels, brakes or driver): their triangles split by
  class as FCE3's, the suffix before the window class
  (`<lod>_<part>_<name>__<texture>[_translucent][_matte|_high_chrome][_window...][_damaged]`, extras `fceChrome`
  merged with `fceWindow`); their `normals` (the table the chrome pass reads, CarDraw_EnvMapUVs 0x4f09d0) as OBJ `vn` /
  GLB `_GAME_NORMAL`, the `_damaged` copies' `vn` the `damaged_normals` (no `_GAME_NORMAL` in the GLB:
  `SubMesh.glb_game_normals`), and on the meshes with the morph target `damaged` the GLB attribute
  `_GAME_NORMAL_DAMAGED` (`SubMesh.morph_target_normals`, written by `add_glb_morph_targets` for the target's vertices;
  three.js `_game_normal_damaged`): Fce_DamageVertices 0x4ed390 blends the normals as the positions. With `vn`,
  Blender shares the vertices of the smooth parts (the GLB of a racer about a quarter smaller, its gzip about a tenth
  larger). `FceCarMeshController` draws the pass with nfs4.exe's colours (`fce4ChromeColors`, Render_CarChrome
  0x50d6f0: the track light under the wheels, the sky top colour, the paint, covered road slices; texel x colour,
  alphas too, added with source alpha, one), `Fce4CarParts` blends the normals on hits.
- `add_glb_morph_targets` matches the GLB vertices by position, then texture coordinates, then the glTF triangles
  they are corners of: 19 parts of the NFS4 cars have vertices at the same place and texture coordinates that move
  differently, a few of them whole triangles twice with vertices of their own, one copy damaged.

## NFS3 car physics (`GameData/CarModel/<car>/car.viv`: `carp.txt`)

- `Nfs3CarPhysics` (`resources/eac/car_specs.py`): a text file of label lines (`mass [kg](2)`) and value lines
  (`1625.000000`, arrays comma separated), parsed as nfs3.exe 0x4b1380 does (`nfs3_carp_exe_read`: lines without
  spaces, lower-cased; a label selects the first entry of the exe's table `NFS3_CARP_FIELD_TABLE` whose key and `(n)` it
  contains; the next value line fills the field once; the 2000-byte line buffer's leftovers are read for missing
  array items, as in the exe), 80 fields named after nfs-web's port (`src/nfs3/nfs3-physics`, `nfs3_carp` in
  `nfs3.h`); missing fields take the exe's default carp. The value blocks (`CarpTextInt`, `CarpTextByte`,
  `CarpTextFloat`, `CarpTextFixed`, `CarpTextArray`, `ParsedByParent`) only type the fields for the GUI and docs: the
  top-level block (a `TextFileBlock`) reads and writes the text. The hidden `source_text` field keeps the file as read; `write` puts the values over it,
  each changed number in the style of the one it replaces (decimals, `128.000000` for an integer field), fields the
  text lacks appended when they differ from the default, so all 16 files write back byte-exact
  (`test/samples/nfs3_carp/`, `test/resources/eac/test_nfs3_car_physics.py`, which also checks the values against
  the exe parser's carp dumped by the nfs-web port). Picked by the item name `carp.txt` under a `/CarModel/` path or
  in the network placeholder `FeData/Plac/CAR.VIV` (`_is_nfs3_car_physics_path`; its text holds the serial number
  only). The block is table driven (`carp_fields`, `carp_table_index`, `carp_labels`,
  `carp_exe_read`, `_value_line`): `Nfs4CarPhysics` subclasses it.
- `Nfs3CarPhysicsSerializer` writes `carp.txt.json` (named values) and `carp.txt.bin` (the file itself), for NFS3 and
  NFS4: nfs-web's NFS3 physics downloads `carp.txt.bin` from the CDN, keep writing it byte-identical. Its JSON imports
  back (`deserialize`): the values go over the carp loaded under the id (its text keeps labels and number styles, so
  an unchanged JSON gives the same bytes), else over a new text.
- "No reader identified" in the field descriptions: no instruction reads the field through the car's carp pointer
  (NFS3 car+0x528, NFS4 car+0x474) in a linear disassembly of the whole executable (nfs-web
  `decomp/<game>/port-work/car-specs/carp_readers.py`), AI, camera, drawing and force feedback code included.
- GUI: `Nfs3CarPhysicsBlockUiComponent` (`frontend/.../editor/eac/nfs3-car-physics.block-ui/`, on `CarSpecEditorBase`):
  dyno (interpolated torque), gearing with the automatic gearbox and the air drag (manual / automatic gear set),
  brake and steering ramps, steering lock, yaw damping, downforce, AI acceleration table, driving aid, the menus'
  tuning sliders (Carp_TuneCar, local to the editor). Its derived curves follow the field descriptions: keep the two
  in sync. NFS4 carp files reach it through `block_class_mro` (`isNfs4`: torque curve 21 entries 500 rpm apart, the
  understeer gradient's chart, slider and tile (front / rear lateral force factors), the air brake's braking chart and
  rear downforce (`spoiler_type` 1), the driving aid noted as unused).

## NFS4 car physics (`Data/Cars/<car>/car.viv`: `carp.txt`, `carp<n>.txt`)

- `Nfs4CarPhysics` (`resources/eac/car_specs.py`, subclass of `Nfs3CarPhysics`): the same label / value line text,
  parsed as nfs4.exe 0x503480 does (`nfs4_carp_exe_read`: lines without spaces, lower-cased, the file's last byte
  never read; a line containing the `(n)` of a field of the table `NFS4_CARP_FIELD_TABLE` (0x5bd414, the first in
  table order, no key text) is a label and the next line is always its value line; values split at `,` / tabs,
  `sscanf` `%d` / `%f`, a non-number ends the line; a field given twice takes the later values; missing fields and
  items take the default carp 0x5be344). 81 fields (`understeer_gradient` (80) is new; torque 21 floats 500 rpm
  apart; `camera_arm` a float; `abs` and the gas curves bytes), offsets of nfs4.exe's 0x464-byte carp; value blocks
  `CarpTextNfs4Int` / `Byte` / `Float` / `Array`. Field uses from nfs-web's NFS4 port (`src/nfs4/nfs4-physics`).
  All 75 files of the game (23 racers, 19 traffic and pursuit cars, `carp1`..`carp3.txt` of 11 cars: race type 4,
  game setup car +0x18) write back byte-exact and read as the port of the exe parser reads them
  (`test/samples/nfs4_carp/`, `test/resources/eac/test_nfs4_car_physics.py`). Picked by `carp.txt` / `carp<n>.txt`
  under a `/Data/Cars/` path or in `Data/Plac.viv`, the network placeholder (serial number only;
  `_is_nfs4_car_physics_path`). Exported like NFS3's (`carp.txt.json` + `carp.txt.bin`).

## NFS3 / NFS4 car showroom data (`car.viv`: `fedata.<lang>`, `resources/eac/fedata.py`)

- `fedata.eng` / `fre` / `ger` / `ita` / `spa` / `swe` / `bri` (every car.viv, also the network placeholders
  `FeData/Plac/CAR.VIV`, `Data/Plac.viv`): the front end's car list values, then a text table. `Nfs3CarFeData`: a
  0x2d-byte header that nfs3.exe 0x439d90 converts field by field into its car list record; `Nfs4CarFeData`: bytes
  2..0x3bd are nfs4.exe's car list record as it is in memory (record = file + 2, 0x473d20), run time slots zeros in
  the files. Field readers from nfs-web's Ghidra databases (`FeCars_*` names, addresses in the descriptions).
  `fedata.fsh` is an image; NFS4 `careng.ltb` / `careng.ctb` are engine sound tables.
- `FeDataTextTable` (text table at 0x2d / 0x3be): u16 count, u32 offsets from the start of the file, null-terminated
  Latin-1 texts (40 in NFS3, 41 in NFS4: `special` after the tyres); the names and sections of the texts are in its
  schema (`text_names`, `NFS3_FEDATA_TEXTS` / `NFS4_FEDATA_TEXTS`). Every shipped file lays the texts out in order,
  an empty one pointing at the zero ending the text before it (the first at the offset table's last byte), and
  writing does the same: all 287 game files write back byte-exact, so the texts are a plain list in the data.
- Picked by the item name and the format version (`_fedata_language_name`, `is_nfs3_fedata`: 9 at +4,
  `is_nfs4_fedata`: 10 at 0x388); `BigfBlock` item blocks. `CarFeDataSerializer` writes `fedata.<lang>.json` (every
  field) and `fedata.<lang>.bin` (the file as it is, the raw copy written before the format was parsed); the JSON
  imports back to the same bytes.
- GUI: `CarFeDataBlockUiComponent` (`frontend/.../editor/eac/car-fedata.block-ui/`, both games): the spec sheet in
  the showroom's sections (labels of TEXT.ENG), history and paint names (Latin-1 only), the rating bars (NFS4 by
  upgrade level, overall rating) and career prices, the car list values (class, engine position / driver seat,
  interior view heading in texels of the 1280-texel panorama, flags), "All fields".

## NFS3 track data files (`GameData/Tracks/TRK<nnn>/`, nfs3.exe, `resources/eac/maps/nfs3.py`)

- `Nfs3SimHeights` (`SIMHTS.DAT`, a float per COL collision_data record = slice) and `Nfs3SpeedsFile` (`SPEEDSF.BIN` /
  `SPEEDSR.BIN`: n // 2 + 1 speed bytes, then n lane bytes; n = (2 x size - 1) // 3, `is_nfs3_speeds_file_size`;
  nfs3.exe 0x40e000 finds the lanes at (n + 1) // 2, one byte early for an even n) are picked by name, exported as JSON.
- One road per track: the COL collision_data slices (6 m apart, 8 per FRD block, one closed line; the AI only steps
  through them in order). Shortcuts (connecting roads, corner cuts) have no slices: the FRD position records of the
  slices at their two ends name each other (`alt_slice_1` / `alt_slice_2`, a run of neighbouring pairs), used only by
  the polygon search (`BWorld_FindPolygonForks` 0x41f330). Byte 3 of a position record is the slice's music event
  (`SND_PathEvent`). FRD block `position`s are mean terrain vertices, off the centre line.
- Vertex shading (`vertex_shading` of the blocks and the XOBJs, 0xAARRGGBB): nfs3.exe draws texel x colour (block
  render 0x41cdc0 -> vertex transform 0x41a970, D3DA.DLL D3DTBLEND_MODULATEALPHA, set with the device at 0x6000410c and
  never changed: alpha included), each channel tinted at load by the day
  `3TR<nn>.HRZ` ambient light (0x419750 -> 0x419660: c * p / 100; 100 in every day HRZ). `FrdMapSerializer` gives
  the terrain (every exported level), POLYOBJ and XOBJ meshes these colours (`track_shading_colors`,
  `nfs3_ambient_percent`; RGB / 255, the alpha left out): OBJ `v` colours, GLB COLOR_0 float VEC3. The COL props have
  none (white when baked into the chunks: every mesh of a GLB has COLOR_0). Prop models of the same geometry are one
  model only with the same colours too (`_deduplicate_models`). The GUI track viewer draws them (`terrainVertexShading`
  of the adapter: texel x pow(colour, 2.2), as nfs-web).
- Texture corners (`texture_blocks` `corners`: UV k on the k-th drawn vertex, quad drawing 0x433bb0): nfs3.exe draws
  a block's terrain, lane and POLYOBJ polygons with their vertices in file order (0x41b300), XOBJ polygons in the
  order 1, 0, 3, 2 (0x41b640): texture mirrored, front side turned. `FrdMapSerializer` writes XOBJ quads in that
  order (`NFS3_XOBJ_VERTEX_ORDER`, `_add_quads`' `vertex_order`): Hometown's XOBJ trees have the trunk in the middle
  as its POLYOBJ trees (`test_frd_trees_should_have_the_trunk_in_the_middle`).
- `FrdMapSerializer` writes `track_route.json` (`nfs3_track_route`, game axes, Y up): `chunks` the block positions
  (chunk pivots), `points` the slice centres with headings, `roads` one straight line per shortcut (middle pair of
  its run); the block positions without a fitting COL (golden corpus `TR00.COL` is NFS2's: NFS3's is
  `test/samples/NFS3_TR00.COL`). `NFS3_TRACK_ADAPTER.loadLayout` reads it. The map's `road_path` curve stays the
  block positions.

## NFS4 tracks (`Data/Tracks/<track>/`, nfs4.exe)

- `Nfs4FrdMap` (`resources/eac/maps/nfs4.py`) field names and descriptions follow nfs4.exe (FRD loader 0x4327b0,
  track position search 0x439fe0, car collisions 0x45cf20 / 0x45d8c0, lanes 0x41cc00 / 0x41cce0, the AI's lane
  choice 0x41a290 / 0x41ad10): vroad records = slices (8 per block, `num_slices` of the block header), wall
  distances (the AI's road borders), lane widths / counts / open bits, side types; block header
  pointer slots (`*_pointer(s)`, `Nfs4BlockCount.pointer`: written by the loader, leftovers in the files); polygon
  records with cell ranges, per-edge wall flags, the surface byte and the chunk-4 polygon number; xobj refs with
  radius, state index and collision type. All 29 `Tr.frd` / `Trn.frd` write back byte-exact (the polygon normals are
  not renormalized).
- Export (`Nfs4FrdMapSerializer`) in meters: NFS4 tracks are 1 / 1.3 of their real size in the files (the nine tracks
  shared with NFS3 are exactly NFS3's / 1.3, slices 6.0 / 1.3 apart; nfs4.exe runs the file units as meters with
  real-size cars), so every position and distance (map, props, `road_path`, `vroad.json` points, walls and lane
  widths) is the file's x `NFS4_TRACK_SCALE` (1.3; `trackScale` in `map.meta`, the GUI adapter scales chunk positions
  alike). Cars are not scaled. Terrain is the highest level of detail (chunks 4 + 5) plus the block objects (chunks
  7..10, mesh `block_<i>_objects`), as nfs4.exe draws a block (0x437770); the lanes (chunk 6) are left out. UVs come
  from nfs4.exe's UV table (`nfs4_polygon_uvs`: `tex_flags` rotation / mirror / flip / tiling, corners passed as 1, 0,
  3, 2). Type 2 extra objects (trees) are billboards in the game: dummy property `billboard`. Type 3 objects move
  along their keyframes (`Nfs4AnimExtra`, nfs4.exe 0x41ec50: sim ticks, 64 per second; key (t / per) % (n - 1) blended
  with the next), those of `global_objects_0` as the moving props (type 5 at run time, 0x432bc0 / 0x4391b0).
- Vertex shading (`vertex_shading` of the blocks and the extra objects, alpha 0xFF everywhere): nfs4.exe draws texel
  x colour (Render_TrackBlocks 0x437770, Render_XobjChunk 0x436a20; d3da.dll stage 0 MODULATE of TEXTURE and DIFFUSE),
  each channel tinted at load (0x4323f0 -> 0x432230) by the ini's `[light]` `AmbientRed` / `AmbientGreen` /
  `AmbientBlue` p: below 100 c * p / 100, above c + (p - 100) * (255 - c) / 100 (`nfs4_shading_tint`). The export's
  colours (terrain, block objects, extra objects; OBJ `v` colours, GLB COLOR_0 float VEC3, RGB / 255) take the ini of
  the FRD (`nfs4_track_ini_name`): `Tr.ini` for `Tr.frd` (100 everywhere but Snowy's 110, 120, 130), `TrN.ini` for
  `Trn.frd`, the night track (shading about a third as bright, `TRN0.QFS` textures where there is one; 100 but GT1,
  Germany, Park). Props and the GUI as NFS3's.
- `Nfs4HeightsSim` (`heights.sim`, a float per slice) and `Nfs4SpeedFile` (`spdFA.bin` / `spdRA.bin`, any case:
  ceil(n / 2) speed bytes, n lane bytes, n float AI line offsets; `is_nfs4_speed_file_size`) are picked under a
  `/Data/Tracks/` path, exported as JSON. NFS4 `.CAN` files are `Nfs3CanAnimation` (the same layout).
- Shortcuts: drivable chunk-4 polygons of the blocks at their ends (no road data of their own: a car on one gets the
  nearest slice of the polygon's block, 0x439fe0 / 0x439d60), those blocks listed in each other's 8 `neighbors`
  (`BWorld_BlocksNear` 0x4390d0). vroad `left_link` / `right_link` (s16 at +0x40 / +0x42, -1 none; no reader found in
  nfs4.exe) give the slice across an open side: runs of consecutive slices linking each other, at the ends of a
  shortcut or cut-through, or along the two parts of a hairpin side by side (8 of the 9 tracks shared with NFS3;
  none in the NFS4-only tracks and Hometown). GUI (`NFS4_TRACK_ADAPTER`, `nfs4-track.ts`): the road spline is the
  vroad slice centres (headed by `forward`; chunks stay at the block positions, near the middle of their slices), the
  other roads one straight line per linked run, from its middle slice to its link (mirrored runs once).

## TNFS sound banks (SIMDATA/SOUNDBNK/*.BNK)

- `items` / `children` are in file order, which is not always the index order of the 128-entry offset table
  `items_descr`: every collision bank with an entry 0x50 stores it before 0x3d–0x40. `SoundBank.item_indices(data)`
  gives each entry's table index; the serializer and the GUI's bank viewer name samples with it. Never pair the n-th
  non-zero table index with the n-th entry.
- Entries can share wave data (several indices of one wav point at the same bytes). `SoundBank.read` keeps in
  `children_offsets` only the bytes between the end of the wave data seen so far and the next entry's, and `write`
  reuses identical wave data. The `*SB*` collision banks and `OSUPMB3D` still don't round-trip byte-exact: entries
  there overlap only partly (one starts inside another and runs past it, or past the end of the file).
- Output: one folder per bank, `0x<index>.wav` (16-bit) + `0x<index>.meta.json` with `loop`, `loop_start_time_ms`,
  `loop_end_time_ms` and the bank entry's `bend_range_semitones`, `volume`, `pan`, `priority`, `random_range`,
  `unknown_0x16`. Car banks (`*SW.BNK`, `TRAFFC.BNK`, `TESTBANK.BNK` with 4 samples) name their samples `engine_on`,
  `engine_off`, `honk`, `gear` instead. nfs-web reads these file names and the `loop_*` keys: keep them stable.
- A sample without a loop has `repeat_loop_length` 0 (and start 0); the serializer's `start + (length - 1)` then gives
  `loop_end_time_ms` -0.0625 (-1 sample at 16 kHz). Standalone `.EAS` files mark it with loop start 0xFFFFFFFF.
- Collision bank variants `COLL_SW`, `COLLSWWT`, `COLLSWMT`, `COLLSW3D`, `COLSWWT3`, `COLSWMT3` hold byte-identical
  wavs at 0x21–0x3a (the `*3D`/`*3` ones add 0x31–0x3b odd). From 0x3d up each has a subset: 0x3f and 0x50 in all,
  0x3e in all but `*MT*`, 0x3d in `*MT*`, `COLL_SW` and `COLLSW3D` (two different wavs), 0x40 in the `*3D`/`*3` ones;
  otherwise one index is one wav in all of them. The `*SB*` variants share only some of them. Inside a `*SW*` bank several indices are one wav, one per mixer channel of the game:
  0x2d = 0x2a = 0x2b = 0x38 = 0x3a, 0x2e = 0x26 = 0x28, 0x27 = 0x34 = 0x36, 0x29 = 0x30 = 0x32.
- All banks of a race share one 128-entry sample id table, loaded in this order: car, opponents, `COLL*`, `NFS_FMMB`;
  a later bank replaces the ids it has. So an id means the same in every race bank (not in `FRONT_MW`).
- Sample roles, as the game uses them (tnfs-1995: DOS TNFS_DOS_FULL `sfx_00066056` / `sfx_00065eb1`, PSX, Win95 SE):
  car bank 3 horn (player channel 0xe), 0x20 gear click; collision bank 0x21 light hit / prop, 0x22 medium hit, 0x23
  fence hit, 0x24 heavy hit, 0x25 landing / bump, 0x27 body scrape loop, 0x29 wind loop, 0x2d tyre squeal loop, 0x2e
  gravel squeal loop, 0x3e waterfall loop (TRI `item_mode` 14 = waterfall to the left, 15 = to the right), 0x3f traffic
  horn loop (DOS channel 4, pitch value `table[index] * doppler >> 8`, table at DOS 0x81aa9, index = the traffic car's
  PDN `gear_count`); opponent banks `O*MB.BNK` / `TRAFFCO.BNK` 0x41 the opponent car's horn loop (racers: car slot 1,
  pitch index 1, channel 4, DOS `tnfs_sfx_horn_other` 0x82cd4); Win95 SE only: 0x3d left waterfall loop and 0x50
  cave drips in a tunnel, each on one track; `NFS_FMMB` 0x61 radar detector beep, 0x62 police siren loop, 0x64 police
  siren loop in a tunnel (played along with 0x62 while the player is in a tunnel). `NFS_FMMB` 0x69 / 0x6a are one-shots
  (0.19 s, 0.65 s, voice mask bit 8, priority 0x64) that no code in DOS or SE plays. The GUI's bank viewer labels them.
- Entry fields (`SoundBankHeaderEntry`): 0x00 `voice_mask` (DOS voice allocator `sfx_voice_alloc` 0x96760), 0x04
  `eacs_header_offset` (a pointer after load), 0x08 `play_time_limit` in driver ticks (voice+4 = value - 1, the driver
  tick DOS 0xaada7 / SE 0x4a4ac0 stops the voice below 0; 0 = no limit, in every shipped entry), 0x0c
  `random_range` and 0x10 `pitch_offset` in cents (voice start, DOS 0x96d22: offset = pitch_offset +- random up to
  random_range), 0x17 `bend_range_semitones` (cents = (pitch - 64) * bend * 100 / 64 + offset, rate = base *
  2^(cents/1200), DOS 0xa6fbd), 0x19 `volume` (+- random 0x1a; final = master * volume * channel volume / 127^2), 0x1b
  `driver` (written by the demo's bank loader 0x79a62 at run time: non-zero 0x1b and later bytes in shipped banks are
  leftovers), 0x1c `flags` (bit 0: stereo pair, the next sample is the other channel). 0x15 (`unk3`, 0x80 everywhere)
  is copied to voice+0x14 by DOS and the demo and never read; 0x16 (`unk4`, meta `unknown_0x16`) is read by no binary
  (DOS, demo, SE), probably an authoring transpose.
- PSX TNFS banks (`.VH` / `.VB`, same sample ids): "TNFS PlayStation" section.

## EA sound banks of NFS2-NFS6 (BNKl)

- `EaSoundBank` (`resources/eac/archives`, magic `BNKl`, versions 2/4/5) holds a slot table of `EaSoundPatch` "PT"
  headers (tag list, `resources/eac/audios.py`) and the wave data. The loader picks it by magic before the TNFS `.BNK`
  rule; it is also a BIGF item (NFS3 `car.viv` `car.bnk`, `ocar.bnk`, `ocard.bnk`, `scar.bnk`; NFS4 `careng.bnk`...).
  Patch tags are written back in place, so a tag value can change but not its length; wave data is not editable.
- A patch can have several layers (tag 0xFE between them), each with its own settings and wave data: NFS3 player
  engines layer a stereo sample with a short mono loop.
- Codecs: 16-bit PCM, EA-XA v1 (`codec` 7) and v2, signed 8-bit PCM (`library/utils/audio_ea_xa_codec.py`; the EA-XA
  decoder matches the 8-bit PCM copies NFS5 keeps of the same samples). EA MicroTalk (`codec` 9, NFS3/NFS4 speech) is
  not decoded: those layers go to the bank's `skipped.txt`.
- Output: one folder per bank, `0x<index>.wav` + `0x<index>.meta.json` (`0x<index>_layer_<n>` for the next layers)
  with `loop`, `loop_start_time_ms`, `loop_end_time_ms` and the layer's named tags (`volume`, `pan`, `priority`,
  `bend_range_semitones`, `random_detune_range`...). Default sampling rate is 22050.
- Car banks: 0 and 1 engine loops, 2 gear shift (one-shot, random detune 200-250), 3 horn (loop). Opponent banks
  have the engine and the horn only: NFS2 `O<car>.BNK` in 0 and 1 (2-slot table), NFS3 `ocar.bnk` / NFS4
  `ocareng.bnk` in 0 and 3. `GEN.BNK` (NFS2 SE, NFS3) seems to keep TNFS collision bank indices: hits
  0x1d-0x25 (one-shots with random detune 250-300), loops 0x28 (scrape?), 0x29 (wind?), 0x2a-0x2d (tyre squeal?),
  0x2e (gravel?). Picked by signal analysis, not confirmed by game code or by ear.

## Music (TNFS `1SNh`, NFS2-NFS6 `SCHl` streams, `PFDx` maps)

- TNFS SE `FRONTEND/MUSIC/*.ASF` / `*.AS4` (`1SNh`) = `AsfAudio`: FFmpeg converts the file by its path
  (`FfmpegSupportedAudioSerializer`), the meta loop from the header as for EACS samples (`eacs_loop_meta`:
  `repeat_loop_length` samples from `repeat_loop_beginning`, the end their last one, as the TNFS DOS mixer plays them,
  0xa6c1a; the game's stream player ignores these fields and loops at the `1SNl` chunk). `CREDITS.ASF` has 1.75 MB of junk after its end block.
- `SCHl` files hold EA audio streams: `EaAudioStreams` (`resources/eac/audios.py`), an array of `EaAudioStream`
  (header chunk with an `EaSoundPatch`, then the SCCl / SCDl / SCLl / SCEl chunks as raw bytes, then padding up to the
  next `SCHl`). The loader picks it for a `SCHl` file whose first chunks are all audio ones
  (`is_ea_audio_stream`), else `FfmpegSupportedVideo` (NFS2 SE `.DCT` movies interleave `mTCD` chunks). It is also a
  `BigfBlock` item block. Files: NFS2 / NFS2 SE `GAMEDATA/AUDIO/PC/*.ASF` (a song, loop in the header) and `*.MUS`
  (interactive music, one stream per `.MAP` node, streams aligned to 4 bytes), NFS3 `GameData/Audio/pc/*.mus`
  (`<track>rock` / `<track>tech` race music, `show1`..`show7` menus), NFS4 `Data/Audio/MUSIC/*.ASF`
  (`GAME*` race, `MENU*`, `GARAGE1`, `SHOW`, `CREDITS`; stereo EA-XA, no loop), NFS5 `GameData/Music/zzzymus.viv`
  (28 songs, items without extension), NFS6 `audio/music/*.asf` (names in `music.ini`), NFS6 `radio.viv` speech (EA
  MicroTalk `codec_2` 4: FFmpeg can't decode it, goes to `skipped.txt`).
- `EaAudioStreamsSerializer` decodes every stream with FFmpeg (`-f ea` from stdin to s16le at the header's channels /
  rate), but 16-bit PCM ones (v0 header without `codec`: NFS3 `show1`, `show3`, `show4`, `show5`, `show7`; FFmpeg's
  EA demuxer refuses them), which `ea_audio_stream_pcm16` reads from the SCDl chunks (4-byte sample count, then the
  samples, channels interleaved). One stream: `<name>.wav` + `.meta.json` (`loop`, `loop_start_time_ms`, `loop_end_time_ms`). More streams: a
  folder with `<node>.wav` + `.meta.json` per stream (node index of the map of the same name, any case, found next
  to a top-level `.MUS`; file order without one) and `playthrough.wav` + `.meta.json` (`map`, `nodes`, `state_value`,
  loop): the map is the `.lin` (NFS3, the linear song) when there is one, else the `.MAP`;
  the nodes from `start_node` following the branches matching state value 50, up to the first node played again (loop
  start) or an end node. `is_dir` is a method (depends on the stream count).
- `.MAP` / NFS3 `.lin` = `EaMusicMap` ("PFDx" v0/1, big endian, layout from vgmstream `ea_schl_map_mpf_mus.c`): 12-byte header
  (version, start node, node count, events per section, 3 zeros, section count), 28-byte nodes (section, branch
  count, FF FF, 8 branch slots of min value / max value / next node: the state value 0..100 the game sets picks the
  next node), the events table (section x event = node to jump to), the stream offset of each node in the `.MUS`.
  NFS3 `.lin` maps have the `.map`'s stream offsets, one 0..100
  branch per node and a start node of their own. Converted to JSON. The meaning of the state value and of the events is not known.
