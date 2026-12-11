# Code review: PR #111 "complete rework of 3d editors" (`improve-3d-editors`)

Base: `c31652af` (merge base with `main`) → `HEAD` `2bde109f`. 91 commits, 464 non-generated files, ~85k lines added.
Not reviewed: generated output (`frontend/dist`, `resources/*.md`, `game_files_*.txt`), samples and images.

Every finding gives:
- **Severity:** high, medium or low.
- **Verdict:** CONFIRMED means proven by a probe script or a test run. PLAUSIBLE means traced by reading the code only.
- **Defect, failure scenario and fix.**

Probe scripts: `/private/tmp/claude-501/-Users-andy-Development-nfs-resources-converter/a9a47259-9738-4948-b7f9-d0d53a69ce64/scratchpad/`.

## Areas

138 findings in all.

| # | Area | Findings |
|---|---|---|
| 1 | NFS5 car import (commits `b2d7933d`, `2bde109f`): `serializers/misc/nfs5_car_import.py`, `resources/eac/nfs5_ini.py`, `resources/eac/ini.py`, CRP layout of `resources/eac/geometries/nfs5.py` | 24 |
| 2 | Backend core + GUI services: `library/`, `api/`, `actions/`, `run.py`, frontend `services/`, `app.component` | 8 |
| 3 | `resources/blackbox/` | 12 |
| 4 | `resources/eac/`, `resources/common/` | 19 |
| 5 | EAC serializers: `serializers/geometries.py`, `maps.py`, `bitmaps.py`, `serializers/misc/*` (non Black Box) | 13 |
| 6 | Black Box serializers: `nfsu_car.py`, `blackbox_world*.py`, `nfs6_ps2_world.py`, `nfsmw_attributes.py`, `blackbox_textures.py` | 12 |
| 7 | Track viewer: `frontend/.../eac/track-map.block-ui/` | 14 |
| 8 | `frontend/src/nfs-three-lib/` | 20 |
| 9 | Shared editors and block UIs: `frontend/.../editor/common/`, `eac/` (non track), `blackbox/`, `library/` | 16 |

## Fix first (high severity)

- **3.1 Round-trip regression (FIXED):** every NFSU `TRACKB*.lzc` fails to read (`.LZC` 119/119 → 88/119), and saving after opening the NFSU light chunks writes a broken bundle. The committed `game_files_stats.txt` would catch it in `NFS_GAMES_ROUNDTRIP=1`.
- **2.1 Bytes edits break the GUI (FIXED):** after an NFS HP2 PC terrain move or an EAGL vertex edit, the data tree holds a `bytearray` that can't be sent to the GUI. The linked tabs fail to open, reload / reopen fail, and the backend history drifts from the GUI's, so a later edit reverts the wrong change.
- **3.2 NFSU world save crashes (FIXED):** after a section or object move that grows a cull-tree box, saving `STREAML1RA.BUN` raises.
- **6.1 NFSU2 L4RR (FIXED):** the world editor can't open it (`KeyError: 'overrides'`).
- **4.1 NFS5 walls (FIXED):** a prop move drags the collision wall edges of the terrain under it.
- **1.1 / 1.2 / 1.3 NFS5 car import:**
  - one material parameter edit overwrites the material's other parameters (1.1 FIXED);
  - two added glares make the import fail (1.2 FIXED);
  - the layout cache shows stale triangles after an undo (1.3 FIXED).
- **7.1 / 9.1 3D worlds never disposed (FIXED):** the track viewer and the model editor keep rendering after their tab or entry is closed. After about 16 editors, the browser drops WebGL contexts and open viewers go blank.
- **9.2 NFS2 GEO car controller leaks (FIXED):** each edit leaves a controller with a permanent 64 Hz timer running.

Next: the medium terrain-crack findings (4.2–4.4, one shared root cause in 4.18; FIXED), the NFS HP2 PC route walk (4.5, 4.6), and stale exports after a Linked files pick (6.3 FIXED, 4.8 FIXED, 7.3).

## 1. NFS5 car import

1. **`serializers/misc/nfs5_car_import.py:802`** — high — CONFIRMED
   - **Defect:** `_set_layer_param` finds a reflection layer's parameter by its value, not by the layer's key. It overwrites every 4-byte parameter of the material that holds the same value.
   - **Failure scenario:** in `356b.crp`, every CarExtEnv material has four float parameters with one value (e.g. `[0.5, 0.5, 0.5, 0.5]`), and specular and skyMap are always equal. Setting `nfs5Car.materials[1].specular.param = 0.75` and importing writes 0.75 into all four: re-exported, `skyMap.param` is 0.75 too, though it was never edited. When the old value is 0.0 (an unbound layer), any unrelated 0.0 parameter is overwritten.
   - **Fix:** find the parameter by `method['keys'].index(<layer key>)`, as `nfs5_car_material` does.
   - **FIXED:** the import sets the parameters of the layer's keys (`nfs5_layer_parameter_keys`, shared with `nfs5_car_material`; `nfs5_set_material_float`); test `test_a_layer_parameter_changes_that_layer_only`.

2. **`serializers/misc/nfs5_car_import.py:676`** — high — CONFIRMED
   - **Defect:** adding two or more glares to one article makes the import fail. The second copy's place is looked up from the first copy, which is not in `old_positions`, so it falls back to `0 + 1` and the offset written is negative.
   - **Failure scenario:** append two entries to an article's `nfs5Car` glares and import. `lay_out_parts` computes `offset = 1 + shift - 16*chunk` < 0, and the import raises `IntegerOutOfRangeException [/parts/4121] offset = -69503 does not fit 4-bytes unsigned integer`.
   - **Fix:** look up a new copy's place from the original part it was copied from, or lay new parts out after the last old one.
   - **FIXED:** every added glare copies the article's last glare and takes the place after its data; test `test_glares_added_to_an_article`.

3. **`resources/eac/geometries/nfs5.py:1535`** — high — CONFIRMED
   - **Defect:** the `_layout` cache signature covers only part kinds and `vt` lengths. A revision that changes the triangle index tables, `pr` `num_data` or the `n$` records in place keeps the old `_CrpMeshLayout` (polygons, planes, uv_users).
   - **Failure scenario:** import a level whose faces changed but whose vertex and part counts did not (a flipped quad diagonal on a small LOD), then undo. The undo changes the parts in place and the signature matches, so the model editor shows the imported triangles and `n$` mapping over the restored data. A probe that swapped two `index_table` entries and bumped `ChangeExecutor.revision` got stale polygons from `mesh_polygons`.
   - **Fix:** add `index_table`, `num_data` and the row offsets to the signature, or drop the cache on any revision change.
   - **FIXED:** the signature (`_CrpMeshLayout.signature`) holds the parts' levels, names and the `pr` parts' counts, primitives, info rows and index tables; test `test_triangles_follow_triangle_parts_changed_in_place`.

