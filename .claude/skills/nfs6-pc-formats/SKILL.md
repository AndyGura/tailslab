---
name: nfs6-pc-formats
description: "Use when working on NFS Hot Pursuit 2 (NFS6) PC files: the sky (`persist.viv`: `skyg.o` + `sky.fsh`), the tracks and their editor (`tracks/<location>/levelNN/`: `aipaths.dat`, `level.dat`, `drvpath.ini`, the compartments' floors `compNN.viv`, the race route saved as another level), EAGL car models (`car.viv` `car.o`: shaders, `lighting.json`, `skins.json`, `Nfs6CarMeshController`), EAGL actor models (`actors/<actor>/Model<m>/model.o`, `Tex<t>.fsh` of the `.adf`), the model editor's EAGL vertex / triangle / normal editing, the typed car INI files (`car.ini`, `vehicle.ini`..., `IniFile`) and the `cartable.viv` engine audio tables. Verified in NFSHP2.exe. The PlayStation 2 game is in blackbox-formats."
---

# NFS Hot Pursuit 2 (PC): sky, tracks, EAGL models, car INI files

> Keep this file in sync with the codebase: if something here is wrong, stale, or missing, fix it
> as part of your change. Describe only the current state, dry and reference-like — never
> change-log prose ("used to be X", "was migrated", "no longer exists"). If something's gone,
> remove its mention instead of noting its removal.

Related skills: `blackbox-formats` (the PlayStation 2 game), `track-viewer-and-3d-export` (the minimap's NFS6 routes,
vertex colours), `eac-images-and-audio`.

## NFS6 sky (`tracks/<location>/persist.viv`: `skyg.o` + `sky.fsh`)

- `serialize_sky` writes `persist.viv/sky.fsh/spherical.png` (same layout as TNFS; `library/utils/sky_spherical.py`
  has the shared layout: centre column = the export's +Y, a quarter right = its +X; the models being right-handed, the
  centre column looks along their -Z, a quarter right along +X, `test_right_of_the_centre_is_plus_x`) with
  `library/utils/nfs6_sky_to_spherical.py`: every pixel casts a ray from the eye against the triangles of the
  `skyg.o` meshes (`read_eagl_meshes`), perspective-correct UVs, texture repeated, times the vertex colour, meshes
  alpha blended in render method order. Verified in NFSHP2.exe (nfs-web `decomp/nfs6/NFSHP2.exe.gzf`, names there; a
  second opinion: reNFSHP2, github.com/Romalu86/reNFSHP2, a reversed C++ source of the PC game v242, no license grant:
  read it, never copy it, never build or run it without asking, confirm what it shows in NFSHP2.exe's instructions):
  the model follows the camera 12.4 below the eye (`Nfs6Persist_DrawSky` 0x4387d0), alpha BLEND
  (`Eagl_SetTrackBlendStates`), one sky per location (all `levelNN` the same), `Tr.ini` / `sun.ini` / `Fog.ini` not
  read. Left out: the sky fog (FogSkyDensity * FogDensity * 0.04 of the compartment's `drvpath.ini` effects, 0 in
  Alpine and Medit), the sun glow flare. Below the meshes: black (every clear colour the executable sets). The painted
  sun of Tropics and Alpine falls on the `lighting.ini` `[sun]` direction.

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
  `textures/environment/`; the light glows `light_glows` / `light_groups`, below).
- Light glows (vehicle.ini, VehicleLightGlow_Load 0x4307c0, for every vehicle set up): `[lightglows]` glow_num sections
  `[lightglow<n>]` (size, colour, alpha, flash time `glow_flashfreq`, shape = an image of `Cars/common.fsh`
  `0001`..`0003`, the pack the vehicle manager *(0x83c024 + 0x34) keeps at +0x13308, 0x4313c0 / 0x432790) and four
  groups `[brakelights]`, `[coplights]`, `[headlights]`, `[reverselights]` (0x430cf0: `attach_bone<n>` a bone of the
  table 0x692c20, `attach_glow<n>` a glow index, at most 7 a group; directions 0x693380). The game switches the groups
  per frame (0x42c040): brake while the car's +0x648 > 0 (most likely braking), cop while its +0x62b byte is set (most
  likely the siren), reverse while its +0x630 byte is 0 (most likely reverse gear), head never; in the front end none
  (the headlight glows of `f50`, `vanq`, `vx220` are not drawn). Drawing (0x430fa0, 0x540ac0): blend source alpha / one
  (GifState_SetAlphaBlendMode 2, 0x4307c0), z LESSEQUAL, the draw between 0x5575c0(0) and (1) (most likely depth writes
  off: not traced); the mode is the group's, not `glow_fadeonangle`'s (0x430fa0 copies the group's flag +0xa4, set by
  0x430eb0, into every glow's +0xe4 before drawing it): the brake, head and reverse glows a quad across the car at the
  bone, fixed to the car (0x42c010 passes the vehicle's orientation +0xf40, turned 90 degrees about x by 0x54d870; no
  camera term: seen from the side it is edge-on), alpha x the cosine of the view angle to the group's direction
  (truncated); the cop glows an upright quad turned about the up axis to the camera (0x54c420); a flashing glow hidden
  and shown in turn every `glow_flashfreq` s (the frame counter / 60), from when its group was switched on (0x431090).
  The export: `lighting.json` `light_glows` (`shape`, `texture`: `textures/glows/<shape>.png` or null, `size`, `color`
  RGBA, `flash_frequency`) and `light_groups` (`brake`, `cop`, `head`, `reverse`: `bone`, `glow`),
  `nfs6_car_light_glows`. `Nfs6CarMeshController` draws them (`setLightGroupOn`, `glowTextures`; a bone missing from the
  dummies: the origin; its `CarMeshController` lights are the groups); the GUI's "Car features" (braking, reverse gear,
  siren) and "NFS6 lights" (the headlights, noted as never on). The glows sit at the bones' bind pose positions
  (0x430eb0: the pose's bone matrix, 0x42f010, x negated when 0x536270(6) is 2 or 3 (most likely the mirrored track
  modes: not traced), through the car's matrix).
