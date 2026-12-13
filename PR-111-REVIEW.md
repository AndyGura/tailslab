# Review of PR #111 "complete rework of 3d editors"

Branch `improve-3d-editors` at `a07a81e`, compared with `main` at `c31652a`: 253 commits, 709 files,
+114k / -20k lines (about +100k / -8k without `frontend/dist` and the generated `resources/*.md`).

## Summary

- **Tests:** both CI suites pass on the branch. Backend `python -m unittest`: 1508 tests OK (13 skipped).
  Frontend Karma (ChromeHeadless): 749 of 749 OK.
- **Findings:** 128 in total. 11 high, 27 medium, 88 low, 2 that already exist on `main`.
- **Fixes:** see "Fix report" at the end: the commit of each finding and what to check with real game files.
- **Coverage:** every changed source file was reviewed, hunk by hunk: about 92k changed lines in 442 files of
  `actions/`, `api/`, `library/`, `resources/`, `serializers/` and `frontend/src/` (components, services,
  `nfs-three-lib`), in nine parts of about 11k lines each, after four first passes by area. Only generated files
  (`resources/*.md`, `frontend/dist`) and stylesheets were skipped; specs were checked for wrong or skipped tests,
  not line by line. Findings were found by reading the code; the ones marked "unconfirmed" or "speculative" need a
  check against a real file before fixing. Some were checked on samples (H8) or in the code (H2, L30, M16, M19).
- **PR hygiene:** the PR has no description. With 253 commits it would help to list the main changes (new editor
  shell, spatial edits, track shading for every game, single-instance launcher, linked files panel) and the
  manual checks done.

## How to read this

- **Severity** is what happens to the user: **High** means wrong data is written into game files, or an export
  or the whole GUI is broken. **Medium** means a feature misbehaves, a race shows stale or wrong data, or wrong data
  is saved only in a less common case (an edit that resizes a record, a new record). **Low** means an edge case, a UX glitch or a broken repo rule.
- **Priority**: **P1** fix before merging. **P2** fix soon, can be a follow-up. **P3** fix when convenient.
- Every finding names the file and line on the branch, what goes wrong, and a suggested fix.

---

## High severity

### H1. Moving an NFS4 global knockable object also moves an unrelated collision reference (P1)
`resources/eac/maps/nfs4_spatial.py:541`

`_move_object` reads `read_data['blocks'][0]['xobj'][header['index']]` and shifts its `pt` by the same delta.
For a type-4 object in `g0` / `g1`, `b` is None. The code only checks that the index is in range, not that this
reference sits at the object's old position. The NFS3 version (`_xobj_move`) checks
`_near(refs[k]['position'], old, 0.01)` first.

- **What goes wrong:** take a global object whose `index` is 3. Moving it also moves block 0's `xobj[3]`, which
  belongs to another object, so that object's collision is displaced in the game. The saved file is wrong and
  nothing warns about it.
- **Fix:** skip the reference update for global objects, or update a reference only when it is at the object's old
  `pt`, as NFS3 does.

### H2. Full NFS4 and NFS2 track exports write MTL texture paths that don't exist (P1)
`serializers/maps.py:4261` (`Nfs4FrdMapSerializer.serialize`) and `TrkMapSerializer.serialize`

Materials are named with `@` tokens: `0012@w`, `0012@a4x6`, `0012@s15x1024` and lanes `lin3@l` for NFS4
(`nfs4_polygon_material` / `nfs4_lane_material`), and `<tex>@a<frames>x<delay>` for NFS2 animated textures. Both
serializers keep `track_map_scene`'s default `lambda x: f'textures/{x}.png'`, which keeps the token in the file name.
The FRD serializer already strips it (`maps.py:3500`, `material_texture(x)`).

- **What goes wrong:** `terrain.mtl` points to `textures/0012@w.png` and `textures/lin3@l.png`, but only
  `textures/0012.png` and `textures/lin3.png` are written. In Blender, the `.blend` / `.glb` and other OBJ viewers,
  those meshes have no texture.
- **Fix:** in both serializers set
  `map_scene.mtl_texture_path_func = lambda x: f'textures/{material_texture(x)}.png'`. Add a test that every MTL
  `map_Kd` path exists after a full export.

### H3. NFSU / NFSU2 meshes: after one dropped face, every later triangle gets the wrong material (P1)
`resources/blackbox/geometries/nfsu.py:1342` (`_NfsuSolidLayout`)

The layout drops faces that index past the vertex count. Then it numbers the remaining triangles 0..n-1 and matches
them with the materials' `indices_offset // 3` ranges, which count the unfiltered faces chunk.

- **What goes wrong:** say material 1 starts at face 100 and one earlier face was dropped. Face 100 becomes
  triangle 99 and gets material 0. The polygon panel (`nfsu_solid_polygon_properties`) shows the wrong texture, flags
  and effect. Worse, `material_records` used by `nfsu_solid_position_values` picks the wrong records, so a vertex
  move refits the wrong material's bounding box. That writes wrong data into the file.
- **Fix:** keep each face's original index (enumerate the face list, then filter) and look the material up by it.

### H4. An NFSU sprint with its start near the first route point stacks the grid cars on top of each other (P2)
`resources/blackbox/maps/nfsu_race.py:313`

`RouteLines.of` only keeps the start `rules.min_open_start` after the first point, and that is 0 for NFSU
(`NFSU_LINE_RULES`). `route_markers.grid` asks for `spline.at(start - back)`, which clamps to 0 on an open route.

- **What goes wrong:** use the route action "start" on route point 0 of an 11xx sprint. ForwardStartingPosition
  markers 0/4, 1/5, 2/6 and 3/7 get the same x and y, and cars spawn inside each other in the game. NFS HP2 PS2 has
  the same problem on a short point-to-point route: its start becomes min(65, length / 4), but its grid needs 62.5 m.
  A finish kept closer to the end than the grid's length does the same to the backward grid.
- **Fix:** on an open route, keep the start at least the grid's length after the first point (NFSU:
  `GRID_FIRST_ROW + GRID_ROW_SPACING`; PS2: `GRID_FIRST + 7 * GRID_SPACING`). Keep the finish that far before the
  end, or refuse such a start with a message.

### H5. Switching the edit kind during a gizmo drag writes the move to handles of the other kind (P1)
`frontend/src/app/components/editor/common/spatial-edit/spatial-edit.controller.ts:402`; hosts
`model-editor.component.ts:1134`, `track-map.block-ui.component.ts:2234`

`setKind` only calls `gizmo.detach()`, so TransformControls stays `dragging`. On pointer-up `commit()` calls
`host.commit(moves)`, and both hosts send the moves under the kind active *now*. The `this.kind !== start.kind`
check runs only after the backend write. `selection$` also keeps the old kind's handles, so a value typed in the
selection panel goes to the new kind too.

- **What goes wrong:** drag vertex 5 of an FCE car, press the dummy-mode key while holding the button, release.
  Dummy 5 moves to the vertex's position and is saved with no warning.
- **Fix:** pass the moves' kind (`moveStart.kind`) to `SpatialEditHost.commit` and use it, or drop the commit when
  the kind changed. End the drag properly in `setKind` and clear the selection.

### H6. Vertex record layouts are cached by object identity only, so a move after a Data-tab edit or import writes at stale offsets (P1)
`library/spatial_edit.py:724` (`VertexRecordSpatialEditable._layout`), used by `resources/eac/geometries/nfs6.py:432`
(EAGL), NFSU mesh descriptors and NFS HP2 PS2 VIF meshes

The cache key is `id(read_data)`. A Data-tab edit, an import or an undo that changes record arrays, vertex counts,
strides or VIF bytes in place keeps the same dict, so `record_paths` and byte offsets stay as they were. The CRP
cache checks a signature and `ChangeExecutor.revision`; this one checks neither.

