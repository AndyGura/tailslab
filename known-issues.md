# Known issues of the 3D editors

Issues found while doing the items of `todo.md` (a temporary file of the same task): what an item left undone, what
is not verified in the game, what looks inconsistent. Tick one when it is fixed or verified.

## Tracks

### Every game

- [ ] The area's lines (chunk outline, the road point's row, verge / barrier posts) and the overlays are 1 px lines
  (WebGL draws no wider ones): thin on a large screen
- [x] The "Open lanes" strip looks different in the NFS2 (checkboxes) and NFS4 (numbered toggles) area panels: one
  shared widget (`TrackLaneStripComponent`, NFS5 too)
- [ ] The free camera's drag-to-look and WASD while hovering are flipped options of gg-web-engine's
  `FreeCameraController` (`setupInput`, `updateCameraKeys` in `track-map.block-ui.component.ts`, marked TODO): to
  become options of the engine (`../gg-web-engine/todo.md`)
- [ ] nfs-web does not use the nfs-three-lib track entities yet (`TrackMapEntity` and the games' ones): it needs a GLB
  `TrackChunkSource` for its gg-web-engine export

### TNFS

- [ ] The strip texture ids of the terrain chunk panel are numbers only: no thumbnails of the FAM bitmaps

### NFS4

- [ ] The glows are drawn with the depth test (no z write), taken as the default of the game's renderer (the z test of
  d3da.dll's state for flags 0x81 is not traced): a light just behind its lamp's polygon shows no glow

### NFSMW world

- [ ] A moved section or object leaves what the game reads elsewhere as it is: the collision (0x3b801), camera ground
  (0x34159), sound triggers (0x80036000), emitters and smackables of the stream file, the preculler grids (an
  object moved far may be culled where it now stands), the road network, the scenery overrides' places
- [ ] What the main views draw only: the road reflection, rear-view mirror and environment map views (slots 3, flags
  0x20 / 0x40), the light flares of the meshes' markers, the trees' wind sway (mesh flag 0x80), the shadow maps and
  the visual treatment are not drawn; world detail is 3 and shadow detail 0 (the baked shadow meshes) without a
  choice; objects shown by the scenery overrides at run time (flag 0x10: race barriers, smackables) stay hidden
- [ ] 491 of the 287,376 mesh references of the sceneries name meshes in no pack of the stream file (not drawn): not
  looked up in `GLOBAL/InGameA.bun`
- [ ] The sky is the viewer's: the game's SKYDOME / SKY_SPECULAR are drawn by its sky code (no scenery model), not
  traced; SKYDOME_XENON (world detail 3) is drawn as an object
- [ ] The object panel shows the instance's rotation only as the selection's RX / RY / RZ (the 2.13 fixed point
  values not listed); the streaming record's run time slots are left out of the section panel
- [x] NFSU2's location bundles (`TRACKS/L4R<x>.BUN`) still open in the track export (`NfsuTrackBundleSerializer`):
  they open in the world editor (`Nfsu2LocationBundle`, `NFSU2_WORLD_ADAPTER`)
- [ ] One process exports the world's meshes and textures as the sections are first shown (parallel export not done)
- [ ] The prop editor's NFSU / NFSU2 / NFSMW meshes are OBJ files, without vertex alpha: a part blended by it (NFSMW's
  College terrain, alpha 0) shows opaque there, not in the world editor

### NFSU2 world

- [ ] A moved section or object leaves what the game reads elsewhere as it is: the ground topology (0x80034130),
  lights and flares (0x80135000 / 0x80135100), sound triggers, smackables, effects, the streamer barriers, the
  preculler grids, the roads of `ROUTES<location>/`
- [ ] The sky is the viewer's procedural night: the game's sky code draws SKYDOME with SKY_NIGHT_A / SUNRISE / SUNSET
  textures of `LOC4DYNTEX.BIN` through IDI_SKYMORPH_FX (0x60f690, 0x60faa0: which textures in free roam not traced)
- [ ] What the main view of free roam draws only: the reflections (slot 2, flags 0x20 / 0x40), the headlights'
  effects, the per-instance lighting of the world lights (`Lights_GatherAt` 0x48e3d0, mesh header flag 0x40), the
  light flares (0x80135100), the run-time fog and the overbright filter are not drawn; flag 0x10 objects (race
  barriers, smackables, the FREE_ROAM groups' spotlights and shop beams) stay hidden
- [x] Black patches of single parts in the macOS app, not reproduced since the exports run one at a time and write
  whole files (the GUI's calls run in threads of their own); the cause is not confirmed: the exported files of a session
  showing one were exact. A texture or mesh failing to load is logged as an error (the GUI log)
- [x] Black holes in the roads seen from above: the visible lists leave out the sections a car on the section's roads
  does not see; the viewer loads the drivable sections within 100 m too (`BLACKBOX_NEAR_SECTIONS`)
- [ ] Some freeway decks are dark (TRN_CN_ROADA_CHOP_G6 / G12 of G26, G32: vertex colours about 11 / 255, vertex alpha
  5): the stored colours x 2 x texel, as IDI_WORLDREFLECT_FX; whether the game lifts them (fog, the world lights,
  overbright) is not verified in the game
- [ ] The animated plane meshes ANM_JumboPlane_* (flag 0x10) have vertices of no known size: not exported

### NFS5

- [ ] The lights (effect parts of type 2) show as icons only: how Porsche.exe draws them with their `flare.dat` flare
  (texture, colours, sizes, blink times) is not traced (0x450de0 queues them by distance, 0x466b60); `flare.dat` is not
  parsed
- [ ] The sound sources are not played: the sound table their `sound` index picks (0x657310) and its bank are not
  traced; `inner_distance` and `unk0` / `unk1` of an `AUDIO_ELEMENT` are not traced
- [ ] The race's scene objects (the finish banners `FNSH` of `<track>_fstart.scn` / `_bstart.scn`) are in the whole
  export's `track_layout.json` but not in the editor's: no "Race objects" switch for NFS5
- [ ] A terrain edit leaves `<track>.edg` (the wall edges the collision reads) as it is: walls stay where the old
  faces were
- [ ] The other elements of the `.scn` files (GEOM, TRIGGER, CAMERA, PARTICLE) are kept as text, not typed or edited
  (the start and finish triggers, the cameras)
