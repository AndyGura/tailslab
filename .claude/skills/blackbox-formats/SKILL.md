---
name: blackbox-formats
description: "Use when working on Black Box files (`resources/blackbox/`): NFS Underground, NFS Underground 2 and NFS Most Wanted cars (`GEOMETRY.BIN` parts by slot, the shared parts of `CARS/<group>/` and rims of `CARS/WHEELS/`, NFSMW's wheels of the attrib database `GLOBAL/attributes.bin`, the car skin with paints and vinyls of `VINYLS.BIN`, light materials and the part database of `GLOBALB.BUN`, lights and flares, markers, the nitrous and damage effects with GLOBALB's particle emitter library), NFS Underground, NFS Underground 2 and NFS Most Wanted props and scenery objects (geometry packs of `INGAMEB.BUN`, `InGameCommon.bun`, `InGameA.bun` and the stream files `STREAML1R*.BUN` / `STREAML4R*.BUN` / `STREAML2RA.BUN`, their effects, texture packs, scenery, streaming sections, the model editor), NFS Underground race paths and roads (`TRACKBnnnn.lzc`, ground heights, the track editor: the race route edited in the world editor and saved as another race), NFS Underground 2 `ROUTES*/Routes*.bin`, the NFS Most Wanted road network (CARP pack) and the NFS Underground, NFS Underground 2 and NFS Most Wanted worlds (`TRACKS/TRACKBnnnn.lzc`, `TRACKS/L4R*.BUN`, `TRACKS/L2RA.BUN` with their stream files: sections, visible lists, the world editor and its streamed export), and NFS Hot Pursuit 2 PlayStation 2 (`games/nfs6_ps2`: COMP `.LZC`, chunk bundles, VIF meshes, textures, tracks and their track editor (the race route saved as another track), cars and their VU1 shading, the bundles of models (INGAMEB props, drivers, FRONTB, dashboards), the car types table, jukebox music, physics and AI data)."
---

# Black Box games: NFSU, NFSU2, NFSMW roads, NFS Hot Pursuit 2 PlayStation 2

> Keep this file in sync with the codebase: if something here is wrong, stale, or missing, fix it
> as part of your change. Describe only the current state, dry and reference-like — never
> change-log prose ("used to be X", "was migrated", "no longer exists"). If something's gone,
> remove its mention instead of noting its removal.

Related skills: `nfs-resource-formats` (the chunk kit), `track-viewer-and-3d-export` (the minimap, vertex colours),
`nfs6-pc-formats` (the PC Hot Pursuit 2).

## NFS Underground props and scenery objects (`Global/INGAMEB.BUN`, `Tracks/STREAML1R*.BUN`, Speed1.exe)

- The field meanings of the geometry packs, texture packs, scenery and streaming table come from `Speed1.exe` v1.4
  (nfs-web `decomp/nfsu/Speed1.exe.gzf`: `Solid_*`, `SolidMesh_*`, `SolidList_*`, `Texture_*`, `TextureBucket*`,
  `Scenery_*`, `Effects_Load`...; probes and ops in `decomp/nfsu/port-work/`). The loaders use most chunks in place:
  their run-time slots (list links, pointers, counts) are the zero fields described "run time slot".
- Files: a file starting with a geometry pack 0x80134000 is a car `GEOMETRY.BIN` (`NfsuBinGeometry`) when nothing but
  padding and 0x80034020 (`Chunk80034020`: collision hulls `<model>_CV`, per hull 0x39200 header, 0x39201 vertices,
  0x39202 adjacency, all 16-byte aligned, used in place by Speed1.exe CollisionHull_Loader 0x472b00, which takes
  nothing but such triplets; the run time slots of the header and vertices named; CIVIC has two CIVIC_CV, the first
  wins; kit hulls `<car>_W01_CV`.. named by the kit part's CV attribute; also in INGAMEB and NFSU2) follows the pack, else a chunk bundle (`_is_nfsu_bundle_of_geometry` in the loader). A chunk
  bundle (`NfsuChunkBundle`) with sceneries is a stream file (`NfsuStreamBundle`, `BlackBoxStreamSerializer`: the
  world's geometry, below), one with geometry packs and no scenery a bundle of models (`NfsuModelBundle`: INGAMEB.BUN,
  NFSU2 `InGameCommon.bun`, NFSMW `InGameA.bun`, GLOBALB, `FRONTEND/PLATFORMS/*.BIN`, `FrontB.lzc`;
  `NfsuModelBundleSerializer`: a prop per mesh, `write_nfsu_mesh_prop`, "textures/<name hash:08x>.png" of its packs
  and the game's, `NFSU_MODEL_BUNDLE_TEXTURE_PACKS`: of the nearest folder above with GLOBAL (FRONTEND/PLATFORMS' too),
  not the bundle itself (`applies`, `os.path.samefile`: any letter case); only its geometry and texture packs parsed,
  by their chunks' blocks, and unloaded again); `NfsuJdlzCompressedBlock` takes the loader's class itself (`AutoDetectBlock`: a JDLZ bundle of
  models is no race). A stream file's sections are each its scenery chunk and the chunks up to the next one (geometry pack,
  texture pack, animated textures): `label_stream_sections` names them all by the section (`NfsuScenery.peek_label`,
  `nfsu_section_name`: number 2617 = "Z17"). A geometry pack in a bundle is an `NfsuSolidPack`, its meshes
  (`NfsuMeshDescriptorChunk`, Black Box "solids") named by their header (`nfsu_mesh_header_name`: NFSU, NFSU2 and NFSMW
  layouts).