- **What goes wrong:** import an OBJ into a car.o (or change a section's vertex count) and drag a vertex without
  reopening the file. `BytesAt` patches land in the wrong record or in a neighbouring mesh's index data, and the
  saved file is corrupted.
- **Fix:** add `ChangeExecutor.revision` or a signature of the mesh table to the key.

### H7. A spatial edit unpins its files before the change is in the history, so the edited tree can be dropped (P2)
`library/spatial_edit.py:1033` (`apply_spatial_moves`), also `:1048` (`apply_spatial_action`), `:1080`
(`apply_mesh_normals`)

`changes.release()` in `finally` unpins the held files before `resource_api` appends the bundle
(`_append_bundle` -> `append_changes` -> `_pin_unsaved_files`). In between, the edited files are neither held nor
unsaved.

- **What goes wrong:** a world move changes a stream file or location bundle with no tab. Another pywebview thread
  calls `require_file` and `_evict_files_cache` drops the edited tree. The history has the change, but the edit is
  gone from the cache, so save or undo works on a tree re-read from disk.
- **Fix:** release only after `append_changes`, or pin the unsaved files before releasing.

### H8. Changing the faces of an animated NFS5 car level deletes its other frames' normals (P1)
`serializers/misc/nfs5_car_import.py:1098` (`_LevelBuilder.replace_parts`), `:574` (`update_level`)

`replace_parts` removes every `NormalPart` of the level whatever its `animation_index`, and adds back only frame 0's
(line 1162). When an article's `rt` changes, `update_level` turns only frame 0's normals. Confirmed on
`test/samples/356b.crp`: 498 `NormalPart`s with `animation_index > 0` (Cabrio top, driver's arms).

- **What goes wrong:** add a face to `Cabrio_a13_LOD1_ai0` and import. The CRP is written with only the frame-0
  normals, so the top's animation frames are lit with missing normals in Porsche.exe.
- **Fix:** rebuild a `NormalPart` for every frame in `old_frames`, and turn the frame normals through a new `rt` too.

### H9. A re-encoded compressed texture that grows shifts the data of other packs in the same file (P2, unconfirmed)
`serializers/misc/pack_textures.py:223`

When a re-encoded NFSU2 / NFSMW compressed texture (or an NFSU car pack texture) is longer than its slot, the data
chunk grows by `shift` and only this pack's entries are moved. `NfsuStreamEntry` / `NfsuTextureLocation` offsets are
absolute, so a later pack in the same file then points `shift` bytes too early.

- **What goes wrong:** in a bundle with two compressed texture packs, editing a texture of the first with a bigger
  image makes every texture of the second unreadable, in the game and in `nfsu_texture_blob`.
- **Fix:** update the absolute offsets of every later pack in the file, or refuse a growth that moves data of other
  chunks. Check first whether any game file holds more than one such pack.

### H10. NFS2 slice edits can be written into the previously picked COL (P2)
`frontend/src/app/components/editor/eac/track-map.block-ui/nfs2-track-area/nfs2-track-area.component.ts:166`
(`findCol`), also `:197` (`loadAiFiles`)

`findCol` compares `resourceId` once, before its sequential awaits, has no load token, and assigns `colId` /
`collisionIndex` at the end. `loadAiFiles` has the same gap for the speeds and lanes files.

- **What goes wrong:** pick TR01.COL, then quickly TR02.COL. TR01's lookup finishes last, so every value typed in
  the slice section is written into TR01.COL. The same race can send `setAiLane` edits into the `.QPL` instead of the
  `.QAL`.
- **Fix:** a load token checked after every await, as `loadSlice` has.

### H11. Shared format blocks keep per-call resource ids, which other threads overwrite (P2)
`resources/eac/maps/nfs5_spatial.py:277` (`self._resource_id`), `resources/eac/maps/nfs6.py:221`,
`resources/eac/geometries/nfs6.py:444` (`self._mesh_resource_id`), `library/spatial_edit.py:190`
(`track_linked_resource` sets `block.track_id`)

One block instance serves every item of an archive and every file of its type, and pywebview runs calls on several
threads. A spatial call for another resource can overwrite the field between the set and the read.

- **What goes wrong:** two EAGL models of one VIV, or two NFS6 compartments or tracks sharing a linked file, are open
  in tabs. A request for one runs during a move of the other, and the move's floor or linked-file values are taken
  from the wrong resource and written as one undoable change.
- **Fix:** pass the resource id down as an argument or through a context variable, not on the block.

---

## Medium severity

### M1. A file opened because an edit changed it can show its data without that edit (P1)
`frontend/src/app/services/changes.service.ts:307`

`appendChanges` starts `onFeUpdate` and then calls `applied()` without awaiting it. `applied()` emits
`filesToOpen$`, and `MainService.openForChange` calls `open_file`. The code comment assumes the backend runs calls in
order, but pywebview runs each JS API call on its own thread.

- **What goes wrong:** on macOS and Windows, edit a value shown in the track or world viewer that lives in another
  file with no open tab, such as a handle with `resource_id` in a stream file. `open_file` can return before the
  change is applied, so the new tab shows the old value. Later edits there record the wrong `oldValue`, which breaks
  undo.
- **Fix:** await `onFeUpdate` before emitting `filesToOpen$` or calling `openFile`.

### M2. Closing a second window leaves the first one unreachable for "open file" (P2)
`actions/single_instance.py:102`

A launch without a file always starts its own window, and `serve_gui_instance` overwrites `gui_instance.json` with
that window's port and pid. When that window closes, `stop()` deletes the file because the pid matches.

- **What goes wrong:** window A runs. The user starts TailsLab without a file (window B), then closes B. Opening a
  file from the file manager or with `run.py some.FSH` finds no instance file and starts a third window instead of
  opening a tab in A.
- **Fix:** don't overwrite a file that names a live instance, or write the previous contents back on `stop()`.

### M3. One stuck connection blocks the single-instance server, and a slow hand-over opens the file twice (P2)
`actions/single_instance.py:74`

The serve loop handles one connection at a time, and `listener.accept()` runs the authkey handshake with no
timeout. `hand_over_to_running_gui` stops waiting after 2 s but leaves its thread running.

- **What goes wrong:** a local process that connects and sends nothing blocks `accept()` forever, so every later
  launch waits 2 s and opens a new window. If the GUI is busy and answers after 2 s, the launcher has already started
  a second window and the running GUI opens the file as well. The same file is then open for editing in two windows,
  and the last one to save wins.
- **Fix:** put a socket timeout on accept and recv, or handle each connection in its own thread. Count a hand-over
  as failed only once the connection is closed, or cancel it before starting a new window.

### M4. NFS3: changing a record's type in the Data view makes its handles, and the FRD chunk export, raise KeyError (P2)
`resources/eac/maps/nfs3_spatial.py:396`; also `FrdSpatialEditable._xobj_position`, `FrdMapSerializer._xobj_prop`
and `_chunk_props` in `serializers/maps.py`

When the type changes, the position data no longer matches it. `_prop_points` reads `position['frames']` or
`position['position']`, and `_xobj_position` reads `data['pt_ref']` or `data['animdata']` after a `cross_type`
change.

- **What goes wrong:** change a `props_7` record of an NFS3 COL from static to animated, then open the COL props
  edit mode. No handles appear, because `spatial_handles` raises. The same `cross_type` change on an XOBJ breaks the
  FRD prop handles and the chunk export.
- **Fix:** skip records whose position data doesn't fit their type, as NFS2 does (`_position_fits_type` in
  `nfs2_spatial.py`, and the check in `_prop_records`).

### M5. NFS3 / NFS4: picking another HRZ, Tr.ini or sky file can keep the old fog and sky (P2)
`serializers/maps.py:3478` (`FrdMapSerializer._write_shading_files`) and `Nfs4FrdMapSerializer.serialize_chunks`

The cache keys `_NFS3_SHADING_WRITTEN` / `_NFS4_SHADING_WRITTEN` are only (data state, id, SFX.FSH path). Picking a
linked file changes none of them.

- **What goes wrong:** pick a different `sky.qfs` or `Tr.ini` in the linked files panel without editing data. The
  next `serialize_chunks` returns the cached `track_shading.json` and sky layers of the previous files. (If picking a
  linked file already makes the GUI drop the export folder, this can't happen. Worth checking.)
- **Fix:** add the `.path(id)` of `NFS3_TRACK_HORIZON` / `NFS3_TRACK_SKY` / `NFS3_TRACK_TEXTURES` and
  `NFS4_TRACK_INI` / `NFS4_TRACK_SKY` to the key, as the NFS2 version does (which itself misses the COL, M13).

### M6. Track viewer: an edit's chunk refresh can apply an old layout after a newer load replaced the map (P2)
`frontend/src/app/components/editor/eac/track-map.block-ui/track-map.block-ui.component.ts:1712`

`refreshChangedChunks` checks `map !== this.map` only after `serializeChunks`. It then awaits `adapter.loadLayout`
and `refreshRaceObjects`, and calls `applyLayout`, `updateArea`, `refreshOverlays` and `loadPreview` and moves chunk
nodes without checking again. It doesn't use `loadToken` either.

- **What goes wrong:** edit a track, then pick another linked file while the refresh's layout fetch is running.
  `onLinkedFilesChanged` builds a new map, then the old refresh resumes and applies the old layout. The minimap,
  spline points and area show stale data, and the new map's chunks move to old positions.
- **Fix:** check `map !== this.map` (or a load token) after every await, before changing any state.

### M7. "Edit texture" doesn't select the texture when the texture pack is the file's root block (P2)
`frontend/src/app/components/editor/blackbox/texture-pack.block-ui/texture-pack.block-ui.component.ts:113`

`reveal()` checks `id.startsWith(this.resourceId + '/')`. A file id is followed by `__`, not `/`.

- **What goes wrong:** for a standalone TPK (NFSU car `TEXTURES.BIN`, `TRACKS/TEXnnnnTRACK.BIN`), a 3D editor
  reveals `.../TEXTURES.BIN__<path>` and the tab opens on the first texture instead of the one asked for.
- **Fix:** use `isIdWithin(id, this.resourceId)` and `idSuffix(this.resourceId, id)`, as the archive's
  `revealEntry` does.

### M8. After a GUI export, previews keep the preset's settings (P2)
`api/endpoints/serialization_api.py:76`, `serializers/base.py:49,56`

An export merges the selected preset's whole conversion config into `settings_patch` and calls
`serializer.patch_settings`. `patch_settings` does `self.settings.update(...)` on `ResourceSerializer.settings`, a
class-level dict that every serializer shares. So the preset stays in effect after the export, for every serializer.

- **Design note:** this sharing is on purpose (the docstring of `serialize_resource` and CLAUDE.md say a preview
  takes "the settings of the last serialization"). The finding is about what that means for previews after an export.
- **What goes wrong:** say a preset turns off textures or OBJ output, or changes the audio or font options. After one
  export with it, previews that send no patch (font viewer, EACS audio) are written with the preset's settings. So are
  previews that send only a few keys (`MODEL_PREVIEW_SETTINGS` sets 3). The viewers then miss the files they expect.
  An export that runs at the same time as a preview can also mix the two sets of settings.
- **Fix:** give each `serialize` call its own copy of the settings, for example a per-call settings object passed in
  or set on the instance, instead of mutating the shared dict. Or put the shared dict back after the export.

### M9. Undo can crash after a file is opened in a tab because of an edit (P1)
`frontend/src/app/services/changes.service.ts:256` (`syncState`)

`syncState` replaces the whole local history with the backend's copy and isn't serialized against `appendChanges`
or `onAppendChanges$`. This PR calls it from `openForChange`, `closeTab`, `openArgFile$` and `forceReload`. If a
drag's `on_append_changes` reaches the page before the `get_changes` answer, `_localRevision` ends up as
`_changes.length + 1`, and the next Undo throws a TypeError on `this.changes[_localRevision - 1]`.
**Fix:** start `syncState` with `await this.settled()` and run it through `track()`.

### M10. A track editor in a hidden tab still acts on keys, including Delete on route points (P1)
`track-map.block-ui.component.ts:2114`; same in `common/model-editor/model-editor.component.ts`

The window keydown handler checks `pointerOver`, not whether its tab is active. After "Edit texture" opens another
tab with the pointer still, Delete / Backspace / X runs `deleteRoutePoints` on the hidden track, and other keys
change its state and are swallowed for the visible tab.
**Fix:** return early when `this.tabContext && !this.tabContext.active$.value`.

### M11. "Save as race" can write the game file without the edit made just before it (P1)
`frontend/src/app/components/editor/eac/track-map.block-ui/track-route-panel/track-route-panel.component.ts:129`

`saveAsRace` calls `api.saveTrack` without `await changes.settled()`, which `MainService.saveResource` does.
**Fix:** await `settled()` before `trackSlots` / `saveTrack` (and in the route actions of `run()`).

### M12. Values typed in the 3D editors' compact fields aren't checked, so the file can't be saved (P1)
`frontend/src/app/components/editor/common/compact-fields/compact-fields.component.ts:120`

`setNumber` ignores `min_value` / `max_value` and validators, and rounds only when `value_interval` is an integer.
`setDegrees` wraps into [0, fullTurn), which overflows signed angles (NFS HP2 PS2 camera `pitch`, int16). Typing 300
into a uint8 field or 200° into a signed int16 angle is recorded, and Save then fails while packing until the edit is
undone. **Fix:** clamp with `numberRange(f.schema)` / `clampToRange`, round sub-byte integers, wrap signed angles into
[-fullTurn/2, fullTurn/2).

### M13. NFS2's shading cache key leaves out the COL (P2)
`serializers/maps.py:2667` (`TrkMapSerializer`)

M5 says the NFS2 key is right; it isn't fully. The key holds the texture, horizon and sky paths but not
`NFS2_TRACK_COL`, while `track_shading.json`'s `animations` and `slices` come from the COL. Picking another COL keeps
the old animations and slices. **Fix:** add `NFS2_TRACK_COL.path(id)`, or every entry of `self.linked_files`.

### M14. Prop model folders keep their name when their textures or shading change, so the viewer shows the old model (P2)
`serializers/maps.py:1892` (NFS2), `:3570` (NFS3), `:4367` (NFS4)

Folders are named by a digest of the prop data only, but the written OBJ / MTL also depend on the texture names and
the HRZ / Tr.ini shading. After picking another sky / HRZ or editing the texture table, the folder is overwritten
under the same name and the viewer's cache, keyed by folder, keeps the old model until restart.
**Fix:** put those inputs into the digest.

### M15. NFS5 track export reads only the first FSH of a track (P2)
`serializers/geometries.py:1805` (`CrpGeometrySerializer._load_track_textures`)

The old code read every FSH named by the track's TextPart2 entries. Now it loops over `[NFS5_TRACK_TEXTURES.path(id)]`,
which is one file. Meshes using a second archive's textures are exported untextured.
**Fix:** loop over every candidate (with the picked file in place of the first), or one `LinkedFile` per FSH.

### M16. New TNFS prop descriptions are written with the values of unused records (P2)
`resources/eac/maps/tnfs.py:209`

`resource_id_2` and `unk1` lost their programmatic values (`= resource_id`, 1.5) so files round-trip. A description
added in the GUI (`new_data`) now gets `resource_id_2 = 0` and `unk1 = 0`, the values of CL1's unused records, and
`unk0` (with `Eq(1.5)`) defaults to 0, so the file fails validation when it is read back.
**Fix:** defaults only for new records: `resource_id_2 = resource_id`, `unk0 = unk1 = 1.5`.

### M17. Black Box mesh locations and the NFSU2 car part table keep stale offsets, sizes, counts and padding (P2)
`resources/blackbox/geometries/nfsu.py:941` (`NfsuMeshLocation`), `NfsuStreamEntry` in `Nfsu2MeshLocations`,
`Chunk00134002` `unk_4` / `unk_5`; `resources/blackbox/nfsu_cars.py:977` (`Nfsu2CarParts`)

The offsets and sizes of sibling mesh chunks are plain integers, not `OffsetOf` / `SizeOf`. The part database
header's `num_parts` / `num_attributes` / `num_models` / `num_car_hashes` are plain integers, not `CountOf`, and
`Nfsu2CarParts` keeps its alignment padding as `chunk_rest()`. An edit that changes a mesh's length, or adds or
removes a part (14-byte records), saves stale values that the game reads. Round-trip tests pass because unedited files
are byte-identical. This also breaks the CLAUDE.md rule on count / offset / size fields.
**Fix:** field references for the counts, offsets and sizes; `Padding` to a 4-byte boundary.

### M18. Importing into a 4-bit NFS HP2 PS2 texture with a 1x1 mipmap crashes (P2)
`serializers/misc/pack_textures.py:327`

An unswizzled 4-bit level is packed with `reshape(-1, 2)`, which fails on an odd pixel count. A 64x64 texture with 6
mipmaps can't be imported at all. **Fix:** pad an odd level before packing.

### M19. NFSU2 vinyl layers share one colour array (P2)
`frontend/src/app/components/editor/blackbox/nfsu-bin-geometry.block-ui/nfsu-bin-geometry.block-ui.component.ts:302`

`defaultVinylColors()` returns `info.default_vinyl_colors` itself, and every layer gets it. Recolouring vinyl 1 also
recolours vinyl 2 and changes the defaults of the next vinyl picked. **Fix:** return a copy.

### M20. A remembered slider value is put back outside the slider's new range (P2)
`frontend/src/app/components/editor/common/model-editor/preview-control-values.ts:46`

`restore` checks options for radio and select controls, not min / max for sliders. On an NFS5 car, switching "Car
detail" to Low clamps the LOD to 3, then `restore` sets it back to 1, a level the race never uses.
**Fix:** skip or clamp a stored slider value outside [minValue, maxValue].

### M21. A palette colour picked just before the editor closes is lost (P2)
`frontend/src/app/components/editor/eac/palette.block-ui/palette.block-ui.component.ts:171`

The PR swapped `takeUntil(destroyed$), auditTime(150)` to `auditTime(150), takeUntil(destroyed$)`. Before, completion
flushed the pending value; now it is cancelled, so a colour picked within 150 ms of leaving the entry never becomes a
change. **Fix:** flush the last value in `ngOnDestroy`, or restore the old order here.

### M22. The lane toggles of the NFS2, NFS4 and NFS5 area panels show stale lanes (P2)
`frontend/src/app/components/editor/eac/track-map.block-ui/track-lane-strip/track-lane-strip.component.ts:28`

The strip is OnPush and none of its inputs change reference (`isOpen` is a readonly arrow function, the rest are
constants). After ] to the next slice, undo / redo, or (NFS2) a click, the strip keeps the old state, and a click
then XORs the real bits, doing the opposite of what the user saw. **Fix:** pass the lane bits as an input that changes
with the slice, or drop OnPush.

### M23. Closing a tab that is still loading crashes the "file opened" notice and leaves the file open in the backend (P2)
`frontend/src/app/services/main.service.ts:115` (`openFile`)

`openFile` returns `this.files.tab(id)!`, null if the tab was closed during the await. `openedForChange$` emits
`[null]`, `app.component` throws on `t.path`, and the backend keeps the file and its changes, reopening it on the next
page load. **Fix:** after the await, if the tab is gone, close the file in the backend and skip it.

### M24. A chunk being built is built again when the camera moves, and the second build leaks (P2)
`frontend/src/nfs-three-lib/track-map-entity.ts:457` (`loadChunk`)

The override never calls super and never uses the engine's `loadingNodes`, so a node whose export is still running is
queued again. The losing build is dropped without disposing its geometries and textures (NFS5 / NFS6 entities free
them only in `disposeChunk`). Panning back and forth leaks GPU memory and repeats backend exports.
**Fix:** track the node in `loadingNodes` (or override `prepareChunk`), dispose an unused build.

### M25. The first NFSU car opened can get a half-built mesh name table (P2)
`resources/blackbox/geometries/nfsu.py:1695` (`_nfsu_car_name_tails`)

The module-level dict is filled one entry at a time behind `if not _NFSU_CAR_NAME_TAILS`, with no lock. The model
editor sends two spatial requests at once, so the second thread can use a partial table. The layout cached from it
names parts wrongly until the file is reloaded. **Fix:** build into a local dict and assign once, or `functools.cache`.

### M26. An NFS5 import changes the settings of every other export while it runs (P2)
`serializers/misc/nfs5_car_import.py:1713`

Same root as M8: `import_nfs5_model` updates the shared `ResourceSerializer.settings` in place, then `clear()` and
`update(saved)`. A chunk request or export on another thread writes OBJ only, or raises KeyError between `clear()` and
`update()`. **Fix:** per-call settings, as for M8.

### M27. The global-object "Collision reference" panel edits another object's reference (P2)
`frontend/src/app/components/editor/eac/track-map.block-ui/nfs4-track.ts:285`, `nfs3-track.ts:177`

The frontend side of H1: `refBlock = entry.block ?? 0` shows `blocks/0/xobj/<index>` for a global NFS4 object (and
NFS3 falls back to block 0), so typing a new `pt` there moves an unrelated object's collision.
**Fix:** no reference panel for global objects, or only one whose `pt` matches.

---

## Low severity

### L1. NFS4 `sky.qfs` is missing from the linked files panel (P2)
`serializers/maps.py:3973`

`NFS4_TRACK_SKY` is read by `write_nfs4_race_sky`, but it isn't in `Nfs4FrdMapSerializer.linked_files`. NFS2 and
NFS3 list their sky files. So when a track's sky archive is missing or has another name, it can't be picked.
**Fix:** add it to `linked_files`.

### L2. The FAM palette lookup still reads the resource id by hand (P2)
`resources/eac/utils.py:113` (`determine_palette_for_8_bit_bitmap`)

The FAM branch uses `shpi_id[: shpi_id.rindex('children') - 1]` and `int(shpi_id.split('/')[-3])`. That breaks the
CLAUDE.md rule on resource ids. For a SHPI that is a direct FAM item (`X.FAM__children/0/item/data`), it gives the
malformed id `X.FAM_`, and the palette lookup raises. **Fix:** `parse_item_id(shpi_id)`, as the rest of the
function now does.

### L3. A refused route point insert fails silently, as an unhandled promise rejection (P3)
`track-map.block-ui.component.ts:1425` (`addRoutePoint`)

The `spatialAction(..., 'insert', ...)` call is awaited without try/catch, from a dblclick listener with no
`.catch`. `deleteRoutePoints` does catch its errors. **Fix:** catch the error and show or log it the same way.

### L4. A stale failing texture-pack load wipes the newer list (P3)
`texture-pack.block-ui.component.ts:152`

The `catch` of `load()` clears `textures` and `rows` and calls `select(null)` without the
`token !== this.loadToken` check that the success path has. **Fix:** return early from the catch when the load is
stale.

### L5. Circuit overlays and lane lines get an extra gap at the start/finish seam (P3)
`frontend/src/app/components/editor/eac/track-map.block-ui/track-slices.ts:58` (`keyedSliceRuns`)

A run closes only when it covers every slice. A run that crosses from the last slice to slice 0 is emitted as two
open lines, so the segment between them is never drawn. For example, a TNFS lane missing on slices 100-110 is drawn
without the last-to-first segment either. **Fix:** when `closed`, join the run still open at the end with the run
that starts at slice 0 for the same key.

### L6. NFS HP2 PC point-to-point routes: the camera at the last point looks back at the start (P3)
`frontend/src/app/components/editor/eac/track-map.block-ui/nfs6-track.ts:112`

Each point's heading is toward `points[(i + 1) % points.length]`, so the last point of an open route faces the
first one. **Fix:** when `!route.closed`, give the last point the heading of the segment before it.

### L7. TNFS Shift+[ / Shift+] keeps the offset within the chunk (P3)
`track-map.block-ui.component.ts:1201` (`stepChunk`)

The method is documented to go to the first road point of the next or previous chunk, but it calls
`stepArea(delta * perChunk)` from the current point. With point 5 selected, Shift+] selects point 9 instead of 8.
**Fix:** step from `Math.floor(area / perChunk) * perChunk`.