- `Nfs6CarMeshController` (`nfs-three-lib`) replaces the materials' lighting with these shaders (helpers
  `nfs6Lit`, `nfs6PixelColor`... tested in `eagl-model.block-ui/nfs6-car-mesh-controller.spec.ts`, also by rendering),
  world up = +z, sun position in the export's axes (`nfs6TrackToWorld`: (x, -z, y), as the car's). `sceneLighting` (a `SceneSun`) lights
  it by the scene instead: the sky / ground colors are means of `scene.background` (`SCENE_SKY_MEAN_GLSL`), the sun
  that one; `sceneReflection` reflects `scene.background` instead of the sphere map. The GUI lights the car with
  Parkland's lighting.ini by default (lighting radio: the locations or the viewer's sky; reflection: track / showroom
  environment map or the viewer's sky; road light level 1; the environment maps and glow images loaded again for each
  model shown: the export writes them again under the same names, after a pick of another `Cars/common.fsh`). Not
  ported: damage texture, fog, technique sampler states, draw order within a pass, addon visibility. A model whose
  meshes have no `eaglShader` property (an older export) keeps its materials (`hasGameShading` false). `baseUrl`
  gives the skins' folder for a GLB (embedded textures); `speed` can be set every frame, negative in reverse. nfs-web
  (`Nfs6CarModel`) uses it with the location `lighting.json` picks and its environment map, and reads the mesh names,
  properties and JSON files: keep them stable.

## NFS Hot Pursuit 2 PC tracks and their editor (`tracks/<location>/`, `resources/eac/maps/nfs6.py`, `nfs6_race.py`)

- A location folder (Alpine, Medit, Parkland, Tropics) holds every compartment (`compNN.o` the EAGL model, `compNN.viv`
  its floor `mesh.sim` and light glows), `persist.viv` (textures, sky) and one folder per race `levelNN`: the track
  of Tracks.ini `id`, NN = id % 3, + 3 for the reversed race (0x4d7f90). A level: `aipaths.dat` (`Nfs6AiPaths`: the
  road paths and helicopter paths), `level.dat` (`Nfs6LevelData`: the game objects 0x4d8080, then the places read by
  0x4d90f0: grid, AI places, start / finish line, objects, boxes), `drvpath.ini` (`Nfs6DrvPathIni`: the compartment
  chain and each node's fog), `levelG.o` + `level.fsh` (props), `lighting.ini`; `level.rob` is not read. Every
  `level.dat` and `drvpath.ini` of the game writes back byte-exact. Coordinates: the AI paths, `level.dat` and the
  EAGL models share them; the physics' world and `mesh.sim` have z negated (so do `drvpath.ini`'s cop positions). The
  models are right-handed with Y up (a car's front at -Z, its bones `*_LEFT`, `PLAYER` and `door_driver` at -X; the
  lettering of the school bus `tschlbus` reads from outside only so): every export of them (cars, actors,
  compartments, props, the sky, the track viewer's files, the model editor) takes (x, -z, y) of them, a turn
  (`eagl_to_export`), triangles reversed (`eagl_export_triangle`); the layouts' Y-up points (`terrain_chunks.json`)
  are x, y, -z. The game's "Mirrored" and "Backward Mirrored" races (game option 6 = 2, 3) mirror levels 0..2 and
  3..5 as they draw them.
- The race (NFSHP2.exe, decompiled functions and probes in nfs-web `decomp/nfs6/port-work/track-editor/`, the rules in
  `nfs6_race.py`'s docstring): the road paths make a graph (ends within 1 m on every axis meet); every node gets a race
  distance from the first line of `level.dat` kept (0x4ca680, 0x4bb7c0), walking back along the path of the lowest
  `path_type` ending at each node (a tie: file order); a car's race distance is its path's node distances
  interpolated: a circuit counts a lap where it jumps from < 10 % to > 90 % of the lap, a point to point race ends where
  it drops below 0 (0x4c2c20: the line is its finish). The route the editor shows is that walk (`race_walk`),
  stopping at a node with a distance: a loop when that is the line path's start (it starts at its path of the lowest
  index), else the route starts at the node before it. The track streams the chain of `drvpath.ini` around each
  view's current node (current, next, previous, one more ahead drawn; 0x439810, 0x43a150): a car on no floor quad of
  those three compartments is lost (0x43a3f0, `chain_follows`). Compartments overlap (variants of a place: a junction
  with or without barriers, start areas): the files' chains pick one each.
- The editor (`Nfs6AiPaths` a `RouteSpatialEditable`; the level's other files by the resource id, which
  `spatial_edit_resource` records): the track viewer shows every compartment of the location, one chunk each
  (`shown_compartments`: the level's own, then those overlapping them by less than 80 %, number order; made once per
  level, track folder and drvpath.ini picked in Linked files, so the route's edits of the chain keep the chunks), the
  `route_point` edits of NFSU's editor. `Nfs6Race.route_values`: the route written as type 1 paths first in the file,
  split at the other paths' ends at its points (those ends move with their points; a point to point race's from its
  finish on not: the walk back from the finish takes the last path whole) and at a loop's first point;
  `level.dat`'s line and grid (and their tree 99 copies) kept while the route within 25 m of them is unchanged, else
  made again (a circuit's grid 8.5 + 16.7 i m behind the line, 3.3 m to the sides by turns; a point to point race's
  finish kept or 80 m before the end, its grid front at the start point, kept, or 125 m), `drvpath.ini` kept while its
  chain streams the route, else made from the compartments the route passes (`compartment_chain`: node 0 at the
  grid, the level's own compartments first, then the one the route stays on longest; each node's fog the level's node
  of the same compartment's, the cop players' start nodes from their positions). Reverse turns the other paths too
  (points reversed, widths swapped, the racing line offset negated); the other paths ending at an open route's first
  point are turned to start there (else the walk would carry on along them). The values of `level.dat` and
  `drvpath.ini` are `ResourcePath`s of those files: an edit changing them opens them in tabs of their own, saved from
  there (Save of `aipaths.dat` writes it only). "Save as
  track…" (`track_slots`, `save_as_level`):
  the other levels 0..5 of the location of the route's kind (Tracks.ini `loop` of the track id % 3), the three files
  written and the level's other files copied. An unchanged route writes only the road paths on all 24 levels.
- The level's props (`resources/eac/maps/nfs6_level.py`, decompiled functions and probes in nfs-web
  `decomp/nfs6/port-work/track-editor/props/`): LevelManager_Load 0x4d90f0 reads level.dat's game objects
  (GobDefs_Parse 0x4d8080: `Nfs6LevelGob` objects of 36 bytes, `Nfs6LevelGobReference` records, physics records
  `table_78`, `Nfs6LevelGobModel` model records), then dlopens `levelG.o` (textures `level.fsh`). An object (GOBManager
  0x433f40) draws the first EAGL model of levelG.o whose name holds its model record's name (strstr, 0x4d6fa0:
  "000287" -> `levelft.000287`, the render methods `__GPRenderMethod_levelft.000287_<i>`; one name of every
  Mediterranean level has none) turned by the transpose of its quaternion's matrix (0x5ffa30; signs face along their
  roads so: `probe_turn.py`), at its position: a kind 0 object (all of them) is put on the floor under it raised by its
  physics record's height (+0x3c), which the files hold already. Positions are the AI paths' (z not negated).
