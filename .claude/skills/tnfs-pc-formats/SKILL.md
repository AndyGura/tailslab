---
name: tnfs-pc-formats
description: "Use when working on The Need For Speed (TNFS, 1995-96) PC / 3DO files or their export: `SIMDATA/MISC/*.TRI` tracks (road spline, fences, chunked export, props, spatial edits), the FAM horizon (`spherical.png`), CFM car models (ORIP meshes, morphs, `car_colors.json`, OBJ import), PBS / PDN car specs (3DO `BigSpecsFam`), `SOUNDBNK/*.BNK` sound banks. Says what the game does with the data, what the export writes and which names / keys nfs-web reads. PlayStation and Saturn ports: tnfs-console-formats."
---

# The Need For Speed (PC, 3DO): tracks, cars, sound banks

> Keep this file in sync with the codebase: if something here is wrong, stale, or missing, fix it
> as part of your change. Describe only the current state, dry and reference-like — never
> change-log prose ("used to be X", "was migrated", "no longer exists"). If something's gone,
> remove its mention instead of noting its removal.

Related skills: `tnfs-console-formats` (PlayStation, Saturn), `eac-images-and-audio` (SHPI images, music),
`track-viewer-and-3d-export` (the track viewer, `nfs-three-lib`).

## TNFS track export (SIMDATA/MISC/*.TRI)

- `TriMapSerializer` writes the road spline as the curve `road_path` of `map.meta` / `map.glb` (gg-web-engine export),
  with one array per point property, in point order: slope, slant, barrier / verge distances, lanes, AI / traffic speeds
  (per chunk of 4 points), `item_mode` (raw byte value), `left_shoulder_surface_type` / `right_shoulder_surface_type`
  and `left_fence` / `right_fence` (the nibbles of `shoulder_surface_type` / `fence_flag`, left = high nibble),
  `side_normal` (`{x, y, z}` unit vectors to the right side of the road, raw / 32768, on the axes of `points`; a list of
  objects or lists can't pass through Blender ID properties, so `export_scenes` adds such curve properties to the
  `.meta` after the export, `_add_meta_curve_properties` in `scenes.py`). nfs-web
  reads these keys and mirrors the track itself (left / right arrays swapped): keep them stable and unmirrored.