### L8. A skill names a file this PR deletes (P3)
`.claude/skills/nfs-resource-formats/SKILL.md:555`

It still points to `track-map-world.entity.ts`. That code is now in `frontend/src/nfs-three-lib/track-map-entity.ts`
and `obj-track-chunk-source.ts`. CLAUDE.md asks to keep the skills current. **Fix:** update the reference.

### L9. Undo and redo of a removed or added key leave `key: None` (P3)
`api/endpoints/resource_api.py:326` (`_diff_to_changes`), `ChangeExecutor`

A removed top-level key is recorded as a `set` to None, and applying it writes `parent[key] = None` instead of
deleting the key. Undoing a change that added a key does the same. A block that checks `'K' in data` or iterates the
keys can then write or show different data than before the edit. **Fix:** give added and removed keys their own
change kind that `_apply` / `_revert` turn into `del parent[key]`.

### L10. Undo or redo can switch to the wrong tab (P3)
`frontend/src/app/services/changes.service.ts:60` (`changeKey`)

A bundle's key is its timestamp plus its first sub-change id. When a tab closes, the backend's `forget_file` keeps
the other files' parts of a shared bundle (`{**change, 'changes': kept}`), so the first id changes and the
remembered origin tab no longer matches. Two bundles made in the same millisecond with the same first id also share
a key. **Fix:** give each change a unique id when it is made and keep it when `_without_file` rewrites a bundle.