- Drawing: D3DX effects `fx/*.efx` (HLSL XOR 0xAA) picked by the mesh info flags (`nfsu_mesh_effect`: 0x1 worldbone,
  0x40 worldreflect, 0x80 car, else world), each with its vertex layout (24 / 60 / 36 bytes). world: texel x vertex
  colour x 2, alpha too, saturated; worldreflect: plus the road reflection (ReflectedTex, sampled at the pixel's own
  place on the screen: the vertex shader's projected T1) x vertex alpha x texel alpha, alpha 1; worldbone and car ignore the vertex colour (spherical harmonics, run-time coefficients); every effect draws
  both sides. Per texture (`NfsuTextureInfo`): `alpha_usage_type` 1 alpha test (> 0xAA), `alpha_blend_type` 0 opaque, 2
  added, else alpha blended, no depth writes when blended; `rendering_order` buckets, `apply_alpha_sorting` after all
  others; scrolling (`scroll_type`, world effects only; type 2 moves by the number of whole steps x its speed per step,
  Speed1.exe 0x40ec20) and animated textures (0xB0300100, `TextureAnimPack` of
  `resources/blackbox/bitmaps/texture_anims.py`, shared with NFS HP2 PS2) move with the world clock. Scenery: per definition 6 mesh slots (0 full detail, 1..3 levels of detail by
  `min_pixel_sizes`, 4 the road reflection, 5 the mirror / environment map), per instance flags
  (`NFSU_INSTANCE_FLAGS`: 0x02 drawn only in the road reflection, 0x04 / 0x08 hidden in reverse / forward races,
  0x200 no matrix), a cull tree (0x34104, `SceneryTreeNodes` of `resources/blackbox/maps/scenery.py`, shared with NFS
  HP2 PS2).
- Export of a mesh (`NfsuSolidSerializer`): `nfsu_meshes_export` (also the car pack's: objects
  "<mesh>__<texture>", vertex colours; here the normals of 36 / 60-byte vertices as OBJ `vn`), textures of the bundle
  holding it (`nfsu_bundle_textures`: the packs holding them found by `nfsu_bundle_texture_index` from the raw hashes
  chunks, only those parsed: a 92 MB stream file is not read whole) and the linked `NFSU_PROP_TEXTURE_PACKS`
  (`GLOBAL/INGAMEB.BUN`, `GLOBAL/GLOBALB`, an optional `TRACKS/TEX<race>TRACK.BIN`; listed while they hold textures the
  bundle lacks, `linked_texture_pack_applies`), animation frames written to `textures/` too; "model.json" (`objects`:
  per object `effect`, `alpha_test`, `blend` none / alpha / additive, `scroll`, `animation` {fps, frames};
  `texture_names` by name hash).
- GUI: a bundle and its geometry pack open as archives of their chunks (`ChunkBundleBlockUiComponent`), a mesh in
  `NfsuSolidBlockUiComponent` (`frontend/.../editor/blackbox/nfsu-solid.block-ui/`, the model editor) drawn by
  `NfsuMeshController` (`nfs-three-lib`: the effects above in the materials' shaders, the reflection and the lighting
  from the scene's sky, the scrolling and animation by time). Edits (`NfsuSolidSpatialEditable`, a
  `VertexRecordSpatialEditable`, values of the parsed vertex records): a vertex is a place of the mesh (NFSMW: of all
  its vertex buffers, numbered and with the triangles as the export, `_NfsuSolidLayout.record_paths`), a move writes
  its records and the sides of the bounding boxes of the mesh header and of its materials (the extent + 0.01,
  `moved_bounding_boxes`), NFSU2's and NFSMW's volume of the header's box and triangles per unit of it (the files':
  the box's volume, the triangles / it); normals of the vertices having one (NFSU / NFSU2 36 / 60 bytes, NFSMW 44 / 60 bytes; the
  NFSMW tangents stay as read); `NfsuPolygonPropertiesComponent`: the material, texture, effect (NFSMW: the
  material's, `nfsmw_material_effect`), light material and flags of the selected triangles, the UVs of one in texels.

## NFS Underground cars (`Cars/<car>/GEOMETRY.BIN`, `VINYLS.BIN`, `GLOBAL/GLOBALB.BUN`, Speed1.exe)

- Car data of GLOBALB (`resources/blackbox/nfsu_cars.py`, chunks of `NfsuChunkBundle`; nfs-web `decomp/nfsu`): light
  materials 0x135200 (`NfsuLightMaterial`, also NFSU2's: 160 bytes, version 3; the car effect's parameters by
  0x40fae0, `nfsu_light_material_params`), car types 0x34600 (`NfsuCarTypeInfo`, every byte named: a field without a
  reader in Speed1.exe is `unused_*`; names, default paint, the physics block +0x110..+0x3c0 in NFS HP2's
  layouts (wheels, tyres, rigid body, suspensions, drive train, engine with a turbo curve, aero, controls, nitrous) and the
  upgrade levels 1..3 per category +0x3c0..+0x9bc with the unique parts, as Speed1.exe's RideInfo_ApplyUpgrades 0x57f2b0
  copies them to a ride; the engine sounds by upgrade level +0x9c0 (`NfsuCarTypeEngineSound`: block n of the ride's
  ENGINE level n, the turbo sounds of its TURBO level; sound rpm 10000 at max rpm), the camera views +0xb50
  (`NfsuCarTypeCamera`, HP2's field names in 0x10-byte views), the HUD gauges +0xc00 (`NfsuCarTypeGauges`: only the
  drag race tachometer's needle angles are read), the career price, unlock status, tyre size (the WHEELS parts
  offered), traffic weights and paint numbers; probe values in nfs-web `decomp/nfsu/port-work/physics/map/upgrades.md`
  and `decomp/nfsu/port-work/car-specs/car-specs.md`; sample `test/samples/NFSU_GLOBALB_CAR_TYPES.BUN`), the paints
  0x34601 (`NfsuCarSkins`: car type index and paint number are all the game reads, and it discards the record found),
  the part database 0x80034602 (`NfsuCarPartDatabase`, version 5; NFSU2's and NFSMW's version 6 below): parts
  (`NfsuCarPart`: shown name, car hash, part hash, slot `NFSU_CAR_PART_SLOTS` = the exe's table 0x6f0970, upgrade
  level, mesh ids of levels of detail A..D), attributes (`NFSU_CAR_PART_ATTRIBUTES`: TEXTURE_NAME, TEXTURE, REMAP,
  RED / GREEN / BLUE / GLOSS, EXCLUDEDECAL...), names. GLOBALB writes back byte-exact in all three games.
- Car specs JSON (`serializers/nfsu_car_specs.py`): GLOBALB's conversion (`NfsuModelBundleSerializer`,
  `write_nfsu_car_spec_json`) writes `car_types.json` ({"car_types": [...]}, every field of every car type; NFSU2's
  and NFSMW's too) and NFSU's `car_skins.json` ({"skins": [...]}, chunk 0x34601), a car's export its car type next to
  car.json (`write_nfsu_car_type_json`); the chunks' serializer `NfsuCarSpecsSerializer` is the GUI's JSON export and
  import of a car spec chunk (an unchanged file imports back byte-exact).
- GUI: `NfsuCarTypesBlockUiComponent` (`frontend/.../editor/blackbox/nfsu-car-types.block-ui/`, registered for
  `NfsuCarTypeInfos`, the chunk in GLOBALB's chunk list): car type list, a tuning bar (the upgrade levels, unique parts
  and drift race the figures and charts are computed with, as RideInfo_ApplyUpgrades; a category at a level edits that
  level's row: gearbox, tyres, suspension, brakes, nitrous, turbo curve), the garage's figures (peak power, 0-60,
  quarter mile: RideInfo_ComputeDisplayStats 0x580590; top speed 0x580240; the performance rating; price) and tabs
  (engine, gearbox, chassis and tyres, aero / steering / brakes, upgrades, engine sound with the shift sequences,
  camera, HUD, front end and traffic, all fields). The formulas are `nfsu-car-specs.ts`, ported from nfs-web's C port
  (`src/nfsu/nfsu-physics`: upgrades.c, drivetrain.c, engine.c, playersteering.c; its spec's expected values are the
  port's for 5 car types x 6 tunings) and the car type fields' descriptions: keep them in sync.
- Car meshes: named `<CAR>_<KITnn|STYLEnn|BASE|DECAL...>_<slot>_<LOD>`, cut to 27 characters in the mesh header: the
  export names them in full (`nfsu_car_mesh_names`: the cut name completed by a slot name, NFSU2's endings
  `NFSU2_CAR_MESH_ENDINGS`, decal shape and size and LOD, checked against the mesh id = `bin_hash` of the full name;
  every mesh of every car and shared part file of NFSU, NFSU2 and NFSMW resolves). The game builds the car
  from the part database, one part per slot (the stock car: the first part of level 0 of each slot, 0x57d340); a wide
  body kit hides the body, bumpers, skirt and their decals, EXCLUDEDECAL a slot, the decals are invisible until a decal
  is chosen (0x57ea80, 0x56c3d0); the exhaust is drawn at each exhaust marker of the drawn meshes (RotY(90) x marker),
  the wheel at the car type's 4 wheels (scaled across by width / 0.184, the left ones turned). Traffic cars have three
  parts and their own `<CAR>_SKIN1..8` textures.
- Markers 0x13401A of the car meshes (`NfsuMeshMarkers`, `NFSU_CAR_MARKER_NAMES`): LEFT / RIGHT / CENTRE_HEADLIGHT,
  _BRAKELIGHT, _EXHAUST, REAR / FRONT_LICENSE_PLATE, the 6 windows, the side mirrors, RADIATOR. They are the car's
  dummies (`NfsuBinGeometry`, a `DummySpatialEditable`: ids the markers' order of `nfsu_car_markers`, `part` the
  mesh's exported name, so the editor shows the markers of the drawn parts only).
- Car skin: the painted meshes (texture `<CAR>_SKIN1` / `GLOBAL_SKIN1`, light material CARSKIN = the paint's) draw a
  run-time texture the game composites (0x5a9ce0 -> 0x5a8a50; `nfsu_car_skin`, matched to the texel with a reference
  port on 12 presets of FrontEnd/FrontB): the paint colour and gloss (alpha) fill DUMMY_SKIN1's size, then up to 4
  vinyl layers (`<CAR>_<TEXTURE>` and `_MASK` of the car's VINYLS.BIN, 8-bit: the mask's blue m >= 128 puts the texel,
  less blends it by m / 128; REMAP: the texel's R, G, B / 255 weigh the 3 colours of the layer), then the door lines
  (`<CAR>_DOORLINE[_KIT|_WIDEBODY]` + `_MASK` of the car's TEXTURES.BIN), the swatches of DUMMY_SKIN1 the spoiler /
  engine paints. Vinyl groups `NFSU_VINYL_GROUPS` (0x68d1d0). Light slots `<base>[_GLASS]_<side>` show `<base>_ON`
  (headlights) / `_OFF` (brake lights, `_ON` while braking); window slots `WINDOW[2]_<side>` show `WINDOW[2]`.
- Editing (`NfsuBinGeometry` a `NfsuCarSpatialEditable`): every mesh of the pack as `NfsuSolidSpatialEditable` edits one
  (`_NfsuCarLayout` of `_NfsuSolidLayout`s, `nfsu_solid_position_values`: records and bounding boxes), but the wheel
  and exhaust the viewer draws elsewhere (`_NFSU_CAR_PLACED_MESHES`: edited in their mesh's editor); handles' parts the
  meshes' exported names; `spatial_handles` of the pack chunks asked for (the GUI's `handleChunks`: the meshes drawn,
  car.json `mesh_chunks`; the whole car is about 50 000 vertices and 80 000 triangles, 100 MB of handles), the
  dummies too. Polygon properties: `NfsuPolygonPropertiesComponent` (car.json `texture_names`).
- Export (`NfsuBinGeometrySerializer`, `serializers/misc/nfsu_car.py` `nfsu_car_export`; a shared part file of NFSU2 /
  NFSMW, no car type: the plain mesh export): objects `<mesh>__<texture>__<light material>[__<envmap mode>]` (one per shading,
  `nfsu_split_by_light_material`), game normals, the textures in "assets/" (`NFSU_CAR_ASSETS`, the viewer's too),
  `assets/<CAR>_SKIN1.png` (the default paint, no vinyls; traffic cars their own) and "car.json" (`nfsu_car_json`:
  objects, light materials, slots and parts, paints, vinyls, wheels, markers, brake light textures, flares). Linked
  files: the car's and the shared TEXTURES.BIN, GLOBALB, VINYLS.BIN (`NFSU_CAR_VINYLS`). `serialize_preview_asset`
  "skin" (endpoint `serialize_preview_asset`) composites the skin of the GUI's paint, vinyls and colours, decoding only
  those textures (`nfsu_texture_pack_textures(name_hashes=)`).
- Import of the export folder, edited (`NfsuBinGeometrySerializer.deserialize`, `serializers/misc/nfsu_car_import.py`,
  NFSU, NFSU2, NFSMW cars and shared part files): the export made again in memory (`NfsuExportedObject`s: each OBJ
  object's mesh, records and the part of each face) and compared, an unchanged folder changes nothing, nor does one
  through Blender's OBJ import and export (every NFSU2 and NFSMW car and shared part file writes back byte-exact
  through its export, and through Blender: it drops a face on the vertex set of an earlier face of its object, the back
  of a double-sided face, moves custom normals, and cannot keep the normals of flat faces nor of NFSMW's folds, a back
  face sharing two vertices with its front; `editor_faces`, 1 degree; a shared part file's export writes the game's
  normals). OBJ objects found by name (`.001` aside; a new name `<mesh>__<texture>__<light material>[__<envmap>]`
  draws its faces so; a mesh the file holds twice, NFSMW COPSUVL's and RX8SPEEDT's KIT00_DRIVER_A, writes its objects
  under one name per copy: `object_keys` gives them to the copies in order); a mesh keeping its faces changes in place
  (positions, normals, UVs, RGB colours, the boxes by `nfsu_solid_box_values`), one whose faces changed is made again
  (records, materials, faces, boxes ± 0.01, counts, NFSU2's and NFSMW's volume and density, the seam smoothing records
  0x00134019 remapped (never onto a vertex keeping its own), the 0x11 fillers, the zero chunk after it so the next mesh
  stays 0x80-aligned; the pack's write puts the mesh locations and `unk_4` / `unk_5` where the meshes are; NFSMW, a
  mesh of one vertex buffer as every car mesh: a run of its own records per material, its first index, a name chunk
  per material, the texture slots showing the diffuse texture following a new one); a face's `usemtl` of another
  texture takes a material of it. car.json `markers` matrices; edited "assets/" images into their texture packs
  (`NfsuPackTexture.encode`, the other files' changes in their tabs), not the composited skin. Tests
  (`test/serializers/test_nfsu_car_import.py`): NFSU's MIATA, NFSU2's traffic car `NFSU2_4DR_SEDAN02_GEOMETRY.BIN`
  (the stream entry locations, the collision hulls moved by a grown pack), NFSMW's traffic car
  `NFSMW_TRAFCAMPER_GEOMETRY.BIN` (seam records, material names and texture slots) and plates; `layout_problems`
  checks a written file as the loaders take it.
- GUI: `NfsuBinGeometryBlockUiComponent` with `NfsuCarMeshController` (`nfs-three-lib`): "Car features" (wheel speed
  and steering: the wheels roll by speed / the car type's radius in `update`, the front ones turn; braking: the flares of 0x5447c0
  at the head and brake light markers, the headlights always lit; NFSMW's reverse gear and sirens), "NFSU car parts" (a
  select per slot, by upgrade level), "NFSU paint and vinyls" (paint, 4 vinyl layers by group, their colours: the skin
  asked from the backend), "NFSU2 lights" (the headlight bulb); the car effect
  (fx\car.efx) with the light materials, the harmonic lighting and environment map from the viewer's sky, the
  objects in the game's buckets (`render_order`: `rendering_order`, + 8 with `apply_alpha_sorting`, drawn after all
  the others, 0x40f0f0: the driver's silhouette DRIVER before the windows); shown at night at first (NFSU and NFSU2
  cars and meshes, the editor's `defaultSky`). Nitrous and damage: "Car features" "Nitrous" and "Damage" (below,
  "Car effects"). Vinyl
  textures import exactly: a palette texture keeps its colours (and its stored palette) when they fit 256, a
  transparent pixel takes the nearest transparent entry (the masks' grey levels are stored with alpha 0).

## NFS Underground 2 cars (`CARS/<car>/GEOMETRY.BIN`, `CARS/<group>/`, `GLOBAL/GLOBALB.BUN`, speed2.exe)

- Research notes with addresses: nfs-web `decomp/nfsu2/port-work/cars-parts.md`, `cars-skin.md`, `cars-render.md`
  (probes next to them).
- GLOBALB (`resources/blackbox/nfsu_cars.py`): the part database 0x80034602 version 6 (`Nfsu2CarPartDatabase`: header,
  names found by offset / 4, attribute lists 0x3460C, attributes, model table 0x3460A `Nfsu2CarPartModel`, the sorted
  hashes of the cars and part groups 0x3460B, 14-byte parts `Nfsu2CarPart`: hash, part slot `NFSU2_CAR_PART_SLOTS`,
  upgrade level x 32 + group, name prefix 0 / 1 the group's name / 2 the rim's BRAND_NAME, group index), the car types
  0x34600 (`Nfsu2CarTypeInfo`, 0x890 bytes: NFSU's fields up to the wheels, the tyre and rim sizes, traffic `kind` 2, the
  default paint), the groups each car slot offers 0x34607 (`Nfsu2CarSlotGroups`: per car slot `NFSU2_CAR_SLOTS` two
  group hashes, the car itself 0xFFFFFFFF; per-car overrides: hatchbacks' and SUVs' spoilers and mirrors). Attributes
  `NFSU2_CAR_PART_ATTRIBUTES`. GLOBALB writes back byte-exact.
- Mesh names of a part (`nfsu2_part_mesh_names`, speed2.exe 0x634800): 2 mesh groups x levels of detail A..D;
  templated `<prefix><middle text><value text>_<letter>` (SKYLINE + `_KIT01` + `_FRONT_BUMPER` + `_A`; rims `BBS` +
  `_STYLE01_15_23`), else mesh ids. `NfsuCarData` reads the parts in NFSU's form (`game` "nfsu2"; the meshes by these names, no ids).
- What a car offers (`nfsu2_car_slots`, `nfsu2_slot_parts`): per car slot the parts of its part slot in its two groups
  (own first), but the car's own parts with EXCLUDE_UG1 / UG2 / SUV on such cars (0x61b670), rims of the car type's tyre
  size and rim range; traffic cars only their own (body, tyre). The stock part: the first of level 0. Dependencies
  (0x61bcd0) as `sets` / `hides` of parts: a wide body kit (level > 0) sets its doors, door panels and sills
  (`<CAR>_KITW0<n>_<slot>`) and wide body decals, hides the bumpers, skirt, body and side decals; "NO WIDEBODY" sets the
  KIT00 doors and hides the wide body; a hood sets its HOOD_UNDER (HOODUNDER). Drawing (0x620ae0, the closed pose): door
  panels, sills and trunk under not drawn, hood under and engine only with the hood open (the GUI's "Hood open" takes the
  hood off: PARTS_ANIMATIONS.BIN, EAGL animations, is not read), TOP's FULLROOF with a roof scoop on 240SX, CIVIC, RSX,
  G35 (`full_roof`), the decals never (no decal chosen), the rear brakes / wheels by the front parts.
- Shared parts: meshes in `CARS/<group>/GEOMETRY.BIN` (SPOILER, SPOILER_HATCH / _SUV, ROOF, MIRRORS_*, EXHAUST, BRAKES,
  PLATES), rims in `CARS/WHEELS/GEOMETRY_<brand>.BIN` (`nfsu2_part_file`, found in any letter case under the car's
  linked folder `NFSU2_CARS_FOLDER`, the CARS folder of the car's; textures of
  `CARS/WHEELS/TEXTURES.BIN`, the car's linked file `NFSU2_RIM_TEXTURES`, the other folders' TEXTURES.BIN are empty). Placed: spoiler, roof scoop, aftermarket mirrors at the BASE mesh's markers
  SPOILER, ROOF_SCOOP, MIRROR_BODY_LEFT / _RIGHT (the right one's matrix [5] negated), exhausts and the license plate at
  the exhaust / rear plate markers (RotY(90) x marker); wheels (`nfsu2WheelMatrix`): the mesh's y = 0 face on the
  signed outer edge (the wide body one with a wide body kit), an aftermarket rim scaled across by the car type's width
  / 0.184, the stock wheel not, the left ones turned around; brakes (`nfsu2BrakeMatrix`) at the wheel mesh's
  MARKER_BRAKE depth, mirrored on the left. Markers named in `NFSU_CAR_MARKER_NAMES` (neon tubes, NOS purges, trunk
  audio components too: every marker of the NFSU2 files).
- Light textures (`nfsu2_light_textures`, 0x631e20): HEADLIGHT_<side> / HEADLIGHT_GLASS_<side> show the light part's
  TEXTURE_NAME continued with `_OFF` / `_GLASS_OFF` (`bin_hash(name, seed)`), BRAKELIGHT alike, BRAKELIGHT_CENTRE
  `<CAR>_CENTRE_BRAKELIGHT_OFF`; no `_ON` textures (braking changes the flares only). Texture names are cut to 23
  characters: the export completes the light ones (`nfsu_texture_full_names`). Flares `NFSU2_LIGHT_FLARES` (0x490920:
  NFSU's layers with `offset` to the camera, `span` 2, `alpha` 2, the headlights' RGB the HEADLIGHT_BULB part's); left /
  right brake lights 0.85, the centre one 0, 1 while braking (`nfsuFlareIntensity`).
- Skin (`nfsu_car_skin` with `mask_channel` 1, `NFSU2_SKIN_SWATCHES`; 0x611f10, checked texel for texel against the
  exe's code): NFSU's composite on DUMMY_SKIN1 with the mask's green, 7 swatches (engine, spoiler, brake, exhaust,
  audio, roof, mirror), the door line `_WIDEBODY` with a wide body kit, `_KIT` with a front / rear bumper or skirt of
  level > 0 (it carries the lights, badges, handles); shown on the slots `<CAR>_SKIN1` and `NFSU2_SKIN_SLOTS`
  (`_SKIN1B`, GLOBAL_SKIN1, CARSKIN_CARBONFIBRE, CARSKIN_GLOBALCARBONFIBRE, ROOF_SKIN, SPOILER_SKIN; named in car.json
  `texture_names`, `nfsu2_runtime_slot_names`), the skin without mipmaps (the swatches).
  Paints: PAINT parts by BRAND_NAME category (GLOSS, METAL, PEARL, HOSE, MUFFLER, RIM, CALIPER), vinyl colours
  VINYL_PAINT, vinyls VINYL (`NFSU2_VINYL_GROUPS`), defaults `NFSU2_DEFAULT_VINYL_COLORS`. Light materials: CARSKIN the
  paint's (the spoiler's / roof scoop's their swatch paint's), MIRROR, EXHAUST_TIP, CALIPER the swatch paints',
  WINDSHIELD the window tint's. The car effect: NFSU's with the specular doubled.
- Export (`nfsu_car_export`, `NfsuCarRendering` for both games): car.json `game` "nfsu2" with the slots above (`offered`,
  `file`, `brand`, `size`, `carbon`, `sets`, `hides`), `full_roof`, paints, vinyls, `default_vinyl_colors`,
  `swatch_paints`, `window_tints`, `bulbs`, `no_bulb_color`, NFSU2's flares; `serialize_preview_asset` "part" exports
  the meshes of a shared part file on demand (`nfsu2_shared_part_export`: `parts/<file>/` geometry.obj + part.json:
  objects, light materials, markers), "skin" as NFSU's.
- GUI (`NfsuBinGeometryBlockUiComponent`, `NfsuCarMeshController` game "nfsu2"): "NFSU2 car parts" (the offered slots,
  rims by brand and size; a shared part picked is exported and added with the model editor's `addModelFile`), "NFSU2
  paint and vinyls" (paint, 4 vinyls and their colours, the swatch paints, window tint), "NFSU2 lights" (headlight
  bulb), "Car features" (wheel speed, steering, braking, nitrous, damage), "NFSU2 car" (hood open). Edit modes on the car's own meshes as NFSU's (the
  shared parts are not edited here: their own files). Nitrous (with the "NOS purge" part) and damage: "Car effects"
  below. Not done: carbon fibre kits, decals, the rim and spinner paints (DUMMY_WHEEL composite) and spinners' offset,
  neon, hydraulics, trunk audio, the doors / hood / trunk animations, the stock rear brakes' lower level of detail.

## NFS Most Wanted cars (`CARS/<car>/GEOMETRY.BIN`, `GLOBAL/GLOBALB.BUN`, `GLOBAL/attributes.bin`, speed.exe)

- Research notes with addresses: nfs-web `decomp/nfsmw/port-work/cars-parts.md`, `cars-skin.md`, `cars-render.md`.
  NFSU2's code (above) with the game's tables: `NfsuCarData.game` "nfsmw", `nfsu2_slot_tables`.
- GLOBALB: the part database version 6 with model entries of one mesh x levels of detail A..E
  (`NfsmwCarPartDatabase`, `NfsmwCarPartModel`), car types of 0xD0 bytes without wheels (`NfsmwCarTypeInfo`: names,
  tyre / rim sizes, `kind` 0 racer / 1 cop / 2 traffic, `skinned`, default paint), slot groups of 139 car slots
  (`NfsmwCarSlotGroups`, overrides: the Porsches', Carrera GT's and hatchbacks' spoilers), light materials of 168 bytes
  (`NfsmwLightMaterial`: NFSU's and two values no render code reads). Slots `NFSMW_CAR_SLOTS` / `NFSMW_CAR_PART_SLOTS` /
  `NFSMW_CAR_SLOT_PART_SLOTS`. GLOBALB writes back byte-exact.
- Parts (`nfsu2_car_slots`): the shop's BODY (whole body kits with KITNUMBER, setting their damage zones DAMAGE0_* and
  decal places `<CAR>_KITnn_<slot>`), SPOILER, ROOF, HOOD, FRONT_WHEEL (every rim of `CARS/WHEELS/GEOMETRY.BIN`, scaled
  to the car's tyres; the rear wheels take the front model); cops and traffic cars their own parts only; no exclusions;
  shared folders `NFSMW_CAR_PART_GROUPS` (PLATES never loaded). Drawing (`NfsuCarMeshController`, speed.exe 0x755800 /
  0x74e160): the damage zones hidden while undamaged, UNIVERSAL_SPOILER_BASE with an aftermarket spoiler only, no driver
  (the front end's), the decal shapes hidden; an aftermarket spoiler at the BASE marker SPOILER (SPOILER2 for USEMARKER2,
  `marker2`), the stock one as stored; roof scoops at ROOF_SCOOP; no exhaust, plate or mirror parts. A car whose BASE
  mesh lacks the marker of SPOILER / ROOF (`NFSMW_MARKER_SLOTS`; BMWM3GTRE46) keeps their stock part, not offered: the
  game would draw the shop's ones in car space, inside the body. Windshields (WINDSHIELD) take the window tint's light
  material.
- Wheels (`serializers/misc/nfsmw_attributes.py`: `NfsmwVault` reads the VPAK's collections, `vlt_hash` = Jenkins
  lookup2; `nfsmw_car_wheels` of the `ecar` collection of the lower-case base model: TireOffsets, TireSkidWidth, per body
  kit width scales and track offsets (mm), camber, the left wheels mirrored; the `tires` physics radius; linked file
  `NFSMW_CAR_ATTRIBUTES`). car.json `wheels` + `wheel_rig` (`nfsmw_wheels`); the viewer (`nfsu2WheelMatrix` with an
  `NfsmwWheelShape`): the rim mesh's own width / radius (its bounding box) scaled to the skid width x kit scale and the
  radius, the outer face on |TireOffsets.y| + the kit's track, camber 7 x value degrees lowering it 0.03 x value; brakes
  FRONT_BRAKE / REAR_BRAKE at their axles by the wheel mesh's FRONT_BRAKE / REAR_BRAKE marker. The wheels' rest height
  comes from the simulation (not in the files): estimated from the stock body's arch over each axle less the radius and
  `NFSMW_ARCH_GAP`.
- Skin (speed.exe 0x749520 -> 0x73b010, checked texel for texel against the exe's code): NFSU2's composite with the
  mask's green, one vinyl layer (`vinyl_layers` 1), no door lines, the 4 NFSU swatches the body paint's; paints of PAINT
  (GLOSS, METAL, PEARL; cops COP -> DRIVERHEAD, traffic TRAFFIC), RIM_PAINT, VINYL_PAINT, vinyl groups
  `NFSMW_VINYL_GROUPS`, defaults `NFSMW_DEFAULT_VINYL_COLORS` (the third empty); cops and traffic cars (`skinned` 0) their
  own `<CAR>_SKIN1`. Run-time slots (`nfsmw_runtime_textures`): the skin, the lights always the KIT00 ones
  (`<CAR>_KIT00_HEADLIGHT_ON`, brake lights `_OFF` / `_ON` while braking: `NFSMW_BRAKE_LIGHT_TEXTURES`), traffic tyres,
  the driver's DRIVER_PLAYER (DRIVER_A meshes) DRIVER_CUTOUT;
  the window slots `WINDOW_<side>` show WINDOW_FRONT (`NFSMW_WINDOW_SLOTS`, aliased under their own names as NFSU's).
- Lights and effect: flares (`nfsu_car_flares`) NFSU2's head / brake layers without a bulb colour, tail lights 0.5,
  reverse lights (LEFT_ / RIGHT_REVERSE), cop lights COPLIGHTRED / BLUE / WHITE / BRIGHTRED / BRIGHTBLUE / ORANGE
  flashing as the exe (`nfsmwSirenIntensities`, headlights wig-wag), not weighted by facing (`facing` false). Light
  material parameters `nfsmw_light_material_params` (envmap x 1, specular power x 1, alpha range x 0.25, every
  material's environment term). Markers: every NFSMW marker named (`NFSU_CAR_MARKER_NAMES`: reverse, cop lights,
  SPOILER2, brakes, doors / hood / trunk of COPMIDSIZEINT).
- The car effect (`shadeNfsmw`; nfs-web `decomp/nfsmw/port-work/rendering/reflections.md`): IDI_CAR_FX's technique of a
  shadow level (shader 3, ps_2_x), the one speed.exe draws the car with in the player's view within 400 m with shadow
  detail on (0x6e0ab0, 0x6e0200; technique 0, ps_1_1, in the other views). The front end's 3 directional lights
  (`NFSMW_LIGHTS`); per vertex, saturated as vs_1_1's colour outputs: ao = 2 x the vertex colour's red, D = DiffuseMin +
  N.V x DiffuseRange, S = SpecularMin + (N.V)^SpecularPower x SpecularRange, E = EnvmapMin + (N.V)^EnvmapPower x
  EnvmapRange (red; the light material's, Effect_SetLightMaterial 0x6c76e0), oD0 = (ao x light x D.rgb, D.a), oD1 = (ao
  x S, ao x E); per pixel tex x oD0 + 2 (R_L.V)^16 x D.a x S + 0.5 x env x E x D.a (R_L the first light reflected about
  the normal), alpha tex.a x D.a. env is the world's environment map (`setEnvironmentMap`, "NFSMW's car environment map"
  below), else the scene's sky. A material of render flag 0x100 without 0x80 (`envmap` 'only') has no diffuse or
  specular. Not drawn: the car shadow map's factor, the environment term's 18 pixel limit, technique 0 beyond 400 m.
- Editing: as NFSU2's; the tyres and brakes (drawn at the wheels) out of the car's handles (`_NFSMW_CAR_PLACED_MESHES`).
  GUI: "NFSMW car parts", "NFSMW paint and vinyls" (paint, a vinyl, its colours, window tint), "NFSMW lights" (braking,
  reversing, sirens), shown by day. Headlights: always lit, `_ON` textures and flares (speed.exe 0x737e30 / 0x742950:
  the `_OFF` textures are in no car pack; off only in an NIS or broken): no toggle. Nitrous and damage: "Car effects"
  below. Not done: carbon hoods (a texture swap), rim paints (DUMMY_WHEEL composite), decals, the driver in game, the
  cops' hood and trunk swinging open, broken lights.

## Car effects: nitrous and damage (NFSU, NFSU2, NFSMW)

- Research notes: nfs-web `decomp/<nfsu|nfsu2|nfsmw>/port-work/cars-nos-damage.md`. Particle emitter library of NFSU's
  and NFSU2's GLOBALB (`resources/blackbox/effects.py`): definitions 0x35021 (`NfsuEmitterDefinitions` /
  `Nfsu2EmitterDefinitions`, 0x220 bytes, version 4 in both: NFSU2's fields from the phases on 4 bytes further; told
  apart by which layout gives plausible lives and fractions, `_is_nfsu2_layout`; also in NFSU2's location bundles
  `L4Rx.BUN` and `FRONTEND/PLATFORMS/Showroom.BIN`) and instances 0x35020 (`NfsuEmitterInstances`
  version 5, 0xc0 bytes / `Nfsu2EmitterInstances` 6, 0xd0: the emitter's axes; NFSU2's stream files place theirs in
  the world); every file holding them writes back byte-exact. A
  definition's colour and size cubics pass through its 4 keys at the key times / 3. NFSMW's emitters are attrib
  collections (`nfsmw_emitter_group`: `emittergroup` `fxcar_nos` -> `emitterdata` `emcar_nos_fire`, `emcar_nos_glow`).
- Export (`nfsu_car_effects`, `nfsmw_car_effects`): car.json `effects` (CARFX group -> emitters as the viewer's
  `NfsuCarEmitter`, `nfsu_emitter_json` / `nfsmw_emitter_json`: ranges of the random values, blend of the texture's
  `alpha_blend_type`, its alpha test (`nfsu_alpha_test`: `alpha_usage_type` 1, NFSU's pixel alpha texel x A / 255 must
  exceed 0xAA, Speed1.exe 0x40f436 / ALPHAFUNC GREATER 0x408b62: NFSU's glass XETT_GLASSB, whose alpha peaks at 109 /
  130, never shows), the colour rules: NFSU texel x 2 x colour, NFSU2 texel x colour skipping alpha <= 20, NFSMW 2 x
  texel x colour dying at alpha 0, per second), `damage_zones` (`nfsu_damage_zones`, `nfsmw_damage_zones`), NFSU2's
  `nos_purges` (`nfsu2_nos_purges`: the NOS_PURGE parts' nozzles, the hood / wheel groups recoloured by HOODHUE /
  HOODSAT / HOODLUM, TIRE*: an HSL shift of the keys, 0x48b920); their textures (`nfsu_car_effect_textures`) of the
  linked file `NFSU_CAR_EFFECT_TEXTURES` (`GLOBAL/INGAMEB.BUN`, NFSU2 `InGameCommon.bun`, NFSMW `InGameB.bun`) and the
  window damage textures of GLOBALB. A window texture slot's objects keep its name (`<mesh>__WINDOW_FRONT...`: the slot
  aliases its window's texture, `NfsuCarRendering.window_names`) so each cracks by its zone.
- Viewer (`nfs-three-lib/nfsu-car-particles.ts` `NfsuCarParticles`, driven by `NfsuCarMeshController`): particles in
  car space, camera-facing quads per blend and texture, NFSU / NFSU2 fired per frame of 1/60 s (1 + rate x intensity),
  NFSMW per second; the car's wheel speed moves the world by them (not carried particles stream behind). NFSU and
  NFSU2 move every particle by the car's travel after the frame's spawn; NFSMW moves the older ones by it before the
  spawn, so a new one shows at the pipe (`moveFirst`: speed.exe fires the car effects after the car's move,
  RenderConn::UpdateServices 0x6e7a00, then EmitterSystem::Update 0x50d320 ages and moves them all), and compares a
  particle's alpha with its kill alpha as the vertex colour's byte (0x508c30: truncated). Places
  (`emitterPlaces`): position kind 1 the front axle's centre, 10 the exhaust markers of the meshes drawn (NFSMW with the
  marker's axes: out of the pipe), 12..17 / 20..23 the window / light markers, 28 the BASE's NOS_PURGE_LEFT / _RIGHT
  (mirrored), 29 the front tyres' front edges. "Nitrous": NFSU CARFX_NITRO at the exhausts + CARFX_NOS_BLOWOFF at the
  front axle (Speed1.exe 0x4286a0); NFSU2 CARFX_NITRO from 5 mph, below it the "NOS purge" part's hood then wheel
  emitters (speed2.exe 0x5f5730); NFSMW `fxcar_nos` (0x7561c0) and the nitrous light trail (0x744e20, the player
  views: above 0.2 m/s the brake light flares again at 8 points along each of 3 segments between the car's matrices of
  this frame and the two before, `addTrailFlares`, `NFSMW_TRAIL_*`). "Damage" (0..1, the same for every zone; `damage`):
  a zone's level counts its thresholds reached (zones whose marker the car lacks stay 0), a new level fires its CARFX
  break group once (glass, amounts 0.1 / 0.4 / 1.0); NFSU / NFSU2 windows WINDOW_DAMAGE0..2 (NFSU2's REAR_DEFROSTER with
  the rear window; NFSU's WINDOW2 damage textures equal WINDOW2), NFSU's side mirrors and license plate gone from level
  2; NFSMW (levels 1 / 2 at `NFSMW_DAMAGE_THRESHOLDS`, the game's come from its simulation): the DAMAGE0_* scratch meshes
  from level 1, the windows WINDOW_DAMAGE0 from level 2, a cop's DAMAGE_* slots their DAMAGE1 parts from level 1. No
  deformation in any of the three games; lights look the same damaged.

## NFS Underground 2 props and scenery objects (`GLOBAL/InGameCommon.bun`, `TRACKS/STREAML4R*.BUN`, speed2.exe)

- The same blocks and editor as NFSU's (above), field meanings for NFSU2 from `speed2.exe` (nfs-web
  `decomp/nfsu2/speed2.exe.gzf`: NFSU's names; work files, probes, ops and the effect disassembler `fxdis.py` in
  `decomp/nfsu2/port-work/`). The meshes have header version 0x16 (`NfsuMesh.game` "nfsu2"): its
  bounding box volume and triangle density (`nfsu2_volume_density`, the scenery's level of detail), the materials'
  bone palettes (`NfsuMeshMaterial.bone_palette`, worldbone), markers 0x13401A (`NfsuMeshMarkers`), car mesh
  locations 0x00134004 (`Nfsu2MeshLocations`, the record of the streamed texture packs: `NfsuStreamEntry`).
- Sections (`Nfsu2StreamingSection` of the location bundle `L4R<x>.BUN`): X geometry, Y textures (most textures of a
  stream file are in its own packs; the rest in the linked `GLOBAL/InGameCommon.bun`, `GLOBAL/GLOBALB.BUN`,
  `TRACKS/LOC<n>DYNTEX.BIN`), Z0, drivable sections (number % 100 in 20..39: terrain, the props scenery of number -
  20, the ground topology 0x80034130 (`Nfsu2Topology`, speed2.exe Topology_LoadChunk 0x5e78a0: header 0x34131 with
  a grid of 32 m cells from `origin`, polygons 0x34134 laid out as NFSU's, cell entries 0x34136, cells 0x34137 (count
  << 16 | first)), smackables 0x34027 (`Nfsu2Smackables`: 0x70-byte records, boxes and a world matrix), world lights
  0x80135000 (`Nfsu2WorldLightSection`: header 0x135001 version 4, box tree 0x135002 kept as bytes, 0x60-byte lights
  0x135003 `Nfsu2WorldLight`, most of their values not traced: the scenery draw 0x5d6ad0 builds a 0x1c0-byte light
  context (Lights_ComputeInstanceLighting 0x48f600 of Lights_GatherAt 0x48e3d0) for an instance whose mesh header has
  flag 0x40 (0x488ec0: header byte +0xe) within 100 m of the view, not in the environment map views 0x10..0x15, and
  draws it with that context and flag 0x200 cleared (0x5c5930); IDI_WORLD_FX and IDI_WORLDREFLECT_FX read no light
  parameter, so the world as drawn here is unchanged by it (what reads the context, likely the player's headlight
  effects WORLDHEADLIGHT*, is not traced; not drawn), light flares 0x80135100 (`Nfsu2LightFlareSection`: header 0x135101
  version 3 with the flares' box, 0x30-byte flares 0x135102 `Nfsu2LightFlare`: position, direction, type, flags; every
  flare of the files type 9, flags 2 or 4), sound triggers 0x80036000 (not decoded) and emitter instances 0x35020;
  the light and flare chunks of every stream file write back byte-exact), more props
  (1..19), extras and panoramas (40..99). A section ends with its sceneries
  (`Nfsu2Scenery`: header, instances, definitions, cull tree `Nfsu2SceneryTree`, override hookups, preculler bit grids);
  its packs keep their own labels, the group name of their header (the section whose scenery they serve) before the
  file name. The location bundle (`Nfsu2LocationBundle`, the world below) has the scenery overrides 0x34107
  (`Nfsu2SceneryOverrides`) and groups 0x34108 (`Nfsu2SceneryGroups`: race barriers, smackables; free roam enables
  FREE_ROAM*: spotlights and shop beams), the streamer barriers 0x34112, the visible sections 0x80034150.
- Drawing: compiled D3DX effects in the exe's resources (`IDI_*_FX`, `g_effect_table` 0x7ff7d0), the mesh flags pick
  world / worldreflect / worldbone / car as in NFSU; per draw the exe remaps them by the game's state (headlights,
  reflections, depth of field: not exported) and the runway light textures to "runwaylight" (`nfsu_object_effect`:
  world with the texture's U clamped). world: texel x vertex colour x 2, alpha texel x vertex alpha (not doubled);
  alpha test above 0x5f; `alpha_blend_type` 5 / 6 blend with the destination alpha (exported as "alpha" / "additive"); scrolling in
  1/1024 per second (`nfsu_texture_scroll(..., game='nfsu2')`), for world and runwaylight. "model.json" `game` "nfsu2"
  gives `NfsuMeshController` these rules (`nfsuGameRules`).

## NFS Most Wanted props and scenery objects (`GLOBAL/InGameA.bun`, `TRACKS/STREAML2RA.BUN`, speed.exe)

- The NFSU blocks with NFSMW's own mesh blocks (`NfsmwMeshHeaderChunk`, `NfsmwMeshChunk`, `NfsmwMeshMaterial`,
  `NfsmwVertex60` / `NfsmwVertex44`); field meanings from `speed.exe` (nfs-web `decomp/nfsmw/speed.exe.gzf`, work files
  in `decomp/nfsmw/port-work/`). A material picks its effect (`effect`, `NFSMW_EFFECTS` = the exe's effect table) and
  texture slots (diffuse, normal map, height (unused), specular map, opacity (unused)); one vertex buffer per run of an
  effect. `NfsuMesh.game` "nfsmw", `materials`, `texture_ids`, normals.
- Scenery (`NfsmwScenery`): NFSU2's cull tree, override hookups and preculler as 0x34105 / 0x34106 / 0x34107
  (`NfsmwSceneryTree`...), 4 mesh slots (0 full detail, 1 fallback, 2 lower detail, 3 reflections), instance flags
  `NFSMW_INSTANCE_FLAGS` (uint32: shadow casters, world detail, race barrier flips). Location bundle: overrides 0x34108
  (`NfsmwSceneryOverrides`, 6 bytes), groups 0x34109 (`NfsmwSceneryGroups`), hierarchies 0x8003410B (the parts of
  smackables). Sections (`NfsmwStreamingSection`): X geometry, Y textures, V shared props, drivable sections number %
  100 in 40..79. The stream file's smackables 0x34027 (`NfsmwSmackables`: 0x40-byte records, a quaternion and a position in
  the physics frame (-world y, world z, world x)); its camera ground 0x34159, collision 0x3b801 (a pack of named
  articles, `WCollisionPack`), emitters 0x3bc00 and sound triggers 0x80036000 are not decoded; it has no lights.
- Drawing (`nfsu_object_effect`: `NFSMW_CONTROLLER_EFFECTS`; `nfsu_texture_shading`): lit per vertex by the sun object
  (ambient x vertex colour + sun x N.L, the "sunny" time of day lighting of `GLOBAL/attributes.bin`, light materials
  only for cars and characters), worldnormalmap / worldreflect per pixel by the material's normal and specular maps
  (`nfsmw_material_maps`, written to "textures/"; the stored tangents are dP/du, the bitangent dP/dv: the viewer
  builds the frame from screen derivatives), glossy windows, billboards (trees), the sky. Alpha test above 0x5f, blend
  3 (ZERO, INVSRCCOLOR), back faces culled for opaque textures without alpha test and `flags` bit 1 (`cull`; the
  stored winding is counter-clockwise about the normals), `tilable_uv` clamps (`clamp`), scrolling in 1/1024 per second.
  `NfsuMeshController` ports it (`NFSMW_SUNNY_LIGHTING`; the GUI lights it from the viewer sky's sun direction).
  Textures: the stream file's own packs, else `GLOBAL/InGameA.bun` and `GLOBAL/GLOBALB.BUN` (`NFSU_INGAME_BUNDLES`).

## NFS Underground race paths (`TRACKS/TRACKBnnnn.lzc`, `resources/blackbox/maps/nfsu.py`)

- Race ids: 10xx circuits, 11xx sprints, 12xx drag, 13xx drift; 1099 is a test track (`STREAML1RX`, no roads).
  Every race bundle has the track paths chunk 0x80034147 (`NfsuTrackPath`: NFS HP2 PS2's 0x34148 records / 0x34149
  points, one path, the race route, 2D; its zones 0x3414a, `NfsuTrackPathZones`) and the roads chunk 0x34121
  (`NfsuRoads`: roads of 0x27c-byte headers and 136-byte nodes with heights, extents, slopes and 23 lane offsets
  (Speed1.exe Roads_LinkChunk 0x442b70, Road_FindNearestNode 0x442690), `road_id` >= 100 = side streets; 0x34122 /
  0x34123 / 0x34124, records of 0x20 / 0x170 / 0x108 the game stores and no ported code reads, not decoded), the position markers 0x34146 (`NfsuPositionMarkers`, also NFSU2's TrackPosMarkers*.bin and
  NFSMW's L2RA.BUN), the ground for the physics 0x34130..0x34134 (`NfsuTopologyTree*`: HP2 PS2's quad tree with
  16-byte squares holding their centres, the bounds 0x34134; polygon terrain = Speed1.exe's TerrainTypeInfoTable index;
  the collisions extrude each polygon 1 m along its normal and take |normal z| < 0.1 for a wall). GLOBALB's race settings 0x34201 (`NfsuTrackInfos`: name, folder, point to point, number, the AI racers' start
  roads) and race HUD messages 0x34a07 (`NfsuRaceMessages`: the race types each is enabled in, PlayerMessages
  0x4367e0). `matches_chunk` (record
  sizes) leaves other layouts of these ids raw. All 31 race bundles and GLOBALB write back byte-exact.
- `nfsu_track_paths` (`BlackBoxRoad`s: a height None = from the world, `blackbox_road_heights`) gives path 0
  (`blackbox_route`) with heights of the nearest road segment (`nfsu_heights_from_roads`, the least distance + height
  difference to the previous point: bridges) and every road (`nfsu_roads`): the race bundle's world's "world_roads.json"
  (`NfsuWorldSerializer`, the worlds below). `BlackBoxTrackBundleSerializer.track_paths` is the hook of the whole-track
  export (NFS HP2 PS2's), `_serialize_route` writes `track_route.json`. NFSU2 and NFSMW: their own sections below.
- What Speed1.exe reads of a race (`resources/blackbox/maps/nfsu_race.py`; addresses in nfs-web
  `decomp/nfsu/port-work/race-data.md`): path 0 made a Catmull-Rom spline (0x4432a0: n + 3 control points, a loop
  wrapped, an open path's ends repeated), which the progress, laps and timing lines follow. It is a progress curve,
  not a driving line: the game's routes cut between streets at shortcuts (1001's points 51..55 lie 18..45 m from any
  road or ground). The stored point distances are the spline's arc lengths (`route_distances`, within 0.4 m on every
  race); `end_distance` of a loop up to its first point, of an open path the last point's distance + its last segment
  again. The zones (kind 10 sections streamed ahead, 0x444870; 0..3 a car put back on the road, 0x430e00; 5, 9...;
  0x4436d0) hold route distances: their position's and their corners' least and most projections on the route. The
  markers: car i starts on the marker of index i of its direction (ForwardStartingPosition 0x8e55c895 /
  BackwardStartingPosition 0x8f90f7bf; fewer markers than cars: on the route, 0x422580), the timing lines are their
  markers projected on the route (ForwardStartLine, BackwardStartLine, the sprints' Forward- / BackwardFinishLine of
  index 1, SplitTimeBoundary1 / 2; a missing one at a share of the lap, 0x434640). The roads' node `route_distance` is
  the node's projection on the route (every city race within 1 m: side streets too). The race's ground covers the
  ground around its own streets only (16..46 % of the city races' ground together), its barriers are its Z section
  of the stream file (`NfsuRaceLoadedSections`), the race's drivable sections `NfsuRaceDrivableSections`. Not traced:
  0x34122..0x34124, 0x35020 / 0x35021, 0x80135000 / 0x80135100 (lights and flares: headers of 28 / 64 bytes, kept
  raw; the `matches_chunk` of NFSU2's blocks wants its 32 / 96-byte headers), 0x80036000, 0x3b300, 0x34250.

## NFS Underground track editor (the race route of the world editor, "Save as race")

- The world editor of a race bundle (below) has the edit kind `route_point` (`ROUTE_SPATIAL_EDIT_KIND`: a `route`
  kind, `see_through`, handles lifted 0.5 m; `RouteSpatialEditable` of library/spatial_edit.py under
  `BlackBoxWorldSpatialEditable`, its `race_route*` hooks NFSU's on `NfsuTrackBundle`, a point's chunk the section whose
  boundary holds it): points moved, added (`spatial_action` 'insert' after a point), deleted, the route made a loop or
  not, reversed (a loop keeps its first point; the zones of the backward race made the forward race's and the other
  way round, `reversed_zone_values`: a zone's direction is its race's cars' heading), its start line put at a point
  ('start'). Each edit is one change of the
  bundle making the race again (`nfsu_route_values`): the path record and points (a loop's closing point a copy of its
  first one), the zones' and the roads' route distances, the markers (`route_markers`: the files' grid of 2 rows of 4
  cars 3.5 m apart 2.75 m behind the line, rows 5.6 m apart, the backward start 13.5 m on (a sprint's at its finish),
  the splits at a third and two thirds; the start line keeps the route distance its marker projects to within 30 m,
  else 12 m after the first point, an open route's at least the grid's length after its first point and its finish
  as far before its end (`RouteLines.of`: no car of a grid placed past the route's ends); markers of other names kept), the race's drivable sections with the route's added.
  A race edits only what its bundle holds: no other race's bundle is read (no ground, roads or barriers of the
  others), so a route away from the race's streets has no ground for the cars (`route_off_ground`: the points over
  no ground polygon) and no AI roads there.
- "world_route.json" (`nfsu_route_json`, every export call) and "world_ground.json" (`ground_outline`, once: the edges
  of the ground polygons no other ground polygon shares) feed the GUI (`blackBoxLoadLayout`: overlays Race route (the
  spline every 4 m), Start grid and timing lines, Backward race grid and lines, Route points off the ground, Race's
  ground; the route panel). Save writes the opened race. "Save as race" (`track_slots` / `save_track`, endpoints
  `track_slots` / `save_track`): the city's races of the route's kind (a loop: circuits 10xx, else sprints 11xx, named
  by GLOBALB's `NfsuTrackInfos`; not the opened race) get `TRACKB<race>.lzc` (the edited bundle with its race lists'
  race made the slot's, `race_number_values`, written with the opened file's JDLZ compression; `save_race`) and the
  opened race's `TEX<race>TRACK.BIN` as theirs. The race keeps its GLOBALB settings (name, laps...) and the opened
  race's Z section (barriers, start banners). Checked against the loaders' layouts (a saved file read back); in the
  game: not run here.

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
- `nfsu2_roads` (`nfsu2_routes_path`, the world's linked file `NFSU2_LOCATION_ROADS`): every road of
  `ROUTES<bundle>/RoutesAll.bin`, the world's "world_roads.json" (`Nfsu2WorldSerializer`, below) with heights of its
  ground (`world_floor_heights` of `serializers/misc/blackbox_world_floor.py`: `NfsuFloorGrid` / `nfsu_ground_heights`
  of the terrain meshes TRN_* of every section (L4RG keeps most of its terrain in props sections), their positions and
  triangles read from the stream file's bytes, `raw_mesh_triangles`; under 1 s for L4RA).

## NFS Most Wanted road network (`TRACKS/L2RA.BUN` chunk 0x3b800, `resources/blackbox/maps/nfsmw.py`)

- `NfsmwRoadNetwork`: a "CARP" pack (table of 16-byte entries: tag stored last character first, kind, size, count,
  offset from the entry; then the data blocks, 0xAA-padded to 16 bytes): grid cells `CGcn` (raw), grid `CGrd`, header
  `RNhd`, 4385 nodes `RNnd` (32 bytes: position, profile, up to 7 segments), 710 lane profiles `RNpf`, 1308 roads
  `RNrd` (not decoded), 6538 segments `RNsg` (22 bytes: cubic Bezier between two nodes, length in m * 65.536, handle
  lengths in m * 131.072, directions as signed bytes * 127; units fitted to the stored lengths, 0.03 % median error).
  Positions are simulation axes (Y up): world / scenery axes are (z, -x, y) (checked against the ground under the
  nodes). `matches_chunk` wants this exact 12-tag table; L2RA.BUN writes back byte-exact. Other CARP packs (0x3b811,
  NIS bundles) stay raw.
- The roads of the network (`nfsmw_track_paths`, `serializers/misc/nfsmw_road_network.py`; the world's
  "world_roads.json", below): segments chained through nodes with two segments, sampled every 10 m / 15 degrees of
  turn, heights from the nodes, rounded to 1 cm (about 1 MB, 4772 roads). Races keep no route: `GLOBAL/gameplay.bin`
  lists their checkpoints and `BARRIER_SPLINE_*` barriers, the game routes them over the network.

## NFS Underground, NFS Underground 2 and NFS Most Wanted worlds (`TRACKS/TRACKBnnnn.lzc`, `TRACKS/L4R*.BUN`, `TRACKS/L2RA.BUN` + their stream files, the world editor)

- NFSU has no free roam: a race bundle `TRACKBnnnn.lzc` (`NfsuTrackBundle`, JDLZ; loader: chunk 0x34107) is its world
  (`NFSU_WORLD`, `NfsuWorldSerializer`): its streaming sections table (`NfsuStreamingSections`, no centre) of its stream
  file. Every circuit and sprint race (10xx, 11xx) lists the same 401 sections of `STREAML1RA.BUN` (all of Olympic
  City; only the preload flag differs), the drag and drift races 74..112 of `STREAML1RB/RC/RE.BUN` and their Y0 in
  `STREAM<location>_<race>.BUN` (file 2, the linked texture pack `nfsu_world_race_stream`), the test track 1099
  `STREAML1RX`. The stream file is shared by the races of a location (an edit of it shows in all), the boundaries are
  the bundle's own. The visible sections 0x80034150 (`NfsuVisibleSections`, Speed1.exe 0x446db0): boundaries 0x34151
  (140-byte records, 16 points of which `num_points` used) of the drivable sections A1..T9 (number % 100 in 1..9; their
  numbers unshifted, `drivable_offset` 0), visible lists 0x34152 (148 bytes, 64 places), the race's drivable sections
  0x34153 and loaded sections 0x34154 (its Z section). The city: 101 boundaries, 7 of sections without a table record
  (K7, K9, L8, J8, E9, C7, M2: the camera there takes the nearest boundary's); the terrain and buildings are in the
  props sections (TRS<sections>_TERRAIN / _ROAD, XB_* buildings in world coordinates), the drivable ones hold props;
  X99 (always loaded) holds the sceneries of 85 numbers without a section (a chunk each, `holder` X99); Z1..Z17 the
  barriers and start markers of a race each (Speed1.exe Scenery_GetDrawnSections 0x446400 draws the loaded Z sections:
  the layout's `always` are Z0 and the race's 0x34154 ones), Z0 one object. Mesh header 176 bytes (no volume, no
  density), definitions without names (`definition_name`: the first mesh's), instance and cull node boxes int16
  (`integer_boxes`: moves round them outward). Levels of detail (0x445ec0, the view mask & (flags ^ 0x60)): hidden with
  0x2, 0x8 (a forward race), 0x10; size K x (radius + 4) / max(d - R, R) (0x445e10), none below 2 pixels; the first of
  slots 0..3 with a mesh whose `min_pixel_sizes` the size reaches (section JSON `pixels`), none after the last; slot 4
  the road reflection's, 5 the mirror's. SKYDOME / SKYDOME_ENVMAP get no model (0x4457c0): the sky code draws SKYDOME
  in the main views (0x571870) where its first instance stands (Scenery_GetLocatorMatrix 0x5715d0, Z0's), with its own
  textures (the world's `sky`, below). Textures: the stream file's,
  `GLOBAL/INGAMEB.BUN`, `GLOBALB`, the race's stream file, `TRACKS/TEX<race>TRACK.BIN` (`NFSU_WORLD_TEXTURE_PACKS`).
  Roads: the race's (0x34121, with heights), its route ("world_route.json", the track editor above); the ground for
  heights the data lacks: TRS* / TRN_* meshes of every section (`floor_mesh_prefixes`).
- The location bundles: NFSU2's `Nfsu2LocationBundle` (loader: chunk 0x34110 without 0x3b800; every `L4R*.BUN`) and
  NFSMW's `NfsmwLocationBundle` (chunks 0x34110 and 0x3b800): the streaming sections table (`Nfsu2StreamingSections`,
  393 sections in L4RA, `NfsmwStreamingSections`, 720; `center` a 2D point), the visible sections 0x80034150 (header
  0x34151 with g_SectionNumberOffset: NFSU2 20, `Nfsu2VisibleSections`, speed2.exe VisibleSections_LoadInto 0x5e9c10;
  NFSMW 40, `NfsmwVisibleSections`, speed.exe 0x731e70), boundary polygons 0x34152 (NFSU2 int16 point counts,
  `Nfsu2SectionBoundary`; NFSMW a byte, `NfsmwSectionBoundary`), visible lists 0x34153 (NFSU2 fixed 0xa4-byte records
  of 72 places, `Nfsu2VisibleSectionList`; NFSMW 0x14 + 2 x capacity, `NfsmwVisibleSectionList`), 0x34154 / 0x34155
  raw; a drivable section n + offset has boundary and list number n; the other boundaries are around the sections of
  their own number (NFSU2's 41..99, NFSMW's 81..99 of each letter; no list), while a props section n (NFSU2's C1) has
  none: n is its drivable section's (`BlackBoxWorld.boundary_number`). The camera's drivable section is the one whose
  boundary holds it (NFSMW 0x72ca00: else the nearest boundary; NFSU2 0x5e00d0: within 0.1 m, else the loaded
  sections of number % 100 below 10: the viewer takes the nearest); the game draws and loads its visible list
  (scenery numbers: a props scenery n lives in the drivable section n + offset; X / Y / V entries are the shared
  geometry and texture sections) and every Z section. The lists leave out what a car on the section's roads does not
  see (behind the buildings: 122 of NFSU2's 255 drivable sections leave out a drivable section within 250 m), holes
  from a camera over the streets: the viewer also loads the drivable sections within 100 m of the boundary's box
  (`BLACKBOX_NEAR_SECTIONS`, about 4 more than the lists' 22). Both write back byte-exact.
- The world (`serializers/misc/blackbox_world.py`, `BlackBoxWorld` of a `WorldGame`: `NFSU2_WORLD` / `NFSMW_WORLD`,
  the cull tree chunk, drivable offset, flags field and no-matrix flag (NFSU2 `flags` 0x100, NFSMW `exclude_flags`
  0x200), the meshes the scenery gives no model, the slots and the mesh header layout; cached by `blackbox_world`):
  the stream file read lazily (the GUI's edits change the same data) and indexed once from its chunk headers
  (`stream_index`, mapped: every mesh's pack chunk and chunk in the pack, header box, triangle count, volume and
  density; NFSMW 564 and NFSU2 1794 mesh ids are in two packs: an object takes its own section's copy; a mesh loaded in
  the stream file's tree takes its header's box, volume and density from there, `current_mesh`: an "Edit model" edit
  moves the pivots and the boxes of objects placed after it). The chunks are
  the sections holding sceneries (NFSU2 L4RA 368, 255 drivable; NFSMW 606, 435 drivable; Z0 always drawn); a chunk's
  node is its table centre at the median height of its objects' box centres (a props scenery may place objects
  kilometres away). Objects of meshes in world coordinates have position 0 and a radius reaching the origin.
- NFSU2 levels of detail (speed2.exe Scenery_CullInstance 0x5d6570, View_GetPixelSize 0x5d64d0, the main view of one
  screen): hidden with flags 0x2, 0x10 and in free roam (a forward race) 0x8; flag 0x10 cleared by the scenery groups
  the game enables (`BlackBoxWorld.scenery_groups`, "world_layout.json" `groups`: free roam's FREE_ROAM, or
  FREE_ROAM_STAGE0 / _STAGE0A at the career's start: shop beams, spotlights, street posts; a race's BARRIERS_<race>
  and PLAYER_BARRIERS_<race>, Race_EnableBarriers 0x578060); size = K x (radius + 6) / max(d - R, R)
  from the stored position, none below 17 pixels; slot 0 at world detail 2 when its mesh has fewer than 40 triangles
  or a box volume and size / max(density, 6) >= 4, else slot 1; a slot without a mesh draws nothing; slot 2 the
  reflections'. SKYDOME and SKYDOME_ENVMAP (0xBE43EDBB, 0x72923C81) get no model: the sky code draws SKYDOME in the
  main views (0x60f880) centred on the camera at scale 1 (a 9.7 km hemisphere), effect IDI_SKYMORPH_FX (2 x the texel x
  the vertex colour, the texel of the time blended with the next one's by SkyMorphAlpha), its own textures
  SKY_SUNRISE_A / _CAP drawn as those of the sky code's time (`TRACKS/LOC4DYNTEX.BIN`): with the setting at 0x870d14
  on (0x5bf1b0), the cycle of 0x60faa0 (sunrise, night, sunset, night: the pair index steps by one when the timer's
  seconds % 300 reach 60, a 20 s morph to it), the first sunrise; off, night. Shading: speed2.exe's world effects as the props' (IDI_WORLDREFLECT_FX: 2 x
  texel x vertex colour + the reflection x texel alpha x vertex alpha).
- NFSU2's fog (speed2.exe 0x614300, its caller 0x5cb020; the vertex shaders of IDI_WORLD_FX, IDI_WORLDREFLECT_FX,
  IDI_RUNWAYLIGHT_FX, IDI_SKYMORPH_FX; not the worldbone and car effects): the data maps "Normal Fog" and "Night Normal
  Fog" of the location bundle (chunk 0x8003B600, `BlackBoxDataMaps`: per map a header (name hash, area, counts), field
  types and offsets, records, a quad tree of 8-bit 0x3B607 or 16-bit 0x3B608 nodes, 0x5f0930 / 0x5f0a30; bound by
  name, 0x77f750..0x77f810; the other maps: "Night Raining Fog", "Fog Blend Distance" (50: the camera's moves blend the
  values over 50 m), "Horizon Fog Visibility", "Sunrise / Night Screen Tint", "Rain", "Wind", unnamed ones; NFSMW's
  L2RA has the chunk too, its use not traced) sampled at the camera's x, y and blended by the sky's night share: fields
  0 density, 1 start, 2..4 the colour (5..7 kept in 0x89e850..0x89e858, their reader not traced); FogValue = (250, 1 /
  (250 - start), min(1 - density, 0.6)), the factor clamp((250 - view depth) x y, z, 1), the pixel blended towards the
  colour by 1 - factor (D3D vertex fog). In the viewer (`data_map`, "world_layout.json" `fog`: `day`, `night`;
  `blackBoxDataMapRecord`, `nfsu2Fog`, `NfsuFog` shared by the world's `NfsuMeshController`s): "Scene" > "Fog" on at
  first; the night share 1 with the Night sky, else 0 (the morph between times not drawn); without the rain (its
  "Night Raining Fog" blend by the rain amount) and the debug override (0x8a1d70). Cost: a few instructions a pixel.
  The dark freeway decks (TRN_CN_ROADA_CHOP_G6 / G12 of G26, G32: vertex colours about 11 / 255) are world effect
  meshes: no light reaches them (above), the fog lifts them towards its colour with the distance from the fog's start
  (the least factor 0.4..0.6 from 250 m), near the camera they stay as dark as their stored colours draw them.
- NFSMW levels of detail (Scenery_CullInstance 0x729120, View_GetPixelSize 0x729060): size as NFSU2's, none below 18
  pixels; slot 0 at world detail 2 / 3 unless the mesh has 40 triangles or more, d >= 25 m and size / max(density, 6) <
  8.7, else slot 2; slots 0 and 2 take slot 1's mesh when they have none; SKYDOME and SKY_SPECULAR (0xBE43EDBB,
  0x90F70174) get no model (0x7311f0). The detail settings, the same in every view (`nfsmwDetailShown`): an instance of
  flag 0x100 (the baked shadow meshes) is drawn below g_ShadowDetail 2 only (0x729120 -> 0x6c29a0; from 2 the game draws
  shadow maps, not drawn here); one of flag 0x80000 at world detail 3 only (SKYDOME_XENON, 15 km from the centre: the
  viewer's far plane is 50 km, the adapter's `cameraFar`), one of 0x40000 below it only unless it has 0x100
  (Scenery_DrawView 0x723fa0, g_WorldLodLevel 0x9017f4 through 0x982b9c; 4310 of the 4329 SHD_* instances of L2RA have
  0x40000 | 0x100: drawn at every world detail). "Scene" > "World detail" 0..3 (3 the PC game's highest, at first) and
  "Shadow detail" 0..2 (0 at first) pick them (`NFSMW_WORLD_RULES.detail`, `BlackBoxWorldDetail`).
- NFSMW's sky (speed.exe 0x6d1cf0, 0x6db310, 0x6de210): with the sky effect's shader technique (IDI_SKYBOX_FX; the
  effect object's +0x40, set on every PC with shaders) the sky code draws SKYDOME_XENON centred on the camera at scale
  1 in the players' views (`NFSMW_SKY`), SKYDOME and the SKY_MIDDAY_A_* layers only without shaders (not drawn here);
  the generic model draw (0x6da9b0) skips SKYDOME then, and draws the XENON instance where it stands. The effect
  (`NfsuMeshController`'s sky, `nfsmwColorGlsl`): the light the sunny sky scatters into the view per vertex
  (Effects_SetFogAndSun 0x6d6cf0: Br, Bm of the sunny timeofdaylighting set, Rayleigh and Henyey-Greenstein over a
  fixed 15000 m (the vertex shader's 2^(-21640.4 (Br + Bm))), x FogInLightScatter 10) under the clouds of the dome's
  texture at two scrolls and SKY_TEXTURE_MISC_1..3 (SkyShader_Start 0x6c60f0: SKY_NEXGEN_CAP_A on the second texture
  coordinates of the 44-byte vertices, CLOUDS_B, CAP_B), CloudIntensity (1/3, 0.02, 0.01) of a cloud cover of 0,
  CloudScroll 0.02 a second of the race time. Checked against speed.exe: Br = FogSkyColour (the sun object's +0x70) x
  (0.0001 + FogSkyColourScale x 0.01 x (0.01 - 0.0001)), the bounds 0x901938 / 0x90193c, Bm the same of FogHazeColour
  (+0x80, +0x94; 0 for a scale of 0), FOG_CONST_1 = Br x 3 / (16 pi) (0x8afb5c), FOG_CONST_2 = Bm / (4 pi) (0x8afb58),
  the vertex and pixel shaders of IDI_SKYBOX_FX as ported: the sunny set gives a hazy grey blue (about 0.43, 0.53,
  0.61 at right angles to the sun) where no cloud covers it. The game draws it under its visual treatment (not drawn
  here) and blends the 8 timeofdaylighting instances of the time of day (+0xc0..+0x14c, +0x160 / +0x164; here the
  sunny one). Not compared with a game screenshot.
- NFSMW's fog (the vertex shaders of IDI_WORLD_FX, IDI_WORLDNORMALMAP_FX, IDI_WORLDREFLECT_FX, IDI_GLOSSYWINDOW_FX,
  IDI_TREE_FX; Effects_SetFogAndSun 0x6d6cf0: FOGVALUE = the sun object's +0xa0, timeofdaylighting FogDistanceScale, 4
  in the sunny set; Fog_Br_Plus_Bm, Fog_Const_1..3 as the sky's): s = min(the eye's distance x 4, 2500), the ambient term
  (vertex colour x AmbientColour) x exp(-s (Br + Bm)), the light the sky scatters into the view over s ((Const_1 (1 +
  cos^2) + Const_2 HG) / (Br + Bm) x (1 - exp(-s (Br + Bm))) x FogInLightScatter) added after the doubling
  (`NfsuMeshController`, "Scene" > "Fog", on at first). NFSU's world effects (fx\world.fx...) have no fog.
- The road reflection of NFSU and NFSU2 (Render_DrawWorld Speed1.exe 0x409580 / speed2.exe 0x5caad0, Render_AddCullViews
  0x408f00 / 0x5b9c20; nfs-web `decomp/nfsu/port-work/rendering/FINDINGS.md`,
  `decomp/nfsu2/port-work/rendering/reflections.md`): the view 4, ROADREFLECTION, drawn when the road reflection option
  is on (the highest setting; NFSU's level 2 also draws the scenery), with the player's camera (the view shares its
  camera, NFSU 0x78d270). Its cull mask 0x800 | 0x10 | 0x8 (a forward race) | 0x40 (View_SetupCull Speed1.exe 0x53e290,
  speed2.exe 0x4888a0; the mask's low byte & (flags ^ 0x60) hides): only objects of flag 0x40, never of 0x10 or 0x8
  (0x2, reflection only, is drawn). Their slot: NFSU 4 from its least size (0x445ec0), NFSU2 2 from 32 pixels; NFSU2's
  objects of flag 0x400 (the terrain) are culled into it with slot 1 (0x5d6570) but never drawn (Scenery_DrawView
  0x5d6ad0 with 8, the view's only drawing, skips them). The matrix's m[2][2] negated (the object flipped about its
  origin: a prop below the road it stands on, a world-space mesh placed at the origin about z = 0), an object without a
  matrix (NFSU 0x200, NFSU2 0x100) as stored (none has a reflection mesh). Drawn into a 320 x 240 target (0x40a890 /
  0x5ba060) cleared black (0x40abd0 / 0x5ba3c0): no sky, the objects, the player's car mirrored about the ground under
  it (Speed1.exe 0x570db0, speed2.exe Render_DrawCarReflections 0x631250), its light flares (Speed1.exe 0x570950,
  speed2.exe 0x630de0; NFSU2's brake glow 0.34 m to the camera there, not 0.2: 0x61ae90). NFSU2 at its highest setting
  (g_RoadReflectionEnable 3) draws the view without fog (every effect but the car's with fx\worldnofog.efx in a target,
  0x5c5930) and blurs it after the scenery and cars, before the flares (0x5c7e40: fx\filter.efx, the texels 1 and 3 away
  weighed 1/3 and 1/6, across into a second target, then down). worldreflect adds the target's texel at the pixel's
  place on the screen x vertex alpha x texel alpha.
- The viewer's road reflection (`BlackBoxWorldRules.reflection`, `nfsuReflectionSlot`, `nfsu2ReflectionSlot`,
  `reflectionMatrix`): the objects in instanced meshes of a scene of their own
  (`BlackBoxWorldMapEntity.reflectionScene`) with the cars' reflections (`addReflectedObject`,
  `NfsuCarMeshController.createReflection`), drawn without fog with the camera into a 320 x 240 sRGB target from the
  `onBeforeRender` of a mesh drawn first (`renderReflection`; the materials sample nothing meanwhile), NFSU2's blurred
  (`NFSU2_REFLECTION_BLUR`), then the cars' flares (`addReflectedGlow`, `createReflectionFlares`; the world's flares at
  the ground-mirrored height not drawn); sampled through `NfsuReflection` (the main view's viewport). "Scene" > "Road
  reflection", on at first. Cost (headless Chrome on the GPU, the home views, before NFSU2's blur): NFSU2 L4RA 123
  objects, 384 -> 192 fps; NFSU TRACKB1001 105 objects, 196 -> 175 fps. Not compared with a game screenshot.
- NFSMW's road reflection: drawn only in the rain (___eDisplayFrame 0x6de300, Render_AddCullViews 0x6bfdd0: the player
  view's rain amount +0x36a0 above 0.01, set by 0x758100), and worldreflect adds it x the rain amount (0x6d71f0): none
  in the viewer's dry sunny weather (`NFSMW_WORLD_RULES` has no `reflection`).
- The cars' environment map (`BlackBoxWorldRules.environment`; `BlackBoxWorldMapEntity.environmentMap` renders it while
  a car samples it, `NfsuCarMeshController.setEnvironmentMap`; "Scene" > "Environment map"): every face every frame (the
  games' highest setting), each cleared black, then the sky dome without depth where the game draws one, then the
  scenery; no cars. NFSU (Speed1.exe 0x409580, views 10..15): a 128 x 128 cube at the camera, near 0.5, far 64 m, the
  world's SKYDOME for the game's SKYDOME_ENVMAP (which the export lacks), the objects of flag 0x20 with their slot 5,
  those of flag 0x100 raised 2 m (`nfsuEnvironmentSlot`, `nfsuEnvironmentRaise`). NFSU2 (EnvMap_SetupViews 0x5c3450,
  views 0x10..0x15): a 128 x 128 cube 0.95 m above the car the camera follows (0x61ab50, `setEnvironmentCar`), not at
  the camera; faces in the camera's axes, looked up by the reflected ray x WorldView (= world axes and directions,
  checked under Unicorn); near 0.5, far 64 m; no sky (SKYDOME_ENVMAP is in no file); the objects of flag 0x40, slot 1
  with 0x400 (the terrain) else 2, from 32 pixels at K 256 (`nfsu2EnvironmentSlot`), without fog; drawn after the road
  reflection. Not drawn: the world's light flares in the faces (NFSU2, NFSMW), the cars' (NFSMW), each face's own camera
  plane test (every face gets the cube's objects, three.js clips the rest). Not compared with a game screenshot.
- NFSMW's car environment map (___eDisplayFrame 0x6de300, views 0x12..0x17, after the road reflection; nfs-web
  `decomp/nfsmw/port-work/rendering/reflections.md`): a 256 x 256 cube 0.95 m above the car the camera follows
  (UpdateEnvironmentMapCameras 0x756060, EnvMapEyeOffset 0x9053b0; here above the car model's origin, the game's at its
  geometry position), the faces turned as NFSU2's (eEnvMap::UpdateCameras 0x6da350), near 0.5, far 100 m; the sky dome
  at 0.0065 of its size at the cube's centre (StuffSkyLayer 0x6db310, layer 3: about 63 m, inside the far plane;
  `skyScale`); the objects of flag 0x40 (or 0x8000000), not 0x10 or 0x2, at the detail settings
  (`nfsmwReflectionViewShown`), from 32 pixels at K = half the screen's width (0x6be9f0): slot 2 for flag 0x80, slot 0
  for 0x1000100, else slot 3, none without that slot's mesh (`nfsmwEnvironmentSlot`); those of flag 0x100 with a matrix
  raised 2 m (0x902148, `nfsmwEnvironmentRaise`); with the world's fog (no swap to a fog-less effect found for render
  targets). The car effect samples it (`shadeNfsmw`, above).
- NFSMW's wind sway (Scenery_CullInstance 0x729120 / 0x73cad0, the players' views): a mesh whose header has flag 0x80
  (31 in L2RA: trees, bushes, boats) turns by a = 1.5 sin(phase + w) degrees, phase = int(60 x) % 360 of the
  instance's x, w the wind clock (45 degrees a second, back to 0 past 360): about the wind's direction in its own axes
  (the world's x, no car) by -a, then about its z by a; in the vertex shader (`nfsmwSwayGlsl`, mesh JSON `flags`).
- NFSMW's light flares of the drawn meshes' markers (0x729120, the players' views; 21 meshes of L2RA: median poles,
  traffic lights, cat's eyes): flare type = marker type + 14 of the table 0x8f2868 (`NFSMW_MARKER_FLARE_LAYERS`, layout
  `marker_flare_layers`, mesh JSON `markers`: the marker's translation less the header transform's), placed by the
  object's matrix; marker types 3..5 weighted by the facing (their direction from the object's position to the flare's
  in the ground plane), drawn as NFSU2's (`addMarkerFlares`, `drawFlares`). Not reproduced: the game keeps 50 flares a
  frame (the first its cull reaches, the cars' and the sun's among them); the sun's lens flare (type 21, 0x503830).
- NFSMW's scenery groups (location bundle 0x34109, named by hash, of the overrides 0x34108): SMOKEABLE (the
  smackables: the game's smackable objects stand at their instances until hit, in free roam too: shown at first) and
  SCENERY_GROUP_DOOR (0x64b460); the race groups (BARRIERS_<race>...) have no name here.
- Export (`BlackBoxWorldSerializer`, `serializers/blackbox_world.py`; `Nfsu2WorldSerializer`, `NfsmwWorldSerializer`;
  props `serializers/misc/world_props.py`): the geometry once, in the folder of the file holding it, the stream file's
  (`BlackBoxStreamSerializer`; its location bundle `BLACKBOX_STREAM_LOCATION` cuts it into sections: NFSU2's / NFSMW's
  `<location>.BUN` of `STREAM<location>.BUN`, NFSU's first race streaming from it, every race of a stream file lists
  the same sections), placed by dummies; the location or race bundle's export is JSON only. The location's files:
  "world_layout.json" (`game`; `geometry`: the geometry's folder, relative: "../STREAM<location>.BUN/", "" the same
  folder; `textures`: those of its own "textures/", the light flares' and an NFSU race's own (`race_texture_packs`:
  its stream file's Y0, TEX<race>TRACK.BIN, the textures neither the stream file nor the game's other packs hold,
  `_race_textures`); chunks: name, number, `file` (its section's), node, drivable, objects, visible chunks, boundary;
  `always`; `sky`: the game's sky dome, `WorldGame.sky` / `WorldSky`, `BlackBoxWorld.sky`: its prop, its instance's
  matrix and position (NFSU) or none (NFSU2: centred on the camera), the dome's textures the sky code draws as a
  time's (`replaced` -> `times`), the first time; the times' textures written with the dome's prop, `_sky_textures`),
  "world_roads.json" (`world_roads`, NFSU2's `nfsu2_roads` on the ground, NFSMW's road network), a world with a race
  route of its own (NFSU's) "world_route.json" (`world_route`) and "world_ground.json" (`world_ground`; the track
  editor above). The geometry's files (`write_geometry`): "world.json" (the sections: name, number, `file`, position,
  objects; `textures`: those of its "textures/"), "sections/<name>.json" per chunk (`section_files`; the dummies: id, name, `props` of the slots, matrix
  rows, position and LOD centre relative to the node, bounding box (the view test, View_TestBBox: NFSMW 4730 objects
  reach beyond their LOD sphere), radius, flags; `props`: name -> key (pack and chunk in it), mesh name, triangles,
  density and volume), "props/<name>/" per mesh (`write_nfsu_mesh_prop`, `write_prop`; names `prop_names` by
  `StreamIndex.prop_names`: the mesh name, "<name>__<key>" for each of several of one name: NFSU2 cuts mesh names to 27
  characters, copies of a mesh in two packs): "geometry.obj" (its own coordinates, RGB colours as stored / 255, texture
  coordinates, game normals, an object "p<n>" per part), "material.mtl" (textures "../../textures/<hash>.png") and
  "model.json" (name, key, mesh id, game, `road` (a ground mesh of the roads, `WorldGame.is_road_mesh`), the parts with
  the props' shading, `nfsu_part_shading`; `vertex_alpha` (one value or one per vertex: the OBJ has RGB only, and the
  world effect multiplies the texel's alpha by it (IDI_WORLD_FX: oD0.w = the vertex colour's alpha, oC0.w = texel
  alpha x it): a mask of 0, 127 or 255 on most NFSMW meshes, so the College district's alpha blended graffiti of vertex
  alpha 0 is drawn by no one, and an unblended part's alpha only tests: `NfsuMeshController` writes it opaque and its
  inverse multiply blend (the oil stains) keeps the destination alpha, three.js's canvas being composited with the
  alpha); `uv1` the sky's second coordinates; NFSMW's `flags`, `markers`), "textures/<name hash:08x>.png" (the
  stream file's packs, then the game's `texture_packs`: NFSU `GLOBAL/INGAMEB.BUN`, `GLOBALB`; NFSU2
  `GLOBAL/InGameCommon.bun`, `GLOBALB.BUN`, `TRACKS/LOC<n>DYNTEX.BIN`, `NFSU2_WORLD_TEXTURE_PACKS`; NFSMW
  `GLOBAL/InGameA.bun`, `GLOBALB.BUN`, `NFSMW_WORLD_TEXTURE_PACKS`; a part drawing a texture none of them holds names
  it all the same, its MTL material without an image: an NFSU race's own, which the race's export writes and lists, the
  viewer drawing a name of neither list untextured, `BlackBoxWorldSource.hasTexture`; the drift races 13xx lack a
  quarter of their stream file's textures, as before this layout); with `maps__add_props_to_obj` "map.obj" of every
  dummy's prop in place (`write_placed_props_obj`). The GUI's world editor writes both into one folder (layout
  `geometry` ""; the race's own textures there too) with "world_objects.json" for its search: a section's JSON when the
  map loads it (`serialize_chunks`, fingerprint: the section's JSON, made for the requested sections only:
  `export_chunks` without pruning) and a prop when an object first draws it (`serialize_preview_asset` "meshes": prop
  names); a mesh's pack and the texture packs are parsed for it and unloaded again, unless an edit was made meanwhile
  (`unload_unedited`: a GUI call's edit of that pack would be dropped). The stream file's export writes everything
  (props 256 at a time, the sky dome's too: no object draws it). The GUI's "once" is once per state of the files read
  (`_export_state`, "world_state.json"): the stream file and texture packs (paths, picked ones too, and states on disk)
  of "props/" and "textures/", with the opened file and the roads file of the files written once (the layout's
  `files_version`, by which the GUI fetches them again); files of another state are deleted first. A prop is written
  again while its pack is loaded in the stream file's tree (an edit) and once more after (`edited`: the edit
  discarded, the file read again).
  The exports run one at a time (`_EXPORT_LOCK`: pywebview runs each GUI call in a thread of its own, which would parse
  and unload the same lazy packs and write the same files together) and every file is written to a temporary name and
  moved into place (`_write_atomically`; on Windows a file the GUI's server holds open is moved when it lets go, tried
  again for up to a second): a texture read half written stays black in the viewer. The viewer asks for a
  prop that failed once more and for a texture that failed to load again with the next mesh drawing it, both
  logged as errors (the GUI log).
  NFSU2's animated plane meshes (ANM_JUMBOPLANE_1A_DW_*, hidden by flag 0x10) hold no geometry: every copy of L4RA's
  stream file (12) has 0 vertices, 0 triangles and an empty vertex chunk, so they are written as empty props.
- Edits (`BlackBoxWorldSpatialEditable`, `resources/blackbox/maps/blackbox_world_spatial.py`; the bundle's
  `world_game`, `world_instance_block`, `world_instance_flags`): kinds `section` (every object of its sceneries moved
  and turned about z around its node, the cull trees refitted, its table centre and boundary (if it has one) moved: values of both
  files, the stream file's by `ResourcePath`: the stream file opens in a tab of its own, saved from there) and `object` (a scenery instance: its pivot the centre of its first slot
  mesh's header box placed by the instance; moved: position and box shifted, matrix kept; turned: rows of the new
  axes with the old signed scales, stored as 2.13 fixed point first so the pivot lands where asked (a turn putting a
  value beyond its -4..4 refused: objects scaled more than 4 along an axis, `_stored_rows`), box of the mesh
  box's corners; an object of the no-matrix flag gets a matrix; its scenery's cull tree refitted: the stored node boxes
  are exactly the unions of their children). The handles carry the instance's id in the stream file (`resource_id`)
  and `details` (definition, meshes and slot names, flags). The game data of the stream file that belongs to the
  moved thing follows it in the same change: a moved or turned object takes the preculler record 0 (NFSU2
  `preculler_index`, NFSMW `preculler_info_index`; record 0 is empty in every preculler of the games' files: drawn
  from every cell, never culled where it now stands, `_preculler_values`); a moved section takes along the chunks of
  its stream file range (`_move_section_data`): NFSU2's ground topology moved by whole 1/8 m with its grid's origin and
  box (never turned: the grid runs along the world's axes), the smackables (NFSU2: matrices and boxes; NFSMW: the
  positions, the orientations not turned) and NFSU2's emitter instances (matrices). What stays (NFSU2's lights,
  flares, sound triggers, streamer barriers and `ROUTES<location>/` roads; NFSMW's collision, camera ground, sound
  triggers, emitters, road network and scenery overrides' places; NFSU's race ground, roads and route) is listed by the
  edit warnings add-on (`library/edit_warnings/blackbox.py`, "Game data": the objects and sections moved since the
  file on disk, the ground polygons inside a moved object's old box).
- GUI: the track viewer with `NFSU_WORLD_ADAPTER` / `NFSU2_WORLD_ADAPTER` / `NFSMW_WORLD_ADAPTER` (`blackbox-world.ts`,
  skill `track-viewer-and-3d-export`; the camera starts on a street at the city's centre, `blackBoxHomeView`; NFSU's
  overlays the race's roads and route), drawn by `BlackBoxWorldMapEntity` (nfs-three-lib; the game's `BlackBoxWorldRules`:
  `NFSU_WORLD_RULES`, `NFSU2_WORLD_RULES`, `NFSMW_WORLD_RULES`). The sky of the layout (`BlackBoxWorldSky`, `loadSky`):
  the dome's mesh shaded as the world's, drawn first without depth writes, at its instance (NFSU) or each frame at the
  camera (NFSU2); "Scene" > "Sky" (the entity's `sceneOptions`): NFSU2's times Sunrise (the game's first) / Night /
  Sunset, NFSU's "The game's", or the viewer's sky alone. The morph between times is not drawn. NFSU2's light flares
  (section JSON `flares`: position relative to the node, type, flags, direction; layout `flare_layers`:
  `NFSU2_WORLD_FLARE_LAYERS`, the layers of type 9 of the table 0x7f3cc8, texture HEADLIGHTGLOW of GLOBALB written
  once) as LightFlare_Draw (0x490920) draws them in the main view: `drawFlares`, a sprite per layer facing the camera,
  `nfsuFlareLayer`'s size (30 pixels x the metres per pixel clamped to 0.001..0.1, 2 x wide) and colour (RGB x t, alpha
  2 x t x A; weighted by the facing with flag 4 only), 4 m towards the camera, faded out between 32000 and 40000 m2
  from it, additive, of the loaded sections: a gg-web-engine sprite batch per layer (`flareBatch`, a
  `SpriteBatch3dEntity` child of the world's entity, its buffers written by `drawFlares`; the move towards the camera
  is the sprite's depth bias, its size scaled to keep the game's size at the moved place). Not drawn: their road reflections (HEADLIGHTGLOW at the mirrored
  height). "Scene" > "Scenery
  group" (NFSU2): the objects of FREE_ROAM (shown at first, as free roam), FREE_ROAM_STAGE0 / _STAGE0A, or none
  (`showGroup`: their flag 0x10 cleared). The area panel (`BlackBoxWorldAreaComponent`) shows
  the section's streaming record, its run time slots apart and read-only (fields described "Run time slot",
  `runTimeFieldNames`: NFSU's state and memory, NFSU2's / NFSMW's wanted, state, frames and memory); the object panel
  (`BlackBoxWorldObjectComponent`) the instance's fields, its rotation and scale matrix as stored (2.13 fixed point,
  row by row, each row's length the scale along that axis; a value typed is rounded to 1/8192 and is one change of the
  stream file) and its run time slots (NFSU's frame flags) read-only.
- "Edit model" of a world's object (`BlackBoxWorldSpatialEditable.spatial_models`): its definition's meshes (every slot),
  each the mesh chunk of the stream file's geometry pack (`<stream>__chunks/<pack>/data/chunks/<index>/data`), opened in
  the stream file's tab in `NfsuSolidBlockUiComponent`. An edit there redraws only that mesh in the world
  (`blackBoxMeshKey`, `BlackBoxWorldMapEntity.reloadMeshes`: the export writes a loaded mesh again when asked for).
  The objects' stored boxes and cull trees stay as they were: the edit warnings add-on lists the objects drawing an
  edited copy as their pivot mesh whose box it grew out of by more than 5 cm beyond the file's
  (`library/edit_warnings/blackbox_mesh_boxes.py`; the game culls by them); turning an object makes its box again from
  the mesh, a move shifts it as it is.
- Mesh ids no file holds (`BlackBoxWorld.missing_mesh_ids`): some definitions' slots name meshes that are in no file
  of the game. NFSMW L2RA has 24 such ids in 491 references, NFSU2 L4RA 38 in 666, NFSU's city 35 in 442. They are
  in no pack of the stream files, `GLOBAL/InGameA.bun` / `InGameCommon.bun` / `INGAMEB.BUN` or any other file;
  NFSMW's include SKY_SPECULAR's slot 3. The games resolve a slot's mesh by its name hash among the loaded solids
  (NFSU Solid_Find 0x540680), so they draw nothing for them, and neither does the viewer. The object panel names such
  a slot `<id> (in no file of the game)`, and "Edit model" lists it disabled (`MISSING_MESH_REASON`).
- "Edit texture" of a world's object (`BlackBoxWorldSpatialEditable.spatial_textures`): the textures of its definition's
  meshes (every slot, NFSMW's normal and specular maps too) by name hash, in the stream file's packs, then the world
  serializer's `texture_packs` (`serializers/blackbox_textures.py`); the GUI opens the file and selects the texture in
  its pack. A mesh descriptor's triangles: the packs of its own file, then `NFSU_PROP_TEXTURE_PACKS`; a car's:
  `NFSU_CAR_TEXTURE_FILES` (`nfsu_texture_refs`); the run-time skin (`<CAR>_SKIN1`) is in none. NFS HP2 PS2 meshes and
  tracks offer none.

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
  0xB0300001 (`is_nfs6_ps2_bundle`; NFSU's are 0x80134000 / 0xB3300000), `Nfs6Ps2TrackBundle` with sceneries too,
  `Nfs6Ps2CarGeometry` for a car's, `Nfs6Ps2ModelBundle` for another one with a mesh pack. Every track and global
  bundle writes back byte-exact. The bundle blocks subclass `Nfs6Ps2ChunkBundle`: `Nfs6Ps2CompressedBlock` takes the
  loader's class itself (`AutoDetectBlock`), so a plain `.LZC` bundle (GLOBALB) is no track and a
  bundle of models (INGAMEB, FRONTB) no plain bundle.
- Meshes (`nfs6_ps2_mesh`): VIF packets for the game's VU1 microprogram (layout in its docstring, strips:
  `nfs6_ps2_strip_skips`, the R register LFSR of the VU). Vertices are local: a scenery instance places them
  (`v @ rotation + position`, rotation 2.14 fixed point); the mesh header's matrix is the modelling one, not used.
- Textures (`nfs6_ps2_texture_to_image`, `library/utils/ps2.py`): 4 / 8-bit indexes, GS-swizzled when the level's
  `swizzled` flag is set (whole GS pages), 256-colour palettes in CSM1 order, alpha 0x80 = opaque (doubled).
- `Nfs6Ps2TrackBundleSerializer` (a `BlackBoxTrackBundleSerializer`): the track in the Black Box worlds' format
  (`serializers/misc/nfs6_ps2_world.py`, the GUI's below; game axes, Z up), the conversion (`serialize`) writing it
  whole: "world.json", "sections/Section_<number>.json" per scenery with an instance drawing a mesh (the dummies), a
  prop per mesh ("props/<name>/", `write_nfs6_ps2_props`: names `nfs6_ps2_prop_names`, "model.json" `key` the mesh id;
  the vertex colours as stored, RGB / 255 in the OBJ, alpha in `vertex_alpha` (0x80 the GS's 1.0); the game draws texel
  x colour / 128, the textures are stored at half brightness: drawn without the colours a track looks twice too dark;
  nfs-web reads them; `road` for the road surface, `road_part_prefixes`: meshes RD_ / RDDRT_ / TRN_DRV / LI_RD_, nfs-web
  snaps its routes onto them), the textures of `TEX<track>TRACK.BIN`, `TEX<track>LOCATION.BIN`, `GLOBAL/INGAMEB`,
  `GLOBAL/DRIVTEX.BIN` (the linked files `NFS6_PS2_TRACK_TEXTURE_PACKS`), the layout and race files below; with
  `maps__add_props_to_obj` "map.obj" of every dummy's prop in place.
  `textures.json` (`serialize_texture_settings`): the GS settings of every texture written to `textures/`, keyed by its
  file name without `.png` (`<name_hash:08x>`): `name`, `alpha_blend`, `alpha_fix`, `alpha_test`, `vertex_lit_env`,
  `repeat`, as car.json's (`nfs6_ps2_texture_settings` in `serializers/bitmaps.py`, shared with the cars), and for an
  animated texture `animation` (`fps`, `frames`: the file names from it on, the frames no mesh draws written too;
  `world.animations`).
  Race objects: scenery instances with flags 0x4 / 0x8 are drawn in forward / backward races only (DrawAScenery
  0x14fe18: the tracks' barriers `XS_TRACK_BARRIER*`, start lines `TRACK<nn>_STARTLINE_FORW` / `_BACK`): dummies of
  their sections with the flags (`NfsuWorld.race_direction_flags`), listed by `race_objects.json` (`format_version` 1,
  per direction `x`, `y`, `z` 0 and `objects`: `mesh`, `section`, `position`; null: none), for nfs-web, whose free roam
  drives every road: keep the names.
  Collision (`serializers/nfs6_ps2_collision.py`): the topology polygons 0x34132 (exact copies once) as
  "sections/<name>.collision.json" per section (`format_version` 1: `vertices`, `polygons`, `terrain`, `flags`). A
  polygon goes with the section drawn over or under its centre (`assign_polygons_to_chunks`), a wall with the terrain
  at its foot (`polygon_height_ranges`: the side walls stand from -508 to 508 m), else with the nearest drawn triangle.
  The sky dome `SKYDOME` (placed by its scenery instance, 0x11c5f8) is not in the sections: `spherical.png`
  (`library/utils/nfs6_ps2_sky_to_spherical.py`). `track_route.json`: path 0 of the track paths chunk 0x80034147 (the
  race route, 2D) with heights from the world's floor triangles (`nfsu_ground_heights`), and the other paths as
  `roads` (`nfs6_ps2_roads`: branches, their open ends joined to the nearest of their `near_points` on another path);
  `Nfs6Ps2TrackBundleSerializer.track_paths`, written by `_serialize_route`. "race_route.json"
  (`nfs6_ps2_route_json`: NFSU's "world_route.json" keys, the markers' `heading` from the route, and `lanes`: every
  route of 0x34121, `number`, `traffic`, `points` [x, y, z]) and "race_ground.json" (`edges` of the ground polygons:
  `ground_outline`) for the track editor below, written by every export.
  GUI: `NFS6_PS2_TRACK_ADAPTER` (`nfs6-ps2-track.ts`: `hasSkybox`: `spherical.png` from the export's
  files, `loadBundledSky`) draws the track with the Black Box worlds' entity (`BlackBoxWorldMapEntity`,
  `NFS6_PS2_WORLD_RULES`) as SLUS_203.62 draws it. The track viewer's export (`serialize_chunks`,
  `serializers/misc/nfs6_ps2_world.py`) is in the worlds' format (`BlackBoxWorldSerializer`'s files): the chunks are the
  sceneries with an instance drawing a mesh (`Nfs6Ps2TrackChunks`, the last track's kept in the process:
  `nfs6_ps2_track_chunks`; the sky dome left out, the shadows SHD_ / SHADOW drawn), the section files written when the
  map loads them (their objects: the instance's slot props, matrix, position, box, radius, flags, `pixels` =
  `min_pixel_sizes`, `facades`; fingerprint the world's key and the JSON, so an edit of the race writes none again),
  the props when an object first draws them (`serialize_preview_asset` "meshes", `write_nfs6_ps2_props`: vertex
  colours as stored, each part's shading `nfs6_ps2_part_shading`: NFSU's world effect
  with game "nfs6_ps2", GS ALPHA 0x0a / 0x44 / 0x48 = none / alpha / additive, the alpha test, clamping, the
  animation, `render_order` 1 for a texture `drawn_late`), "world_layout.json" (`geometry` "", the chunks, `zones` with their
  polygons and chunk lists, `always` = sections 90..99, `outside` = sections below 100), "race_objects.json" (the
  directions with objects: the viewer's "Race objects"), "track_route.json" and "race_route.json" when the bundle's data
  changed (`_layout_and_race_files`, `nfs6_ps2_data_state`: the data object and `ChangeExecutor.revision`, which every
  edit steps; about 0.4 s); the textures of every slot's mesh, "textures.json", the sky and "race_ground.json" once
  per world ("track_state.json", its key the world's (`nfs6_ps2_world_key`: every chunk but the race's,
  `NFS6_PS2_RACE_CHUNK_IDS`, a fingerprint of 0.3 s made again only when the data's state changed), the texture packs
  read and `NFS6_PS2_WORLD_FORMAT_VERSION`; a new key drops the sections and props written). The first call takes
  about 4 s (the world parsed, its textures and sky written), the others a few ms: the viewer asks for chunks two at
  a time and for props a few at a time, one call after another. The viewer loads the chunks by the visible
  zones (`blackBoxZoneGraph`; "Scene" > "Every section" loads all), each object at the slot of its size on the screen
  (`minPixelSizeSlot`, NFSU's rule; "Level of detail" forces a slot), the facades turned towards the camera
  (`nfs6Ps2FacadeMatrix`), the race objects of the direction picked (`nfs6Ps2ObjectShown`: 0x10 never), each mesh part
  shaded as above (skill `track-viewer-and-3d-export`); under it the bundle's chunks as a chunk list (as NFSU's race
  bundles): the mesh packs `eLabScenery0` .. `eLabScenery99` (their meshes in the model editor), the sceneries named
  `Section <n>` (`Nfs6Ps2Scenery.peek_label`), the visible zones `Nfs6Ps2VisibleZones`.
- Track editor (`resources/blackbox/maps/nfs6_ps2_race.py`, `Nfs6Ps2TrackBundle` a `RouteSpatialEditable`; rules checked
  on the 30 tracks with nfs-web's port of the race code, src/nfs6/nfs6-physics, probes and notes in nfs-web
  `decomp/nfs6_ps2/port-work/track-editor/`): the kind `route_point` (`NFS6_PS2_ROUTE_SPATIAL_EDIT_KIND`; a handle's
  chunk the nearest chunk's pivot, its height the ground under it nearest to the AI routes' there, else the world's
  floor) edits path 0 of the track paths as NFSU's editor does (move, insert, delete, loop, reverse, start here). The
  game makes each path a QuickSpline (Catmull-Rom, a loop wrapped, an open path's ends extrapolated: it goes one
  segment past the last point), its control points' arc lengths of 16 chords a segment (CalibrateLength 0x23dc00):
  the stored distances and `end_distance` (within 0.02 m on every track; `route_spline`, NFSU's `RouteSpline` with
  `ends='extrapolated'`). A car's route distance is a TrackPathCoordinate (UpdatePosition 0x208048, ported as
  `Coordinate`: nearest point, its neighbours and near points, Newton on the spline's parameter), the race's progress,
  laps, timing lines (the lap fraction of a marker's coordinate) and the grid's headings follow it. Each edit makes
  again (`nfs6_ps2_route_values`): the path records and points (a loop's closing point a copy of the first one), the
  branches after them (start / end keep the files' offsets from their first / last points' projections, scale =
  span / spline length, their point distances start + arc x scale: exact on every branch), every point's near points
  (the three nearest points of other paths, 0x100 points none; the files' are near ones, not always the nearest), the
  distance of every point of the routes 0x34121 (the coordinate walked along each route from its first point, as
  SetFirstAndLast 0x1c2600 walks it: within 0.06 m on all 30 tracks), the markers (`route_markers`: grids of car i 10 +
  7.5 i m behind the start line, columns 2.5 m left / right; a loop's backward start line 72.5 m before the forward
  one, both grids between them; a point to point race's start at least 65 m after the first point, its finish 80 m
  before the end, its finish lines the other direction's start lines; the start lines and splits kept where their
  markers project (splits within 250 m, in order), else 80 m after the first point / at thirds (quarters with a third
  split); markers of other names kept). The routes' ranges and the signposts' distances are the game's
  (InitTrackRoutes 0x1c3250 at load). Reverse bakes the backward race in (`reversed_route`: the AI racers' routes 1..49
  as ReverseRoutes 0x1c2ab8 turns them, the traffic's lanes kept; the signposts onto them `ReverseSigns`; the branches
  turned; the Forward / Backward markers swapped; scenery instance flags 0x4 / 0x8 swapped). A move changes thousands
  of route point distances (one change). The rest stays the bundle's: ground and walls (the ground around its own
  roads: `route_off_ground`), the routes' points and driving lines and the signposts (no AI away from them), barriers,
  the settings of GLOBALB (name, point to point, the AI's start route). "Save as track" (`track_slots`, `save_track`):
  the tracks of its location (track = location x 10 + variant) of the route's kind by GLOBALB's `point_to_point`
  (linked file `NFS6_PS2_TRACK_SETTINGS`, the block's; without it the variants 3 and 6 are the point to point ones),
  named by it: TRACKB<track> with the opened file's extension and compression (COMP), its 0x34200 the track's GLOBALB
  record, the opened track's TEX<track>TRACK.BIN / TEX<track>LOCATION.BIN copied. Checked by reading the saved files
  back; in the game: not run here (the disc's ZZDATA.BIN is built from the unpacked files elsewhere).
- Sceneries (SLUS_203.62 LoaderScenery 0x14ecd0, ScenerySectionHeader::DrawAScenery 0x14fe18, the cull functions;
  `probe_scenery.py` and plates in nfs-web `decomp/nfs6_ps2/port-work/formats/`): the header is the section's run time
  record (section number, most below 100); the visible zones (chunk 0x34106, `Nfs6Ps2VisibleZones`, 0x120-byte records
  listed in place: a section number below 100, a polygon of up to 16 points, a list of up to 64 sections;
  FindVisibleZone 0x14f2b0, GrandSceneryCullInfo::WhatSectionsShouldWeDraw 0x150950; notes in nfs-web
  `decomp/nfs6_ps2/port-work/track-viewer/`): with the camera in a zone the loaded sections 90..99 and those of its
  list are drawn, in none the sections below 100 (23..52 zones a track, all 30 write back byte-exact); a definition (`Nfs6Ps2SceneryInfo`, 40 bytes) has 3 levels of
  detail (mesh ids, `min_pixel_sizes` against K x R / (d - R), R = radius + 4: the first slot whose size is reached
  and has a mesh), `facades` (slot drawn turned about z towards the camera instead of the instance rotation:
  XT_FLOWERINGTREEA_*, COH_BOAT*); the cull tree 0x34104 is NFSU's (`SceneryTreeNodes`: every instance reached once,
  checked on all 4324 sceneries). Instances of flag 0x200 (terrain, roads) have the identity rotation and position 0
  (world coordinates) and a large radius. Texture draw order (Solid_DrawGroups 0x10dd58): a texture `drawn_late` is
  drawn after the others, sorted by its box's depth (eNewAlphaSortKey); the others in the render list's order. The
  viewer sorts the objects of a late part back to front by their boxes' depth (`fill`), not the parts of different
  meshes among them. The view's cull mask (SetupSceneryCullInfo 0x10f858): 0x10 always (never drawn); 0x1 in the view
  modes 3 and 4 (eGetCurrentViewMode; 240 instances of the 30 tracks: S10_LIGHTBEAMA_*, SHD_SECTION10_SKID): "Scene" >
  "View mode" (`NFS6_PS2_WORLD_RULES.viewModes`); 0x102 in the views 4..9 (not the players' main views): 0x2 hidden,
  0x100 (1324 instances: the SHD_ / MORESHADOW_ shadow meshes) raised 2 m there; the race direction's 0x8 / 0x4. The
  conversion's chunks draw slot 0 with the instance rotation; the viewer draws the game's slots and facades (above).
- The VU1 passes of the sceneries (notes and decompiled functions in nfs-web
  `decomp/nfs6_ps2/port-work/track-viewer/lit-env/`): GrandSceneryCullInfo::StuffScenery 0x150eb8 gives an instance
  with a matrix whose mesh has any of the flags 0x1c0 (eModel::IsLit, the mesh header +0x32) a light context of its
  own (elSetupLightContext 0x115978: light 0 the sun, the constant position (-0.74, 0, 0.55) x 10000 of
  _GLOBAL__I_LightTypeStrings 0x117098 minus the object's, colour 80 x the database's intensity; lights 1, 2 the
  first two of QueryLightDatabase 0x115370 at the object, the track's light pack 0x80034015; ambient 85 or the
  database's; the eye the camera's position; the environment matrix 0x2d70f0), an instance without one (flag 0x200:
  roads, terrain) the view's world context (SetupWorldLightContext 0x107900: the same at the origin, the eye the
  camera - 10 x its forward + 4 up). On the 30 tracks no scenery is lit (0x80: the helicopter only, not a scenery;
  the light pack lights the cars, drivers and helicopter only, not decoded); the roads (RD_*, RDDRT_*, ~50..110
  instances a track) have the specular pass 0x40 with the lighting material "Road" (0x1c3745; race set: paint
  exponent 2.5, alpha 0 + 35 x the sun's paint specular), the fire trucks of locations 1 (FIRETRUCK_00) and the gas
  tanker of 2 (XB_GASTRKTANK_L1A_00) the environment map pass 0x100. Every `vertex_lit_env` texture of the tracks is
  opaque (0x0a) and a road's: their alpha test is off (mode 1 of RenderTarget_Setup 0x105ac0), so the specular alpha
  hides nothing. The environment map (TheOnlyEnvMap 0x2d6340, EnvMap_SetupViews 0x1175c8, UpdateEnvironmentMapCameras
  0x123ba0, CreateEnvMap 0x118150): 6 views from the player's car (+ 0x2e0260) in the frame of the look from the
  camera to it, composed into a 256 x 256 sphere map (CT16, TEX0_2 of the GIF tag 0x318, View_UploadVuState 0x10ac50;
  ComputeReflectionST 0x1179b0: ST = R.xy / (2 |R + (0, 0, 1)|) + 0.5); in the view modes 1 and 2 the views 0 and 5
  every frame and one of 1..4, else one view a frame (the schedule 0x2d6fd0). The export
  (`serializers/misc/nfs6_ps2_world.py`, format 2) splits a mesh's parts by texture and passes (`nfs6_ps2_part_passes`:
  `specular`, `environment`, the race set's VU1 vectors of GLOBALB's material, the linked file
  `NFS6_PS2_TRACK_LIGHTING`), writes the game normals (/ 127) for them and SPECULARFALLOFF (0x184d1f8, eFixUpTables
  0x103e68) with the textures. The viewer (`nfsuEffectInShader`, `Nfs6Ps2Passes` of `BlackBoxWorldMapEntity`): the
  roads' main pass alpha from the world eye's reflection towards the sun, SPECULARFALLOFF x the vertex colour added by
  it (GIF tag 0x320: ALPHA 0x58, Cs x Ad + Cd); the objects' environment pass the cube of the surroundings rendered at
  the camera (one face a frame, 128 px: the world's objects and sky over the scene's background; rendered only while an
  object drawn that frame has a mesh of the pass, `ps2EnvironmentDrawn`) at the reflection,
  added by q1.w + q2.w x the reflection's z towards the camera (ALPHA_2 0x48); "Scene" > "Road specular" and
  "Environment map". SKIPPED: the sphere map's resampling and CT16 colours, the views' own culling (the objects drawn
  for the main view are drawn into the cube), the camera instead of the player's car, the 2 instanced meshes with the
  specular pass (tracks 43, 6x) taking the world eye instead of the camera's, a `vertex_lit_env` texture's environment
  pass (by the destination alpha: none on the tracks), the specular pass over a pixel the main pass's alpha test
  discards (the road puddle masks' RD_PUDDLE_MASK).
- Animated textures (0xB0300100, `TextureAnimPack`, NFSU's layout; LoaderTexturePack 0x100820,
  UpdateTextureAnimations 0x1abd80): GLOBAL/INGAMEB (BULB, TRACK_BARRIER_NEON; SMOKE at 0 fps: never animated) and
  every `TEX<track>LOCATION.BIN` (water, creek beds, tunnel lights, barrier flashes, traffic lights, HELI_ROTOR); the
  other texture files carry an empty one. Frame = trunc(fps x frames of a 60 Hz counter / 60) % frames, frame j's
  texture shows frame (j + that)'s; `texture_anim_pack_frames` (`serializers/bitmaps.py`, 0 fps left out) gives
  each frame texture the frames from it on, `nfs6_ps2_texture_animations` those of several bundles.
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
  Its materials are unlit and linear mipmapped, as nfs-web draws them (`Scene.unlit`): GLTFLoader turns `vertexColors`
  on for the COLOR_0 meshes, which `Nfs6Ps2CarMeshController` wants on in both its modes (`shade` reads them in its
  shader).
  An object is one part, texture slot, lighting material and VU1 flag set (`__2`, `__3`.. for more on one texture).
- Car lights: the position markers chunk 0x34013 (`Nfs6Ps2PositionMarkers`, LoaderPositionMarkers 0x1a7e90; 32-byte
  records: name hash, the model's name hash, position, kind, direction index into 0x2e01f8) are the lights, exhausts,
  engine... CarRenderInfo::CreateCarLightFlares 0x120360 makes a flare of the markers of known hashes
  (`NFS6_PS2_CAR_FLARES`: head, brake, reverse, siren red / blue / white lights, `HEADLIGHT_LEFT` / `_RIGHT` flashing
  with the siren), at the marker minus the body mesh `<model>_A`'s translation (MCLAREN's -0.49 m in z). CarModel_Draw
  0x120ef8 gives each light a strength: headlights 0.75 at night (time of day 2..4, not traffic) + 1 switched on
  (car +0x834, inverted for traffic), brake 0.7 for traffic + braking, reverse in reverse gear, the siren (car +0x808:
  1 a pursuit, 16 steps of 2 frames; 2 the player's police car, 8 steps of a frame; the headlights in turn, 8 frames
  each) by the frame counter; broken lights (CarRenderInfo +0x374 bits) are not done. eRenderLightFlare 0x1164f0 / RenderSingleFlare
  0x116118: when the marker is in the view, per layer (the parameters 0x2d6080.., 15 floats: two layers for the
  headlights) strength x pow(cosine of the direction to the camera and the marker's, at least 0.01; the float bit power)
  picks the size (PS2 pixels) and colour between two, the size scaled by depth / CalculateH (256 / tan of half the
  horizontal fov; screen 512 x 448) clamped, a camera facing square moved the layer's offset towards the camera,
  texture GLOBALB `HEADLIGHTFLAREINNER` (GS ALPHA 0x48: added). UpdateLightStateTextures 0x120130 switches the
  `_ON` textures of each side's slot (CarRenderInfo +0x644 / +0x660 the left / right headlight, +0x67c / +0x698 the
  brake lights, names `%s_HEADLIGHT_LEFT`.. of 0x188790): both headlights with the headlights or at night (a global
  flag too), else with the siren the left one while table 0x2e01e8[(frame + the car's phase +0x370) & 15] is 1 (frames
  0..7) and the right one in the others; both brake lights while braking. The export: the slots are the materials
  `headlight_left`, `headlight_right`, `brakelight_left`, `brakelight_right` (`nfs6_ps2_car_texture_slots`), `car.json`
  `lights` (`headlight` / `brakelight` / `reverselight`: `off`, `on`, `damaged` textures), `flares` (`marker`: the index
  of its position marker, `light`, `type`, `position`, `direction`; X right, Y forward, Z up, `nfs6_ps2_car_flares`) and
  `flare_texture` (`textures/lights/HEADLIGHTFLAREINNER.png`, its GS settings in `textures`); `Nfs6Ps2CarMeshController`
  draws them (`setLights`: headlights, night, traffic, braking, reversing, siren; `nfs6Ps2LightSlotsOn`, the siren's
  headlight textures switched as their meshes are drawn), the GUI's "Car features" (headlights, braking, reverse gear)
  and "NFS6 PS2 lights" (night race, traffic car, the siren's modes). The position markers are the
  car's dummies (`Nfs6Ps2CarGeometry` a `DummySpatialEditable`, `nfs6_ps2_car_markers`: ids the markers' indices,
  labels their names, `NFS6_PS2_CAR_FLARES` / `NFS6_PS2_MARKER_NAMES` from the executable's strings; the body
  translation of the marker's owner `<model>_A` taken off), the flares following a drag (`moveDummy`).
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
  `Nfs6Ps2ModelExport` (`serializers/geometries.py`) is what the car and the model bundle exports share: the textures
  of the texture packs (`nfs6_ps2_pack_contents`) saved on first use with their GS settings, the objects of a mesh by
  material, lighting material and VU1 flags, the info JSON keys (`textures`, `meshes`, `lighting_materials`).
- Bundles of models (`Nfs6Ps2ModelBundle`): GLOBAL/INGAMEB (pack `eLabInGame`: the race props DEBUG_CUBE,
  DEBUG_CYLINDER, MARKER_*, SPIKEBELT_00, SMOKEBOMB, ROCKET, ROADBLOCK_BARREL, BUSHSHAKE_A / _B, TICKETBOOK; packs
  `CHARACTERSA` and `eLabCharactersBC`: the drivers DRIVER_<MALE01|FEMALE01|COP01..03><A|B|C>, the letter their level
  of detail), FRONTEND/FRONTB (PLATFORM, TRACK<nn>_MINI, CARCOVER), the dashboards `CARS/<car>/DASHGEOM.BIN` and
  GLOBAL/CHARACTERSA.BIN (both under `UNKNOWN/` here). Every mesh is at its own origin (the mesh headers' transforms
  too, but for a few), placed by the game where it draws it. `Nfs6Ps2ModelBundleSerializer`: every mesh of the mesh
  packs a prop "props/<name>/" (`prop_names`) as stored (Z up), objects `<mesh>__<material>[__<n>]`, its `model.json`
  (one `Nfs6Ps2ModelExport` writing each texture once in the bundle's "textures/", "../../textures/" in the MTL, and one
  `export_scenes` of a scene per prop: Blender started once; the info JSON's keys of the prop's objects; the info JSON of
  `Nfs6Ps2CarMeshController`: no wheels, lights or paints; an animated texture's `textures` entry has `animation`,
  `Nfs6Ps2ModelExport`: the frames of the bundle's and the linked packs' `TextureAnimPack`s, the controller shows
  them by the time: the neon barriers, bulbs, TRACK_HELICOPTER's rotor). Textures: the bundle's own texture packs, then
  `NFS6_PS2_MODEL_TEXTURE_PACKS` (GLOBALB, GLOBAL/DRIVTEX.BIN (the drivers), CARS/TEXTURES.BIN (the dashboards), the
  race location's `TRACKS/TEX<track>LOCATION.BIN` (BUSHSHAKE's BRANCH01 / ST_LEAVES6T: the packs of locations 1 and
  6, location 4's BRANCH01 only), an optional linked file: none read without a pick), each listed while the file it
  finds holds textures the bundle and the packs before it lack (GLOBALB also for lit meshes: its lighting materials;
  the location's while such textures are left) or a file or none is picked for it, found from the data folder
  (`_nfs6_ps2_data_dir`: the one with GLOBAL). A mesh pack chunk alone (`Nfs6Ps2SolidPackSerializer`, any bundle's)
  or one mesh chunk (`Nfs6Ps2MeshSerializer`): its meshes the same way, textures of the bundle holding it
  (`nfs6_ps2_pack_bundle`: the bundle of a `.../chunks/<i>/data[/sub_chunks/<k>/data]` id) and the same linked packs,
  judged for its meshes; a track bundle's pack finds its track's location pack. GUI: the bundle and a mesh pack in it
  open as archives of their chunks (`ChunkBundleBlockUiComponent`, skill `nfs-resource-formats`: the packs and meshes
  named before they are opened, `peek_label`), a mesh in `Nfs6Ps2MeshBlockUiComponent`
  (`frontend/.../editor/blackbox/nfs6-ps2-mesh.block-ui/`, the model editor) with the shading of
  `Nfs6Ps2CarMeshController` and the car viewer's controls (`nfs6Ps2ShadingControls`: lighting, reflections, race
  materials), a texture pack as an image archive (`TexturePackBlockUiComponent`, the NFSU packs' too: skill
  `nfs-resource-formats`). Mesh edits (`Nfs6Ps2MeshSpatialEditable`, a `VertexRecordSpatialEditable`): the vertex
  records of the VIF packets (`nfs6_ps2_mesh(data, offsets=True)`: `vertex_offsets` of each record's position floats,
  texture coordinate floats (`order` "vu" for the odd vertices of a packet) and normal bytes, `vif_field_offsets`;
  `triangles` in draw order); a vertex is a place of the mesh, a move writes its records and moves the sides of the
  bounding boxes of the mesh header and its draw groups by as much as the vertices' extent on them (the boxes are
  the extent + 0.01 in 99% of the meshes, not reproducible bit for bit); normals: the signed bytes (127 = 1.0) of the
  draw groups with `vu_flags` 0x4000, split by the records' normals; export space = the mesh's own coordinates, no
  parts. `Nfs6Ps2PolygonPropertiesComponent` (`nfs6-ps2-polygon-properties/`): the draw groups of the selected
  triangles (texture, lighting material by the names model.json gives their hashes: `texture_names`,
  `lighting_material_names`; VU1 flags), the UVs of one triangle in texels. The props keep their vertex colours (VU1 flags 0); the drivers are lit (0x4080) by the materials
  `Driver` / `Driver_Head` (no diffuse or specular: the ambient times the vertex colours), nearly black under the
  showroom's ambient of 32.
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