- Sides of the track's faces, as the SE executable draws them: the terrain strips with a back face test (0x44b510 /
  0x44ad5c, tests 0x449f90 / 0x44a0d0: seen from above only, a tunnel's ceiling from below), so the export winds
  them counter-clockwise seen from there; fences (0x44a2b4) and bitmap props (0x44a4b0) without a test: they have
  back faces on vertices of their own (`_add_back_faces`). A tunnel's ceiling takes the place of a strip
  (`TerrainChunk.TUNNEL_CEILINGS`, the game's geometry records 0x4c49d4): the left tunnels' of the leftmost strip
  A10-A9, the right tunnel's of the rightmost one A4-A5.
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
  material from the text after the last `_`. The terrain materials (`TnfsTrackMapEntity`, nfs-web's map) cut out the
  texels of alpha 0 (alpha test 0.5): a fence's see-through texels would otherwise write depth, and the terrain behind
  it drawn after it would not show (the sky would).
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
  vertex's offset is fixed so it stays; several turn around their centre), `terrain_polygon` (`polygons_of`
  `terrain_vertex`, id `<chunk>/<quad>/<strip>`: the quad of strip 0..9 (from the left edge) between road rows `quad`
  and `quad` + 1, row 4 the next chunk's row 0, none after an open track's last chunk; its corners the vertices
  `TerrainChunk.build_models` draws there (`_terrain_polygon_handle`: a lane split row draws A10 A9 A7 A6 A0 A1 A1 A2..A5,
  the next chunk's row 0 after a chunk starting with a lane merge A10 A9 A8 A6 A0 A1 A1 A2..A5, a tunnel's ceiling in
  its strip's place, picked by the export's matrix row as it does), counter-clockwise from above from the corner the
  export's triangles fan from; `data_path` its chunk, `properties.texture_index` its strip's place in `texture_ids`),
  `road_point` (its terrain row and props move with it; orientation, slope = atan2(dy, horizontal distance) and side
  normal of the point and the previous one are recomputed, side normal kept half-length with its tilt).
- GUI editing of a TRI (the track viewer, skill `track-viewer-and-3d-export`; `TNFS_TRACK_ADAPTER` and `tnfs-track.ts`
  in `frontend/.../editor/eac/track-map.block-ui/`): the area is a road point; its sections (`TnfsTrackAreaComponent`)
  edit the road point (position, heading / slope / slant in degrees, verges, barriers, shoulder surfaces and collision
  fences left / right, lanes oncoming / ongoing, item mode, police spot, side normal), its terrain chunk (fence flags
  and texture, the strips' `texture_ids` across the road: left 9..5 from the edge to the road, right 0..4 from the road
  to the edge, as `TerrainChunk.build_models` maps them; each id and the fence's with a thumbnail of its image, a
  click opening the images of its kind to pick another: `TriMapSerializer.area_textures`, the PlayStation tracks'
  of their PSH files) and the chunk's AI speeds; "Props of chunk n" lists the
  props anchored to its road points. The selected terrain polygons' panel (`TnfsPolygonPropertiesComponent`,
  `tnfs-polygon-properties/`) sets the texture id of their strips (each once, one change), picked by its image (the
  'terrain' group of `area_textures`): the 4 quads of a strip along a chunk share it. The viewport draws the chunk's outline (A5 / A10 of its rows and the next chunk's
  first row), the road point's row and posts at its verges and barriers along the side normal (2 x the stored half
  vector), as `tnfs-track.ts` computes them from the data.
- Props are dummies `proxy_<n>` (`_prop_json`) with properties `is_prop`, `type`, `road_index`, `object_index` (index
  in the TRI `props` array, the game's road object index for `get_sign_status`) and `object_rotation` (raw 8-bit
  `rotation` byte; a knocked-down bitmap sign falls the other way when > 64), plus the model / texture keys of the
  prop type. nfs-web reads them: keep them stable.
- Layout notes shared with the PlayStation TRI (`TnfsPsxTriMap`, skill `tnfs-console-formats`): `objs_size` (after
  `objs_hdr`) is the props section's size with its 12 header bytes (`SizeOf('prop_descr', 'props', add=12)`, 0x428C);
  a model description's `resource_id_2` and `unk1` are stored as read (unused descriptions of CL1 and some of AL2 / AL3
  / CY3 differ from `resource_id` / 1.5), so every TRI writes back byte-exact. The console serializer replaces the FAM
  through `TriMapSerializer`'s hooks (`_terrain_texture_name`, `_prop_model`, `_prop_model_textures`,
  `_prop_model_images`, `_mtl_texture_path_func`).
- "Edit model" (`TriMap.spatial_models`, `TriMapSerializer.prop_models`): a model prop's ORIP in the track's FAM (item
  `resource_id` of its props, `_prop_model`), named by the ORIP's `name`; a description past the FAM's props (AL2's
  128..252) has none, the button disabled. An edit of it in the FAM's tab exports the FAM again, the props drawn anew.
- "Edit texture" (`TriMap.spatial_textures`, `TriMapSerializer.texture_names`: names in the export of the track's FAM,
  `TNFS_TRACK_FAM`): a prop's bitmaps (every frame of an animated one, `foreground/<n>/<alias>`) or its model's textures
  (`props/<n>/0/assets/<alias>`: the SHPI after the ORIP), a terrain vertex's strips (`background/<n>/<alias>`, strip i
  between matrix columns i and i + 1) and fence, a terrain polygon's strip. An ORIP / ORIX model's polygons: the images of `require_shpi`
  (`TnfsModelSpatialEditable.mesh_polygon_textures`).

