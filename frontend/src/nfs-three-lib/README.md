# nfs-three-lib

three.js code shared by TailsLab's GUI and the nfs-web game. TailsLab's `frontend/src/nfs-three-lib/` is the source:
it is copied into nfs-web's `src/common/nfs-three-lib/` as it is. Change it in TailsLab, then copy it over.

- Files here import only each other (relative paths) and the packages `@gg-web-engine/three` (preferred over `three`
  wherever the engine wraps the thing), `three` for what the engine doesn't wrap, `@gg-web-engine/core` and `rxjs`:
  nothing from the rest of TailsLab or of nfs-web, no Angular, no path aliases. A part they need from outside is
  brought here.
- No specs here (nfs-web runs none): TailsLab tests these files next to the GUI components that use them.
- Every car mesh controller implements `CarMeshController` (`car-mesh-controller.ts`), the one interface a race (and
  TailsLab's "Car features") drives a car of any game through: each frame the app sets the inputs (speed, steering,
  the tyres' slip, the speed over the ground, the wheels' lifts, the lights...), then calls `update(deltaMs)` once.
  The controllers animate from those inputs in `update` or by render-time clocks; none runs a timer of its own.
- A pass rendered into a target from a mesh's `onBeforeRender` (the Black Box world's road reflection and environment
  map: trigger meshes drawn first, `colorWrite` false) clears the target by rendering with `renderer.autoClear` on:
  three.js makes the colour and depth writable for that clear, while `renderer.clear()` alone keeps the colour mask the
  mesh drawn before left off.
