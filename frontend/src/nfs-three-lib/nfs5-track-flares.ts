import { Entity3d, GgDummy, Point3 } from '@gg-web-engine/core';
import { ThreeDisplayObjectComponent, ThreeTypeDoc } from '@gg-web-engine/three';
import { takeUntil } from 'rxjs';
import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  DoubleSide,
  Group,
  Mesh,
  ShaderMaterial,
  Texture,
} from 'three';

/**
 * A flare of NFS5's `GameData/Render/flare.dat` as the converter exports it ("flares.json", `nfs5_track_flares_json`):
 * how Porsche.exe draws a light of a track (0x451940). `layers`: its squares, `image` of `GameData/Render/common.fsh`
 * ("<export>/flares/<image>.png"), `color` [r, g, b, a] 0..1, `size` the square's side in metres
 */
export interface Nfs5Flare {
  flags: number;
  phase: number;
  on_ticks: number;
  off_ticks: number;
  layers: { image: string; color: [number, number, number, number]; size: number }[];
}

// Porsche.exe's sim ticks per second (Sim_Tick 0x414ff0): the blinking
export const NFS5_SIM_TICKS_PER_SECOND = 64;

/**
 * The depth bias of a flare (0x451940 -> THRASH state 0x18, dx7z.dll: x 1 / 32768 added to the screen z): round(near
 * x far / (far - near) x -250000 / d^2) of the camera, d the light's distance, the screen z of a view depth z being
 * far / (far - near) - near x far / (far - near) / z: the squares are z tested as if 1 / z' = 1 / z + this / d^2
 * (`nfs5FlareDepth`), whatever the camera's near and far. SKIPPED: the game rounds the bias to whole units
 */
export const NFS5_FLARE_DEPTH_PULL = 250000 / 32768;

/** The view depth a flare's square at view depth `z` is z tested at, `distanceSq` the light's squared distance */
export function nfs5FlareDepth(z: number, distanceSq: number): number {
  return 1 / (1 / z + NFS5_FLARE_DEPTH_PULL / distanceSq);
}

/**
 * Whether a light of the flare is drawn at the sim tick `tick` (0x451940): a flare with on or off ticks blinks, drawn
 * while (phase + tick) % (on + off) <= on. SKIPPED: a light's own phase (flags 0x10: no flare of the game has it)
 */
export function nfs5FlareLit(flare: Nfs5Flare, tick: number): boolean {
  const period = flare.on_ticks + flare.off_ticks;
  return period <= 0 || (flare.phase + tick) % period <= flare.on_ticks;
}

/**
 * How a flare's squares are drawn for a light facing the camera by `facing` (its direction against the camera's back
 * axis) at `distance` (0x451940, 0x4515f0): the alpha and size factors and the turn about the view axis in degrees
 * (flags 4: 120 x facing + 3.6 x distance), null when not drawn. Flags 1: alpha x facing, none below a facing of 0.1;
 * 2: alpha x (facing - 0.95) x 20, none below 0.1 either; 0x20: size x facing; 0x40: size x (facing - 0.95) x 20;
 * with 0x60, none smaller than 1 m (`size`: the layer's side in metres). SKIPPED: flags 8 (the alpha flickering at
 * random) and the fog (the alpha x (1 - distance / 300), the viewer draws no fog)
 */
export function nfs5FlareDraw(
  flags: number,
  facing: number,
  distance: number,
  size: number,
): { alpha: number; size: number; turn: number } | null {
  let alpha = 1;
  if (flags & 1) {
    if (facing < 0.1) {
      return null;
    }
    alpha *= facing;
  }
  if (flags & 2) {
    if (facing < 0.1) {
      return null;
    }
    alpha *= (facing - 0.95) * 20;
    if (alpha < 0.1) {
      return null;
    }
  }
  if (flags & 0x60) {
    if (flags & 0x20) {
      size *= facing;
    }
    if (flags & 0x40) {
      size *= (facing - 0.95) * 20;
    }
    if (size < 1) {
      return null;
    }
  }
  return { alpha, size, turn: flags & 4 ? 120 * facing + 3.6 * distance : 0 };
}

// The squares' corners before their turn, in the camera's right / up: v0 up - right, v1 up + right, v2 right - up,
// v3 -right - up (0x44f6e0), and their texture corners (0, 0), (1, 0), (1, 1), (0, 1) in three.js' (v up)
const CORNERS = [
  [-1, 1],
  [1, 1],
  [1, -1],
  [-1, -1],
];
const CORNER_UVS = [
  [0, 1],
  [1, 1],
  [1, 0],
  [0, 0],
];

