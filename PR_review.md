# PR review: the 3D editors (branch `improve-3d-editors`)

The branch makes every GUI 3D editor work the same way, for props, cars, tracks and worlds of every game. A user who has
learned one editor can work in any other. It also adds:

- track editors: a race route edited over the whole map and saved as another race;
- several files open as tabs in one window, with linked files opened, edited and saved in their own tabs;
- "Edit texture" / "Edit model" from a selection to the file holding it;
- files dropped on the window opening in tabs.

The user goes through the checklist below by hand, plays with each sample and reports findings one at a time.

## For the agent fixing a finding

1. **Reproduce it.** `./test.sh <game> <kind>` opens a sample (see the checklist) in the GUI in dev mode: `run.py --dev`
   on the Angular dev server at port 4200, started when it isn't running. `./test.sh` alone lists the samples. The dev
   server on 4200 is the user's: never stop or restart it. For your own GUI checks, run a browser-automated instance
   on other ports (`QA/TEST_ENVIRONMENT.md`, e.g. 4300 / 8001) and look at screenshots.
2. **Load the skill of the area** before changing code (CLAUDE.md, "Game and format notes"). The 3D editors and
   `nfs-three-lib` are in `track-viewer-and-3d-export`, spatial edits in `read-block-framework`.
3. **Fix it where it lives.** What every 3D editor shares is written once (`frontend/src/app/components/editor/`):
   - `common/model-editor`: `Editor3dShellComponent` is the layout, `ModelEditorComponent` the model editor,
     `ModelPreviewExport` the export, plus `polygon-properties/` and `car-preview-controls.ts`;
   - `common/spatial-edit`: handles, picking, the gizmo, `SelectionOrbit`;
   - `common/minimap`, `common/compact-fields`, `common/linked-files`, `common/asset-links`;
   - `eac/track-map.block-ui`: the track viewer, with per-game adapters in `track-map-adapters.ts` and the files next
     to it;
   - backend: `library/spatial_edit.py`.
   A component holds only what is specific to its format. A fix to a shared piece is checked on every sample it
   touches.
4. **Tests:** both suites green (`./.venv/bin/python -m unittest`; in `frontend/`:
   `npm run test -- --watch=false --no-progress --browsers=ChromeHeadless`). Unit tests never read `games/`: a test
   needing a real file uses a small copy in `test/samples/`.
5. **Docs:**
   - update the skill to the current state (no change-log prose);
   - regenerate `resources/*.md` with `generate_resource_doc.py` when block descriptions change;
   - update this file's checklist entry when what it describes changes.
6. **Decompilation:** notes, Ghidra annotations and probe scripts go to `../nfs-web/decomp/<game>/port-work/`. Leave
   them uncommitted there. TailsLab gets format findings only.
7. **nfs-web:** `frontend/src/nfs-three-lib/` and the car mesh controllers are copied into nfs-web as they are: keep
   them free of GUI services. nfs-web runs only TNFS live; the other games' export names may change.
8. **Commit** each fix on its own once the user confirms it: a short message, no Co-Authored-By / Claude-Session
   lines.
