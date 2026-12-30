---
name: nfs3-nfs4-formats
description: "Use when working on NFS3 Hot Pursuit / NFS4 High Stakes files: skies (`.HRZ`, `Tr.ini`, `sky.qfs`), FCE3 / FCE4 car models (mesh names, chrome, windows, damage morph targets), FCE3 / FCE4 props (the cones' levels of detail, `.art` texture pages) and FCE vertex / triangle / normal editing, `carp.txt` car physics, `fedata.<lang>` showroom data, NFS3 track data (`SIMHTS.DAT`, `SPEEDSF.BIN`, FRD vertex shading, `track_route.json`), NFS4 `Tr.frd` tracks (scale 1.3, shortcuts, `heights.sim`, `spdFA.bin` / `spdRA.bin`, light sources and their glows, sound sources and the track sound banks `tram<nn>.bnk`, the road records after vertex moves). Readers in nfs3.exe / nfs4.exe, GUI editors, the names nfs-web reads."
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

- A car's materials (`is_fce_car_file`; props stay lit) are unlit with nearest texels, as nfs-web draws them
  (`Scene.unlit`, skill `track-viewer-and-3d-export` "Track and model exports"); `_translucent` blended, the others
  cut out at 0.5.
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
  Wheels spin as nfs3.exe spins them (`fce3WheelSpinStep`: per 1/64 s tick of `update`'s time, at most 8 turns per
  second; `handbrake` slows the rear ones). nfs-web reads the mesh names, extras and the attribute: keep them stable.
- `car00.tga`'s alpha is the paint mask (`assets/car00_paint_mask.png`, `fce3TexelColor`) but for 0: a texel without
  the 1555 alpha bit (Car_ConvertTexture 0x49cd00), drawn transparent (every car polygon is blended by texel alpha x
  vertex alpha, 0x4b59f0): the exported PNG has alpha 0 there, 255 elsewhere (`fce_alpha_key_mask`, as FCE4 and the
  .art pages). It cuts the medium level's square wheel quads round and the tiny level's and the underside's pictures
  out. The front end's models take the same path (WOBJ3D 0x468860: `FeData/art/track/TRKGO.VIV` go<nn>.fce +
  go<nn>00.TGA, `gengo.viv`; Car_LoadTexture 0x49d320, drawn by 0x466cf0 with D3DA's alpha test GREATER 0): go07's
  triangles over its texels of alpha 0 are not drawn.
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
  reflections (`glw4`), the global fade [0x6fbc38]. GUI: "Car features" (braking, siren: `FceCarMeshController`'s
  `CarMeshController` part, `lights` `hasBrakeLights` T lights), "NFS3 lights" (headlights off / low / high, fog
  density).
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
  "Car features" (braking: B and T lights, reverse gear, siren, the damage of the whole car: a hit of every vertex,
  `Fce4CarParts.hit` at any point with an unlimited radius, which breaks the mirrors and above
  FCE4_LIGHT_BREAK_AMOUNT the lights), "NFS4 lights" (headlights off / low / high, fog density).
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
  `nfs3_ambient_percent`; RGB / 255, the alpha left out): OBJ `v` colours, GLB COLOR_0 float VEC3. Prop models of the same geometry are one
  model only with the same colours too (`_deduplicate_models`). The GUI track viewer draws them as the game
  (`Nfs3TrackMapEntity`, below).
- How nfs3.exe draws the track (D3DA.DLL: nfs-web `decomp/nfs3/port-work/track-look/NOTES.md`): NFS4's way (below) with
  these differences. Every texture repeats (THRASH 0xd = 1 at the 3D setup 0x431b40, each frame; nfs4.exe clamps);
  the poly handler (Render_PolyQuadK6 0x433840) never touches the z state, so the additive polygons and the lanes
  write depth. The kind is the texture block's (`TextureBlock.flags`, the same for every item of one image,
  `nfs3_texture_kind`): 0x02 additive (corners 0x7f7f7f7f, Render_AddSortedPolys: the scene's translucent list, back
  to front; the `<additive>` images), 0x04 drawn back to front after the opaque polygons (FUN_004c7790, as a polygon
  with a vertex alpha below 0xff); the QFS images are 1555 (alpha 0 / 1). Polygon `flags` 0x01 turns the fog off (no
  track sets it); no scrolling textures. The lanes (chunk 6) are `lane` texture blocks: `lin<texture_id>` of
  `GameData/Render/Pc/SFX.FSH` (BWorld_LoadTextureBlocks 0x419ab0, Sfx_LoadTextures 0x4d5370), drawn with the high
  level only, after the opaque polygons in block order (0x41b9b0). Chunk 10 (polyobj 3) and XOBJ chunk 3 are not drawn
  at night or with weather. Fog: the HRZ's (Hrz_FogAtSlice 0x478e10: the first fog region holding the camera's slice,
  without nfs4.exe's density check), Fog_SetDensity 0x470ad0 and the sky's FUN_00470b20 as nfs4.exe's with the HRZ's
  fog pixmap effect (1..100 % x 0.01) as fogHorizon and its radius. The sky (Hrz_DrawHorizon 0x47a880): gradient and
  sun unfogged, clouds fogged with the fog clouds flag, earth and strips at the radius; clear colour the sky top colour
  (black with the black horizon flag). D3DA.DLL's fog is Glide's EXP table (state 0x15 = 4) made once at the race
  start and looked up by 1 - rhw (vertex fog): TailsLab draws exp(-density x eye depth), the Voodoo driver's fog of
  the vertices' w, not that quirk.