- The editor's kinds `path_point` ("AI paths") and `flight_point` ("Helicopter paths"; `resources/eac/maps/nfs6_paths.py`):
  every point of the road paths / the helicopter's flight paths, ids `<path>/<point>`, moved in x / y / z; a path's
  end takes the ends joined to it (within 1 m on every axis, 0x4ba7b0) and the files' copies in `nodes` (2 i, 2 i + 1)
  along; nothing else follows (the route, its distances from the paths as they are; level.dat and drvpath.ini kept).
  `moves_others`: a move reloads no chunk, the viewer reads every loaded chunk's handles again.
  The kind `aim_point` ("Racing line", `nfs6_paths.py`): a handle per road point at its position + `aim_offset` across
  the path (`across_of`, 0x4bf880), ids as the road points'; a drag sets `aim_offset` to the way across the path of
  the drag (snapped within 0.75 m to the edges and the centre; the way along counts nothing); the falloff (the
  action `falloff`, kept per resource in `_AIM_FALLOFF`, not a change) makes the points next to a dragged one follow
  it by a cosine falloff; the actions `smooth`, `centre`, `mirror`, `apex` (a run of selected points bent to the
  inside of its corner, 80 % of the width at the middle) change the selected points' offsets as one change each.
  `ai_paths.json` also holds each road's racing line `aim` and the points' `speeds`: the overlays "AI racing line"
  and "AI wanted speed" (`nfs6SpeedColor`, blue slowest to red fastest of the level; `TrackOverlay.pointColors`);
  `Nfs6AimPointComponent` (`handleComponent`, for any selection: `handleComponentSelection`) tells what the offset
  means across the road, warns of one off the edges and holds the falloff and the action buttons. The selection shows the point's fields and its path's name and `path_type` (`nfs6HandlePanels`). The export's
  "ai_paths.json" (`ai_paths_json`, every call) holds every road path with its drivable area's edges (each point's
  widths across its level direction to the next point, the last one's from the point before: 0x4bf680, 0x4bf880) and
  the flight paths: the viewer's overlays "AI paths", "AI path widths" and "Helicopter paths".