9. **Game data:** what the game reads that is derived from an edited thing follows the edit (core: the NFS5 wall edges
   and racing lines, the NFS HP2 PC floors). Warnings about game data an edit left out of date are an add-on,
   `library/edit_warnings/` with `frontend/.../common/edit-warnings/` ("Game data" in the track viewer's sidebar):
   nothing else may depend on it. To remove it, delete those two folders and the lines naming them:
   `bridge.expose(edit_warnings)` and its import in `api/api.py`, `editWarnings` in both API delegates, and
   `<app-edit-warnings>` with its import in the track viewer.

## Everywhere

- [ ] **Tabs:**
  - open a second file (File → Open, Recent files, drag and drop from the file manager): a tab bar appears, and the
    first editor keeps its camera and selection when you come back;
  - Save, Reload and Close act on the active tab, and closing with unsaved changes asks; saving a track or world
    keeps its map (no spinner, the chunks shown stay);
  - with one track tab open, open and close 20 other 3D editors (tracks, models; or switch an FAM between ORIP and
    SHPI entries): the open track still draws, since a closed editor gives its WebGL context back;
  - Undo goes back through the window's one history and shows the tab the change was made in. An NFSMW road moved
    in the world editor (a change of the stream file only) stays in the world's tab.
  - A page reload (Cmd+R, or the 4200 dev server's reload after a rebuild) brings the tabs back, the active one
    active, with their unsaved changes and the undo history, without asking first (only the Linux window asks: its
    reload ends the app).
- [ ] **Edits of other files:** an edit that changes another file opens it in a tab marked unsaved, and saving the
  first file never writes it. Try it with an NFS2 COL road edit (`nfs2 track`, mode Road).
- [ ] **Linked files panel:**
  - each file has an Open button and a mark (disk / tab / tab ●);
  - another file can be picked, and the view and the export follow the pick.
- [ ] **Edit texture / Edit model:** from a selected prop, terrain vertex or polygon, the button opens the file
  holding the texture or model and selects it there. An edit there redraws the track or model.
- [ ] **Opening from the OS:** open a file from the OS while TailsLab runs. It opens in a new tab of the running
  window (macOS Finder; `run.py <file>` on every platform).
- [ ] **Drag and drop (macOS, Windows):** drop files on the window. "Drop to open" shows while dragging, and each file
  opens in a tab.
- [ ] **Game data (track viewer sidebar):** "Nothing the game reads is out of date" on the game's tracks (NFS5, NFS HP2
  PC; no section for the others). A warning appears a second after an edit leaves derived data out of date, e.g. an
  end of a wall edge moved in the `.edg` tab of an NFS5 track.

- [ ] **Environment effects switch off:** every effect of a track's environment has an On / Off choice in "Scene",
  on as the game draws it: fog and sky (NFSU, NFSU2, NFSMW), road reflection (NFSU, NFSU2), light flares (NFSU2,
  NFSMW), wind sway (NFSMW), light glows (NFS3, NFS4), light flares (NFS5), road specular and environment map (NFS HP2
  PS2).

## Props

- [ ] `tnfs prop`: ORIP props of `AL1_001.FAM`. Vertex and polygon modes, polygon properties (material, flags, UVs
  on the image).
- [ ] `tnfs_psx prop`, `skyline prop`: ORIX props of `ZAL1_POR.FAM`. The same, with the PSX flags and per-polygon
  images.
- [ ] `nfs2 prop`: `LOG.GEO`.
- [ ] `nfs3 prop`: `CONE.FCE`.
- [ ] `nfs4 prop`: `HayBale.fce`.
- [ ] `nfs5 prop`: the showroom `dealer2a.crp`. Level 0 only, no level of detail slider, the glares.
- [ ] `nfs6 prop`: actor `Tr00/Model1/model.o`.
- [ ] `nfs6_ps2 prop`: `TRACKB11.LZC`, the chunk list under the track viewer: FIRETRUCK_00, TRACK_HELICOPTER, signs. The
  game's shading, and the texture packs as linked files.
- [ ] `nfsu prop`: `STREAML1RA.BUN`, a start / finish line. The game's effects.
- [ ] `nfsu2 prop`: `STREAML4RH.BUN`, a traffic cone (`STREAML4RB.BUN`: runway lights blinking, alpha-tested trees).
- [ ] `nfsmw prop`: `STREAML2RA.BUN`, a normal-mapped barrier (`College_Trees`, `Objects_PART0`).

## Cars

Every car:
- "Car features" first, the same section for every game (`CarMeshController`, `carFeatureControls`): wheel speed,
  steering, headlights, brake and reverse lights, siren, nitrous and damage, each where the game has it. The game's
  own controls follow in sections of their own.
- The lights as the game draws them.
- The dummies (the points the lights are drawn at) moved in the Dummies mode, the lights following the drag.
- Vertex / polygon / normal editing.

- [ ] `tnfs car` (`P911.CFM`), `tnfs_psx car` (`ZP911.VSM`, open `p911.por`), `skyline car`, `saturn car`. Brake lights,
  siren of the cops. The PSX traffic cars show no car controls, as in the game.
- [ ] `nfs2 car`: `MCF1.GEO`. Levels of detail sharing vertex positions. With the wheels turning, moving vertices
  again and again keeps one car preview running, and closing the tab stops it.
- [ ] `nfs3 car`: `Diab/car.viv`. Headlights off / low / high with the pop-up lights, braking, the cops' siren, fog
  density.
- [ ] `nfs4 car`: `Elni/car.viv`. Headlights, braking, reverse, siren, damage (a moved vertex keeps its dent), window
  flags.
- [ ] `nfs5 car`: `356_1.crp`.
  - Showroom tab: level 0, convertible top, doors, hood, trunk, spoiler.
  - Race tab: driver, view, level of detail without the showroom's level, replay, lights, damage, night.
  - "NFS5 part variants", glares.
- [ ] `nfs6 car`: `911t/car.viv`. Glows at the skeleton's bones (braking, reverse, siren); the bones as dummies.
- [ ] `nfs6_ps2 car`: `911TURBO/GEOMETRY.BIN`. Flares and `_ON` textures (headlights, night, braking, reverse, siren).
- [ ] `nfsu car`: `350Z/GEOMETRY.BIN`. Parts per slot, paint and 4 vinyls, brake lights and flares, nitrous and damage,
  day / night.
- [ ] `nfsu2 car`: `SKYLINE/GEOMETRY.BIN`. Parts by car slot (wide body kits, shared spoilers, rims by brand), skin with
  swatch paints, window tint, headlight bulb, hood open.
- [ ] `nfsmw car`: `RX8/GEOMETRY.BIN`. Body kits, spoilers, rims, wheels of `attributes.bin`, skin, flares with reverse
  lights, cops' sirens, nitrous, damage.

## Tracks

Every track: the 3D editor layout, "Map" (minimap: click / drag picks a road point), "Scene" (LOD, race objects,
overlays, "Race time": every animation drawn at it as the game from the race start, pause / play, back to 0 s),
"Selection" with the area's sections. The overlays and the area's lines are 2.5 px wide at any screen size. Two
cameras, switched by the buttons in the view header or C, the view staying where it is:
- Free (the start): a click on the view locks the pointer, the mouse looks around, WASD flies (E / Q up / down, Shift
  faster), Esc releases it. It selects nothing: switched to in an edit mode, it goes back to View; the area is picked
  on the minimap. C while flying switches to orbit.
- Orbit: picking an edit mode switches to it, and it stays back in View. Right drag (in View a left drag too) turns
  around the selection, with nothing selected around the point where the middle of the view meets the ground plane
  Z = 0, at most 50 m ahead (farther, or looking level or up: the point 50 m ahead); the wheel zooms, Shift + drag pans; in View a click picks the area.

- [ ] `tnfs track`: `AL1.TRI`. The area (a road point: chunk outline, terrain row, verge and barrier posts), edit modes
  Props / Terrain / Road, "Props of chunk n", "Edit texture" / "Edit model" into the FAM. The terrain chunk's texture
  ids and fence texture show thumbnails of their images; a click on one opens the images to pick another.
- [ ] `tnfs_psx track`, `skyline track`: `ZAL1.TRI`. As TNFS, with the console's files: time of day A / B / C and the
  rally textures picked in Linked files, model props of `_POR.FAM`, the thumbnails of the PSH images.
- [ ] `nfs2 track`: `TR02.TRK`.
  - Edit modes: Props, Terrain, Road (COL), Track props (COL), Sounds, Points.
  - The slice area: lanes, walls, AI speed; overlays: lanes, AI racers' lane.
  - The sky.
  - Animated props loop as the game plays them: `TR05.TRK`'s windmills turn on without turning back at the loop's
    end, its roller coaster car and `TR03.TRK`'s monorail run from the race start ("Race time" back to 0 s replays
    them; the games start no animation on a trigger).
