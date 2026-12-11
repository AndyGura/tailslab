import { Entity3d, GgDummy, Point3 } from '@gg-web-engine/core';
import { ThreeDisplayObjectComponent, ThreeTypeDoc } from '@gg-web-engine/three';
import { takeUntil } from 'rxjs';
import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  DataTexture,
  Group,
  Mesh,
  RGBAFormat,
  ShaderMaterial,
  Texture,
} from 'three';
import { onOffSceneOption, TrackSceneOption } from './track-controller';

// the scene option of an NFS3 / NFS4 track's light glows, and the dummy type of a chunk's glows (`spawnTrackLightGlows`
// in the props controllers)
export const TRACK_GLOWS_OPTION = 'glows';
export const TRACK_GLOWS_PROP = 'light_glows';

/** The scene option of the light sources' glows of an NFS3 / NFS4 track (on as the games draw them) */
export function trackGlowsOption(shown: boolean): TrackSceneOption {
  return onOffSceneOption(
    TRACK_GLOWS_OPTION,
    'Light glows',
    "The glows of the track's light sources as the game draws them (nfs3.exe 0x491190, nfs4.exe 0x4e1f10: glw0 and glw3, blinking by the race time)",
    shown,
  );
}

// The light sources of a track as the converter exports them: dummies of the terrain chunks with properties
// - `type`: "light"
// - `color`: "#rrggbb", `alpha`: 0..1 (the game's 8-bit values, drawn additively as the game: not linearized)
// - `size`: the glow's size (`TrackGlowSprite`)
// - `blink_bit`: -1 steady; else lit while bit `blink_bit` of (sim tick + `blink_phase`) is 0
// - `on_ticks`, `off_ticks` (optional): both above 0: lit for on, then off for off ticks
// - `start_stage` (optional): 0 always; n: lit only in the start light stage n - 1 (`TrackLightGlowOptions`)
//
// NFS3 (nfs3.exe 0x491190) and NFS4 (nfs4.exe 0x4e1f10) draw a light as two squares made on the screen around its
// projected centre (`NFS3_TRACK_GLOW_SPRITES`, `NFS4_TRACK_GLOW_SPRITES`), z tested (THRASH state 4 = 1 in the race) at
// the centre's depth pulled towards the camera: their vertices' rhw is 1.05 / z (nfs3.exe 0x53bca8, nfs4.exe 0x599fb7),
// the track's 1 / z (nfs4.exe 0x454100), so a glow is tested as if at z / 1.05 and shows in front of the lamp it sits
// in. The whole light is dropped when its centre is off the screen or its view depth z is not within 1..256 file units:
// - SFX.FSH `glw0`, of a fixed size on the screen, its colour (alpha too) x (256 - z) / 256
// - SFX.FSH `glw3`, of a fixed size in the world, its colour as it is
// added to the frame (THRASH state 0x68 = 1: SRCALPHA / ONE, texel x colour, alpha too) in the translucent pass,
// sorted back to front. nfs4.exe's polygon flags 0x81 also turn the z writes off (state 0x6a = 0, ZWRITEENABLE); nfs3.exe
// writes z, but draws nothing translucent after a glow that it would hide (back to front): the viewer writes none
export interface TrackLightGlowOptions {
  // the sim ticks per second the blinking counts (64 in NFS3 / NFS4)
  ticksPerSecond: number;
  // the viewer units of a file unit (NFS4's export is x 1.3): the depths 1..256 and the `glw3` square's size
  unitScale: number;
  // the game's two squares
  sprites: [TrackGlowSprite, TrackGlowSprite];
  // the start light stage (NFS4 0x5aebf0: 3, 2, 1 the last seconds before the start, 0 the race), read every tick
  startStage?: () => number;
  // the race time in seconds (`TrackController.raceTime`): the sim tick the blinking counts; without it, the time since
  // the glows were spawned
  time?: () => number;
}

/**
 * One of the squares a game draws a light with. Its corners on the screen (y down) around the light's centre, as the
 * games set them: v0 (-s, c), v1 (c, s), v2 (s, -c), v3 (-c, -s), s and c the sine and cosine of the turn times the
 * half diagonal, texture corners (0, 0), (1, 0), (1, 1), (0, 1) (v down). The half diagonal is the focal length x size
 * x (`screenSize` + `worldSize` / z); the turn is (`turnX` x / z + `turnY` y / z + `turnBias`) turns, x / z and y / z
 * the light's place on the screen (the camera's y down)
 */
export interface TrackGlowSprite {
  // the image of the game's SFX.FSH, exported as "<image>.png"
  image: 'glw0' | 'glw3';
  screenSize: number;
  // in file units
  worldSize: number;
  // the colour x (256 - z) / 256
  faded: boolean;
  turnX: number;
  turnY: number;
  turnBias: number;
}

