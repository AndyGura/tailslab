---
name: nfs5-formats
description: "Use when working on NFS5 Porsche Unleashed files: the sky (`Sky/<track>.fsh` + `.txt` + `.bin`), car data (`.sim`, `.ais`, `nfs5.prt`, `nfs5.car`, career and AI files), CRP cars (mesh names, `nfs5Car` meta, damage, materials, `Nfs5CarMeshController`), the front end's 3D rooms (`FEData/Models/*.crp`), CRP vertex / triangle / normal editing and CRP tracks (parts, file layout, road network, chunks, `track_layout.json`, `articles.json`, lights and their flares, the sound sources of the `.scn` audio scene, the racing lines `.lsp`, the track editor and `Nfs5TrackMapEntity`). Readers in Porsche.exe, GUI editors, the names nfs-web reads."
---

# NFS5 Porsche Unleashed: sky, car data, CRP cars and tracks

> Keep this file in sync with the codebase: if something here is wrong, stale, or missing, fix it
> as part of your change. Describe only the current state, dry and reference-like — never
> change-log prose ("used to be X", "was migrated", "no longer exists"). If something's gone,
> remove its mention instead of noting its removal.

Related skills: `track-viewer-and-3d-export` (CRP track levels of detail, vertex colours), `eac-images-and-audio`
(SHPI mipmaps, BNKl banks, music).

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
  `nfs5.prt` for names as the blocks' linked files (`NFS5_CARS_FILE`, `NFS5_PARTS_FILE` in
  `resources/eac/car_specs.py`: next to the opened file, another one picked in the editor's linked files panel;
  `nfs5-files.ts`: `linkedNfs5File` + `retrieve_value`), the `.sim` / `.ais` with `find_files`, and link to the
  other files (`.sim`, `.ais`, a car, a part) by opening them (`nfs5PendingSelection` picks the record shown; off
  with unsaved changes). Their derived values follow the field descriptions: keep the two in sync.