- [ ] `nfs2se track`: `TR08.TRK`. As NFS2; "Textures" also offers the software renderer's `TRACKS/PC` set.
- [ ] `nfs3 track`: `TRK000/TR00.FRD`. Props, Terrain, Road, AI line, COL props, Lights and Sounds (played); light
  glows as nfs3.exe draws them (two squares of SFX.FSH: `glw0` of a fixed size on the screen, `glw3` of a fixed size in
  the world; in front of the lamp they sit in; the lamp posts around block 63), animated textures; the mill's water
  wheel and the plane looping as the game's animated objects.
- [ ] `nfs4 track`: `Redrock/Tr.frd`. Props, Terrain, Road, Lights and Sounds, AI lines forward / reversed;
  billboards; light glows as nfs4.exe draws them (`glw0` star and `glw3` halo, in front of the lamp they sit in: the
  twin lamps of block 8, best at night with the Lights icons off).
- [ ] `nfs5 track`: `monaco5.crp`. Props, Terrain, Road, Lights, Sounds (a selected source's bank of
  `track.viv` played with ▶, opened with ↗), Triggers (the start file's start and finish lines), Cameras, AI lines; the
  route point area. The lights' flares of `flare.dat` as Porsche.exe draws them (two squares facing the camera, turning
  with the distance; the street lamps around the start; the arrows of the bend near (-517, 948) light one after the
  other over race time); `flare.dat` itself opens as a typed file. A point to
  point track (`alps.crp`): the finish line stripes on the road per race direction, the "Race objects" choice in
  Scene.
  - Scene > Shown > "Wall edges" (off at first): a Terrain move of a vertex at a wall takes the yellow edge ends at it
    along, and `<track>.edg` opens in its tab. A Props move of a bush by the road (`alps.crp`) leaves the edges where
    they are.
  - A Road move takes the racing lines' points of the slice along (`racer/work/<track>0.lsp` / `1.lsp` in their tabs).