4. **`serializers/geometries.py:1582`** — medium — PLAUSIBLE
   - **Defect:** two parsers and two sources disagree on the same files. The export (and through it the import's "fresh" baseline and `page_sources`) reads `.tpg` and `packages.ini` from disk with `ConfigParser`. The import writes them into the typed `Nfs5TexturePages` / `Nfs5StripePackages` data in memory with Porsche.exe's rules.
   - **Failure scenario:** after a header, style or page import, the `.tpg` tab has unsaved changes, but the preview re-export and the next import's baseline read the old file from disk. The edit does not show, and later diffs compare against stale values. This breaks the linked-files rule that a file open in a tab is read with its unsaved changes. The parsers also differ: `ConfigParser` lowercases keys, lets the last key win, merges duplicate sections and defaults the packages count to 0. Porsche.exe is case-sensitive, lets the first key win and defaults the count to 1. Game `.tpg` files have duplicate sections (356b / 914 / 930 / 993).
   - **Fix:** read both files through `require_resource` of the typed blocks.
   - **FIXED:** the export reads both through `require_resource` of the linked file (the tab's data), its keys looked up with Porsche.exe's rules (`IniLookup` over `parse_porsche_ini`, a missing package count 1); tests `test_other_files_are_read_with_their_unsaved_changes`, `test_tpg_and_packages_read_as_porsche_exe_reads_them`.

5. **`serializers/misc/nfs5_car_import.py:1380`** — medium — PLAUSIBLE
   - **Defect:** `import_pages` counts a texel as changed when any RGBA channel differs, and then copies all four channels. A page saved without alpha overwrites the paint-band codes the export keeps in alpha.
   - **Failure scenario:** edit `page_0.png` in an editor that drops alpha (or saves RGB, or premultiplies) and import. Every paint-band texel (alpha ≠ 255) counts as changed and gets alpha 255 in the CRP and global FSH images, so the car loses its paint bands in game.
   - **Fix:** keep the old alpha when the imported page has none or alpha is uniformly 255, or compare RGB and alpha separately.
   - **FIXED:** a page or FSH image saved without alpha, or with every texel opaque where the export's is not, changes the colours only (`_alpha_edited`, for `import_pages` and `import_folder`); tests `test_page_saved_without_alpha_keeps_the_paint_bands`, `test_image_saved_without_alpha_keeps_the_paint_bands`.

6. **`serializers/misc/nfs5_car_import.py:779`** — medium — CONFIRMED (measured)
   - **Defect:** `lay_out_parts` moves every data position by `shift = 16 × (parts added or removed)`. `CrpGeometry.write` decides 4 KB alignment from `(header + offset) % 4096`, so data that was page-aligned is no longer written on a 4 KB boundary.
   - **Failure scenario:** deleting one face of Body LOD1 (a rebuilt level: 4545 → 4542 parts, shift = −48) leaves 27 of 38 page-aligned part data aligned.
   - **Fix:** recompute the alignment padding after the shift, so data that started on a 4 KB boundary starts on one again.
   - **FIXED:** `lay_out_parts` moves the data's places by whole 4 KB pages when the chunks grow and keeps them when they shrink (`CRP_PAGE`), so every place read at a boundary stays one; test `test_data_at_4_kb_boundaries_stays_there` (parts removed and added).

7. **`serializers/misc/nfs5_car_import.py:1101`** — medium — PLAUSIBLE
   - **Defect:** a rebuilt `pr` part copies its info byte `unk0` from the template, and `template()` can return a `pr` part of another level. The game's info byte encodes the level (`3 | lod << 3`, +0x80: 11 / 19 / 27 / 35…).
   - **Failure scenario:** give LOD1 faces a material only LOD2 uses. The new LOD1 `pr` part gets `unk0 = 19` (LOD2's) instead of 11, a pattern that appears in no game file.
   - **Fix:** set the level bits from the level being built.
   - **FIXED:** a new level part takes its template's info byte with the level in bits 3..6 (`_LEVEL_BITS`; all 48 game car and front-end CRPs have every level part so); test `test_parts_made_again_have_the_level_in_their_info_byte`.

8. **`serializers/misc/nfs5_car_import.py:1061`** — medium — PLAUSIBLE
   - **Defect:** when a level's `rt` changed in the same import that rebuilds it, the new positions are local to the new `rt` while `old_base` (the nearest-vertex search) is local to the old one.
   - **Failure scenario:** move an article's pivot (transforms) and change its faces in one import. Nearest matches are off by the pivot offset, so animation frames, dents and damage zones are copied from the wrong old vertices.
   - **Fix:** bring both sets into the same space (world, or the new `rt`) before matching.
   - **FIXED:** `replace_parts` turns the level as it was (vertices, frames, dents) into the new `rt`'s space before the nearest search; test `test_level_made_again_with_a_new_pivot_matches_its_vertices_where_they_were` (Steer1 LOD1, 260 vertices).

9. **`serializers/misc/nfs5_car_import.py:1010`** — medium — PLAUSIBLE
   - **Defect:** for corners without OBJ normals, `_LevelBuilder.normals` averages only the triangles of the copy's own `pr` part. Copies of one vertex in different parts (made when the 256-vertex window overflows) get different normals.
   - **Failure scenario:** rebuild a large level from an OBJ without `vn`. Vertices on `pr` part boundaries show visible shading seams on the body.
   - **Fix:** average normals per OBJ vertex over the whole level before splitting into parts.
   - **FIXED:** a vertex without an OBJ normal takes the mean of its key's triangles over the level, one for all its copies; test `test_level_made_again_without_normals_has_one_normal_a_place` (a closed tube whose last triangles copy the first row).

10. **`serializers/misc/nfs5_car_import.py:651`** — low — PLAUSIBLE
    - **Defect:** `import_articles` reports "transforms" as changed, but `import_obj` applies `rt` changes only for levels in `self.levels` (levels that produced meshes).
    - **Failure scenario:** edit the transforms of an article level with no triangles. The report says `Articles: X #n (transforms)`, but the `rt` part is unchanged.
    - **Fix:** apply `rt` changes for every level, or report only what was written.

11. **`serializers/geometries.py:1549`** — low — PLAUSIBLE
    - **Defect:** `CrpGeometrySerializer.ui` carries `settings_patch {'geometry__save_obj': True}`. `BlockActionsComponent` applies it on every GUI export, and the track override only sets `reversible: false`.
    - **Failure scenario:** a track CRP exported from the GUI with a preset that has OBJ off still writes the OBJ, costing extra time and disk space for a large track.
    - **Fix:** clear the patch in the track override, or give the car its own `ui`.

12. **`api/endpoints/resource_api.py:320`** — medium — PLAUSIBLE
    - **Defect:** the new "keys differ, set the whole dict" branch also fires at the root. It then emits a `set` whose id is the bare resource or file id, which `ChangeExecutor` resolves through `split_last_id_part` to (directory, file name).
    - **Failure scenario:** an importer that returns a root dict with keys different from the loaded data produces a change that undo or redo cannot apply, because `require_resource` is called on the folder. The old per-key walk did not crash.
    - **Fix:** never emit a whole-dict `set` at the root; walk the keys there.

13. **`api/endpoints/resource_api.py:341`** — medium — PLAUSIBLE (the bug is already on `main`; the branch edits the function around it)
    - **Defect:** `for oi, ni in enumerate(zip(o, n)): if oi != ni` compares an index with a tuple, so every item counts as changed.
    - **Failure scenario:** any equal-length list of primitives (`index_table`, `unk_floats`, bands) becomes one whole-list `set` even when one item changed. The change payloads for undo and the websocket get larger.
    - **Fix:** `for i, (oi, ni) in enumerate(zip(o, n)):`.

14. **`serializers/misc/nfs5_car_import.py:883`** — low (efficiency) — PLAUSIBLE
    - **Defect:** `face_material` rebuilds a `Counter` over the whole object (or every face of the model) for each face.
    - **Failure scenario:** rebuilding a ~5000-face body after `nfs5Materials` stops fitting runs `Counter(own.face_materials)` 5000 times (~25M steps). Faces moved to another texture scan the whole model per face.
    - **Fix:** count once per object / texture.

15. **`serializers/misc/nfs5_car_import.py:1684`** — low (efficiency) — PLAUSIBLE
    - **Defect:** `import_nfs5_model` runs the full export (all meshes, PNG pages, page layers), and then `fresh_levels` runs `_build_article_meshes` over the whole model a second time.
    - **Failure scenario:** every import builds every mesh of the car twice.
    - **Fix:** keep the meshes the `serialize` call built.

16. **`resources/eac/geometries/nfs5.py:1620`** — low (efficiency) — PLAUSIBLE
    - **Defect:** `_level_values` compares every `n$` record with zero for each moved vertex, and recomputes the bounding sphere over all vertices whenever a vertex leaves it.
    - **Failure scenario:** dragging or scaling N vertices outward costs O(N × planes) + O(N × V) in Python per drag step. The model editor slows down on body levels with thousands of vertices.
    - **Fix:** index the planes per vertex once, and grow the sphere incrementally.

17. **`serializers/misc/nfs5_car_import.py:331`** — low (duplication) — PLAUSIBLE
    - **Defect:** `vertex_zones` re-implements `nfs5_damage_zones` (`serializers/misc/nfs5_car_model.py:316`) line for line.
    - **Failure scenario:** the two copies of the `zd` decoding can drift apart.
    - **Fix:** import `nfs5_damage_zones`.

18. **`serializers/misc/nfs5_car_import.py:95`** — low (duplication) — PLAUSIBLE
    - **Defect:** a new `_f32` is added here and another in `resources/eac/geometries/nfs5.py:611`, though `library/spatial_edit.py:820` `float32` already exists. The `(c - a) × (b - a)` cross product is also duplicated between `crp_triangle_plane` and `_LevelBuilder.normals`.
    - **Fix:** reuse `float32` and one cross-product helper.

19. **`serializers/misc/nfs5_car_import.py:1663`** — low — PLAUSIBLE
    - **Defect:** `'assets'` is hard-coded instead of `NFS5_MODEL_TEXTURES_FOLDER`. The component also passes `'assets'` to `ModelPreviewExport`, which is already its default.
    - **Failure scenario:** renaming the folder constant silently breaks the "holds no export" check.
    - **Fix:** use the constant in both places.

20. **`serializers/geometries.py:1363`** — low (docs) — PLAUSIBLE
    - **Defect:** the `LinkedFile` descriptions still say `textures/specular/` (line 1363) and `textures/glare/<name>.png` (line 1371), and the `nfs5_car_import` module docstring says `textures/`. Car exports now write to `assets/`.
    - **Failure scenario:** the GUI's linked-files panel and the docs send users to folders the export no longer writes.
    - **Fix:** say `assets/`.

21. **`test/serializers/test_nfs5_car_import.py:423`** — low (convention) — PLAUSIBLE
    - **Defect:** `ids = {c['id'].split('__')[0] for c in bundle['changes']}` splits resource ids by hand. CLAUDE.md: "read them with `split_id` / … never by splitting `__` by hand".
    - **Fix:** `split_id(c['id'])[0]`.

22. **`serializers/misc/nfs5_car_import.py:1203`** — medium (Windows) — PLAUSIBLE
    - **Defect:** `read_extra` opens `geometry_extra.json` with no encoding, so Windows uses its platform default (cp1252).
    - **Failure scenario:** a UTF-8 extra JSON with non-ASCII text (an article renamed with an umlaut) is decoded wrongly, or raises, on Windows.
    - **Fix:** `encoding='utf-8'`.

23. **`resources/eac/nfs5_ini.py:251`** — medium — PLAUSIBLE
    - **Defect:** the `image_rules` section group has `new_name=None`, so `IniFile.render` names an item added in the GUI `[section<i>]`.
    - **Failure scenario:** adding an image rule in the `.tpg` editor writes a `[section3]` header that Porsche.exe never reads as a `file<N>.<image>` rule.
    - **Fix:** give the group a `new_name` producing a `file<N>.<image>` name, or don't allow adding there.

24. **`resources/eac/ini.py:95`** — low (design) — PLAUSIBLE
    - **Defect:** `IniSectionText` ties "first key line wins" to `case_sensitive` (`IniKey(first_line_wins=self.case_sensitive)`), mixing two separate parser properties.
    - **Failure scenario:** a future parser that is case-sensitive but lets the last line win (or the reverse) silently gets the wrong value line.
    - **Fix:** pass the rule explicitly from the parser.

## 2. Backend core and GUI services

Checked and found fine:
- `ChangesService` history (`forget_file`, `_truncate`, `is_unsaved` / `unsaved_files`), the single-instance hand-over, file drops, `confirm_close`, the tab restore order;
- `_binary_delta`, `LinkedFile` picking, `write_game_file` / `copy_game_file`;
- the new loader detections against other games' files, and the PS2 swizzle round trip.

The API / library tests run pass (26). Finding 1 was rechecked by reading. The reviewer also called `_diff_to_changes` fine, but finding 1.13 above stands: the `enumerate(zip(...))` comparison is wrong, though already on `main`.

1. **`library/spatial_edit.py:945`** (`_ValueChanges._apply_bytes`) with **`serializers/misc/json_utils.py:15`** (`convert_bytes`) — high — CONFIRMED (real NFS HP2 PC files; rechecked)
   - **FIXED:** the data holds bytes after every edit (`BytesEdits` in `library/changes_service.py`: a bytearray only during one change, used by `_ValueChanges` and `ChangeExecutor`), `convert_bytes` takes bytearray / memoryview too, and `append_changes` undoes a change it can't send and restores the history; tests `TestBytesEditsReachTheGui` (`test/api/test_changes.py`), `TestValueChanges` / `TestConvertBytes` (`test/library/test_spatial_edit.py`).
   - **Defect:** a `BytesAt` edit turns the bytes field into a `bytearray` in the data tree. `convert_bytes` handles only `bytes`, so the `bytearray` reaches pywebview's `json.dumps`, which fails with "Object of type bytearray is not JSON serializable".
   - **Failure scenario (a):** an NFS HP2 PC `aipaths.dat` Terrain move rewrites `comp01.viv` (mesh.sim) and `comp01.o` with `BytesAt`. The GUI then opens their tabs, `open_file` fails, and the frontend removes the tab (probe `probe_nfs6_floor.py`, Parkland, vertex 0/0).
   - **The same on any EAGL model:** after a vertex or normal edit, the next `open_file` / `load_lazy_part` / `retrieve_value` fails (probe `probe_bytearray.py` on `actors/Tr09/Model1/model.o`). This breaks:
     - the page-reload restore;
     - re-opening the file from Recent files;
     - expanding an edited lazy chunk of an NFS HP2 PS2 bundle.

     The unsaved edits stay pinned in the backend with no tab to save them from, and every re-open fails the same way.
   - **Failure scenario (b):** a second terrain move that changes the floor grid size emits a `set` whose `oldValue` is that `bytearray`. `ChangesService.append_changes` (`library/changes_service.py:192-195`) extends the backend history *before* the bridge call, and that call raises (probe `probe_nfs6_floor2.py`: the history grew from 1 to 2). The frontend never gets the change, so its next edit sends a `newLocalRevision` one short and the backend reverts that new edit instead. The file on disk gets a change the GUI never showed and loses the one it did.
   - **Fix:**
     - Treat `bytearray` like `bytes` in `convert_bytes`, or store the result back as `bytes` in `_apply_bytes`.
     - In `append_changes`, notify the frontend before extending the history, or roll back when notifying fails.

2. **`actions/gui_editor_macos.py:206-235`** with **`api/api.py:154`** — medium — PLAUSIBLE (already on `main`: the base made the same call)
   - **Defect:** a Finder "open document" event while TailsLab runs goes through `application_openFile_` → `_open_in_tabs` → `api.open_paths` → `bridge.open_arg_file` → `window.evaluate_js`, all on the AppKit main thread. pywebview's cocoa `evaluate_js` posts its work there with `AppHelper.callAfter` and blocks on a semaphore.
   - **Failure scenario:** double-click a `.TRI` in Finder while the app is open, and the app hangs. `probe_callafter.py` shows `callAfter` never runs synchronously on the main thread and the wait times out. The bundled app was not run.
   - **Fix:** call `api.open_paths` from a background thread in `_open_in_tabs`.

3. **`library/spatial_edit.py:857`** (also `apply_spatial_action` at 862, `apply_mesh_normals` at 873) — medium/low — CONFIRMED (no real-file trigger found)
   - **Defect:** each move's values are applied to the tree before the next move is computed. If a later move, or the read-back `spatial_handle`, raises, the earlier moves stay applied and `_append_bundle` is never called.
   - **Failure scenario:** a multi-select move where the third handle raises. The data is changed, but the file isn't marked unsaved, the change can't be undone, and the next Save writes it (`probe_partial_moves.py` left `{'points': [5, 7, 0.0]}` with no change in the history).
   - **Fix:** wrap the loop in `try` / `except` and revert the recorded changes (`_ValueChanges.list()` in reverse) before re-raising.

4. **`frontend/src/app/services/main.service.ts:67`** (defaults at 85) — low — PLAUSIBLE
   - **Defect:** after a page reload, tabs come back through `openArgFile$` → `openFile(path)` with the default `recent: true`.
   - **Failure scenario:** every reload pushes every restored tab to the top of Recent files, including linked files opened with `recent: false` (`.edg`, `.lsp`, `compNN.viv`, `level.dat`), and rewrites the user's order.
   - **Fix:** have the backend mark restored tabs (e.g. `open_arg_file(path, restore)`) and open those with `recent: false`.
   - **FRONTEND PART DONE:** `open_arg_file(path, restored)` is taken as `ArgFile`, a restored tab opened with `recent: false` (spec in `main.service.spec.ts`). **Open (backend):** `Api._open_in_tabs` must call `bridge.open_arg_file(path, True)` for the paths of `tab_paths()` (not the pending ones handed over), with a test in `test/api/test_reopen_tabs.py`; then the skill's tabs paragraph notes it.

5. **`frontend/src/app/app.component.ts:68`** — low — PLAUSIBLE
   - **Defect:** the new `beforeunload` handler blocks every page unload while a file is unsaved, reloads included, although the PR treats a reload as safe (the backend keeps the changes).
   - **Failure scenario:** with unsaved changes, the 4200 dev server's live reload in Chrome, or F5 in Windows WebView2, shows a "Reload site? / Leave site?" dialog and holds the reload until answered.
   - **Fix:** limit it to the Linux production window, the only place an unload loses data (eel's `on_close` exits).
   - **FIXED:** `onBeforeUnload` asks only in the production build outside pywebview (the Linux window); spec `app.component.spec.ts`.

6. **`library/edit_warnings/nfs5.py:82-90`** — low (convention) — PLAUSIBLE
   - **Defect:** `<track>.jnc` is found by hand (`find_file_case_insensitive`) and its record count is taken from its size on disk. The module docstring says files open in tabs are checked as they are in memory, and CLAUDE.md requires a `LinkedFile`.
   - **Failure scenario:** junction records added or removed in the `.jnc` tab are not seen by "Game data" until saved, and a picked `.jnc` is ignored.
   - **Fix:** declare a `LinkedFile` and count the records of `require_file(path)[2]`.

7. **`library/utils/eac_horizon_to_spherical.py:698-700, 781-783`** — low (convention) — PLAUSIBLE
   - **Defect:** the new NFS2 software-renderer sky finds and reads `TR<nn>.HRZ` with the hand-written `_sibling` + `read_text`.
   - **Failure scenario:** the HRZ is missing from the linked files panel and can't be picked, and the sky export ignores unsaved HRZ edits in a tab.
   - **Fix:** a `LinkedFile`, read through `LINKED.path(id)` / `require_file`.

8. **`library/edit_warnings/blackbox.py:35, 118`** — low (memory) — PLAUSIBLE
   - **Defect:** `_DISK_CACHE` is keyed by (path, mtime, size, top) and never evicted.
   - **Failure scenario:** every save of a world's stream file adds a new instance list per scenery parsed, and the old entries stay in memory for the whole session.
   - **Fix:** key by (path, top) and store the stat with the entry.

Not covered:
- Eel on Linux (`gui_editor_linux.py`): the hand-over listener thread sends to eel's websocket from a thread that isn't eel's, which may not be thread-safe.
- The forked worker in `_init_worker` (`api/endpoints/conversion_api.py`): `DataBlock.root_read_ctx.children` is not cleared, so a Linux worker may see the GUI's unsaved trees. Not traced to the end.

## 3. Black Box formats (`resources/blackbox/`)

The world and race tests pass (55 tests), and the `.BIN` / `.BUN` round-trips show no regression. Finding 1 was rechecked: a full read of `games/nfsu/TRACKS/TRACKB1001.lzc` fails.

1. **`resources/blackbox/maps/nfsu.py:2548-2549`** (`Nfsu2LightFlareSection`, `Nfsu2WorldLightSection` in `NFSU_BUNDLE_CHUNK_BLOCKS`) — high — CONFIRMED (rechecked)
   - **FIXED:** both blocks have a `matches_chunk` (header sub-chunk of 32 bytes version 4 / 96 bytes version 3): NFSU's light chunks stay raw; test `TestBlackBoxLights` (`test/samples/NFSU_TRACKB1099_LIGHTS.BUN`).
   - **Defect:** the NFSU2 layouts of chunks 0x80135100 / 0x80135000 have no `matches_chunk`, so they are applied to NFSU race bundles too. NFSU's headers are shorter: 0x135001 is 28 bytes against the 32 read, and 0x135101 is 64 bytes against 96.
   - **Failure scenario:** the games round-trip regresses `.LZC` from 119/119 (the committed `game_files_stats.txt`) to 88/119. All 31 `games/nfsu/TRACKS/TRACKB*.lzc` raise `EndOfBufferException [.../chunks/8/sub_chunks/1/payload]`. In the GUI (lazy reads), opening the World lights or Light flares chunk of TRACKB1001.lzc and saving writes a bundle 4 or 32 bytes longer, because `num_lights` reads the next sub-chunk's id 0x135002.
   - **Fix:** give both blocks a `matches_chunk` (header length 32 / 96, or version 4 / 3), or give NFSU layouts of their own. Run `NFS_GAMES_ROUNDTRIP=1` before merging; the release checklist requires it.

2. **`resources/blackbox/maps/blackbox_world_spatial.py:717`** (`_refit_tree`) — high — CONFIRMED
   - **FIXED:** `_refit_tree` stores node corners through `_box_value` (NFSU's int16 rounded outward); test `test_moves_should_refit_the_cull_trees_in_whole_metres_and_the_stream_file_be_written` (object and section moves, the stream file written and read back).
   - **Defect:** cull-tree node boxes are written as `float32(...)` floats, but NFSU's `SceneryTreeNode` boxes are int16.
   - **Failure scenario:** any NFSU section move, or an object move that grows a node box, leaves floats in the tree. Saving `STREAML1RA.BUN` then raises `AttributeError: 'float' object has no attribute 'to_bytes'` (probed for an object move and a section move). The existing test checks only `<=`, not the type or a save.
   - **Fix:** write node corners through `_box_value(world.game, v, is_max)`, as the instance boxes are. Add a save to the test.

3. **`resources/blackbox/maps/blackbox_world_spatial.py:641`** (`_move_boundary`) — medium — CONFIRMED
   - **Defect:** for a non-drivable section, `boundary_number` returns its own number. That number equals the stored, offset-lowered boundary number of some drivable section.
   - **Failure scenario:** moving NFSU2 L4RA section C1 (301) moves the boundary polygon of drivable section C21 (`boundaries/26/points/0/x` +10). NFSU2 L4RA has 7 such pairs; NFSMW has 2 (A26→A66, A35→A75).
   - **Fix:** call `_move_boundary` only when `world.is_drivable_section(world.chunks[chunk].number)`.
   - **FIXED:** `boundary_number` is None for a section whose number is a drivable section's boundary number (the props sections: 17 in NFSU2 L4RA, 90 in NFSMW L2RA keep it now); the sections of their own boundaries (95 / 80) still move them, which the suggested drivable-only guard would have broken; the layout gives such a chunk no boundary; test `test_moved_section_that_is_not_drivable_should_keep_the_drivable_sections_boundary`.

4. **`resources/blackbox/maps/nfsu_race.py:360`** (`route_markers`) and **`resources/blackbox/maps/nfs6_ps2_race.py:592`** (`default_splits`) — medium — CONFIRMED
   - **Defect:** for a loop, the split span is `spline_length - start` instead of the whole lap.
   - **Failure scenario:**
     - NFSU TRACKB1001, "start here" at the middle point: the splits land at 18 % and 36 % of the lap instead of 33 % and 67 %.
     - NFSU "Reverse" of a circuit: the kept start line projects to 4399.5 of 4410.6 m, so the splits land 3.7 m and 7.4 m after the start.
     - NFS HP2 PS2 TRACKB11 with the start moved: 16 % and 32 %.
   - **Fix:** `span = spline.spline_length if lines.finish is None else lines.finish - lines.start` (NFS HP2 PS2: `spline.length`).
   - **FIXED:** as suggested in both; a loop's splits are at 1/3 and 2/3 of the lap from its start on every NFSU circuit and every NFS HP2 PS2 loop with the start moved; tests `TestNfsuRouteMarkers`, `TestNfs6Ps2Splits`.

5. **`library/spatial_edit.py:192`** as used by `NfsuTrackBundle` (`resources/blackbox/maps/nfsu.py`) — medium — PLAUSIBLE (zone data probed)
   - **Defect:** NFSU "Reverse" rebuilds only the route values. The zones (0x3414a) keep their `race_direction` and `direction`.
   - **Failure scenario:** the city races have 16 kind-3 zones (car reset heading) and 8 kind-4 zones tied to direction 0 / 1. After a reverse, the new forward race uses the old forward race's zones, so reset cars face the old way.
   - **Fix:** override `race_route_reversed_values` for NFSU to swap `race_direction` 0↔1 and negate `direction`.
   - **FIXED:** `NfsuTrackBundle.race_route_reversed_values` swaps `race_direction` 0↔1 (`reversed_zone_values`); `direction` is kept, not negated: in the files a zone's direction is its race's cars' heading (kind 3: 9 of 10 forward zones along the route, 8 of 8 backward ones against it), so the swapped zones already face the reversed route's way (TRACKB1001..1008 reversed: forward kind 3 zones along the new route); test `test_reverse_should_give_the_backward_races_zones_to_the_forward_race`.

6. **`resources/blackbox/maps/blackbox_world_spatial.py:725`** (`_stored_rows`) — low — CONFIRMED
   - **Defect:** `FixedPointBlock` 2.13 clamps to ±4. Turning an instance whose matrix row is longer than 4 silently squashes it.
   - **Failure scenario:** NFSU2 object 359/522 (XB_HouseCliffD, row length 5.28) turned by 46.7° gets row0 written as (−4.0, −0.004, 0): the house is 24 % shorter, with no error. Such rows exist on 4 instances in NFSU2 L4RA, 1 in NFSMW L2RA and 3 in NFSU.
   - **Fix:** refuse the turn (raise) when a stored component would leave ±3.9999.
   - **FIXED:** `_stored_rows` raises when a value would be stored clamped (object and section turns); the GUI shows the error and the handle goes back. XB_HouseCliffD 359/522: +46.7° and +5° refused, −5°, 90°, 180° stored; test `test_turn_an_object_cannot_store_should_be_refused`.

7. **`resources/blackbox/geometries/nfsu.py:1368`** (`nfsu_solid_position_values`) — low — CONFIRMED
   - **Defect:** a vertex move rewrites the header and material boxes, but not NFSU2's `nfsu2_volume_density` (line 1107) or NFSMW's `volume_density`. In every mesh probed, these equal the box volume and triangles / volume (NFSU2 240SX GEOMETRY.BIN: 609 of 609), and the scenery LOD uses them.
   - **Failure scenario:** after a vertex edit, the LOD choice runs on a stale volume and density.
   - **Fix:** recompute volume and `unk7` / volume together with the header box.
   - **FIXED:** `_volume_density_values` writes the moved header box's volume and triangles / volume (NFSU2 `unk7`, NFSMW `faces_amount`; the files' volume is the box's in all 31 062 world meshes, the density the triangles / the stored volume bit for bit); every mesh of 240SX (609) and BMWM3GTRE46 (98) after a move; test `TestNfsuSolidVolume`.

8. **`resources/blackbox/maps/nfsu.py:885`** and **`:1097`** (`Nfsu2SceneryGroup.padding`, `NfsmwSceneryGroup.padding`) — low — CONFIRMED
   - **Defect:** the padding is a plain `BytesBlock`, written as stored.
   - **Failure scenario:** adding an override in the GUI gives a 58-byte record, not a multiple of 4, which `record_size` then misreads.
   - **Fix:** `FittedBytesBlock(length=(lambda ctx: 2 * (len(ctx.data('overrides')) % 2), ...))`.
   - **FIXED** (`4209fe0b`): both paddings are `FittedBytesBlock`s of the overrides' count; test `TestBlackBoxSceneryGroups` (an override added to an even and an odd group); every L4R* / L2RA writes back byte-exact, round-trip 0 regressions.

9. **`resources/blackbox/maps/nfsu.py:2683`** (`NfsuTrackBundle.save_track`) — low — PLAUSIBLE
   - **Defect:** an uncompressed race bundle is saved with `textures_path=None`, so `TEX<race>TRACK.BIN` is never copied. NFS HP2 PS2's `save_track` copies the textures in both cases.
   - **Fix:** pass the `nfsu_world_race_textures` path in the uncompressed branch too.
   - **FIXED** (`443ba731`): both branches copy the race's textures; test `test_uncompressed_race_should_be_saved_with_its_textures`.

10. **`resources/blackbox/maps/nfsu_race.py:674`** (`race_height`) — low (efficiency) — CONFIRMED (timed)
    - **Defect:** each of ~21 markers calls `route_heights`, which rebuilds `nfsu_roads` and `nfsu_heights_from_roads`.
    - **Failure scenario:** this takes 0.10 s of a 0.22 s route move on TRACKB1001.
    - **Fix:** compute every marker height in one `route_heights` call.
    - **FIXED** (`24a7c34e`): `route_markers` asks `heights(points)` once for its markers on the ground (`race_heights`); the markers of all 17 circuit and sprint races are unchanged; TRACKB1001's first move 0.36 -> 0.21 s, later ones 0.136 -> 0.127 s.

11. **Duplication** — low — CONFIRMED
    - `resources/blackbox/maps/nfs6_ps2_race.py:770` `track_infos` is identical to `nfsu_race.py:693` (same chunk 0x34201), and that module already imports from `nfsu_race`.
    - `resources/blackbox/maps/nfsu_race.py:81` `float32` duplicates `library/spatial_edit.py:820`.
    - `_inside` is duplicated at `nfsu_race.py:369` and `blackbox_world_spatial.py:161`.
    - **Fix:** import the existing ones.
    - **FIXED** (`b32d3a85`): `float32` of `library/spatial_edit.py`, `inside_polygon` and `track_infos` of `nfsu_race.py` imported; behaviour unchanged (the blackbox tests pass unchanged).

12. **`resources/blackbox/maps/blackbox_world_spatial.py:438`** (`_placed_box`, object pivot) — low — PLAUSIBLE
    - **Defect:** mesh header boxes come from the cached `stream_index`, which is rebuilt only when the file changes on disk.
    - **Failure scenario:** after "Edit model" moves a world mesh's vertices, object pivots and newly placed instance boxes still use the old mesh box, and the instances drawing that mesh keep stored boxes that no longer contain the edited vertices.
    - **Fix:** invalidate the index entry on an edit of the mesh's file (the change history), not only on disk changes.
    - **FIXED** (`8c48a73d`): `BlackBoxWorld.current_mesh` takes the header's box, volume and density from the stream file's tree while the mesh is loaded there; test `test_object_pivot_should_follow_its_mesh_edited_in_the_stream_files_tab`. The stored boxes of instances drawing the edited mesh stay until each is moved.

Not covered: `nfsu_cars.py` and `effects.py` beyond conventions and round-trip; the VIF offset code of `geometries/nfs6_ps2.py`; NFS HP2 PS2's `reversed_route` against the decompilation.

## 4. EAC formats (`resources/eac/`, `resources/common/`)

What passed:
- **Round trip:** every extension in scope round-trips as at base (TRK 15/18 and DAT 136/173 compare, as before).
- **Tests:** `test_compressed_block`, `test_nfs5_track_edit` and `test_nfs6_track_edit` pass.
- **Crash sweep:** a handles + move + pack cycle of every spatial kind ran without a crash on:
  - 4 NFS2, 3 NFS3 and 4 NFS4 tracks;
  - the TNFS / ORIX / GEO / FCE3 / FCE4 models;
  - all 15 NFS5 tracks and all 24 NFS HP2 PC levels.

Findings 11 and 5 were rechecked against the code. Probes are under `/private/tmp/claude-501/-Users-andy-Development-nfs-resources-converter/a9a47259-9738-4948-b7f9-d0d53a69ce64/scratchpad/` in `main/`, `nfs5/` and `nfs6/`.

1. **`resources/eac/maps/nfs5_spatial.py:443`** (`_with_wall_edges`, from the prop move at :416) — high — CONFIRMED
   - **Defect:** a prop move drags every wall-edge end that sits at one of the prop's moved level-0 vertices, even when the edge belongs to terrain that stays put. Bush vertices often sit exactly on road vertices.
   - **Failure scenario:** on alps, 187 terrain wall edges have an end at a BUSH vertex. Moving bush #1016 by +5 m in x moved `alps.edg` edges 0–3 (`p0` / `p1` x −142.05 → −137.05). Their other ends and the terrain stayed, so the collision wall now cuts across the road.
   - **Fix:** move an edge end only when no unmoved collidable level-0 vertex stays at that place.
   - **FIXED:** `_with_wall_edges` leaves an end where a level 0 vertex the move leaves stays (`_collision_vertex_stays`); no prop move of alps, forest or castle moves an edge, terrain moves still do; test `test_a_moved_prop_takes_only_its_own_wall_edges_along`.

2. **`resources/eac/maps/nfs4_spatial.py:492-512`** (`_move_vertex`) — medium/high — CONFIRMED
   - **Defect:** a terrain move looks for same-place copies only in neighbouring blocks, never in the moved vertex's own block. Redrock has 3470 same-place copies inside single blocks: terrain / terrain pairs both used by `polygons_high_res_track`, and POLYOBJ vertices at terrain vertices.
   - **Failure scenario:** moving Redrock vertex `0/190` changes only `blocks/0/vertices/190`. Vertex 192 (same place, also high-res polygons) and object vertices 8 and 24 stay, so a crack opens in the road and objects come loose. The GUI's `deforms_mesh` preview drags all of them; the reload then shows the crack.
   - **Fix:** also take every vertex of block `b` within `_SHARED_VERTEX_DISTANCE` of the old place (as NFS3 does), with its road records.
   - **FIXED:** the copies are the vertices at the old place (`vertices_at`) in the block, the blocks before and after it, its `neighbors` and its `neighbour_data` blocks (`track_blocks_near`), road records of every block remade; test `test_a_moved_vertex_takes_its_copies_in_its_own_block_along`.

3. **`resources/eac/maps/nfs2_spatial.py:479-494`** (`terrain_vertex` move) — medium — CONFIRMED
   - **Defect:** only the copy among the previous block's first `nv8` vertices moves along. Exact duplicates among the block's own vertices stay behind: 66 pairs in SE TR02, 370 in SE TR05 and 385 in NFS2 TR03, all used by polygons.
   - **Failure scenario:** moving TR05 SE block 0 vertex 37 leaves vertex 43 (same place, both in `high_polygons`), opening a hole in the road surface.
   - **Fix:** also move the block's own vertices (`nv8..`) at the old world position.
   - **FIXED:** every vertex at the old world place in the block, the blocks before and after it and its `block_numbers` blocks moves, each stored relative to its own block; test `test_a_vertex_move_takes_its_copies_in_its_own_block_and_the_next_one_along`.

4. **`resources/eac/maps/nfs3_spatial.py:289-295`** (`terrain_vertex` move) — medium — CONFIRMED
   - **Defect:** copies are searched only in blocks `b-1..b+1` within `0..n-1`. That misses the start / finish seam (block 0 and the last block share 20 vertices on TR00, 11 on TR01) and copies two blocks away.
   - **Failure scenario:** each of these opens a crack:
     - TR00 `0/0` changes only block 0, and its copy in block 119 stays;
     - TR00 `70/64` leaves block 68's copy;
     - TR01 `4/19` leaves block 2's copy.
   - **Fix:** search `(b±1) % n` plus the block's `neighbour_data` blocks (NFS4 uses `neighbors`).
   - **FIXED:** as suggested (`track_blocks_near`); test `test_a_terrain_vertex_takes_its_copies_across_the_start_and_in_the_blocks_drawn_with_it_along`.

5. **`resources/eac/maps/nfs6_race.py:463`** (`race_walk`) — medium — CONFIRMED (rechecked)
   - **Defect:** any node the walk sees again counts as a loop, even when the cycle doesn't run through the line's path.
   - **Failure scenario:** open point-to-point routes read back as closed on Alpine/level01, Medit/level04, Parkland/level03 and Tropics/level00, 01, 04. On Alpine/level01 only 196 of 206 points are read back. The Loop toggle does nothing, and turning it back on writes the shortened route, losing 10–13 points for good.
   - **Fix:** count a loop only when the walk returns to the line path's start node (walk index 0).
   - **FIXED:** as suggested; a walk meeting another node it passed stops there, open (`race_walk`); test `test_a_walk_meeting_a_node_it_passed_should_stop_there`. An opened circuit reads back all its points with 4.6's fix.

6. **`resources/eac/maps/nfs6_race.py:631`** (`route_paths_value`, `others = [turned_path(p) ...]`) — medium — CONFIRMED
   - **Defect:** reversing a point-to-point race also turns the paths that leave the old route's end, and the walk carries on along them.
   - **Failure scenario:** after Reverse, Alpine/level02 reads back 514 points instead of 487, with an extra road in front of the grid (Parkland/level02: 431 vs 428; Tropics/level02: 966 vs 934). Reversing twice gives 517 points, and the finish moves (8548.5 → 8973.1).
   - **Fix:** don't turn paths that only touch the old last point, or keep the new first node a dead end.
   - **FIXED:** an open route's first node is kept a dead end: other paths ending there are turned to start there (`route_paths_value`, `_ends_at`); covers Reverse and Loop off. Tests `test_reversed_open_route_should_start_where_the_old_one_ended`, `test_opened_loop_should_keep_its_points`. With the open route no longer split at junctions from its finish on (its last path then holds the finish), every Reverse, double Reverse, Loop off and Loop on of the 24 game levels reads back all its points; test `test_open_route_should_keep_its_points_past_a_road_after_its_finish`.

7. **`resources/eac/geometries/nfs6.py:392`** (`EaglMeshSpatialEditable.spatial_move` → `compartment_floor_values`; the same via `nfs6_level.terrain_move_values`) — medium — CONFIRMED
   - **Defect:** the floor follows one vertex at a time, matching corners by position against a floor that earlier moves of the same batch have already changed.
   - **Failure scenario:** swapping two floor vertices of Parkland `comp01.o` in one change (a 180° turn of a symmetric selection, or a move by exactly the vertex spacing) puts all 5 floor corners at A's place. The floor quads collapse and the car falls through.
   - **Fix:** match all (old, new) pairs of the batch against the floor as it was before the batch, and build the grid once.

8. **`resources/eac/maps/nfs6_race.py:1033`** (`Nfs6Race.shown_compartments`, `_SHOWN` cache) — medium — CONFIRMED
   - **Defect:** the cache is keyed by the level folder only and never refreshed.
   - **Failure scenario:** open Parkland level00, then pick `Tropics` as "Track folder" in Linked files. It still returns Parkland's compartments, so Tropics compartments 12, 21, 22, 25, 28–29 and 31–45 are never shown. A different `drvpath.ini` picked in the panel is ignored the same way.
   - **Fix:** key by (level folder, track folder, drvpath path), or drop the cache when the picks change.
   - **FIXED:** keyed by (level folder, track folder, its compartment numbers, drvpath.ini path); Parkland level00 with Tropics picked shows Tropics' 41 compartments; test `test_shown_compartments_should_follow_the_picked_track_folder_and_chain`.

9. **`resources/eac/maps/nfs5.py:654`** (the `*_elements` arrays) and **`:689`** (`render` zips by index) — medium — CONFIRMED
   - **Defect:** the `Nfs5TrackScene` element arrays (`ArrayBlock(length=None)`) can be added to and removed from in the generic GUI editor, but `render` pairs the source text's elements with the data's by index.
   - **Failure scenario:** deleting element 0 of `alps_audio.scn` still writes 101 elements: each element's text takes the next one's values, and the last is duplicated. An added element is silently dropped.
   - **Fix:** give the arrays a fixed length, or make `render` refuse a count that differs from the text.

10. **`resources/eac/maps/nfs4_spatial.py:579-610`** (`_move_object` / `_turn_object`) — medium/low — CONFIRMED that `facing` isn't changed; the in-game effect is PLAUSIBLE
    - **Defect:** turning a knockable object (type 4) turns its vertices but leaves `Nfs4XObjHeader.facing`. That field means what NFS3's does: the knocked object lies turned by RotY(−facing), with its vertices stored turned. NFS3's `_xobj_move` does update `facing`.
    - **Failure scenario:** Redrock object `0/0/0` turned 90° changes only `.../vertices`, and `facing` stays −128. Knocked down in game, the sign lies a quarter turn off.
    - **Fix:** for type 4, `facing = wrap(facing - round(angle * 256 / 2π))`, as at `nfs3_spatial.py:348`.

11. **`resources/eac/maps/nfs_common.py:1129`** (`Nfs3MapColFile(Nfs3ColSpatialEditable, MapColFile)`, with `nfs3_spatial.py:368`) — low — CONFIRMED (rechecked)
    - **Defect:** `Nfs3ColSpatialEditable` has no `spatial_textures`, so NFS3 COL props inherit `Nfs2ColSpatialEditable.spatial_textures` through `MapColFile`, which parses NFS2 `e/r` ids.
    - **Failure scenario:** every selection of a COL prop in the NFS3 track viewer raises `ValueError: not enough values to unpack`, which `asset-links` swallows with a `console.warn`.
    - **Fix:** give `Nfs3ColSpatialEditable` a `spatial_textures` returning `[]`.

12. **`resources/eac/maps/nfs5_spatial.py:179`** (`_track_chunks`, per handle at :323 / :749 / :799), **`nfs6.py:260`** (`Nfs6AiPaths.spatial_handle`), **`nfs6_floor.py:41`** — medium (efficiency) — CONFIRMED (timed)
    - **Defect:** every handle read back after a move recomputes whole-track data: the NFS5 chunk layout (17–47 ms each), all NFS6 route handles, and the NFS6 floor grid per vertex.
    - **Measured time per commit:**

      | Edit | Time |
      |---|---|
      | 200 NFS5 terrain vertices | 5.4 s (alps), 9.3 s (industrial), 11.9 s (autobahn) |
      | 200 AI line points (autobahn) | 9.7 s |
      | 100 road slices (autobahn) | 4.9 s |
      | 20 NFS6 route points (Tropics/level02) | 7.2 s |
      | 400 NFS6 props | 8.6 s |
      | 100 NFS6 terrain vertices | 1.4 s |

    - **Fix:** cache the NFS5 chunk layout per data object and revision (as `_layout` does); build the wall-edge index and NFS6 floor once per batch; compute only the requested handle in `spatial_handle`.

13. **`resources/eac/maps/nfs5_spatial.py:600`** (`_move_slice`: `firsts` / `ends`) — low — CONFIRMED
    - **Defect:** on a one-section loop, `_move_slice` ignores how the stored vectors wrap.
    - **Failure scenario:** on skidpad, slice 233's forward points at slice 0. Moving slice 0 by 2 m treats 233 as a section end: 233's forward ends 0.33 off, and slice 0's right 0.17 off.
    - **Fix:** when the last slice's stored forward points at the section's first slice, wrap next / previous around the section.

14. **`resources/eac/maps/nfs5_spatial.py:547-583`** (`_move_prop`, props without `rt`) — low — CONFIRMED for the data, PLAUSIBLE for the game
    - **Defect:** a prop move updates vertices, effects and the Base box / centre, but not the bounding spheres of its `pr` parts.
    - **Failure scenario:** a monaco5 prop moved 20 m keeps radius 4.94 at the old centre, while its farthest vertex is 23.96 away. If Porsche.exe culls by that sphere, the prop is culled where it used to stand.
    - **Fix:** shift the `pr` spheres by the delta, or run the vertices through `_level_values`.

15. **`resources/eac/maps/nfs6_race.py:1250`** (`Nfs6Race.save_as_level`) — low — CONFIRMED (on a scratchpad copy)
    - **Defect:** the three files are written one after another, and the refusal for a file open in a tab is checked per file.
    - **Failure scenario:** saving as a level whose `level.dat` is open in a tab writes the new `aipaths.dat` and then raises. Disk now has a new route with the old line, grid and chain.
    - **Fix:** run `refuse_open_file` on every target before writing any.

16. **`resources/eac/maps/nfs6_race.py:1075`** (`chunks_of`) vs **`nfs6_level.py:247`** (`chunk_compartments`) — low — PLAUSIBLE (latent)
    - **Defect:** handle chunks index `shown_compartments()`, while the export skips shown compartments that have no `.o`.
    - **Failure scenario:** a `compNN.viv` without its `compNN.o` shifts every later chunk by one, so handles land in the wrong chunks.
    - **Fix:** index both by the same list.
    - **FIXED:** both index `Nfs6Race.chunk_numbers` (the shown compartments with a model file); test `test_chunks_should_be_the_shown_compartments_with_a_model`. Every game level's shown compartments have their model, so the game's tracks keep their chunks.

17. **Lights, sounds and props moved across blocks:** NFS2 (`nfs2_spatial.py:509-516`), NFS3 (`nfs3_spatial.py:296-303`), NFS4 (`nfs4_spatial.py:454-458`) — low — PLAUSIBLE (from the field descriptions)
    - **Defect:** a moved source or object stays in its block's list, while the games draw a block's lights and play each nearby block's first sound source by block.
    - **Failure scenario:** a lamp or sound dragged several blocks away is drawn or heard only when its old block is near, and is culled or silent where it now stands.
    - **Fix:** re-home the record to the nearest block's list when a move crosses blocks, or clamp or warn.

18. **Duplication across `nfs2_spatial.py`, `nfs3_spatial.py`, `nfs4_spatial.py`, `nfs5_spatial.py` and NFS HP2 PC** — low — PLAUSIBLE
    - **Same-place vertex propagation:** three different versions (`nfs2_spatial.py:486-493`, `nfs3_spatial.py:289-295`, `nfs4_spatial.py:500-507`), each missing a different set of copies. This is the root of findings 2–4. **FIXED:** one helper, `vertices_at` over `track_blocks_near` (`library/spatial_edit.py`); the other items below stay open.
    - **Slice re-framing:** written three times (`nfs2_spatial.py:353` `slice_frame`, `nfs3_spatial.py:446-457`, `nfs4_spatial.py:461-490`).
    - **AI-line `track_id` hand-off:** the same mutation of a cached linked block's `track_id`, three times (`nfs3_spatial.py:132-147` / `:488-500`, `nfs4_spatial.py:311-325` / `:613-625`, `nfs5_spatial.py:244-259` / `:701-713`).
    - **Vector helpers:** `_to_export`, `_from_export`, `_cross`, `_unit`, `_normalized`, `_dot`, `_yaw`, `yaw_of` are redefined per module (`nfs3_spatial._yaw` copies `nfs4_spatial.yaw_of`; NFS5 imports from `nfs4_spatial`).
    - **COL prop move:** `nfs3_spatial.py:460-474` `_prop_move` re-implements `nfs2_spatial._prop_move_values` for the same `PropExtraDataRecord`.
    - **NFS HP2 PC viv parsing:** the `mesh.sim`-of-a-viv lookup and its 64-byte record parse are written out 3 and 2 times (`nfs6_race.py:199 / 325 / 350`, `nfs6_floor.py:49 / 165`).
    - **Fix:**
      - one block-aware "vertices at a place" helper;
      - one slice-frame helper;
      - one track-linked mixin;
      - the vector and yaw helpers in `library/spatial_edit.py`;
      - one `viv_mesh_sim` helper.

19. **CLAUDE.md conventions** — low — PLAUSIBLE
    - `resources/eac/utils.py:51` `_shpi_id_of_image` splits ids by hand on `__children` / `/children`; use `split_last_id_part` / `parse_item_id`.
    - `resources/eac/maps/nfs_common.py:1075` (`Nfs3PropDescriptionExtraDataRecord.padding`) uses a lambda length `block_size - local_buffer_pos` where `Padding(to='block_size')` fits.
    - `resources/eac/geometries/nfs5.py:1294` / `:1888`: `num_parts` is counted by hand in `with_article_parts` instead of `CountOf('parts')`.

Not covered: the GUI and serializer sides of these blocks, the NFS5 / NFS HP2 PC edit-warnings add-on, and vertex moves of EAGL car and actor models (read, not probed). Two claims were dropped as unproven: stale road vectors / block `bounds` after NFS2 / NFS3 terrain moves, and the FCE3 `reserve2` / `reserve3` tables being vertex copies.

## 5. EAC serializers

The serializer test modules pass (archives, audios, bitmaps, geometries, maps, tnfs_psx_track, orix: 225 OK, 2 skipped). Findings 4 and 7 were rechecked against the code.

1. **`serializers/maps.py:4957-4988`** (`Nfs6Ps2TrackChunks.load_textures`, cached by `nfs6_ps2_track_chunks` :5010) — medium — CONFIRMED
   - **Defect:** the world textures are read again only when the linked packs' disk stat (path, mtime, size) changes. The cache is process-wide, so unsaved edits in a pack's tab never reach the export.
   - **Failure scenario:** on `TRACKB41.LZC`, "Edit texture" opens `TEX41LOCATION.BIN`; import a texture there without saving. `refreshAssets` → `serializeChunks(id, [], refresh=True)` drops the folder, but `_whole_track_files` rewrites the textures from the stale `world.textures`, so the track keeps the old image until the pack is saved. The probe changed the pack in the file cache and got the same cached object and old texture tuple back.
   - **Fix:** key the cache on the loaded pack data (a fingerprint or change revision), or drop the cached textures when `refresh` is set.

2. **`serializers/misc/pack_textures.py:279`** (`Nfs6Ps2PackTexture.png_levels`), used by **`serializers/bitmaps.py:670`** and **`pack_textures.py:83`** (`encode`) — medium — CONFIRMED
   - **Defect:** every mip level is always decoded, and a texture whose last level lies past the data chunk raises `ValueError: not enough image data`.
   - **Failure scenario:** `TEX41LOCATION.BIN` `WOOD_SHNGLS1A` (32×32 4-bit, 2 mipmaps) has level 2 at offset 4214656, but the chunk is 4214560 bytes long. Its preview and export fail, and so does its import, because `encode` compares against `png_levels()[0]`. 12 of 12,459 textures in the PS2 location packs and `CARS/TEXTURES.BIN` hit this. All 1,524 NFSU / NFSU2 / NFSMW car-pack textures encode fine.
   - **Fix:** decode level 0 alone when mipmaps aren't needed, and skip levels past the data.

3. **`serializers/maps.py:2421-2446`** and **`:2466-2486`** (NFS2 `TrkMapSerializer.chunk_fingerprints` / `serialize_chunks`) — low/medium — CONFIRMED (COL models), PLAUSIBLE (block models)
   - **Defect:** edits to prop models never reach the track viewer.
     - **COL models:** the fingerprint holds only `sorted(col_props_of_block[1])`, the model ids, not the models.
     - **Block models:** their folders `props/block_<i>_<descr>/` carry no data hash, and `ObjTrackChunkSource.loadModel` caches models by folder. NFS3 / NFS4 hash their model ids for exactly this.
   - **Failure scenario:** moving a vertex of a `TR02.COL` prop description changed 0 chunk fingerprints. A rewritten block model stays stale too.
   - **Fix:** put the COL descriptions into the fingerprints of the blocks drawing them, and suffix model ids with a hash of their data, as NFS3 / NFS4 do.

4. **`serializers/maps.py:1551`** (`_linked_text`), used by `nfs3_ambient_percent` :2761 and `nfs4_ambient_percent` :3257 — low/medium — CONFIRMED (rechecked)
   - **Defect:** the HRZ / `Tr.ini` ambient light is read from disk, which breaks the linked-file rule ("a file open in a tab as it is there"). `nfs4_track_glows` :3355 reads the same ini from memory.
   - **Failure scenario:** set `AmbientRed/Green/Blue=10` in `Redrock/Tr.ini`'s tab, unsaved. The edited text parses to (10, 10, 10), but `nfs4_ambient_percent` still returns (100, 100, 100), so the vertex shading follows only after a save while the glows follow at once.
   - **Fix:** read the loaded `text` through `_require_linked` / `_nfs4_sibling_data`.

5. **`serializers/geometries.py:2062-2074`** (`_write_track_flares`, called unguarded from `serialize_chunks` and `_serialize_track_chunks`) — low — CONFIRMED
   - **Defect:** a `flare.dat` (or `common.fsh`) that can't be parsed raises out of the whole NFS5 track export. Wall edges, AI lines and the audio scene are already wrapped in try / except. NFS4 `write_track_glow_textures` (`maps.py:3552` / `:3662`) is unguarded in the same way (PLAUSIBLE), unlike NFS3's call.
   - **Failure scenario:** picking `Render/carpart.ini` for "Light flares" raises `NotImplementedError`, so the NFS5 chunk export fails and the track viewer can't load the track.
   - **Fix:** wrap these optional extras in try / except, like the other optional linked files.

6. **`serializers/maps.py:1154`** and **`:1221-1223`** (`TnfsPsxTriMapSerializer._write_textures` via `_mtl_texture_path_func`) — low — PLAUSIBLE
   - **Defect:** the full `serialize()` export reuses the GUI helper.
     - It forces the prop-model serializer to `_GUI_CHUNK_EXPORT_SETTINGS` (OBJ only, ignoring the blend / gg-web-engine settings).
     - It writes the sky regardless of `maps__save_spherical_skybox_texture`.
     - It drops the files it writes from `serialize()`'s returned list.
   - **Fix:** pass `self.settings` in the full export and add `_write_textures`' result to the output.

7. **`serializers/geometries.py:257 / 268`, `:3903 / 3914`, `:4104 / 4115`** — low (dead code) — CONFIRMED (rechecked)
   - **Defect:** `_materials` and `_chunk_material_texture` were copy-pasted from `CrpGeometrySerializer` (:1812 / :1823) into `OripGeometrySerializer`, `FceArtTexturesSerializer` and `Fce3GeometrySerializer`. Those blocks have no `common_parts`, so the copies would crash if called, but only CRP calls them (:1842, :2494).
   - **Fix:** delete the three copies.

8. **`serializers/maps.py:3670`** (`_nfs4_prop_dummy`) — low (duplication) — PLAUSIBLE
   - **Defect:** it duplicates `EacTrackSerializer._prop_dummy` (:1929) line for line, minus `is_unknown`, and `Nfs4FrdMapSerializer` is an `EacTrackSerializer`.
   - **Fix:** call `self._prop_dummy(name, prop, model_id, pivot)` at :3644.

9. **`serializers/maps.py:2477`, `:3133`, `:3641`** and the settings definitions — low (duplication) — PLAUSIBLE
   - **Defect:** the NFS2 / NFS3 / NFS4 `serialize_chunks` repeat the same chunk-writing block: `change_axes(pivot=True)`, the pivot offset shift, `terrain_chunk_scene(_with_white_vertex_colors(...))` and `export_scenes`.
   - **The OBJ-only GUI settings are defined five ways:**
     - `OBJ_EXPORT_SETTINGS` (`geometries.py:62`);
     - `_GUI_CHUNK_EXPORT_SETTINGS` (`maps.py:39`);
     - inline `conversion_config` dicts at `geometries.py:2485` and `maps.py:3607`;
     - a `ClassDict` merge at `maps.py:3119`.
   - **Fix:** one `EacTrackSerializer` chunk-writer helper and one shared settings constant.

10. **Duplicated texture writers** — low (duplication) — PLAUSIBLE
    - **Five functions re-implement "export these aliases of an FSH"** instead of using `export_fsh_textures` (`geometries.py:4557`):
      - `_write_track_flares` :2062;
      - `_export_glare_textures` :2113;
      - `_export_car_specular_textures` :2028;
      - `Fce3GeometrySerializer._export_light_textures` :4087;
      - `write_track_glow_textures` (`maps.py:1708`).
    - **Two re-implement `TextureExporter`:**
      - `_nfsu_texture_file` (`geometries.py:3627`), which also saves non-indexed while the exporter saves `indexed=True`;
      - `Nfs6Ps2ModelExport.material` (:5843).
    - **Fix:** reuse `export_fsh_textures`, and the exporter `nfsu_meshes_export` already builds.

11. **`serializers/maps.py:3844`** and **`:5236` / `:5057`** — low (duplication) — PLAUSIBLE
    - `_nfs6_export_prop_models` duplicates `EacTrackSerializer._export_prop_models` (:1899).
    - `_race_directions_json` duplicates the objects loop of `race_object_scenes` (:5096).
    - `Nfs6Ps2TrackBundleSerializer.serialize_texture_settings` builds the same settings dict in two loops.
    - **Fix:** extract the shared pieces.

12. **Dead code and stale skill references** — low — PLAUSIBLE
    - `nfs3_col_alignment_uvs` (`maps.py:1468`) lost its only caller with the NFS3 COL props.
    - `TrackProp.is_unknown` is never set to True any more.
    - `crp_car_is_image_used` is used only by tests.
    - The skills name a renamed and a dead function: `is_nfs6_car_model` (`.claude/skills/nfs-resource-formats/SKILL.md:430`, now `is_eagl_car_model`) and `nfs3_col_alignment_uvs` (`.claude/skills/track-viewer-and-3d-export/SKILL.md:415`).
    - **Fix:** remove them and update the skills.

13. **Ids parsed by hand** — low (convention) — PLAUSIBLE
    - `_nfs2_geo_textures_path` uses `local_path.split('/')[1]` instead of `parse_item_id`.
    - The fallback of `TriMapSerializer._mtl_texture_path_func` uses `id.split("/")[-1][:3]`.
    - **Fix:** `parse_item_id`; `id_to_path` + `basename`.

Not covered: the executable-derived claims (NFS3 `SPEEDSF.BIN` lane / speed indexing, NFS5 `.tpg` image rules, NFS4 sound banks), a GUI run, and a full `run.py convert` comparison against the base.

## 6. Black Box serializers

The related tests pass (71). The car export ran without errors on all 188 NFSU / NFSU2 / NFSMW `GEOMETRY.BIN`, the NFS HP2 PS2 world pieces on all 38 track bundles, and the world layout on every NFSU and NFSU2 world except L4RR (finding 1). Findings 1 and 2 were rechecked against the code. Probes: `/private/tmp/claude-501/-Users-andy-Development-nfs-resources-converter/a9a47259-9738-4948-b7f9-d0d53a69ce64/scratchpad/p*.py`.

1. **`serializers/misc/blackbox_world.py:622`** — high — CONFIRMED (rechecked)
   - **Defect:** `scenery_groups()` reads `overrides['overrides']` without checking that the chunk was decoded. A raw `payload` chunk passes the `if not groups or not overrides` guard.
   - **Failure scenario:** NFSU2 `TRACKS/L4RR.BUN` (`Nfsu2LocationBundle`, `Nfsu2WorldSerializer`) has an empty 0x34107 chunk (length 0), read as a raw `payload` chunk. `serialize_chunks` and the whole export raise `KeyError: 'overrides'`, so the world editor can't open L4RR. The other 7 L4R*.BUN and all 31 NFSU TRACKB*.lzc pass.
   - **Fix:** `records = overrides.get('overrides') or []` and `groups.get('groups') or []`; return `{}` when either is empty.
   - **FIXED:** `Nfsu2SceneryOverrides.matches_chunk` takes an empty chunk (L4RR's: no overrides, as its empty groups chunk is read), `scenery_groups` reads `overrides.get('overrides', [])`; test `test_empty_scenery_overrides_and_groups_should_be_read_written_back_and_exported` (`test/resources/blackbox/test_nfsu2_world.py`).

2. **`serializers/misc/nfsu_car.py:2050`** — medium — CONFIRMED (rechecked)
   - **Defect:** `nfsu2_shared_part_export` writes part.json's light materials with NFSU's `nfsu_light_material_params(x, 0x180)` even for NFSMW, unlike `nfsu_car_json` (:2236).
   - **Failure scenario:** `NfsuCarMeshController.addSharedPart` does `Object.assign(this.lightMaterials, part.light_materials)`, so part.json overwrites car.json's NFSMW values for the whole car. Picking a 5ZIGEN rim on CARRERAGT changes:
     - DEFAULT specular power 2.563 → 2.819;
     - MAGSILVER envmap range −1.5 → −0.75;
     - RUBBER and DULLPLASTIC specular power ×1.1.

     Picking a spoiler changes DEFAULT the same way.
   - **Fix:** use the same game-based selection as `nfsu_car_json`.

3. **`serializers/blackbox_world.py:632`, `:384`, `:398`** — medium — CONFIRMED
   - **Defect:** `meshes/<pack>_<index>.*` are rewritten only when missing or when their pack is loaded, and `world_objects.json` / `world_roads.json` are written once. None of them are keyed by the stream or roads file they came from.
   - **Failure scenario:** export L4RA with STREAML4RA, then pick STREAML4RB through `NFSU_TRACK_STREAM`. The GUI's `onLinkedFilesChanged` calls `serializeChunks` without `refresh`.
     - Key `9_5` is now XB_AIRPORT_BLD_A_1A_00, but `meshes/9_5.json` still holds ANM_JUMBOPLANE_1A_DW_87, so the wrong geometry is drawn.
     - `world_objects.json` stays the old file's.
     - Picking another `RoutesAll.bin` leaves `world_roads.json` stale.

     A plausible second trigger: a mesh edited through "Edit model" and then discarded stays drawn.
   - **Fix:** keep the stream (and roads) path and disk state in a state file, as NFS HP2 PS2's `track_state.json` does, and clear `meshes/` and the write-once files when it changes.
   - **FIXED:** `BlackBoxWorldSerializer._export_state` ("world_state.json") keys `meshes/` + `textures/` by the stream file and texture packs read (paths and disk states) and the write-once files by those, the opened file and the roads file, deleting the files of another state; meshes written from an edited pack are written again once it is unloaded (`edited`); the GUI fetches the write-once files again by the layout's `files_version`. Tests `test_chunk_export_should_write_the_meshes_and_objects_of_another_stream_file_picked`, `test_mesh_files_should_follow_the_stream_file_read_again` (`test/resources/blackbox/test_nfsu_world.py`), spec `blackBoxLoadLayout`.

4. **`serializers/blackbox_world.py:319-327`** — medium — CONFIRMED
   - **Defect:** the whole export (`serialize`) writes only the meshes the objects' slots name. SKYDOME is in `undrawn_mesh_ids`, so `object_meshes` gives None for it.
   - **Failure scenario:** `world_layout.json`'s `sky.mesh` points at a file that is never written (NFSU TRACKB1001 `84_2`, NFSU2 L4RA `35_2`), and the sky textures (`_sky_textures`) aren't written either. NFSMW is fine: its XENON dome is a drawn object.
   - **Fix:** add `world.sky()[0].key` to `keys` in `_serialize`.

5. **`serializers/misc/nfsu_car.py:270-286`** — low/medium — CONFIRMED
   - **Defect:** `nfsu_car_data` caches `NfsuCarData` by GLOBALB's disk mtime and size, and the parts' `attributes` dicts are copies of the tree's values.
   - **Failure scenario:** with GLOBALB open in a tab, an unsaved edit of a paint's RED attribute is not seen by the car export or the skin preview until GLOBALB is saved. Light materials happen to stay live, because they are references.
   - **Fix:** add `ChangeExecutor.revision` (or the data's identity) to the cache key.

6. **`serializers/misc/nfsu_car.py:1850-1858`** — low — CONFIRMED
   - **Defect:** the window-slot alias loop needs a texture named `WINDOW`. On NFSMW, `nfsmw_runtime_textures` maps every `WINDOW_<side>` to WINDOW_FRONT instead.
   - **Failure scenario:** all NFSMW window objects are named `__WINDOW_FRONT` (BMWM3GTR export). `nfsmw_damage_zones`' keys (WINDOW_REAR, WINDOW_LEFT_FRONT, …) match no object, so the FRONT zone cracks every window, against the documented "each cracks by its zone". It isn't visible today only because the viewer applies damage uniformly.
   - **Fix:** for NFSMW, alias `NFSMW_WINDOW_SLOTS` to WINDOW_FRONT and fill `window_names`.

7. **`serializers/misc/nfsu_car.py:242-260`** — low — CONFIRMED
   - **Defect:** `nfsu2_part_meshes` duplicates `nfsu2_part_mesh_names`, but prefixes the car or group name for `templated == 2`, where the rim brand belongs.
   - **Failure scenario:** `part['meshes']` ids are wrong for all 1369 NFSU2 and 164 NFSMW rim parts (e.g. `BBS_STYLE01_15_23_A`). The export never reads them, so this is wrong, unused data computed on every load and documented in `NfsuCarData`.
   - **Fix:** derive them as `bin_hash` of `nfsu2_part_mesh_names`, or drop them for version-6 databases.

8. **`serializers/blackbox_world.py:642-665`, `:830-831`** — low — PLAUSIBLE
   - **Defect:** `_write_meshes` and `_textures` call `pack.unload()` on stream-file packs they loaded. `LazyDict.unload` drops changes, and `ChangeExecutor` applies edits without holding `_EXPORT_LOCK`.
   - **Failure scenario:** an edit to such a pack (model editor, or a texture import in the stream file's tab) made while a mesh batch is being written is silently lost.
   - **Fix:** don't unload a pack whose data changed (compare `ChangeExecutor.revision`), or take the lock in the change path.

9. **`serializers/blackbox_world.py:183-192`** — low (Windows) — PLAUSIBLE
   - **Defect:** `os.replace` fails with PermissionError when the destination is open without FILE_SHARE_DELETE, as both pywebview's server and the dev static server open files.
   - **Failure scenario:** `world_layout.json` / `world_route.json` are replaced on every `serialize_chunks`; if the viewer is fetching one, the whole call fails.
   - **Fix:** retry briefly on PermissionError, or fall back to writing in place.

10. **Chunk lookups by hand** — low (convention) — PLAUSIBLE
    - **Copies:** `serializers/misc/blackbox_world.py:391` `_find_chunk` is an exact copy of `find_chunk`, and `:329` `chunk_headers` duplicates `iter_chunks` / `walk_chunks`.
    - **Hand-written loops instead of `find_chunk(s)`:**
      - `serializers/misc/blackbox_world.py:522-529`, `:594-600`;
      - `serializers/blackbox_world.py:876-879`;
      - `serializers/misc/nfsu_car.py:179-190`, `:429-433`, `:2226-2231`;
      - `serializers/misc/nfs6_ps2_world.py:40-43`;
      - `serializers/blackbox_textures.py:67-73`.
    - **Fix:** use `find_chunk` / `find_chunks` / `iter_chunks` of `resources/blackbox/chunks.py`.

11. **`serializers/misc/nfsu_car.py:819`, `:2022`, `:2034`** — low — PLAUSIBLE
    - **Defect:** the shared part files (`CARS/<group>/GEOMETRY.BIN`, `WHEELS/GEOMETRY_<brand>.BIN`) and their TEXTURES.BIN are read by hand, not through a `LinkedFile`, so the GUI can't show or re-pick them. `nfsu2_car_slots` uses a case-sensitive `os.path.isfile`, while `nfsu2_shared_part_export` uses `find_files_case_insensitive`.
    - **Failure scenario:** on a case-sensitive file system with other casing, car.json offers no shared parts.
    - **Fix:** `find_file_case_insensitive` at least; ideally `LinkedFile`s.

12. **`serializers/misc/nfs6_ps2_world.py:278-336`** — low (duplication) — PLAUSIBLE
    - **Defect:** `write_nfs6_ps2_meshes` re-implements `BlackBoxWorldSerializer._write_mesh`'s buffer writer (`add`, V flip, RGBA colours, uint32 indices), and the two already drift apart (atomic vs plain writes).
    - **Fix:** one shared buffer writer.

Not covered: a full `run.py convert` of a whole NFSU2 or NFSMW world (too slow), a check that every NFSMW world texture is found, and any test on Windows.

## 7. Track viewer

Paths are relative to `frontend/src/app/components/editor/eac/track-map.block-ui/`. The reviewer traced every finding by reading (no frontend run). Findings 1 and 2 were rechecked against the code.

1. **`track-map.block-ui.component.ts:2350`** (`ngOnDestroy`; the world is made at 470 and started at 576) — high — PLAUSIBLE (rechecked)
   - **Defect:** `ngOnDestroy` never disposes the `Gg3dWorld`, `this.map`, the icon `Points` layers or the sky texture. It doesn't disconnect the `ResizeObserver` (574) or clear `handleSyncTimer` / `chunkRequestTimer`.
   - **Why it stays alive:** gg-web-engine keeps every world in the static `GgWorld._documentWorlds` until `dispose()`, and its clock stays on the global requestAnimationFrame loop. The last map stays subscribed to the root `MainService.hideHiddenFields$`.
   - **Failure scenario:** close a track tab. Its world keeps rendering every frame to a detached canvas and keeps its WebGL context. After about 16 opened and closed 3D editors, the browser drops the oldest live WebGL context, which can belong to an open tab: that viewer goes blank.
   - **Late async work:** the `loadTerrainChunks(...).then(... loadPreview())` chain in `ngOnChanges` has no destroyed guard. A tab closed during a long NFSMW export still gets a new map in the dead world, and that map keeps asking the backend for sections.
   - **Note:** the missing dispose already existed on `main`; tabs now trigger it on every closed tab.
   - **Fix:** in `ngOnDestroy`, call `unloadPreview()`, dispose the sky texture and icon layers, disconnect the observer, clear the timers and call `world.dispose()`. Add a `destroyed` flag checked after each await.
   - **FIXED:** `ngOnDestroy` clears the timers and chunk requests, disconnects the observer, frees the lines, icon layers and sky texture, and disposes the world (with the map and the renderer's WebGL context) once its `init` resolved; a track exported after the close gets no map (`loadPreview`), a sky loaded after it is freed; spec `track-map.block-ui.component.spec.ts`.

2. **`nfs3-track.ts:26,36,260-261`** — medium — PLAUSIBLE (rechecked)
   - **Defect:** `routePoints` is a module-level variable shared by every NFS3 viewer. `areaShapes` / `handleArea` read it and ignore the `splinePoints` / `layout` arguments they are given.
   - **Failure scenario:** open two NFS3 `.frd` tracks in tabs. Each `loadLayout` overwrites the variable, and an edit in either tab runs `loadLayout` in both (see 6). Back in tab A, the area outline is drawn from B's slices. A selected vertex, light or prop then picks the "nearest" slice against B's positions, and the area panel shows and edits that slice.
   - **Fix:** `areaShapes: (_, n, points) => nfs3AreaShapes(points, n)`, and `handleArea` taking `layout?.splinePoints`. Delete the global.
   - **FIXED:** the adapter's `areaShapes` takes the viewer's own spline points and `handleArea` its layout's; the global is gone; spec `finds the area in the viewer's own slices…` (`nfs3-track.spec.ts`).

3. **`nfs3-track-area/nfs3-track-area.component.ts:131-152`** — medium — PLAUSIBLE
   - **Defect:** the component has no `linkedFiles` input. It resolves the COL, SPEEDSF.BIN and sound-bank ids only when `resourceId` changes, and `updateAreaPanels` passes only the inputs a component declares.
   - **Failure scenario:** on an NFS3 track, Linked files → pick another COL or SPEEDSF.BIN (or None). The export and the AI line overlay follow the pick, but the area panel keeps the old file's slice and AI lane. Typing a value there edits the old file, which opens in a tab marked unsaved.
   - **Fix:** add `@Input() linkedFiles`, reset `colId` / `speedsId` / `bankId` / `colSlicesPath` when it changes, and resolve them with `trackLinkedData` as the NFS2 and NFS4 areas do.
   - **FIXED:** `@Input() linkedFiles`; the COL, SPEEDSF.BIN and bank are resolved again (as picked, else as the backend reads them) when their picked paths differ from those read, as the NFS2 area does; spec `reads the slice of the COL picked in Linked files, none with None` (`nfs3-track.spec.ts`).

4. **`track-map.block-ui.component.ts:644-690`** (`loadPreview()` at 686) — medium — PLAUSIBLE
   - **Defect:** a new `resourceData` with the same id always throws the map away and rebuilds it. `MainService.saveResource` replaces the tab's data with what `save_file` reads back, so every save lands here.
   - **Failure scenario:** Cmd+S in a track or world tab shows the spinner and fetches and parses every loaded chunk, prop and mesh again. That takes seconds in an NFSMW world, and each rebuild leaks the old map's textures (see 5 and 7).
   - **Fix:** on a data-only change with the same id, run `refreshChangedChunks()` instead of `loadPreview()`, or keep the data reference in `saveResource`.
   - **FIXED:** new data of the same track (same id and schema, a map shown, `chunkExport`) runs `refreshChangedChunks()` on the chunk refresh chain: the map is kept, the chunks whose fingerprint changed reload; a reload (new schema) still rebuilds; spec `should keep its map when the same track's data comes again…`.

5. **`track-map.block-ui.component.ts:758-765`** (`setSkyTexture`) — medium — PLAUSIBLE
   - **Defect:** the previous `material.map` is never disposed.
   - **Failure scenario:** each sky load leaks a full sky texture in GPU memory: the first load, each Linked files pick, each texture edit in another tab and each save (see 4). Affects TNFS, NFS2, NFS3 and NFS HP2 PS2.
   - **Fix:** dispose the old map when it differs from the new one.
   - **FIXED** with 7.1: `setSkyTexture` disposes the map it replaces; spec `should give back the sky texture it replaces`.

6. **`track-map.block-ui.component.ts:587-595`** — medium (efficiency) — PLAUSIBLE
   - **Defect:** the chunk refresh runs on every `change$` of every file. On `main` it was filtered to the track's own id.
   - **Failure scenario:** with 2–3 track or world tabs open, an edit in any tab (an unrelated image, a car) makes every track viewer, hidden ones included, call `serializeChunks` over its loaded chunks. Each also re-fetches its layout, race objects and overlays and rebuilds its panels. This also drives the cross-tab overwrite in 2.
   - **Fix:** filter to the track's file, its `linkedFiles` and its kinds' `spatial_edit_resource` files (`isSameFile`). Optionally defer while `tabContext.active$` is false.
   - **FIXED:** the refresh takes the changes of the track's file and of its linked files only, a file in a linked folder too (`changesTrack`; every `spatial_edit_resource` file is a linked file); spec `should reload its chunks after a change of its file or of a file it links only`.

7. **`track-map.block-ui.component.ts:1517,1529`** — low/medium (memory) — PLAUSIBLE
   - **Defect:** the per-map subscriptions to `sceneOptionsChanged$` / `chunksChanged$` end only with `takeUntil(this.destroyed$)`. Every disposed map, with its terrain materials and texture images, stays reachable until the component is destroyed, which never fully happens (see 1).
   - **Failure scenario:** each Linked files pick, asset refresh, "Every section" toggle or save keeps one more map in memory.
   - **Fix:** end them in `unloadPreview`, e.g. `takeUntil(merge(this.destroyed$, map.disposed$))`.
   - **FIXED:** the map's subscriptions are `mapSubscriptions`, ended in `unloadPreview` and on destroy; spec `should let go of a map it unloads`.

8. **`track-map.block-ui.component.ts:2319-2343`** (Home at 2083, frame-all at 475) — low/medium — PLAUSIBLE (data probe)
   - **Defect:** for every adapter without `homeView` (TNFS, NFS2–NFS5, NFS HP2 PC and PS2), Home and "Frame all" put the camera at the origin (0, 0, 2.5) looking +Y. The skill and `PR_review.md` say Home goes to the area's road point (the start).
   - **Failure scenario:** on NFS4 Atlantic `Tr.frd`, the nearest slice is 254 m from the origin and slice 0 about 347 m away, so Home shows empty ground. TNFS AL1 happens to start at the origin, which hides it.
   - **Fix:** without `homeView`, select road point 0 and call `flyToArea()`.
   - **FIXED:** `placeRendererAtHome` without a home view selects road point 0 and flies to it (the origin only before the layout is known); spec `should go home to the start, the first road point, without a home view of its adapter`.

9. **`track-map.block-ui.component.ts:1753-1760`** (`syncIconHandles` at 1777) — low/medium — PLAUSIBLE
   - **Defect:** chunks loaded while an icon kind is off are never fetched for that kind, and turning it back on only calls `updateIconLayers()`.
   - **Failure scenario:** NFS4 / NFS5: uncheck Scene → Shown → Lights, fly elsewhere, check it again. The lights of the chunks loaded meanwhile stay missing until a chunk loads or unloads, or the edit mode changes.
   - **Fix:** call `scheduleHandleSync()` in `toggleIconKind` when a kind is turned on.
   - **FIXED:** `toggleIconKind` asks for the handles again when a kind is switched on; spec `should show the icons of the chunks loaded while their kind was switched off once it is switched on`.

10. **`track-map.block-ui.component.ts:884-889`** — low — PLAUSIBLE
    - **Defect:** the texture archive's `spherical.png` is loaded without `this.assetQuery`, which `loadBundledSky` (858) adds for exactly this reason.
    - **Failure scenario:** edit the horizon image in the FAM / QFS tab (TNFS, NFS2, NFS3). `refreshAssets` re-exports it, but the browser reuses the cached image at the same URL, so the old sky stays.
    - **Fix:** `loadAsync(skyPath + this.assetQuery)`.
    - **FIXED:** `loadTextureArchive` loads `spherical.png` with `assetQuery`; spec `should load its texture archive's sky again after the archive's images changed`.

11. **`track-map.block-ui.component.ts:727-749`** (also 678-690) — low — PLAUSIBLE
    - **Defect:** `onLinkedFilesChanged`, `ngOnChanges` and `refreshAssets` run `loadTerrainChunks` → `loadTextureArchive` / `loadPreview` with no load token.
    - **Failure scenario:** pick texture archive A, then B before A's export returns. If A finishes last, the map shows A's textures while the panel and backend use B.
    - **Fix:** one load token, checked after each await.
    - **FIXED:** `loadToken` per load (track opened, linked file picked, assets refreshed), checked after each await of `loadTerrainChunks` / `loadTextureArchive` / `loadBundledSky` and their callers; a texture archive still to load passes to the next load (`textureArchivePending`); specs `should show the texture archive picked last, whichever export finishes last`, `should load the texture archive of a track opened when its data comes again during the first load`.

12. **`track-route-panel/track-route-panel.component.ts:106`** — low — PLAUSIBLE
    - **Defect:** in `saveAsRace`, a `trackSlots` failure is an unhandled rejection.
    - **Failure scenario:** "Save as race…" does nothing, with no snack bar.
    - **Fix:** wrap it in the same try / snack bar as `saveTrack`.
    - **FIXED:** a `trackSlots` failure shows a snack bar ("Could not list the races to save as: …"); spec `track-route-panel.component.spec.ts`.

13. **`track-map.block-ui.component.ts:608-620, 921-954, 1044-1055`** — low (dead code) — PLAUSIBLE
    - **Defect:** every adapter sets `chunkExport: true`, so this code never runs: the third `change$` subscription, the `serializeResource(... maps__save_as_chunked ...)` branch, `loadChunkPositionsFile` and the `adapter.chunkExport` checks in `refreshAssets`.
    - **Fix:** delete it and make the chunk export the only path.
    - **FIXED:** `chunkExport` is gone from `TrackMapAdapter` and the adapters; the viewer always asks `serialize_chunks` for its chunks, the whole-export branch, its `change$` subscription and `loadChunkPositionsFile` deleted (cleanup, no spec first; the existing specs pass).

14. **Per-game adapters and area components** — low (duplication) — PLAUSIBLE
    - **`extraOf`:** three copies, in `blackbox-world.ts:109`, `nfs6-track.ts:71` and `nfs6-ps2-track.ts:68`.
    - **Fetching an export JSON by name from `serializedPaths`:**
      - the `load` closures: `nfs6-track.ts:83`, `nfs6-ps2-track.ts:77`;
      - `loadAiLine` / `loadAiLines`: `nfs4-track.ts:327`, `nfs5-track.ts:292`;
      - NFS2 `loadRoute`, `nfs3LoadLayout` and `nfs3AiOverlays`. NFS2 fetches `track_route.json` twice per refresh.
    - **`across()` and the area-shape builder** (right borders + reversed left borders + 4 posts): `nfs2-track.ts:45`, `nfs3-track.ts:46`, `nfs4-track.ts:73`, `nfs5-track.ts:159`.
    - **Run-of-slices line builders:** `tnfsLaneOverlays`, `nfs2LaneOverlays`, the NFS4 `runs`, the NFS5 `sectionLines`.
    - **The TNFS / NFS2 / NFS3 / NFS4 / NFS5 area components** each repeat:
      - `rounded` and `kmh`;
      - `set` / `setNumber` / `setInteger` (path reduce + `appendChanges`);
      - schema `description` lookups;
      - the `change$` → `markForCheck` subscription.
    - **Fix:** one `fetchExportJson(paths, name)` helper, one slice-helper module, and a shared base or helper for the area components.
    - **FIXED:** `track-export-files.ts` (`fetchExportJson`, `layoutExtra`: the three `extraOf`, every adapter's JSON fetch; NFS2's overlays take the layout's slices, one `track_route.json` fetch per refresh), `track-slices.ts` (`sliceAcross`, `roadOutline`, `sliceAreaShapes` of NFS3 / NFS4 / NFS5, `sliceRuns` / `keyedSliceRuns` of the TNFS, NFS2, NFS4 and NFS5 lane lines), `track-area-values.ts` (`roundedTo`, `kmhText`, `typedNumber`, `valueAt`, `fieldDescription`, `setValueChange`, `resourceChanges` in the five area components); specs `track-slices.spec.ts`, `track-area-values.spec.ts` (cleanup, no spec first; the existing specs pass unchanged).

Not covered: the area components' HTML templates line by line (only their bindings and handlers).

## 8. `frontend/src/nfs-three-lib/`

Paths are relative to `frontend/src/nfs-three-lib/`. `npx tsc --noEmit -p tsconfig.app.json` passes. The app-side `*-car-mesh-controller.ts` / `*track-props-controller.ts` have all moved into nfs-three-lib, so this section covers them. The import-rule, colour-space and stale-docs findings were rechecked.

### Correctness

1. **`blackbox-world-map-entity.ts:1482`** (also `:1595`) — medium — PLAUSIBLE
   - **Defect:** meshes are never released when their section unloads. `disposeChunk` deletes only `this.sections`, so `this.meshes` (geometry, per-part materials, controllers, instanced batches) grows for the entity's whole life.
   - **Failure scenario:** free roam across NFSMW's 720 or NFSU2's 393 sections keeps every mesh ever drawn on the GPU, and every camera move runs `fill()` over all of them. Memory and per-frame CPU grow without bound in an nfs-web session.
   - **Fix:** count references to each mesh per loaded section and `disposeMesh` the ones no loaded section uses (or evict by LRU).
   - **FIXED:** a section unloaded releases, at the next drawing, the meshes no loaded section's object has (`releaseUnusedMeshes`; a section reloaded at once keeps them), dropping them from `ps2EnvironmentMeshes` (now keyed by mesh key); spec "should release the meshes no loaded section draws…" in `blackbox-world.spec.ts`.

2. **`nfsu-car-mesh-controller.ts:1602`** and **`blackbox-world-map-entity.ts:1830`** — medium — CONFIRMED (three's `Color` run; rechecked)
   - **Defect:** flare colours are the game's display values (bytes / 255 × t) but go to `Color.setRGB` without a colour space, so three.js treats them as linear and the output pass brightens them.
   - **Failure scenario:** 0.35 (an NFSU brake-light flare at 0.7) is drawn as #a0a0a0 instead of #595959. Every partly lit NFSU / NFSU2 / NFSMW car flare and every world flare is too bright, and fades are not linear.
   - **Fix:** `setRGB(r, g, b, SRGBColorSpace)`, as `nfs6-car-mesh-controller.ts:1073` already does.
   - **FIXED:** both set the flare colour as sRGB (the screen shows the game's value); NFS HP2 PS2's flares were already right (their material outputs texel x colour itself). Specs "draws a flare in the game's colours…" (`nfsu-car-mesh-controller.spec.ts`) and "should draw a light flare in the game's colours…" (`blackbox-world.spec.ts`); the rule noted in the track-viewer skill.

3. **`nfs3-track-map-entity.ts:37`**, **`nfs4-track-map-entity.ts:80`**, **`nfs5-track-map-entity.ts:78`** (via `track-map-entity.ts:629`) — medium — PLAUSIBLE
   - **Defect:** every chunk with lights loads its own `glw0` / `glw3` / flare textures (`loadTexture` has no cache). They sit in ShaderMaterial uniforms, which `ThreeDisplayObjectComponent.dispose` never frees. Also, `track-light-glows.ts:252` makes a new fallback DataTexture per material.
   - **Failure scenario:** flying along an NFS3 / 4 / 5 track, each chunk load decodes and uploads 2+ new textures, and each unload leaks them until GC. The fallback DataTexture leaks whenever the image is missing.
   - **Fix:** cache one texture promise per image in the props controller and dispose it with the map; one module-level fallback, as `fce-car-lights.ts:289` has.
   - **FIXED:** `TrackPropsController.texture` loads each image once for every chunk (NFS3 / NFS4 glows, NFS5 flares) and `dispose` frees them, called by the new `TrackMapEntity.dispose`; one module-level fallback glow. Specs "<game>: loads each image once for every chunk, disposed with the controller" (`track-controller.spec.ts`) and "draws every glow with one round glow…" (`track-light-glows.spec.ts`).

4. **`blackbox-world-map-entity.ts:1184`** — medium/low — PLAUSIBLE
   - **Defect:** `applySceneLighting` updates the controllers in `this.meshes` only. The sky dome's `skyController` isn't there, so it is never updated.
   - **Failure scenario:** in an NFSMW world with the sky loaded, the viewer's day / night toggle relights the world, but `SKYDOME_XENON` keeps scattering light from the old sun direction.
   - **Fix:** also set `this.skyController.sunDirection = direction`.
   - **FIXED:** `applySceneLighting` sets the sky dome's controller's sun too; spec "should light the sky dome by the scene's sun as the world" (`blackbox-world.spec.ts`).

5. **`nfsu-car-mesh-controller.ts:1333`** — medium/low — PLAUSIBLE
   - **Defect:** the NFSU and NFSU2 car effects share NFSU's alpha reference (`<= 170.0`). `nfsuGameRules` (`nfsu-mesh-controller.ts:124`) and nfs-web's `cars-render.md` say NFSU2 takes 0x5f (`Texture_SetRenderStates` 0x5bcc30, the car effect's `BLENDSTATE`). The NFSMW car path already uses 95.
   - **Failure scenario:** an NFSU2 alpha-tested car texture with texels of alpha 96..170 (badges, grilles) loses texels the game draws.
   - **Fix:** use 95 when `this.nfsu2`.
   - **FIXED:** the car effect takes `nfsuGameRules(game).alphaReference` (NFSU2 0x5f, as speed2.exe 0x5bcc30's Render_SetAlphaTest(1, 0x5f) in nfs-web's decomp notes), in its program cache key too; spec "alpha tests NFSU's car textures above 0xaa, NFSU2's above 0x5f" (`nfsu-car-mesh-controller.spec.ts`).

6. **`blackbox-world-map-entity.ts:1191`** and **`:1526`** — low/medium — PLAUSIBLE
   - **Defect:** the culling frustum and the LOD focal length are recomputed only when the camera's `matrixWorld` changes. A new `viewportHeight` or projection (aspect after a resize) doesn't mark the entity dirty.
   - **Failure scenario:** toggle the sidebar (N) or resize the window with the camera still. Objects at the newly exposed edges stay culled and LOD slots stay wrong until the camera moves.
   - **Fix:** set `dirty` when `viewportHeight` or `camera.projectionMatrix` changes.
   - **FIXED:** the objects are drawn again when the camera's projection (`lastProjection`) or the view's height changes; spec "should test the objects against the view again after a resize, the camera still" (`blackbox-world.spec.ts`).

7. **`blackbox-world-map-entity.ts:1165`** — low — PLAUSIBLE
   - **Defect:** `drawObjects` runs on the entity's `tick$` (`MapGraph3dEntity`'s `POST_RENDERING`, 1200), after the frame is rendered, so instances are culled and LOD-ed for the previous frame's camera.
   - **Failure scenario:** during a fast pan, objects at the leading edge pop in one frame late.
   - **Fix:** fill the batches from the trigger mesh's `onBeforeRender`, or at a tick order before `RENDERING`.

8. **`blackbox-world-map-entity.ts:1657`** (with `:2095`) — low/medium — PLAUSIBLE
   - **Defect:** `ps2EnvironmentMeshes` only grows: meshes are never unloaded, and `reloadMeshes` doesn't remove entries.
   - **Failure scenario:** once a fire truck or gas tanker mesh has loaded on NFS HP2 PS2 location 1/2, every later frame re-renders the whole world `group` into a cube face, even with no such mesh in view. That is a second render of the world per frame.
   - **Fix:** render the cube only when an environment-pass mesh has instances drawn this frame (count them in `fill`).

9. **`track-map-entity.ts:472`** — low — PLAUSIBLE
   - **Defect:** `failedChunks` is never pruned when a node leaves the load window, and `retryFailedChunks` loads all of them.
   - **Failure scenario:** chunks that failed far behind the camera are loaded after every edit, and stay loaded until the nearest node changes, because retries bypass the engine's stale check.
   - **Fix:** retry only nodes in the current window, or drop nodes from `failedChunks` when they leave it.

### Resource leaks (low)

10. **`blackbox-world-map-entity.ts:2017`** — low — PLAUSIBLE
    - **Defect:** `disposeMesh` never disposes `part.mirroredMaterial`, the BackSide clone.
    - **Failure scenario:** each `reloadMeshes` of an NFSMW mesh with culled parts leaks that material and its program reference.
    - **Fix:** dispose it when it differs from `part.material`.

11. **`nfsu-mesh-controller.ts:937`**, **`nfs6-ps2-car-mesh-controller.ts:1131`**, **`track-map-entity.ts:361`**, **`texture-animation.ts:35`** — low — PLAUSIBLE
    - **Defect:** `TextureAnimationFrames` clones are never disposed. In the world, each mesh's controller loads its own frames with its own `TextureLoader`, bypassing the shared `options.texture` cache and `assetQuery`. `load(name).then(...)` has no `.catch`.
    - **Failure scenario:** frames are duplicated per mesh and served stale after a texture edit. A missing frame raises an unhandled rejection.
    - **Fix:** load frames through `options.texture`, keep the clones and dispose them in `dispose()`.

12. **`track-map-entity.ts:194`** — low — PLAUSIBLE (moved code, already on `main`)
    - **Defect:** `TrackMapEntity` has no `dispose` override, so terrain textures, placeholder textures and animation frames are never disposed.
    - **Failure scenario:** they leak each time the GUI rebuilds the map ("Every section" toggle, a save; see 7.4) and each time nfs-web swaps tracks.
    - **Fix:** override `dispose()` to free the `terrainMaterials` maps, `shadedTerrainMaterials` and the frames.

### Per-frame cost and allocations (low)

13. **`nfsu-car-mesh-controller.ts:1112`** (from `tickWheels` at `:1173`) — low — PLAUSIBLE
    - **Defect:** each NFSMW car frame with `speed ≠ 0` runs `placeWheels` over every wheel / brake entry, hidden LODs and rims included. Each wheel matrix calls `wheelMeshSize()` → `geometry.computeBoundingBox()` on the rim and allocates ~8 `Matrix4`.
    - **Failure scenario:** tens of bounding-box passes over the rim per frame, repeated for each wheel or brake draw that sees a new `performance.now()`.
    - **Fix:** cache the rim size per chosen part, and skip hidden meshes.

14. **`nfsu-car-particles.ts:272`** — low — PLAUSIBLE
    - **Defect:** `groups.set(key, [...(groups.get(key) ?? []), p])` is quadratic, and the full 2048-quad buffers are re-uploaded every frame.
    - **Failure scenario:** about 2M element copies per frame at the 2048-particle cap.
    - **Fix:** push into the existing array, and use `addUpdateRange` for the used quads.

15. **Per-frame allocations in render callbacks** — low — PLAUSIBLE
    - **`blackbox-world-map-entity.ts`:**
      - `:1531-1538`: new `Vector3` / `Frustum` / `Matrix4` per camera move;
      - `:1640`: `{...o}` per reflected object;
      - `:1767-1771`: new `Vector3`s per marker flare;
      - `:1804`, `:1809`, `:1826`: clones and `{...layer}` per flare layer;
      - also `:1718` and `:1651-1656`.
    - **The car controllers:** `nfsu-car-mesh-controller.ts:1590`; `nfs6-ps2-car-mesh-controller.ts:1052`, `:1057`; `fce-car-lights.ts:638`, `:652`, `:702-705`.
    - **`sceneSkyCube`:** a `new Matrix4()` per mesh draw through `NfsuMeshController.updateScene`, one per batch in the world.
    - **Fix:** hoist scratch objects.

16. **`fce-car-lights.ts:616`** — low — PLAUSIBLE
    - **Defect:** unlit glows only get `opacity = 0`, so every sprite still costs a draw call each frame.
    - **Failure scenario:** about 20 draw calls per FCE4 car, times the traffic in nfs-web.
    - **Fix:** `visible = false` while unlit.

17. **`fce-car-lights.ts:712`** — low (colour space) — PLAUSIBLE
    - **Defect:** beam vertex colours are display values written to a linear attribute, while the glows use `setHex`, which is sRGB-correct.
    - **Failure scenario:** FCE4's coloured beams (O = 0xe4a400) come out lighter, and the fade is not linear.
    - **Fix:** convert with `SRGBToLinear` before writing the attribute.

### Import rule and docs

18. **`blackbox-world-map-entity.ts:2`**, **`track-map-entity.ts:27`**, **`track-props-controller.ts:3`**, **`track-light-glows.ts:2`**, **`nfs5-track-flares.ts:2`** — low — CONFIRMED (rechecked)
    - **Defect:** these import `@gg-web-engine/three`, while the README, CLAUDE.md and the `track-viewer-and-3d-export` skill allow only `three`, `@gg-web-engine/core` and `rxjs`. Every other import is relative within the lib or `three` / `three/examples/jsm`, and there are no specs.
    - **Version note:** nfs-web has `@gg-web-engine/three` 0.0.92, while TailsLab is on ^0.0.89.
    - **Fix:** add `@gg-web-engine/three` to the rule in the README, CLAUDE.md and the skill (the entities need `ThreeTypeDoc` / `ThreeDisplayObjectComponent`).

19. **`CLAUDE.md`** ("Conventions worth knowing", the nfs-three-lib bullet) and **`.claude/skills/track-viewer-and-3d-export/SKILL.md:84`** — low — CONFIRMED (rechecked)
    - **Defect:** both still say the car mesh / props controllers live in `frontend/.../editor/eac/` and are copied into nfs-web. None remain there: all are in `nfs-three-lib`.
    - **Fix:** delete those sentences.

### Duplication within nfs-three-lib (low)

20. **Duplicated helpers** — low — PLAUSIBLE
    - **Round-falloff DataTexture generators:** three copies, in `fce-car-lights.ts:289`, `track-light-glows.ts:233` and `nfs5-car-mesh-controller.ts:1778`.
    - **Camera-facing flare quads** (per-flare Mesh + `onBeforeRender`: right / up, offset, depth, tanHalf): near-identical in `nfsu-car-mesh-controller.ts:1532-1611` and `nfs6-ps2-car-mesh-controller.ts` `setupFlares`.
    - **`track-light-glows.ts` and `nfs5-track-flares.ts`** share their scaffolding: the per-chunk entity, `CORNER_UVS`, an identical `FRAGMENT_SHADER` and the lit-attribute-by-tick update.
    - **Sky-cube uniforms and the `nfsuMapSrgb` texel GLSL:** duplicated between `NfsuMeshController` and `NfsuCarMeshController`, twice in the latter.
    - **Fix:** shared helpers in nfs-three-lib.

Not covered: the unchanged parts of moved code (the rest of `nfs5-car-mesh-controller.ts`, `scene-sky.ts`, `nfs1-model-utils.ts`) got a light pass. The GLSL was checked by reading against WebGL2 rules, with no GPU run.

## 9. Shared editors and block UIs

Paths are relative to `frontend/src/app/components/editor/`. Findings 1 and 4 were rechecked against the code. Probes: `/private/tmp/claude-501/-Users-andy-Development-nfs-resources-converter/a9a47259-9738-4948-b7f9-d0d53a69ce64/scratchpad/probe/` (`lod-reset.ts`, `geo_lod.py`).

1. **`common/model-editor/model-editor.component.ts:470-479`** (world made at 426, ResizeObserver at 442) — high — PLAUSIBLE (rechecked)
   - **Defect:** `ngOnDestroy` never calls `world.dispose()`, never removes or disposes the entity, and never disconnects the ResizeObserver. gg-web-engine keeps every world in `GgWorld._documentWorlds` and ticks it from the global requestAnimationFrame clock until `dispose()`.
   - **Failure scenario:** in `AL1_001.FAM`, switch between an ORIP entry and a SHPI entry. `EditorComponent` destroys the component when the block class changes, and closing a tab destroys it too. Each destroyed editor keeps its WebGL context, renderer, scene, meshes and textures, and keeps rendering into a detached canvas. CPU and GPU use grow with each switch, and after about 16 leaked editors the browser starts dropping WebGL contexts, open tabs' included. The same leak as the track viewer (7.1); the old obj-viewer had it too, and tabs make it frequent.
   - **Fix:** `replaceEntity(null)`, then `world.dispose()`, then disconnect the observer.
   - **FIXED:** `ngOnDestroy` disconnects the observer, drops a model still loading (`loadToken`) and disposes the world (with the model's entity and the renderer's WebGL context) once its `init` resolved; spec `model-editor.component.spec.ts`.

2. **`eac/geo-geometry.block-ui/geo-geometry.block-ui.component.ts:63`** (and `ngOnDestroy` at 132) — high — PLAUSIBLE
   - **Defect:** every model load makes a new `Nfs2CarMeshController` and never disposes it. It is not kept in a field, so neither the next load nor `ngOnDestroy` can release it.
   - **Failure scenario:** each reload leaks the controller's materials, depth meshes and voodoo environment texture. Once wheel speed, steering or braking is set, its `startPreview()` runs a 64 Hz `setInterval`, and `PreviewControlValues.restore` hands the value to each new controller after every edit. So every vertex move adds one more permanent 64 Hz timer, and under zone.js each one triggers app-wide change detection. The timers outlive the closed tab.
   - **Fix:** keep the controller in a field and dispose it in the next `onObjectLoaded` and in `ngOnDestroy`.
   - **FIXED:** every model component keeps its controller in a `ShownModelController` (`common/model-editor/shown-model-controller.ts`), disposed with the next model and the component, with its controls' timers; spec `geo-geometry.block-ui.component.spec.ts`.

3. **`blackbox/nfsu-bin-geometry.block-ui/nfsu-bin-geometry.block-ui.component.ts:197, 218`** (module constants at 69-107) — medium — CONFIRMED (Node probe of `ModelVisibility`; the Angular wiring traced)
   - **Defect:** `onObjectLoaded` assigns a new `previewViewFilters` array on every load. The editor's `viewFilters` setter then calls `ModelVisibility.setFilters` → `ViewFilter.setMeshes(meshes, false)`, which resets the choice to the first group. Separately, `LOD_FILTER` / `PARTS_FILTER` are module constants whose `checkedIndex` is changed in place.
   - **Failure scenario:** on an NFSU / NFSU2 / NFSMW `GEOMETRY.BIN`, pick LOD "B" (or Parts "Body kits"), then move a vertex or pick a linked file. After the reload the view is back on LOD A / "Stock". Also, every NFSU editor in every tab shares the filters' state through the module constants.
   - **Fix:** assign only when the set of filters changes (as the EAGL component's `onExported` does), and give each instance its own copies.

4. **`common/list-panel/list-panel.component.ts:25-26`** — medium — PLAUSIBLE (rechecked)
   - **Defect:** `HiddenLists` is `providedIn: 'root'`, so every tab shares the hidden lists. `FileTabComponent` provides only `FileTabContext`.
   - **Failure scenario:** maximize the 3D editor in tab A. Tab B's archive list is hidden too, and its shell shows as maximized. Closing tab B then runs `ListPanelComponent.ngOnDestroy` → `restoreFrom(0)`, and tab A's list comes back by itself.
   - **Fix:** add `HiddenLists` to `FileTabComponent`'s `providers`.

5. **`common/spatial-edit/spatial-edit.controller.ts:1026`** (`onDragMove` → `updateOverlays`, 713-718) with **`common/model-editor/model-editor.component.ts:612-618`** — medium (efficiency) — PLAUSIBLE
   - **Defect:** every pointer move of a gizmo drag rebuilds the outline geometry of every polygon. That allocates corner `Vector3`s per polygon, runs `isShown(p, true)` per polygon (a `Set` intersection per corner) and rebuilds the normal lines of every shown vertex. The same full rebuild runs at 15 Hz while an outliner animation or a `playStep` slider plays in an edit mode (`refreshEditVisibility`, 809-812 and 870-878).
   - **Failure scenario:** in polygon mode on a car with tens of thousands of triangles (NFS5, NFSU), a drag lags.
   - **Fix:** during a drag, update only the outline segments of polygons touching moved vertices, in place in the position attribute. Cache each polygon's shown state until visibility changes.

6. **`eac/eagl-model.block-ui/eagl-model.block-ui.component.ts:241-261`** (used at 143, 203) — medium/low — PLAUSIBLE
   - **Defect:** environment maps and glow textures are cached by URL for the component's whole life, while the export writes them under fixed names (`textures/common.png`, location and glow names).
   - **Failure scenario:** pick another `Cars/common.fsh` in Linked files, or edit its images in its tab. The model is exported again, but the car keeps the old environment map and glows, which breaks the checklist's "the view follows the pick".
   - **Fix:** dispose and clear the cache in `onExported`, or key it by export.

7. **`common/spatial-edit/spatial-edit.controller.ts:1037-1085`** (with `setHandles` at 373) — low/medium — PLAUSIBLE
   - **Defect:** `commit()` awaits `host.commit`, then calls `host.preview(stored)` and `applySelection(stored)` without checking whether the edit kind changed meanwhile.
   - **Failure scenario:** release a vertex drag and press 3 (Dummies) before the backend answers.
     - `handlesPreview` is emitted with kind `dummy` but vertex ids, so the FCE `moveDummy('3', …)` moves a light.
     - The stale vertex selection is applied, and `setHandles(dummies)` then maps it by id (`'3'` → dummy `'3'`). A dummy the user never picked is now selected, and a G drag moves it.
   - **Fix:** remember the kind at `startMove`; if it changed, skip the preview, marker and selection updates.

8. **`eac/orip-geometry.block-ui/orip-polygon-properties/orip-polygon-properties.component.ts:305-313`** — low/medium — PLAUSIBLE
   - **Defect:** `setOwnImage` emits `set polygon_textures/<k>` with indices taken before the `array_insert`s of the same bundle, so an earlier insert at an index ≤ k shifts the item.
   - **Failure scenario:** take an ORIX model with per-polygon materials A (items 0-1) and B (item 2). Select a polygon of A without an image of its own and a polygon of B that has one, then pick an image.
     - The new item is inserted at 2, and the `set` writes item 2, which is now the new item.
     - B's polygon keeps its old image.
     - Undo writes the wrong name.
   - **Fix:** emit the sets before the inserts, or shift k by the inserts before it.

9. **`eac/geo-geometry.block-ui/geo-geometry.block-ui.component.html`** (no `meshPartFunction`) with **`resources/eac/geometries/nfs2.py`** (no `mesh_vertex_part` / `mesh_polygon_part`) — low/medium — CONFIRMED (114 positions of `MCF1.GEO` are shared between parts); the editor behaviour traced
   - **Defect:** GEO handles carry no part, so each handle is matched to every mesh with a vertex at its position.
   - **Failure scenario:** a drag previews moving the other part's vertex too, but only the picked part's vertex is stored, so the other part snaps back after the reload. A hidden part's handles stay shown and pickable through the neighbouring part's mesh.
   - **Fix:** return the part index from the backend, and give the component a `meshPartFunction` from the `part_<lod>_<n>_` mesh names.

10. **`common/model-editor/model-editor.component.html:96, 200`** — low — PLAUSIBLE
    - **Defect:** the radio names `filter_<f>` and `control_<i>_<j>` are global to the document, and editors in hidden tabs stay alive.
    - **Failure scenario:** picking a radio in tab B unchecks the radio of the same name in tab A. Angular doesn't re-check it, since its bound value didn't change, so tab A's LOD or control radio shows nothing checked.
    - **Fix:** add a per-instance id to the names.

11. **`common/spatial-edit/spatial-selection-panel/spatial-selection-panel.component.ts:123, 148`** with **`spatial-edit.controller.ts:482`** — low — PLAUSIBLE
    - **Defect:** a typed value applies all three inputs, which hold the pivot rounded to 4 decimals. With one rotated handle, the rotation rounded to 0.01° is applied again too.
    - **Failure scenario:** typing X also moves every selected handle along Y and Z by up to 5e-5, even along an axis the kind doesn't translate (its input is disabled), and records a change.
    - **Fix:** change only the edited component of the current pivot and rotation.

12. **Unguarded async `onObjectLoaded`** — low — PLAUSIBLE
    - **ORIP:** `eac/orip-geometry.block-ui/orip-geometry.block-ui.component.ts:162-184` awaits before it disposes and creates the controller. A slower earlier load can dispose the newer controller and bind the controls to the removed model.
    - **The others** dispose first and then await, so overlapping loads leak one controller that is never disposed:
      - CRP: `eac/crp-geometry.block-ui/crp-geometry.block-ui.component.ts:189-205`;
      - FCE: `eac/fce-geometry.block-ui/fce-geometry.block-ui.component.ts:119-158`;
      - NFSU BIN: `blackbox/nfsu-bin-geometry.block-ui/nfsu-bin-geometry.block-ui.component.ts:188-212`;
      - EAGL: `eac/eagl-model.block-ui/eagl-model.block-ui.component.ts:110-135`;
      - NFS HP2 PS2 car: `blackbox/nfs6-ps2-car.block-ui/nfs6-ps2-car.block-ui.component.ts:73-96`;
      - `nfsu-solid` and `nfs6-ps2-mesh`.
    - **Timers:** the paint debounce timers (crp:751, fce:417, geo:69) are not cleared on destroy, and fire on the disposed controller.
    - **Fix:** a load token checked after every await, disposing the stale load's controller; clear the timers in `ngOnDestroy`.
    - **FIXED:** `ShownModelController` numbers the loads: a load overtaken by the next one or by the destroy makes no controller, the paint debounce and TNFS tyre timers end with the controller (all nine model components); specs `orip-geometry.block-ui.component.spec.ts`, `crp-geometry.block-ui.component.spec.ts`.

13. **`common/model-editor/polygon-properties/polygon-properties.ts:56-61`** — low — PLAUSIBLE
    - **Defect:** the `change$` handler is not debounced, so `update()` / `refresh()` run once per changed id, and a bundle (ORIP "Texture coordinates" over many polygons, `setOwnImage`) refreshes O(ids × polygons) synchronously. Also, the raw `id.startsWith(resourceId)` matches sibling entries (`children/1` against `children/12`).
    - **Fix:** buffer or debounce it as `ModelPreviewExport` does, and match on a path boundary.

14. **`common/model-editor/model-editor.component.ts:1072`** and **`503-506`** — low — PLAUSIBLE
    - **Defect:** `previewStart` builds a new `MeshVertexLookup` over the whole model at every drag or typed move, although `this.meshVertices` already indexes it. A reload that finishes during a drag swaps the entity while `previewVertices` still point at the old meshes.
    - **Failure scenario:** a stutter at each drag start on big models. If the reload finishes mid-drag, the drag stops deforming the model on screen.
    - **Fix:** reuse `meshVertices`, and defer the swap until the drag ends.

15. **`common/asset-links/asset-links.component.ts:74-80`** and **`common/model-editor/model-preview-export.ts:69-73`** — low — PLAUSIBLE
    - **Defect:** any change of any file in any tab triggers backend calls (`spatialTextures` / `spatialModels`, `linkedFiles`) from every live editor. In asset-links, `takeUntil` comes before `debounceTime` / `switchMap`, so an input change or destroy flushes the pending debounce and still runs `load()`.
    - **Fix:** filter by the files concerned, and put `takeUntil` last.

16. **Duplication that belongs in `common/model-editor`** — medium (maintainability) — PLAUSIBLE
    - **Preview logic:** the same `ngOnChanges` code (on `resourceId`: clear the selection and `preview.load(true)`; on `resourceData`: `preview.load(false)`) and `preview.destroy()` are copied in 9 block-uis: orip, fce, crp, geo, eagl, nfs6-ps2-car, nfs6-ps2-mesh, nfsu-solid, nfsu-bin.
    - **Dummy moves:** `onHandlesPreview` (dummy → `controller.moveDummy`) is copied in 5. Every controller implements `CarMeshController`, so the editor could take a `carController` input and do this, with `carFeatureControls`, itself.
    - **Templates:** `selectedPolygons` and the same 6 polygon-properties inputs are repeated in 8 templates.
    - **Helpers:** `loadJson` (eagl / nfs6-ps2-car), `loadTexture` / `loadAsset` and `debounced` (crp / fce) are duplicated.
    - **Polygon properties:** the EAGL, NFSU and NFS HP2 PS2 classes are nearly identical (`values`, `setUv`, the exported-textures lookup).
    - **`ensureDataPath`:** `ModelEditorComponent.updateSelectionDetail` (1010-1022) re-implements it from `spatial-edit.types.ts:182`.
    - **Fix:** a `ModelBlockUiBase` owning the preview, a `carController` input on the editor, and one Black Box polygon-properties class.

Not covered in depth: the per-format polygon-properties templates, the minimap, spatial-edit toolbar and entry-list templates and styles, and the small NFS5 data-editor diffs (`nfs5-files`, career, cars, parts).