// nfs3.exe 0x491190: glw0 half diagonal 0.025 x size of the focal length (0x53bcb0), glw3 the focal length x 1.05 / z
// (the vertices' rhw, 0x53bca8) x size x 0.25 (0x53bcc0); both turned (x / z + 1) x 0.25 turns (0x53bcb8)
export const NFS3_TRACK_GLOW_SPRITES: [TrackGlowSprite, TrackGlowSprite] = [
  { image: 'glw0', screenSize: 0.025, worldSize: 0, faded: true, turnX: 0.25, turnY: 0, turnBias: 0.25 },
  { image: 'glw3', screenSize: 0, worldSize: 1.05 * 0.25, faded: false, turnX: 0.25, turnY: 0, turnBias: 0.25 },
];

// nfs4.exe 0x4e1f10: the sizes of nfs3.exe (0x599fbf, 0x599fb7, 0x599fcf); glw0 turned -(x / z + y / z) x 0.5 x 0.25
// turns (0x599fc7, 0x599fcb), glw3 the other way
export const NFS4_TRACK_GLOW_SPRITES: [TrackGlowSprite, TrackGlowSprite] = [
  { image: 'glw0', screenSize: 0.025, worldSize: 0, faded: true, turnX: -0.125, turnY: -0.125, turnBias: 0 },
  { image: 'glw3', screenSize: 0, worldSize: 1.05 * 0.25, faded: false, turnX: 0.125, turnY: 0.125, turnBias: 0 },
];

// The games' near and far view depths of a glow, in file units
const GLOW_NEAR = 1;
const GLOW_FAR = 256;
// The depth a glow is z tested at: its depth / this (the vertices' rhw 1.05 / z)
export const TRACK_GLOW_DEPTH_PULL = 1.05;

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

// Whether a glow is lit at sim tick `tick` and start light stage `stage` (nfs4.exe 0x4e1db0, nfs3.exe 0x491190)
export function isTrackLightLit(glow: TrackLightGlow, tick: number, stage: number): boolean {
  if (glow.blinkBit >= 0 && ((tick + glow.blinkPhase) >> glow.blinkBit) & 1) {
    return false;
  }
  if (glow.onTicks > 0 && glow.offTicks > 0 && tick % (glow.onTicks + glow.offTicks) >= glow.onTicks) {
    return false;
  }
  return glow.startStage <= 0 || glow.startStage - 1 === stage;
}

/**
 * The corners of a sprite of a light at the camera space place (x, y, z: the games' camera, y down; z in file units)
 * on the screen, as offsets from its centre in focal lengths (y down): v0..v3 of `TrackGlowSprite`, null where the
 * game draws no glow (z not within 1..256)
 */
export function trackGlowCorners(
  sprite: TrackGlowSprite,
  x: number,
  y: number,
  z: number,
  size: number,
): number[][] | null {
  if (z < GLOW_NEAR || z > GLOW_FAR) {
    return null;
  }
  const half = size * (sprite.screenSize + sprite.worldSize / z);
  const turn = (sprite.turnX * x) / z + (sprite.turnY * y) / z + sprite.turnBias;
  const s = Math.sin(turn * 2 * Math.PI) * half;
  const c = Math.cos(turn * 2 * Math.PI) * half;
  return [
    [-s, c],
    [c, s],
    [s, -c],
    [-c, -s],
  ];
}

// The texture corners of v0..v3 in three.js' (the loaded images are flipped: v up)
const CORNER_UVS = [
  [0, 1],
  [1, 1],
  [1, 0],
  [0, 0],
];