// `nfs5FlareDraw`, `nfs5FlareDepth` on the GPU, in the viewer's camera space (z: the camera's back axis)
const VERTEX_SHADER = `
attribute vec2 corner;
attribute vec2 cornerUv;
attribute vec4 flareColor;
attribute float flareSize;
attribute vec3 flareDirection;
attribute float flareFlags;
attribute float flareLit;
varying vec2 vUv;
varying vec4 vColor;
bool hasFlag(float flags, float bit) {
  return mod(floor(flags / bit), 2.0) > 0.5;
}
void main() {
  vec4 view = modelViewMatrix * vec4(position, 1.0);
  float z = -view.z;
  float distanceSq = dot(view.xyz, view.xyz);
  float facing = (modelViewMatrix * vec4(flareDirection, 0.0)).z;
  float alpha = 1.0;
  float size = flareSize;
  bool drawn = flareLit > 0.5 && z > 0.0;
  if (hasFlag(flareFlags, 1.0)) {
    drawn = drawn && facing >= 0.1;
    alpha *= facing;
  }
  if (hasFlag(flareFlags, 2.0)) {
    alpha *= (facing - 0.95) * 20.0;
    drawn = drawn && facing >= 0.1 && alpha >= 0.1;
  }
  if (hasFlag(flareFlags, 32.0)) {
    size *= facing;
  }
  if (hasFlag(flareFlags, 64.0)) {
    size *= (facing - 0.95) * 20.0;
  }
  if ((hasFlag(flareFlags, 32.0) || hasFlag(flareFlags, 64.0)) && size < 1.0) {
    drawn = false;
  }
  if (!drawn) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    return;
  }
  float turn = hasFlag(flareFlags, 4.0) ? radians(120.0 * facing + 3.6 * sqrt(distanceSq)) : 0.0;
  vec2 c = corner * 0.5 * size;
  vec3 vertex = view.xyz + vec3(cos(turn) * c.x - sin(turn) * c.y, sin(turn) * c.x + cos(turn) * c.y, 0.0);
  // the same place on the screen, z tested nearer (the depth bias)
  float pulled = 1.0 / (1.0 / z + ${NFS5_FLARE_DEPTH_PULL.toFixed(6)} / distanceSq);
  gl_Position = projectionMatrix * vec4(vertex * (pulled / z), 1.0);
  vColor = vec4(flareColor.rgb, flareColor.a * alpha);
  vUv = cornerUv;
}
`;

const FRAGMENT_SHADER = `
uniform sampler2D map;
varying vec2 vUv;
varying vec4 vColor;
void main() {
  gl_FragColor = texture2D(map, vUv) * vColor;
}
`;

// the flare entities made, for their names
let spawnedFlares = 0;

/**
 * The flares of the lights of a terrain chunk ("light" dummies: `flare` the tag, `direction` in viewer axes) as one
 * entity at the chunk's position, as Porsche.exe draws them (0x451940): for each layer of the light's flare a square
 * of the layer's image facing the camera, of side `size`, centred on the light, turned about the view axis
 * (`nfs5FlareDraw`), texel x the layer's colour added to the frame (source alpha, one: the render state block (1, 2, 1, 0,
 * bias, -1) of 0x451490, EaglRenderState_Apply 0x540660: alpha blending on, additive, no culling, the depth bias), z
 * tested pulled towards the camera (`nfs5FlareDepth`), no z writes (state 0x39 = 0); blinking by the race time
 * (`nfs5FlareLit`). A light whose flare `flare.dat`
 * lacks is not drawn, as in the game. Null for a chunk without such lights. `texture`: the image of `common.fsh`
 */
