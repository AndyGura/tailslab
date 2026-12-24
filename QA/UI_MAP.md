# UI Map

Tags: **Confirmed (live)** = actually clicked/observed in a running instance (2026-09-06 pass,
see `TEST_HISTORY.md`); **Confirmed (code)** = read off the Angular template/component, not
exercised; **Unknown** = genuinely unverified either way.

Source of truth for the menu bar: `frontend/src/app/app.component.html`. For the editor's
per-block-type components: `EditorComponent.DATA_BLOCK_COMPONENTS_MAP` in
`editor.component.ts`.

## Global chrome

A top `mat-toolbar` is always present. Its content depends on whether a resource is open
(`mainService.api.openedResourcePath$`):

- **No file open** → toolbar shows just the app menu (below) + app name, and the body is the
  **Landing Page**.
- **File open** → toolbar additionally shows, right-aligned: a dev-only **"Changes (n)"** menu,
  **Undo**, **Redo**, **Save** icon buttons; body is the **Resource Editor**.

### App menu (always visible) — Confirmed (live)

| Menu | Item | Action | Enabled when |
|---|---|---|---|
| File | New... | Opens **New File dialog** | always |
| File | Open | Opens native/Tk **Open File** dialog, then loads the file | always |
| File | Recent Files ▸ | Submenu listing recently opened paths (basename only); click reopens | has ≥1 recent file |
| File | Close | Closes the current resource, returns to Landing Page | a file is open |
| File | Save | Serializes in-memory state back to the original file | a file is open **and** there are unsaved changes **and** not already saving |
| File | Reload from disk | Re-reads the currently open file, discarding in-memory edits | a file is open |
| Edit | Undo | Steps the change list back one revision | an undo step is available |
| Edit | Redo | Steps forward one revision | a redo step is available |
| View | Toggle Hidden Fields | Shows/hides fields marked `is_unknown` in the schema | always |
| View | More Decimals | Checkbox item: the calculated values of the car spec editors (tiles, tables, notes) and the charts' readouts with 2 more decimals (`utils/decimals.ts`, general setting `more_decimals`, persists) | always |
| Tools | Converter to common formats | Opens **Converter dialog** | always |
| Tools | System Configuration | Opens **Config dialog** | always |
| About | Home Page / File specs / Support me | Opens external URL in system browser | always |
| About | Report a bug / Request a feature | Opens external issue-tracker URL | always |
| About | *(footer)* vN.N.N | Static version label, not a control | — |

Same File/Edit/Tools items are reachable from the toolbar icon buttons when a file is open (Undo,
Redo, Save icons) — these mirror the menu items 1:1, same enablement rules. **Confirmed (live)**.

### Keyboard shortcuts — Confirmed (live, dev server in Chrome on macOS)

`AppComponent.onKeyDown` (`window:keydown`), keys in `utils/hotkeys.ts`; the menu items show them on the right.
Ctrl on Windows/Linux, ⌘ on macOS; a non-latin layout uses the physical key.

| Shortcut | Action | Notes |
|---|---|---|
| Ctrl/⌘+Z | Undo | same enablement as the menu item |
| Ctrl/⌘+Shift+Z, Ctrl+Y (not macOS) | Redo | same enablement as the menu item |
| Ctrl/⌘+S | Save | commits the value being typed in the focused field first (focus stays), then saves if there are unsaved changes |
| Ctrl/⌘+O | Open | |
| Ctrl/⌘+N | New... | |

- In a focused text / number field, undo / redo are left to the field (its typed text isn't a change until blur /
  Enter).
- While a dialog is open none of them run (Ctrl/⌘+S is only kept from reaching the browser).

### "Changes (n)" debug menu — Confirmed (live)