- The export: materials `<texture>` (a `lane` texture block's `lin<n>`), `@a<frames>x<ticks>` animated, `@l` a lane
  (`block_<i>_lod0_lanes` with every level, else `block_<i>_lanes`; `textures/lin<n>.png`, `write_track_lane_textures`
  of the linked file `NFS3_TRACK_GLOW`). `track_shading.json` (`FrdMapSerializer._write_track_shading`, NFS4's keys):
  `scale` 1, `textures` (`nfs3_texture_kind` by name), `animations`, `fog` (`nfs3_track_fog`: the day HRZ's, the
  regions' before / apex / after as start / center / end, `every_region` true), `slices` (`nfs3_fog_slices`: the COL
  slice centres, else the block positions), `sky` (`write_nfs3_race_sky`: `nfs3_race_sky` of the HRZ, the first 8
  images of the QFS and the linked file `NFS3_TRACK_SKY` = `SKY.FSH` (`CLDD`, `SUND`), the layers of
  `write_race_sky_layers`; the dome height the file's x 3). The chunked export writes it and the lane textures when the
  data changed (`_NFS3_SHADING_WRITTEN`). `Nfs3TrackMapEntity` draws by it (`FrdTrackMapEntity` with NFS3's
  `FrdTrackLook`: depth writes of the additive textures and the lanes, every texture repeated). Not drawn as the game:
  the night / weather HRZ files (their fog, sky and ambient light), the vertex alpha (OBJ colours are RGB), the
  per-polygon sort.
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
  own.
- `FrdMapSerializer` writes `track_route.json` (`nfs3_track_route`, game axes, Y up): `chunks` the block positions
  (chunk pivots), `points` the slice centres with headings (and the slice's `right`, `left_border`, `right_border`,
  `lanes`, `left_lane_width`, `right_lane_width`: the GUI's area), `roads` one straight line per shortcut (middle pair
  of its run); without a fitting COL a point per slice spread from each block position towards the next (the areas
  keep 8 slices per block; golden corpus `TR00.COL` is NFS2's, not taken: `NFS3_TRACK_COL.formats`; NFS3's is
  `test/samples/NFS3_TR00.COL`). `NFS3_TRACK_ADAPTER.loadLayout` reads it. The map's `road_path` curve stays the
  block positions. The viewer lists no overlay without lines (`track_ai.json` without slices).
- `FrdMapSerializer` writes `track_ai.json` (`nfs3_track_ai`, `format_version` 1, game axes) from the COL slices and
  `SPEEDSF.BIN` (the linked file `NFS3_TRACK_SPEEDS`): `lanes` the middles of the slices' road lanes (lane t of
  7 - left lanes .. right lanes + 6, a line per run of slices having it), `line` the lane SPEEDSF.BIN gives the AI on
  each slice (the byte nfs3.exe reads: `Nfs3SpeedsFile`), `speeds` the target speed per slice; lane offsets as
  nfs3.exe's AiLanes_TargetOffset 0x40daf0 places a car of no width (`nfs3_lane_offset`: (t - 6.5) x the side's lane
  width, an edge lane at the side's last lane's outer edge, within the borders; nfs-web `ai_lanes.c`). Lane 7 and
  64 m/s without the file; no slices for a COL not of the track.
- GUI editing (the track viewer, skill `track-viewer-and-3d-export`; `NFS3_TRACK_ADAPTER` in `nfs3-track.ts`,
  `Nfs3TrackMapEntity` of nfs-three-lib): chunked (`FrdMapSerializer.serialize_chunks`: a block per chunk, every level
  of detail, its extra objects as dummies with their models in `props/xobj_<chunk>_<index>_<data hash>/` and its light
  sources as dummies, the fingerprint of a block its data, polygons, props, the texture table, QFS names and ambient
  light; the whole-track `files` `track_route.json`, `collision.json`, `track_ai.json`, `glw0.png`, `glw3.png`, and
  `track_shading.json`, the sky's layers and the lanes' textures when the data changed). Spatial kinds of `FrdMap` (`resources/eac/maps/nfs3_spatial.py`, export space [x, z, y], chunk = block,
  slice s in block s >> 3): `prop` the extra objects (a static one's `pt_ref` with its block reference
  `xobj[cross_no]` and its POLYOBJ reference, turned around the vertical axis by turning its vertices and `facing` -=
  yaw x 256 / 2π; an animated one's keyframes shifted; dummy property `xobj` "<chunk>/<index>"), `terrain_vertex` (the
  POLYOBJ vertices and the terrain vertices up to `num_vertices_high`, each handle with `lods`: the levels whose
  polygons use it, vertices from `num_vertices_obj` to `num_vertices_high` / `_med` / `_low` for LOD 0 / 1 / 2; the
  viewer shows the handles of the level of "Scene"; the vertices at the same place (`vertices_at` of
  `library/spatial_edit.py`) in the block, the blocks before and after it (block 0 after the last) and the blocks of its
  `neighbour_data` (`track_blocks_near`) moved along: copies up to 21 blocks away, the start / finish seam; several
  selected turn around their centre), `terrain_polygon` ("Polygons": the polygons `_block_meshes` draws but the lanes,
  whose vertices are no handles: "<block>/<chunk>/<k>" of the terrain chunks 0..5 with `lods` [their level],
  "<block>/p<chunk>/<object>/<k>" of the block objects (POLYOBJ, every level); corners v0, v3, v2, v1, the export's
  quad (`NFS3_QUAD_SIDES` mirrored), at the vertex handles `<block>/<vertex>`; `two_sided` by `flags` 0x10; moved by
  their vertices, `data_path` the `FrdPolygonRecord`. `Nfs3PolygonPropertiesComponent` (`nfs3-polygon-properties/`,
  the adapter's `polygonComponent`): the `texture_blocks` entry (`tex_id`, an animated polygon's `tex_flags` with it)
  picked by its QFS image (`FrdMapSerializer.area_textures` 'texture_blocks': every entry but the lanes' and those of
  an image past the QFS, TR00's leftovers 219..222), the flags two-sided 0x10, animated 0x04 (switched on: `tex_flags`
  = `tex_id`), no fog 0x01, and of one polygon its entry's `corners` (UV k on vertex k) in texels, shared by every
  polygon of the entry; the area is the slice of its block nearest to its centre), `road_point` (the COL slices, `Nfs3ColSpatialEditable`; a move recomputes forward, right (normal x
  forward) and normal (forward x right) of the slice and the one before it), `ai_line` (SPEEDSF.BIN,
  `Nfs3SpeedsSpatialEditable`, which the FRD hands its id as `track_id`: a point per slice in the middle of its lane,
  `nfs3_lane_offset` against the edges; a move stores the lane nearest to it in the byte nfs3.exe reads,
  `nfs3_lane_place`), `col_prop` (the COL's props_7 records, a move shifts all keyframes), `light` / `sound` (the
  blocks' `lightsrc` / `soundsrc`, icons). The kinds of another file name it with `spatial_edit_resource`; an edit of the
  COL or SPEEDSF.BIN opens it in a tab of its own, saved from there (saving the FRD writes the FRD only). The area is a slice: `Nfs3TrackAreaComponent` (`nfs3-track-area/`) edits the COL
  slice (position, borders, walls, lanes, lane widths, open lanes, vectors) and the AI lane / speed of SPEEDSF.BIN
  through `retrieve_value` (the COL, SPEEDSF.BIN and sound bank picked in Linked files, its `linkedFiles` input), the block's light sources (a select of the 16 types with their colour, size and blinking:
  `FrdMap` schema `light_types` from `NFS3_TRACK_LIGHT_TYPES`) and sound sources (a select of the sounds of the bank,
  `NFS3_TRACK_SOUNDS`, exported with `serializeResourceSilent` to `<slot hex>.wav` + `.meta.json` for the lengths, a
  play button; the mode), the FRD slice record and block fields; the viewport draws the block between the borders,
  the slice and posts at the lane edges and borders; the overlays "AI lanes" and "AI line" of `track_ai.json`.
- COL props: every NFS3 COL's props_7 record i (all animated) is a copy of the FRD global extra object i (the last
  chunk of `extraobject_blocks`): its model (`prop_descr_idx` -> `Nfs3PropDescriptionExtraDataRecord`: float vertices
  + shading, polygons of a textures_map index and 4 vertex bytes, the same QFS images), keyframes and delay; TR02 has
  two models no record uses. nfs3.exe loads extrablocks 7 and 8 (0x41dcc0) and never reads 8; with 7 present it draws
  the FRD global chunk (0x41cdc0) and plays the sounds of the two nearest animated records along their keyframes
  (0x410e30, sounds by object of the per-track table 0x552744). `FrdMapSerializer` exports the FRD objects only.
