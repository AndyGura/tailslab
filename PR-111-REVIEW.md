# Review of PR #111 "complete rework of 3d editors"

Branch `improve-3d-editors` at `a07a81e`, compared with `main` at `c31652a`: 253 commits, 709 files,
+114k / -20k lines (about +100k / -8k without `frontend/dist` and the generated `resources/*.md`).

## Summary

- **Tests:** both CI suites pass on the branch. Backend `python -m unittest`: 1508 tests OK (13 skipped).
  Frontend Karma (ChromeHeadless): 749 of 749 OK.
- **Findings:** 25 in total. 4 high, 8 medium, 11 low, 2 that already exist on `main`.
- **Coverage:** the review was split into four passes:
  1. backend core, API, launcher and change history
  2. per-game formats, track serializers and spatial edits
  3. Angular 3D editors and `nfs-three-lib`
  4. geometries, Black Box, NFS HP2 PC / NFSU / NFSU2 / NFSMW / NFS HP2 PS2

  The diff is too large to audit line by line. The biggest Angular components and parts of `serializers/geometries.py`
  were read by sampling, so they may still hold bugs.
- **PR hygiene:** the PR has no description. With 253 commits it would help to list the main changes (new editor
  shell, spatial edits, track shading for every game, single-instance launcher, linked files panel) and the
  manual checks done.

## How to read this

- **Severity** is what happens to the user: **High** means wrong data is written into game files, or an export
  or the whole GUI is broken. **Medium** means a feature misbehaves or a race shows stale or wrong data, and nothing
  is corrupted. **Low** means an edge case, a UX glitch or a broken repo rule.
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
  `NFS4_TRACK_INI` / `NFS4_TRACK_SKY` to the key, as the NFS2 version does.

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
