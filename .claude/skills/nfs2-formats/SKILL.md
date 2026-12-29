---
name: nfs2-formats
description: "Use when working on NFS2 / NFS2 SE files: the skies (`.HRZ`, `spherical.png`), the track editor (TRK / COL spatial edits, sound sources, AI files), GEO car and prop models (node extras, 3Dfx normals, the wheel fix, vertex and polygon editing), car physics and AI data (`P*.DAT`, `SIMTUNE.DAT`, car AI, `TRAFCFG.DAT`, `PRSONAL.DAT`, `.QDA`, AI speeds / lanes, `replay.rpy`, the `.DES` field descriptions), the TRK export's `collision.json`. Readers in nfs2sen.exe / nfs2sea.exe, GUI editors, the keys nfs-web reads."
---

# NFS2 / NFS2 SE: sky, car models, car physics and AI

> Keep this file in sync with the codebase: if something here is wrong, stale, or missing, fix it
> as part of your change. Describe only the current state, dry and reference-like — never
> change-log prose ("used to be X", "was migrated", "no longer exists"). If something's gone,
> remove its mention instead of noting its removal.

Related skills: `track-viewer-and-3d-export` (TRK levels of detail, road lines, texture names and UVs),
`eac-images-and-audio` (SHPI images, BNKl banks, music).

## NFS2 / NFS2 SE sky (`TRACKS/SE/3TR<nn>.HRZ`, `TRACKS/PC/TR<nn>.HRZ`, the first 8 images of `TR<nn>0.QFS`, `SKY.FSH`)

- `serialize_sky` writes `spherical.png` (TNFS layout) next to the PNGs of `TRACKS/SE/TR<nn>0.QFS` / `TR<nn>0M.QFS`,
  so also into `TR<nn>.TRK/textures/` (nfs-web loads that one), with `library/utils/eac_horizon_to_spherical.py`
  (`horizon_archive_kind`, `serialize_horizon_sky`; NFS2 SE, NFS3 and NFS4 share EA's horizon code `hrzsku.c`, the
  module docstring has the drawing order and what is verified). The settings file and `SKY.FSH` are the archive's
  linked files `EAC_SKY_SETTINGS` / `EAC_SKY_TEXTURES` (read as in their tabs, `ShpiArchiveSerializer.linked_files`). Settings `Nfs2SeHorizonInfo`
  (`resources/eac/horizons.py`, exported as `.HRZ.json`). Verified in nfs2sea.exe (the 3D accelerated build; nfs-web
  `decomp/nfs2/nfs2sea.exe.gzf`, `Hrz_*` names): ring point k at heading angle + k * 22.5 deg (clockwise from +Z),
  every point projected at the flat projection distance D (a height h at elevation atan(h / D) in the texture),
  heights as 16.16 fractions of the Gouraud height, the cloud dome `CLD<track>` (tracks 2..7; one tile per grid cell,
  added with Glide (source alpha, one), track 7 alpha blended at 0x7f). `TRACKS/PC` (`TR<nn>.HRZ`, `Nfs2HorizonInfo`,
  the software renderer of nfs2sen.exe, `nfs2_sky`, kind 'nfs2'): flat sky colour above the band, flat horizon base
  colour below the pixmap base, the strips stretched from the pixmap base to the top (hrzsku.c 0x472a70, the module
  docstring); the black horizon flag (TR08) makes it all black, as NFS2 SE's 3TR08.HRZ.

## NFS2 / NFS2 SE car models (`CARMODEL/PC/*.GEO`, `<model>.geo` items of `SIM/CARDATA/CARDATA.VIV`)