### L11. The change log prints whole values of large edits (P3)
`library/changes_service.py:61-128`, and the new spatial edit prints (`✏️ {kind} move of ...`, normals)

Every applied or reverted change prints `R.repr` of its new or old value. For a NFS5 CRP article this prints dozens
of part records per edit (the backend test run prints screens of them). These lines go to stdout and the GUI log
(`~/nfs-resources-converter-logs.log`), so heavy editing grows the log quickly and buries real errors. The printing
code isn't new, but this PR makes edits much larger and more frequent. **Fix:** log through `logging` at debug level
and cut values to a short summary (type and length).

### Low findings from the full pass (P3 unless marked)

Each line: the problem, where, and the fix.

**Backend: formats, spatial edits, serializers**

- **L12.** `resources/blackbox/maps/nfs6_ps2_race.py:842`: "Save as track" finds `TEX<track>TRACK.BIN` /
  `TEX<track>LOCATION.BIN` by hand, so a texture pack picked in the linked files panel isn't copied (CLAUDE.md
  `LinkedFile` rule). Use `nfs6_ps2_track_textures` / `nfs6_ps2_location_textures` `.path(id)`. **P2**
- **L13.** `serializers/misc/nfs6_track.py:153`: `persist.viv` is found by hand; so are the NFSU2 / NFSMW shared part
  files (`serializers/misc/nfsu_car.py:801, 2012`). Make them `LinkedFile`s.