- Light sources (`FrdLightSource`): `type` & 15 picks the table at nfs3.exe 0x55e3dc (12 bytes: colour 0xAARRGGBB,
  u16 blinking, u8 bit, u8 phase, float size; `NFS3_TRACK_LIGHT_TYPES`). Every block drawn draws its lights day and
  night unless the effects detail is off (0x41c9f0 -> 0x491190): two additive squares (polygon flags 1, THRASH state
  0x68 = 1: SRCALPHA / ONE) made on the screen around the light's centre, both turned (x / z + 1) / 4 turns: `SFX.FSH`
  `glw0` (a star) of a fixed size on the screen (half diagonal 0.025 x size of the focal length), colour x (256 - z) /
  256, and `glw3` (a white star) of a fixed size in the world (half diagonal 0.2625 x size m: rhw 1.05 / z x size x
  0.25), colour as it is; drawn from 1 to 256 m with the centre on the screen, lit while bit `bit` of sim tick + phase
  is 0 (64 ticks per second). Their vertices' rhw is 1.05 / z (0x53bca8), the track's 1 / z: z tested (state 4 = 1 in
  the race; nfs3.exe writes z too, but draws its translucent polygons back to front) as if at z / 1.05, so a glow shows
  in front of the lamp it sits in. A car within 16 m of the lights of the slices around it adds their colour to its
  ambient light (0x4b9550). The export writes them as chunk dummies (`nfs3_light_dummy`: `color`, `alpha`, `size`,
  `blink_bit`, `blink_phase`) and the two images as `glw0.png` / `glw3.png` (`write_track_glow_textures`, linked file
  `NFS3_TRACK_GLOW`); `Nfs3TrackPropsController` draws them with nfs-three-lib's `spawnTrackLightGlows`
  (`track-light-glows.ts`, `NFS3_TRACK_GLOW_SPRITES`).