## TNFS horizon (SIMDATA/*TRACKFM/*.FAM, bitmap `horz`)

- `ShpiArchiveSerializer.serialize_sky` writes `spherical.png` (2048x1024 equirectangular, eye level in the middle, heading 0 at the
  centre) with `library/utils/nfs1_panorama_to_spherical.py`, which places `horz` as Win95 SE draws it: ring type 0
  scrolls it (1280 texels per turn, 2 px rows at 640x480, row `pivot_y` on the horizon line), ring type 1 draws a ring
  of 180 degrees per bitmap (mirrored second half with the mirror flag), texel rows 1..H-2 over
  `ring_y_offset +- ring_height` px. Screen px become angles with the focal length of the 96 degrees chase cameras
  (320 / tan(48 deg)). Settings: `MISC/<track>INFO` for `_T01` FAMs, the executable's table (`SE_HORIZON_SETTINGS`)
  otherwise. nfs-web makes cube map faces of `spherical.png`.

## TNFS GLBs for nfs-web

- TNFS GLBs for nfs-web (chunked `*.TRI` terrain chunks and every ORIP model: cars, props) are exported without NORMAL / TANGENT
  (`Scene(export_normals=False)`, the exporter's `export_normals` / `export_tangents` options): nfs-web draws them unlit.
  Blender then splits vertices along texture coordinate seams only. An option that the loaded `exporter.py` does not
  accept yet is dropped (`_gg_export_options` in the Blender script, warning in the converter log) and the GLB keeps
  its normals.
- Every ORIP / ORIX model's materials are written as nfs-web draws them (`tnfs_material_look`, skill
  `track-viewer-and-3d-export` "Track and model exports"): unlit, nearest texels clamped on both axes, the textured
  materials cut out, a car's at alpha 1.0 (its shadow mesh `shad`: blended), a FAM prop's at 0.5; flat colours
  exact in sRGB. A material of a bitmap used without the colour key (`<bitmap>__opaque`, and plain names of bitmaps
  only drawn without it: 124 of 437 materials of TNFS SE's cars and three FAMs) is cut out like the others: the
  game draws such polygons' key-coloured texels opaque (not traced further), nfs-web cuts them.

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
  (COPMUST, low-poly: `hasWheels` false, no tyres / steering); its `CarMeshController` part (`brakeLightsOn` =
  `tailLightsOn`; `update(deltaMs)`: the tyre textures by `speed`, the slip flags as the skid bits and `groundSpeed`
  for the standing front tyres, then the siren; `wheelPositions` / `setWheelLift` the wheel labels' meshes) is what the
  GUI's "Car features" drive, the light bar modes are "TNFS light bar".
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
- GUI editing of ORIP models (CFM cars, FAM props; `OripGeometryBlockUiComponent` in the model editor, skill
  `track-viewer-and-3d-export`): `OripGeometry` is a `MeshSpatialEditable` (`TnfsModelSpatialEditable`, shared with
  the console ORIX models, skill `tnfs-console-formats`; export space [x, z, y] as the OBJ; vertex
  handles are the shape vertices, not the morph delta vectors; polygon handles in the drawn order, reversed from the
  second corner with `flip_normal` and not `two_sided`, lines left out); a vertex move is stored in the model's fixed
  point (1/128 m cars, 1/16 m props), polygons sharing the vertex move with it. `OripPolygonPropertiesComponent`
  (`orip-polygon-properties/`, on the model editor's `PolygonPropertiesBase`) edits the selected polygons in one change: material, `polygon_type` bits 0x80 / 0x08,
  the `mapping` flags, texture coordinates in texels on the material's bitmap (`assets/<name>.png` of the export;
  switching "Texture coordinates" on appends `vertex_uvs` and `vmap` entries mapped to the bitmap's corners and points
  `offset_2d` at them), the material's bitmap name and colour. The bitmap names come from the export's MTL.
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
- PSX TNFS banks (`.VH` / `.VB`, same sample ids): skill `tnfs-console-formats`.