- **L14.** `serializers/geometries.py:2880` (`_track_collision_worlds`): the `.edg` is read by name, not through
  `NFS5_TRACK_WALL_EDGES.path(id)`, so a picked wall-edges file is ignored by the collision export. **P2**
- **L15.** `resources/blackbox/maps/nfsu_race.py:636` (`race_ground`): the ground cache is keyed by `id(polygons)`, so
  a Data-tab edit of ground polygons keeps old heights for route moves and saved markers. Key on the revision.
- **L16.** `resources/blackbox/geometries/nfsu.py:1304, 1317` and `geometries/nfs6_ps2.py:351`: the cached layouts copy
  textures, light materials, flags and draw groups, which go stale after a Data-tab edit (polygon panel and "Edit
  texture" show the old ones). Keep only topology in the layout.
- **L17.** `resources/blackbox/maps/nfsu_race.py:316` (`RouteLines.of`): on an open PS2 route the default finish is
  measured from the spline's extrapolated end, so it can land past the last route point.
- **L18.** `resources/blackbox/geometries/nfs6_ps2.py:227` (`position_fields`): a missing x offset raises TypeError; a
  missing y / z takes x's value, while `record_position` uses 0.0, so boxes and handles disagree.
- **L19.** `resources/eac/maps/nfs6_level.py:169`: `height(...shown) or height(...)` treats a floor at 0.0 as missing
  and snaps to a hidden compartment's floor. Test for `None`.
- **L20.** `resources/eac/maps/nfs6_race.py:799`: on an open route shorter than about 117 m the grid is placed past the
  finish line. Clamp the front first or refuse such a route.
- **L21.** `resources/eac/geometries/nfs5.py:1641` (`CrpMeshSpatialEditable._level_values`): planes are registered for
  the level's first vt part only, and bounds use the level-0 `rt` while the vertex uses the level's own, so a move of
  a second vt part or a per-level `rt` instance updates the wrong planes / bounds.
- **L22.** `resources/eac/maps/nfs5_spatial.py:465, 514`: wall edges are compared with an instanced article's local
  positions, so the wrong wall edges move or stay. Transform by the instance's `rt` first.
- **L23.** `resources/eac/maps/nfs5.py:570` (`_scn_elements`): `%d` takes the whole word (fscanf stops at a non-digit),
  and one bad element drops every later one.
- **L24.** `resources/eac/maps/nfs4.py:676`: every `[track glows]` section is merged; the game reads the first one.
- **L25.** `resources/eac/ini.py:357` (`IniLookup.items`): keys differing only in case all return the first one's
  value, and editing the second writes the first.
- **L26.** `resources/eac/nfs5_ini.py:242`: the image-rules pattern `file\d+\..+` also matches `file<N>.details`.
- **L27.** `resources/eac/maps/nfs3_spatial.py:248` and the NFS4 light / sound kinds: a click without a real move adds
  an undo step and marks the file unsaved. Skip values equal to the stored ones.
- **L28.** `serializers/archives.py:429` (`BigfArchiveSerializer.exported_resource`): it counts names of items that
  failed to export, `serialize` doesn't, so a duplicate name maps to the wrong file.
- **L29.** `serializers/bitmaps.py:501` (`nfsu_texture_pack_textures`): an uncompressed located blob ignores the
  info's data offset, so textures may be cut at the wrong place (unconfirmed).
- **L30.** `serializers/maps.py:4565` (`_nfs6_export_prop_models`): `model_id.split("-")[1]` gives `o` for
  `barrel-o-<digest>`, so every NFS HP2 PC prop mesh is named `o_<i>_<texture>`. Use `rsplit('-', 1)[0]` or pass the
  model name. **P2**
- **L31.** `serializers/maps.py:5655` (`nfs6_ps2_world_key`): called with the COMP wrapper and with the inner bundle,
  so its one-slot cache keeps evicting itself and the bundle fingerprint is computed twice per edit.
- **L32.** `serializers/blackbox_world.py:264`: `_TEXTURE_CACHE` gains a full copy of a pack's decoded textures on
  every save and is never pruned (hundreds of MB per save). Keep one entry per path. **P2**
- **L33.** `serializers/blackbox_world.py:491`: `world_objects.json` (and the other ONCE_FILES) are rewritten only on
  file changes on disk, so an unsaved change of an instance's model leaves wrong names in the outliner.
- **L34.** `serializers/blackbox_world.py:284`: `_Fingerprints` duplicates `_LazyFingerprints` in `serializers/maps.py`.
- **L35.** `serializers/geometries.py:1242` (`crp_car_texture_page_sources`): a `.tpg` section without `tpage` becomes
  page -1. Skip it.
- **L36.** `serializers/geometries.py:3854` (`NfsuSolidSerializer`): `model.json` object keys don't use the
  `object_suffix` or runtime-swapped texture that `nfsu_meshes_export` uses, so those meshes get default shading.
- **L37.** `serializers/geometries.py:2997` and `serializers/misc/nfsu_car.py:1229`, `:1119`: `np.linalg.inv` /
  `solve` on a singular matrix (a placeholder template, emitter keys at repeated times) aborts the whole export.
- **L38.** `serializers/maps.py:5689` (`Nfs6Ps2TrackChunks.load_textures`): meshes and sceneries of linked bundles
  may be collected again on each reload (speculative).
- **L39.** `serializers/misc/nfs5_car_import.py:653`: an article without a `glares` key in `geometry_extra.json` loses
  all its glares; every other key is skipped when missing. **P2**
- **L40.** `serializers/misc/nfs5_car_import.py:732`: any text is written as a material's render method, even an
  unknown one or one longer than 15 characters, and reported as imported.
- **L41.** `serializers/misc/nfsu_car.py:623` (`nfsu_file_mesh_names`): keyed by mtime and size, but reads unsaved
  edits, so an edit of a shared part file in a tab isn't seen. Add `ChangeExecutor.revision`.
- **L42.** `serializers/misc/pack_textures.py:193, 197`: palette packed and swapped per colour in Python, against the
  CLAUDE.md rule to use `library/utils/colors.py` on whole arrays.
- **L43.** `library/utils/eac_horizon_to_spherical.py:810` (`_settings_text`): `require_file` isn't guarded, so a
  Tr.ini outside `/DATA/TRACKS/` or an HRZ that fails to parse drops `spherical.png` (it used to be read from disk).
- **L44.** `library/utils/eac_horizon_to_spherical.py:387`: in layers mode a sun drawn in front of the clouds is put in
  the sky layer, under the clouds.
- **L45.** `library/utils/eac_horizon_to_spherical.py:893`: `int(name[3:5])` without the `isdigit()` guard; the sky
  layers' cache key uses on-disk stamps, so unsaved edits of the sky QFS don't redraw the sky.
- **L46.** `library/spatial_edit.py:1221` (`_ValueChanges._apply_bytes`): overlapping `binary_delta` patches keep the
  order of their first appearance, so a redo can differ from the edit (rare).
- **L47.** `library/spatial_edit.py:1153` (`_ValueChanges.revert`): no `tree_edit()` / `LOAD_LOCK`, unlike apply.
- **L48.** `library/changes_service.py:271`: `unsaved_files()` / `unsaved_changes()` walk the whole history for every
  file after every edit, slowing long sessions with large mesh bundles.
- **L49.** `library/edit_warnings/blackbox.py:93`: instances are paired by index, so after one is deleted every later
  one is reported as moved.
- **L50.** `library/edit_warnings/nfs6.py:31`: `load_all(viv_data)` loads every compartment on each warning check and
  keeps it, defeating lazy loading.
- **L51.** `api/endpoints/serialization_api.py:123`: `serialize_chunks(refresh=True)` (and `pick_linked_file`) delete
  the whole preview folder while other threads may be writing chunks into it.
- **L52.** `actions/gui_editor_linux.py:139`: on Linux the handed-over file is pushed to Eel (gevent) from a plain OS
  thread, which can fail silently. Push from a greenlet.

**Frontend: model editor, track viewer, panels**

- **L53.** `common/model-editor/mesh-normals-panel/mesh-normals-panel.component.html:18`: clearing a normal
  component's input sets it to 0 on every selected vertex (`+''` is 0, not NaN).
- **L54.** `common/model-editor/model-editor.component.html:210`: a select whose value isn't one of its options (NFSU
  Paint, Vinyl colour, Window tint) can't be set to its first option. Add a placeholder option.