- `GeoGeometrySerializer` splits each GEO part by texture (`part_hp_<n>__<texture>`, `part_mp_*`, `part_lp_*`) and
  writes node extras on each sub-mesh (`geo_sub_mesh_properties`, `Scene.object_properties`): `geo_part` (part index
  0..31), `geo_part_pos` (the part's `pos`, its pivot, on the GLB axes: `[x, z, y]` of the GEO), `frames` (texture
  animation frames, >= 1: tyres 4, brake lights 2) and `color_keyed` (polygon flag bit 3). A key whose value differs
  between the polygons of a sub-mesh is left out with a warning (none in the game files). Materials as nfs-web draws
  the cars, those of TNFS (`tnfs_material_look`): unlit, nearest, clamped, cut out at alpha 1.0. nfs-web reads these keys:
  keep them stable. Flags and part meanings: `resources/eac/geometries/nfs2.py` (verified in nfs2sen.exe).
- Vertex normals (GEO files have none): `geo_vertex_normals` computes them as nfs2sea.exe (the 3Dfx build) does at
  load for its car reflections (`R3DCar_ComputeVoodooNormals` 0x46ed80, nfs-web `decomp/nfs2/nfs2sea.exe.gzf`; the
  rules in its docstring and in `GeoGeometry`'s description), for every GEO, in the game's axes from the raw 8.8
  vertices; written as OBJ `vn` and GLB `_GAME_NORMAL` (`add_glb_vertex_attributes`) on the parts the exe gives them
  (polygons, < 126 vertices, < 66 polygons), none on the others. A vertex of no polygon keeps (0, 0, 0). nfs-web's
  `Nfs2CarMeshController` draws the 3Dfx reflections from them.
- GUI editing of GEO models (cars and the track objects among them, `LOG`, `BOX`, `CRAT`...: medium poly parts only;
  `GeoGeometryBlockUiComponent` in the model editor, skill `track-viewer-and-3d-export`): `GeoGeometry` is a
  `MeshSpatialEditable` (the vertices and polygons of the 32 parts numbered on from part to part; export space
  [x + pos.x, z + pos.z, y + pos.y] as the OBJ; polygon handles in the drawn order: the stored order with
  `flip_normal`, else reversed, 3 corners for a triangle; a handle's part its index in `parts`, the component's
  `meshPartFunction` the same index of an exported mesh, `geoMeshPart`: a position two parts share (114 of MCF1.GEO) is
  a handle of each, moving its own part's mesh); a vertex move is stored relative to its part's `pos`, in
  8.8 fixed point (1/256 m, clamped to +-128 m). `GeoPolygonPropertiesComponent` (`geo-polygon-properties/`) edits
  the selected polygons, of any parts, in one change: texture (the images of the QFS, from the export's MTL),
  animation frames (1 stored as 0), `double_sided`, `flip_normal`, `color_keyed`; it shows the texture with the
  corners where the export maps them (by `uv_flip`; `uv_flip` and `is_triangle` stay in the fields) and the
  frames' texture names (`frameTextureName` of `Nfs2CarMeshController`). The "Car features" and "NFS2 paint" controls
  are a car's only (racers and traffic: polygons outside the medium poly parts), a track object's model has none.
  `Nfs2CarMeshController` draws a car from the `CarMeshController` inputs: `update(deltaMs)` counts the 64 Hz sim
  ticks and draws the inputs as the exe's fields (forward / horizontal speed 16.16, the steer of the angle at the full
  factor, `NFS2_STEER_RADIANS_PER_UNIT`, brake 0xff, wheelspin / front wheelspin, locked wheels bits 1 / 2, race state
  0, no crash vibration), a frame with a tick as the exe's frame in which the sim ticked (frame counter and wheel
  bounce once); `applyDrawState(state, simTick)` draws the exe's raw fields instead. `wheelPositions`: the wheel
  objects' boxes (a rear wheel's pivot is its inner part's position, near the car's middle); `setWheelLift` lifts a
  wheel object, its bounce on top.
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

## NFS2 / NFS2 SE track look (`serializers/misc/nfs2_track_shading.py`, nfs-three-lib `nfs2-track-shading.ts`)

- The reference is nfs2sea.exe, the 3Dfx (Glide 2) build (nfs-web `decomp/nfs2/port-work/track-look/NOTES.md`); the
  software renderer nfs2sen.exe shades by palettes. NFS2's (not SE) tracks are drawn by the same rules.
