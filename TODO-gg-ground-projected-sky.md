# TODO: move `ViewerGroundedSky` to gg-web-engine's ground-projected sky

gg-web-engine now has a ground-projected sky (released after 0.0.92). Once `@gg-web-engine/core` and
`@gg-web-engine/three` are bumped to that release, replace the raw three.js `GroundedSkybox` in
`frontend/src/app/components/editor/common/model-editor/viewer-sky.ts` (`ViewerGroundedSky`, the
"TODO: gg-web-engine's ground projection" comment) with the engine's entity.

## Steps

- Load the panorama through the engine:
  `world.loader.loadTexture(VIEWER_NIGHT_PANORAMA, { mapping: 'equirectangular' })`, instead of a
  `TextureLoader` with a hand-set `colorSpace`.
- Create the sky once: `world.addGroundProjectedSky({ texture, height: NIGHT_PANORAMA_CAMERA_HEIGHT, radius })`.
  - It returns a `GroundProjectedSky3dEntity`. Its `position` is the ground point under the
    panorama's camera: `{ x: centre.x, y: centre.y, z: box.min.z }`. Don't add the 1.7 m.
  - Turn it a quarter about Z:
    `entity.rotation = Qtrn.fromEuler({ x: 0, y: 0, z: Math.PI / 2 })`. With no rotation, the
    panorama's centre faces +X, the way the same texture faces as a background. This panorama's
    centre must face +Y to match the night cube. That quarter turn replaces the
    `rotation.set(Math.PI / 2, 0, Math.PI / 2, 'ZYX')` call; the engine does the Y-up to Z-up turn
    itself.
- When the model size changes, set `entity.sky.radius = ...` to change the radius live, instead of
  rebuilding the skybox. `entity.sky.height` and `entity.sky.texture` can be changed live too.
- To show or hide it, set `entity.visible`, instead of removing it from the scene and adding it
  back.
- Keep the view modes away from it:
  `entity.sky.nativeSky.userData[VIEW_MODE_IGNORE] = true`.
- Drop what the engine now does itself:
  - `renderOrder = -1`: it is drawn before everything else, without depth.
  - `frustumCulled = false`.
  - Disposing the geometry and material yourself: `world.removeEntity(entity, true)` disposes them.
    The texture belongs to whoever loaded it.
- The cube stays as the scene's `background` and `environmentMap`, as today. The sky is drawn over
  the background and lights nothing.
- Update the `track-viewer-and-3d-export` skill, which still calls this "planned".