- **L55.** `blackbox/texture-pack.block-ui/texture-pack.block-ui.component.ts:189` (`select`): a late failure of an
  earlier texture clears the newly picked one and shows the old error.
- **L56.** `blackbox/nfs6-ps2-mesh.block-ui/...component.ts:51`, `NfsuSolidBlockUiComponent:44`,
  `NfsuBinGeometryBlockUiComponent:189`, `eac/orip-geometry.block-ui/...component.ts:139`: a reused component keeps
  the previous model's controls or texture names when the next one has no model.json or fails, and the controls drive
  a disposed controller. Reset them after `shown.start()`.
- **L57.** `common/linked-files/linked-files.component.ts:232` (`pick`): a pick finishing after the panel moved to
  another resource shows the old one's files; a refused pick leaves the select on the refused value.
- **L58.** `common/model-editor/model-editor.component.ts:1053`: `ensureDataPath(...)` has no catch, so a failed lazy
  load leaves an empty Fields section and an unhandled rejection.
- **L59.** `common/spatial-edit/spatial-edit.controller.ts:1246`: a selection made while a move is saving is replaced
  by the moved handles when the save returns.
- **L60.** `common/spatial-edit/spatial-selection-panel/...component.html:51`: the model editor's "To centre" tooltip
  says (M), but only the track viewer binds M.
- **L61.** `common/model-editor/polygon-properties/vertex-record-polygon-properties.ts:5`: mesh numbers sorted as
  strings ("10, 2, 9").
- **L62.** `eac/orip-geometry.block-ui/orip-polygon-properties/...component.ts:268`: ticking "Texture coordinates"
  before the bitmap loads (or after it failed) writes 0..1-texel UVs into the file. **P2**
- **L63.** `common/model-editor/polygon-properties/polygon-properties.ts:168`: a failed texture image never refreshes
  the panel, then shows as a broken 1x1 texture.
- **L64.** `eac/orip-geometry.block-ui/orip-geometry.block-ui.component.ts:111`: `isPsxCar` / `isCar` read the id with
  regexes on `__` (CLAUDE.md id rule), and `.CFM__` is case-sensitive, so `car.cfm` is treated as a prop.
- **L65.** `common/model-editor/viewer-sky.ts:67`: a rejected night-sky load is cached for the session.
- **L66.** `eac/track-map.block-ui/blackbox-world-object/...component.ts:128` and `polygon-properties.ts:147`: a refused
  edit leaves the typed value shown and an unhandled rejection. Catch and reload.
- **L67.** `eac/nfs5-career.block-ui/nfs5-career-base.ts:38`, `Nfs5CarsBlockUiComponent.loadParts`,
  `Nfs5CarPartsBlockUiComponent.loadCars`: no load token, so an older lookup can overwrite a newly picked file's names.
- **L68.** `eac/track-map.block-ui/nfs3-track-area/nfs3-track-area.component.ts:321` (`load`): reads `this.colId` in
  the loop and sets `colSlicesPath` / `sliceCount` without the token check, so a COL pick mid-load can point slices at
  the wrong extrablock.
- **L69.** `eac/track-map.block-ui/nfs4-linked.ts:140` (`formatNfs4Glow`): editing any value of a glow rounds its size
  to 2 decimals (3.125 becomes 3.13) in the ini.
- **L70.** `eac/track-map.block-ui/nfs4-track-source/...component.ts:302` (`play`): two quick clicks leave a sound that
  Stop can't stop.
- **L71.** `nfs3-track-area.component.ts:288`: `positionResource` / `blockResource` build a new object on every check,
  so compact-fields rebuilds each time and dev mode logs NG0100.
- **L72.** `eac/track-map.block-ui/blackbox-world.ts:58` (`fetchOnce`): a rejected fetch is cached and the map grows
  without bound.
- **L73.** `nfs3-track-area.component.ts:272` and `tnfs-track-area.component.ts:120`: a stale failed load clears the
  newer sound list / textures.