- Sound sources (`FrdSoundSource`): `sound` a slot of bank slot 3, `GameData/Audio/SFX/TR3D<nn>.BNK` (0x413bc0:
  `TRAM<nn>` without 3D sound, `TRAMB<nn>` from track 9, suffix `N` / `W` / `NW` at night / in the rain / both; the
  night banks lack some day slots, TR00's 6 / 7 and TR08's 12 are in none of their banks); `mode` 1 random moments
  (voice 0x13, about once every 64 frames), else continuous (voice 0x12, one at a time). Each frame 0x41bb50 plays the
  FIRST sound source of each block visible from the car's block (0x41d210; TR04 has a block with two) at the volume
  min(127, 262144 / d²). `NFS3_TRACK_SOUNDS` is a block linked file of `FrdMap` (the GUI's area panel reads it).
- Animated textures: a polygon with `flags` 0x04 (only block objects and extra objects in the NFS3 tracks) shows the
  `texture_blocks` item `tex_flags` + (sim tick / ticks per frame) % frames (0x41b300, 0x41b640). The painter gives it
  its own material `<first frame>@a<frames>x<ticks>` (one image animates at several rates: TR05, TR08), its `map_Kd`
  the first frame (`material_texture`), and `track_shading.json` `animations` maps the material to `{fps: 64 / ticks,
  frames}` (`Nfs3TrackMapEntity` changes the frames at the race time; `TrackMapEntity` loads `<texture>.png` of a
  `<texture>@...` material).
- `FrdMapSerializer` also writes `collision.json` (`nfs3_collision_json`, `format_version` 1, meters, game axes): per
  block what nfs3.exe's road physics reads (polygon search 0x41e990, road frame 0x420230, walls 0x4304b0, objects
  0x430da0): `first_slice`, `vertices`, `polygons` (chunk 4, stored corner order), `surfaces`, `vectors`,
  `road_vectors`, `rows` (the slices' polygon rows and their `alt_slice`s), `objects` (xobj references: position,
  radius as the game takes it, state index, type). Written for other physics engines (nfs-web): keep the keys, bump the version on a change.