Guarded by `@if (!isProduction)` in the template. `environment.ts` (the file used by the
"development" Angular build config; the "production" config's `fileReplacements` swaps in
`environment.prod.ts` instead) sets `production: false`, so this menu renders under `ng serve` dev
mode — confirmed live: opening `test/golden_corpus/AL1.TRI` showed **"Changes (0)"** in the
toolbar (see `KNOWN_ISSUES.md` KI-2, Fixed). It does not render in production builds
(`environment.prod.ts` keeps `production: true`). If you need the raw change list outside dev
mode, read `ChangesService` state directly instead (e.g. via `api.getChanges()`/`getRevisions()`
RPCs).

## Landing Page (`app-landing-page`) — Confirmed (live)

Shown when no file is open. Contents:
- Title + one-line description.
- **New File** button (pink) → New File dialog.
- **Open File** button (blue) → native Open dialog → loads file.
- **Recent Files** list (only rendered once there is ≥1 entry): each row shows the file's
  basename, is clickable to reopen it, and has a trailing "open containing folder" icon button
  that opens the file's parent directory in the OS file manager
  (`openFileWithSystemApp`). **Confirmed (live)**: after opening `AL1.TRI` once, it appeared here
  and stayed across a full page reload (recent-files list is persisted backend-side, not just
  in-memory).
- A first-run-only snackbar: *"First time run: looking for Blender and FFmpeg…"* followed by a
  result snackbar (*"Blender: \<path\> — FFmpeg not found"* etc.) with a **Settings** action that
  opens the Config dialog. **Confirmed (live)** in an environment with neither tool installed:
  final snackbar read *"Blender not found — FFmpeg not found"*.

## Resource Editor (`app-editor`, shown when a file is open)

Renders the open file's root `DataBlock` via whichever component
`DATA_BLOCK_COMPONENTS_MAP[block_class_mro]` resolves to. Every node in the tree, generic or
bespoke, additionally gets a **block-actions** toolbar (`app-block-actions`) wherever the schema
allows it:
- **Serialize** → save-file dialog → exports that sub-tree alone to its common format.
- **Deserialize** (where schema allows) → re-imports from a common-format file back into the tree.
- Any schema-declared **custom actions** (format-specific; e.g. an "extract embedded X" button) →
  if the action takes arguments, opens the **Run Custom Action dialog**; if all args are already
  known (`formPatch` covers every arg), runs immediately instead. On failure, shows a snackbar and
  **reloads the resource from disk**, discarding whatever the action partially changed —
  Confirmed (code), not exercised live.

### Generic (schema-driven) field components
One Angular component per `read_blocks` base class, reused by every format that doesn't need a
bespoke viewer: integer/decimal, string, enum, raw bytes, array, compound (nested object — this is
what most "generic" resources render as, recursively), sub-byte-compound, delegate (polymorphic
"actual type chosen at parse time"), trailing-optional, archive (generic named-item container).
**Confirmed (live)**: the TRI map viewer's data panel below the 3D view is built entirely from
these — nested compound blocks with numeric/enum leaf fields, an array-of-compound "AI info"
block, an array field with per-item "Click to view items (N)" expanders for large arrays
(1000-item `props` array observed).

