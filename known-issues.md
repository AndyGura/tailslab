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