- **L74.** `eac/track-map.block-ui/track-map-adapters.ts:196`: `terrainAlphaTest`, `terrainVertexShading`,
  `textureAnimations` are dead adapter options.
- **L75.** `eac/track-map.block-ui/nfs2-track.ts:110`: the lane overlays comment sits on `nfs2AiLanesRaces`.
- **L76.** `eac/track-map.block-ui/blackbox-world.ts:384` (`blackBoxMeshKey`) and `services/changes.service.ts:84`
  (`isOfResource`): resource ids read with `__` by hand (CLAUDE.md id rule). Use `splitId` / `isIdWithin`.
- **L77.** `nfs5-track-sound.component.ts:123` and the other area / handle components: `id.startsWith(file.id)` in
  place of `isIdWithin`, so a file whose id starts with another's triggers needless reloads.
- **L78.** `services/api/base-api-delegate.ts:158`: the `spatialAction` doc comment sits on `spatialTextures`.
- **L79.** `library/archive.block-ui/archive.block-ui.component.ts:400`: `MainService.reveal$` is never cleared, so a
  resource revealed once is selected again when the file is reopened much later.

**Frontend: nfs-three-lib**

- **L80.** `fce-car-lights.ts:773` (`updateBeam`): beam vertices are written in `onBeforeRender`, after three.js
  uploaded them, so beams lag a frame and a second camera overwrites the first one's beam.
- **L81.** `blackbox-world-map-entity.ts:1169, 1209, 1616`: uses `this.track.lod$?` / `lodLevels$?`, so a host that
  doesn't pass them (nfs-web) gets no LOD choices and `lod$.next()` does nothing.
- **L82.** `blackbox-world-map-entity.ts:1462` (`loadSky`): the mirrored material clones of the sky are never
  disposed; each world load leaks one per part.
- **L83.** `nfs6-track-shading.ts:117`: a missing texture binds three's empty texture (black or discarded, not white
  as the comment says), and a microcode reading more textures than given fails to compile. Bind a 1x1 white texture.
- **L84.** `nfs5-track-shading.ts:13`: `blend_mode` and `two_pass` are exported but never read; additive parts are
  drawn alpha-blended.
- **L85.** `nfsu-mesh-controller.ts:97` (`nfsuScrollOffset` type 2): the step count is multiplied by speed, not by
  `step`, so stepped scrolling runs at the wrong rate (or the comment is wrong).
- **L86.** `nfs6-ps2-car-mesh-controller.ts:1233` and `nfsu-mesh-controller.ts` `frameTexture`: `copy.then(...)` has
  no catch, and the animation frames' original textures are never disposed.
- **L87.** `nfs6-car-mesh-controller.ts:1136`: glow flashes keyed by glow index, shared between groups, so turning on
  one group resets another's flashing; the cop glow's basis is NaN when looking straight down.
- **L88.** `nfs5-car-mesh-controller.ts:2229`: the glare shader divides by `nfs5GlareLengths.x` with no guard for 0.

---

## Already on `main` (not introduced by this PR)

### E1. The archive's duplicate-name badge stays after the duplicate is removed (P3)
`frontend/src/app/components/editor/library/archive.block-ui/archive.block-ui.component.ts:634`

`duplicateAliases` is cached by the `children` array reference, but `array_remove` / `array_insert` change that
array in place (`splice` in ChangesService), so the cache is never rebuilt. **Fix:** reset `duplicateAliasesKey` in
`invalidateEntries` / `onExternalChanges`.

### E2. NFSU / NFSU2 texture index: the export and the polygon panel disagree (P3)
`serializers/geometries.py:5270` (`nfsu_geometry_meshes`)

The branch documents `NfsuMeshMaterial.texture_index` as "NFSU reads the low byte", and
`nfsu_solid_polygon_properties` masks it with `& 0xFF`. The export still compares the full 32-bit value with the
texture count, so a material with non-zero upper bytes is exported untextured while the panel shows a texture.
**Fix:** mask with `& 0xFF` in `nfsu_geometry_meshes` too, or confirm no file sets the upper bytes.

---

## Checked and fine

- No hand-written choice functions were added where `MagicDispatchBlock` fits. No unit test reads `games/`. No new
  `localStorage` use. The new lambda-computed lengths are not count, offset or size header fields.
- The new `@gg-web-engine/three` imports in `nfs-three-lib` agree with the updated CLAUDE.md convention and the
  library's README.

---

## Fix report (2026-12-13)

Every finding was fixed on `improve-3d-editors` except H9; L27 and L29 were checked and are not bugs. One commit per
finding or group of related findings. After the fixes: backend `python -m unittest` 1529 tests OK (13 skipped),
frontend Karma 752 of 752 OK, `ng build` compiles. New tests cover most backend fixes and the frontend helpers.

### What to check with real game files

These fixes were tested on the samples in `test/samples/` only, or not at all where no sample exists:

1. **Round-trip of the games** (`NFS_GAMES_ROUNDTRIP=1`, `test/resources/test_games_directory.py`): no extension
   may lose passed files. M17 changes how NFSU / NFSU2 / NFSMW geometry packs and the NFSU2 / NFSMW `GLOBALB.BUN`
   part database are written, and E2 / M18 / L42 change NFSU and NFS HP2 PS2 texture and mesh paths.
2. **H9** (skipped): find a file with more than one compressed texture pack and test it as described below.
3. **M17** and **L21**: edit (not only round-trip) the files named below and compare with the game.
4. **L84** and **L85** change how the game is drawn, from the comments rather than the executables: compare with
   the game or the executables.
5. `run.py convert` of `games/` before and after: outputs should differ only where the table says.

### By finding

