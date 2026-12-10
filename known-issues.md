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
- [ ] NFSU2's location bundles (`TRACKS/L4R<x>.BUN`) still open in the track export (`NfsuTrackBundleSerializer`)
- [ ] One process exports the world's meshes and textures as the sections are first shown (parallel export not done)
- [ ] The prop editor's NFSU / NFSU2 / NFSMW meshes are OBJ files, without vertex alpha: a part blended by it (NFSMW's
  College terrain, alpha 0) shows opaque there, not in the world editor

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