// `trackGlowCorners` on the GPU, in the viewer's camera space (y up: the games' y is -y)
const VERTEX_SHADER = `
attribute float corner;
attribute vec2 cornerUv;
attribute vec4 glowColor;
attribute float glowSize;
attribute float glowLit;
uniform float unitScale;
uniform float screenSize;
uniform float worldSize;
uniform float faded;
uniform vec3 turn;
varying vec2 vUv;
varying vec4 vColor;
void main() {
  vec4 view = modelViewMatrix * vec4(position, 1.0);
  float z = -view.z / unitScale;
  // the same place on the screen, z tested nearer
  vec4 clip = projectionMatrix * vec4(view.xyz / ${TRACK_GLOW_DEPTH_PULL.toFixed(2)}, 1.0);
  vec2 ndc = clip.xy / clip.w;
  if (glowLit < 0.5 || z < ${GLOW_NEAR.toFixed(1)} || z > ${GLOW_FAR.toFixed(1)} || abs(ndc.x) > 1.0 || abs(ndc.y) > 1.0) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    return;
  }
  float x = view.x / unitScale;
  float y = -view.y / unitScale;
  float halfDiagonal = glowSize * (screenSize + worldSize / z);
  float a = (turn.x * x / z + turn.y * y / z + turn.z) * 6.283185307;
  float s = sin(a) * halfDiagonal;
  float c = cos(a) * halfDiagonal;
  vec2 offset = corner < 0.5 ? vec2(-s, c) : corner < 1.5 ? vec2(c, s) : corner < 2.5 ? vec2(s, -c) : vec2(-c, -s);
  // the games' screen y is down
  clip.xy += vec2(offset.x * projectionMatrix[0][0], -offset.y * projectionMatrix[1][1]) * clip.w;
  gl_Position = clip;
  vColor = faded > 0.5 ? glowColor * (1.0 - z / ${GLOW_FAR.toFixed(1)}) : glowColor;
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

// A round glow standing in for the game's texture until it is loaded (or without it), one for every glow
let fallbackGlow: Texture | null = null;

function fallbackGlowTexture(): Texture {
  if (fallbackGlow) {
    return fallbackGlow;
  }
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
  fallbackGlow = new DataTexture(pixels, size, size, RGBAFormat);
  fallbackGlow.needsUpdate = true;
  return fallbackGlow;
}

function glowMaterial(sprite: TrackGlowSprite, texture: Promise<Texture | null>, unitScale: number): ShaderMaterial {
  const material = new ShaderMaterial({
    uniforms: {
      map: { value: fallbackGlowTexture() },
      unitScale: { value: unitScale },
      screenSize: { value: sprite.screenSize },
      worldSize: { value: sprite.worldSize },
      faded: { value: sprite.faded ? 1 : 0 },
      turn: { value: [sprite.turnX, sprite.turnY, sprite.turnBias] },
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
  return material;
}

/**
 * The glows of the light sources of a terrain chunk (`trackLightGlow` dummies) as one entity at the chunk's position:
 * the game's two squares per light (`TrackLightGlowOptions.sprites`) made on the screen by their shader, lit by the
 * sim tick (`isTrackLightLit`). Null for a chunk without lights. `textures`: the game's images by name (`glw0`,
 * `glw3`), a round glow until one is loaded (or without it)
 */
export function spawnTrackLightGlows(
  dummies: GgDummy[],
  chunkPosition: Point3,
  textures: (image: string) => Promise<Texture | null>,
  options: TrackLightGlowOptions,
): Entity3d<ThreeTypeDoc> | null {
  const glows = dummies.map(trackLightGlow).filter(g => !!g) as TrackLightGlow[];
  if (!glows.length) {
    return null;
  }
  const n = glows.length;
  const positions = new Float32Array(n * 12);
  const corners = new Float32Array(n * 4);
  const uvs = new Float32Array(n * 8);
  const colors = new Float32Array(n * 16);
  const sizes = new Float32Array(n * 4);
  const lit = new Float32Array(n * 4);
  const indices: number[] = [];
  glows.forEach((glow, i) => {
    for (let k = 0; k < 4; k++) {
      const v = i * 4 + k;
      positions.set([glow.position.x, glow.position.y, glow.position.z], v * 3);
      corners[v] = k;
      uvs.set(CORNER_UVS[k], v * 2);
      colors.set(glow.color, v * 4);
      sizes[v] = glow.size;
    }
    indices.push(i * 4, i * 4 + 1, i * 4 + 2, i * 4, i * 4 + 2, i * 4 + 3);
  });
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(positions, 3));
  geometry.setAttribute('corner', new BufferAttribute(corners, 1));
  geometry.setAttribute('cornerUv', new BufferAttribute(uvs, 2));
  geometry.setAttribute('glowColor', new BufferAttribute(colors, 4));
  geometry.setAttribute('glowSize', new BufferAttribute(sizes, 1));
  const litAttribute = new BufferAttribute(lit, 1);
  geometry.setAttribute('glowLit', litAttribute);
  geometry.setIndex(indices);
  const group = new Group();
  // entity names are unique in a world
  group.name = `light_glows_${++spawnedGlows}`;
  for (const sprite of options.sprites) {
    const mesh = new Mesh(geometry, glowMaterial(sprite, textures(sprite.image), options.unitScale));
    // the squares are made on the screen
    mesh.frustumCulled = false;
    mesh.renderOrder = 10;
    mesh.name = `${group.name}_${sprite.image}`;
    group.add(mesh);
  }
  const entity = new Entity3d<ThreeTypeDoc>({ object3D: new ThreeDisplayObjectComponent(group) });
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