| Finding | Commit | Status | To check with real files |
|---|---|---|---|
| H1, M27 | 4f0a13f | Fixed |  |
| H2 | 8858a63 | Fixed | Export NFS2 and NFS4 tracks with lanes, repeated, scrolled or animated materials; the MTL `map_Kd` must name the right PNG. |
| H3 | a2e6076 | Fixed | NFSU / NFSU2 meshes with a face left out (degenerate or skipped): each triangle keeps its material, compared with the game. |
| H4 | efff317 | Fixed | NFSU and NFS HP2 PS2 open (sprint / drag) races: the grids keep their room before the start and after the finish. |
| H5, L59 | a99c6c8 | Fixed |  |
| H6, L16 | 3ab18b2 | Fixed | EAGL / NFSU / NFS HP2 PS2 models: move vertices after a Data tab edit, an import or an undo; save and round-trip. |
| H7 | e02569d | Fixed | Spatial edits of a world touching more files than `file_cache_size` holds (NFSU2 / NFSMW sections and stream files): save, read back. |
| H8 | ac0f660 | Fixed | NFS5 car import: a level made again or turned by a new `rt` keeps the normals of its animation frames (damage / morphs). |
| H9 | none | Skipped | Unconfirmed. Find a file with more than one compressed texture pack (NFSU2 / NFSMW streams, NFSU car packs), grow a texture of the first pack, save, check the second pack's textures still read. |
| H10 | f9d1bf3 | Fixed |  |
| H11 | f9519c1 | Fixed |  |
| M1, M9, M23 | ebe6df9, 7d49ffb (spec) | Fixed |  |
| M2, M3 | e2cdc1a | Fixed |  |
| M4 | c34ef46 | Fixed | NFS3 tracks: change only the type of an xobj or COL prop record; the track still exports, that record has no handle. |
| M5, M13 | 9cc20cf | Fixed | NFS2 / NFS3 / NFS4: pick another COL / texture file in the linked files panel; the shading files are written again. |
| M6 | 0794c5a | Fixed |  |
| M7 | 145b9b3 | Fixed |  |
| M8, M26 | 4f16e5d | Fixed |  |
| M10 | 13f1069 | Fixed |  |
| M11 | 4414008, 5aa2b8e (spec) | Fixed |  |
| M12 | ea0762a | Fixed |  |
| M14 | ed38b0b | Fixed | NFS2 / NFS3 / NFS4 track props: a prop model folder changes name when its textures or shading change. |
| M15 | 9e776c3 | Fixed | NFS5 tracks naming several FSH files: every one is read, the picked one in place of the first. |
| M16 | 2a3bacb | Fixed | TNFS FAM: add a new model prop description; check it in the game and that it reads back. |
| M17 | e7cbc08 | Fixed, partly unverified | Needs real files: (1) NFSU / NFSU2 / NFSMW geometry packs whose chunks move after an edit (a mesh grown): mesh locations must point at the moved chunks; (2) NFSU2 / NFSMW `GLOBALB.BUN` part database: the header counts written from the table lengths and the 4-byte padding. The round-trip of the games must stay byte-exact for unedited files. |
| M18 | a99c734 | Fixed | NFS HP2 PS2 4-bit textures with an odd pixel count (1x1 mipmaps): import and save. |
| M19 | 33aff60 | Fixed |  |
| M20 | 2c21335 | Fixed |  |
| M21 | 77277f5 | Fixed |  |
| M22 | a1fba92 | Fixed |  |
| M24 | cab40b0 | Fixed |  |
| M25 | 550a309 | Fixed |  |
| L1 | 9a2eca6 | Fixed |  |
| L2 | aca8656 | Fixed |  |
| L3 | af57f5c | Fixed |  |
| L4 | 8190b7b | Fixed |  |
| L5 | 6b24a69 | Fixed, behaviour change | Around a circuit, a lane or overlay crossing the start / finish line is now one line. |
| L6 | 5434cbc | Fixed |  |
| L7 | a64a9a9 | Fixed |  |
| L8 | 930ecca | Fixed |  |
| L9 | 6a438cb | Fixed |  |
| L10 | f4a22c0 | Fixed |  |
| L11 | dd59830 | Fixed |  |
| L12 | 14fc4d2 | Fixed | NFS HP2 PS2 "Save as track": the copied texture packs are the ones the linked files panel reads. |
| L13 | d781fef | Fixed for persist.viv | NFS HP2 PC: `persist.viv` is now a linked file ("Location models"). The NFSU2 / NFSMW shared part files are still found by hand: they lie in the linked cars folder, so they were left. |
| L14 | dcc210f | Fixed |  |
| L15 | 4ad9b5c | Fixed |  |
| L17 | 6516cfa | Fixed |  |
| L18 | 80f3601 | Fixed |  |
| L19 | f05e89d | Fixed | NFS HP2 PC props over a floor at height 0.0. |
| L20 | 89f2ff4 | Fixed |  |
| L21 | eee2e1b | Fixed, partly unverified | NFS5 CRP models: only a vertex of the level's first vt part updates the culling planes and spheres. The per-level `rt` part of the finding was not changed: check a CRP whose levels have their own `rt` (move a vertex, compare the bounds with the game's). |
| L22 | 92bcfbd | Fixed | NFS5 tracks: move a vertex of an instanced article; the wall edges at the instance's place follow. |
| L23 | f42486a | Fixed | NFS5 `.scn` files: every element still read. |
| L24 | 26ae7d6 | Fixed | NFS4 `Tr.ini` files with several `[track glows]` sections. |
| L25 | fc11096 | Fixed |  |
| L26 | 348a32d | Fixed |  |
| L27 | none | Not a bug | A move to the handle's own position already makes no change (`_ValueChanges` skips equal values), checked for NFS3 objects and NFS4 lights / sounds. |
| L28 | 081cb5e | Fixed |  |
| L29 | none | Not a bug | An uncompressed located blob falls back to the data chunk with absolute placements. Worth one look on a real NFSU texture pack with uncompressed located textures. |
| L30 | ea55d8e | Fixed |  |
| L31 | 032e710 | Fixed |  |
| L32 | 4149424 | Fixed |  |
| L33 | 2e33ecf | Fixed |  |
| L34 | 4c0b1af | Fixed |  |
| L35 | 552605a | Fixed |  |
| L36 | fc012d3 | Fixed |  |
| L37 | 37b7b80 | Fixed | NFS5 track scenes and NFSU car effects with a singular template or keys at repeated times export. |
| L38 | 0f1b40c | Fixed | NFS HP2 PS2 tracks: pick another texture pack twice; meshes and sceneries are not doubled. |
| L39, L40 | 6943c0b | Fixed |  |
| L41 | b8a8b3f | Fixed |  |
| L42 | 76c472a | Fixed | NFSU / NFSU2 palettized texture import (vinyls): the palette bytes stay B, G, R, A. |
| L43, L44, L45 | 46a0c8a | Fixed | NFS3 / NFS4 skies: a sun drawn in front of the clouds (`INFRONT` / `inFront=1`) shows through the cloud layer of the sky layers export; a `Tr.ini` outside a track folder still gives `spherical.png`. |
| L46, L47 | 3337d02 | Fixed |  |
| L48 | ec99eb5 | Fixed |  |
| L49 | 72243ce | Fixed |  |
| L50 | 84b1d19 | Fixed |  |
| L51 | ae17100 | Fixed |  |
| L52 | 6c24e93 | Fixed | Linux only: open a file in the running GUI from the file manager. |
| L53 | 03a150a | Fixed |  |
| L54 | 18dc317 | Fixed |  |
| L55 | ce59571 | Fixed |  |
| L56 | dbeb38f | Fixed |  |
| L57 | 5a664ea | Fixed |  |
| L58 | d0da811 | Fixed |  |
| L60 | c4ecbe6 | Fixed | M now moves the selection to its centre in the model editor too. |
| L61 | d1e383c | Fixed |  |
| L62, L63 | 2b1de90 | Fixed |  |
| L64 | 66b9bcc | Fixed |  |
| L65 | 73cc712 | Fixed |  |
| L66 | 56ef0cb | Fixed |  |
| L67 | 29fa30e | Fixed |  |
| L68 | 4acdd14 | Fixed |  |
| L69 | 6a5b3e0 | Fixed |  |
| L70 | 0876dc3 | Fixed |  |
| L71 | cf32ceb | Fixed |  |
| L72 | 5779620 | Fixed |  |
| L73 | fb080df | Fixed |  |
| L74 | 8a6d400 | Fixed |  |
| L75 | 0b8fb71 | Fixed |  |
| L76 | 91dbcb1 | Fixed |  |
| L77 | 8cba6ef | Fixed |  |
| L78 | 4b3f4eb | Fixed |  |
| L79 | 06ac618 | Fixed |  |
| L80 | 3e325d7 | Fixed | NFS3 / NFS4 car headlight beams, seen with two cameras (the viewport and a second view). |
| L81 | 359e148 | Fixed |  |
| L82 | d776b3e | Fixed |  |
| L83 | 2a14377 | Fixed | NFS HP2 PC tracks: parts whose render method lacks a texture draw white. |
| L84 | 14eec93 | Fixed, behaviour change | NFS5 tracks: alpha-blended materials use their blend mode (1 additive, 2 ZERO / INVSRCALPHA, 3 DESTCOLOR / ZERO). Compare with the game, mainly lights and shadows. `two_pass` is still drawn once. |
| L85 | bc6cef5 | Fixed, behaviour change | NFSU stepped scrolling (type 2): the offset is now the fraction of (time rounded down to the step) x speed, as the field's description says (speed per second). Check against Speed1.exe 0x40f3d0: if the game multiplies the step count by the speed, revert this commit. |
| L86 | 5e7b08a | Fixed |  |
| L87 | 94b7952 | Fixed |  |
| L88 | ebd0268 | Fixed |  |
| E1 | a78f76d | Fixed |  |
| E2 | def9109 | Fixed | NFSU / NFSU2 meshes: the export masks the material's texture index to its low byte. Check that no file needs the upper bytes. |
