import { Entity3d, GgDummy, Point3 } from '@gg-web-engine/core';
import { ThreeDisplayObjectComponent, ThreeTypeDoc } from '@gg-web-engine/three';
import { takeUntil } from 'rxjs';
import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  DataTexture,
  Mesh,
  RGBAFormat,
  ShaderMaterial,
  Texture,
} from 'three';

// The light sources of a track as the converter exports them: dummies of the terrain chunks with properties
// - `type`: "light"
// - `color`: "#rrggbb", `alpha`: 0..1 (the game's 8-bit values, drawn additively as the game: not linearized)
// - `size`: the glow's half diagonal on the screen is 0.025 x size of the focal length, at any distance
// - `blink_bit`: -1 steady; else lit while bit `blink_bit` of (sim tick + `blink_phase`) is 0
// - `on_ticks`, `off_ticks` (optional): both above 0: lit for on, then off for off ticks
// - `start_stage` (optional): 0 always; n: lit only in the start light stage n - 1 (`TrackLightGlowOptions`)
// NFS3 (nfs3.exe 0x491190) and NFS4 (nfs4.exe 0x4e1f10) draw them alike: a square of the glow texture (`glw0` of the
// game's SFX.FSH), additive, without z write, turned by -(x / z + y / z) / 8 turns of its view position, its colour
// faded by the view depth
export interface TrackLightGlowOptions {
  // the sim ticks per second the blinking counts (64 in NFS3 / NFS4)
  ticksPerSecond: number;
  // the view distance (viewer units) where the glow is gone: the colour (alpha too) x (1 - depth / it); nearer than
  // `nearDistance` the glow is not drawn
  fadeDistance: number;
  nearDistance: number;
  // the start light stage (NFS4 0x5aebf0: 3, 2, 1 the last seconds before the start, 0 the race), read every tick
  startStage?: () => number;
  // the race time in seconds (`TrackController.raceTime`): the sim tick the blinking counts; without it, the time since
  // the glows were spawned
  time?: () => number;
}

export interface TrackLightGlow {
  position: Point3;
  color: [number, number, number, number];
  size: number;
  blinkBit: number;
  blinkPhase: number;
  onTicks: number;
  offTicks: number;
  startStage: number;
}

// A light dummy's glow, null for another dummy
export function trackLightGlow(dummy: GgDummy): TrackLightGlow | null {
  if (dummy.type !== 'light') {
    return null;
  }
  const hex = /^#?([0-9a-f]{6})$/i.exec(dummy.color || '');
  const rgb = hex ? parseInt(hex[1], 16) : 0xffffff;
  return {
    position: dummy.position,
    color: [((rgb >> 16) & 255) / 255, ((rgb >> 8) & 255) / 255, (rgb & 255) / 255, +(dummy.alpha ?? 1)],
    size: +(dummy.size ?? 0),
    blinkBit: dummy.blink_bit === undefined ? -1 : +dummy.blink_bit,
    blinkPhase: +(dummy.blink_phase ?? 0),
    onTicks: +(dummy.on_ticks ?? 0),
    offTicks: +(dummy.off_ticks ?? 0),
    startStage: +(dummy.start_stage ?? 0),
  };
}

// Whether a glow is lit at sim tick `tick` and start light stage `stage` (nfs4.exe 0x4e1db0)
export function isTrackLightLit(glow: TrackLightGlow, tick: number, stage: number): boolean {
  if (glow.blinkBit >= 0 && ((tick + glow.blinkPhase) >> glow.blinkBit) & 1) {
    return false;
  }
  if (glow.onTicks > 0 && glow.offTicks > 0 && tick % (glow.onTicks + glow.offTicks) >= glow.onTicks) {
    return false;
  }
  return glow.startStage <= 0 || glow.startStage - 1 === stage;
}

// The corners of a glow's square around its centre, before its turn: the game's v0..v3 (up, left, down, right)
const CORNERS = [
  [0, 1],
  [-1, 0],
  [0, -1],
  [1, 0],
];
const CORNER_UVS = [
  [0, 0],
  [1, 0],
  [1, 1],
  [0, 1],
];

const VERTEX_SHADER = `
attribute vec2 corner;
attribute vec2 cornerUv;
attribute vec4 glowColor;
attribute float glowSize;
attribute float glowLit;
uniform float fadeDistance;
uniform float nearDistance;
varying vec2 vUv;
varying vec4 vColor;
void main() {
  vec4 view = modelViewMatrix * vec4(position, 1.0);
  float depth = -view.z;
  vec4 clip = projectionMatrix * view;
  vec2 ndc = clip.xy / clip.w;
  if (glowLit < 0.5 || depth <= nearDistance || depth > fadeDistance || abs(ndc.x) > 1.0 || abs(ndc.y) > 1.0) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    return;
  }
  float turn = -(view.x / depth + view.y / depth) * 0.125 * 6.283185307;
  vec2 offset = vec2(cos(turn) * corner.x - sin(turn) * corner.y, sin(turn) * corner.x + cos(turn) * corner.y);
  clip.xy += offset * 0.025 * glowSize * vec2(projectionMatrix[0][0], projectionMatrix[1][1]) * clip.w;
  gl_Position = clip;
  float fade = 1.0 - depth / fadeDistance;
  vColor = glowColor * fade;
  vUv = cornerUv;
}
`;