- Named by what nfs3.exe does with them: `FrdPolygonRecord.animation` (frames and ticks per frame of a polygon with
  `flags` 0x04), `ExtraObjectBlock.facing` (the yaw a knocked object is laid down by, signed 1/256 turns), the COL
  slice's `open_lanes`, the light and sound sources.
  `FrdPolygonRecord` `flags` (0x20 / 0x40 not known) and `tex_flags` (its lane chunk values) stay unknown fields.
- "Edit texture" (`FrdSpatialEditable.spatial_textures`, `FrdMapSerializer.texture_names`): an extra object's
  polygons, a terrain vertex's polygons of the highest level and the block objects, a terrain polygon's, through the
  texture blocks to the track's QFS (every frame of an animated texture); the COL props draw none. An FCE's triangles: texture page N is the
  TGA `<name>0N` (else the N-th TGA) of its car.viv (`FceMeshSpatialEditable.mesh_polygon_textures`; the `.art` pages
  of NFS4's props are not offered).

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
  7..10, mesh `block_<i>_objects`), as nfs4.exe draws a block (0x437770), and the lanes (chunk 6, the lane markings, below). UVs come
  from nfs4.exe's UV table (`nfs4_polygon_uvs`: `tex_flags` rotation / mirror / flip / tiling, corners passed as 1, 0,
  3, 2). Type 2 extra objects (trees) are billboards in the game: dummy property `billboard`. Type 3 objects move
  along their keyframes (`Nfs4AnimExtra`, nfs4.exe 0x41ec50: sim ticks, 64 per second; NFS3's alike, nfs3.exe
  Anim_Keyframe 0x40f4b0 from the extra objects' drawing 0x41ca40 at g_sim_tick 0x7d3684, both from the race start, no
  trigger; the viewer plays them at its race time, `trackPropPose`; key (t / per) % (n - 1) blended
  with the next), those of `global_objects_0` as the moving props (type 5 at run time, 0x432bc0 / 0x4391b0).
- Vertex shading (`vertex_shading` of the blocks and the extra objects, alpha 0xFF everywhere): nfs4.exe draws texel
  x colour (Render_TrackBlocks 0x437770, Render_XobjChunk 0x436a20; d3da.dll stage 0 MODULATE of TEXTURE and DIFFUSE),
  each channel tinted at load (0x4323f0 -> 0x432230) by the ini's `[light]` `AmbientRed` / `AmbientGreen` /
  `AmbientBlue` p: below 100 c * p / 100, above c + (p - 100) * (255 - c) / 100 (`nfs4_shading_tint`). The export's
  colours (terrain, block objects, extra objects; OBJ `v` colours, GLB COLOR_0 float VEC3, RGB / 255) take the ini of
  the FRD (`nfs4_track_ini_name`): `Tr.ini` for `Tr.frd` (100 everywhere but Snowy's 110, 120, 130), `TrN.ini` for
  `Trn.frd`, the night track (shading about a third as bright, `TRN0.QFS` textures where there is one; 100 but GT1,
  Germany, Park). Props as NFS3's.
- How nfs4.exe draws the track (Direct3D, d3da.dll: nfs-web `decomp/nfs4/port-work/track-look/NOTES.md`, the dll in
  `decomp/nfs4/d3da.dll.gzf`): every polygon blended (SRCALPHA / INVSRCALPHA) and alpha tested (GREATER 0), texel x
  vertex colour (MODULATE, alpha too), bilinear without mip levels, no culling by the card (the game tests the back
  face); the texture clamped (CLAMP) unless the polygon repeats it (`uv_tiling`, none at the highest level in any
  track) or scrolls it (render flag 0x40). Per texture (Track_LoadTextures 0x438790, 0x5334f0, the flush
  FUN_00523520, `nfs4_texture_kind`): 8-bit images (1555 palette: alpha 0 / 1) with the opaque polygons, grouped by
  texture; SHPI type 0x7d (32-bit) translucent, sorted back to front with the scene's translucent polygons (depth
  writes); a `<additive>` text attachment additive (source alpha, one; corners 0x7f7f7f7f: half colour and alpha; no
  depth writes). Per polygon (Render_TrackPolygons 0x434690, Render_ObjectPolygons 0x434c20): `anim_flags` frames
  (slot + (tick / ticks) % frames, 64 ticks per second) or with `tex_flags.scrolling` v += (tick & 0x3ff) / 1024 x 15
  (block polygons) / (tick & 0xff) / 256 x (anim >> 3) (extra objects); `tex_flags.no_fog` (no track sets it). The
  lanes (chunk 6) are the lane markings: `lin<n>` of `Data/GameArt/SFX.FSH` (slot 0x800 + n, Sfx_LoadTextures
  0x533a80), at the highest level only, without depth writes, after the opaque polygons back to front. Fog
  (Hrz_DrawHorizon 0x4cd4a0 each frame, FUN_004ca350): Direct3D EXP table fog, exp(-density x eye depth in file
  units), density 1 / (clamp(100 - d, 1, 100) x 5) (Fog_SetDensity 0x4bfb30, none for d 0); d and the colour of the
  first `[fog region n]` holding the camera's slice (start values blended into the centre's, the centre's into the
  end's, truncated), else `[fog]` (`parse_nfs4_fog`, Tr_ReadIni 0x4c70a0 clamps). The sky (drawn first): the gradient
  and the sun unfogged, the clouds fogged at their depth when `cloudFog`, the earth and the strips at hrzfRadius (the
  band is a wall across the view), with the density 1 / (clamp(100 - d, 1, 100) x 5 x round((1 - fogHorizon) x
  hrzfRadius / 100)) (FUN_004bfbb0); clear colour hrzSkyTopColor (black with hrzShouldDrawBlack). Night: strips
  `HNC0`..`HNC7` (day `HDC`, weather `W` for `C`, FUN_004c8ed0), `CLDN`, `SUNN`.