export function spawnNfs5Flares(
  dummies: GgDummy[],
  chunkPosition: Point3,
  flares: { [tag: string]: Nfs5Flare },
  texture: (image: string) => Promise<Texture | null>,
  time: () => number,
): Entity3d<ThreeTypeDoc> | null {
  // the squares by image: [light index, layer]
  const lights = dummies.filter(d => d.type === 'light' && flares[d.flare]);
  const byImage = new Map<string, [number, number][]>();
  lights.forEach((light, i) =>
    flares[light.flare].layers.forEach((layer, k) => {
      byImage.set(layer.image, [...(byImage.get(layer.image) || []), [i, k]]);
    }),
  );
  if (!byImage.size) {
    return null;
  }
  const group = new Group();
  group.name = `light_flares_${++spawnedFlares}`;
  // per image the lit attribute and the light of each square
  const litAttributes: { attribute: BufferAttribute; lights: number[] }[] = [];
  for (const [image, squares] of byImage) {
    const n = squares.length;
    const positions = new Float32Array(n * 12);
    const corners = new Float32Array(n * 8);
    const uvs = new Float32Array(n * 8);
    const colors = new Float32Array(n * 16);
    const sizes = new Float32Array(n * 4);
    const directions = new Float32Array(n * 12);
    const flags = new Float32Array(n * 4);
    const lit = new Float32Array(n * 4).fill(1);
    const indices: number[] = [];
    squares.forEach(([i, k], q) => {
      const light = lights[i];
      const flare: Nfs5Flare = flares[light.flare];
      const direction: number[] = light.direction || [0, 0, 1];
      for (let c = 0; c < 4; c++) {
        const v = q * 4 + c;
        positions.set([light.position.x, light.position.y, light.position.z], v * 3);
        corners.set(CORNERS[c], v * 2);
        uvs.set(CORNER_UVS[c], v * 2);
        colors.set(flare.layers[k].color, v * 4);
        sizes[v] = flare.layers[k].size;
        directions.set(direction, v * 3);
        flags[v] = flare.flags;
      }
      indices.push(q * 4, q * 4 + 1, q * 4 + 2, q * 4, q * 4 + 2, q * 4 + 3);
    });
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new BufferAttribute(positions, 3));
    geometry.setAttribute('corner', new BufferAttribute(corners, 2));
    geometry.setAttribute('cornerUv', new BufferAttribute(uvs, 2));
    geometry.setAttribute('flareColor', new BufferAttribute(colors, 4));
    geometry.setAttribute('flareSize', new BufferAttribute(sizes, 1));
    geometry.setAttribute('flareDirection', new BufferAttribute(directions, 3));
    geometry.setAttribute('flareFlags', new BufferAttribute(flags, 1));
    const litAttribute = new BufferAttribute(lit, 1);
    geometry.setAttribute('flareLit', litAttribute);
    geometry.setIndex(indices);
    litAttributes.push({ attribute: litAttribute, lights: squares.map(([i]) => i) });
    const material = new ShaderMaterial({
      uniforms: { map: { value: null } },
      vertexShader: VERTEX_SHADER,
      fragmentShader: FRAGMENT_SHADER,
      blending: AdditiveBlending,
      transparent: true,
      depthWrite: false,
      // the render state block (1, 2, 1, 0, bias, -1): cull mode 0, none
      side: DoubleSide,
    });
    // drawn once the image is loaded
    material.visible = false;
    texture(image)
      .then(loaded => {
        if (loaded) {
          // the game's 8-bit values, blended as they are
          material.uniforms['map'].value = loaded;
          material.visible = true;
        }
      })
      .catch(() => {});
    const mesh = new Mesh(geometry, material);
    // the squares are made on the screen
    mesh.frustumCulled = false;
    mesh.renderOrder = 10;
    mesh.name = `${group.name}_${image}`;
    group.add(mesh);
  }
  const entity = new Entity3d<ThreeTypeDoc>({ object3D: new ThreeDisplayObjectComponent(group) });
  entity.position = chunkPosition;
  let lastTick = -1;
  const update = () => {
    const tick = Math.floor(time() * NFS5_SIM_TICKS_PER_SECOND);
    if (tick === lastTick) {
      return;
    }
    lastTick = tick;
    const litLights = lights.map(light => (nfs5FlareLit(flares[light.flare], tick) ? 1 : 0));
    for (const { attribute, lights: squareLights } of litAttributes) {
      const array = attribute.array as Float32Array;
      let changed = false;
      squareLights.forEach((i, q) => {
        if (array[q * 4] !== litLights[i]) {
          array.fill(litLights[i], q * 4, q * 4 + 4);
          changed = true;
        }
      });
      if (changed) {
        attribute.needsUpdate = true;
      }
    }
  };
  update();
  entity.tick$.pipe(takeUntil(entity.onRemoved$)).subscribe(() => update());
  return entity;
}