- Corner shades: a TRK / prop polygon's `texture2` (u16 +2) is copied into the draw record (BWorld 0x448357); slot k
  (+0xc..+0x18 = vertices [v1, v0, v3, v2]) gets the 3 bits at 4 + 3k, grey s x 0x18 + 0x32 = 50..218
  (R3dfx_PolyQuad 0x42b6b0; `nfs2_slot_greys`, `nfs2_polygon_corner_colors`). Every corner 218 (`NFS2_UNSHADED`) on an
  animated texture (0x4483c7) and a special prop (FUN_004473e0 type 4); a road line has the shades of its road polygon
  `polygon_idx` (0x45c063). NFS2 TRKs have 0xffff (all 218). The export writes them as vertex colours.
- Every polygon: texel x vertex colour (no 2x), blended SRC_ALPHA / ONE_MINUS_SRC_ALPHA, alpha test GREATER 0x10 (the
  colour key 0x7c0 of the 0565 images, alpha 0 in the PNGs), bilinear without mipmaps, clamped (grTexClampMode CLAMP
  on s and t; only the cars' reflection pass wraps), no culling (types 8 / 9 both R3dfx_PolyQuad, which culls none of
  them). `track_shading.json` `textures` (`nfs2_texture_kind`): `translucent` the 32-bit QFS images (partial alpha),
  `keyed` the 16-bit ones with colour key texels (read as transparent pixels). The screen's gamma 1.5 (0x4086b7,
  grGammaCorrectionValue): the viewer draws x ^ (1 / 1.5).
- Texture load (FUN_004355b0, `Texture.c`): every image resampled to a square power of two; a 16-bit 0565 one to
  ARGB1555 (FUN_00435700: 0x7c0 -> 0, transparent), a 32-bit one to ARGB4444 (FUN_00435850): its colour key
  0xff00f800 / 0xff00fb00 (green, opaque in the file and the PNG: TR04's, TR05's and TR08's flames) -> 0, a texel 0 ->
  0xf000 (opaque black; no NFS2 track image has one). The viewer's shader applies the 32-bit rules to the four texels
  it filters of a 32-bit image's texture (`nfs2LoadedTexel`, `userData.nfs2Image32`: an animation's frames may be of
  either kind; no canvas readback: anti-fingerprinting noise) and draws the `keyed` and `translucent` materials after
  the opaque meshes, back to front (a bilinear edge of partial alpha blends over what is behind it, not over the sky
  drawn before it; every material sorted put big terrain meshes after small props, by their centres).
- Animated textures (`flags.animated` of the COL textures_map record): frame (g_sim_tick / `animation_delay`) %
  `animation_frames` of the QFS images from `texture_number` on, 64 ticks per second; only props use them (no terrain
  polygon). Material `<first frame>@a<frames>x<delay>` (`nfs2_animated_material`), frames in `track_shading.json`
  `animations` (`fps`, `frames`), played by `Nfs2TrackMapEntity` at the race time.
- Fog: Glide's EXP table fog, 1 - exp(-d x eye depth in metres); per track number (`nfs2_track_number` of `TR<nn>`)
  a colour and 20 tables d0 + i (d1 - d0) / 20 (Hrz_SetTrackFog 0x42cd64, `NFS2_TRACK_FOG`), the table and colour of
  the camera's slice picked every frame by FUN_00429170 (`NFS2_FOG_ZONES`, made from its disassembly by nfs-web's
  `fog_zones.py`; tracks 0, 4, 5, 7), else table 0 (`nfs2_track_fog`). The viewer takes the slice nearest to the camera.
