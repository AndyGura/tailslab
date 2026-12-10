# 3D editors: one way of working

Goal: every GUI component with a 3D editor (props, cars, tracks) works the same way, so a user who learned one of them
can immediately work in any other.

Open a sample of a game: `./test.sh <game> <prop|car|track|world>` (e.g. `./test.sh nfsu car`). It runs the GUI in dev mode
(`run.py --dev`, starting the Angular dev server if it isn't running), so frontend edits show without a build.
`./test.sh` lists the samples, `./test.sh stop` stops the dev server. `todo.md`, `known-issues.md` (what the items left
undone or unverified) and `test.sh` are temporary files of this task. Some samples open on a container and the model is an item inside it: TNFS `.FAM` / `.CFM`, NFS3 / NFS4 / NFS HP2
`car.viv`, compressed NFS5 `.crp` and NFSU `.lzc`. The Black Box prop samples are files of a map (the NFS HP2 PS2 track
bundle `TRACKB11.LZC`, the NFSU / NFSU2 / NFSMW stream files `STREAML*.BUN`): they open on their first mesh pack and its
first prop (the PS2 one in the chunk list under the track viewer), not on the global bundles' `DEBUG_*` meshes.

Shared pieces the components build on (`frontend/src/app/components/editor/`):
`common/model-editor` (`Editor3dShellComponent`: the layout of every 3D editor; `ModelEditorComponent`: a model in it,
outliner, edit modes; `ModelPreviewExport`: the model's export, again after an edit; `polygon-properties/`: the base and
layout of a format's polygon properties; `_editor-3d.scss`, `car-preview-controls.ts`, `view-mode-toolbar`),
`common/spatial-edit`
(`spatial-edit.controller.ts`: handles and polygons, picking, gizmo; `SpatialEditToolbarComponent`,
`SpatialSelectionPanelComponent`; `selection-orbit.ts`; `mesh-vertex-lookup.ts`), `common/minimap`,
`common/compact-fields` (`CompactFieldsComponent`: a block's fields as compact dark rows in a sidebar); backend `MeshSpatialEditable` (`library/spatial_edit.py`; handle parts
for models whose parts share vertex positions). A model component moves to the full layout with: host class
`full-screen-editor`, `<app-model-editor [fill]="true">` given the
block's inputs (its fields go to the "Data" tab, no `app-compound-block-ui` under it), its model from
`ModelPreviewExport`, the block a `MeshSpatialEditable` for the edit modes, its polygon properties as
`[editorSelection]` content (a `PolygonPropertiesBase` laid out by `PolygonPropertiesPanelComponent`).

How to work on an item:
- Work on the format asked for only. A component serves several formats (`OripGeometryBlockUiComponent`: TNFS PC props
  and cars, PSX, Skyline, Saturn): formats that are not ticked here are not checked, they may break while their turn
  hasn't come. After the asked work is done, check the ticked formats of every component the change touched (e.g.
  working on TNFS PC cars with TNFS PSX cars ticked: open `./test.sh tnfs_psx car` and see it still works).
- Don't repeat yourself: what every 3D editor needs (the editor layout, panels, selection, vertex / polygon editing,
  the gizmo, camera) is one shared piece used by all of them, written once and extended when a format needs more;
  a component holds only what is specific to its format (which data a polygon's properties come from, how a move is
  written to the data).
- Cars: the lights as the game draws them (head, tail / brake, reverse lights, sirens: checked in the executable) with
  controls for the car's state, and the points they are drawn at (the dummies) moved in the "Dummies" edit mode
  (`DummySpatialEditable`), the lights following the drag (the controller's `moveDummy`, the component's
  `handlesPreview`) — as NFS3, NFS4, NFS5, NFS HP2 PC and PS2 do.
- nfs-web runs only TNFS live: change the other games' export names and keys when the work needs it, never leave
  something undone to keep them.

## Props

- [ ] `OripGeometryBlockUiComponent` (`eac/orip-geometry.block-ui`)
  - [x] TNFS PC: ORIP props of `SIMDATA/ETRACKFM/*.FAM` — `./test.sh tnfs prop`
  - [x] TNFS PlayStation: ORIX props of `Z<track>_POR.FAM` — `./test.sh tnfs_psx prop`
  - [x] Over Drivin' Skyline Memorial: ORIX props of `Z<track>_POR.FAM` — `./test.sh skyline prop`
- [ ] `GeoGeometryBlockUiComponent` (`eac/geo-geometry.block-ui`)
  - [x] NFS2: track objects among the car models (`LOG.GEO`, `BOX.GEO`, `CRAT.GEO`...) — `./test.sh nfs2 prop`
- [ ] `FceGeometryBlockUiComponent` (`eac/fce-geometry.block-ui`)
  - [x] NFS3: FCE3 `GameData/Render/PC/CONE.FCE` — `./test.sh nfs3 prop`
  - [x] NFS4: FCE4 `Data/GameArt/*.fce` (cone, hay bale, saw horse, median, flare) — `./test.sh nfs4 prop`
- [ ] `CrpGeometryBlockUiComponent` (`eac/crp-geometry.block-ui`)
  - [x] NFS5: showroom model `FEData/Models/dealer2a.crp` — `./test.sh nfs5 prop`
- [ ] `EaglModelBlockUiComponent` (`eac/eagl-model.block-ui`)
  - [x] NFS HP2 PC: actor models `actors/*/Model1/model.o` — `./test.sh nfs6 prop`
