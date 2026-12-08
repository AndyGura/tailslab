---
name: nfs6-pc-formats
description: "Use when working on NFS Hot Pursuit 2 (NFS6) PC files: the sky (`persist.viv`: `skyg.o` + `sky.fsh`), EAGL car models (`car.viv` `car.o`: shaders, `lighting.json`, `skins.json`, `Nfs6CarMeshController`), EAGL actor models (`actors/<actor>/Model<m>/model.o`, `Tex<t>.fsh` of the `.adf`), the model editor's EAGL vertex / triangle / normal editing, the typed car INI files (`car.ini`, `vehicle.ini`..., `IniFile`) and the `cartable.viv` engine audio tables. Verified in NFSHP2.exe. The PlayStation 2 game is in blackbox-formats."
---

# NFS Hot Pursuit 2 (PC): sky, EAGL models, car INI files

> Keep this file in sync with the codebase: if something here is wrong, stale, or missing, fix it
> as part of your change. Describe only the current state, dry and reference-like — never
> change-log prose ("used to be X", "was migrated", "no longer exists"). If something's gone,
> remove its mention instead of noting its removal.

Related skills: `blackbox-formats` (the PlayStation 2 game), `track-viewer-and-3d-export` (the minimap's NFS6 routes,
vertex colours), `eac-images-and-audio`.

## NFS6 sky (`tracks/<location>/persist.viv`: `skyg.o` + `sky.fsh`)

- `serialize_sky` writes `persist.viv/sky.fsh/spherical.png` (same layout as TNFS; `library/utils/sky_spherical.py`
  has the shared layout: centre column = +Z, a quarter right = +X, axes of the track data; +X until 2026-11-16, a quarter turn off in nfs-web) with
  `library/utils/nfs6_sky_to_spherical.py`: every pixel casts a ray from the eye against the triangles of the
  `skyg.o` meshes (`read_eagl_meshes`), perspective-correct UVs, texture repeated, times the vertex colour, meshes
  alpha blended in render method order. Verified in NFSHP2.exe (nfs-web `decomp/nfs6/NFSHP2.exe.gzf`, names there):
  the model follows the camera 12.4 below the eye (`Nfs6Persist_DrawSky` 0x4387d0), alpha BLEND
  (`Eagl_SetTrackBlendStates`), one sky per location (all `levelNN` the same), `Tr.ini` / `sun.ini` / `Fog.ini` not
  read. Left out: the sky fog (FogSkyDensity * FogDensity * 0.04 of the compartment's `drvpath.ini` effects, 0 in
  Alpine and Medit), the sun glow flare. Below the meshes: black (every clear colour the executable sets). The painted
  sun of Tropics and Alpine falls on the `lighting.ini` `[sun]` direction.

## NFS Hot Pursuit 2 PC cars (`Cars/<car>/car.viv`: `car.o`, EAGL models, `resources/eac/geometries/nfs6.py`)

- Car render methods use the microcodes `EASVehiclePaint` (default), `EASVehicleRubber`, `EASVehicleGlass`,
  `EASVehicleGeneric` (the `~<microcode>` suffix of the geometry name). They live in `EAGL/eaglrm.o` as ETT objects
  (`EaglEtt_ReadObject` 0x5688f0: vertex declaration, techniques of 3 slots = the vehicle computation index of the
  graphics detail, `Options_ApplyGraphicsDetail` 0x431280; per slot the first valid technique) with D3D8 vs.1.1 /
  ps.1.1 bytecode. A render method's (count, pointer) parameters bind the named constants (`__COORD4:::gAmbientSky`...)
  to the shader registers in order. The game draws technique 0 of slot 0 (graphics detail 2..4, ps.1.1).