- The editor's other kinds (`Nfs6AiPaths`): `prop` (`NFS6_PROP_SPATIAL_EDIT_KIND`: the game objects, in the chunk
  whose floor holds them; moved over the ground, put on the floor under them + their height as the game does, turned
  about the vertical; export rotation (-x, z, -y, w) of the file's (x, y, z, w): the inverse turn, as the game draws
  it, `test_prop_rotation_should_turn_the_exported_model_as_the_game_draws_it`; `ResourcePath`s of level.dat, which
  opens in its tab; `match` `gob`), `terrain` (`NFS6_TERRAIN_SPATIAL_EDIT_KIND`: the vertices of the chunk's
  compartment, its `EaglModel` kind `vertex` through `ResourcePath`s of `compNN.o`, which opens in its tab; ids
  `<chunk>/<vertex>`; several turn around their centre; the floor follows, below), `terrain_polygon`
  (`NFS6_TERRAIN_POLYGON_SPATIAL_EDIT_KIND`, "Polygons", `terrain_polygon_handles`: the triangles of the chunk's
  compartment, its kind `polygon`; ids `<chunk>/<triangle>`, corners the `terrain` handles in the export's order,
  two-sided (the compartments' states cull none), `resource_id` the compartment, `uvs` its vertex records' floats,
  `properties` the model's and `texture_name_offset` (`EaglMeshSpatialEditable.texture_name_offset`: the 4-byte name
  of the mesh's main texture reference `__EAGL::TAR` in `sections_data`); every triangle the export draws in the
  game's 113 compartments, 1037807, but the 504 with two corners at one place). The area follows a selected terrain
  vertex or polygon (`nfs6HandleArea`: the nearest road point in plan). "Edit model": a prop's levelG.o (the
  whole file, its models are no entries an editor selects), a vertex's or triangle's compartment; "Edit texture": a
  prop model's images of `level.fsh`, a vertex's polygons' or a triangle's of `track.fsh` (`persist.viv`).
- The polygon panel (`Nfs6PolygonPropertiesComponent`, `frontend/.../track-map.block-ui/nfs6-polygon-properties/`):
  the texture of the selected triangles' meshes, picked among every image of track.fsh (`area_textures` group
  `track`, keyed by the value of a reference naming the image: its 4 bytes as a big-endian number,
  `texture_reference_value`; the export writes every image of it), a change of the name of each mesh's main texture
  reference; the UVs of one triangle (its vertex records' floats, as the EAGL model editor's). A reference is shared
  by the compartment's render methods drawing that image (the 113 compartments: 4855 references for 4810 images, about
  one per image of a compartment; of the 4256 references of main textures 2411 serve one render method, the others
  2..14: the texture's levels of detail and draw states; 252 are also another slot's texture of a multi-texture
  microcode): they change with it.
  Every change is of the compartments' bytes (a bundle across them), which open in their tabs; the chunk
  fingerprints follow (`compartment_file_digest`).
- The floors (`resources/eac/maps/nfs6_floor.py`; the decompiled functions in nfs-web
  `decomp/nfs6/port-work/track-editor/d_track_funcs.c`): `compNN.viv` mesh.sim, separate geometry whose corners lie
  on the compartment's drawn vertices (2470 of the 2472 of Parkland comp01): 64-byte quads (most of them triangles,
  their last corner repeated; corners stored to 1 cm), each with light bytes, a normal (x 32767 truncated: the
  diagonals' cross product, negated, 96 % of the files' exactly, small triangles' not) and edge flags, then a grid
  (0x43ba80: 32 m cells centred on the least corner, round(extent / 32) + 1 of them; each cell lists the quads whose
  x / z box meets it, the ones with a border edge swapped in first: the same bytes as every file of the game, all
  113). A moved drawn vertex of a compartment, in the track viewer's terrain mode (`terrain_move_values`) or the
  compartment's own model editor (`EaglMeshSpatialEditable.spatial_move` for a `compNN.o` next to its `compNN.viv`,
  `is_compartment_model`), takes the floor corners at it (1 mm) along, the moved quads' normals and the grid made
  again (`compartment_floor_values`: `BytesAt` of the item, the whole item when the grid's size changed;
  `compNN.viv` opens in its own tab); the vertices moved in one change once after them (`compartment_floor_follows`,
  `after_batch`), each matched against the floor as it was (two vertices changing places keep their corners apart). `location_floors` reads a floor with unsaved changes from memory (the route
  walk, the props' placing, `race_ground.json`). The props stand on the floors: the game puts them there at run time.
  The light bytes and edge flags stay; the road paths' heights stay (the game's files have them up to 60 m off the
  floors).
- The track viewer's export (`Nfs6AiPathsSerializer.serialize_chunks`, `serializers/misc/nfs6_track.py`, adapter
  `NFS6_TRACK_ADAPTER` of `frontend/.../track-map.block-ui/nfs6-track.ts`, drawn by `Nfs6TrackMapEntity`, below):
  chunks of the shown compartments with a model file (`Nfs6Race.chunk_numbers`, which the handles' chunks index too;
  `chunk_compartments`), each "terrain_chunk_<k>.bin" / ".json" (`write_nfs6_meshes`: a part per render method in
  world coordinates, export axes, its microcode, state group and draw list place, every texture with the coordinates
  it reads (`uv<i>`), the colours as stored, a ScrollTexture's scroll; the compartment's number and `fog` of its
  first node of drvpath.ini, `nfs6_compartment_fogs`, null out of the chain) with the props over their floors as
  dummies of `_extra.json` (`model_ref_id`
  `levelft-<name>-<digest of levelG.o>`: "props/<id>/", OBJ, an edited levelG.o gives new folders; `gob` the object's
  index); a chunk's fingerprint covers its compartment (the file, its data in memory while it has unsaved changes,
  `compartment_file_digest`), its fog and its props; every image of the compartments' track.fsh (prefixed `t`: the
  polygon panel's choices) and every texture of the props (prefixed `l`), `terrain_chunks.json`
  and persist.viv's "sky" (skyg.o, sky.fsh's textures prefixed `s`) and "persistent" (trackg.o) mesh files
  (`nfs6_persist_models`) once per set of compartments (`track_state.json`), `race_route.json` (`Nfs6Race.route_json`:
  route, grid and line markers, other road paths, off-floor points, the chain), `race_ground.json` (the chain's floor
  outlines; `chain`: each node's chunk, `floors`: each one's outline edges) and `ai_paths.json` (every road path and
  flight path) every call; `asset_sources`: `track.fsh`, `level.fsh` and `sky.fsh` (the textures drawn again when one changes in
  its tab). The conversion (`serialize`) exports the chain's compartments only, OBJ / GLB with their main textures,
  without props. Not traced: the physics records but their height; `lightglow.dat` of `compNN.viv` (not read); the
  kinds of `level.dat`'s boxes and actors' unknown fields.