- The export's materials (`nfs4_polygon_material`, `nfs4_lane_material`): the texture name and `@` tokens, `@a<frames>x
  <ticks>` animated, `@s<k>x<period>` scrolling, `@w` repeated, `@l` a lane (`block_<i>_lod0_lanes` with every level,
  else `block_<i>_lanes`; `textures/lin<n>.png` from SFX.FSH, `write_track_lane_textures`). `track_shading.json`
  (`Nfs4FrdMapSerializer._write_track_shading`, `format_version` 1): `scale`, `textures` (kinds by name), `animations`
  (`{fps, frames}` by material), `fog` (`nfs4_track_fog`), `slices` (vroad centres, metres), `sky`
  (`write_nfs4_race_sky`: the linked file `NFS4_TRACK_SKY` = `sky.qfs` with the FRD's ini, `nfs4_race_sky`, rendered as
  `HorizonSkyLayers` by `write_race_sky_layers`: `sky/sky.png` gradient and sun, `sky/clouds.png`, `sky/band.png` earth
  and strips, straight alpha; made again when what they are made of changed, `sky/sky_state.json`; `radius`, `clear_color`,
  `cloud` mode / fog / dome). The chunked export writes it and the lane textures when the data changed
  (`_NFS4_SHADING_WRITTEN`). `Nfs4TrackMapEntity` (`FrdTrackMapEntity` of `frd-track-map-entity.ts` with NFS4's
  `FrdTrackLook`, shared with NFS3; `nfs4-track-shading.ts`) draws by it: `nfs4TrackMaterial` (display
  space math, front faces only: the export's back faces are the two-sided polygons'), the fog of the vroad slice
  nearest to the camera (`nfs4FogAt`), the race's sky around the camera (`nfs4SkyMaterial`, the dome's depth
  `nfs4CloudDistance`); scene options sky (the game's / the viewer's), fog, glows; without the file the terrain
  materials. Not drawn as the game: the night / weather skipping of chunk 10 and xobj chunk 3 (no night track has
  them), the per-polygon sort (three sorts by mesh), the sun in front of the clouds (drawn with the sky layer).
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
- `heights.sim` is authored, no function of the geometry (7.69 = 10 / 1.3 on most slices, other values where covered,
  not the roof height there); nfs4.exe only reads it (0x439c10, newton 0x4f5fd0).
- Light sources (`lightsrc`, `Nfs4LightSource`): a 16.16 position and `glow` (u16 at +0xc; the u16 at +0xe, `unk`,
  is not read): glow n of `[track glows]` of the race's ini (`Tr_ReadIni` -> 0x4e1a40, `glow<n>=[a,r,g,b], blinks,
  shift, phase, size, (on, off), T<stage>` over the defaults 0x5bcaf8; `parse_nfs4_track_glows`). 0x4e1db0 lights it
  (above 31: off): blinking (bit `shift` of tick + phase), on / off seconds x 64 ticks, start light stage T1..T4 (lit in
  0x5aebf0 stage n - 1: 3, 2, 1 the last seconds before the start, 0 from it). nfs4.exe draws each visible block's
  glows day and night (0x436980 from Render_TrackBlocks, 0x4e1f10) as NFS3's two squares of `Data/GameArt/SFX.FSH`:
  `glw0` (a star) of a fixed screen size 0.025 x size x the focal length, faded by (256 - z) / 256, turned -(x / z + y
  / z) / 8 turns (camera y down), and `glw3` (a round halo) of 0.2625 x size file units in the world, colour as it is,
  turned the other way; polygon flags 0x81 (the poly handlers 0x46a640..: bit 0 state 0x68 = 1, SRCALPHA / ONE; bit
  0x80 state 0x6a = 0, ZWRITEENABLE off in its d3da.dll; state 4 = 1 in the race, 0x469430: z tested), rhw 1.05 / z
  against the track's 1 / z (0x454100): tested as if at z / 1.05, in front of the lamp they sit in. At night it adds the
  lit colours near a car to its ambient (CarDraw_TrackLightsNear 0x50c200). Export: dummies `type` "light"
  (`nfs4_light_dummy`, the keys of NFS3's light dummies plus `on_ticks`, `off_ticks`, `start_stage`) and `glw0.png` /
  `glw3.png` (`write_track_glow_textures`, linked file `NFS4_TRACK_GLOW`, also the lanes' textures); `Nfs4TrackMapEntity` draws them with
  nfs-three-lib's `spawnTrackLightGlows` (`track-light-glows.ts`, `NFS4_TRACK_GLOW_SPRITES`).
- Sound sources (`soundsrc`, `Nfs4SoundSource`): `sound` (u16 at +0xc) is a patch of the track sound bank
  `Data/Audio/SFX/tram<nn>.bnk` (+ `N` at night, `W` weather, `NW`; nn of the track index, table 0x5aed20,
  `NFS4_TRACK_SOUND_BANKS`; bank slot 3, 0x42b920), `mode` (u16 at +0xe) 1 = played at random moments (channel 0x13),
  else looped (0x12, one at a time) (0x437d00). Only the first source of a block is played (0x435180, the listener
  block's neighbour list); volume min(127, 262144 / d²). The banks of a track's conditions hold different patches: a
  source of a patch the loaded bank lacks is silent. Linked file `NFS4_TRACK_SOUNDS` (the variants offered).
- GUI editing (`NFS4_TRACK_ADAPTER`, `Nfs4TrackMapEntity` of nfs-three-lib; skill
  `track-viewer-and-3d-export`): `Nfs4FrdMapSerializer.serialize_chunks` writes a chunk per block (every level of
  detail, the block objects; its extra objects as dummies with `object_ref` = their handle id, their models in
  `props/<model>_<hash of its data>`: a changed model is a new folder; its light dummies), and on every call
  `ai_line.json` / `ai_line_reverse.json` (`nfs4_ai_line_json` of the linked `spdFA.bin` / `spdRA.bin`, metres) and
  `glw0.png`; a block's fingerprint covers its header, body, the global objects nearest to it, its lights' glows (the
  loaded ini: unsaved edits count), the ini's ambient light and the texture names. `Nfs4TrackMapEntity`
  (`Nfs4TrackPropsController`) turns billboards (dummy `billboard`) to the camera they are drawn for, about the
  vertical axis (`nfs4BillboardTurn`: 0x436a20 turns the quad, in its object's xy plane, by atan2(dx, dz) of camera ->
  object, rows v' = v R) and draws the glows (`startStage$`: the start lights, default 0 = the race). Spatial edits (`resources/eac/maps/nfs4_spatial.py`,
  export space [x, z, y] x 1.3): `prop` (extra objects: a move moves `pt` and a knockable's `xobj` reference (an object
  of a block only: a global one of `g0` / `g1` has none, its index names another object's), a physics
  object's `special_data.location`, an animated one's keyframes, a static one's (type 1) vertices; a turn turns the
  vertices and a knockable's (type 4) `facing` by as much the other way (as NFS3's; the game files' copies of one
  model differ so), a physics object's `transform`, not a billboard), `terrain_vertex` (the first `num_vertices_high` of a
  block, each with `lods` as NFS3's (`nfs4_vertex_lods`: the block objects' none, a terrain vertex the levels whose
  range from `num_vertices_obj` to `num_vertices_high` / `_med` / `_low` holds it; every polygon of the 29 tracks uses
  its level's range); several selected turn around their centre; the vertices at the same place in it (terrain pairs
  of the high-res polygons, block objects' vertices on the
  terrain), the blocks before and after it, its `neighbors` and the blocks of its `neighbour_data` along, as NFS3's;
  `nfs4_road_records` makes the road data again as the tracks
  have it: `bounds_min` / `bounds_max` = the box of the vertices of the polygons with a record (all 29 tracks), a
  record's cells those of its corners (trunc((p - min) x 255.0 / (max - min)), x87 as 0x439fe0; for every record when
  the box changed), its normal -(c1 - c0) x (c3 - c0) signed as the stored one and its forward c3 -> c0 in that plane
  (85-95 % of the stored ones, the rest other corners' normals); the header `bounds` rectangle (block visibility,
  0x435280) grows to hold a moved vertex), `terrain_polygon` ("Polygons": the polygons `_block_meshes` draws but the
  lanes: "<block>/<chunk>/<k>", chunk c of `NFS4_POLYGON_CHUNKS` (the header's `polygon_chunk_sizes` order), the
  terrain chunks 0..5 with `lods` [their level], the block objects 7..10 at every level; corners in the stored order,
  the export's quad, a quad of a repeated vertex (a few hundred per track) its 3 corners; `two_sided` by
  `tex_flags.two_sided`; moved by their vertices, `data_path` the `Nfs4Polygon`. `Nfs4PolygonPropertiesComponent`
  (`nfs4-polygon-properties/`, the adapter's `polygonComponent`): the `texture` slot picked by its QFS image
  (`Nfs4FrdMapSerializer.area_textures` 'texture': the slots without the mirrored copies from 7 on, the 1x1
  placeholders nfs4.exe does not load left out; no polygon of the tracks uses them), the `tex_flags` two-sided, mirror
  U, flip V, scrolling, no fog, the rotation and tiling selects, and of one polygon where the UV table puts the
  texture's corners (`nfs4PolygonUvs`, `nfs4_polygon_uvs`'s rule, not editable); the area is the slice of its block
  nearest to its centre), `road_point` (a slice; the
  forward vector of it and of the slice before points at the next slice, normal and right made square to it, their
  63 / 64 lengths kept, right = normal x forward as in the files), `light` / `sound` (icons), `ai_line` /
  `ai_line_reverse` (on `Nfs4SpeedFile` of `spdFA.bin` / `spdRA.bin` through `spatial_edit_resource`, the track
  handing its id over as `track_id`; an edit opens the file in a tab of its own, saved from there: a point per slice, ref_point + right x `line_offsets`, spdRA's slices in the
  file's order (0x41c590 reads both alike); a move keeps the part along the stored right vector). The area is a slice
  (`pointsPerChunk` 8), `Nfs4TrackAreaComponent` (`nfs4-track-area/`) edits it, its ceiling of `heights.sim` (linked
  file) and its block header; a selected light or sound source gets `Nfs4TrackSourceComponent` (`nfs4-track-source/`,
  the adapter's `handleComponent`): the glow select and the glow's settings, written into the ini's `[track glows]`
  line (`setNfs4Glow`, `nfs4-linked.ts`), the bank's sounds with a play button (the bank's WAV export), the mode. A
  prop's panel leaves its `type` out (it picks the layout of `anim_data` / `special_data`). Overlays: the AI lines,
  the lanes' centres, the walls (`nfs4Overlays`). Tests: `test/resources/eac/test_nfs4_track_edit.py` (the GT1.FRD
  sample with a made `spdFA.bin`, `spdRA.bin` and `Tr.ini`, the golden corpus `NFS4_GT10.QFS` as its `Tr0.QFS`).
- "Edit texture" (`Nfs4TrackSpatialEditable.spatial_textures`, `Nfs4FrdMapSerializer.texture_names`): an extra
  object's polygons, a terrain vertex's polygons (highest level, block objects), a terrain polygon's (every frame of an
  animated one), images of the track's QFS (`NFS4_TRACK_TEXTURES`, numbers without the mirrored copies).