- [ ] `Nfs6Ps2MeshBlockUiComponent` (`blackbox/nfs6-ps2-mesh.block-ui`)
  - [x] NFS HP2 PS2: the meshes of `ZZDATA/GLOBAL/INGAMEB.BUN` (race props, drivers; the bundle and its mesh packs open
    as lists of their chunks, named before they are opened, a mesh in the model editor with the game's shading and the
    texture packs it needs as linked files) and of the track bundles' `eLabScenery*` packs — `./test.sh nfs6_ps2 prop`
    (`TRACKB11.LZC`: FIRETRUCK_00, TRACK_HELICOPTER, signs...). Edit modes on `VertexRecordSpatialEditable`
    (shared with the EAGL models): `BytesAt` changes of the VIF data, the bounding boxes moved with the vertices
- [ ] `NfsuBinGeometryBlockUiComponent` (`blackbox/nfsu-bin-geometry.block-ui`)
  - [x] NFSU: `Global/INGAMEB.BUN` and the stream files `Tracks/STREAML1R*.BUN` — `./test.sh nfsu prop`
    (`STREAML1RA.BUN`, the city; its first prop is a start / finish line). The props of `STREAML1RB.BUN` show
    untextured: their textures are in the race streams `STREAML1RB_<race>.BUN`, which no linked file offers. Not this
    component: the bundles and their geometry packs open as lists (`ChunkBundleBlockUiComponent`, stream sections named
    Z17...), a mesh in `NfsuSolidBlockUiComponent` with the game's effects (`NfsuMeshController`), edit modes on
    `VertexRecordSpatialEditable`. Fields filled from Speed1.exe (nfs-web `decomp/nfsu`)
  - [x] NFSU2: geometry packs of the stream files `TRACKS/STREAML4R*.BUN` and `GLOBAL/InGameCommon.bun` —
    `./test.sh nfsu2 prop` (`STREAML4RH.BUN`: a traffic cone; `STREAML4RB.BUN`: the airport's runway lights, blinking,
    and alpha-tested trees). Fields filled from speed2.exe (nfs-web `decomp/nfsu2`), its compiled effects ported into
    `NfsuMeshController` (`model.json` `game`), the packs named by the section whose scenery they serve. Not decoded:
    the stream files' lights, flares, sound triggers, topology, smackables and effects (listed as undecoded chunks)
  - [x] NFSMW: geometry packs of the stream file `TRACKS/STREAML2RA.BUN` (the location's prop libraries: walls, objects,
    trees, signs, lights, buildings) and `GLOBAL/InGameA.bun` — `./test.sh nfsmw prop` (a normal-mapped concrete
    barrier; `Organics`: bushes, `College_Trees`: alpha-tested trees, `Objects_PART0`: a toll booth with glossy
    windows). Fields filled from speed.exe (nfs-web `decomp/nfsmw`), its effects ported into `NfsuMeshController` (lit
    by the sunny time of day and the viewer sky's sun direction, normal and specular maps, culling), edit modes over all
    its vertex buffers (`_NfsuSolidLayout.record_paths`). Not decoded: the
    stream file's smackables, camera ground, collision, emitters and sound triggers

## Cars

- [ ] `OripGeometryBlockUiComponent` (`eac/orip-geometry.block-ui`)
  - [x] TNFS PC: ORIP of a `SIMDATA/CARFAMS/*.CFM` — `./test.sh tnfs car`
  - [x] TNFS PlayStation: ORIX of a `.VSM` / `.WSM` — `./test.sh tnfs_psx car` (`ZP911.VSM`, open `p911.por`). The
    traffic cars (`ZBMW.VSM`, `ZJEEP.VSM`...) show no car controls, as in the game: no wheel labels, no brake light
    colour; the cop `ZCOPMUST.VSM` has the siren only
  - [x] Over Drivin' Skyline Memorial: ORIX of a `.VSM` — `./test.sh skyline car`
  - [x] Over Drivin' GT-R (Saturn): `MODELS/<car>/high.orix` — `./test.sh saturn car`. The car controls (brake lights,
    wheel speed, steering) by `TnfsCarMeshController`, as nfs-web: the component takes every `TnfsSaturnOrixGeometry`
    for a car model
- [ ] `GeoGeometryBlockUiComponent` (`eac/geo-geometry.block-ui`)
  - [x] NFS2: `GAMEDATA/CARMODEL/PC/*.GEO` — `./test.sh nfs2 car`. The parts of the levels of detail may share vertex
    positions: give the handles their part (`mesh_vertex_part` / `mesh_polygon_part`, `meshPartFunction`) as FCE3