- [ ] `nfs6 track`: Parkland `level00/aipaths.dat`.
  - Every compartment of the location, and the level's props.
  - Edit modes: Route (Save as track…), Props (`level.dat` opens in its tab), Terrain (`compNN.o` opens in its tab).
  - A Terrain move takes the floor the car drives on along: Scene > Shown > "Race's compartments" (the floors'
    outline) follows the vertex, and `compNN.viv` opens in its tab. So does a vertex move in `compNN.o`'s own model
    editor.
- [ ] `nfs6_ps2 track`: `TRACKB41.LZC`.
  - Levels of detail by size on the screen (Scene can force one), boats and trees facing the camera.
  - Sections switching with the camera's zone ("Every section" loads all).
  - Blended water, race objects per direction; "View mode" 3, 4 hides the light beams and skid shadows (flag 0x1).
  - The roads' specular sheen (SPECULARFALLOFF where the road reflects the sun: look along a road towards -x) and,
    on `TRACKB11.LZC`, the fire trucks' environment map (around (-575, 150, -61)); "Scene" > "Road specular" and
    "Environment map" switch them off.
  - Mode Route: move, double-click insert, delete, loop, Reverse, Start here, Save as track….
- [ ] `nfsu track`: `TRACKB1210.lzc`, a drag race in the world editor.

## Worlds

Every world: sections streamed as the game loads them, edit modes Sections and Objects (saved to the location bundle
and the stream file), the section area (its streaming record, the run time slots read-only), the object panel (the
instance's fields and its rotation matrix as stored, typed values one change), overlays (roads, boundaries). A moved
object takes the empty preculler record (never culled where it now stands); a moved section takes its stream file's
data along. "Game data" lists what stays where it was, for the objects and sections moved since the file on disk.

- [ ] `nfsu world`: `TRACKB1001.lzc` in Olympic City.
  - The game's sky dome where it stands ("Scene" > "Sky": the game's or the viewer's).
  - Mode Route: points moved, inserted by a double-click snapped to the roads, deleted; loop, Reverse, Start here.
  - The route panel: points off the race's ground, "Save as race…".
  - Overlays: route, grids and lines, the race's ground.
  - Move an object over the race's streets (Objects mode): "Game data" counts the race's ground polygons inside its
    old box, which stay; a moved section lists the race's ground, roads and route.
- [ ] `nfsu2 world`: `L4RA.BUN`, at night. Levels of detail, the roads of `ROUTESL4RA`, the game's fog ("Scene" >
  "Fog": from the location's fog maps at the camera, by day or by the Night sky).
  - "Scene" > "Road reflection" (NFSU too): the wet road shows the guardrails, walls and props flipped below it (the
    game's reflection meshes at 320 x 240); off: the road without it.
  - "Scene" > "Sky": the game's sky dome around the camera with the sky code's sunrise (its first), night or sunset
    textures, or the viewer's sky.
  - "Scene" > "Scenery group": free roam's FREE_ROAM objects (shop beams, spotlights) shown, the career start's, or
    none.
  - The street lamps' light flares (warm glows within 200 m of the camera).
  - Move a drivable section (Sections mode): its ground topology moves with it (by whole 1/8 m), its smackables and
    emitters move and turn; a turned section keeps its ground where it was, and "Game data" says so.
  - Move an object: "Game data" lists the section's lights, flares and sound triggers and the ground polygons inside
    its old box, which stay.
  - Linked files: pick `STREAML4RB.BUN` as the stream file: the airport's buildings are drawn (not L4RA's planes at the
    same mesh keys), the object names and roads are the picked files'; pick `STREAML4RA.BUN` again: L4RA as before.
- [ ] `nfsmw world`: `L2RA.BUN`. The sun, normal and specular maps, levels of detail ("As the game" or a slot), the
  game's fog ("Scene" > "Fog": distant terrain dimmed and hazed blue).
  Scene: "Sky" (the game's SKYDOME_XENON with its sky effect: scattered light under drifting clouds; at world detail 3
  its instance covers the viewer's sky too), "World detail" 0..3, "Shadow detail" 0..2, "Scenery group" (SMOKEABLE
  shown at first). Trees and bushes sway with the race time; traffic lights, median poles and cat's eyes have light
  flares (seen from the side they face). An
  object whose slot names a mesh no file of the game holds (SKY_SPECULAR, 491 references) lists it as
  `<id> (in no file of the game)`, its "Edit model" disabled with the reason.
  - Move a drivable section (A41: collision, camera ground, smackables, sound triggers): its smackables move with it
    (turned sections: positions only); "Game data" lists its collision, camera ground, sound triggers, emitters, the
    road network and the overrides' places, which stay.
  - Move an object: "Game data" lists the section's collision and camera ground, which stay.
