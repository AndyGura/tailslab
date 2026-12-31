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

## Game and format notes (skills)

What a game's files are, what the game does with them (with executable addresses), what the export writes, which file
names / mesh names / JSON keys nfs-web reads and which GUI component edits them is in one skill per game or area. Load
the skill before changing the blocks, serializers or GUI components of its area, and put new notes of that kind into
it, not into this file. nfs-web runs only TNFS live: keep the TNFS names stable; the other games' change as the work
needs (never leave a feature undone to keep them), the skill noting the new ones.

| Area | Skill |
|---|---|
| TNFS PC / 3DO: `*.TRI` track export, FAM horizon, CFM car models (ORIP, `car_colors.json`, OBJ import), PBS / PDN car specs, `SOUNDBNK/*.BNK` | `tnfs-pc-formats` |
| TNFS PlayStation (PSH, ORIX, VSM / WSM, VH / VB), Over Drivin' Skyline Memorial (C0FB, GRO), Over Drivin' GT-R (Sega Saturn) | `tnfs-console-formats` |
| NFS2 / NFS2 SE: sky, track editor (TRK / COL edits, sound sources, AI files), GEO car models, car physics and AI data, `.DES`, `replay.rpy`, TRK `collision.json` | `nfs2-formats` |
| NFS3 / NFS4: skies, FCE car models, `carp.txt`, `fedata`, FRD tracks and their data files | `nfs3-nfs4-formats` |
| NFS5: sky, car data files (`.sim`, `.ais`, `nfs5.car`...), CRP cars (their import from the export folder, `.tpg`, `packages.ini`) and tracks (the track editor, its lights, sound sources and racing lines) | `nfs5-formats` |
| NFS Hot Pursuit 2 PC: sky, tracks and their editor (`levelNN`: `aipaths.dat`, `level.dat`, `drvpath.ini`), EAGL cars and their shaders, actors, the editing of EAGL models, car INI files | `nfs6-pc-formats` |
| Black Box: NFSU, NFSU2 and NFSMW cars (parts by slot, shared parts and rims, NFSMW's wheels of `attributes.bin`, nitrous and damage effects, the car skin with paints and vinyls, `GLOBALB` part database and light materials, lights and flares), NFSU, NFSU2 and NFSMW props and scenery objects (geometry, texture packs, effects, streaming), NFSU / NFSU2 / NFSMW race paths and roads, the NFSU, NFSU2 and NFSMW worlds (`TRACKS/TRACKBnnnn.lzc`, `TRACKS/L4R*.BUN`, `TRACKS/L2RA.BUN` and their stream files: the world editor, its streamed export), NFS Hot Pursuit 2 PlayStation 2 (everything) | `blackbox-formats` |
| SHPI / FSH images (export, import, palettes), `BNKl` sound banks, music streams and maps | `eac-images-and-audio` |
| The GUI's 3D editors: model editor (layout, outliner, vertex / polygon editing) and track viewer (editing, camera, minimap), `nfs-three-lib`, levels of detail, vertex colours, track texture names | `track-viewer-and-3d-export` |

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
| `library/lazy.py` | Lazy parts: `LazyDict` archive entries / bundle chunks parsed on first access, untouched ones written back as original bytes, a part parsed to be read unloaded again only while no edit was made (`tree_edit`, `unload_unedited`); file and memory sources. `require_file` is lazy by default (`lazy_loading` setting). The GUI receives unloaded parts as `__lazy__` markers and fetches them with `load_lazy_part` when shown. |
| `library/loader.py` | File-type auto-detection (`probe_block_class`) by extension/magic bytes; top-level `require_file`/`require_resource` with an in-process file cache bounded by the `file_cache_size` setting (least recently required files dropped, `pin_file` keeps the files open in the GUI's tabs); `write_game_file` / `copy_game_file`: the files "Save as race / track" writes, never one open in a tab. |
| `library/changes_service.py` | The GUI's one history of edits, of every file open in a tab (`FileAPI.open_files`; an edit may change several files: a world's section and its stream file), applied to the files' trees in the file cache; a saved point per file (`saved_revisions`, `unsaved_files`); a closed tab's or reloaded file's changes dropped (`forget_file`). Saving writes the file of one tab only (`FileAPI.save_file`): an edit of another file (a track editor's linked files) opens it in a tab of its own, saved from there. The GUI side: `OpenFilesService` (the tabs), `MainService` (open, save, close, `revealResource`), `ChangesService` (frontend `services/`); a GUI launch with a file while TailsLab runs hands it to the running window (`actions/single_instance.py`). |
| `library/linked_files.py` | Linked files: the files besides its own one a resource's export (serializer `linked_files`) or GUI editor (block `linked_files`) reads, each a `LinkedFile` (found by the game's names, `path(id)`; `optional`: read only when picked; `formats`: the block classes the loader reads it as, also outside the game's folders (`game_folder_path`), the resource's own (`resource_formats`), a file of another format, another game's of the same name, never found, offered or picked, an empty one, a game's placeholder, taken); the GUI's linked files panel (`common/linked-files/`, endpoints `linked_files` / `pick_linked_file`) shows them and picks another file for every resource of the same file, which preview and GUI export then read (a file open in a tab as it is there, with its unsaved changes; the panel marks it and opens it in a tab); `linked_texture_pack_applies`: texture packs listed while they hold textures the resource's own bundle lacks. Skill `nfs-resource-formats`. |
| `library/spatial_edit.py` | Spatial edits: blocks declaring `spatial_edit` kinds in their schema (`SpatialEditable`) take "moved handle X to position / rotation" events from a 3D viewer, return the native values to change, and the handle is read back as stored (one undoable change); `MeshSpatialEditable` gives a model the kinds `vertex` / `polygon` from three methods describing its mesh (and the editing of its vertex normals, `mesh_has_normals`); a model keeping its vertices in raw bytes returns `BytesAt` values ('binary_delta' changes); a model of vertex records (EAGL, NFS HP2 PS2 meshes, NFSU mesh descriptors) is a `VertexRecordSpatialEditable` (`VertexRecordLayout`: a vertex is a place of a mesh, split normals by the records' normals; `moved_bounding_boxes` keeps stored boxes in step); `DummySpatialEditable` gives a model the kind `dummy` (the points a car's lights are drawn at; a dummy with a `part` shows with the meshes of its part); a track's terrain has the kind `terrain_polygon` besides its vertices' (`terrain_polygon_spatial_edit_kind`, `track_polygon_handle`: polygons whose vertices move, their texture edited in the track viewer); a kind may be another resource's of the same file (`spatial_edit_resource`: an NFS6 car's dummies are its skeleton.o's bones), a move may change another resource too (`ResourcePath`: an NFSU2 / NFSMW world's section, its location bundle and stream file); edits other than moves are `spatial_action`s (a `route` kind's points added or deleted, `RouteSpatialEditable`: an NFSU race's route, an NFS HP2 PS2 track's); the textures handles draw are `spatial_textures` (`library/texture_refs.py`: `TextureRef`s, a texture in an archive's export found by its path, `ResourceSerializer.exported_resource`; Black Box textures by name hash, `serializers/blackbox_textures.py`), the models a track's props draw `spatial_models` (`ModelRef`s: a TNFS FAM's ORIP, a Black Box stream file's mesh), the GUI's "Edit texture" / "Edit model" (`common/asset-links/`) opening them in their file's tab. Skill `read-block-framework`. |
| `library/utils/asm_runner.py` | 32-bit x86 snippet interpreter (IDA syntax) used to execute and progressively port disassembled game routines; production code never uses it, the ASM-driven decompressor twins in `test/resources/eac/archives/test_compressed_block.py` do. |
| `resources/eac/` | EA Canada format definitions built from `read_blocks` primitives (bitmaps, archives, fonts, audio, geometries, maps, car specs, TNFS and NFS2 SE replays). Shared across many NFS titles. `compressions/` holds the pure-Python decompressors and compressors (RefPack, QFS2, QFS3, NFSU's JDLZ, NFSU2's HUFF = QFS3 behind a 16-byte header, NFS HP2 PS2's COMP) behind `EacCompressedBlock`, which writes a resource back with the algorithm it was read with (`compression_flags` in its data, new data gets RefPack); a format of one algorithm passes it as `compression` with its own `possible_blocks` (`NfsuJdlzCompressedBlock`, `Nfs6Ps2CompressedBlock`). Formats, game addresses and compressor notes: `resources/eac_compressions.md`. Compressor output is checked with the games' ASM decoders in `test_compressed_block.py`. |
| `resources/eac/maps/`, `resources/eac/geometries/` | Per-game specializations (`tnfs.py`, `nfs2.py`, `nfs3.py`, `nfs5.py`, ...). |
| `resources/common/` | Vendor-neutral formats: Targa image (also a fallback), PCX image, Sega Saturn sound driver tone banks. |
| `resources/blackbox/` | Blackbox-studio (later NFS titles) formats, NFS Underground 1, 2 and Most Wanted, NFS Hot Pursuit 2 PS2 (`nfs6_ps2.py` modules, skill `blackbox-formats`): `chunks.py` (the chunk kit: `ChunkBlock`, chunk walks and peeks, dispatch by chunk id; skill `nfs-resource-formats`), `geometries/` (car and world geometry packs), `bitmaps/` (texture packs, TPK), `maps/` (chunk bundles, scenery, streaming sections; `NfsuTrackBundle` is a race's `TRACKBnnnn.lzc`, the NFSU2 / NFSMW location bundles `LxRA.BUN` its subclasses: the worlds; `NfsuStreamBundle` a world's stream file, holding its geometry; `NfsuModelBundle` a bundle of models), `nfsu_cars.py` (NFSU's, NFSU2's and NFSMW's car part databases, light materials, car types, slot groups of `GLOBALB`), `effects.py` (the particle emitter library of NFSU's and NFSU2's `GLOBALB`: the car effects), `audios/` (NFS HP2 PS2 music `JUKEBOXM.JBC`), `archives.py` (JDLZ-compressed files). |
| `resources/eac/fields/` | Small reusable domain blocks: `Point2D`/`Point3D`/`RGBBlock`, angle/time fields. |
| `resources/*.md` | **Auto-generated** per-game docs (`generate_resource_doc.py`). Never hand-edit — edit the block definitions/descriptions and regenerate. |
| `serializers/` | Turn parsed block data into common output formats and back. One serializer class per resource kind, named by a block's `serializer` class attribute and exported by `serializers/__init__.py`. |
| `api/` | Python↔JS bridge (pywebview/eel) exposing library + serializers to the GUI. |
| `frontend/` | Angular GUI. `.../editor/library/*.block-ui` = generic components, one per `read_blocks` base class. `.../editor/eac/*` and `.../editor/common/*` = bespoke rich viewers (image, 3D geometry, map, audio, font, hex/targa, TNFS / NFS2 / NFS3 car specs) and widgets they share (`curve-editor` = editable SVG charts, `stat-tiles`, `entry-list` = the virtualized list of every container editor: archives, chunk bundles, texture packs, sound banks, record lists; `list-panel` + `detail-pane` = a container editor's two sides: the list, resizable and hidden with the lists outside it, and the selected entry's editor). `common/model-editor/` = the 3D model editor every model component uses (`ModelEditorComponent` in the Blender-like layout `Editor3dShellComponent`: header with "3D" / "Data" tabs, viewport, sidebar, status bar; the track viewer uses the same layout; `common/compact-fields/` = a block's fields as compact rows in their sidebars; skill `track-viewer-and-3d-export`) and `viewer-sky.ts`, the sky every 3D viewer uses as background and environment light: by day a baked gg-web-engine procedural sky, at night a car's a city panorama (CC0, `assets/editor/sky/`, made by `generate_viewer_night_sky.py`, projected onto a ground under the car), the props' and tracks' the procedural night sky; the toolbar toggles them, a track's own skybox sphere is drawn over them. `src/nfs-three-lib/` = three.js code shared with nfs-web, copied there as it is. |
| `actions/` | OS-integration entry points (convert all, open in GUI editor, uncompress) wired to file-manager context menus / installers. |
| `test/` | unittest suite mirroring `library/`/`resources/`. `test/golden_corpus/` + `test/test_gui_golden_corpus.sh` = manual smoke test that opens every sample file through `run.py`. |
| `icons/` | App icon source (`tailslab.png`) and the per-platform icons made from it by `icons/generate_icons.py` (also writes the GUI's favicon and `assets/logo.png`). |
| `docs/screenshots/` | The README's screenshots of the GUI (JPEG, 1600 px wide), taken headlessly from `games/` files (`QA/TEST_ENVIRONMENT.md`, "Retaking the README screenshots"). |
| `QA/` | QA knowledge base for testing the GUI application: application/UI maps, test strategy/plan, regression procedure, known issues, environment setup (incl. how to get a browser-automatable instance of the desktop GUI), and test history. Start at `QA/CLAUDE_QA_INSTRUCTIONS.md`. |
| `generate_resource_doc.py` | Regenerates `resources/*.md` from block schemas. |
| `generate_docs_site.py`, `docs_site/` | Builds the format docs website (https://andygura.github.io/tailslab/) from `resources/*.md` into `site/` (gitignored): a page per game, per block of a game (a file format's page titled by its file names, from the game's file list) and per other `resources/*.md`, a sitemap, `site-hash.txt`. Game names are the specs' titles (`EXPORT_RESOURCES` `title`, full names: search engines read "NFS" as Network File System). Preview: `python -m http.server -d site`. |
| `generate_viewer_night_sky.py` | Writes the car viewers' night sky (`frontend/src/assets/editor/sky/night_*.jpg`) from a CC0 city panorama it downloads; run by hand. |

## Dev environment

- Python **3.14**, venv at `./.venv` (see `AI_AGENTS.md`). Always invoke `./.venv/bin/python`.
- Backend tests: `./.venv/bin/python -m unittest` (target one module with e.g.
  `-m unittest test.library.read_blocks.test_array`).
- Python formatting: `./.venv/bin/ruff format .` (Ruff, config in `pyproject.toml`; dev deps in
  `requirements-dev.txt`). Like prettier for the frontend, `.github/workflows/build-extras.yml` runs it
  on every PR/push to main and commits the result, so it's never a blocking check.
- Frontend: `cd frontend && npm install` once; `npm run start` for the dev server;
  CI-equivalent test run: `KARMA_REQUIRE_WEBGL=1 npm run test -- --watch=false --no-progress
  --browsers=ChromeHeadlessGL` (the launcher of `karma.conf.js` drawing WebGL in software, SwiftShader; the WebGL specs
  skip themselves without a context, `KARMA_REQUIRE_WEBGL=1` fails the run instead: `src/app/webgl.spec.ts`).
  Needs Node `^22.22.3 || ^24.15.0 || >=26` (`engines` in `frontend/package.json`); as root or in a
  sandbox, Karma's Chrome needs `--no-sandbox` (point `CHROME_BIN` at a wrapper script). Cloud-container
  setup and headless GUI screenshots: `QA/TEST_ENVIRONMENT.md`.
- `.github/workflows/build-extras.yml` runs on every PR and push to main: `ruff format`, prettier,
  `generate_resource_doc.py`, `generate_build_configs.py` and `npm run build`, then commits the result
  (incl. `frontend/dist`). Regenerating these by hand is only needed for a branch that gets no PR.
- `.github/workflows/docs-site.yml` runs after it (`workflow_run`: its commits are `[skip ci]`) and publishes the
  format docs website (`generate_docs_site.py`) to GitHub Pages from main only, when the built `site-hash.txt`
  differs from the published one; a PR changing the site's sources only builds it. The repository variable
  `GOOGLE_SITE_VERIFICATION` puts the Search Console verification meta tag on the home page.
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
  curve properties Blender can't carry (`_add_meta_curve_properties`). An exporter option (normals, vertex colours,
  the material settings of unlit scenes) is passed only when the downloaded `export_glb_meta` accepts it
  (`export_option_names`, `_GG_EXPORT_OPTIONS_SCRIPT`): a cached older exporter lacks the newer ones.
- CI (`.github/workflows/pull_request_build.yml`) runs exactly the two test commands above —
  keep both green before considering a change done.

## Releases

- A push to main whose commit message contains `[release]` runs `.github/workflows/release.yml`: it tags
  `v<version>` (`version.py`), builds the Windows installer + portable `.exe` and the macOS `.dmg` (PyInstaller
  `tailslab.spec`; the Linux build is commented out), publishes them as a GitHub release, then commits the patch version
  bump (`chore: bump version to <n> [skip ci]`). `build-extras.yml` skips `[release]` commits.
- Before a release (`QA/REGRESSION.md` derives the full scope from the diff): both test suites; the games round-trip
  (`NFS_GAMES_ROUNDTRIP=1`, "Conventions worth knowing"), its `game_files_stats.txt` / `game_files_failures.txt`
  committed with no regressions; `test/test_gui_golden_corpus.sh` (every sample opens); the full export of `games/`
  on main (`QA/REGRESSION.md` "Full export": `out/` emptied, converted with the preset "self check", its diff to the
  last export committed in the `out/` git repository only what the release changes, an unexpected change fixed test
  first with a reduced sample, then exported again, `out/` committed with `rev.md`); the GUI converter (Tools →
  Converter to common formats, `ConversionAPI.convert_files`: a process pool of its own, not `actions/convert_all.py`'s)
  on `test/samples`, its output the same as `run.py convert`'s of it (QA `TEST_PLAN.md` C-3, seconds). The binaries
  (installing, starting, the version in the menu, opening files from the file manager) are checked by hand on each
  platform.
- A release asked for includes its release notes: once `release.yml` has published `v<version>`, write them on the
  GitHub release (`gh release edit v<version> --notes-file <file>`) without being asked again. "## What's changed
  since v<previous>", then a section per game or area, one bullet per change with a bold lead-in, written for players
  and modders (what changed for them, no addresses), from the commits since the previous tag (`git log
  v<previous>..v<version>`); a last line when the conversion output is unchanged. No mention of Claude or AI.
- A problem found in a release is fixed on a hotfix branch: a failing test for it first where possible, then that fix
  only, no other changes; merged to main and released.

## Keep this file and the skills current

This file and the skills in `.claude/skills/` are meant to track
the codebase as it actually is right now. If, while working, you find a statement here that's
wrong, incomplete, or no longer matches the code — or you add something (a block type, a
convention, a directory) that future sessions would benefit from knowing about — update the
relevant file as part of your change, don't just note it in conversation. This file holds what
every task needs; a fact about one game's files, export or editor goes into that game's skill
("Game and format notes"), and a new skill gets a row in that table.

When you do:
- Describe **only the current state**, as if it had always been this way. Don't write change-log
  style prose ("used to be X, now Y", "X was migrated/removed/renamed", "previously..."). If
  something is gone, delete its mention instead of noting its absence.
- Keep entries dry and reference-like (what exists, where, what it's for), matching the style
  already used here — not narration of how it got that way.
- Prefer editing the smallest section that's actually stale over rewriting the whole file.
- A change of only this file and the skills may be committed and pushed straight to main, without a branch or PR.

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
  (`JSON_UI`, `REVERSIBLE_JSON_UI`, `PNG_UI`, `REVERSIBLE_PNG_UI`, `DIRECTORY_UI`, `MODEL_UI` of every 3D model / track
  serializer; `ui_serialization()` sends it; a GUI export takes the converter's selected preset with the entry's
  `settings_patch` over it, a preview the "No preset" settings with it, `SerializationAPI.serialize_resource`; the
  serializers of one call share their settings, `ResourceSerializer.settings` is one dict per thread, reset by each
  endpoint that serializes), a
  file output's path `self.output_path(path, id)`, the data an import replaces `current_resource(id, block)`. JSON:
  `JsonSerializer` (the fields the GUI shows), `ReversibleJsonSerializer` (imports back, `merge_json_values`; hooks
  `json_value` / `json_to_data`, `with_bin` also writes `<name>.bin`), `CompleteJsonSerializer` (every field). Shared
  pieces: archive items `export_child` / `write_skipped` / `unique_name`; a model import's folder `export_folder`
  (`serializers/base.py`), edited OBJ objects as one mesh `ObjMesh` (`obj_reader.py`) and what a Blender OBJ round
  trip changes unedited (`editor_faces`, `mean_normals` of `serializers/misc/nfsu_car_import.py`: it drops a face on
  the vertex set of an earlier face of its object, moves custom normals, loses those of flat faces and of a back face
  sharing vertices with its front; an OBJ without normals gets Blender's own); numbers of compact JSON files
  `compact_number` (`serializers/misc/json_utils.py`); WAVs `write_wav_with_meta` + `loop_meta`
  (`serializers/audios.py`); textures written on first use `TextureExporter` (`serializers/geometries.py`); track
  exports `track_map_scene`, `terrain_chunk_scene`, `road_path_curve`, `write_terrain_chunks_json`
  (`serializers/common/three_d/scenes.py`); worlds of placed props (Black Box) `write_prop`, `prop_names`,
  `write_placed_props_obj` (`serializers/misc/world_props.py`: a prop per mesh, OBJ + MTL + model.json); `Mesh.sub_meshes()`, `change_axes(..., pivot=True)`; materials as
  the game draws them `Scene.unlit`, `texture_filter`, `texture_wraps`, `mtl_alpha_cutoffs` with the alpha modes and
  flat colours (MTL `illum 0`, `<mtl>_mtl.json`, the GLB's material settings: skill `track-viewer-and-3d-export`,
  "Track and model exports"; TNFS models and NFS2 cars `tnfs_material_look`); vertex colours
  `vertex_colors` (OBJ `v` colours with 4 decimals, which three.js OBJLoader and Blender's OBJ import (the `.blend`'s
  colour attribute "Color", no alpha) decode from sRGB; GLB COLOR_0 float VEC3 / VEC4 as given, not linearized, by
  `add_glb_vertex_attributes`, corners at one place told apart by their triangles (`_match_corner_values`), Blender
  told to write none: `_gg_scene_export_options`; `Mesh` operations keep every per-vertex list in sync). A serializer
  fills `vertex_colors` from the game's colours with `rgba_floats` (`library/utils/colors.py`); the exporter knows no
  game. The GLB steps take the scene's sub-meshes in OBJ order: sub-meshes of one name (Blender's `.001` nodes, in no
  fixed order) are told apart by their positions (`_mesh_nodes`).
  Lookups: `require_resource_as(id, ShpiBlock)` (through compressed wrappers), `find_chunk(s)` (data of chunks by id,
  `resources/blackbox/chunks.py`), `find_file_case_insensitive` / `find_folder_case_insensitive`
  (`library/utils/file_utils.py`); a file next to the resource the export reads is a `LinkedFile`
  (`library/linked_files.py`), read with `LINKED.path(id)`, never looked up by hand: the GUI then shows it and can
  pick another one. Colours: `library/utils/colors.py` (`decode_colors` / `encode_colors` of whole
  arrays: packed ARGB formats, BGR555, DOS 6-bit; `rgba_channels`, `rgba_floats`, `rgba_image`, `image_rgba`,
  `rgb_palette`), never per pixel.
- Resource ids (`library/utils/id.py`, `frontend/src/app/utils/join-id.ts`, the same rules): a file's id is
  `path_to_name` of its path (`__` escaped as `_%5F`, `:` as `---DRIVE`), a resource in it adds `__` and its path in
  the file's data (`children/3/item/data`), which never contains `__` nor starts with `_`; ids split at their last
  `__` (a file name ending in `_` gives `TRACK___children/0`). Build ids with `path_to_name` + `join_id`, read them
  with `split_id` / `is_file_id` / `id_to_path` / `split_last_id_part` / `parse_item_id` (archive id and index of
  an archive item), never by splitting `__` by hand.
- `frontend/src/nfs-three-lib/` (README there) is copied into the nfs-web game as it is: its files import only each
  other, `@gg-web-engine/three` (preferred over `three` wherever the engine wraps the thing), `three` for what the
  engine doesn't wrap, `@gg-web-engine/core` and `rxjs`, nothing else of the frontend, and hold no specs. What it
  holds: skill `track-viewer-and-3d-export`.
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
- The GUI's menu bar (`app.component.html`, 30px) and its menus are CDK menus with the global `ui-menu` /
  `ui-menu-item` / `ui-menu-separator` classes of `frontend/src/styles.scss` (colours as `--ui-*` tokens on `:root`),
  not Material menus or toolbars.
- What a game's executable does with its data (field descriptions, skills, comments, the GUI's formulas) is written
  only as its machine code shows it, the rules of tnfs-1995 (`../nfs-web/src/tnfs/tnfs-physics/tnfs-1995/CLAUDE.md`,
  nfs-web skill `nfs-web-decomp-physics`): never invented, however plausible; not 99% sure: "not traced" or ask the
  user. A value's storage from its reader; what uses it from every instruction addressing it (a scan of the whole
  executable's code for its displacement, not one decompiled function; a loop walking structs with a pointer into
  their middle reads a field at another displacement: scan its stride and neighbours too); a formula read instruction
  by instruction (x87 compares, operand order), each input traced to its field and what writes it. "No reader found"
  is never "not read" or "no effect"; a meaning from a name, a value's look or one caller is marked ("most likely",
  "not traced"); an in-game observation is labelled as one.
- An editor's calculated numbers (derived values, not a field's own) are formatted with `fmt` (`car-specs.ts`) or the
  curve editor's readouts, which add the digits of View → More Decimals (`frontend/src/app/utils/decimals.ts`, general
  setting `more_decimals`; `CarSpecEditorBase` makes its texts again when it changes); a field's own value is shown as
  stored, never rounded (`SliderFieldComponent`).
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
  `test/samples/` (keep it small: of a big archive only the items the test needs, the archive rewritten with the
  library); `games/` is for probe scripts and the opt-in round-trip only.