const FRAGMENT_SHADER = `
uniform sampler2D map;
varying vec2 vUv;
varying vec4 vColor;
void main() {
  vec4 texel = texture2D(map, vUv);
  gl_FragColor = texel * vColor;
}
`;

// the glow entities made, for their names
let spawnedGlows = 0;

// A round glow standing in for the game's texture until it is loaded (or without it)
function fallbackGlowTexture(): Texture {
  const size = 32;
  const pixels = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const d = Math.hypot(x + 0.5 - size / 2, y + 0.5 - size / 2) / (size / 2);
      const i = (y * size + x) * 4;
      pixels[i] = pixels[i + 1] = pixels[i + 2] = 255;
      pixels[i + 3] = Math.round(255 * Math.max(0, 1 - d) ** 2);
    }
  }
  const texture = new DataTexture(pixels, size, size, RGBAFormat);
  texture.needsUpdate = true;
  return texture;
}

/**
 * The glows of the light sources of a terrain chunk (`trackLightGlow` dummies) as one entity at the chunk's position:
 * a square per light drawn by its shader on the screen as the games draw them, lit by the sim tick (`isTrackLightLit`).
 * Null for a chunk without lights. The texture (the game's `glw0`) replaces a round glow once loaded
 */
export function spawnTrackLightGlows(
  dummies: GgDummy[],
  chunkPosition: Point3,
  texture: Promise<Texture | null>,
  options: TrackLightGlowOptions,
): Entity3d<ThreeTypeDoc> | null {
  const glows = dummies.map(trackLightGlow).filter(g => !!g) as TrackLightGlow[];
  if (!glows.length) {
    return null;
  }
  const n = glows.length;
  const positions = new Float32Array(n * 12);
  const corners = new Float32Array(n * 8);
  const uvs = new Float32Array(n * 8);
  const colors = new Float32Array(n * 16);
  const sizes = new Float32Array(n * 4);
  const lit = new Float32Array(n * 4);
  const indices: number[] = [];
  glows.forEach((glow, i) => {
    for (let k = 0; k < 4; k++) {
      const v = i * 4 + k;
      positions.set([glow.position.x, glow.position.y, glow.position.z], v * 3);
      corners.set(CORNERS[k], v * 2);
      uvs.set(CORNER_UVS[k], v * 2);
      colors.set(glow.color, v * 4);
      sizes[v] = glow.size;
    }
    indices.push(i * 4, i * 4 + 1, i * 4 + 2, i * 4, i * 4 + 2, i * 4 + 3);
  });
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(positions, 3));
  geometry.setAttribute('corner', new BufferAttribute(corners, 2));
  geometry.setAttribute('cornerUv', new BufferAttribute(uvs, 2));
  geometry.setAttribute('glowColor', new BufferAttribute(colors, 4));
  geometry.setAttribute('glowSize', new BufferAttribute(sizes, 1));
  const litAttribute = new BufferAttribute(lit, 1);
  geometry.setAttribute('glowLit', litAttribute);
  geometry.setIndex(indices);
  const material = new ShaderMaterial({
    uniforms: {
      map: { value: fallbackGlowTexture() },
      fadeDistance: { value: options.fadeDistance },
      nearDistance: { value: options.nearDistance },
    },
    vertexShader: VERTEX_SHADER,
    fragmentShader: FRAGMENT_SHADER,
    blending: AdditiveBlending,
    transparent: true,
    depthWrite: false,
  });
  texture
    .then(loaded => {
      if (loaded) {
        // the game's 8-bit values, blended as they are
        material.uniforms['map'].value = loaded;
      }
    })
    .catch(() => {});
  const mesh = new Mesh(geometry, material);
  // the squares are made on the screen
  mesh.frustumCulled = false;
  mesh.renderOrder = 10;
  // entity names are unique in a world
  mesh.name = `light_glows_${++spawnedGlows}`;
  const entity = new Entity3d<ThreeTypeDoc>({ object3D: new ThreeDisplayObjectComponent(mesh) });
  entity.position = chunkPosition;
  let lastTick = -1;
  let lastStage = NaN;
  const update = (elapsed: number) => {
    const seconds = options.time ? options.time() : elapsed / 1000;
    const tick = Math.floor(seconds * options.ticksPerSecond);
    const stage = options.startStage ? options.startStage() : 0;
    if (tick === lastTick && stage === lastStage) {
      return;
    }
    lastTick = tick;
    lastStage = stage;
    let changed = false;
    glows.forEach((glow, i) => {
      const value = isTrackLightLit(glow, tick, stage) ? 1 : 0;
      if (lit[i * 4] !== value) {
        lit.fill(value, i * 4, i * 4 + 4);
        changed = true;
      }
    });
    if (changed) {
      litAttribute.needsUpdate = true;
    }
  };
  update(0);
  entity.tick$.pipe(takeUntil(entity.onRemoved$)).subscribe(([elapsed]) => update(elapsed));
  return entity;
}
