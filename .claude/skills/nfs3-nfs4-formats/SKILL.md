---
name: nfs3-nfs4-formats
description: "Use when working on NFS3 Hot Pursuit / NFS4 High Stakes files: skies (`.HRZ`, `Tr.ini`, `sky.qfs`), FCE3 / FCE4 car models (mesh names, chrome, windows, damage morph targets), FCE3 / FCE4 props (the cones' levels of detail, `.art` texture pages) and FCE vertex / triangle / normal editing, `carp.txt` car physics, `fedata.<lang>` showroom data, NFS3 track data (`SIMHTS.DAT`, `SPEEDSF.BIN`, FRD vertex shading, `track_route.json`), NFS4 `Tr.frd` tracks (scale 1.3, shortcuts, `heights.sim`, `spdFA.bin`). Readers in nfs3.exe / nfs4.exe, GUI editors, the names nfs-web reads."
---

# NFS3 Hot Pursuit / NFS4 High Stakes: skies, cars, tracks

> Keep this file in sync with the codebase: if something here is wrong, stale, or missing, fix it
> as part of your change. Describe only the current state, dry and reference-like — never
> change-log prose ("used to be X", "was migrated", "no longer exists"). If something's gone,
> remove its mention instead of noting its removal.

Related skills: `track-viewer-and-3d-export` (FRD levels of detail, vertex colours, texture names),
`eac-images-and-audio` (SHPI images, BNKl banks, music).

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

## NFS3 car models (`GameData/CarModel/<car>/car.viv`: `car.fce`)