- Sky (Hrz_DrawHorizon 0x42daf0): drawn first without the depth buffer; the gradient unfogged (oow 0.99999), the
  clouds fogged at their eye depth, the earth and strips at 100 m (oow 0.01; TR00 unfogged: `band_depth` 0). The
  export renders it as layers (`write_nfs2_race_sky`: `nfs2_race_sky` of `NFS2_TRACK_HORIZON` `3TR<nn>.HRZ` with
  `NFS2_TRACK_SKY`'s `CLD<nn>`, or `TR<nn>.HRZ`; `sky/sky.png`, `sky/clouds.png`, `sky/band.png`).
- `track_shading.json` (`TrkMapSerializer._write_track_shading`, written by `serialize` and `serialize_chunks`, the
  latter only when the data or the linked files changed): `format_version`, `gamma`, `alpha_reference`, `textures`,
  `animations`, `fog` (`color`, `densities`, `zones`, `band_depth`), `slices` (the COL slice centres, game axes),
  `sky` (`images`, `band_depth`, `cloud`). Scene options: Sky (the game's / the viewer's), Fog.

## NFS2 / NFS2 SE track editing (GUI's track editor)

- Animated props (props of type 3, nfs2sen.exe Anim_Play 0x42f700 from BWorld_DrawProps 0x435d10, mode 1 at
  g_sim_tick): sim ticks (64 per second, 0 at the race start Sim_Start 0x45f400 and a restart) per keyframe `anim_delay`
  (6 when 0 or above 400, `animation_frame_duration`), keyframe k = (t / per) % (n - 1) lerped to k + 1 (components of
  positions and quaternions): the last keyframe only ends the last interval, then the first follows at once (TR05's
  windmills turn their 4 blades 90 degrees a loop). No animation waits for a trigger: the moving ones loop from the
  race start (TR05's roller coaster car 27 s, TR03's monorail of the COL 34 s, TR08's 18 s one); the CAN scripts
  (`TR<nn>0<k>.CAN`, Anim_Start 0x42f880, played once) are the knocked objects' (kinds 2 / 3) and the cameras' (0, 1,
  6). `TrackPropsController` plays them so (`trackPropPose`) at the viewer's race time ("Scene" > "Race time").

- `TrkMap` is spatially editable (`resources/eac/maps/nfs2_spatial.py`, export space [x, z, y] as the chunks):
  `prop` (the props_7 / props_18 / props_19 records of a block, `PROP_LISTS`, the three lists BWorld_DrawProps 0x435d10
  draws; global 16.16 positions: a special prop's track_objects record moves with it, an animated prop's keyframes
  move and turn around the first one; turning, `prop_changes`: a static prop becomes an animated prop of two equal
  keyframes with the quaternion (the game plays keyframe 0 to 1), a special prop (drawn unrotated while it stands)
  gets its prop description's vertices turned, a copy appended when other props use it; handle rotation = the first
  keyframe's quaternion in export axes, (-x, -z, -y, w)), `sound` / `point_10` (the records of the extrablocks
  sound_sources (17) / points_10 (10), ids `<block>/<extrablock>/<record>`, icons), `terrain_vertex` (a block's own
  vertices and the copies below `nv8` no own vertex of the next block or of the block stands at (14..63 per NFS2 /
  NFS2 SE track; every copy of the cut sample's last block), id `<block>/<vertex>`, 8.8 relative to the block (a copy: to
  the next block); several turn around their centre; `lods` the levels of detail whose polygons use it, of the block
  and of the previous one (`_vertex_lods`); the vertices at the same place move along, each stored
  relative to its own block: `vertices_at` of `library/spatial_edit.py` in the block, the blocks before and after it
  and the blocks of its `block_numbers` (`track_blocks_near`): the previous block's first `nv8` are copies of this
  block's vertices, every track repeats some of a block's own, TR08 some of the next block's), `terrain_polygon`
  (`polygons_of` `terrain_vertex`: every polygon of a block's 6 sets, id `<block>/<set>/<polygon>` with the game's set
  number 0..5 (`POLYGON_SETS`: `low_polygons`, `low_extra_polygons`, `medium_*`, `high_*`), `lods` [2], [1], [0] as the
  export's `_lod<n>_` and the viewer's LOD; `data_path` its record; corners its vertices in stored order, the export's
  quad (its triangles the fan from the first), consecutive corners at one handle merged; a corner on a copy (below
  `nv8`) has the handle at its place (`_vertex_handle_places`: the next block's own vertex, else the block's, else
  the copy's own); `two_sided`: nfs2sea.exe culls no track polygon; moved by its vertices, `spatial_move` refuses it;
  its texture an entry of the COL's textures_map, shared by every polygon and prop drawn with it), `road_point` and
  `col_prop` the COL
  file's (`spatial_edit_resource`: `MapColFile` is `Nfs2ColSpatialEditable`): a slice moved turns the forward vector of
  it and of the previous one to the next slice, their right vector kept perpendicular with its bank, normal = forward
  x right, stored x 127 / 128 (the game's slices are orthonormal frames 126..127 / 128 long); a COL prop's chunk is the
  block of its nearest slice, it moves and turns as a TRK prop. A move under 1 mm leaves a 16.16 position alone
  (float32 noise). An edit of the COL opens it in a
  tab of its own, saved from there (saving the TRK writes the TRK only).
- `TrkMapSerializer.serialize_chunks`: a chunk per block ("terrain_chunk_<i>", every level of detail and the road
  lines, the corner shades as vertex colours, animated materials `<texture>@a<frames>x<delay>`; props as dummies with
  `prop_id` / `col_prop_id`, the handles' ids, their models in "props/<model>/", the model
  `col_<description>_<digest>` / `block_<i>_<description>_<digest>` (a special prop's `..._flat`: drawn unshaded): a
  changed description gets a folder of its own, the viewer keeping the models it loaded by folder; the `lin` textures
  in "textures/"), fingerprints of the
  block, its and the next block's positions, its slices, the COL props drawn in it with their models' ids, the
  texture map and QFS names (`chunk_fingerprints`, `CHUNK_EXPORT_VERSION`); `files`: "track_shading.json" with the
  sky's layers (above) and "track_route.json"
  (`nfs2_track_route`: block positions, the slices with their right vector, borders, lanes, block and `ai_lane`;
  `ai_lanes_file` the lanes file read).
  The full export (`serialize`) builds its blocks with the same helpers (`_track_inputs`, `_block_meshes`,
  `_block_props`).
- NFS2 SE tracks (`TRACKS/SE/`: `TR<nn>.TRK`, `.COL`, the 3D build's `TR<nn>0.QFS` / `TR<nn>0M.QFS`, `3TR<nn>.HRZ`,
  `SKY.FSH`; TR04 only here; `.LGT` / `.DIS` not read) are NFS2's (`TrkMap`, `MapColFile`, every TRK and COL writes
  back byte-exact) and open in the same track editor: COL, QFS, `SPEEDS/` AI files and `RENDER/PC/DTEXTURE.FSH` found
  as NFS2's. `TRACKS/PC/` holds the software renderer's set (`TR<nn>0.QFS` 8-bit with `!pal`, `TR<nn>.HRZ`): the
  "Textures" linked file offers it (`_nfs2_track_textures_offer`), the same images by index (their names differ: SE
  `ARCH`, PC `0008`), the sky then the software one. SE image names hold `_` (TR06 `MED_`, TR08 `B_GU`, six `FUT_`
  exported `FUT_`, `FUT_0`..): the viewer takes a mesh's texture after the last `__` (`meshTextureName`).
- `TrkMap.linked_files` (the editor's, not the export's): `nfs2_ai_speeds` (`SPEEDS/<track>.QAS`, the others offered)
  and `nfs2_ai_lanes` (`.QAL`): nfs2sen.exe AiSpeeds_Init 0x42f070 reads `.QPS` / `.QPL` in the simulation style
  (g_gs_style 0), `.QAS` / `.QAL` in the others (arcade 1), `TR<nn>B.*` backward; a lanes byte 0 is no preference
  (AI_VoteFileLane 0x42a9d0 skips it; TR02.QAL is all 0). The TRK schema carries the linked records' schemas (`linked_schemas`: `col_slice`,
  `col_texture`, `ai_speed`, `ai_lanes`) for their descriptions.
- Frontend (`nfs2-track.ts`, `NFS2_TRACK_ADAPTER`): the area is a slice (8 per block); `Nfs2TrackAreaComponent`
  (`nfs2-track-area/`) edits the slice (the COL record, read with `retrieveValue`, changed by its id: position, borders,
  walls (named by the crash handler's sound sets, `flags`' description), lanes, lane widths, open lanes, vectors;
  fixed-point values rounded), its AI speed and racers' lane (the AI files of its `linkedFiles` input: the viewer
  passes the files picked, the section reads them again after a pick) and its block (position, first slice, counts);
  overlays: the lanes left / right (traffic lanes) and the AI racers' lane (its title names the file and the races
  reading it, `nfs2AiLanesRaces`); areaShapes: the block between the borders, posts at the borders and the lanes'
  edges. The track entity: `Nfs2TrackMapEntity` (nfs-three-lib, the look above). No light sources in the track files.
  `handleArea`: a terrain polygon's area is the slice of its block nearest to its centre.
- Terrain polygon panel (`polygonComponent`: `Nfs2PolygonPropertiesComponent`, `nfs2-polygon-properties/`, on
  `TrackPolygonPropertiesBase`): the texture picker offers the texture map entries by their images
  (`TrkMapSerializer.area_textures` group `texture_map`: entry index -> the QFS image name of its `texture_number`, an
  entry without image left out; labels "Entry <n>: <image> (mirrored, turned 90°...)"), one change of the polygons'
  `texture` in the TRK; the checkboxes are bits of the selected polygons' entries (the COL's records, read with
  `retrieveValue`, read again after a change of the COL; one change of the COL): `flags` `double_sided`,
  `cull_mode_0`, `color_keyed` (not `animated`: it takes the entry's frames and delay) and the `alignment` mirrors and
  turns, their tooltips the `col_texture` descriptions; the texture of one polygon with its corners where the entry's
  `alignment` puts them (`nfs2TextureUvs`, the TS twin of `nfs2_texture_uvs`), not editable.
- Extrablocks of the TRK blocks (`ColExtraBlock`, `resources/eac/maps/nfs_common.py`): `sound_sources` (17,
  `SoundSourceExtraDataRecord`: position, sample of `AUDIO/SFX/PC/TRAMB<nn>.BNK`, mode 1 now and then / else all the
  time; read by 0x436980 / 0x435b40 for the blocks near the view), `points_10` (10, `PointExtraDataRecord`: loaded at
  slot +0x480 by 0x437420, never read by nfs2sen.exe / nfs2sea.exe), `unknown_14` (14, NFS2 TR07 only, no lookup asks
  for it). The extrablock lookups (Stm_Extrablock 0x461b50) are of types 4..13 and 17..19.
- "Edit texture" (`Nfs2TrackSpatialEditable.spatial_textures`, `TrkMapSerializer.texture_names` /
  `col_texture_names`): a prop's model, the highest level's polygons at a terrain vertex and a terrain polygon's
  entry (an animated one's first frame) (TRK), the COL's
  track-wide props, through the COL's texture map to the images of the track's QFS (`NFS2_TRACK_TEXTURES`). A GEO
  model's polygons: their `texture_name` in the QFS named as the model (`NFS2_GEO_TEXTURES`).

## NFS2 TRK road physics data (`collision.json`)

- NFS2 TRK road physics data (`nfs2_collision_json`, `TrkMapSerializer`): every TRK export also writes
  `collision.json` (compact JSON, `format_version` 1, no setting), what nfs2sen.exe's road physics reads from the TRK
  (polygon search 0x4384c0, barriers 0x44e8e0, track objects 0x441ec0), per block in block order: `first_slice`,
  world `vertices` (game axes, meters, resolved as for drawing), `high_polygons` corners in stored order, polygon_map
  `surfaces` (whole byte) and `vectors`, `road_vectors`, `medians` (median_polygons) and `objects` (track_objects:
  position, radius, number, type), flat lists, floats to 4 decimals. nfs-web's Ammo NFS2 mode reads it: keep the
  keys stable, bump `NFS2_COLLISION_FORMAT_VERSION` when they change. The slices stay in the COL export.