- CRP cars (`CrpGeometrySerializer`, `serializers/misc/nfs5_car_model.py`; Porsche.exe R3DCar / R3DCarLOD, nfs-web
  `decomp/nfs5/port-work/car-render/`): mesh names `<article>_a<article index>_LOD<lod>_ai<frame>[_<texture>]
  [_damaged]` (the index: article names repeat). `nfs5Car` in the `.meta` and the OBJ's `_extra.json`
  (`nfs5_car_model_info`): per article the base part's car data (geometry slot and value, draw order, wheel, pivot,
  frames, animation, draw flags, glare light, in-car flags), its levels, `rt` transformations by level (16 floats,
  CRP axes, row vectors) and light glares (effect type 5, `type`: the `glare_type` byte); the `.tpg` styles (slots,
  texture slots + 60), header keys
  (driver camera, door axis, hood / trunk / headlight / moving spoiler extents), `[damagezones]`, pages (size,
  format); `packages.ini` paint bands. GLB: the meshes of the first frame without damage carry the morph targets
  `damaged` (the damaged `vt` offsets) and `frame<n>`, and the byte attribute `_NFS5_DAMAGE_ZONE` (the `zd` zone,
  255 none); the OBJ keeps the frame and `_damaged` meshes and has `nfs5DamageZones` (zone per face corner). Every
  car mesh has the game's normals (the `mn` part of the level's first frame, turned by `rt`: OBJ `vn`, GLB
  `_GAME_NORMAL`) and the byte attribute `_NFS5_MATERIAL` (the `tm` index; the corners of two materials are vertices
  of their own, told apart in the GLB by its triangles; OBJ `nfs5Materials` per face corner); `nfs5Car.materials`
  (format 2) holds each material's render method (`desc`, the `htMR` part: `nfs5_render_method`) and its reflection
  layers (`nfs5_car_material`: the specular texture and sky map layers' parameter and pass caps masks). The textures
  are in `assets/` (`NFS5_MODEL_TEXTURES_FOLDER`; a track's export keeps `textures/`): the pages the MTL names
  (`page_<n>[_alpha].png`), the images of the CRP's FSH parts (`assets/<FSH part idx>/`, the SHPI export), the copies
  of `carcmn.fsh`'s specular textures (`assets/specular/`, `_extra.json` `nfs5SpecularTextures`) for the preview's game
  reflections and of the glare textures of `GameData/Render/common.fsh` (linked file `NFS5_GLARE_TEXTURES_FILE`, cars
  and front-end models: `CARG`, `SPIK`, `GLNT`, `FEGL` as `assets/glare/<name>.png`, `nfs5GlareTextures`). The texture pages are the race's (`nfs5_race_slots`: style 1, driver 0, roof up, day, no race
  number; each image by its `nfs5_image_rule` (`[file<N>.<alias>]`: slots, `frontend`, `night`, `testdrive`;
  R3DCar_IsImageUsed 0x439c60, `nfs5_image_rule_passes`), file order with a later image replacing the texels under
  it, `mirror` copies, the `global=` files of CarModel/); their alpha stays the paint band code (`nfs5_paint_band`),
  `alpha_mode opaque` but on wheels and windows (a car's materials unlit, linear mipmapped, as nfs-web draws them:
  `Scene.unlit`; the front-end rooms and tracks stay lit; `Nfs5CarMeshController` alpha tests the pages itself). `nfs5Car.pageLayers` (format 3, with the `.tpg`:
  `_write_page_layers`) lists every image of each page with its rule; `assets/page_layers.bin.gz` holds their
  texels (RGBA, gzip: about 450 KB a car, most of it the driver's suit and head pages).
  `Nfs5CarMeshController` (nfs-three-lib) draws a car by the race's rules, or the front end's (`frontEnd`, 0x65b928:
  R3DCar_SetupGeometry 0x43ae50 keeps the style's slot 37, the animated convertible top `Cabrio*` of animation 1, sets
  slots 41 (`CabrioUp` / `CabrioDown`) and 6 to 0 and no driver; `nfs5GeometrySlots`): articles by slot, level and
  view, pivots, animations, dents by zone, the pages composed again for the slots, the front end flag and the time of day
  (`setPageTexels`, `nfs5PageLayersDrawn` / `nfs5ComposePage`: the style, driver, convertible top and parts change the
  images, as a model loaded with them), every page alpha tested as R3DCarLOD_Draw 0x43c830 does (`NFS5_ALPHA_REF`:
  alpha above 10, `nfs5PageAlpha`: a 1555 page's alpha 0 texels cut out), the draw order (renderOrder, a later order
  pulled forward by its rank in polygon offset units, factor 0: a slope factor pulls faces seen edge on, the tyres
  and wheel wells, through the body), the lights' glares, those of the first level (the glare articles' only one)
  whatever the level of detail and view (R3DObject_DrawObject 0x4432b0 after the levels), as the game's sprites (0x43cdd0,
  `glareSpriteInShader`: facing the camera, strength = facing x intensity (`nfs5GlareStrength`, the facing types of
  `NFS5_GLARE_TYPES`), the glow and source textures (`glareTextures`), additive, depth biased about 0.61 m x strength
  towards the camera (`nfs5GlareDepth`)), the paint tinted in the fragment shader, the specular pass
  (`reflectionTextures`: carcmn.fsh SPC1..3 sphere mapped by the view-space game normal; none: the scene's sky
  dimmed to the game's, `nfs5SkySpecularAlpha`; `carChrome`; the rules in `nfs5-car-parts.ts`). nfs-web reads the names,
  `nfs5Car`, the targets and the attribute: keep them stable, bump `NFS5_CAR_MODEL_FORMAT_VERSION` when they change.
  The GUI (`CrpGeometryBlockUiComponent`) loads the page texels and the glare textures of the export, names the
  variants of the slots by the articles and images each value draws ("NFS5 part variants", `slotChoices`), gives the
  outliner the articles drawn (`meshDrawRule`: `isShown`, `setHiddenMeshes`: a mesh's `visible` is the car's rules and
  the outliner's together) and plays the animation frames (sliders with `playStep`); its controls are in two tabs (`customControlTabs`): Showroom (the front
  end flag: the convertible top's animation, doors (`setDoorOpen`: open 0..1 = 0.15 turns, the right door's
  negative, FUN_004c0520), hood, trunk, moving spoiler; the most detailed level only, the front end's `lod` 0) and Race
  (driver, view, level of detail by distance with a replay switch, driving, lights, damage, a night track's images), the
  state of the other tab back at rest on a switch. The race's levels (0x439f90, `nfs5RaceLodRange`): `lod` from table
  0x5cd5b8 by the car detail (low / medium 3, high 2; a replay one more detailed at medium / high), the distance adding
  up to 6 (5 at high detail): a racing car never draws the front end's `lod` 0 nor, outside replays, `lod` 1 (the
  tiny car cheat's antenna `Ant`, slot 58 value 1, has CRP levels 3 and 4 only: `lod` 2 and 3, 2..4 on the 356_1 and
  935, none on the GT1); traffic cars (car flag 0x10) start from 0 (not offered: no file tells a traffic car). SKIPPED: the night
  flares on the road (0x43d4f0) and the sun's lens flare of a glare (0x451d60).
- Front-end models (`FEData/Models/*.crp`: `dealer2a`..`c`, `factory`, `garage`, `victory`, `track`, `trackwall`;
  `is_nfs5_front_end_model`): the 3D rooms of the menus, " raC" CRPs with a `.tpg` as the cars. Porsche.exe loads them
  through the car model code (FUN_004d1160 kind 2: R3DCar_Construct, the CRP from the front end's models folder, path
  global 0x65b34c; cars are kind 0 from CarModel, 0x65b300), every light on (R3DCar_SetLightOn for lights 0..19), no
  paint colours (-1), stripe package 0. Their materials have no reflection layers (`CarInt`, `CarExt`, `CarIntShd`), no
  frames, no damage, levels 1 and 2. The export is the cars' (`nfs5Car`); of the linked files only the `.tpg` and the
  glare textures apply to them (the stripe packages, the global files and `carcmn.fsh` are cars' only), no
  `assets/specular/`. The GUI draws them with `Nfs5CarMeshController` (`setAllLightsOn`, `frontEnd`) at the most detailed level only, as the
  front end does (0x439f90 keeps `lod` 0 while 0x65b928 is set; the car detail changes nothing of them), and offers the
  glares only.
- "Edit texture" (`CrpMeshSpatialEditable.mesh_polygon_textures`): a track's triangle material names an image of the
  track's FSH (`NFS5_TRACK_TEXTURES`, by the 4-char `tex_page_index`; a prop: its article's triangles, a terrain vertex
  the triangles at it, a terrain polygon its part's, `Nfs5TrackSpatialEditable.spatial_textures`); a car's texture page
  is composed when drawn: shown as missing.
- Editing (`CrpGeometryBlockUiComponent` in the model editor, skill `track-viewer-and-3d-export`; cars and front-end
  models): `CrpGeometry` is a `CrpMeshSpatialEditable` (`resources/eac/geometries/nfs5.py`): the vertices of every
  `vt` part without damage (each level and animation frame) through the article's `rt` of the level
  (`crp_transform_point`, every `rt` of the game is affine), axes x, z, y as the export; the triangles of the `pr`
  parts as the export's faces (`_CrpMeshLayout`, built once per loaded file and structure of its parts: an import adds
  and removes parts, checked again when `ChangeExecutor.revision` moved); handle parts `<article>/<level>/<frame>`
  (`meshPartFunc` of the component, the damaged copies hold none); the `mn` normals of the levels' first frame through
  `rt` (`crp_transform_normals`; the other frames have none of their own, the export gives them the first frame's); a
  move or normal is stored back through the inverse (`crp_inverse_transform_point` / `_normal`); a move of a first
  frame's vertex also sets the `n$` planes of the triangles on it (not of a level whose planes are all zeros) and the
  level's sphere when the vertex leaves it (`_level_values`). Polygon handles carry
  their corners' `uv` items (`mesh_polygon_uvs`, shared by other triangles' corners or not).
  `CrpPolygonPropertiesComponent` (`crp-polygon-properties/`): the article and level, the material of the triangle
  parts of the selection (a `pr` part has one: every triangle of it takes a new one; options named by
  `nfs5MaterialTextures` of the export's extra JSON, material index -> texture), the texture coordinates of one
  triangle in texels (V from the top). Dummies (the edit kind `dummy`): the light glares (effect parts of type 5, the
  export's `glares`) through their article's `rt` of level 1 (none: as stored), ids `<article>/<glare of the
  article>`, a mirrored glare's copy following; the sprites follow a drag (`Nfs5CarMeshController.moveDummy`). The
  model editor gets the model kinds of the schema (`vertex`, `polygon`, `dummy`), the track viewer the others
  (`MODEL_EDIT_KINDS` of the component).
- In the CRP, the track parts `DmiS` / `TmiS` (road spline slices and sections; a slice's lanes, lane bits and widths
  as the AI reads them), `esaB` (`CrpBasePart`: flags, bounds, object tag, levels of detail) and `fd` (colours of the
  triangle corners, by the `fd` rows of the `pr` parts, `idx` = the rows' `level_index`) are parsed. The track export
  gives the corners these colours (RGBA / 255; corners of other colours are vertices of their own), its whole-track
  mesh names are the cars' `<article>_a<article index>_LOD<lod>_ai0[_<texture>]` (article names repeat: `OBJECT01`);
  the chunked export's (chunks, templates, race objects) have a mesh per `tm` material, `..._m<material>_<texture>`
  (`_build_article_meshes` `split_materials`, `crp_mesh_material`; frontend `nfs5MeshMaterial`).
- CRP car parts: `zd` (`CrpDamageZonesPart`: the damage zone of each vertex of the `vt` part of the same index), the
  base part's car bytes (`CrpBasePartData` `tag` = slot, value, order, id; `car_*` fields, `light`), `n$`
  (`CullingPart`: a plane per triangle of the level's `pr` parts, `crp_triangle_plane`: the unit normal of
  (c - a) x (b - a) and normal . a, (0, 1, 0) and a.y without area; all zeros on the animated articles: every record
  of the 63 car and front-end CRPs is one or the other within 1e-5) and the `pr` parts' `unk_floats` (a sphere
  holding the level's `vt` vertices, `crp_bounding_sphere`).
- Import (`CrpGeometrySerializer.deserialize`, `serializers/misc/nfs5_car_import.py`, cars and front-end models; a
  track's refused): the GUI's Export (the OBJ added to the preset's formats) then Import of the folder. The export as
  it is now is made again and every file of the folder compared with it: an unchanged folder changes nothing (the
  CRP byte for byte), values within a 3D editor's rounding (1e-5, normals 1e-4) count as unchanged. OBJ objects by
  name (`mesh_key`); a level whose objects keep their faces changes in place (vertices of every frame, normals, UVs,
  dents of the `_damaged` objects as offsets, zones of `nfs5DamageZones`; planes and sphere follow), another is made
  again (`_LevelBuilder`: vertices by position and normal (without an OBJ normal: the mean of its triangles' over the
  level, one for its copies), `pr` parts by material within 256 vertices / UVs each, the
  material by `nfs5Materials` or the object's most used, frames / dents / zones from matching objects else the
  nearest old vertex (where it was: in the new `rt`'s space when the same import changes it); a part's info byte `unk0` its template's with the level in bits 3..6, as on every level part of
  the game files). `nfs5Car`: article base values, name, `transforms` (the pivot; meshes stay), glares (effect
  parts), materials (`method`, `page`, reflection `param`); `header`, `damageZones`, `styles`, `pages` into the `.tpg`
  and `packages` into `packages.ini` (`import_tpg`, `import_packages`); `assets/` images into the FSH parts, page
  texels into the image the race draws there (`CrpGeometrySerializer.page_sources`, a global file's too; an image or
  page saved without alpha, or with every texel opaque where the export's is not, keeps its alpha, the paint bands:
  `_alpha_edited`),
  `specular/` into carcmn.fsh, `glare/` into common.fsh (`TextureImport`, the SHPI import). Other files changed are
  `deserialize_related`: the GUI opens each in a tab, one undoable change. Tests: `test/serializers/
  test_nfs5_car_import.py` (`test/samples/356b.crp` with `test/samples/nfs5/356b.tpg`, `packages.ini`).
- `.tpg` and `packages.ini` (`resources/eac/nfs5_ini.py`, `Nfs5TexturePages`, `Nfs5StripePackages`: typed `IniFile`s
  read with Porsche.exe's reader, `parse_porsche_ini` of `resources/eac/ini.py`: case-sensitive names, the first key
  of a name wins, `;` ends a value, 100 keys a section; all 48 game `.tpg` and `packages.ini` write back byte-exact).
  Not read by Porsche.exe: `[damagezones]`, `numstyles`, the header's `file<N>`. The export (and through it the
  import's baseline and `page_sources`) reads them as the files are in their tabs, unsaved changes too
  (`CrpGeometrySerializer._read_ini`: `require_resource` of the linked file, its text looked up by `IniLookup` with
  Porsche.exe's rules; `nfs5_car_tpg_info`, `nfs5_car_packages`: a missing package count is 1); a repeated section
  is read from its first copy (993's `[damagezones]`).
- CRP layout (`CrpGeometry`): 16-byte chunks (header, articles, common parts, parts; parts picked by identifier,
  `MagicDispatchBlock`), then the part data at each part's `offset` / `len`: 16-byte aligned, in no fixed order, some at
  4 KB boundaries, zeros between, the file padded to 4 KB. `write` lays the data out again in the order of the offsets
  read (data read at a 4 KB boundary starts at one again; a part writes `len` bytes, the materials and effects read
  past a shorter one): all 63 game CRPs and `test/samples/356b.crp` write back byte-exact. The parts written are the
  articles' (`with_article_parts`: one article after another, `num_parts` / `local_offset` counted, as every game file
  has them), so an edit adds or removes an article's parts (the import's `lay_out_parts`: the data in its order, at
  its 4 KB boundaries); an article's parts are sorted by chunk id (the game's
  binary search; `part_id` of the import). The array parts share their fields through `crp_array_part_fields`.
- CRP `pr` parts (`TrianglePartData`): the info row blocks are picked by `row_type` (`vt`, `nm`, `uv`, `fd`, `n$`),
  not by position; one index table per index row (`index_table`, `uv_index_table`), and a row's `index_stream` picks
  the table its indices come from, 0xffff = consecutive (`crp_stream_indices` in `resources/eac/geometries/nfs5.py`,
  as Porsche.exe 0x5a0bc0; 1233 parts have no index rows). `crp_primitive_triangles` turns the primitives into
  triangles: lists as they are, strips with every second triangle reversed (Direct3D order, agrees with the shared
  edges of the neighbouring lists), quads 0 1 2 + 0 2 3 (as the collision splits them); triangles repeating a vertex
  are dropped. A track's animated articles have a `vt` part per frame (`ai<n>`): its export keeps `ai0` only.
- Road network (`serializers/misc/nfs5_road_network.py`, port of Porsche.exe 0x480140..0x481910): `DmiS` slices cut
  into sections by the `TmiS` counts, split where another section ends within 16 m, section ends within 16 m joined
  into junctions (as many as the `.jnc` records on every track); the race route is the longest walk from junction 0
  (the game's race length / progress), a circuit when it comes back to junction 0 (Monaco, skidpad). The track
  viewer's chunked export (`_serialize_track_chunks`, `serialize_chunks`) writes it to `track_layout.json`
  (`_write_track_layout`): `route` (the route's slices: `position`, heading of `forward`, `slice` (its `DmiS` index),
  `chunk`: the minimap spline and the area's road points), `closed`, `roads` (every other section between its junction
  centres, as the game's HUD map 0x432230 links them), `sections` ([first, last] slice), `article_chunks` (the chunk of
  every article, null for a template); the chunks (`chunks`) are the terrain streaming (`nfs5_track_chunks`,
  `serializers/misc/nfs5_track_chunks.py`, made of the articles' spheres and the spline only, not their vertices: cheap
  enough for every editor call): the RD road pieces of the race route in driving order (`nfs5_chunk_road_pieces`:
  articles `RD<number> (<section> ...)` whose sphere centre (Base `centre`, through the article's placing `rt`) is
  within 16 m of a route slice, whatever their section: a race drives through several; a chain along the route,
  closed on a circuit, starting with the first piece of the section with the most pieces there), each at the mean of
  its articles' centres. An article goes with the road piece of its section it is numbered in when that is a chunk,
  else with the nearest chunk; a slice with the chunk nearest to it. The game has no such unit: Porsche.exe keeps the whole track and draws each article by its own sphere (Base
  `centre` / `radius`) each frame (0x47f890: a quadtree over the articles, the view, the occluder lines of the CRP
  part " siV", the far distance of the camera's slice from `<track>_forward.key` / `_backwards.key`, 600 m at most;
  each level of detail up to its `draw_distance`), never reading the article names. Chunk meshes:
  `terrain_chunk_<i>_<j>[_lod<level>]_m<material>_<texture>`. Next to each chunk's files, `terrain_chunk_<i>.articles.json`
  (`format_version` 1, `meshes`: mesh name -> `article` index and `name`) names the CRP article of every mesh: nfs-web
  tells a track's closures (`GUARDRAIL1B03`, `SAWHORSE_RIGID14`, `R_ARROW38`...) from the rest by it. Keep it in step
  with the mesh names.
- Lights and sound sources of a track (the chunks' dummies, `_track_chunk_dummies`, in both exports): a light is an
  effect part of type 2 of an article but a template (`nfs5_track_lights`: lamp posts, building lights, flashers, the
  arrows of the bends), 44 bytes: the type, the position (an instance's in its `rt` frame), the up vector and the tag
  of its flare in `GameData/Render/flare.dat` (records of 0x8c bytes: the tag, the texture `GLAR`, colours, sizes,
  blink times; read by 0x4522b0), which the effect data reads as `unk2` (`nfs5_light_flare`: the bytes reversed:
  `stry`, `strg` street lights, `tunb` tunnel, `lmpy`, `bldy` building, `wrna` warning, `arwa`..`arwe` the arrows,
  `helw` helicopter); 0x450de0 queues a drawn article's effect parts by distance (0x466b60, every level of every light
  article draws them), 0x450d10 draws type 2 with 0x451940: the flare of its tag (`flare.dat`, the typed
  `Nfs5Flares` / `Nfs5Flare`, read by 0x4522b0, linked file `NFS5_TRACK_FLARES`: tag, two layers of an image of
  `common.fsh` (`GLAR`, `SPIK`, `BLUR`; `null` none) with a colour 0xAARRGGBB and a side in 0.1 m, flags, blinking
  phase / on / off in 64 Hz sim ticks), day and night: per layer a square facing the camera (its right and up,
  0x44f6e0) of that side, texel x colour, the render state block (1, 2, 1, 0, bias, -1) of 0x451490
  (EaglRenderState_Apply 0x540660: alpha blending, additive, no culling) and z writes off (state 0x39), a depth bias of
  near x far / (far - near) x -250000 / d^2 / 32768 (state 0x18: 1 / z' = 1 / z + 7.63 / d^2); flags 4 (every record)
  turn it about the view axis by 120 x facing + 3.6 x distance degrees (facing: the effect's `width`, the light's
  direction, against the camera's back axis), 1 / 2 / 0x20 / 0x40 the alpha / size by the facing, 8 a random flicker
  and the fog a fade to 300 m (0x4515f0); drawn while (phase + tick) % (on + off) <= on. Type 3 is a particle emitter
  (0x450980: hydrants, fountains, the exploding crate), type 4 on farmland's `Shadow` articles. A light dummy: `type`
  "light", `flare`, `direction` (the effect's `width` turned as the article, export axes), `article`, `light_ref`; the
  export writes `flares.json` (`nfs5_track_flares_json`: the flares the lights name, `layers` with `image`, `color`
  [r, g, b, a], `size` in metres) and their images `flares/<image>.png` (`_write_track_flares`, `common.fsh` of
  `NFS5_GLARE_TEXTURES_FILE`). The sound sources are the
  `AUDIO_ELEMENT`s of the track's audio scene (`Nfs5TrackScene`, `resources/eac/maps/nfs5.py`: a text block typing
  them, the rest of the text kept; the linked file `NFS5_TRACK_AUDIO_SCENE`, `<track>_audio.scn`, industrial's
  `industrial_aud.scn`): `Nfs5AudioElement` (reader 0x4ab6f0; mode, sound, volume, reach, full volume radius and
  intervals from 0x4aef30 / 0x4aeac0), each with the chunk nearest to it; a sound dummy: `type` "sound", the element's
  values, `sound_ref`. A sound is a bank of `GameData/Sounds/track.viv` (linked file `NFS5_TRACK_SOUNDS`; 0x4affd0:
  `nfs5_track_sound_banks`, the number `atoi` reads from a bank name's last 7 characters, a later bank of a number
  replacing an earlier one; every bank holds one sound): `CrpGeometrySerializer.serialize_preview_asset` "sound"
  exports it into "sounds/<sound>/" with "bank.json". `Nfs5TrackScene` also types the scene files' `GEOM_ELEMENT`s
  (versions 4, 5), `TRIGGER_ELEMENT`s (3..5) and `CAMERA_ELEMENT`s (4) by their readers (`_SCN_ELEMENTS`: the fields
  of each version, written over their words; every one of the 78 game files writes back byte-exact). The elements
  stay those of the text: a write of an element array of another length raises (no element is added or removed).
  `ai_line.json` / `ai_line_reverse.json` (`_write_track_ai_lines`): the racing lines `racer/work/<track>0.lsp` /
  `<track>1.lsp` (linked files `NFS5_TRACK_RACING_LINE`, `NFS5_TRACK_RACING_LINE_REVERSE`) along the sections, a point
  per slice at the slice's height (both files index the points by slice).
- Track editor (`resources/eac/maps/nfs5_spatial.py`, `Nfs5TrackSpatialEditable`, the first base of `CrpGeometry`;
  export space = CRP coordinates with y and z swapped): Props (`nfs5_track_props`: the articles with an object tag but
  the templates; an instance moves and turns by its `rt` parts, any other by its vertices (every level and frame, a
  damaged part's offsets turned only), its effects, its `pr` parts' spheres (`unk_floats`, holding their level's
  vertices on tracks as on cars) and its Base box and centre; turned around the vertical axis),
  Terrain (the vertices of the other articles, frame 0, handle `lods` its level, ids the model's `vertex` ids; the same
  corner of the articles whose sphere is near it moves along; the Base box and radius grow to hold it; several turn
  around their centre), Polygons (`terrain_polygon`, `polygons_of` Terrain, moved by their vertices: a primitive of a
  terrain article's `pr` part as the export draws it, a triangle of a list or strip, a quad of a quad list (its two
  triangles 0 1 2 and 0 2 3; the one left when the other repeats a vertex): `_terrain_polygons`; id the model's
  `polygon` id of its first triangle (`_CrpMeshLayout.polygons`), corners the Terrain handles' positions in the stored
  order (counter-clockwise in export space: the side D3DCULL_CCW draws; the export's triangles are their fan on all 15
  tracks), `two_sided` when its material's `cull` is 0 (`CrpGeometrySerializer.track_materials_shading`; no material
  of the game culls CW), `lods` its part's level, `data_path` its `pr` part (`properties.part_polygons`: the polygons
  of the part), `uvs` the items of the level's `uv` part (`shared`: used by another polygon)), Road (the
  `DmiS` slices: every slice of the game has its forward vector the unit direction to the next slice of its section
  (a section's last keeps its own) and its right vector square in x / z to the bisector of the previous slice's
  forward and its own (a section's first: its own), checked on all 15 tracks; a section whose last slice's forward
  points at its first slice is a loop, the first slice after the last: the skid pad's one section; a move makes them
  again, of the moved slice and its neighbours in its section), Lights (an
  instance's through its `rt`), Sounds, Triggers and Cameras (`Nfs5TrackSceneSpatialEditable`: the positions of the
  `AUDIO_ELEMENT`s of the audio scene, of the `TRIGGER_ELEMENT`s of the start file `<track>_fstart.scn` (linked file
  `NFS5_TRACK_START_SCENE`, the line's two ends along) and of the `CAMERA_ELEMENT`s of `<track>_cameras.scn`
  (`NFS5_TRACK_CAMERAS_SCENE`), written as `%f` over their words; icons in every mode), AI line / AI line (reversed) (`Nfs5RacingLineSpatialEditable` of `Nfs5AiRacingLine`: x and z of
  a point, the height the slice's). The linked files' kinds are edited through `spatial_edit_resource` (`track_id`);
  an edit of the scene or a `.lsp` file opens it in a tab of its own, saved from there (saving the CRP writes the CRP
  only). What the game reads besides the CRP follows the edits (`spatial_edit_resource` records the track's id,
  `_resource_id`, for its linked files), each a `ResourcePath` of the file, which opens in its own tab:
  - the wall edges of `<track>.edg` (linked file `NFS5_TRACK_WALL_EDGES`, the collision files folder's): the game's
    cache of the edges between a drivable and a not drivable face of the collision (0x488590; the collision's faces
    are the `vt` vertices of the first level of detail, first frame, as stored, 0x4750b0), every end of the game's
    files on such a vertex (all 15 tracks). A terrain or prop move (`_with_wall_edges`) moves the ends at the level 0
    vertices it moves (within 1 mm) by as much, but an end where a level 0 vertex the move leaves stays: that vertex's
    faces hold it (the edges at the props' vertices on alps, forest and castle are all the terrain's, at bushes and
    pillars on its vertices); an instance's (`rt`) faces stay at its template's, its edges too;
  - the racing lines (`_racing_line_values`): a road slice's points of `<track>0.lsp` / `1.lsp` move as much in x / z
    as the slice;
  - built when a race loads, nothing to follow: the collision's faces and objects (`nfs5_track_collision.py`). Not
    followed: the junction weights `<track>.jnc` (`NFS5_TRACK_JUNCTIONS`, read only with a record per junction of the
    spline: a road move changing the junctions makes the game drop them; the edit warnings say so, counting the records
    as they are in the file's tab), the occluder lines of the CRP part
    " siV", the far distances of `<track>_forward.key` / `_backwards.key` (per slice: no slice is added or removed);
    `.map` / `.dtx` are not parsed.
  The editor's export is `serialize_chunks` (a chunk's fingerprint:
  its position, the data of its articles (their `pr` parts' materials, `uv` parts) and sound sources, the materials).
  GUI (`frontend/.../track-map.block-ui/`):
  `nfs5-track.ts` (`NFS5_TRACK_ADAPTER`: the layout's road points carry their slice and chunk, the area is a route
  point; area shapes: the chunk's road between the edges, the slice, posts at the lane edges and the road edges; props
  of the area's chunk by `article_chunks`; overlays: the wall edges (`wall_edges.json`, `_write_track_wall_edges`,
  the `.edg` as edited, every call; off at first), the AI lines, the lanes' centres, the road edges),
  `Nfs5TrackAreaComponent` (the slice: lanes, lane widths, road edges, the AI lanes of `lane_bits` (lane k: bit 22 -
  k), vectors; its section and chunk; the racing lines' points with their offset across the slice),
  `Nfs5TrackSoundComponent` (a selected sound source's element: mode, sound, volume, reach, full volume radius,
  intervals, repeats; its bank's name, played, opened in track.viv's tab), `Nfs5TrackSceneElementComponent` (a selected
  trigger's type, length and line ends, a camera's field of view), `Nfs5PolygonPropertiesComponent`
  (`nfs5-polygon-properties/`, the adapter's `polygonComponent`: the selected terrain polygons' material, picked by its
  image (`CrpGeometrySerializer.area_textures` 'material': `tm` index -> the image the chunks load it with, of the
  texture archive the viewer exports), one change; a part has one material, every polygon of it takes a new one; the
  texture coordinates of one polygon in texels, V from the top; two-sided ones say so). A selected polygon's area is the
  route point nearest to its centre.
- How the track is drawn (Porsche.exe; nfs-web `decomp/nfs5/port-work/track-look/NOTES.md`): both chunked exports
  write `track_shading.json` (`_write_track_shading`, `serializers/misc/nfs5_track_shading.py`; `format_version` 1):
  `materials` (`tm` index -> `nfs5_track_material_shading`: the render method's `Rs` block of the groups of caps 0,
  EaglRenderState_Apply 0x540660: `blend` (THRASH 0xa = 2, SRCALPHA / INVSRCALPHA), `blend_mode`, `cull` (THRASH 2 =
  D3D CULLMODE: 0 none, 1 CCW, 2 CW), `z_bias` (THRASH 0x18: x 2^-15 of the screen z, S_ methods -3); `vertex_colors`
  (the method has the `df` layer: the `fd` colours; FullAmbient / FA_* draw white, `FA` 0x448c30), `uv_animation`
  ([mode, speed] of the `UV` layer 0x448cc0, ticks of the 128 Hz timer), `two_pass` (FakeSort's `F1` / `F2`)),
  `slices` (the `DmiS` centres) and `fog` (`nfs5_track_fog`: the keys of the sky settings, linked file
  `NFS5_TRACK_SKY` = `Sky/<track>.bin` next to the track: 0x30-byte records from 0x1A5C, FUN_0045a490; [] without), and
  `sky` (null without the `.fsh` / `.txt` next to the `.bin`): "sky/spherical.png" (`serialize_nfs5_sky`, written again
  when the three files change, `sky/sky_state.json`) with the dome / horizon heights its fog is measured on. Every
  texture stage is D3D MODULATE (THRASH 0x29 = 8, dx7z 0x600041aa: texel x diffuse, no 2X), alpha test GREATER 10.
  NOT DRAWN: FakeSort's second pass at the highest graphics setting (drawn once, blended with depth writes), the night
  tracks' (Industrial, Monaco) `NV` colours and lit-window group (caps 8), the `fd` alpha (375 vertices of 128; the
  OBJ has none), the sky's far plane (700).
  `Nfs5TrackMapEntity` (nfs-three-lib): the track's chunks drawn by `track_shading.json` (`nfs5-track-shading.ts`:
  `nfs5TrackMaterial` per material and texture: display-value texel x the OBJ's colour, the alpha test, blending by
  `blend_mode` (`nfs5TrackBlending`, Porsche.exe 0x540660: 0 SRCALPHA / INVSRCALPHA, 1 additive, 2 ZERO / INVSRCALPHA,
  3 DESTCOLOR / ZERO; every game track's material is 0) or opaque, `nfs5TrackSide` (CULL_CCW = three's FrontSide in the export's axes), polygon offset z_bias x 512, the UV
  shift `nfs5UvShift` each tick; textures filtered bilinearly with mipmaps; without the file the terrain materials),
  the EXP table fog of the road slice nearest to the camera in x / z (`nfs5NearestSlice`, `nfs5FogAt`: FUN_0045a560's
  keys around it, densities interpolated then cubed, colours in 16.16, exp(-density x eye depth) per pixel), the sky
  (`nfs5SkyMaterial`: the image on a sphere at the camera, drawn first without the depth test, fogged by the sky's keys
  at the eye depth of the horizon cylinder (radius 400) / dome in that direction, `nfs5SkyDistance`); "Scene": the
  game's sky or the viewer's, the fog, the flares. `lights()` / `sounds()` of the loaded chunks' dummies and
  `soundsInReach` (0x4aef30: the larger of |dx|, |dz| + 0.25 x the smaller, below the reach + 100 m) for a game's
  controller; the lights' flares drawn as 0x451940 (`Nfs5TrackPropsController`, `spawnNfs5Flares` of
  `nfs5-track-flares.ts`: the rules above, blinking by `TrackController.raceTime`; SKIPPED: the flicker of flags 8, the
  fog's fade, the rounding of the depth bias, the light's own phase of flags 0x10, the turn's sense not verified); the
  sounds are played by the GUI only.
- Templates and scene objects of the chunked export: the instance bundle's template articles (`track_templates`: Base
  flags 0x8000 with the `rt` part 0, i.e. level of detail, animation index and damage 0, as the collision builder
  looks it up) are not in the chunks. Each is a scene `template_<tag>` (`_a<article>` added for a repeated tag)
  pivoted at its `rt` position, listed in `track_layout.json` `templates` (`name`, `tag`, `article`, `position`,
  `rows`; the same as `template` in the scene's `.meta`, a `Scene.meta_extras` key). `track_layout.json`
  `scene_objects` (`forward` / `backward`) lists the GEOM_ELEMENTs of the race's scene files (`*.scn`, the start file
  `<track>_fstart.scn` / `_bstart.scn`): `template`, `article`, `tag`, `position`, `rows` (CRP coordinates, the scale
  in the rows; the game draws the template's stored vertices through them). In the game's files they are the finish
  banners `FNSH` only (flat checkered stripes across the road, texture `fini`), 2..5 a race, on the 9 point to point
  tracks and none on the Monaco circuits or the skidpad, none with a collision type.
- The track editor's race objects (`CrpGeometrySerializer._serialize_race_objects`, in `serialize_chunks`): per
  direction a scene `race_objects_<direction>` of every scene instance, each its template's level of detail 0 placed as
  the game does, v' = v rows + position of the stored vertices (the template's `rt` undone), pivoted at the centre of
  their box. `race_objects.json` (`format_version` 1, per direction the pivot `x`, `y`, `z`, CRP coordinates, and
  `objects`: `template`, `tag`, `position`; null without objects) is the viewer's "Race objects" choice in Scene
  (`raceObjectScenes`). Written again only when the template articles, the materials, the CRP file, `animdefs.txt`
  or the track's `.scn` files change (`race_objects_state.json`): building the collision worlds takes 0.2..1.3 s.
- Collision of the chunked export (`serializers/misc/nfs5_track_collision.py`, a function by function port of
  Porsche.exe's loader 0x4876e0 / 0x488090 walking the CRP bytes itself, compared with nfs-web's C port
  `world_build.c`): `terrain_chunk_<i>.collision.json` (`format_version` 1, nfs-web axes), each element in the chunk
  nearest to it: `vertices`, `faces`, `surfaces`, `edges`, `edge_flags`, `cylinders`, `cylinder_kinds`,
  `cylinder_articles`, `boxes`, `box_kinds`, `box_articles` (the object's article index, as in `articles.json`). Built
  from the files on disk (CRP, `<track>.edg`, `animdefs.txt`, the track's `*.scn`) for a forward race: a reversed
  one differs by scene objects only, which do not collide. Without `<track>.edg` there are no walls (a warning is
  logged; the game's edges from faces, 0x488590, are not ported); without `animdefs.txt`, or when the builder fails
  (the error is printed), the track is exported without collision files. Tests: `test/samples/nfs5_track/` (the skid
  pad's CRP and `.edg`, the game's `animdefs.txt`).