- The AI's data of a level (decompiled in nfs-web's Ghidra project with `decomp/g nfs6 NFSHP2.exe`; AI code
  0x4a8000..0x4d9000, LevelManager 0x4d90f0..0x4da000, held at `*(DAT_0083c024 + 0x18)`): a road path point is
  position, `left_width` / `right_width` (the reader 0x4c6fe0 keeps 0 for a wrong-signed one), `aim_offset` (the
  racing line: the AI steers at position + offset across the path, the same frame as the widths, 0x4bf880 / 0x4bf100)
  and `target_speed` (m/s, at least 10: the look-ahead 0x4be990 blends the two points around the distance; the racer
  scales it by its skill / class / race factors of `AI/racetune.ini`, 0x4c4bb0); the object makes the point's
  distance along the path (0x4bf620: its +0x1c, the 3D length so far; the file has none). A path's `speed_limit`
  (44.703) and `start_node` / `end_node` are kept and never read. `level.dat`'s tables: `gob_definitions.paths` kind 20 =
  the drive path (the points of `gob_definitions.points`; the nearest point of it, 0x4d8aa0 / 0x4d8b30, is the index
  every AI location and racer (`+0x1f30`) has: cops, roadblocks and car resets rank along it; kind 16 paths are read
  by nothing found); `cop_places` (table 1: the cop manager's locations, 0x4af620 / 0x4af800 / 0x4afac0: the first
  free one ahead of the chased racer, out of the human players' sight by `copSpawnDistanceThreshold`),
  `bust_places` (table 2: where the busting scene's characters stand, 0x4ac370 / 0x4ac7d0 / 0x4068a0),
  `roadblock_places` (table 3: the roadblock manager's locations, 0x4af450: free, ahead of the racer, further from the
  players than `Roadblock.playerDistance`), `sky_places`, `spheres` (areas the cop radio names the chased racer's
  position by, `id` the voice-over's area: 0x523320 / 0x524c40; `instances` are the level tool's copies of them,
  read by nothing), `boxes` (walls in the world's coordinates, z negated against the AI paths: crossed by the
  physics' moves, 0x43f990, and put on the AI's 40 danger directions, 0x4b71c0), `actors` (sea gulls, windmills and
  the people of Mediterranean level 01: `ActorDef/<actor>.adf`, 0x4063f0 / 0x4012b0). The AI's tuning files are
  `AI/AIChaseDefs.ini`, `AI/AIRacers.ini` and `AI/racetune.ini` (not parsed).
- How NFSHP2.exe draws a level (decompiled functions, the microcodes' shader listings and `ett.py`, the reader of
  `EAGL/eaglrm.o`'s ETT objects, in nfs-web `decomp/nfs6/port-work/track-look/`): every render method by its microcode,
  technique 0 (vs.1.1 / ps.1.1, EaglEtt_ReadObject 0x5688f0): texels x the vertex colour, no doubling;
  NamedTexture / Mirror (slot 0) / ScrollTexture (coordinates + scroll x the race seconds, `gTimeFactor` = frames / 60)
  one texture, NamedGouraud the colour, ShadowTexture / TwoShadows the textures' product (shadow maps of their own
  coordinates), BlendedOverlay the second texture blended into the first by the third's alpha, BlendedWithShadow the
  second and third by the fourth's x the first; texture i reads the coordinate set n - 1 - i. The models' states
  ("State::opaque::State"..., GifState_Apply 0x5538e0) blend SRCALPHA / INVSRCALPHA with alpha test GREATER 16, z
  LESSEQUAL with writes, no culling; the multi-texture microcodes are opaque without alpha test. A model's draw list
  (0x54e390, `_eagl_draw_groups`) groups the render methods by state ("opaque", "opaqueLOD", "alpha1".."alpha5" and
  their LOD ones; the k-th group header the (k - 1)-th state's): Nfs6Track_Draw 0x439810 draws, per view, the current
  node's compartment, the next, the previous and one more ahead, each with "opaqueLOD" then "opaque" (0x437870), then
  their alpha states together (0x437980); the LOD states only at graphics details above 1. Then the sky (skyg.o, 12.4
  below the eye) and trackg.o (Nfs6Persist_DrawSkyAndTrack 0x4387d0), the view cleared to black before (0x4d79d0).
  Fog (Nfs6Fog_Apply 0x436640 with the current node's `[effectsN]` Sun* keys, 0x43a780): the vertex shaders'
  2^-(c16.w x the eye depth), c16.w = density x 1.2011224 (mode 2, 0x567bed), density SunFogDensity x 0.01, the sky's
  SunFogSkyDensity x SunFogDensity x 0.04. Neighbouring compartments repeat their border triangles (and alpha meshes):
  the fixed draw order keeps the same one in front.
- `Nfs6TrackMapEntity` (`nfs-three-lib/nfs6-track-map-entity.ts`, its materials `nfs6TrackMaterial` of
  `nfs6-track-shading.ts`: the microcodes' pixel shaders in display values, `nfs6TrackPixel` their TS twin; spec
  `nfs6-track.spec.ts`): the chunks' parts in the game's order (`nfs6TrackRenderOrder`, every material blended), the
  fog of the camera's node (the chain graph's, else the chunk whose box holds the camera), the sky at the camera after
  the track over the game's black clear, the persistent model, the props (OBJ, `Nfs6TrackPropsController`) as
  NamedTexture; "Scene": Sky (the game's / the viewer's), Fog, Track detail (the LOD states). The adapter streams the
  chunks as the game (`nfs6ChainGraph`: the camera's node moved as 0x43a3f0 moves a car's, by the floors of
  race_ground.json; the node's compartment, the next, the previous and the next but one), "Every compartment" loads
  all around the camera; the far plane 12 km (the skies reach 11.3 km). Not drawn: the sun glow / flare, the light
  glows of compNN.viv, Mirror's slot 1 (u mirrored: no track view selects it).

## NFS Hot Pursuit 2 PC actors and the editing of EAGL models (`resources/eac/geometries/nfs6.py`)

- Actors `actors/<actor>/Model<m>/model.o` (people, animals, the cop and perp figures, the drivers, `Tr00`..`Tr11`,
  `EventTree2`; skinned, `EASTexture_Skin`, with `animbank.o` next to the model folder, not read): NFSHP2.exe 0x401000
  reads the actor's definition `actors/ActorDef/<name>.adf` (`[actor]`: `actorName`, `modelNumber`, `textureNumber`)
  and the textures `Tex<textureNumber>.fsh` next to the model (the car drivers: `Model1`, `Tex1.fsh`, 0x42e490).
  `nfs6_actor_texture_archive_name` (`serializers/geometries.py`): of the first definition by file name naming the
  actor and model, `Tex1.fsh` without one; the linked file `NFS6_MODEL_TEXTURES` offers the other `Tex*.fsh`. The
  export of a model which is no car writes the normals of a vertex format with them (actors: OBJ `vn`).
- Model editor (`EaglModelBlockUiComponent`, every EAGL model: cars, actors, track compartments, sky; the car controls
  and LOD filter for a car only): `EaglMeshSpatialEditable` (`_EaglMeshLayout`, a `VertexRecordLayout` read once per
  loaded model; positions, normals and texture coordinates read from the bytes each time; skill
  `read-block-framework`). A vertex is a place of a mesh (render method): its
  vertex records there (texture seams, hard edges, the two sides of a double-sided face) move together; the records
  are grouped by the normal they have when read (split normals: a group per flat face and side, a smooth surface's
  records one group); "Auto normals" per group, each triangle's side the one its corners' normals face (the Dog
  actor's strips wind both ways: 36 of its 216 triangles). Triangles: the strips' ones, corners in the export's order
  (reversed); parts: the mesh index of the exported names (`mesh_<i>_<texture>`, a car's
  `<lod>_<i>_<geometry>`); texture coordinates: the main texture's UV set. Export space: (x, -z, y) of the game's
  axes, every model (`eagl_to_export`). Every change is a `BytesAt` of `sections_data` (the `.data` section).
  `EaglPolygonPropertiesComponent` (`eagl-polygon-properties/`): the meshes of the selected triangles (one shader and
  texture each), the UVs of one triangle in texels (a byte change of its records' floats, `float32Bytes`).
  Dummies (`EaglSkeletonSpatialEditable`, the edit kind `dummy`): a car model's are the bones of the skeleton.o of its
  car.viv (else next to it, then opened in a tab of its own by a move; `spatial_edit_resource`,
  `nfs6_car_skeleton_id`), the export's dummies
  (`is_eagl_dummy_bone`), ids the bone names, car export axes; a model with meshes has none (an actor's skeleton skins
  them). A move writes the bone's local translation (record +0x20, in the parent's axes) and its inverse bind pose
  translation (+0x60), and the inverse bind poses of the bones under it (they move along: the cop lights under
  `copjoint`); bone names are unique per skeleton in every car. The glows and light bones follow a drag
  (`Nfs6CarMeshController.moveDummy`).
- "Edit texture" of an EAGL model's triangles (`EaglMeshSpatialEditable.mesh_polygon_textures`): the main texture of
  their mesh in the model's FSH (`find_eagl_texture_archive`); a car's `skin`: the image `skin` of each skin's FSH
  (`find_nfs6_car_skins`). The track viewer of a level selects no props: it offers none.

## NFS Hot Pursuit 2 PC car specs (`Cars/<car>/*.ini`, `Cars/*.ini`, `audio/sfx/cartable.viv`)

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
  `Nfs6CamerasIni`, `Nfs6RearViewIni`, `Nfs6ReflectionIni` (picked by name in a `Cars` folder, `nfs6_car_ini_class`),
  every key described from NFSHP2.exe (nfs-web `decomp/nfs6/NFSHP2.exe.gzf`: `CarIni_*`, `HCVehicle_*`, `Ini_*`,
  `Cameras_*`...: reader, default, where it goes, users; keys the game never reads say so). Each section block gets a
  class of its own (`Nfs6CarIniBasic`..., `NFS6_CAR_SPEC_SECTIONS`) so the docs list its keys. CarIni_Load 0x422bd0
  picks the physics file by the car's role: `car_hp.ini` for role 1 (a local player's car whose race record +0x40 is
  0x10, labelled "NFS" + text 0x2dd on the grid: most likely the NFS Edition) and for every car with the launch option
  `-hp`, `car_cop.ini` for role 3 (most likely the AI police) and with `-cop`, `carracer.ini` for role 2 (most likely
  the AI racers), `car.ini` otherwise; [audio] always from `car.ini`. `Nfs6EngineAudioTable` ("CRDl", the items of
  `audio/sfx/cartable.viv`, `Cars/cartable.viv` an unread copy; also a `BigfBlock` item block): engine sound slots,
  self-relative table offsets, 512-byte volume / pitch tables; the game reads volume entries 32 (MinRPM) .. 436
  (RedLine), 32 + sound index x 408 / 128 (0x51d224), and never the pitch tables.
- Conversion: `IniFileSerializer` writes `<file>.json` (the values, sections as objects, groups as lists; no layout)
  and imports it back over the loaded file (layout kept) or as a new file; `Nfs6EngineAudioTable` goes through
  `CompleteJsonSerializer` (every field, imported back byte-exact).
- Tyres: the lateral force and aligning moment curves are not in any file: `TypeCode` picks a record of the exe's tyre
  table 0x691890 (13 types, name, base type (no reader found), two curves of 25 entries; not bounds-checked; copied into
  `TIRE_TYPES` of `nfs6-car-specs.ts`), the section's ForceScale / SlipAngleScale / AligningMomentScale scale it
  (0x423f30, 0x424080: entry i at (i + 1) x 2 degrees / SlipAngleScale, load factors of the wheel load; inputs, from a
  read log of the functions run in an emulator: the slip angle wheel +0x14, record +0x28 / +0x24 / +0x2c, the curve,
  the load +0xe8, the camber +0x18, record +0x1c = 0.01, the grip factor +0x10c, nothing else). Both are x the wheel's
  grip factor of SectionWidth (+0x10c = clamp(sqrt(width / 215), 0.9, 1.5), HCVehicle_SetupWheels 0x414a50: wheels at
  HCVehicle +0x79c, 0x128 bytes each; +4 the tyre record, +8 the brake record) and get the camber term +0x18 x 180 x
  0.01 x load added to their size before the sign (the moment x 0.15): +0x18 = |the body's roll +0x170 (turns) x 1.05|
  front, x 1.02 rear, at most 1/12, 0 off the ground (HCVehicle_TyreForces 0x426600, the previous step's roll), so it
  adds grip at every slip angle on every wheel. Slow speeds (0x4277d0, S = |+0xc3c| + |max(+0x70, +0x74) x yaw rate x
  2 pi|): below 0.25 m/s no curve (lateral = mass / 4 x car +0xc4c, the -30 x sideways speed of 0x4279f0; no moment);
  below 6 m/s, while the slip ratio +0x20 < 0.15, the slip angle is slip x f + (1 - f) x sin(slip) / 120 turn, f = (S -
  0.25) / 5.75 (stored back to +0x14); above 6 m/s a lateral force of at most 10 N is 0; a punctured wheel's (mask
  +0x1f10) lateral force x 0.5. The aligning moments act only through |M0| + |M1| + |M2| + |M3| against the yaw rate
  (0x4280d0, checked in the emulator); (M0 + M1) / 2 signed goes to 0x416c90 (most likely force feedback). The table
  repeats curves (7 and 11 one record but for the name, 2 their lateral force, 3 and 8 one aligning moment:
  `TIRE_TYPE_LABELS`) and has no longitudinal ones. The tyre code runs in HCVehicle_Update 0x424f70 only with two or
  more wheels on the ground (0x4251b9) and the body conditions 0x42517b / 0x425186 (not traced).
- Tyre friction: the loop at 0x4252a0 (EDI walks the wheels from their +0x7e, so their +0x110 is `[EDI + 0x92]`) sets
  the static friction +0x88 = the surface's static grip x clamp(the grip factor, 0.95, 1.05) x PeakFriction (+0x110),
  the sliding +0x8c the same with the sliding grip; the surface +0x84 (byte +0x7e & 0x1f while +0x48 is set, else 0)
  in the table 0x6943a8 (0x43e400: 23 records of 0x30 bytes, static grip +4, sliding +8, named by the force feedback
  keys of 0x43e000: 1 kPAVED_SURFACE 1.0 / 0.95, 2 GRAVEL 0.8 / 0.65, 3 GRASS 0.7 / 0.5, 6 WATER 0.5 / 0.3, 8 ICE 0.1 /
  0.08, 22 kSurface_Tar 0.1 / 0.06). Entry 1 for every surface when 0x414160 is true: no controller at car +0x1f34, or
  one of a kind other than 1 (built from AI::AIPlayerProto, 0x4c98f0) or 2 (AI::PlayerCopProto, 0x4c1980): most
  likely every computer-driven car (it also gates the slip ratio curve and a RearSlideFactor term, 0x42558e). The wheel
  reset 0x4258e0 sets 1.0 / 0.8 until then. PeakFriction's floor (CarIni_ReadTire 0x422a63: the curve's peak x
  ForceScale / 4000, 1.425 x ForceScale for TypeCode 10, above most shipped values) makes the friction on paved road
  match the curve's peak at a 4000 N load. The friction circle 0x427c50 (checked in the emulator): a combined force
  above static friction x load is scaled by sqrt(0.99 x sliding friction x load / force), the moment by sliding x load
  / force; then, only for such a force, below 18 m/s, with a slip ratio and 0x414160 false, the lateral x
  curve^SlipRatio (record +0x108), the longitudinal x curve^0.25, the moment x curve (0x427ab0's slip ratio curve). At
  the static loads on paved road it cuts the peak of 198 of the 226 shipped tyre sections (median 6 %, up to 17 %); a
  tyre wider than 237 mm outgrows its friction (grip factor above 1.05 on the curve only). TractionCoefft acts on the
  wheel spin only (0x427dc0): a driven wheel in gear is first turned towards the engine's speed through the gears
  (+0xa8, 0x4295e0), then pulled back to the rolling speed in full while the combined force (before the circle) stays
  at most TractionCoefft x static friction x load, less above it, x 0.3 on a punctured wheel: wheelspin and locking.
  The drive force is torque / rolling radius whatever the spin (0 above the gear's red-line road speed, in reverse
  above its limit); with a front drive share (+0x230 != 0) a rear wheel's longitudinal force above (slip ratio < 1 ?
  static : sliding) x load moves to the front wheel of its side (2 -> 1, 3 -> 0) up to that wheel's unused friction
  (0x429847, checked in the emulator). Brakes (0x424950): the ABS foot brake and wheels below 0.25 m/s are capped at
  sqrt((static x load)^2 - lateral^2) x radius and can't lock; the handbrake, rev limiter and non-ABS brakes are not; a
  non-ABS front brake x (1 - (4 |slip angle|)^0.15). The spin and the friction circle run while the global byte
  0x7221ed is set (0x4d00a0 sets it when the race clock passes the start time: most likely the end of the start
  countdown; while clear the cars' velocities are zeroed, 0x42534f).
- Wheel loads (wheel +0xe8, rebuilt every step; the suspension writes none, it gives the lean angles and contacts):
  0x425c30 the static share (Mass + 40) x 9.81 x FrontGripBias / 2 per front wheel, x (1 - FrontGripBias) / 2 rear, a
  bank term of +0x1cc (x (9.81 + min(|sin(bank) x v^2 / +0x70c|, 10)) / 9.81 plus a side shift; 0 on a level contact
  plane), a lifted wheel's load to its axle partner or the other axle; 0x426e60 the longitudinal transfer (above 0.02
  g: h' / WheelBase x (Mass + 40) / 2 x the previous step's deceleration, h' = HeightOfGravity x 0.909) and the lateral
  one (above 0.02 g and S = 6 m/s: the previous step's sideways acceleration / the axle's track x max(h' - 0.8 x the
  axle's tyre radius, 0) x the axle's load / 9.81); 0x4271a0 the lean (above S = 0.25 m/s: sin(roll) x the sprung
  weight Mass x 0.9 x 9.81, the front wheels x RearRollStiffness / sum, the rear x FrontRollStiffness / sum, and a
  pitch term); 0x424660 the drag's pitch moment and body lift; 0x424530 downforce; each clamped at 0 (0x425c30,
  0x426e60, 0x4271a0 checked in the emulator).
- Car geometry INI files: geomdata.ini draws a geometry while lodoff < L <= lodon (0x432450), L = 100 x (1 - camera
  distance / D), D = 100 m (50 m at graphics detail 0), at most 65 at graphics details 0 and 1, 100 in the front end
  (0x432500): levels, not distances; ADDON_ geometries only with the skin's vehicle.ini `addons_enable` and among the
  first `geomnum` (0x42eb60). bounds.ini `[boundsnormal]` max_x / max_y / max_z are the rigid body's half sizes (inertia
  with BodyShape, corners; min unused), the whole box places the 10 damage zones and sizes the splat shadow and the view
  test; `[boundsaddon]` has no reader. Cars.ini holds at most 64 cars, names of at most 11 characters (record +4,
  mfrname's id at +0x10).
- GUI: `Nfs6CarIniBlockUiComponent` (`frontend/.../editor/eac/nfs6-car-ini.block-ui/`; the exe's formulas in
  `nfs6-car-specs.ts`: torque curve fill and lookup, gearing, drive force, shift speeds, the gearbox model's top speed
  (`modelTopSpeed`, 0x419d70; the "Top speed" tile caps it by SpeedGovernor as an estimate), aero, the tyre records by
  `attach` (`tireRecords`), the rolling resistance of RollingResistanceFactor (0x426c20, signed, at the loads after the
  aerodynamic ones; the gearbox model's resistance ignores it), steering limit (clamped 0..1 as 0x4289a0) and steps,
  the drive layout named by the front share the exe keeps; force axes `softMin: 0`, so values a file makes negative
  show below 0). The tyre chart: each axle's wheel by slip angle at a picked road (`NFS6_SURFACES`), speed (default 60
  km/h; `slowSpeedSlip`, no curve below 0.9 km/h, a notice says so) and turn (cornering g, body roll, outer / inner
  wheel: `wheelLoadAtSpeed` with `Nfs6Cornering`, `camberOf`), the curve with the camber term (`tireLateralForce`)
  through the friction circle (`frictionCircle`, `tireFriction`, `peakFrictionOf`), the curve before the circle where
  it differs (no legend entry otherwise), the aligning moment as its size, friction and wheelspin lines
  (`spinThreshold`); the tyre table's Friction column is PeakFriction (floor applied, in brackets) x the grip factor
  clamped to 0.95..1.05. The key descriptions (`nfs6_car_specs.py`) and the editor's notes, hints and tooltips are
  short plain text for players and modders, without addresses, each rewritten whole when a fact changes (skill
  `nfs-resource-formats`, "Descriptions"); the evidence stays in the code comments of `nfs6-car-specs.ts` and
  nfs-web's `decomp/nfs6/port-work/car-specs/verify/` reports. `IniFileBlockUiComponent` (`editor/common/ini-file.block-ui/`, every `IniFile`: sections, keys with units, defaults
  and descriptions, groups and other keys), `Nfs6EngineAudioBlockUiComponent` (the CRDl tables on charts: volume by
  table entry, the read entries 32..436 marked; the pitch tables, not read by the game).