- What that technique does (constants from `VehicleRender_SetLightConstants` 0x412f00 / `SetFrameConstants`
  0x4134c0 / `UpdateHotSpecular` 0x413670, `Vehicle_SetSkinLighting` 0x431d30): no sun diffuse light; per vertex the
  hemisphere ambient (lighting.ini [ambientground] to [ambientsky] by the world normal's height; glass: the vertex
  color instead), Blinn specular with the camera and the lighting.ini sun position (paint: vehicle.ini skin specular
  color + sun intensity x sun color, ^ specular_paint_exponent, plus the hot spot color ^ [effects]
  specular_hotspot_exponent; generic the first only; rubber / glass white ^ their exponent), sphere map coordinates
  of normalize(normal + 0.4 x model position) in view space, 1 - (n.xy x 0.425 + 0.5). Per pixel: (vertex color x
  texture + texture alpha x (environment + specular)) x max(road light level, 0.4); texture alpha = reflection mask.
  Environment map: Cars/common.fsh `refl` (frontend), replaced in a race by the location's `staticenvmap.fsh`
  (first image). Paint, rubber and generic draw opaque; glass blends by the geometry name (`ALPHA_TRANS` alpha,
  `ALPHA_ADD` added, no depth writes, after the opaque ones; `VehicleRender_DrawPasses` 0x413890).
- `EaglModelSerializer` car export (`nfs6_car_scene`): mesh names `<lod>_<index>_<geometry>`, game normals (OBJ `vn`,
  GLB `_GAME_NORMAL`), glass vertex colors (OBJ rgb, GLB COLOR_0 RGBA as stored), textures with their alpha
  (`alpha_mode opaque`), mesh properties `eaglShader`, `eaglBlend`, `eaglVertexAlpha` (glass; an OBJ has no vertex
  alpha) in `geometry_extra.json` `objects` / GLB node extras; `skins.json` (`specular`: the skin's vehicle.ini keys,
  `nfs6_skin_specular`); `lighting.json` (`nfs6_car_lighting`: vehicle type, hot spot exponent, the common.fsh
  environment map, per `tracks/<location>` its lighting.ini values and environment map, textures in
  `textures/environment/`).
- `Nfs6CarMeshController` (`nfs-three-lib`) replaces the materials' lighting with these shaders (helpers
  `nfs6Lit`, `nfs6PixelColor`... tested in `eagl-model.block-ui/nfs6-car-mesh-controller.spec.ts`, also by rendering),
  world up = +z, sun position in the track export's axes (`nfs6TrackToWorld`). `sceneLighting` (a `SceneSun`) lights
  it by the scene instead: the sky / ground colors are means of `scene.background` (`SCENE_SKY_MEAN_GLSL`), the sun
  that one; `sceneReflection` reflects `scene.background` instead of the sphere map. The GUI lights the car with
  Parkland's lighting.ini by default (lighting radio: the locations or the viewer's sky; reflection: track / showroom
  environment map or the viewer's sky; road light level 1). Not
  ported: damage texture, fog, technique sampler states, draw order within a pass, addon visibility. A model whose
  meshes have no `eaglShader` property (an older export) keeps its materials (`hasGameShading` false). `baseUrl`
  gives the skins' folder for a GLB (embedded textures); `speed` can be set every frame, negative in reverse. nfs-web
  (`Nfs6CarModel`) uses it with the location `lighting.json` picks and its environment map, and reads the mesh names,
  properties and JSON files: keep them stable.

## NFS Hot Pursuit 2 PC actors and the editing of EAGL models (`resources/eac/geometries/nfs6.py`)

- Actors `actors/<actor>/Model<m>/model.o` (people, animals, the cop and perp figures, the drivers, `Tr00`..`Tr11`,
  `EventTree2`; skinned, `EASTexture_Skin`, with `animbank.o` next to the model folder, not read): NFSHP2.exe 0x401000
  reads the actor's definition `actors/ActorDef/<name>.adf` (`[actor]`: `actorName`, `modelNumber`, `textureNumber`)
  and the textures `Tex<textureNumber>.fsh` next to the model (the car drivers: `Model1`, `Tex1.fsh`, 0x42e490).
  `nfs6_actor_texture_archive_name` (`serializers/geometries.py`): of the first definition by file name naming the
  actor and model, `Tex1.fsh` without one; the linked file `NFS6_MODEL_TEXTURES` offers the other `Tex*.fsh`. The
  export of a model which is no car writes the normals of a vertex format with them (actors: OBJ `vn`).