- `Fce3GeometrySerializer` mesh names `<lod>_<part>_<name>[__<texture>[_translucent]][_matte|_high_chrome]`: triangles
  split by their chrome flags, node extras `{"fceChrome": "normal" | "high" | "none"}` (`Scene.object_properties`);
  the FCE vertex normals go to the OBJ as `vn` and to the GLB as the vertex attribute `_GAME_NORMAL`
  (`add_glb_vertex_attributes`, `serializers/common/three_d/glb_morph_targets.py`; three.js `_game_normal`), the GLB
  `NORMAL` stays Blender's (other than them at some vertices: 115 of the Diablo's 1414). nfs3.exe lights the
  vertices by these normals (the carlight option, CarDraw_LightVertices 0x49da30): `FceCarMeshController` lights an
  FCE3 mesh by its `_game_normal` (an OBJ's `normal` is the `vn` already) and draws nfs3.exe's chrome pass from them, turned to the camera
  drawing the car in `onBeforeRender` (math and blending in its doc comments: `fce3ChromeEnvMatrix`, `fce3ChromeUv`,
  `fce3ChromeAdd`, verified in nfs3.exe and its Direct3D driver `D3DA.DLL`, nfs-web `decomp/nfs3/`). Its source:
  `chromeTexture` (a track's `SKY.FSH` `CHRD`, the sphere map the game uses for nothing else), else the sky of the
  scene (`scene.background` when it is a cube texture, e.g. gg-web-engine's baked sky: the camera's direction
  reflected by the normal, dimmed by `fce3SkyChromeAlpha` to what the tracks' `CHRD` textures add on average), `chromeEnabled` off for none. The GUI uses the viewer's sky.
  Wheels spin as nfs3.exe spins them (`fce3WheelSpinStep`: per 1/64 s tick, at most 8 turns per second; `handbrake`
  slows the rear ones). nfs-web reads the mesh names, extras and the attribute: keep them stable.
- `car00.tga`'s alpha is the paint mask (`assets/car00_paint_mask.png`, `fce3TexelColor`) but for 0: a texel without
  the 1555 alpha bit (Car_ConvertTexture 0x49cd00), drawn transparent (every car polygon is blended by texel alpha x
  vertex alpha, 0x4b59f0): the exported PNG has alpha 0 there, 255 elsewhere (`fce_alpha_key_mask`, as FCE4 and the
  .art pages). It cuts the medium level's square wheel quads round and the tiny level's and the underside's pictures
  out.
- Lights (CarDraw_Lights 0x4b8740, after the parts of every level of detail; nfs-web `decomp/nfs3/port-work/car-drawing/`):
  no texture changes, glow sprites at the light dummies (`dummy_names`: kind H / T / S, facing F / R, side, flash
  phase, N) by the car's state: headlights car+0x660 (0 off, 1 low, 2 high), braking car+0x509, a cop's siren
  car+0x734; beams in fog above 30 (the night HRZ files); part 12 (the pop-up headlights, `hp_12_high_headlights` of
  Corv, Diab, f355, the cops) drawn with chrome over the high and medium bodies with the headlights on (CarDraw_Race
  0x4bb4c0). Textures: `SFX.FSH` `glw3` (glow), `glw1` (beams): the linked file `FCE3_LIGHT_TEXTURES`
  (`GameData/Render/Pc/SFX.FSH` above the car's folder) exports them as `assets/glw3.png` / `assets/glw1.png` with a
  car model. `FceCarLights` (`nfs-three-lib/fce-car-lights.ts`, `FceCarMeshController.lights`, NFS4 too) draws them:
  rules in its doc comments (`fce3LightGlow`, `fceBeamAlpha`...), the glows at the depth of the body's nearest vertex;
  the controller hides part 12's materials with the headlights off (the meshes' `visible` stays the app's). SKIPPED: the wet road
  reflections (`glw4`), the global fade [0x6fbc38]. GUI: "NFS3 lights" (headlights, braking, siren, fog density).
- The OBJ has a `no_cull` triangle twice, the second reversed; Blender's OBJ import drops that copy (a face of the
  same vertices), so the GLB has it once.
- `dummy_names` / `part_names` are Latin-1 (FCE3 and FCE4): bytes after the zero are leftovers, some not UTF-8 (the
  `Knoc`, `Traffic/0000`, `Traffic/0015` car.fce).

## NFS3 / NFS4 props (`GameData/Render/PC/*.FCE`, `Data/GameArt/*.fce`) and FCE editing

- `CONE.FCE`: nfs3.exe loads it at the race start (0x493ef0) and draws one of its parts at the cones of the slices
  around the camera by their distance (0x494170): part 0 `ConeH` closer than 25 m, part 1 `ConeM` closer than 50 m,
  part 2 `ConeL` up to 100 m. The export names them as levels of detail (`hp_0_ConeH`, `mp_1_ConeM`, `lp_2_ConeL`,
  `FCE_LOD_MODELS`, `fce_lod_model_prefix`); the parts of other FCE files but car models are `part_<n>`. NFS4's
  `cone.fce` (FCE4) has the same parts and levels; nfs4.exe loads no cone (no reference to the name). `COP0`..`COP4.FCE`
  (police officers, one part each; the officer of a track: 0x4b7c60) and the cone are no car models
  (`is_fce_car_file`): the GUI shows them without `FceCarMeshController` and its car controls (no paint, no chrome).
- NFS4 `Data/GameArt`: `HayBale.fce` / `median.fce` are the pursuit objects (`g_pursuit_bodies`, table 0x5bf274:
  name, mass, two factors; loaded by 0x522780 -> 0x522670 / 0x5226d0, drawn through CarDraw_AllParts), `Flare.fce` the flare
  (0x4302a0), `cone.fce`, `SawHorse.fce` = `cop0.fce` (byte copies, FCE4), `cop1`..`cop4.fce` FCE3 files
  (`Fce3Geometry`, the NFS3 rules). None of them has colours, `HayBale.fce` has damaged positions (unused).
- Texture pages: nfs3.exe (Car_LoadModel 0x49d450) loads `<model>00.tga` for a model of one page (`num_arts` 1) when
  there is one, else the pages of `<model>.art` (Car_LoadArtTextures 0x49d130): `FceArtTextures` (`nfs3.py`, the
  `.ART` extension and pages filling the file: per page width, height, BGRA texels from the first row; a page of size
  0 has none). The rows go into the texture as stored, TGA rows too (Car_LoadTexture 0x49d320 leaves the TGA origin
  aside): V runs from the bottom of a car's TGA, from the top of an .art page. `Fce3GeometrySerializer` takes the
  linked file `FCE_ART_TEXTURES` (the `.art` next to an FCE file) by that rule: `assets/<art name>_<page>.png`, a
  texel of alpha 0 transparent (`fce_alpha_key_mask`: the officers' green badge backgrounds), a page without texels
  untextured; `geometry_extra.json` `fceTexturePages` (page -> PNG name, null for none) and `fceTextureVFromBottom`
  (the GUI's polygon properties read them). `CONE.TGA` is no texture of the game. `FceArtTexturesSerializer`: an
  `.art` to `<page>.png`. nfs4.exe has the same rule (Fce_LoadModel 0x4efb80: `<model>00.tga` for one page when
  there is one, else `<model>.art` -> 0x4ef730, the props' loaders the same) and the same layout;
  `Fce4GeometrySerializer` takes the TGA or the `.art` as FCE3's. It turns a TGA's rows top side up
  (MrC_ObjectInitTGA 0x4ef920, by the image descriptor) and takes an `.art` page's as stored: V from the top of both.
  Texel alpha 0 is transparent, the others are painted by the model's colour sets (Car_PaintTexture 0x4ee620).
- GUI editing of FCE models (props and cars; `FceGeometryBlockUiComponent` in the model editor, skill
  `track-viewer-and-3d-export`): `Fce3Geometry` and `Fce4Geometry` are `FceMeshSpatialEditable`s (`nfs3.py`, a
  `MeshSpatialEditable`): the `vertices` of the parts (header part
  ranges) in export space [x + pos.x, z + pos.z, y + pos.y] as the OBJ, the `triangles` as the export's faces (stored
  corner order, `no_cull` two-sided), handle parts by part index (`meshPartFunction` of the component reads it from
  the mesh names: the levels of detail share vertex positions); a vertex move is stored relative to its part's
  position as float32, the `normals` stay as they are. The `normals` are the vertex normals of the model editor
  (`mesh_has_normals`, export axes): typed, shown, recalculated by "Auto normals" (the mean of the face normals,
  closest to the game files' normals of the averages tried). The kind `dummy` ("Dummies", `see_through`) moves the
  `dummy_positions` (export axes [x, z, y], float32): the lights; a drag moves them along (`handlesPreview` ->
  `FceCarMeshController.moveDummy`) until the model is loaded again. `FcePolygonPropertiesComponent`
  (`fce-polygon-properties/`) edits the selected triangles, of any parts, in one change: texture page (named by
  `fceTexturePages`), `no_cull`, `semi_transparent`, `matte`, `high_chrome` (FCE4: and the window flags); the texture
  coordinates of one triangle in texels to 1/100 texel (stored as shares of the texture size, V by
  `fceTextureVFromBottom`). FCE4: a moved vertex takes `undamaged_vertices` (the run time copy the damage blends from)
  along and moves its `damaged_vertices` position by as much (a dent keeps its shape); a normal takes
  `undamaged_normals` along, `damaged_normals` stay.

## NFS4 car models (`Data/Cars/<car>/car.viv`: `car.fce`, the upgrade levels `car1.fce`..`car3.fce`)

- `Fce4GeometrySerializer`: `Fce3GeometrySerializer` through its hooks (`_vertex_tables`, `_chrome_part`,
  `_glb_game_normals`, `_window_class` / `_window_class_extras`, `_morph_target_tables`, `_vertex_turns`,
  `export_part_positions`; FCE3 output stays as it is), part roles by name (`fce4_part_lod_prefix`). Mesh names
  `<lod>_<part>_<name>__<texture>[_translucent][_window[_front][_left][_back][_right][_breakaway]][_damaged]`: window
  triangles (flag bits 5..9, `fce4_window_class`, nfs4.exe Fce_BreakWindows 0x4ed0e0) split by their sides (bits
  6..9) and bit 10 (the glass breaks away), node extras `{"fceWindow": {"sides": [...], "breaksAway": bool}}`. The
  `_translucent` triangles (flag `semi_transparent`: the glass of every NFS4 car, none in NFS3's) take the race's vertex
  alpha as opacity (`FCE4_TRANSLUCENT_ALPHA` 0x3f, FCE3 `FCE3_TRANSLUCENT_ALPHA` 0x7f) and a material's alpha test
  scaled by it (at most half of it: the model editor's 0.5 would cut out all the glass). A car
  model with damaged positions (nfs4.exe damages car models only: Car_DamageVisual 0x44a510 from Crash_Sparks,
  Fce_ApplyDamageWeights 0x4ed8a0 from the car setup) gets a `_damaged` copy of every mesh, and the undamaged meshes
  of `:HB :MB :LB :OL :OT` (the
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
  merged with `fceWindow`). The `normals` of every part (CarDraw_Part 0x4f0e00 lights the vertices by them,
  CarDraw_LightVertices 0x4f0860 with the car lighting option, the props too; the chrome pass maps from them,
  CarDraw_EnvMapUVs 0x4f09d0) as OBJ `vn` / GLB `_GAME_NORMAL`, the `_damaged` copies' `vn` the `damaged_normals`
  (no `_GAME_NORMAL` in the GLB: `SubMesh.glb_game_normals`), and on the meshes with the morph target `damaged` the
  GLB attribute
  `_GAME_NORMAL_DAMAGED` (`SubMesh.morph_target_normals`, written by `add_glb_morph_targets` for the target's vertices;
  three.js `_game_normal_damaged`): Fce_DamageVertices 0x4ed390 blends the normals as the positions. With `vn`,
  Blender shares the vertices of the smooth parts (the GLB of a racer about a quarter smaller, its gzip about a tenth
  larger). `FceCarMeshController` draws the pass with nfs4.exe's colours (`fce4ChromeColors`, Render_CarChrome
  0x50d6f0: the track light under the wheels, the sky top colour, the paint, covered road slices; texel x colour,
  alphas too, added with source alpha, one), `Fce4CarParts` blends the normals on hits.
- Lights (CarDraw_Lights 0x50a3b0 from Render_CarParts 0x50dd60, every level of detail; nfs-web
  `decomp/nfs4/port-work/car-drawing/`): NFS3's code with the light kinds H, T, B (brake), R (reverse), P (parking),
  S, the colour letter, a size digit, per light blink periods for a cop's flashing headlights and sirens, broken
  lights (car+0xa74) not drawn (`dummy_names`; `fce4LightGlow`); state: headlights car+0x5f4, brake car+0x451, gear
  car+0x453 (0 reverse), siren car+0x6ec. :OL shows with the headlights or the siren, :ODL with the headlights.
  Textures `Data/GameArt/SFX.FSH` `glw3` (a round glow), `glw1`: the linked file `FCE4_LIGHT_TEXTURES`, the same
  `assets/` PNGs as NFS3. `FceCarLights` version 4 draws them, dimmed by the car's track light (the chrome's); GUI
  "NFS4 lights" (headlights, braking, reverse gear, siren, fog density).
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
- Sides of the polygons (`NFS3_QUAD_SIDES`, `NFS4_QUAD_SIDES` for `_add_quads`): both games test the back face on the
  drawn corners (nfs3.exe 0x41b300 / 0x41b640, nfs4.exe 0x434690 / 0x434c20: the road polygons wind the same way in
  both as drawn, NFS3's in their stored order, NFS4's as 1, 0, 3, 2) and skip the test for a polygon drawn from both
  sides (NFS3 `flags` 0x10, NFS4 `tex_flags.two_sided`). The export's axes are the games' mirrored (y and z
  swapped), so a quad is written the other way round than drawn (`mirrored`; NFS4's stored order is that already):
  the side the game draws is the front (counter-clockwise) of the exported face, the ground faces up
  (`test_frd_ground_should_face_up_as_the_games_draw_it`), and a two-sided polygon has a back face on vertices of its
  own. The COL props keep their stored order (their drawing is not traced).
- `FrdMapSerializer` writes `track_route.json` (`nfs3_track_route`, game axes, Y up): `chunks` the block positions
  (chunk pivots), `points` the slice centres with headings, `roads` one straight line per shortcut (middle pair of
  its run); the block positions without a fitting COL (golden corpus `TR00.COL` is NFS2's: NFS3's is
  `test/samples/NFS3_TR00.COL`). `NFS3_TRACK_ADAPTER.loadLayout` reads it. The map's `road_path` curve stays the
  block positions.
- `FrdMapSerializer` also writes `collision.json` (`nfs3_collision_json`, `format_version` 1, meters, game axes): per
  block what nfs3.exe's road physics reads (polygon search 0x41e990, road frame 0x420230, walls 0x4304b0, objects
  0x430da0): `first_slice`, `vertices`, `polygons` (chunk 4, stored corner order), `surfaces`, `vectors`,
  `road_vectors`, `rows` (the slices' polygon rows and their `alt_slice`s), `objects` (xobj references: position,
  radius as the game takes it, state index, type). Written for other physics engines (nfs-web): keep the keys, bump the version on a change.
- Named by what nfs3.exe does with them: `FrdPolygonRecord.animation` (frames and ticks per frame of a polygon with
  `flags` 0x04), `ExtraObjectBlock.facing` (a knocked object's turn, signed 1/256 turns), the COL slice's `open_lanes`.
  `FrdPolygonRecord` `flags` (0x20 / 0x40 not known) and `tex_flags` (its lane chunk values) stay unknown fields.

## NFS4 tracks (`Data/Tracks/<track>/`, nfs4.exe)

- `Nfs4FrdMap` (`resources/eac/maps/nfs4.py`) field names and descriptions follow nfs4.exe (FRD loader 0x4327b0,
  track position search 0x439fe0, car collisions 0x45cf20 / 0x45d8c0, lanes 0x41cc00 / 0x41cce0, the AI's lane
  choice 0x41a290 / 0x41ad10): vroad records = slices (8 per block, `num_slices` of the block header), wall
  distances (the AI's road borders), lane widths / counts / open bits, side types; block header
  pointer slots (`*_pointer(s)`, `Nfs4BlockCount.pointer`: written by the loader, leftovers in the files); polygon
  records with cell ranges, per-edge wall flags, the surface byte and the chunk-4 polygon number; xobj refs with
  radius, state index and collision type. All 29 `Tr.frd` / `Trn.frd` write back byte-exact (the polygon normals are
  not renormalized). `Nfs4XObjHeader.facing` is NFS3's (`ExtraObjectBlock.facing`). nfs4.exe draws block polygons
  (0x434690) and XOBJ polygons (0x434c20) alike with their vertices in the order 1, 0, 3, 2, the UV table's pair k
  on the k-th of them (`nfs4_polygon_uvs`): no order of its own for XOBJ polygons as in NFS3.
- `Nfs4FrdMapSerializer` also writes `collision.json` (`serializers/nfs4_collision.py`, `format_version` 1, the
  export's metres with `scale`): per block the polygon records the track position search reads (`polygons`, `cells`,
  `walls`, `surfaces`, `vectors`, `bounds`, `neighbours`, `objects`), then `special_objects` (the type 6 rigid
  bodies), `ceilings` (heights.sim) and `ai` (spdFA.bin; a sibling file that is there and does not load is reported,
  `_nfs4_collision_siblings`). Written for other physics engines (nfs-web): keep the keys, bump the version on a change.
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