- [ ] `FceGeometryBlockUiComponent` (`eac/fce-geometry.block-ui`)
  - [x] NFS3: FCE3 of a `car.viv` — `./test.sh nfs3 car`. The `car.fce` of `CarModel/Knoc`, `Traffic/0000` and
    `Traffic/0015` parse (Latin-1 names, byte-exact). Texel alpha 0 transparent (medium wheels, tiny level, underside).
    Lights as nfs3.exe ("NFS3 lights": headlights off / low / high, braking, siren of `Lcop` / `Vcop` / `Peln`, fog
    density for the beams); the pop-up headlights (`Diab`, `Corv`, `f355`) show with the headlights on. Dummies
    (the lights' places) move in the "Dummies" edit mode, the lights follow the drag
  - [x] NFS4: FCE4 of a `car.viv` — `./test.sh nfs4 car`. LOD filter fixed (the controller's groups made it "Other"
    only; a filter of one group is hidden). Lights as nfs4.exe ("NFS4 lights": headlights, braking, reverse gear,
    siren of `PBmw`..., fog density; parking lights, colour letters, size digits, broken lights after hits), :OL with
    the headlights or the siren. Glass drawn again (the editor's alpha test 0.5 cut out the windows' alpha 0x3f).
    Lighting: the export writes the `normals` of every part
    (OBJ `vn`, GLB `_GAME_NORMAL`), the GUI lights by them, nfs-web by Blender's GLB `NORMAL`: `FceCarMeshController`
    copies `_game_normal` into `normal` for FCE3 only; for FCE4 `Fce4CarParts` would have to blend that copy on hits
    too (it blends `_game_normal`, the chrome's). Check the vertex moves with damaged positions (the dent moves along)
    and the window flags in the polygon properties
- [ ] `CrpGeometryBlockUiComponent` (`eac/crp-geometry.block-ui`)
  - [x] NFS5: `GameData/CarModel/*.crp` — `./test.sh nfs5 car`. The handles cover every animation frame (the frames
    after the first have no normals of their own: the export gives them the first frame's) and no damaged copy (a moved
    vertex keeps its damage offset); check moves of the pivoted articles (wheels, doors) in the car's controls.
    Wheels / wheel wells no longer show through the body (the draw order's polygon offset has no slope factor now: it
    pulled edge-on tyre treads and door edges through the fender, the thin dark lines). Controls in two tabs: Showroom
    (front end flag: the animated convertible top `Cabrio*` of slot 37, doors / hood / trunk / spoiler, front end
    images) and Race (driver, view, level of detail from the race's nearest one by the car detail, replay, driving,
    lights, damage; the most detailed level is the showroom's only, 0x439f90), above "Scene", which lists the
    drawn articles only (any 3D model: what its controls leave drawn; "Linked files" folded at first); Repair resets the
    zone sliders; the right door opens outwards (the showroom's angle is negative for it); the top slider and the speed wing stop at the last frame. Glares
    as Porsche.exe's sprites (0x43cdd0: facing the camera, `common.fsh` CARG + SPIK / GLNT, depth bias). Texture pages
    composed again for the body style, driver, convertible top and parts (`pageLayers`: 356b Coupe had the Cabrio's
    soft top), every page alpha tested at 10 as the game. "NFS5 part variants" name the articles / images of each slot
    value (texture slots too); showroom and night images; play buttons on the animation frames. Dummies: the light
    glares move in the "Dummies" edit mode (a mirrored glare's copy follows), the sprites follow the drag
- [ ] `EaglModelBlockUiComponent` (`eac/eagl-model.block-ui`)
  - [x] NFS HP2 PC: `car.o` of a `car.viv` — `./test.sh nfs6 car`. The editor's handles and polygons match the export
    (car axes, reversed corners); check the levels of detail sharing places (a handle's part is its mesh), the
    glass's vertex colours and alpha (not edited) and that the game shading follows edited normals. Lights as
    NFSHP2.exe ("NFS6 lights": the vehicle.ini glows of `Cars/common.fsh` at the skeleton's `LIGHT_*` bones: braking,
    reverse gear, siren; the game never draws headlight glows, only `f50`, `vanq`, `vx220` define them). The brake /
    reverse glows are fixed to the car as in the exe (the car's orientation turned 90 degrees, faded by the view
    angle; only the cop glows turn to the camera). Dummies: the bones of the car.viv's `skeleton.o` (another item of
    the archive: the edit kind's handles are that resource's, `spatial_edit_resource`), a bone taking the bones under
    it along (`copjoint` the cop lights); the glows follow the drag
- [ ] `Nfs6Ps2CarBlockUiComponent` (`blackbox/nfs6-ps2-car.block-ui`)
  - [x] NFS HP2 PS2: `ZZDATA/CARS/<car>/GEOMETRY.BIN` — `./test.sh nfs6_ps2 car`. Lights as SLUS_203.62 ("NFS6 PS2
    lights": the `HEADLIGHTFLAREINNER` flares at the position markers, chunk 0x34013, and the `_ON` textures:
    headlights, night race, traffic car's tail lights, braking, reverse gear, siren of the police cars; the siren
    flashes the left and right headlight textures in turn: the export's light materials are per side now,
    `headlight_left`...). Dummies: the position markers (lights, exhausts, mirrors, license plates...) in the
    "Dummies" edit mode, the flares follow the drag
- [ ] `NfsuBinGeometryBlockUiComponent` (`blackbox/nfsu-bin-geometry.block-ui`)
  - [x] NFSU: `Cars/<car>/GEOMETRY.BIN` — `./test.sh nfsu car`. Parts one per slot as the tuning shop picks them
    ("NFSU car parts": selects by upgrade level, the stock car first; a wide body hides body, bumpers and skirt; from
    GLOBALB's part database, Speed1.exe), the paint and up to 4 vinyl layers with their colours on the car skin
    (composited by the backend from VINYLS.BIN, `serialize_preview_asset` "skin"; matched to the texel with a
    reference port of the game's composite), the car effect with the light materials, wheels at the car type's
    places, the exhaust at its markers, brake lights and flares; the markers are the dummies, shown with their part.
    Vinyl import keeps the palette (masks were flattened to 2 colours). Edit modes over the meshes drawn (the editor
    loads the handles of their pack chunks: a car's every mesh is 50 000 vertices), polygon properties; wheel speed
    and steering; shown at night (the toolbar's day / night toggle, a ground-projected city panorama). Not done: the
    shared rims, brakes, exhausts and plates (Cars/WHEELS...), decals, window tints, the paints of rims / spoiler /
    brakes, the FrontB presets
  - [x] NFSU2: `CARS/<car>/GEOMETRY.BIN` — `./test.sh nfsu2 car`. The part database version 6 of GLOBALB parsed (byte
    exact), the car assembled as speed2.exe does (nfs-web `decomp/nfsu2/port-work/cars-*.md`): "NFSU2 car parts" per
    car slot from its two groups (bumpers, skirt, wide body kits setting their doors / sills / decals, hoods setting
    the hood under, roof scoops, spoilers, mirrors, lights, exhausts, rims by brand of the car's sizes, brakes, engine),
    the shared ones of `CARS/<group>/` and `CARS/WHEELS/` exported when picked and added to the model (`addModelFile`),
    placed at the BASE markers / exhaust and plate markers / wheels (outer edge, brake depth); the skin with the mask's
    green and 7 swatch paints (spoiler, roof, mirror, exhaust, brake, engine), 4 vinyls with colours, window tint,
    headlight bulb; light textures of the light parts, flares (no `_ON` textures: braking changes the flares), the car
    effect's doubled specular; "Hood open" shows the engine (no PARTS_ANIMATIONS). Every car mesh name in full (also
    NFSMW's). Traffic cars: their body and tyre, their own skin. Edit modes as NFSU's (the placed spoiler and brakes
    in their own files, which open as mesh libraries). Not done: carbon fibre kits, decals, rim / spinner paints,
    neon, NOS, hydraulics, trunk audio, the doors / hood / trunk animations
  - [x] NFSMW: `CARS/<car>/GEOMETRY.BIN` — `./test.sh nfsmw car`. NFSU2's car code with NFSMW's tables (nfs-web
    `decomp/nfsmw/port-work/cars-*.md`): the part database (5 levels of detail), car types, slot groups and light
    materials of GLOBALB parsed (byte exact); "NFSMW car parts" (body kits with their damage zones and decal places,
    spoilers at SPOILER / SPOILER2, roof scoops, hoods, every rim); the wheels of `GLOBAL/attributes.bin` (`ecar`:
    positions, radius, width, per-kit track and width scale, camber; rest height estimated from the arches); the skin with
    one vinyl, paints, window tint; light textures, flares with reverse lights and cop sirens; the car effect (3 lights,
    vertex occlusion). Cops and traffic: their own parts and skin. Edit modes as NFSU2's. Spoilers / roof scoops only on
    cars with their markers (not the BMW), window tint on the windshields. Car effects of NFSU, NFSU2 and NFSMW
    (`decomp/<game>/port-work/cars-nos-damage.md`): "Nitrous" (particles: NFSU flames + blow-off smoke, NFSU2 flames
    moving / the NOS purge part's smoke standing, NFSMW `fxcar_nos` fire + glow), "Damage" (cracked windows by zone and
    glass bursts, NFSU mirrors / plate gone, NFSMW scratch meshes, cops' DAMAGE1 parts); GLOBALB's emitter library
    parsed. NFSMW headlights always lit in the game (no toggle). Loading view: the spinner alone until the model shows.
    Not done: carbon hoods, rim paints, decals, NFSMW's nitrous light trails, cop hood / trunk swinging open

## Tracks

- [ ] `TrackMapBlockUiComponent` (`eac/track-map.block-ui`; per-game differences in `track-map-adapters.ts`)
  - [x] TNFS PC: `SIMDATA/MISC/*.TRI` — `./test.sh tnfs track`. The track viewer in the 3D editors' layout
    (`Editor3dShellComponent`, every track game): the TRI's fields in the "Data" tab, the sidebar's "Map" (dark
    minimap keeping the track's shape: click / drag picks a road point and flies there, the camera's look direction;
    road point number, previous / next road point and chunk), "Scene" (LOD, race objects), "Selection", the area's
    sections, "Track" (track-wide fields, prop descriptions). The area is the selected road point: a click on the
    terrain in the view mode, the minimap, [ / ] (Shift: a chunk), or a selected handle (road point, terrain vertex,
    prop) picks it; the viewport draws its chunk's outline, its terrain row and posts at its verges (yellow) and
    barriers (red); `TnfsTrackAreaComponent`: road point, terrain chunk, AI speeds as compact rows; "Props of chunk n"
    selects a prop in the Props mode and frames it. The free camera: in the view mode a left drag looks around and WASD
    flies while the pointer is over the viewport (no pointer lock: WebKit grants it in a click only); the right button
    held looks around with WASD flying in every mode. The selected handle's data (a prop with its description, a terrain vertex)
    and the model editor's "Fields" in `CompactFieldsComponent`
  - [x] TNFS PlayStation: `Z<track>.TRI` — `./test.sh tnfs_psx track`. The PC TRI's editor (layout, area, edit modes
    Props / Terrain / Road, "Edit texture") on `TnfsPsxTriMap` (the PC layout + CRC footer, recomputed on save; every
    TRI of every game written back byte-exact). The textures are the console's files, as SLUS_002.04 finds them
    (`gfx_track_load_textures` 0x80044e5c): the PSH of the time of day (`Z<track>A.PSH`, B / C / the German `ZG*`
    picked in "Linked files"), the rally one first when picked (`Z<track>R.PSH`), `ga00` / `ga01` the fences after the
    last texture; model props of `Z<track>_POR.FAM` with `Z<track>_PSH.FAM`; the sky of the PSH and its `.INF`. The
    serializer writes them next to the chunks (`bundledTextures`); "Edit texture" opens the PSH (or the `_PSH.FAM`
    item) at the image, a change there redraws the track. CY2's texture id 14 is in no PSH (placeholder)
  - [x] Over Drivin' Skyline Memorial: `Z<track>.TRI` — `./test.sh skyline track`. As the PlayStation one (the same
    TRI, PSH and FAM layouts, SLPS_010.24 the same loaders)
  - [x] NFS2: `GAMEDATA/TRACKS/PC/*.TRK` — `./test.sh nfs2 track`. The TNFS editor's layout and area: chunked export per
    block (`serialize_chunks`, fingerprints, `track_route.json` of the COL's slices), edit modes Props (TRK props moved
    and turned, a special prop's track object along), Terrain (own vertices, the previous block's copy along), Road
    (the COL's slices, vectors recomputed), Track props (the COL's props, moved and turned), Sounds (sound_sources,
    type 17) and Points (type 10); the area is a slice: `Nfs2TrackAreaComponent` (the COL slice: borders, walls,
    lanes, open lanes...; the AI speed and racers' lane of the AI files picked in "Linked files"; the block); overlays
    lanes left / right and the AI racers' lane (naming its file and races); saving writes the COL and AI files too.
    The sky of `TR<nn>.HRZ` as the software renderer draws it. `Nfs2TrackMapEntity` in nfs-three-lib
  - [x] NFS2 SE: `GAMEDATA/TRACKS/SE/*.TRK` — `./test.sh nfs2se track`. As NFS2 (the same `TrkMap`, COL and AI files):
    the 8 tracks (TR04 only here) open in the NFS2 editor with its modes, area, overlays, sky, COL tab and "Edit
    texture" unchanged; their COL, the 3D build's QFS and `3TR<nn>.HRZ` sky, `SPEEDS/` and `DTEXTURE.FSH` are found as
    NFS2's, every TRK / COL writes back byte-exact. Differences: "Textures" also offers the software renderer's
    `TRACKS/PC/<track>0.QFS` (same images by index, its own sky); image names with `_` (`B_GU`, `FUT_0`) drew
    untextured: the viewer takes a mesh's texture after its last `__` (`meshTextureName`; NFS3 TRK004 / TRK006 too)
  - [x] NFS3: `GameData/Tracks/TRK<nnn>/TR<nn>.FRD` — `./test.sh nfs3 track`. Chunked export (a block per chunk,
    `FrdMapSerializer.serialize_chunks`, `track_route.json` / `collision.json` / `track_ai.json` /
    `texture_animations.json` / `glw0.png` as the whole-track files, light sources as chunk dummies). Edit modes Props
    (extra objects: move, a static one turned around the vertical axis with its `facing`, with its block's
    references), Terrain (block objects and the terrain of the LOD shown, the copies of a vertex in the next blocks
    along), Road (the COL slices, their vectors recomputed), AI line (SPEEDSF.BIN: the nearest lane stored), COL props
    (the global objects' sound paths), Lights and Sounds (icons in every mode); saving writes the FRD, COL and
    SPEEDSF.BIN. The area is a slice: `Nfs3TrackAreaComponent` (COL slice: borders, walls, lanes, widths, open lanes,
    vectors; AI lane and speed of SPEEDSF.BIN; the block's light sources (nfs3.exe's 16 types) and sound sources (the
    sounds of `TR3D<nn>.BNK`, played); the FRD slice record, the block), the block drawn between the borders, overlays
    "AI lanes" and "AI line" (nfs3.exe's lane offsets). `Nfs3TrackMapEntity` in nfs-three-lib draws the light glows
    and the animated textures as nfs3.exe
  - [x] NFS4: `Data/Tracks/<track>/Tr.frd` — `./test.sh nfs4 track`. The TNFS editor's layout on a chunked export
    (`Nfs4FrdMapSerializer.serialize_chunks`: a chunk per block, written again only where a block changed) drawn by
    `Nfs4TrackMapEntity` (nfs-three-lib: vertex shading, alpha test, billboards facing the camera, the light sources'
    glows). Edit modes: Props (extra objects: knockable signs, billboards, physics props, animated and static objects;
    move, turn), Terrain (block vertices, the same corner of the neighbouring blocks along; the road records and block
    bounds made again), Road (vroad slices, the frame vectors follow), Lights and Sounds (icons, also in the other
    modes; their sections: a light's glow of `[track glows]` with its settings, a sound source's sound of the track
    sound bank with a play button, its mode), AI line and AI line (reversed) (the offsets of `spdFA.bin` / `spdRA.bin`,
    saved with the track). The area is a slice: `Nfs4TrackAreaComponent` (centre, frame vectors, walls, lane widths
    and counts, links, side types left / right, the open lanes, the ceiling height of `heights.sim`, its block's
    position, bounds, slices, neighbours, counts), "Props of block n". Overlays: AI lines, lanes, road borders
  - [x] NFS HP2 PC: a level `tracks/<location>/level<nn>/aipaths.dat` — `./test.sh nfs6 track`. Every compartment of
    the location as a chunk (`Nfs6AiPathsSerializer.serialize_chunks`), the level's props (level.dat's game objects
    with their levelG.o models, placed as NFSHP2.exe does: the first model holding the model record's name, turned by
    the transpose of the quaternion's matrix; `resources/eac/maps/nfs6_level.py`) as chunk dummies drawn by
    `EacTrackMapEntity`. Edit modes Route (the race route, saved as another level), Props (moved over the ground: on
    the floor under them + their physics height, turned about the vertical; level.dat opens in its tab) and Terrain
    (the compartments' vertices, `EaglModel`'s; compNN.o opens in its tab, its floor mesh.sim stays). "Edit model": a
    prop's levelG.o, a vertex's compartment; "Edit texture": level.fsh images, track.fsh images of the polygons at a
    vertex. Not done: the compartments' light glows (`lightglow.dat` not read), the floor following moved vertices,
    the props in the conversion export
  - [x] NFS HP2 PS2: `ZZDATA/TRACKS/TRACKB<nn>.BUN` / `.LZC` — `./test.sh nfs6_ps2 track`. Drawn as SLUS_203.62 draws
    the sceneries, by the Black Box worlds' entity (`BlackBoxWorldMapEntity`, `NFS6_PS2_WORLD_RULES`) on the viewer's
    export in the worlds' format (`serializers/misc/nfs6_ps2_world.py`: a section file per scenery, a mesh file per
    mesh when first drawn): each object at the slot of its size on the screen (`min_pixel_sizes`, DrawAScenery
    0x14fe18; "Level of detail" forces one), the facades (boats, flowering trees) turned towards the camera, the
    race objects of the race direction picked; the sections loaded by the decoded visible zones (chunk 0x34106,
    `Nfs6Ps2VisibleZones`: the camera's zone's list and 90..99, outside every zone the sections below 100; "Every
    section" in Scene loads all); each texture with its GS settings (opaque / blended / added, alpha test 0x30,
    clamping, the textures drawn late after the others, animations) and the vertex colours x 2 as the GS. Checked in
    the GUI on TRACKB11 (screenshots before and after); not in the game. The conversion's export for nfs-web is as
    it was (slot 0, race object scenes)
  - [x] NFSU: `Tracks/TRACKB<nnnn>.lzc` — `./test.sh nfsu track`: the world editor (below, "## Worlds")
- [ ] `CrpGeometryBlockUiComponent` (`eac/crp-geometry.block-ui`, renders the track in `TrackMapBlockUiComponent`)
  - [x] NFS5: `GameData/Track/*.crp` — `./test.sh nfs5 track`. The TNFS editor's layout on a chunked export
    (`CrpGeometrySerializer.serialize_chunks`: a chunk per road piece of the race route, `nfs5_track_chunks` of the
    articles' spheres, written again only where a chunk's articles or sound sources changed) drawn by
    `Nfs5TrackMapEntity` (nfs-three-lib: the loaded chunks' `lights()` / `sounds()` / `soundsInReach` for nfs-web's
    controller). Edit modes: Props (the tagged articles: an instance by its `rt`, a static one by its vertices, effects
    and box; move, turn), Terrain (the vertices of the level shown, the same corner of the neighbouring articles along,
    the boxes and spheres grown), Road (the `DmiS` slices, the forward and right vectors made again as the game's),
    Lights (type 2 effect parts, named by their `flare.dat` flare) and Sounds (`AUDIO_ELEMENT`s of `<track>_audio.scn`,
    the new `Nfs5TrackScene` text block) as icons in every mode and as dummies of the chunks, AI line and AI line
    (reversed) (`racer/work/<track>0.lsp` / `1.lsp`), saved with the track. The area is a route point (each knows its
    slice and chunk): `Nfs5TrackAreaComponent` (lanes, widths, road edges, the AI lanes of `lane_bits`, vectors, its
    section and chunk, the racing lines' points and offsets), a sound source's section (`Nfs5TrackSoundComponent`),
    "Props of chunk n", area shapes (the chunk's road between its edges, the slice, lane edges and road edges).
    Overlays: AI lines, lanes, road edges. The lane strip of the area panels is one widget (NFS2, NFS4, NFS5)

## Worlds

- [ ] `TrackMapBlockUiComponent` with a world adapter (an open world: the chunks are the game's streamed sections, the
  area is a section)
  - [x] NFSMW: `TRACKS/L2RA.BUN` with `STREAML2RA.BUN` — `./test.sh nfsmw world`. The track editor's layout on
    `NFSMW_WORLD_ADAPTER`: the chunks are the 606 sections holding sceneries, loaded as the game loads them (a
    gg-web-engine map graph, `blackBoxSectionGraph`: the drivable section whose boundary holds the camera, its visible
    list of chunk 0x80034150 and the Z sections); the stream file used as one: a section's objects written when the
    map loads it, a mesh when an object first draws it, textures by name hash once (`NfsmwWorldSerializer`). Drawn by
    `BlackBoxWorldMapEntity` (nfs-three-lib, for nfs-web too): every object instanced, its level of detail by the game's
    rule (Scene: "As the game" or a slot), shaded as the props (`NfsuMeshController`: NFSMW's sun, normal and specular
    maps, blending, scrolling and animated textures). Edit modes Sections (move / turn a whole section: its objects,
    cull trees, table centre and boundary) and Objects (move / turn a scenery instance, picked by clicking it too; a
    mesh in world coordinates gets a matrix), previews while dragging, saved to both files. The area is a section
    (`BlackBoxWorldAreaComponent`: kind, objects, node, visible list, its streaming record), "Objects of section n",
    an object's section (`BlackBoxWorldObjectComponent`: definition, meshes of its slots, flags, its instance fields).
    Overlays: the road network, the section boundaries
  - [x] NFSU2: `TRACKS/L4R<x>.BUN` with `STREAML4R<x>.BUN` — `./test.sh nfsu2 world`. NFSMW's world editor made the
    Black Box worlds' (`BlackBoxWorldSerializer`, `BlackBoxWorldSpatialEditable`, `BlackBoxWorldMapEntity` with the
    game's rules: `WorldGame`, `BlackBoxWorldRules`): NFSU2's visible sections decoded (`Nfsu2VisibleSections`), its
    levels of detail as speed2.exe's (`nfsu2ObjectSlot`: slots full / lower detail, reflections), NFSU2's world
    effects, the roads of `ROUTESL4R<x>/RoutesAll.bin` on the terrain's ground, at night under the procedural night
    sky. The camera of both worlds starts on a street at the city's centre (`blackBoxHomeView`)
  - [x] NFSU: a race's `TRACKS/TRACKB<nnnn>.lzc` with `STREAML1R<x>.BUN` — `./test.sh nfsu world` (Olympic City:
    every circuit and sprint race lists all 401 sections of `STREAML1RA.BUN`; drag / drift races and the test track open
    too). The worlds' editor with NFSU's rules (`NFSU_WORLD`, `NFSU_WORLD_RULES`): the visible sections decoded
    (`NfsuVisibleSections`: boundaries, visible lists, the race's drivable and loaded sections), X99's sceneries of 85
    numbers a chunk each, the race's Z section (barriers, start markers) always drawn, levels of detail by
    `min_pixel_sizes` (Speed1.exe 0x445ec0), int16 boxes kept rounded outward by the edits, the race's roads and route
    as overlays, at night. Saved to the stream file and the race bundle (JDLZ written back)

## Track editors

- [ ] A world's race route edited in its world editor (an edit kind with `route`: points moved, added by a double-click
  snapped to the roads, deleted, the route a loop or not, reversed, its start set; the "Route" panel) and saved as a
  race of the game ("Save as race…")
  - [x] NFSU: a city race's `TRACKS/TRACKB<nnnn>.lzc` — `./test.sh nfsu world`, mode Route. Each edit makes the race
    again as the game's files have it (Speed1.exe, nfs-web `decomp/nfsu/port-work/race-data.md`;
    `resources/blackbox/maps/nfsu_race.py`): path 0 and its spline distances, the zones' and the AI roads' route
    distances (their projections on the route), the start grids, start / finish and split lines (position markers
    0x34146), the race's drivable sections. Overlays: the route's spline, the grids and lines, points off the race's
    ground, the race's ground. "Save as race…" writes `TRACKB<race>.lzc` (JDLZ) of a circuit (a loop) or a sprint of
    the city and the race's `TEX<race>TRACK.BIN`; Save the opened race. One race: its own ground, roads and barriers
    (no other race's bundle is read): a route away from its streets has no ground or AI roads there. Not run in the
    game here
  - [x] NFS HP2 PS2: a track's `TRACKS/TRACKB<track>.LZC` — `./test.sh nfs6_ps2 track`, mode Route. The track viewer's
    export made a chunked one (`serialize_chunks`: an edit of the race writes no chunk again). Each edit makes the race
    again as SLUS_203.62 reads it (nfs-web's port, `decomp/nfs6_ps2/port-work/track-editor/`;
    `resources/blackbox/maps/nfs6_ps2_race.py`): path 0 with its QuickSpline distances, the branches mapped onto it,
    every point's near points, the route distances of every AI and traffic route point (the game's coordinate walked
    along them), the grids, start / finish and split lines; Reverse bakes the backward race in (the AI routes,
    signposts and direction objects turned as the game turns them). Overlays: route, grids and lines, points off the
    ground, the track's ground, AI racing lines, traffic lanes (new points snap to them). "Save as track…" writes
    `TRACKB<track>.LZC` (COMP) of a track of its location and kind (GLOBALB's settings) with the track's settings copy
    and this track's `TEX<track>TRACK.BIN` / `TEX<track>LOCATION.BIN`. One track: its own ground, AI routes and
    barriers. Not run in the game here
  - [x] NFS HP2 PC: a level's `tracks/<location>/levelNN/aipaths.dat` — `./test.sh nfs6 track`, mode Route. The viewer
    shows every compartment of the location (the level's own where variants of a place overlap; a chunked export:
    an edit of the race writes no chunk). The race as NFSHP2.exe reads it (nfs-web `decomp/nfs6/port-work/track-editor/`;
    `resources/eac/maps/nfs6_race.py`): the route is the road paths the race distances follow back from the start /
    finish line (`level.dat`), written as the main paths split where the other paths join it (their ends following
    the route's points); the line and the grid (`level.dat`, made typed: `Nfs6LevelData`) and the compartment chain
    streamed along the route (`drvpath.ini`, `Nfs6DrvPathIni`: each node's fog, the cop players' start nodes) are made
    again where the route changed (kept while the route around them and the chain still fit: an unchanged route
    writes nothing else on all 24 levels). Overlays: route, grid and line, other road paths, helicopter paths, points
    off the floors, the race's compartments. Save writes the edited files of the level: `aipaths.dat` and, when an edit
    changed them, `level.dat` and `drvpath.ini`. "Save as track…" writes another level of the location of its kind
    (Tracks.ini `loop`; 3..5 the reversed races): the three files and copies of the level's others. One level: its
    own props, lighting, the AI's places. Not run in the game here
  - [x] NFSU2: `TRACKS/L4R<x>.BUN` with `ROUTESL4R<x>/` (Routes, Paths, TrackPosMarkers) and the race definitions
  - [x] NFSMW: `TRACKS/L2RA.BUN` with the races of `GLOBAL/gameplay.bin` (start, checkpoints, finish, barriers)

## Later

- [x] Have mesh controller classes have the same (or very similar) interface, all functions, no-op if does not exist in correspinding game. Skip features that are showcase only, for example opening doors in NFS5
  - [x] `CarMeshController` (`nfs-three-lib/car-mesh-controller.ts`), implemented by the TNFS, NFS2, FCE, NFS5, NFS6
    PC, NFS6 PS2 and NFSU controllers: wheels (`speed`, `steeringAngle`), head / brake / reverse lights and the siren
    (`has*` + on), nitrous, the damage of the whole car, `sceneLighting`, `moveDummy(id)`, `update(deltaMs)`, `dispose`;
    a feature a game lacks is a no-op. Every car's "Car features" are `carFeatureControls`; the games' own controls
    (TNFS's light bar, FCE's beams, NFS5's indicators, the PS2 siren modes...) in sections of their own. nfs-web's copy
    synced and its call sites moved (uncommitted there)
- [x] in tracks editor now can change linked files. Think how to do it properly, transparently to user
- [x] when selected prop - some shortuct to edit it's data in another file. TNFS props whould be able to open FAM editor
  - [x] "Edit model" in the selection's "Models" (next to "Textures": `AssetLinksComponent`, `spatial_models`): TNFS PC
    a model prop's ORIP in the track's FAM, TNFS PlayStation / Skyline Memorial its ORIX in `Z<track>_POR.FAM`, NFSU /
    NFSU2 / NFSMW an object's meshes in the stream file's geometry packs, each opened in its file's tab and selected
    (`revealResource`). An edit there redraws the track: the FAM or the chunk export written again (model files with a
    query), a world's mesh alone (`reloadMeshes`). None in NFS2-NFS5 (their props' models are records of the track's own
    files, without an editor of their own) and NFS HP2 (no props to select). Checked in the GUI (TNFS PC AL1, PSX
    ZAL1: a vertex of the trestle moved in its tab shows on the track; NFSU TRACKB1001: a building's mesh opened in
    STREAML1RA.BUN, its top moved 15 m, redrawn alone)
- [x] mulitple opened files in one window. Should be integrated with Linked Files. Every linked file should have button to open this file, use file state from memory if opened (if we edit FAM for instance) and show some icon that indicates whether we use version from disk (or from editor unchanged), or we show changes in that file that were not saved yet
  - [x] Tabs: one per open file (the tab bar under the toolbar with two or more), each editor kept while another tab
    shows (3D worlds paused). Save writes the active tab's file only: an edit of another file (NFS2 / NFS3 COL,
    SPEEDSF.BIN, NFS4 spdFA / spdRA, NFS5 `.scn` / `.lsp`, NFSU2 / NFSMW stream files, NFS HP2 PC `skeleton.o`,
    `level.dat`, `drvpath.ini`) opens it in a tab of its own, marked unsaved, saved from there. One undo history for
    the window (the tab of the change undone shows). Closing a tab or the window with unsaved changes asks. Linked
    files: an Open button and a mark (disk / tab / tab with unsaved changes). A GUI launch with a file while TailsLab
    runs hands it to the running window (a new tab; macOS Finder's open events too). "Save as race / track" never
    writes over a file open in a tab
  - [x] "Edit texture" from a selected prop or polygon: the texture in the file holding it opened in its tab and
    selected (`MainService.revealResource`; the selection's section "Textures", `spatial_textures`). Track viewers:
    TNFS props and terrain (the FAM), NFS2 props, COL props and terrain, NFS3 / NFS4 extra objects and terrain (the
    QFS), NFS5 objects and terrain (the track's FSH), NFSU / NFSU2 / NFSMW world objects (the stream file's packs, the
    linked packs). Model editors: ORIP / ORIX, GEO, FCE (car.viv TGAs), EAGL (FSH, car skins), NFSU meshes and cars;
    CRP cars' pages are composed (shown missing). A texture edited in its tab is drawn again by the track viewer
    (archive exported again / chunk export written again, URLs with a query) and the model editor. Not offered: NFS HP2
    PC / PS2 tracks (no props selected), NFS HP2 PS2 meshes, NFS4 props' `.art` pages