### Bespoke rich viewers (`editor/eac/*`, `editor/common/*`)
| Viewer | For block class(es) | Notable controls |
|---|---|---|
| Image | `EacImage` | Header: color model, size, zoom out / slider (10–1500 %) / zoom in, 100 %, Fit; wheel = zoom, drag = pan; any change of the image re-renders it and resets to Fit. Viewport toolbar: main image / M0..Mn mip levels, hot spot overlay toggle (red numbered markers at `pivot` + point, not draggable); upload / download icons (PNG import replaces the pixels in the image's own format / export). Below: **Color Model** select (runs convert-to-4bit / 8bit / RGBA, RGBA ones open an "Output colors" dialog), **Mipmaps** checkbox (power-of-two only, generates the chain), then position, embedded palette (palette UI), hot spots table, text; `pivot`, `next_offset` and pads only with hidden fields. Confirmed (live, 2026-10-15) |
| Palette | `EacPalette` | Color Model select, `unk1` / `unk2` hex, grid of 256 swatches (tooltip `index: #hex`, click = native color picker, one change per color), + / delete for the last entry. Confirmed (live, 2026-10-15) |
| SHPI archive | `ShpiBlock` (generic archive UI) | Sidebar list titled `ShpiBlock`: headers entry (export / import folder = merge by file name, snackbar "Imported: N replaced, M added. Ignored: …" / lightning = Convert all images to 8Bit), items by 4-char name with hourglass until loaded, per-item edit (dialog: `post_offset_payload` hex + alias, max 4 chars) / up / down / delete, Add Item (type dialog EacImage / EacPalette / BytesBlock; new image = 4Bit 1×1, no name); **Import from disk** (archives whose items can be images: multi-select file dialog filtered to images, each file a new 32-bit image named by its first 4 characters, non-images skipped with a snackbar, the first new item selected, one undoable change). WWWW (FAM / CFM) adds one list column per level, titled `WwwwBlock`, items numbered. Every list (archives, chunk bundles, texture packs, sound banks) is as wide as its names, up to a third of the area; its right edge drags it wider or narrower (kept per nesting level for the session), a double click on the edge fits the names again. The hide button («) in a list's title row (sound banks: in the "Sounds · n" line) hides that list and the lists it is in; a small tab (») over the left edge of the editor shows the lists of the last hide again. A 3D editor's maximize toggle in a list editor hides the lists around it the same way and shows them again. Confirmed (live, 2026-10-15; list widths and maximize 2026-12-08, `AL1_001.FAM`, `P911.CFM`, `STREAML2RA.BUN`, `911_SW.BNK`, NFSU `350Z/TEXTURES.BIN`) |
| Font | `FfnFont` | Tabs **Chars** (paged glyph table, 100/200/500 per page, first / previous / next / last; "Find glyph" box takes a character, a code or a hex code (A, 65, 0x41, U+AC00) and selects the glyph; no move buttons, a changed code moves the glyph to its sorted place; remove in the last column on row hover), **Kernings** (same table: Left / Right Symbol, codes, Kerning; "Find pairs with" steps through the pairs with a glyph on either side), **Headers** (generic compound UI without bitmap / definitions / kernings, descriptions on hover; font-level serialize / deserialize icons), **Bitmap** (image editor; fits the atlas once the tab shows). Right column: **Char Preview** canvas (Chars tab only; red rect + 8 resize handles, green origin = `x - x_offset, y - y_offset`, blue advance handle = `x_advance` for 16-byte glyphs, `advance` otherwise; drag inside = move, drag empty = pan, wheel = 1.25x zoom, Fit button in its title bar, arrows move the rect 1 px and Shift+arrows resize it when the canvas has focus, readout of x / y / w / h / offset / advance at the bottom; selecting a row resets the view) and **Font Preview** (editable sample text rendered with glyphs + kerning, line height `ascent + descent`; presets Sample / A–Z / a–z / 0–9 / All in its title bar; a character without a glyph is a hatched box and is listed under the text; long lines scroll). Confirmed (live, 2026-10-16) |
| Targa image | `TargaImage` | — |
| ORIP geometry | `OripGeometry` | the **model editor** (`app-model-editor`, 3D, WebGL) filling the item's area: header tabs **3D** / **Data** (the generic fields), edit modes View / Vertices / Polygons, move / rotate, select through, shading modes, import / export (upload / download icons), sidebar and maximize toggles; viewport; sidebar Scene (mesh visibility) / Selection (transform, then the polygon properties: material, drawing bits, flags, texture coordinates on the bitmap, material fields) / TNFS car features; status bar with key hints. Confirmed (live, 2026-12-07, TNFS PC props) |
| ORIX geometry | `OrixGeometry` | the same model editor as ORIP; the polygon properties have the flags the PSX reads (no Textured / Colour key bits), an **Image** select for a polygon of a material with own images (`polygon_textures`), the material's Image otherwise, no Colour; no import. Saturn models (`TnfsSaturnOrixGeometry`): edit modes, the selected polygon's fields. Confirmed (live, 2026-12-07, TNFS PSX and Skyline Memorial props) |
| GEO geometry | `GeoGeometry` | the same model editor as ORIP (no maximize toggle for a GEO file of its own), with the LOD radio group in Scene and NFS2 car features on cars only (car colour, brake lights, wheel speed and steering; none on the track objects); the polygon properties: Texture (the QFS images), Frames, Two-sided / Flipped / Colour key, the texture with the corners where the export maps them (not editable), the fields. Confirmed (live, 2026-12-07, NFS2 props: `LOG.GEO`) |
| FCE geometry | `Fce3Geometry`, `Fce4Geometry` | the same model editor as ORIP (no maximize toggle for an FCE file of its own), with the LOD radio group in Scene (car parts; the cones' `ConeH` / `ConeM` / `ConeL`), linked files Textures folder and Texture pages (.art), the NFS3 / NFS4 car features on car models (`car*.fce`) only; edit modes Vertices / Polygons (select all takes the shown level of detail only), a toggle showing the vertex normals, the sidebar section Normals (X / Y / Z of the selected vertices in vertex mode, Auto normals of the selection or all), the polygon properties: Texture (the texture pages), Two-sided / Translucent / Matte / High chrome (FCE4: and Window / Front / Left / Back / Right window / Breaks away), the texture with the corners dragged or typed in texels (1/100 texel), the fields. Confirmed (live, 2026-12-07, NFS3 props: `CONE.FCE`, `COP4.FCE`; NFS4 props: `HayBale.fce`, `cone.fce`) |
| Linked files (panel) | blocks whose export or editor reads other files | `app-linked-files`: per linked file its label (tooltip: what is read, the path, automatic / picked), a select (Auto: the file found, the other files found, a picked file, None) and a file / folder dialog button; a "picked" mark, missing files in orange. In the model editor's sidebar as the first section "Linked files", over the track viewer, the image, audio and NFS5 data editors as a box. Hidden for a resource without linked files |
| CRP geometry | `CrpGeometry` | cars and the front end's rooms ("raC"): the same model editor as ORIP (no maximize toggle for a CRP file of its own), edit modes Vertices / Polygons (select all takes the shown level and frame), the normals toggle and section, the polygon properties: article, LOD, Material (of the triangle parts), the texture coordinates in texels, the fields; cars: the NFS5 car / driving / parts / lights / reflections / paint / damage / animation frames groups; rooms (`FEData/Models`): only "NFS5 front-end model" (level of detail, detail option, glares) and the Texture pages linked file. Tracks ("karT"): same track viewer as TRI (linked files Textures FSH, Collision files; chunk per road piece, no props panel, no edit modes). Confirmed (live, 2026-12-07, `dealer2a.crp`, `356_1.crp`, `monaco5.crp`) |
| EAGL model | `EaglModel` | NFS HP2 PC `.o` (cars in `car.viv`, actors `actors/*/Model<m>/model.o`, track compartments, sky): the same model editor as ORIP (no maximize toggle for an `.o` file of its own), edit modes Vertices / Polygons (a vertex is a place of a mesh: its vertex records move together), the normals toggle (a line per split normal) and section (not for a model whose vertices have none: track compartments), the polygon properties: mesh, shader, texture, the texture coordinates in texels; cars: the LOD radio group in Scene, "NFS6 car features" (lighting, reflection, road light level, skin, lights, wheels) and the linked files Skins / Car data / Environment map / Tracks folder; the other models: the Textures linked file only (actors: `Tex<n>.fsh` of the actor's `.adf`). The preview controls keep their values when the model reloads after an edit. Confirmed (live, 2026-12-07, `Tr00`, `Camera` actors, `911t/car.viv`, Parkland `comp01.o`) |
| Chunk bundle | `NfsuChunkBundle`, `Nfs6Ps2ChunkBundle` (`Nfs6Ps2ModelBundle`; the track bundles: under their track viewer, the car bundles have a viewer of their own), the NFS HP2 PS2 mesh pack `Nfs6Ps2SolidPack` (a chunk of a bundle: `GLOBAL/INGAMEB`'s race props and drivers, `FRONTEND/FRONTB`, the dashboards), the NFSU geometry pack `NfsuSolidPack` (NFSU `Global/INGAMEB.BUN`'s props, the sections of `Tracks/STREAML1R*.BUN`) | an archive of its chunks (the same layout as BIGF): "Chunk bundle" / "Bundle of models" / "Mesh pack · eLabInGame" first (the description, block actions; COMP / JDLZ chip for an `.LZC`), then "Chunks" (a pack: "Contents"), each labelled by the name in its header, known before it is opened ("eLabInGame", "INGAME", a mesh's "ROCKET"), with its kind and size ("Mesh pack · 47 KB"), else by its kind ("Collision volumes", "Car types table", "Mesh pack header"); padding chunks not listed; undecoded chunks only after "Show n undecoded" in the list header ("Undecoded chunk", id and size; "Hide n undecoded"; the selection moves to the chunk before a hidden one); move up / down (past the hidden chunks) and remove, no rename or add; the first chunk with an editor of its own opens first (PS2 GLOBALB and NFSMW InGameA: the texture pack, INGAMEB: the props' mesh pack and in it its first mesh); a loaded chunk keeps its name. NFSU stream files list the chunks of each section by its name ("Z17 · Scenery of a section", "Z17 · Geometry pack"), a geometry pack its meshes by name ("ZPM_1109_FW_STARTFINGRAPHIC · Mesh descriptor"). Confirmed (live, 2026-12-07, `INGAMEB.BUN`, `GLOBALB.LZC`, `DRIVTEX.BIN`, NFSMW `InGameA.bun`, NFSU `Cars/240SX/TEXTURES.BIN`; 2026-12-08 NFSU `INGAMEB.BUN`, `STREAML1RA.BUN`) |
| NFSU mesh | `NfsuMeshDescriptorChunk` (an entry of a geometry pack's list) | the model editor drawn with the game's effects (texel x vertex colour x 2, alpha test / blending of the texture, both sides; roads with the sky mirrored; animated textures and scrolling move), edit modes Vertices / Polygons (a vertex is a place of the mesh; normals only for car / crowd meshes), the polygon properties: Material, Texture, Effect, Light material, Flags, the texture coordinates in texels; the linked files In-game textures, Global textures (each listed while it holds textures the mesh lacks), Race textures (optional). Confirmed (live, 2026-12-08, `INGAMEB.BUN`: ROADBLOCK_BARREL select all, move, a triangle's properties, a UV edit, undo; `STREAML1RA.BUN`: the start line, a road, a building with animated lights) |
| NFS HP2 PS2 mesh | `Nfs6Ps2Mesh` (an entry of a mesh pack's list) | the model editor with edit modes Vertices / Polygons (a vertex is a place of the mesh; in the narrow column of the two lists the toolbar shows icons only, the maximize toggle gives room), the normals toggle and section (drivers; props without normals have none), the polygon properties: draw group, Texture, Lighting, VU1 flags, the texture coordinates in texels; animated textures move (TRACK_HELICOPTER's rotor, the neon barriers); the one mesh: "NFS HP2 PS2 shading" (lighting Showroom / Scene, reflections, race materials), the linked files Global data, Driver textures, Car textures, Location textures (each listed while it holds textures the mesh lacks, or after a pick, so that it can be set back; Location textures: optional, "Auto: none", not counted as missing, a location 1 or 6 pack textures the shaking bushes). Confirmed (live, 2026-12-08, `INGAMEB.BUN`: ROCKET, DRIVER_COP01A: select all, move, auto normals, a triangle's properties, undo) |
| Texture pack | `NfsuTexturePack`, `Nfs6Ps2TexturePack` (a chunk of a bundle, car `TEXTURES.BIN`, `DRIVTEX.BIN`) | an image archive: "Texture pack · <name>" (block actions: the pack's PNG folder export), "Textures · n" listed by name with their size (names stored twice are listed twice), the selected texture in the image viewer as an SHPI image: Format ("DXT1", "8-bit, 256 colours · swizzled", "DXT3 · JDLZ compressed"...), Mipmaps, Size, the M0..Mn buttons, export to PNG and import of a PNG of its size into its format (mipmaps made again; another size refused with a message), undoable. Confirmed (live, 2026-12-08, `TEX11LOCATION.BIN`, NFSU and NFSU2 `Cars/240SX/TEXTURES.BIN`; the import by unit test: the GUI's file dialog is native) |
| TRI map | `TriMap` | 3D terrain view (WebGL) + **minimap** (2D spline path) + linked files panel "Track FAM" (Auto: `ETRACKFM/<track>_001.FAM`, the other `.FAM` files of the track, a file dialog for others) + road spline / AI info / terrain panels for the selected spline item + view-mode icon toolbar (home/orbit/wireframe/globe icons observed) + full generic-field data panel below (see above) |
| TRK map | `TrkMap` | same track viewer as TRI (linked files Textures QFS, Props and texture map COL, Road line textures) |
| FRD map | `FrdMap` | same track viewer as TRI (linked files Textures QFS, Props and road COL, Horizon settings HRZ) |
| Black Box track | `Nfs6Ps2TrackBundle` (NFS HP2 PS2 `TRACKS/TRACKB<track>.LZC`) | same track viewer as TRI (linked files Track / Location / Global / Driving textures, Track settings, the "Race objects" radio Forward / Backward, the animated textures moving: water, tunnel lights, neon barriers; chunks written as the camera reaches them; Scene: the overlays Track path branches, AI racing lines, Traffic lanes, Race route, Start grid and timing lines, Backward race grid and lines, Route points off the ground, Track's ground; edit mode Route as the NFSU world's: sidebar "Route of track n", Loop (circuit), Reverse (the backward race made the forward one), "Save as track…": a dialog of the location's circuits or point to point races, snackbar "Saved track n: TRACKBn.LZC, TEXnTRACK.BIN, TEXnLOCATION.BIN"; not checked live yet), under the viewport the chunk list of a chunk bundle instead of the fields (PS2: the mesh packs `eLabScenery0`..`eLabScenery99` first, their meshes in the model editor, then the sceneries "Section 11"..: header, instances, definitions with `min_pixel_sizes` / `facades`, the cull tree nodes). Confirmed (live, 2026-12-08, PS2 `TRACKB11.LZC`: FIRETRUCK_00, TRACK_HELICOPTER, Section 11) |
| Black Box world | `NfsuTrackBundle` (NFSU race `TRACKS/TRACKBnnnn.lzc`), `Nfsu2LocationBundle` (NFSU2 `TRACKS/L4R*.BUN`), `NfsmwLocationBundle` (NFSMW `TRACKS/L2RA.BUN`) | the track viewer as a world editor: sections streamed around the camera (its drivable section's visible list), the camera starting on a street, Scene: the overlays Roads (NFSU: Race route, Start grid and timing lines, Backward race grid and lines, Route points off the ground, Race's ground too) and Section boundaries, the levels of detail "As the game" or a slot; edit modes Sections / Objects (click an object) and, for an NFSU race, Route (points shown through the scene; double-click the ground: a point added after the selected one, snapped to a road; Delete / X removes the selected points; sidebar "Route of race n": points and length, Loop (circuit), Snap new points to the roads, Reverse, Start here, Delete, the points off the race's ground, "Save as race…": a dialog of the city's circuits or sprints, an existing race overwritten after a second click, snackbar "Saved race n: TRACKBn.lzc, TEXnTRACK.BIN"), the area a section (kind, objects, node, visible list, its streaming record), linked files Streamed sections and the texture packs. Confirmed (live, 2026-12-10, NFSU `TRACKB1001.lzc`, `TRACKB1201.lzc`, `TRACKB1099.lzc`; the Route mode and Save as race on a copy of `TRACKB1001.lzc`) |
| EACS audio | `EacsAudioFile` | single audio clip playback, presumably |
| Soundbank | `SoundBank` | multi-clip container |
| Archive | `ArchiveBlock` (generic, non-`Wwww`) | directory-like item list; has its own item-type/edit dialogs (`archive-delegate-item-type.dialog`, `archive-item-edit.dialog`) — **Unknown**: not exercised live |

**Unimplemented-UI fallback**: if a block's `block_class_mro` chain matches nothing in the map, the
editor shows the error *"UI not implemented for A → B → C"* instead of the resource. Confirmed
(code) only; did not encounter live (all files opened during this pass had a working viewer).

## Converter dialog (`app-converter`, Tools → Converter to common formats) — Confirmed (live)

Modal, `disableClose: true` (only closable via its own Cancel/close, not backdrop click — matches
observed behavior). Fields:
- **Input Directory/File*** (required, text input + Browse → directory/file picker). Accepts
  manual typing, not just Browse — Confirmed (live).
- **Output Directory*** (required, same). Confirmed (live).
- **Conversion preset** select (first row, above the paths): "No preset" (the default paths and settings,
  `[Conversion]` section) plus the user-defined presets (`[Conversion: <name>]` sections), with a hint showing the
  matching `--preset` CLI argument. Every field below, paths included, belongs to the selected preset.
  **New preset** swaps the row for a name field (validated while typing: letters, digits, spaces, `-`, `_`, `.`,
  unique case-insensitively, not "No preset"; Enter creates, Escape cancels); the new preset copies the shown values,
  gets selected and the settings panel expands. The **delete** icon (only with a preset selected) removes it, falls back
  to "No preset" and offers **Undo** in a snackbar. The selected preset is remembered (`selected_preset` in
  `[Conversion]`). Confirmed (live, 2026-10-09).
- **Conversion Settings** (collapsible `mat-expansion-panel`, its description names the selected preset)
  containing: `multiprocess_processes_count`, and per-domain checkboxes — Images (save positions /
  palettes / mipmaps / embedded palette / texts), Maps (save as chunked / spherical skybox texture /
  add props to obj, number field TNFS chunks per file), Geometry (save OBJ / save
  BLEND / export to gg-web-engine). Not expanded/inspected field-by-field this pass — Unknown
  defaults beyond what `converter.component.ts`'s form group shows in code (`maps__save_spherical_skybox_texture`
  and `geometry__save_obj`/`geometry__save_blend` default **on**; everything else defaults **off**).
  Every change, paths included, is saved right away (300 ms debounce) to the selected preset.
- On load, **Blender is tested automatically** (`testBlenderExecutable`); if it's not working,
  `save_blend` and `export_to_gg_web_engine` are programmatically **disabled** (not just
  unchecked) — Confirmed (code); the disabling itself wasn't visually verified this pass (form was
  filled and submitted without expanding the settings panel).
- **Convert Files** button: disabled until both required paths are filled; on click, calls
  `convert_files` and shows a progress bar (`api.conversionProgress$`) while `isConverting`.
  Confirmed (code) for the button-enable logic; **the actual convert action currently throws
  server-side in the dev-mode environment this was tested in** — see `KNOWN_ISSUES.md` for the
  confirmed bug and its scope. On success (per code, not observed working end-to-end this pass):
  snackbar "Conversion completed successfully!" with an "Open Directory" action, and the output
  directory auto-opens in the OS file manager.
- **Cancel** closes the dialog with no side effects.
- Static "About Conversion" help text below the form, always visible.
- A **⚙ (settings)** shortcut inside the dialog reopens the **Config dialog** on top of it
  (`openConfigDialog`) — Confirmed (code), not clicked this pass.

## Config dialog (`app-config`, Tools → System Configuration) — Confirmed (live)

Modal. Fields: **Blender Executable Path** (text + Auto-detect + Test), **FFmpeg Executable Path**
(same), **Capture Blender Log** checkbox. Auto-detect fills the field from a backend probe and
shows a result message; Test runs the currently-typed path and shows success/failure inline.
**Save** persists via `patchGeneralConfig` and closes; **Cancel** discards. Confirmed (live):
default field values were the bare command names `blender` / `ffmpeg` (PATH-relative, no absolute
path) in an environment where neither is installed.

## New File dialog (`app-new-file.dialog`, File → New...) — Confirmed (live, 2026-11-21)

Lets the user pick a format to start a blank file from (the 52 formats of `library/new_files.py`, `newFileFormats`: files
the games have on disk, no archive items; TNFS PC "Car model (CFM)" and "Track textures and props (FAM)" are wwww
archives with their items, ready for an OBJ import into each model / textures).
Left pane: a "Search all games" field and the games with their format counts (TNFS PC, 3DO, PlayStation, Over Drivin'
GT-R, NFS 2 / 2 SE, NFS 3, NFS 4, NFS 5, NFS 6 PC, NFSU / U2 / Most Wanted); it opens at the game picked last (general
setting `new_file_game`). Right pane: the picked game's formats in sections (Cars, Tracks, Images and fonts, Audio,
Archives, Game data) with icon, name and default file name; a format of several games (FSH, FFN, VIV...) is listed in
each. Typing in the search lists matching formats of every game, with their games; picking a game clears it. Under the
list: the selected format's description, the folder it must be saved in (if any) and the games using it. Double click
or Enter creates. **Create…** opens a save-file dialog seeded with the format's file name, then calls `createNewFile`,
which opens the new file. A path the loader would not recognise the file at (e.g. `car.ini` outside a `Cars/<car>/`
folder) gets an error dialog and nothing is written. Cancelling returns nothing.

## Run Custom Action dialog (`app-run-custom-action.dialog`) — Confirmed (code), not exercised live

Dynamically built reactive form, one control per `CustomActionArgument` the invoked action
declares. Arg types: `number` (numeric-pattern validated), `string`, `bool` (checkbox, default
`false`), `enum_string` (choices list), `file_output` (text field + a "browse" button that opens a
save dialog, pre-seeded with a filename hint derived from the resource's id path). Supports
**conditional fields** via `visible_when: {arg, value}` — a hidden conditional field is excluded
from validation entirely while hidden, so the form can be valid even with a "required" field not
yet visible. Submit closes with the merged arg values; Cancel returns nothing to the caller
(`CustomActionService.runCustomAction` treats a falsy dialog result as "user cancelled" and does
not call the backend).

## Other dialogs — Confirmed (code), not exercised live

- **Confirm dialog** (`confirm.dialog`) — generic yes/no, used wherever the app needs a
  confirmation (exact trigger sites not enumerated this pass — grep `dialog.open(ConfirmDialogComponent` for callers before assuming one exists for a given action).
- **Error dialog** (`error.dialog`) — generic error surface; distinct from the inline
  "resourceError" state the editor shows for a file that failed to parse (that's rendered inline in
  the editor pane, not as a dialog — Confirmed (code) from `EditorComponent.resourceError`).
- **Archive item dialogs** (`archive-delegate-item-type.dialog`, `archive-item-edit.dialog`) —
  used by the generic Archive viewer when adding/editing an item whose concrete type must be
  chosen or whose fields must be edited outside the main tree. Unknown trigger flow; not reached
  this pass (no plain `ArchiveBlock` file was opened — only the `Wwww`-flavoured archives seen
  render via the bespoke geometry/map/image viewers of their contents instead of the generic
  archive item list).

## Known interaction quirks worth remembering when testing

- **Menu items must be clicked by re-querying position/ref right before the click** — a coordinate
  captured from an earlier screenshot can be a few pixels stale once Angular Material re-measures
  a menu (observed a mis-click landing on the still-open parent menu instead of its item).
  Prefer `find` + click-by-ref, or click immediately after the screenshot that shows the target.
- **A resource with an active WebGL viewer (any 3D map/geometry) can wedge the browser tab's
  screenshot capture** even after navigating away within the same tab — see
  `KNOWN_ISSUES.md`. Textual introspection (`get_page_text`, `read_page`, `find`,
  `javascript_tool`) kept working throughout; only `computer` screenshot capture hung. Open a
  fresh tab rather than fighting a wedged one.