- Model editor (`EaglModelBlockUiComponent`, every EAGL model: cars, actors, track compartments, sky; the car controls
  and LOD filter for a car only): `EaglMeshSpatialEditable` (`_EaglMeshLayout`, a `VertexRecordLayout` read once per
  loaded model; positions, normals and texture coordinates read from the bytes each time; skill
  `read-block-framework`). A vertex is a place of a mesh (render method): its
  vertex records there (texture seams, hard edges, the two sides of a double-sided face) move together; the records
  are grouped by the normal they have when read (split normals: a group per flat face and side, a smooth surface's
  records one group); "Auto normals" per group, each triangle's side the one its corners' normals face (the Dog
  actor's strips wind both ways: 36 of its 216 triangles). Triangles: the strips' ones, corners in the export's order
  (a car's reversed); parts: the mesh index of the exported names (`mesh_<i>_<texture>`, a car's
  `<lod>_<i>_<geometry>`); texture coordinates: the main texture's UV set. Export space: a car (x, -z, y), the other
  models (x, z, y) of the game's axes. Every change is a `BytesAt` of `sections_data` (the `.data` section).
  `EaglPolygonPropertiesComponent` (`eagl-polygon-properties/`): the meshes of the selected triangles (one shader and
  texture each), the UVs of one triangle in texels (a byte change of its records' floats, `float32Bytes`).

## NFS Hot Pursuit 2 PC car specs (`Cars/<car>/*.ini`, `Cars/*.ini`, `Cars/cartable.viv`)

- Typed INI files (`resources/eac/ini.py`): an `IniFile` subclass declares `IniSection`s and `IniSectionGroup`s
  (numbered sections: `[skin00]`.., by a name regex) of typed keys (`IniInt`, `IniFloat`, `IniString`, `IniArray` of
  numbered keys `torqueCurve_%d`); the block (a `TextFileBlock`) reads and writes the whole text itself (`source_text`, `usage: io`): a
  changed number keeps the old one's style, a new key goes after the definition's previous key, a missing key is
  None (an empty GUI input removes the line). Keys the definition lacks go to the section's `other_keys`, sections to
  `other_sections` (repeated sections after the first too). Which line the game reads follows NFSHP2.exe's CINI
  parser (`parse_ini`, 0x5b5180): no comment syntax (key lines starting with `'`, `//`, `#`, `;` are kept as text,
  out of `other_keys`: no lookup can find them), a repeated key spelling replaces the value, lookups ignore case and
  find the first section / key. All 296 car `.ini` files write back byte-exact.
- `resources/eac/nfs6_car_specs.py`: `Nfs6CarIni` (`car.ini`; `Nfs6CarHpIni`, `Nfs6CarCopIni`, `Nfs6CarRacerIni`
  subclass it), `Nfs6VehicleIni`, `Nfs6CarsIni`, `Nfs6BoundsIni`, `Nfs6GeomDataIni`, `Nfs6DamageIni`, `Nfs6LodIni`,
  `Nfs6CamerasIni`, `Nfs6RearViewIni`, `Nfs6ReflectionIni` (picked by name in a `Cars` folder,
  `nfs6_car_ini_class`), every key described from NFSHP2.exe (nfs-web `decomp/nfs6/NFSHP2.exe.gzf`: `CarIni_*`,
  `HCVehicle_*`, `Ini_*`, `Cameras_*`...: reader, default, where it goes, users; keys the game never reads say so).
  Each section block gets a class of its own (`Nfs6CarIniBasic`..., `NFS6_CAR_SPEC_SECTIONS`) so the docs list its
  keys. `Nfs6EngineAudioTable` ("CRDl", the items of `cartable.viv`, also a `BigfBlock` item block): engine sound
  slots, self-relative table offsets, 512-byte volume / pitch tables.
- Conversion: `IniFileSerializer` writes `<file>.json` (the values, sections as objects, groups as lists; no layout)
  and imports it back over the loaded file (layout kept) or as a new file; `Nfs6EngineAudioTable` goes through
  `CompleteJsonSerializer` (every field, imported back byte-exact).
- GUI: `Nfs6CarIniBlockUiComponent` (`frontend/.../editor/eac/nfs6-car-ini.block-ui/`; the exe's formulas in
  `nfs6-car-specs.ts`: torque curve fill and lookup, gearing, drive force, shift speeds, aero, steering limit),
  `IniFileBlockUiComponent` (`editor/common/ini-file.block-ui/`, every `IniFile`: sections, keys with units, defaults
  and descriptions, groups and other keys), `Nfs6EngineAudioBlockUiComponent` (the CRDl tables on charts).
