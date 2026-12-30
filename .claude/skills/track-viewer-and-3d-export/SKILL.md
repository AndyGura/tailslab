---
name: track-viewer-and-3d-export
description: "Use when working on the GUI's 3D editors: the model editor (`common/model-editor/`: layout, outliner, vertex / polygon editing) and the track viewer (layout, the area, spatial editing, selection, camera, minimap, LOD and view modes), on `frontend/src/nfs-three-lib/` (the three.js code shared with nfs-web: car mesh controllers) or on track / model export rules shared by several games: levels of detail, vertex colours, track texture names and UVs."
---

# 3D editors, nfs-three-lib and cross-game 3D export rules

> Keep this file in sync with the codebase: if something here is wrong, stale, or missing, fix it
> as part of your change. Describe only the current state, dry and reference-like — never
> change-log prose ("used to be X", "was migrated", "no longer exists"). If something's gone,
> remove its mention instead of noting its removal.

Related skills: `read-block-framework` (spatial edits and the partial chunk export), `nfs-resource-formats` (a track
viewer adapter for a new format), the game skills for what each export writes.

## nfs-three-lib (`frontend/src/nfs-three-lib/`)

- `frontend/src/nfs-three-lib/` (README there) is copied into the nfs-web game as it is: its files import only each
  other, `@gg-web-engine/three` (preferred over `three` wherever the engine wraps the thing), `three` for what the
  engine doesn't wrap, `@gg-web-engine/core` and `rxjs`, nothing else of the frontend (a part they need is brought into
  it),
  and hold no specs (they are tested next to the GUI components using them). Every car mesh controller implements
  `CarMeshController` (`car-mesh-controller.ts`): what a race drives, the same for every game: `hasWheels`, `speed`,
  `steeringAngle`, the tyres' slip per axle (`hasWheelSlip` + `frontWheelspin`, `rearWheelspin`, `frontWheelsLocked`,
  `rearWheelsLocked`: TNFS's skid bits, NFS2's wheelspin and locked wheels), `groundSpeed` (TNFS's standing front
  tyres, NFS2's horizontal speed), `wheelPositions` (the tyres' centres at rest in the model's coordinates: front left,
  front right, rear left, rear right, the car's own sides) and `setWheelLift(index, lift)` (the suspension, composed
  with steering, spin, NFS2's bounce, FCE4's damage tilt), the head / brake / reverse lights and the siren (`has*` +
  `headlightsOn`, `brakeLightsOn`, `reverseLightsOn`, `sirenActive`), `nitrous`, `damage` (the whole car alike 0..1, 0
  repairs), `sceneLighting` (a scene's sun), `moveDummy(id: string, position)`, `update(deltaMs)` once per frame after
  the inputs (TNFS: the tyre textures and the siren; NFS2: the 64 Hz sim ticks' tyre and brake light frames and wheel
  bounce, `applyDrawState` its lower-level path of the exe's raw fields; the others: the wheels rolling), `dispose`;
  no controller runs a timer of its own for what the inputs drive (light flashes and animated textures go by
  render-time clocks); a feature the game's car lacks is a no-op, its `has*` false; set up (parts, paints, skins, levels of detail) and showcase features (NFS5's doors, hood, trunk,
  spoiler, convertible top; NFSU2's hood open) are each controller's own (spec `car-mesh-controller.spec.ts` next to
  `car-preview-controls.ts`). It has `TnfsCarMeshController` (and
  `TnfsSkylineMemorialCarMeshController`, the Japanese PSX cars' Gouraud colours; `createTnfsCarMeshController` picks one),
  `Nfs2CarMeshController`, `NfsuMeshController` (NFSU props and scenery objects), `FceCarMeshController` (NFS3 / NFS4 paint in the fragment shader, by the paint mask's
  alpha; NFS3 / NFS4 chrome; FCE3 lit by the game's normals, `_game_normal`; the lights `FceCarLights` in
  `fce-car-lights.ts`, FCE4 parts `Fce4CarParts`), `Nfs5CarMeshController` (NFS5 CRP cars as Porsche.exe draws them, the front end's rooms too with every light on, its specular pass
  included, its rules in `nfs5-car-parts.ts`; skill `nfs5-formats`), `Nfs6Ps2CarMeshController` (NFS HP2 PS2 cars, their light flares: squares facing the camera, `flare-quad.ts`, as
  `NfsuCarMeshController`'s), `Nfs6CarMeshController` (NFS HP2 PC
  cars, their light glows), `NfsuCarMeshController` (NFSU cars: parts by slot, the car effect with light materials, the
  composited skin, brake lights and flares; skill `blackbox-formats`), `scene-sky.ts` (a scene's sky cube and the sun of a gg-web-engine procedural sky, for car shaders lit by the
  scene; the `scene.userData` keys of NFS4's sky top colour and track light, `SCENE_SKY_TOP_COLOR` and
  `SCENE_TRACK_LIGHT`), `texture-animation.ts` (`TextureAnimationFrames`: the frames of a Black Box animated texture,
  NFSU and NFS HP2 PS2, by the time, copies of the loaded frames disposed with it: the NFSU and PS2 controllers and the
  track viewer's world use it; a Black Box world's meshes load each frame once, `NfsuMeshOptions.frameTexture`),
  `asset-texture-loader.ts` (`AssetTextureLoader`: the export's images by gg-web-engine's `ThreeLoader.loadTexture`, given
  as three's `TextureLoader` gives them, flipped and with no colour space, `query` added to their URLs; `load` returns
  the texture at once, its image set when loaded: every controller and map entity loads its images with it),
  `obj-materials.ts` (`setupMtlMaterials`: an MTL's materials as the converter writes them, in place of the
  MeshPhongMaterials three's MTLLoader makes for every entry: `illum 0` a MeshBasicMaterial of the same map, `Kd`
  (sRGB), opacity and side; the `alpha_mode` statement, and the cut-off, texture filter and wraps of
  "<mtl>_mtl.json" next to the MTL (`loadMtlSidecar`); the model editor's `loadObj` and `ObjTrackChunkSource`'s prop
  models use it) and `setupNfs1Texture`; the tracks: `TrackController` (`track-controller.ts`: what a race drives on any track's entity,
  as `CarMeshController` for the cars: `raceTime` (seconds since the race start: every animation of the track is drawn
  at it, the props' keyframes (`TrackPropsAssets.animationTime`), animated textures, the light glows' blinking, the
  Black Box world clock (`NfsuMeshController`'s `clock` option); advanced at the entity's world tick by `timeScale`, 0
  restarts as at the race start), `raceDirection`, `startStage` (NFS4's start lights), `sceneLighting` (NFSMW's sun,
  `applySceneLighting`), `updateView`, `lights()` / `sounds()` (the loaded chunks' light and sound dummies; NFS5's
  richer ones), `sceneOptions()` / `setSceneOption` (`TrackSceneOption`: the drawing choices a track offers, the
  Black Box worlds' sky; `sceneOptionsChanged$` once spawned and when they change; the viewer shows each as a radio
  group in "Scene" and
  gives the values picked again to the entity made after a reload; every environment effect is one, On / Off by
  `onOffSceneOption`, on as the game: the worlds' fog, sky, road reflection, light flares, NFSMW's wind sway (a uniform
  shared by the world's materials), the NFS3 / NFS4 light glows (`trackGlowsOption`) and NFS5 flares, props of a dummy
  type hidden by `TrackMapEntity.setPropTypeShown`; NFS2..NFS4's fog `fogSceneOption`: On / its zones only (where the
  game changes it: NFS2's fog zones, the FRD fog regions; nfs-web's Classic World under its own sky) / Off), `dispose`;
  a feature a track lacks is a no-op,
  `track-controller.spec.ts` checks every entity),
  `TrackMapEntity` (`track-map-entity.ts`: a track streamed in chunks along
  gg-web-engine's `MapGraph3dEntity`, terrain materials and textures (disposed with the entity, their animation
  frames and the placeholders too), vertex shading, LOD, race objects, texture
  animations, a chunk reloaded after an edit, a chunk whose files fail to load left out and loaded again by
  `retryFailedChunks` while the camera loads it (the viewer calls it after every change, and asks for a failed batch of chunk files one chunk
  at a time: one record the export cannot write keeps only its chunk out), the loaded chunks' dummies placed in the
  world (`loadedDummies(type)`: lights, sound sources for a game's controller); the chunk files' format a `TrackChunkSource`: `ObjTrackChunkSource` for
  the converter's OBJ chunks, TailsLab's editor; nfs-web adds a GLB one for the gg-web-engine export), the games'
  entities on it (`TnfsTrackMapEntity`, `EacTrackMapEntity`: NFS2-NFS4 and NFS HP2 PC props, under it `Nfs2TrackMapEntity`
  (`nfs2-track-shading.ts`: its chunks and props drawn as nfs2sea.exe draws them by the export's `track_shading.json`,
  its sky and fog; skill `nfs2-formats`),
  `Nfs6TrackMapEntity` (`nfs6-track-map-entity.ts`, `nfs6-track-shading.ts`: an NFS HP2 PC level of its own mesh files
  drawn by the EAGL microcodes, its streaming `nfs6ChainGraph`; skill `nfs6-pc-formats`),
  `Nfs3TrackMapEntity`, `Nfs4TrackMapEntity` (on `FrdTrackMapEntity`, `frd-track-map-entity.ts`, the games'
  differences in its `FrdTrackLook`; `nfs4-track-shading.ts`: their chunks and props drawn by the materials, fog and
  sky of the export's `track_shading.json`, skill `nfs3-nfs4-formats`), their light glows `spawnTrackLightGlows` of `track-light-glows.ts`: the
  games' two squares per light, `NFS3_TRACK_GLOW_SPRITES` / `NFS4_TRACK_GLOW_SPRITES`, z tested pulled by the rhw 1.05 / z;
  skills `nfs2-formats`, `nfs3-nfs4-formats`; `Nfs5TrackMapEntity`: its chunks drawn by the materials, fog and sky
  of the export's `track_shading.json` (`nfs5-track-shading.ts`), its lights (their flares `spawnNfs5Flares` of
  `nfs5-track-flares.ts`) and sound sources, skill `nfs5-formats`; `BlackBoxWorldMapEntity`, `blackbox-world-map-entity.ts`: an NFSU,
  NFSU2 or NFSMW world or an NFS HP2 PS2 track streamed by sections as the game does, `blackBoxSectionGraph` (a
  `MapGraph` whose nearest node is the drivable section whose boundary holds the camera and whose walk is its visible
  list, the drivable sections within `BLACKBOX_NEAR_SECTIONS` m of it and the Z sections) or, with the layout's `zones`
  (NFS HP2 PS2), `blackBoxZoneGraph` (the nearest node a place that is no chunk: the zone holding the camera, walking
  its chunks and `always`, else `outside`'s; `all`: every chunk), every
  loaded section's objects drawn instanced (an InstancedMesh per mesh part, mirrored objects apart for culling parts,
  filled again when the camera moved, just before the frame renders (`TickOrder.RENDERING - 1`), with the objects
  whose bounding box is in the view: the slot of the game's
  level of detail rule, `BlackBoxWorldRules` `NFSU_WORLD_RULES` / `NFSU2_WORLD_RULES` / `NFSMW_WORLD_RULES` /
  `NFS6_PS2_WORLD_RULES` (`nfsuObjectSlot` and `minPixelSizeSlot`, `nfsu2ObjectSlot`, `nfsmwObjectSlot`; `shown` and
  `slot` given the viewer's race direction: NFS HP2 PS2's objects of one direction), or the slot of `lod$`; -1 the
  game's; an object with `facades` drawn at a facade slot turned about z towards the camera, `nfs6Ps2FacadeMatrix`;
  its race objects are objects of the sections, `reloadRaceObjects` loads no scenes), each mesh loaded when an object
  first draws it, released once no loaded section's object has it
  (`BlackBoxWorldSource`: the layout's geometry folder, section and prop files, by default the export's on disk,
  TailsLab's written on request; a prop's geometries from its OBJ read with its vertices in file order,
  `parseBlackBoxPropObj` / `blackBoxPropGeometries`, its vertex alpha from "model.json"; a texture only when the
  layout's or the geometry's has it, `hasTexture`) and shaded by `NfsuMeshController`
  (its game's effects; NFSMW's normal and specular maps loaded as data, not sRGB: its `texture` option; NFS HP2 PS2's
  world effect with its alpha factor and test, `nfsuGameRules`; a part's `render_order` drawn after the others), skill
  `blackbox-formats`) with their props controllers
  (`TrackPropsController`, `TnfsTrackPropsController`; the images their props draw, the light glows' and NFS5's
  flares', loaded once for every chunk, `TrackPropsController.texture`, and disposed with the track's entity; one
  generated round glow, `sharedRoundGlow` of `glow-texture.ts`, stands in for every glow image not loaded, an FCE car's
  too; the light glows' and NFS5 flares' squares share `light-squares.ts`): nfs-web is to play its tracks with them.
  A game's entity drawing its chunks itself overrides `buildChunk` / `addChunk` (`BuiltChunk.extra`: what it read) and
  the hooks `updateView` (the camera and the view's height in pixels, every frame), `handleAt` (the handle drawn where
  a ray hit `terrainObjects`) and `previewMove` (a drag's handle drawn where it is moved to, until its chunk is loaded
  again); its options `inertia`, `chunkFiles` (the partial export's files of a chunk) and `exportAssets` (other files
  written on request).
  A game's colour given to a material, an instance or a vertex colour written each frame (the RGB of a light flare or
  glow, an FCE headlight beam: bytes / 255, x its intensity or fade) is set as sRGB (`setRGB(r, g, b, SRGBColorSpace)`;
  a vertex colour takes the colour's linear r, g, b): the screen shows the game's value, as the textures' texels.
  gg-web-engine's sprites (`ThreeSpriteComponent`, `ThreeSpriteBatchComponent`: a batch must be in the world as a
  `SpriteBatch3dEntity`, it fills its buffers in the scene's hook) draw that way too (tint sRGB, texture decoded,
  output encoded), with a tint of 0..1 (a single sprite's `0xRRGGBB`) and a draw hook given no camera axes or
  projection: the NFSU2 / NFSMW world flares use them; the car flares and glows (FCE, NFS5, NFS HP2 PS2, NFSU), the
  NFS3 / NFS4 track glows and NFS5's track flares stay hand-made (colours above 1 or the image's 8-bit values
  multiplied as they are, turns by the screen position, NFS5's glare no billboard).
  Meshes of the GUI's OBJ models share a material per MTL material, nfs-web's GLB ones don't: code changing a
  material's shader must change each material once. nfs-web loads the converter's gg-web-engine export with "Add props
  to obj" off, so a track's props must reach it as dummies.

## Model editor (`common/model-editor/`)

- `ModelEditorComponent` (`app-model-editor`) shows a model the block's serializer exports as OBJ + MTL, in
  `Editor3dShellComponent` (`app-editor-3d-shell`, a layout any 3D editor can use): a header for the block (tabs "3D" /
  "Data", its import / export / custom actions, maximize: hides the list next to the model and the lists outside it,
  as the list's hide button, `HiddenLists`, one per tab; none for the model of a whole file, in no list editor), in the 3D view a
  header for the view (the edit toolbar on the left; frame all, shading modes and the sidebar toggle N on the
  right), the
  viewport, a resizable sidebar on the right (sections "Linked files" (folded at first), the tabs of the preview
  controls (`customControlTabs`: a pick asks the host for that tab's controls, e.g. NFS5 cars' Showroom / Race),
  "Scene" = the outliner, "Selection", the format's preview controls `customControls` (a car's first section "Car
  features": `carFeatureControls` of `car-preview-controls.ts` from its `CarMeshController`, the features it has (the
  wheel speed also sets `groundSpeed`, "Suspension lift" lifts all four wheels, the slip four checkboxes), but
  those the component shows its own way: TNFS's light bar modes, FCE's low / high beams, NFS6 PC's headlights, NFS HP2
  PS2's siren modes; the game's own controls in sections of their own): a change of one refreshes
  which handles show and what the outliner lists, as the controls show other meshes; the host builds them again for
  each load of its model, the values set are given to them again while the same model loads, `PreviewControlValues`
  (a button's click forgets the values of its section that the host's controls built again in it show otherwise: a
  repair); a slider with `playStep` has a play button that steps it 15 times a second, from its minimum again after
  its maximum: a controller's animation frames; a `select` is a drop-down list for many options, in `sections` under
  their titles: an NFSU car's parts by upgrade level, its vinyls by group), a status bar (key hints, selection count). "Data" shows the block's fields
  (`CompoundBlockUiComponent`). With `fill` it fills its host, a `full-screen-editor` host (also inside an archive
  item's card); without it, a fixed height with the block's fields under it (the components not yet moved to it).
  A model component (ORIP / ORIX, GEO, FCE, CRP, EAGL, NFSU and NFS HP2 PS2 meshes and cars) extends
  `ModelBlockUiBase` (`model-block-ui-base.ts`: its export, the controller of the model shown, the selected polygons,
  a dragged dummy given to the controller's `moveDummy`) and exports its model with `ModelPreviewExport`
  (`model-preview-export.ts`; `loadExportJson` / `loadExportTexture` read the export's files): OBJ + MTL, one export at a time after the edits made so far reached the backend, again after an edit of
  the block (the model shown meanwhile), every exported file (`files`), the textures folder next to the OBJ
  (`assets`, CRP and EAGL `textures`), the OBJ's extra JSON (`extraPath`) and the MTL's material names; `exporting$`
  (the editor's `exporting` input): until a model is shown the viewport hides its canvas and shows the spinner alone,
  during the export and the OBJ's loading.
  The controller a model component makes for the model shown (a car mesh controller) is its `ShownModelController`
  (`shown-model-controller.ts`): disposed when the next model loads and when the component is destroyed, with the
  timers of its controls (a paint picked; `everyFrame`: every car component calls its controller's `update` 60 times a
  second); a load overtaken by the next one or by the destroy (awaiting the export's JSON files) makes none.
  Shared look: `_editor-3d.scss` (dark panels, buttons, axis fields, sidebar sections).
- Camera: `SelectionOrbit` always, around the model's centre or the selection (left drag too in the view mode, right
  / middle / Alt + left drag in edit modes, Shift pans, wheel / pinch zooms); Home frames all, F the selection.
  Loading the same OBJ again (the export after an edit, written to the same path, fetched with a `?v=` query) swaps
  the model once loaded and keeps the camera and what the outliner hides (`ModelVisibility`, by mesh name / group).
  `ModelVisibility` keeps the meshes the model was loaded with (a copy of the root's children): a controller may move
  them into groups of its own afterwards (FCE4 parts, wheels) or add objects to the root (lights, glares), which the
  view filters and the outliner leave alone. `ModelEditorComponent.addModelFile` loads a further OBJ + MTL (the
  model's texture setup) into the model shown (an NFSU2 car's shared parts: spoilers, rims... of other files; the host
  puts them under its root), `ModelVisibility.addMeshes` makes the view filters and outliner take them as the model's
  own; they are not edited. The outliner lists what the model draws (`listedMeshes` /
  `listedGroups`): the view filters' meshes but those the controls hide through groups or materials of their own, or by
  the host's `meshDrawRule` (a controller setting the meshes' `visible` itself, NFS5 cars: `drawn`, and `hide` gets the
  meshes the outliner hides). A view filter (the LOD radio buttons) shows only with meshes in two groups or more
  (`ViewFilter.hasChoice`).
- Edit modes: the block's `spatial_edit` kinds (`MeshSpatialEditable`: Vertices, Polygons; `DummySpatialEditable`:
  Dummies, the points a car's lights are drawn at: FCE dummies, NFS5 glares, NFS6 skeleton bones, NFS HP2 PS2 position
  markers), keys Tab
  (view / last edit mode), 1 / 2 / 3..., G / R, A (all), Alt+A / Esc (none), M (the selection to its centre), Alt+Z
  (select through: picks ignore the model's faces).
  The handles and polygons are fetched again, and the model exported again, after every change of the block's file
  (undo included: a kind's handles may be another resource's of the file, an NFS6 car's dummies its skeleton.o's). A drag previews by
  moving the mesh vertices at the moved handles' positions (the model's `MeshVertexLookup`, the moved vertices found
  again where the preview left them until the model is loaded again; of the handle's part, see below), the
  commit is one change, the
  serializer's export reloads (a model loaded during a drag is shown once it ends). Polygon outlines are drawn while editing (a depth bias keeps them over their faces; a drag's step writes the
  edges and normal lines of the moved vertices in place, what the host shows is asked again when it changes,
  `refreshVisibility`, the overlays drawn again only when it differs).
  Handles of meshes the outliner hides have no marker or outline, are not picked (select all included) and leave the
  selection (`SpatialEditHost.isShown`, `refreshVisibility`): a vertex is in the meshes with a vertex at its position,
  a polygon in the meshes holding all of its corners (matched when the model loads, cached by vertex id until the
  next load; a handle found in no mesh is shown). A handle naming its part (`part`, `MeshSpatialEditable`
  `mesh_vertex_part` / `mesh_polygon_part`) is matched to the meshes of that part only, by the component's
  `meshPartFunction` (the part of an exported mesh): levels of detail share vertex positions (FCE3). A `see_through`
  kind (points inside the model, an FCE's dummies) skips that: every handle shown, markers drawn and picked through
  the model; one with a `part` shows while a mesh of its part is drawn (an NFSU car's markers, of the parts picked).
  A model too large to send whole gives `handleChunks` (the chunks whose handles to load: an NFSU car's meshes drawn);
  the editor asks it again whenever what is shown changes and loads the handles again when they differ.
  The `handlesPreview` output gives a drag's handle positions to the component: a car's lights follow their dummies
  (the car mesh controllers' `moveDummy`: FCE, NFS5, NFS6, NFS HP2 PS2, NFSU).
  Vertex normals (a kind with `normals`: `MeshSpatialEditable.mesh_has_normals`, shown while its vertex handles have a
  `normal`, `hasNormals`: NFS6 track compartments have a vertex format without): the sidebar section "Normals"
  (`MeshNormalsPanelComponent`, `mesh-normals-panel/`: the normal of the selected vertices typed in vertex mode, made
  a unit vector, in each normal of a vertex with split normals (`normals`); "Auto normals" of the selected vertices,
  of the selected polygons' vertices, of all without a selection; endpoints `mesh_normals` / `mesh_auto_normals`, one
  change each) and a toggle of the edit toolbar drawing them (`SpatialEditController.showNormals`: lines of 6% of the
  model's size along the normals of the shown vertices, one per split normal, the selected ones orange). The export's
  normals (OBJ `vn`) light the model.
  The sections "Models" and "Textures" of the selection (`AssetLinksComponent`, `common/asset-links/`, input `asset`; the track viewer both, the model editor textures): the models the selected props draw (`spatialModels`, "Edit model") and the textures the selected handles draw (`spatialTextures`; of the selected polygons in a polygon mode; "Edit texture"): `MainService.revealResource` opens the file in a tab (or shows its tab) and the editors on the way select it (the archives their entry, `TexturePackBlockUiComponent` the texture; a model then shows in its model editor); one not found has the button disabled, the reason as tooltip. A model's export follows a change of its textures by itself (`ModelPreviewExport`: its file, its linked files). The track viewer draws its textures and models again (`refreshAssets`) after a change of its texture archive's file, of a texture or model shown from its selection (`AssetRef.watch_id`) or of a resource of its export's `asset_sources` (endpoint `asset_sources`, `ResourceSerializer.asset_sources`: a Black Box world's texture packs, of the opened bundle, the stream file and the linked texture packs, and the stream file's geometry packs; a PlayStation TNFS track's files, whole files: any change in them; asked again with every export of the track), in whichever tab it is edited: models of the selection the map draws again itself when the adapter can (`TrackMapAdapter.reloadModels`: a Black Box world's meshes, `BlackBoxWorldMapEntity.reloadMeshes`, their files asked for again with a query), else the archive exported again (a TNFS FAM: its props' models too), or the chunk export written again (`serializeChunks(id, [], refresh)`: the folder dropped, its textures and prop models are written once); the URLs then get a query (`TrackMapEntityOptions.assetQuery`: the textures by `AssetTextureLoader.query`, `ObjTrackChunkSource`'s models' OBJ and MTL and their textures, the sky, bundled or of the texture archive): the browser keeps what it loaded by URL.
  The selected polygons' properties are the host's (`customSelectionProperties`, content `[editorSelection]`), else
  the selected handle's fields (`CompactFieldsComponent`, as the track viewer's). A format's polygon properties extend `PolygonPropertiesBase`
  (`polygon-properties/polygon-properties.ts`: the selected polygons' data by their handles' `data_path`, a polygon
  without data of its own by its handle's `properties`, the value they share, a change of all of them as one, a
  change of a bytes field `replaceBytes` (`float32Bytes`), the texel sizes of their textures) and are laid out by
  `PolygonPropertiesPanelComponent` (title, information lines, the format's fields projected in, checkboxes, the
  texture of one polygon with its corners, dragged or typed when they are texture coordinates of the data, rounded
  to `uvDecimals` decimals of a texel, the
  format's `[sections]`, the fields of one polygon, compact); the format component holds only its fields and how a value is
  written. ORIP / ORIX: `OripPolygonPropertiesComponent` (skills `tnfs-pc-formats`, `tnfs-console-formats`), NFS2
  GEO: `GeoPolygonPropertiesComponent` (skill `nfs2-formats`), FCE3 / FCE4: `FcePolygonPropertiesComponent` (skill
  `nfs3-nfs4-formats`), CRP: `CrpPolygonPropertiesComponent` (skill `nfs5-formats`); the models of vertex records (EAGL
  `EaglPolygonPropertiesComponent`, skill `nfs6-pc-formats`; NFSU meshes `NfsuPolygonPropertiesComponent`, NFS HP2 PS2
  meshes `Nfs6Ps2PolygonPropertiesComponent`, skill `blackbox-formats`) extend `VertexRecordPolygonProperties`
  (`vertex-record-polygon-properties.ts`, one template: what the selected triangles' groups share, the texture of one
  triangle and its vertex records' texture coordinates). The track viewer's terrain polygons have theirs on
  `TrackPolygonPropertiesBase` (see "Track viewer editing").

## Linked files panel (`common/linked-files/`)

- `LinkedFilesComponent` (`app-linked-files`) shows the linked files of a resource (`library/linked_files.py`: the
  files besides its own one its export or editor reads, endpoints `linked_files` / `pick_linked_file`): per file its
  label (tooltip: what is read from it, the path, automatic or picked), a select ("Auto: <found>", "Auto: none" for an
  optional one, the other files of `options`, a picked one, "None"; a file read and not found counts as missing, an
  optional one not; under a missing one the files found of another format, `rejected`) and a file / folder dialog
  opening in the folder of the file read (a file of another format refused: the API error dialog). Nothing is
  shown for a resource without linked files. A pick holds for every resource of the same file, in the backend
  process: preview and GUI export read it. `variant="sidebar"` is a section of a 3D editor's sidebar (folded at first,
  unfolding it holds for the next editor; the model editor puts it first and emits `linkedFilesChange`: each model
  component exports its model again),
  `variant="panel"` a box over another editor (image, audio, NFS5 data editors; an archive's or chunk bundle's with
  its own fields, the headers row selected: a track texture archive's sky files, `linkedFilesPanel` false in the
  track viewer's data view, whose sidebar has them); `changed` after a
  pick, `loaded` with the list. Each file read has a mark of where its data comes from (`source`: "disk"; "tab": open
  in a tab, read as it is there; "tab ●": with unsaved changes, read with them) and an Open button (`openInTab`: its
  tab, opened or shown). A model export reads a linked file open in a tab as it is there and is made again after an
  edit of it (`ModelPreviewExport`: a change of a file among its linked files' paths).

## Tabs (several files in one window)

- `app.component` shows one tab per open file (`OpenFilesService.tabs$`; the tab bar under the toolbar with two or
  more, `--app-header-height` making room for it): name, unsaved dot, close button (middle click too; a file with
  unsaved changes asks), path as tooltip. Every editor stays alive while another tab shows (`FileTabComponent`, hidden
  with `.hidden`): a 3D editor pauses its world then (`FileTabContext.active$`, the model editor and the track viewer)
  and keeps its camera and selection. A 3D editor destroyed (its tab closed, another entry's editor shown) disposes its
  world once the world's `init` resolved (gg-web-engine ticks a world until it is disposed), giving back the view's
  WebGL context (a page gets about 16); work finishing after it (a model, a track's map, a sky) is dropped. Their specs
  draw with `OffscreenRenderer` (`model-editor.component.spec.ts`): the test browser may have no WebGL. File → Open, recent files, New, the initial file, an OS open event and a second
  launch's file (`actions/single_instance.py`; the window brought forward: macOS, Windows, Linux X11 with `xdotool` or
  `wmctrl` installed, `raise_app_window` of `actions/gui_editor_linux.py`) and files dropped on the window (macOS,
  Windows: `actions/file_drops.py`, pywebview gives a Python drop handler their paths; "Drop to open" shown over the
  window meanwhile, `utils/file-drop.ts`; the Linux window and a browser tab give no path: a snack bar says to use
  File → Open) open a tab, or show the file's tab when it is open already. A page loaded again (the dev server's
  reload after a rebuild, Cmd+R) gets its tabs back: every frontend ready opens the files of the tabs again, the
  active one last (`FileAPI.tab_paths`, `set_active_file`; a file handed to the page is a tab from then on,
  `add_tab`, so a page reloaded before it asked for the file gets it too), their data in memory with its unsaved changes, the history
  taken from the backend (`ChangesService.syncState`). Save, Reload
  and Close act on the active tab; Undo / Redo on the window's history (the tab the change was made in shows, `UndoneChange.origin`, though the change
  is of another file only: a world's object in its stream file; not known after a page reload: the tab of its file). A change
  of a file without a tab opens it beside the active one (`MainService.openedForChange$`, a snack bar names it).
  `MainService.revealResource(id)` opens the file of any resource in a tab and asks the editors on its way to select
  it (`reveal$`: `ArchiveBlockUiComponent.revealEntry` selects the entry holding it, once per reveal).

## Track viewer (`TrackMapBlockUiComponent`)

- Import / export in every 3D view: `BlockActionsComponent` (`app-block-actions`, the buttons of the generic fields)
  with `labelled` (text buttons "Import", "Export", "Actions") and `importFallback`, in the model editor's block
  header (also of the components given the block in the fixed height layout, whose fields below then have no buttons) and in
  the track viewer's. Every 3D serializer has a GUI export entry (`MODEL_UI`: the conversion settings'
  formats; ORIP / ORIX: OBJ + MTL, `OBJ_EXPORT_SETTINGS`); the export reads the linked files picked in the GUI.
  Import exists for ORIP only: the button of the others opens `NotImplementedDialogComponent` ("Not implemented. Let
  me know if you need this", a GitHub issue naming the block class, the file type and the file extension:
  `newGithubIssueUrl`, `utils/github.ts`).
- Track viewer layout: the model editor's `Editor3dShellComponent` (host `full-screen-editor`, also inside the NFS5 CRP
  component): header with "3D" / "Data" tabs ("Data": the block's fields, a Black Box track bundle's chunk list
  `ChunkBundleBlockUiComponent`) and the block's actions; view header with the edit modes (`app-spatial-edit-toolbar`,
  "Rebuilding n" while chunks reload) and on the right the view toolbar (`app-view-mode-toolbar`): frame all, the
  camera modes (projected into its `viewToolbarStart` slot, a separator after it), the shading modes, the sky; sidebar
  sections "Linked files", "Map" (the minimap, the
  selected road point's number with previous / next road point and chunk, chunk count, track length), "Scene" (LOD
  and race object radio groups; the adapter's `defaultLod` and `lodLabel`: an NFSU2 / NFSMW world's "As the game" (-1) and
  its slots), "Selection" (the selected handles' transform, `app-spatial-selection-panel`) with the
  selected handle's data (the adapter's `handlePanels`, else its `data_path`: a TNFS prop and its description; the lazy
  chunks on the way loaded first, `ensureDataPath`), the adapter's `handleComponent` (inputs `TrackHandleProperties`,
  the handle as loaded too: an NFSU2 / NFSMW world's object, its instance of the stream file by the handle's
  `resource_id`), the
  area's sections, "Game data" (`EditWarningsComponent`: the game data the edits left out of date, the add-on
  `library/edit_warnings/` of skill `read-block-framework`; none for a resource it does not check), "Track" (the
  adapter's `commonFields`, folded); status bar with the keys, the selection and the area. The data in the sidebar is `CompactFieldsComponent` (`common/compact-fields/`, also the model editor's "Fields"
  and the polygon panel's): a row per field (dim key with the description as tooltip), points as X / Y / Z, angles in
  degrees, enums as selects, flags as checkboxes, compounds and delegates as groups, other fields (arrays, bytes) in
  their own block UI; a value typed is one change. The field picking a sibling delegate's block (its schema's
  `enum_field`: an NFS2 prop's `type`) is shown read-only: changed alone it would leave the delegate's data in another
  block's layout.
- The viewer's track entity: the adapter's `mapEntity` (a game's `TrackMapEntity` of nfs-three-lib), given the OBJ
  chunks (`ObjTrackChunkSource`: of the partial chunk export, `requestChunkFiles`), the textures folder, the adapter's
  texture setup and load depth, the LOD and the race objects (`TrackMapEntityOptions`; its `alphaTest`,
  `vertexShading` and `textureAnimations` are for nfs-web or a game's entity, the viewer passes none).
- Overlays: the adapter's `overlays(data, files, layout)` (`TrackOverlay`: lines in game coordinates, a colour,
  `hidden`: switched off at first; TNFS: the AI lanes, `tnfsLaneOverlays`, as ReNFS `opponent.c` places them), drawn
  30 cm over the track, asked again after every change, each one a switch of "Scene" > "Shown". The overlays and the
  area's lines are `TRACK_LINE_WIDTH` (2.5) px wide (`track-lines.ts`: three.js' screen-space `LineSegments2` /
  `LineMaterial`, WebGL draws 1 px lines only; `trackLineSegments`, the materials told the canvas size by
  `setTrackLineResolution` when it changes), drawn over everything (no depth test, `TRACK_LINE_RENDER_ORDER`: the editors'
  overlay band `OVERLAY_RENDER_ORDER` of `common/spatial-edit/overlay-render-order.ts`, 1e9, after every game's own draw
  orders, then the handles and outlines shown through, under three's gizmo at Infinity). gg-web-engine's render layers only pick which camera draws an
  object, they order nothing. The spatial edit's polygon outlines and normals stay 1 px lines. Kinds with an `icon` (a Material icon name: lights, sound sources)
  are drawn as that icon at a fixed size on the screen, over everything (`spatial-icons.ts`): in their edit mode as
  the handles (hovered, selected: tinted), in every other mode the loaded chunks' handles of every such kind
  (`syncIconHandles`), a switch each in "Shown".
- The area: the selected road point (`area$`, an index of the spline points). Picked by a left click on the terrain
  in the view mode (the nearest road point to the point hit), on the minimap (also dragging along the track), by its
  number, previous / next ([ / ], with Shift a chunk: the adapter's `pointsPerChunk`, or the `chunk` of each road point
  of the layout, NFS5's, whose chunks are no fixed number of points: `stepChunk`), and by a selected handle of an
  edit mode (`handleArea`, given the layout and the handle: a TNFS road point, its terrain row, a prop's anchor; NFS5:
  a slice's road point, else the one nearest to the handle). A road point may name its record (`slice`: NFS5's
  `DmiS` slice of a route point); the layout's `extra` is what the adapter's `loadLayout` read besides (NFS5: the
  sections, the chunk of each article; NFS2: the AI lanes file its lane overlays name), given to `areaShapes`,
  `handleArea`, `areaHandles`, `overlays` and the area component (`layout`; `layoutExtra` of `track-export-files.ts`,
  whose `fetchExportJson` reads a JSON file of the export by name, again after every change). An NFSU2 / NFSMW world's road points are its chunks (sections, `areaNoun` "Section": the sidebar and status
  bar name them so; `chunkGraph` gets the layout too; `cameraFar`: the camera's far plane, 10 km by default;
  `homeView`: where the camera starts once the layout is loaded and where Home takes it, with its area: a world's
  street nearest the medians of its drivable sections' nodes, 2.5 m over the road looking along it; without one the
  view starts at the area's road point, and Home and frame all select the first road point, the start, and fly to
  it). The minimap highlights its chunk (with `minimapAreaOutline`: the
  outline of its `areaShapes`, a world section's boundary) and
  marks it; the viewport marks the road point (sphere) and draws the adapter's `areaShapes` (given the layout's spline
  points too: NFS2's slices carry their borders and lanes; the roads of slices, NFS2-NFS5, by `track-slices.ts`:
  `sliceAreaShapes`, `roadOutline`, their lane lines `sliceRuns` / `keyedSliceRuns`, TNFS's too; TNFS: the chunk's outline
  and the road point's terrain row, depth tested 15 cm over the terrain; posts at the verges, yellow, and barriers,
  red, drawn through). Its data: the adapter's `areaComponent` (inputs `TrackAreaProperties`, `textureUrl`: the URL
  of an image of the track's textures folder, a new function when the textures are exported again; TNFS
  `TnfsTrackAreaComponent`: road point, terrain chunk with its texture ids' thumbnails and image picker (endpoint
  `area_textures`, `ResourceSerializer.area_textures`: {group: {texture id: image path}}), AI speeds as compact rows,
  left / right side by side) and
  `areaHandles` (TNFS: "Props of chunk n", a click selects the prop in the Props mode, frames it and scrolls to the
  selection). Shared by the area components: `TrackLaneStripComponent` (`track-lane-strip/`: a slice's lanes as
  numbered toggles, a gap at the centre, the game's bits written by the panel: NFS2 `open_lanes`, NFS4
  `lane_open_bits`, NFS5 `lane_bits`), `trackLinkedData` (`track-linked-data.ts`: a linked file of the track as
  picked, loaded with its resource id, for a section reading or changing it: NFS4 heights / ini / sound bank, NFS5
  racing lines and audio scene) and `track-area-values.ts` (numbers shown rounded, km/h, a number typed, a value set
  as one change, a field's description, the changes of the track's data).
- Track viewer editing (`TrackMapBlockUiComponent` + `common/spatial-edit/`): the edit modes are the `spatial_edit`
  kinds of the block (View, then e.g. Props / Terrain / Polygons / Road for TNFS; Tab toggles View and the last mode,
  1 / 2 / 3...); left click selects, a left drag
  on empty space selects the visible handles in a box (Shift adds, Ctrl / Cmd removes, for clicks too); the gizmo
  (only the declared axes) sits at the centre of the selection and moves / turns all of it, committed as one change
  (`spatial_move` takes the moves of every selected handle). "To centre" (M) moves every selected handle to the
  centre of the selection, one change, nothing merged. A kind of polygons (`polygons_of`: the terrain's
  `terrain_polygon` of every game with a Terrain mode, TNFS, NFS2, NFS3, NFS4, NFS5 and NFS HP2 PC, declared by
  `terrain_polygon_spatial_edit_kind` of `library/spatial_edit.py`, its handles `track_polygon_handle`: corners, the
  ids of the vertex handles at them, `lods`) is edited as in the model editor: in its mode the viewer loads per loaded
  chunk the vertex kind's handles and the polygon kind's (the vertex mode none: a level's are tens of MB of handles),
  both filtered by the LOD shown; clicks and boxes pick polygons (front faces, where the terrain draws them), the selected polygons' vertices
  move and turn, sent as the vertex kind's moves (a vertex of a chunk not loaded stands in as the polygon's corner,
  `SpatialEditController.verticesOf`); no "To centre"; the area follows one selected polygon (the adapter's
  `handleArea`); the sidebar shows the adapter's `polygonComponent` (inputs `TrackPolygonProperties`) instead of the
  handle's data: a game's `TrackPolygonPropertiesBase` (`track-polygon-properties.ts`, on the model editor's
  `PolygonPropertiesBase`, laid out by `PolygonPropertiesPanelComponent`) with the texture picked by its image
  (`TrackTexturePickerComponent`, `track-texture-picker/`, the choices `area_textures` of the track's serializer, a
  group per game), the game's flags and UVs: `TnfsPolygonPropertiesComponent` (a strip's texture id),
  `Nfs2PolygonPropertiesComponent` (the COL texture map entry, its bits), `Nfs3PolygonPropertiesComponent` (the
  `texture_blocks` entry, its UVs, the flags), `Nfs4PolygonPropertiesComponent` (the QFS slot, `tex_flags`),
  `Nfs5PolygonPropertiesComponent` (the part's material, the UVs), `Nfs6PolygonPropertiesComponent` (the
  compartment's texture reference renamed, the UVs; changes of the compartments), in `<game>-polygon-properties/`
  (skills of the games). A kind with `pick_entities` whose objects the map's entity draws
  itself (instances) is picked through `SpatialEditHost.handleAt` (`TrackMapEntity.handleAt` of the occluders' hit),
  dragged with `previewMove`. A kind may edit another resource, of another file too
  (`SpatialEditable.spatial_edit_resource`: a track's road or props in its COL file): that file opens in a tab of its
  own beside the track (marked unsaved, saved from there; skill `read-block-framework`), and the viewer reloads the
  chunks on a change of the track's file or of a file it links, a file in a linked folder too (`changesTrack`;
  their fingerprints cover the linked data they are made of). After a change the viewer reads again the handles of
  the reloaded chunks and of the selection's (`markChangedHandleChunks`), of every loaded chunk for a kind with
  `route` or `moves_others` (a move changing other handles, in any chunk, reloading none: NFS HP2 PC's path points).
  A kind with `route`
  (a race route: an NFSU world's, an NFS HP2 PS2 track's) is edited as a route: a double-click on the ground adds a
  point after the selected one (the one the double-click's first click unselected), else where it lengthens the route
  least (`routeInsertAfter`), snapped to the nearest road within 12 m (`nearestRoadPoint`: the layout's `snapRoads`,
  else its `roads`; the PS2's AI and traffic routes; switch in the panel); Delete / X
  deletes the selected points (`spatialAction`); every change loads all its handles again (numbered along the
  route); the sidebar's "Route" section (`TrackRoutePanelComponent`, `track-route-panel/`, the adapter's `route`
  hook: `TrackRouteInfo`) shows its points and length, the loop switch, Reverse, Start here, Delete, the points off
  the race's ground and "Save as race…" (`SaveTrackDialogComponent`: the block's `trackSlots`, `saveTrack`; an
  existing race's file overwritten after a second click), in the game's words (`TrackRouteInfo.texts`:
  `NFSU_ROUTE_TEXTS` by default, `NFS6_PS2_ROUTE_TEXTS` / `NFS6_ROUTE_TEXTS` "track"). The race's overlays (route spline, both directions'
  grids and lines, points off the ground, the ground's edges) are `raceRouteOverlays` of `blackbox-world.ts`, of a
  route file of NFSU's "world_route.json" form. G / R / F / A / Esc (Alt+A) = move / rotate / frame / all /
  deselect; F without a selection flies to the area, N toggles the sidebar, Home goes to the start. Camera: two
  modes (`TrackCameraModes`, `track-camera.ts`), switched by the view header's buttons or C (also while flying), the
  camera staying where it is. The free camera (gg-web-engine's `FreeCameraController` with pointer lock, as designed:
  a click on the view locks the pointer, the mouse looks around, WASD flies, E / Q up / down, Shift faster, Esc or a
  right click releases it; keys only while locked) is the view mode's and selects nothing: switched to in an edit mode it leaves
  it; the area is picked on the minimap. The orbit camera (`SelectionOrbit` as in Blender: right drag, middle drag,
  Alt + left drag or a two finger touchpad swipe turns from where the camera is, with Shift pans; the mouse wheel or a
  pinch for the distance; `isTouchpadScroll` tells a swipe from a wheel notch; held still while the gizmo or the box
  takes the pointer) is every edit mode's (picking one switches to it) and stays when the view mode comes back; it
  turns around the selection, with nothing selected around the point where the view's centre meets the plane Z = 0,
  at most 50 m ahead (`ORBIT_MAX_PIVOT_DISTANCE`: farther, or looking level or up, the point 50 m ahead; `groundPivot`, taken at each drag or wheel step); in the view
  mode a left drag turns it too and a left click picks the area. Starts free. The field of view is fixed. Every adapter's track (NFS HP2 PS2 tracks' race
  objects from the export's `race_objects.json`) gets its chunk files from `serialize_chunks`
  (`serializers/common/chunk_export.py`): only the chunks the viewer loads are written, and after a change only the
  loaded chunks whose data fingerprint changed are written and reloaded; a save (the tab given the data read back:
  new data of the same track) does the same, the map kept.
  Textures: the adapter's `textureArchive` names the track serializer's linked file whose archive the viewer exports
  and loads `<name>.png` from (`loadTextureArchive`); the sidebar's linked files section picks it and the
  serializer's other linked files, a pick exports the track again (`onLinkedFilesChanged`); a load of the track's
  export, textures and map overtaken by a later one (another pick, the track opened, its assets changed) stops at its
  next step, dropping what it read (`loadToken`).
  Viewer overlays (the gizmo, the selection marker, the sky sphere) are marked `userData.viewModeIgnore`
  (`VIEW_MODE_IGNORE`): the shading modes (`ViewModeController`) leave them alone; an edge line on a gizmo picking mesh
  would take the gizmo's hits.
- Day and night: the view mode toolbar of the model editor and of the track viewer toggles the viewers' sky
  (`viewer-sky.ts`, `setViewerSky`: `VIEWER_SKY`, a baked procedural afternoon; at night a car's (the model editor's
  `car` input: the car components set it) is the cube texture `VIEWER_NIGHT_SKY_FACES`, a city street at night: Poly
  Haven's CC0 panorama "Hansaplatz" (an open square around the camera) made into
  `frontend/src/assets/editor/sky/night_*.jpg` by `generate_viewer_night_sky.py`, run by hand; its lights light and
  are reflected by the game shaders, which read the scene's sky cube; every other model's and the track viewer's
  (props, tracks, worlds) is the procedural night `VIEWER_NIGHT_SKY`, stars and moon, also the sun and moon of the
  viewers lit by the sky's sun) and the ambient light of the plain materials (`VIEWER_AMBIENT_SHARE`,
  `ViewModeController.ambientShare`; the unlit ones, MTL `illum 0`, keep their colours at night, as their games draw
  them). A car's night panorama (`night_panorama.jpg`) is also projected onto a ground
  under it (`ViewerGroundedSky`: gg-web-engine's `GroundProjectedSky3dEntity`, its ground at the model's lowest point,
  the panorama camera 1.7 m above it, turned a quarter about Z to face as the cube; hidden by `visible`, its radius
  following the model's size). Day at first; a model component's `defaultSky` input (NFSU and
  NFSU2 cars and meshes: night, as their races), a track adapter's `defaultSky(data)` (NFSU races and NFSU2
  worlds: night, NFSMW's: day). Components lighting a model by the sky's sun (NFS6 PC cars, NFS HP2 PS2 models,
  NFSMW meshes) take the sky from the editor's `skyChange`.
- Race objects: a track export with `race_objects.json` (the objects drawn in races of one direction only: NFS5's
  finish banners, `CrpGeometrySerializer._serialize_race_objects`) gets its
  `race_objects_<direction>.obj` scenes loaded with the map (`raceObjectScenes`, `TrackMapBlockUiComponent.loadRaceObjects`:
  whole-track scenes at their pivots, textured as the chunks; a `BlackBoxWorldMapEntity`, NFS HP2 PS2's tracks, draws
  them with the other objects of their sections instead); the sidebar's "Race objects" radio group in "Scene" picks the
  direction shown (`raceDirection$`). After a change the viewer reads
  `race_objects.json` again and, when it differs (a reversed race's barriers and start lines), loads the scenes again
  (`TrackMapEntity.reloadRaceObjects`, a new `TrackRaceObjects.version` in their URLs).
- "Scene" > "Shown" has the adapter's `allChunksSwitch` (NFS HP2 PS2: "Every section", NFS HP2 PC: "Every
  compartment"): on, `chunkGraph` gets
  `allChunks` and the map is made again (`toggleAllChunks`), every chunk loaded wherever the camera is.
- "Scene" > "Race time": the map's `raceTime` in tenths of a second, pause / play (`timeScale` 0 / 1) and back to the
  race start (0 s): every animation of the track is drawn at it, as the games draw theirs from the race start. A
  track loaded again (a new chunk graph) goes on at the time the last one was at. None of the games starts a track
  animation on the player's place (NFS2-NFS4: every animated prop loops at the sim tick), so there are no triggers.
- Animated textures: `TrackMapEntityOptions.textureAnimations` gives the animated terrain textures by name (nfs-web;
  a `BlackBoxWorldMapEntity` takes them from its meshes' parts instead); `TrackMapEntity.animateTextures` puts each one's frame (`TextureAnimationFrames`, the
  world clock) on its terrain materials every tick, the frames loaded from the same folder once the texture is. A
  texture drawn with several animations has a material per animation, `<texture>@<animation>` (NFS3, NFS4), which
  loads `<texture>.png` (`material_texture` in the export's MTL files); `FrdTrackMapEntity` and `Nfs2TrackMapEntity`
  animate their own materials by `track_shading.json` `animations` (NFS2: `<first frame>@a<frames>x<ticks>`).
- A spatial handle with `lods` (an NFS2, NFS3 or NFS4 terrain vertex: the levels of detail whose polygons use it; a
  terrain polygon of NFS2-NFS5: its level) is shown while the level of "Scene" is one of them; the viewer filters the
  loaded handles and polygons again when the level changes.
- Track viewer minimap (`common/minimap`, dark, the track's shape kept: one scale for both axes): the adapter's road
  spline (the race route; a click or drag on the map picks the nearest point, `splinePick`), the camera with its look
  direction (drag it to move the camera), the area (its chunk highlighted, its point marked) and its other roads (`TrackLayout.roads` / `TrackMapAdapter.roads`: alternative routes, shortcuts, branches,
  roads of junctions; `TrackRoad`, game coordinates, Y up), drawn thinner; the road toggle in the map's corner
  (`snapToRoads`, the last state kept for the maps opened after it) or Shift drags the camera along any of them.
  Serializer-written layouts carry them as `roads` (`[{closed, points: [{x, y, z}]}]`, e.g. `track_route.json`).
  NFS6 (`aipaths.dat`, `nfs6-track.ts`): the race route is the road paths the game's race distances follow back from
  the start / finish line (the serializer's `race_route.json`, skill `nfs6-pc-formats`), every road path it leaves
  out (any `path_type` = shortcut difficulty) is an other road; every road path, their widths and the helicopter paths
  are overlays (`ai_paths.json`).

## Track and model exports

- Track levels of detail (NFS2 TRK, NFS3 / NFS4 FRD, NFS5 CRP tracks): only the highest one is exported, all of them
  with the setting `maps__save_all_lods`, the mesh names then carrying `_lod<n>_` (`block_<i>_lod<n>__<texture>`,
  NFS5 `terrain_chunk_<i>_<j>_lod<n>_<texture>`; meshes drawn at every level have none). The GUI's track viewer
  exports with it and shows one level at a time (LOD radio group in its sidebar's "Scene", `meshLod` in
  `track-map-entity.ts`). An NFSU2 / NFSMW world picks the level of every object by the game's rule instead
  (`BlackBoxWorldRules` of `BlackBoxWorldMapEntity`, skill `blackbox-formats`), or shows one slot. An NFS2 TRK block's level is its main set and its extra set (rails, trusses, fences),
  as nfs2sen.exe draws it (0x4361a0): `high_polygons` + `high_extra_polygons`, then `medium_*`, `low_*` (`TRK_LODS`).
  The highest level also carries the road lines of the block's `road_lines` extrablock (type 9), ported from
  0x436d70 / 0x44a510 and its five shape handlers (`nfs2_road_lines`, `nfs2_road_line_quads`): meshes
  `block_<i>__lin<n>`, lifted `NFS2_ROAD_LINE_LIFT` (2 cm) along the slice normals; the `lin<n>` images come from the
  game's `RENDER/PC/DTEXTURE.FSH` (two folders up from the track) into the track's `textures/`. The GUI's track viewer
  falls back to that folder for a texture its QFS archive lacks.
- Sides of the faces: an exported face's front (counter-clockwise, right-hand normal) is the side the game draws; a
  polygon the game draws from both sides has a back face on vertices of its own (Blender drops a face on the
  vertices of another), as the cars' two-sided polygons. A serializer whose export mirrors the game's axes writes
  the polygons the other way round than the game draws them (NFS3 / NFS4 FRD: `_add_quads`' `mirrored`,
  `two_sided`; skill `nfs3-nfs4-formats`). The GUI's track viewer draws both sides of every face, but NFS5's (each
  material's culling, `nfs5TrackSide`: the export keeps the CRP's order, its counter-clockwise faces are those D3D
  draws with CULL_CCW) and NFS3's / NFS4's (front faces only, `nfs4TrackMaterial`).
- Vertex colours (`vertex_colors`) of the models: NFS3 / NFS4 FRD vertex shading, NFS5 CRP track corner colours
  (`fd`), NFS6 PC EAGL models other than cars (track compartments, props, sky, actors) and car glass, NFS HP2 PS2 tracks
  and cars, NFSU / NFSU2 / NFSMW worlds and cars (RGBA / 255; PS2 alpha / 128). The Skyline Memorial PSX Gouraud
  colours (128 = 1.0) are the GLB attribute `_PSX_GOURAUD` and `geometry_extra.json` `psx_gouraud` instead. Not
  exported: NFS6 PC car parts but glass (its shaders compute the vertex colour). NFS2 TRK chunks and props: the
  polygons' corner shades (`texture2`, `nfs2_polygon_corner_colors`, skill `nfs2-formats`). None in TNFS ORIP / TRI /
  Saturn ORIX, NFS2 GEO, FCE3 / FCE4. The GUI's model and track viewers show them in the view mode `vertex_colors`
  (`ViewModeController`: the colours alone, unlit, meshes without the geometry attribute `color` grey; offered only while
  a mesh has them); in the `material` mode the NFS3 / NFS4 track viewer draws them (texel x colour, by
  `FrdTrackMapEntity`'s materials), the NFS2 one by `Nfs2TrackMapEntity`'s, the NFS HP2 PC one by its microcodes (`Nfs6TrackMapEntity`), the Black Box worlds and NFS HP2 PS2 tracks by
  their effects (`NfsuMeshController`); the model viewer's MTL materials draw none.
- Materials (`Scene` in `serializers/common/three_d/scenes.py`): the alpha mode of a textured material
  (`mtl_texture_alpha_modes`: blend, cutout, opaque; MTL statement `alpha_mode`) and the colour of an untextured one
  (`mtl_flat_colors`, sRGB 0..255, MTL `Kd`); a scene its game draws unlit (`unlit`: TNFS cars of every port and its
  track props, NFS2 cars, FCE3 / FCE4 cars, NFS5 cars, NFS HP2 PS2 cars; the values nfs-web draws them with) also
  has its textures' filter and wraps (`texture_filter`: nearest / linear without mipmaps, linear_mipmap;
  `texture_wraps` (s, t): clamp / repeat / mirror) and the cut-off of its cutout materials (`mtl_alpha_cutoffs`, 0.5
  if not given). The MTL's entries of an unlit scene are `illum 0` (else `illum 1`); what MTL can't hold goes to
  "<mtl>_mtl.json" next to it (`mtl_sidecar`: material -> `alpha_cutoff`, `texture_filter`, `wrap_s`, `wrap_t`),
  which the GUI reads (`setupMtlMaterials`). The GLB of an unlit scene gets them all through the gg-web-engine
  exporter's material settings (exporter 1.2.0: export-wide `material_unlit` / `material_texture_filter` /
  `material_wrap_s` / `material_wrap_t`, per material the custom properties `gg_alpha_mode`, `gg_alpha_cutoff`,
  `gg_color` set in the Blender script, `glb_material_properties`; passed only when the downloaded exporter accepts
  them): KHR_materials_unlit, `alphaMode` / `alphaCutoff`, a sampler per filter and wrap pair, flat colours linear,
  a material missing from the MTL ("untextured") white (`flat_colors`; Blender would make it grey). three's GLTFLoader
  loads them as MeshBasicMaterials. A lit scene's GLB materials stay Blender's (PBR, OPAQUE, double-sided, one linear
  mipmapped repeat sampler): their consumers light them their own way.
- Track textures (NFS2 TRK, NFS3 / NFS4 FRD): polygons pick the image of the track QFS by SHPI index, and the names
  repeat (NFS2 SE TR060.QFS has 16 `CLIF` images): mesh names `<block>__<texture>` carry the file name the image gets
  in `textures/` (`shpi_texture_names` = `ShpiArchiveSerializer.export_file_names`: `CLIF`, `CLIF0` .. `CLIF14`),
  never the raw alias; an index past the archive gets `<index:04>`. Image names may hold `_` (NFS2 SE TR08 `B_GU`,
  `FUT_0`; NFS3 TRK004 `H_30`): the GUI and nfs-web take a mesh's texture after its last `__` (`meshTextureName`,
  nfs-three-lib), else after its last `_` (TNFS, NFS5, NFS6, NFS HP2 PS2 names, whose textures hold none). NFS4's indexes skip the `<mirrored>` copies.
  NFS2 UVs come from the COL textures_map `alignment` bit field as nfs2sen.exe computes them (`nfs2_texture_uvs`:
  mirror, then turn, Tex_OrientCorners 0x475164). Animated textures (`flags.animated`, `animation_frames` / `animation_delay`) are exported
  with their first frame only.
