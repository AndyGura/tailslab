import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  Camera,
  Color,
  DataTexture,
  DoubleSide,
  Group,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  PerspectiveCamera,
  RepeatWrapping,
  Scene,
  SRGBColorSpace,
  Sprite,
  SpriteMaterial,
  Texture,
  Vector3,
  WebGLRenderer,
} from 'three';
import { sharedRoundGlow } from './glow-texture';

// whether an object and every one above it are visible
function isShown(object: Object3D): boolean {
  for (let o: Object3D | null = object; o; o = o.parent) {
    if (!o.visible) {
      return false;
    }
  }
  return true;
}

/**
 * The lights of an NFS3 / NFS4 car model (car.fce: FCE3, FCE4) as nfs3.exe / nfs4.exe draw them (CarDraw_Lights: nfs3
 * 0x4b8740, nfs4 0x50a3b0, after the parts of every level of detail): glow sprites at the model's light dummies and
 * beams in fog at the headlights. No texture of the car changes (it is uploaded at load and on a repaint only); the
 * parts the headlights show (NFS3 part 12, NFS4 :OL and :ODL) are the controller's (`onHeadlightsChange`).
 *
 * A dummy's name tells the light, letter by letter:
 * - FCE3 (fce3LightGlow): [0] kind (H headlight, T tail light, S siren), [1] facing (F front, R rear: the colour,
 *   alpha and size of H and T), [2] side (L: the siren's left colour), [3] the headlights' flash phase (O, E) while a
 *   cop's siren is on, [4] N: no reflection on a wet road. Every car has HFLO, HFRE, TRLN, TRRN; the cops SMLN, SMRN too.
 * - FCE4 (fce4LightGlow): [0] kind (H headlight, T tail, B brake, R reverse, P parking, S siren), [1] colour
 *   (FCE4_LIGHT_COLORS), [2] not N: a reflection on a wet road, [3] blink phase (O, E; N none), [4] a size digit k
 *   (x k / 5), [5] a digit d: the blink period 2^d ticks (5), [6] a digit q: the phase 3 q ticks (0). Broken lights
 *   (`setBroken`, nfs4.exe car+0xa74 + dummy index) are not drawn.
 *
 * Every state is set by the app that draws the car (TailsLab's viewer: its controls; a game: its car's state), only the
 * blinking and the beams' texture move by themselves (the games' sim ticks, FCE_LIGHT_TICKS_PER_SECOND).
 * Positions are in the model's axes as TailsLab exports them: x right, y forward, z up, metres.
 *
 * SKIPPED: the reflections on a wet road in the rain (Fx_WetRoadReflection, nfs3 0x491bc0, nfs4 0x4e2960: `glw4`
 * quads on the road towards the camera); nfs3.exe's global fade [0x6fbc38] (hardware renderers, the chrome's too); the
 * headlight projector lighting the track and other cars at night (nfs3 0x42d160, nfs4 Cars_Lights 0x44e620) and
 * nfs4.exe's lights of other cars and of the track added to the ambient at night (0x50c580, 0x50c200)
 */

/** The games' sim ticks per second: the blinking and the beams' scroll count them */
export const FCE_LIGHT_TICKS_PER_SECOND = 64;

/** The headlights (nfs3 car+0x660, nfs4 car+0x5f4): 0 off, 1 low beams, 2 high beams */
export type FceHeadlights = 0 | 1 | 2;

/** What CarDraw_Lights reads of the car's state */
export type FceLightsState = {
  headlights: FceHeadlights;
  // the brake input is not 0 (nfs3 car+0x509, nfs4 car+0x451)
  braking: boolean;
  // FCE4: in reverse gear (car+0x453 0)
  reversing: boolean;
  // a cop (nfs3 car+0x200 & 0x20, nfs4 car+0x1f8 & 0x20) with its siren on (nfs3 car+0x734, nfs4 car+0x6ec)
  siren: boolean;
};

/** A light's glow: colour 0xRRGGBB, alpha 0..255, size (the distance of the sprite's corners from its centre, m) */
export type FceGlow = { color: number; alpha: number; size: number };

/** FCE3: the siren colours (Car_UpdateSiren 0x42d020: car+0x7a4 the left dummies', car+0x7a8 the others') */
export const FCE3_SIREN_COLORS = { left: 0x8080ff, right: 0xff8080 };

/** FCE4: the colours of the colour letter name[1] (nfs4.exe CarDraw_Lights), white for any other */
export const FCE4_LIGHT_COLORS: { [letter: string]: number } = {
  B: 0x0000ff,
  O: 0xe4a400,
  R: 0xff0000,
  W: 0xffffff,
  Y: 0xffff00,
};

// Fx_HeadlightBeam's cone: radius at the lamp, radius and distance of its far end (CarDraw_Lights' arguments)
const BEAM_NEAR_RADIUS = 0.1;
const BEAM_FAR_RADIUS = 0.75;
const BEAM_LENGTH = 6;
// the part of the turn about the beam within which a camera looking into it fades it: atan2(0.75, 6) turns x 5
const BEAM_LOOK_FADE = Math.min(Math.max((Math.atan2(BEAM_FAR_RADIUS, BEAM_LENGTH) / (2 * Math.PI)) * 5, 0.05), 1);
const BEAM_MAX_SEGMENTS = 12;

const byte = (value: number): number => Math.min(Math.max(Math.round(value), 0), 255);

/**
 * The dimming of every light by the car's ambient colour 0xRRGGBB (nfs3 CarDraw_AmbientColor 0x4ba810: the track's
 * vertex shading under the car and its wheels, 0x7f7f7f off the track; nfs4 the track light car+0x98c): 1 - 0.3 (r + g
 * + b) / 765, 0.7..1
 */
export const fceLightDim = (ambient: number): number => {
  const sum = ((ambient >> 16) & 0xff) + ((ambient >> 8) & 0xff) + (ambient & 0xff);
  return Math.min(Math.max(1 - (0.3 * sum) / 765, 0.7), 1);
};

/** FCE3: the siren's phase 0..1 at a sim tick (Car_SirenPhase 0x42cff0: tick % 32 / 32, half a second) */
export const fce3SirenPhase = (tick: number): number => (tick % 32) / 32;

/**
 * FCE3: whether a headlight (a dummy of kind H) is lit: with the headlights on, or while a siren is on when name[3] is
 * the flash phase ('O' in the first half of the siren's phase, 'E' in the second; a name of 3 letters always).
 * CarDraw_Lights draws its beam then, its glow when it also faces the camera
 */
export function fce3HeadlightLit(name: string, state: FceLightsState, tick: number): boolean {
  const letters = name.toUpperCase();
  const flash = state.siren ? (fce3SirenPhase(tick) <= 0.5 ? 'O' : 'E') : '';
  return letters[0] === 'H' && (state.headlights !== 0 || (letters[3] ?? '') === flash);
}

/**
 * FCE3: the glow nfs3.exe's CarDraw_Lights draws at a light dummy (Fx_GlowSprite 0x492370), null for none. `dot`: the
 * car's forward direction . the direction from the light to the camera; `dim`: fceLightDim.
 * - T: with the headlights or the brakes on; H: lit (fce3HeadlightLit).
 * - Facing (name[1], F: dot, R: -dot) above 0 only; d = 1 above 0.25, else 4 x facing.
 * - R: red, alpha (198 braking, else 128) x d x dim, size max(facing, 0.25) x 0.8 x dim. F: white, alpha 255 x d x
 *   dim, size facing x 0.8 x dim (x 1.5 with the high beams).
 * - S (the siren on, any facing): s = the triangle wave of the phase (2 p, 2 - 2 p past 1), 1 - s on the right; the
 *   FCE3_SIREN_COLORS, alpha 255 x s x dim, size max(s, 0.25) x 1.5 x dim
 */
export function fce3LightGlow(
  name: string,
  dot: number,
  state: FceLightsState,
  tick: number,
  dim: number,
): FceGlow | null {
  const letters = name.toUpperCase();
  if (letters[0] === 'S') {
    if (!state.siren) {
      return null;
    }
    const phase = fce3SirenPhase(tick);
    const wave = phase * 2 > 1 ? 2 - phase * 2 : phase * 2;
    const left = letters[2] === 'L';
    const s = left ? wave : 1 - wave;
    return {
      color: left ? FCE3_SIREN_COLORS.left : FCE3_SIREN_COLORS.right,
      alpha: byte(s * 255 * dim),
      size: Math.max(s, 0.25) * 1.5 * dim,
    };
  }
  const lit = letters[0] === 'T' ? state.headlights !== 0 || state.braking : fce3HeadlightLit(name, state, tick);
  const facing = letters[1] === 'F' ? dot : letters[1] === 'R' ? -dot : 0;
  if (!lit || !(facing > 0)) {
    return null;
  }
  const d = facing > 0.25 ? 1 : 4 * facing;
  if (letters[1] === 'R') {
    return {
      color: 0xff0000,
      alpha: byte((state.braking ? 198 : 128) * d * dim),
      size: Math.max(facing, 0.25) * 0.8 * dim,
    };
  }
  return { color: 0xffffff, alpha: byte(d * 255 * dim), size: facing * 0.8 * (state.headlights === 2 ? 1.5 : 1) * dim };
}

// a digit of a name, else the fallback (the C library's digit class)
const nameDigit = (letter: string | undefined, fallback: number): number =>
  letter !== undefined && /^[0-9]$/.test(letter) ? +letter : fallback;

/** FCE4: the colour of a light, by name[1] (FCE4_LIGHT_COLORS) */
export const fce4LightColor = (name: string): number => FCE4_LIGHT_COLORS[name.toUpperCase()[1]] ?? 0xffffff;

/**
 * FCE4: a light's blink phase 0..1 at a sim tick: ((tick + 3 q) % 2^d) / 2^d, d = name[5] (5: 32 ticks, half a
 * second), q = name[6] (0)
 */
export const fce4BlinkPhase = (name: string, tick: number): number => {
  const period = 2 ** nameDigit(name[5], 5);
  return ((tick + 3 * nameDigit(name[6], 0)) % period) / period;
};

/**
 * FCE4: the headlights state a headlight (kind H) is drawn with: the car's, but while a cop's siren is on a light with
 * a blink letter name[3] (a letter but N) shines as high beams in its half of its blink phase ('O' the first, 'E'
 * the second), else not at all
 */
export function fce4HeadlightLevel(name: string, state: FceLightsState, tick: number): FceHeadlights {
  const letters = name.toUpperCase();
  const blink = letters[3] ?? '';
  if (state.siren && /^[A-Z]$/.test(blink) && blink !== 'N') {
    return blink === (fce4BlinkPhase(letters, tick) <= 0.5 ? 'O' : 'E') ? 2 : 0;
  }
  return state.headlights;
}

/**
 * FCE4: the glow nfs4.exe's CarDraw_Lights (0x50a3b0) draws at a light dummy (Fx_GlowSprite 0x4e3020), null for none.
 * `dot`: the car's forward direction . the direction from the light to the camera; `rear`: the dummy is behind the
 * model's centre (z < 0, its P light faces back); `dim`: fceLightDim. The colour by name[1] (fce4LightColor), every
 * size x dim x k / 5 (k: the digit name[4], 5); d = 1 above a facing of 0.25, else 4 x facing.
 * - P (parking): with the headlights on, facing dot (-dot when `rear`): alpha 128 d dim, size facing x 0.8.
 * - R (reverse): reversing, facing -dot: alpha 255 d dim, size max(facing, 0.25) x 0.3.
 * - B (brake): braking, facing -dot: alpha 198 d dim, size max(facing, 0.25) x 0.8.
 * - T (tail): with the headlights on or braking, facing -dot: alpha (198 braking, else 128) d dim, size max(facing,
 *   0.25) x 0.8.
 * - H (head): with fce4HeadlightLevel not 0, facing dot: alpha 198 d dim, size facing x 0.8 (x 1.5 at level 2).
 * - S (siren, the siren on, any facing): f = the triangle wave of fce4BlinkPhase (2 p, 2 - 2 p past 1), s = f for
 *   name[3] 'O', else 1 - f: alpha 255 s dim, size max(s, 0.25) x 1.5.
 */
export function fce4LightGlow(
  name: string,
  dot: number,
  state: FceLightsState,
  tick: number,
  dim: number,
  rear: boolean,
): FceGlow | null {
  const letters = name.toUpperCase();
  const kind = letters[0];
  const color = fce4LightColor(letters);
  const scale = (dim * nameDigit(letters[4], 5)) / 5;
  if (kind === 'S') {
    if (!state.siren) {
      return null;
    }
    const phase = fce4BlinkPhase(letters, tick) * 2;
    const wave = phase > 1 ? 2 - phase : phase;
    const s = letters[3] === 'O' ? wave : 1 - wave;
    return { color, alpha: byte(s * 255 * dim), size: Math.max(s, 0.25) * 1.5 * scale };
  }
  const level = kind === 'H' ? fce4HeadlightLevel(letters, state, tick) : 0;
  const rules: { [kind: string]: [boolean, number] } = {
    P: [state.headlights !== 0, rear ? -dot : dot],
    R: [state.reversing, -dot],
    B: [state.braking, -dot],
    T: [state.headlights !== 0 || state.braking, -dot],
    H: [level !== 0, dot],
  };
  const [lit, facing] = rules[kind] ?? [false, 0];
  if (!lit || !(facing > 0)) {
    return null;
  }
  const d = facing > 0.25 ? 1 : 4 * facing;
  switch (kind) {
    case 'P':
      return { color, alpha: byte(d * 128 * dim), size: facing * 0.8 * scale };
    case 'R':
      return { color, alpha: byte(d * 255 * dim), size: Math.max(facing, 0.25) * 0.3 * scale };
    case 'B':
      return { color, alpha: byte(d * 198 * dim), size: Math.max(facing, 0.25) * 0.8 * scale };
    case 'T':
      return {
        color,
        alpha: byte(d * (state.braking ? 198 : 128) * dim),
        size: Math.max(facing, 0.25) * 0.8 * scale,
      };
    default:
      return { color, alpha: byte(d * 198 * dim), size: facing * 0.8 * (level === 2 ? 1.5 : 1) * scale };
  }
}

/**
 * The alpha 0..255 of a headlight's beam (Fx_HeadlightBeam: nfs3 0x492980, nfs4 0x4e3610) by the fog density (nfs3
 * g_fog_density 0x678b40: the track's HRZ `fogDensity` or a fog region, the night tracks 50..80, the day tracks 20 at
 * most; nfs4 g_fog_density 0x741cb0), 0 for none: min((fog - 30) / 30, 1) x 228 above 30, half at `level` 1 (low
 * beams; nfs3: the car's headlights state, so a cop's flashing headlights are as high beams)
 */
export const fceBeamAlpha = (fogDensity: number, level: FceHeadlights): number =>
  fogDensity > 30 ? byte(Math.min((fogDensity - 30) / 30, 1) * (level === 1 ? 0.5 : 1) * 228) : 0;

/** The beam's segments by the camera's distance from the lamp (up to 100 m): 12 x (1 - distance / 100), 3..12 */
export const fceBeamSegments = (distance: number): number =>
  Math.min(Math.max(Math.trunc(BEAM_MAX_SEGMENTS * (1 - distance / 100)), 3), BEAM_MAX_SEGMENTS);

/**
 * The scroll of the beams' texture (nfs3 car+0x944, nfs4 car+0x9b4: 0..2047 of a texture height of 2048): every sim
 * tick passed adds the forward speed in m/s + 1, truncated (nfs3) or rounded (nfs4; its FISTP's rounding mode assumed)
 */
export const fceBeamScrollStep = (version: 3 | 4, scroll: number, ticks: number, speed: number): number =>
  (scroll + Math.max(ticks, 0) * (version === 3 ? Math.trunc(speed + 1) : Math.round(speed + 1))) & 0x7ff;

/**
 * The turn of a glow's sprite in degrees, counter-clockwise (x, y, z: the light in view space, z the depth): the games
 * turn Fx_GlowSprite's corners by nfs3 0.25 x (1 + x / z), nfs4 0.125 x (x / z + y / z) turns; a THREE.Sprite of the
 * same corners has the texture mirrored and 45 degrees more. NFS4's glow is round: its turn does not show
 */
export const fceGlowRotation = (version: 3 | 4, x: number, y: number, z: number): number =>
  version === 3 ? 135 + (90 * x) / z : 45 + (45 * (x + y)) / z;

// a generated beam texture for a car without the game's (SFX.FSH glw1; the glow's: sharedRoundGlow)
let fallbackBeam: DataTexture | null = null;

function beamFallback(): DataTexture {
  if (!fallbackBeam) {
    fallbackBeam = new DataTexture(new Uint8Array([255, 255, 255, 96]), 1, 1);
    fallbackBeam.colorSpace = SRGBColorSpace;
    fallbackBeam.needsUpdate = true;
  }
  return fallbackBeam;
}

// a light dummy: its index in the model's dummies, name and position
type Light = { index: number; name: string; position: Vector3 };

// the glow sprite and the beam of a light at one level of detail
type LightObjects = { light: Light; sprite: Sprite; beam: Mesh | null };

// the lights drawn with a level of detail's body: its meshes give the nearest depth
type LodLights = { group: Group; bodies: Mesh[]; objects: LightObjects[]; shown: Mesh };

const noRaycast = () => {};

// The beam updates of the car lights drawn in each scene, by one hook of the scene (`Scene.onBeforeRender`, called with
// each camera before three.js uploads the geometries of a render) calling the scene's own hook first: cars added to
// and removed from a scene in any order leave its own hook as it was
type BeamUpdate = (camera: Camera) => void;
const sceneBeams = new WeakMap<
  Scene,
  { updates: Set<BeamUpdate>; own: Scene['onBeforeRender']; hook: Scene['onBeforeRender'] }
>();

function addSceneBeams(scene: Scene, update: BeamUpdate) {
  let entry = sceneBeams.get(scene);
  if (!entry) {
    const own = scene.onBeforeRender;
    const updates = new Set<BeamUpdate>();
    const hook: Scene['onBeforeRender'] = (renderer, hooked, camera, ...rest) => {
      own.call(scene, renderer, hooked, camera, ...rest);
      updates.forEach(x => x(camera));
    };
    entry = { updates, own, hook };
    sceneBeams.set(scene, entry);
    scene.onBeforeRender = hook;
  }
  entry.updates.add(update);
}

function removeSceneBeams(scene: Scene, update: BeamUpdate) {
  const entry = sceneBeams.get(scene);
  entry?.updates.delete(update);
  // the scene's own hook back once no car is drawn in it, unless another hook was put over this one since
  if (entry && !entry.updates.size && scene.onBeforeRender === entry.hook) {
    scene.onBeforeRender = entry.own;
    sceneBeams.delete(scene);
  }
}

// the material of the meshes showing the lit lights' sprites, shared: they draw nothing (no vertices)
let shownMaterial: MeshBasicMaterial | null = null;

/**
 * A car's lights in a three.js scene, as nfs3.exe (`version` 3) or nfs4.exe (4) draws them: per level of detail (its
 * body: FCE3 part 0, 5, 10, 11; FCE4 :HB, :MB, :LB, :TB) a group of a sprite per light dummy and a beam per
 * headlight, set before each draw by the camera drawing them
 */
export class FceCarLights {
  private readonly lods: LodLights[] = [];
  private readonly lights: Light[];
  private readonly broken = new Set<number>();
  private readonly glowMaterials: SpriteMaterial[] = [];
  private readonly beamMaterials: MeshBasicMaterial[] = [];
  private glowMap: Texture | null = null;
  private beamMap: Texture | null = null;
  private _glowTexture: Texture | null = null;
  private _beamTexture: Texture | null = null;
  private _headlights: FceHeadlights = 0;
  private _siren = false;
  // the beams' scroll and the tick it was moved at
  private beamScroll = 0;
  private beamTick: number | null = null;
  // the nearest depth of each level's body, by camera and frame
  private readonly nearest = new Map<LodLights, { camera: Camera; frame: number; depth: number }>();
  private disposed = false;

  /** The brake input is not 0: brake lights, brighter tail lights, lit without the headlights */
  braking = false;

  /** FCE4: in reverse gear: the reverse lights */
  reversing = false;

  /** The fog density (g_fog_density, see fceBeamAlpha): the headlight beams above 30 */
  fogDensity = 0;

  /** The car's ambient colour 0xRRGGBB, dims the lights (fceLightDim) */
  ambientColor = 0x7f7f7f;

  /** The car's forward speed in m/s, scrolls the beams' texture (fceBeamScrollStep) */
  speed = 0;

  /** The games' lowest detail setting (nfs3 [0x6fbc30], nfs4 [0x7c3d44] 2) draws no beams */
  beamsEnabled = true;

  /** Called with the headlights state and the siren when either changes: the parts they show */
  onHeadlightsChange: ((headlights: FceHeadlights, siren: boolean) => void) | null = null;

  /** Whether the model has lights a siren flashes (S, FCE4 also H with a blink letter) */
  readonly hasSiren: boolean;

  /** FCE4: whether the model has reverse lights (R) */
  readonly hasReverse: boolean;

  /** Whether the model has headlights (H) */
  readonly hasHeadlights: boolean;

  /** Whether the model has lights braking lights up (FCE3 T, FCE4 B and T) */
  readonly hasBrakeLights: boolean;

  /**
   * The headlights (nfs3 car+0x660, nfs4 car+0x5f4): 0 off, 1 low beams, 2 high beams (1.5 x the glow, beams twice
   * as bright); FCE4 also the tail and parking lights
   */
  get headlights(): FceHeadlights {
    return this._headlights;
  }

  set headlights(value: FceHeadlights) {
    this._headlights = value;
    this.onHeadlightsChange?.(value, this._siren);
  }

  /** A cop's siren is on: the sirens flash, the headlights by their phase letter */
  get siren(): boolean {
    return this._siren;
  }

  set siren(value: boolean) {
    this._siren = value;
    this.onHeadlightsChange?.(this._headlights, value);
  }

  /**
   * The glow sprites' texture, loaded: SFX.FSH `glw3` (32 x 32: nfs3 a white star, nfs4 a round glow;
   * Sfx_LoadTextures nfs3 0x4d5370, nfs4 0x533a80; TailsLab's export `assets/glw3.png`), null for a generated glow.
   * Not owned by the lights
   */
  get glowTexture(): Texture | null {
    return this._glowTexture;
  }

  set glowTexture(texture: Texture | null) {
    this._glowTexture = texture;
    this.glowMap?.dispose();
    // the quad's corners turn the texture over (Fx_GlowSprite's corners in a THREE.Sprite: rotated and mirrored)
    this.glowMap = (texture ?? sharedRoundGlow()).clone();
    this.glowMap.repeat.set(-1, 1);
    this.glowMap.offset.set(1, 0);
    this.glowMap.needsUpdate = true;
    for (const material of this.glowMaterials) {
      material.map = this.glowMap;
      material.needsUpdate = true;
    }
  }

  /** The beams' texture, loaded: SFX.FSH `glw1` (32 x 32 noise; `assets/glw1.png`), null for a plain one. Not owned */
  get beamTexture(): Texture | null {
    return this._beamTexture;
  }

  set beamTexture(texture: Texture | null) {
    this._beamTexture = texture;
    this.beamMap?.dispose();
    // V from the texture's first row, repeated (the scroll)
    this.beamMap = (texture ?? beamFallback()).clone();
    this.beamMap.flipY = false;
    this.beamMap.wrapS = RepeatWrapping;
    this.beamMap.wrapT = RepeatWrapping;
    this.beamMap.needsUpdate = true;
    for (const material of this.beamMaterials) {
      material.map = this.beamMap;
      material.needsUpdate = true;
    }
  }

  /**
   * @param version 3: nfs3.exe's lights (FCE3), 4: nfs4.exe's (FCE4)
   * @param bodies the meshes of each level's body, the lights go into a group of the first one
   * @param dummies the model's dummies (names, positions); the lights are those of the game's kinds
   */
  constructor(
    private readonly version: 3 | 4,
    bodies: Mesh[][],
    dummies: { name: string; position: [number, number, number] }[],
  ) {
    const kinds = version === 3 ? /^[HTS]/i : /^[HTSRBP]/i;
    const lights: Light[] = dummies
      .map((d, index) => ({ index, name: d.name, position: new Vector3(...d.position) }))
      .filter(d => kinds.test(d.name));
    this.lights = lights;
    this.hasSiren = lights.some(l => /^S/i.test(l.name) || (version === 4 && /^H..[A-MO-Z]/i.test(l.name)));
    this.hasReverse = version === 4 && lights.some(l => /^R/i.test(l.name));
    this.hasHeadlights = lights.some(l => /^H/i.test(l.name));
    this.hasBrakeLights = lights.some(l => (version === 3 ? /^T/i : /^[BT]/i).test(l.name));
    this.glowTexture = null;
    this.beamTexture = null;
    if (lights.length > 0) {
      for (const meshes of bodies.filter(b => b.length > 0)) {
        const lod: LodLights = { group: new Group(), bodies: meshes, objects: [], shown: this.createShown() };
        lod.group.name = 'fce_lights';
        lod.group.add(lod.shown);
        lod.shown.onBeforeRender = () => this.updateShown(lod);
        for (const light of lights) {
          lod.objects.push({ light, sprite: this.createSprite(lod, light), beam: this.createBeam(light) });
        }
        for (const { light, sprite, beam } of lod.objects) {
          lod.group.add(sprite);
          if (beam) {
            lod.group.add(beam);
            // the first frame: drawn the next one (three.js uploaded the geometry before this), then by the scene's
            // hook, for each camera before its render uploads the geometry
            beam.onBeforeRender = (renderer, scene, camera) => {
              if (this.hookScene(scene)) {
                this.updateBeam(lod, beam, light, camera);
              }
            };
          }
        }
        meshes[0].add(lod.group);
        this.lods.push(lod);
      }
    }
  }

  /** Draws the light of the dummy `index` (of the model's dummies) at `position` (an edit of the model) */
  moveDummy(index: number, position: [number, number, number]) {
    this.lights.find(l => l.index === index)?.position.set(...position);
  }

  /** FCE4: the light of the dummy `index` broken off (not drawn) or repaired */
  setBroken(index: number, broken: boolean) {
    if (broken) {
      this.broken.add(index);
    } else {
      this.broken.delete(index);
    }
  }

  /** FCE4: whether the light of the dummy `index` is broken off */
  isBroken(index: number): boolean {
    return this.broken.has(index);
  }

  /** Whether the model has lights (dummies of the game's kinds) */
  get hasLights(): boolean {
    return this.lods.length > 0;
  }

  private get state(): FceLightsState {
    return {
      headlights: this._headlights,
      braking: this.braking,
      reversing: this.reversing,
      siren: this._siren && this.hasSiren,
    };
  }

  private static tick(): number {
    return Math.floor((performance.now() * FCE_LIGHT_TICKS_PER_SECOND) / 1000);
  }

  private createSprite(lod: LodLights, light: Light): Sprite {
    const material = new SpriteMaterial({
      map: this.glowMap,
      transparent: true,
      opacity: 0,
      // added with its alpha (source alpha, one: poly flag 1, THRASH state 0x68), behind nearer things, never hidden
      // by its car (the depth of the body's nearest vertex)
      blending: AdditiveBlending,
      depthWrite: false,
    });
    this.glowMaterials.push(material);
    const sprite = new Sprite(material);
    sprite.name = light.name;
    // placed and sized before each draw
    sprite.frustumCulled = false;
    sprite.raycast = noRaycast;
    sprite.onBeforeRender = (renderer, scene, camera) => this.updateSprite(lod, sprite, light, renderer, camera);
    // shown while lit (updateShown)
    sprite.visible = false;
    return sprite;
  }

  /**
   * A mesh drawing nothing, drawn with a level's lights, before them: shows the sprites of the lights lit
   * (updateShown). An unlit light's sprite is hidden, not drawn transparent: each sprite drawn is a draw call
   */
  private createShown(): Mesh {
    shownMaterial ??= new MeshBasicMaterial({ colorWrite: false, depthWrite: false, depthTest: false });
    const shown = new Mesh(new BufferGeometry(), shownMaterial);
    shown.name = 'fce_lights_shown';
    shown.frustumCulled = false;
    shown.raycast = noRaycast;
    return shown;
  }

  /**
   * Shows the sprites of a level's lights drawing a glow facing either way at this tick (fce3LightGlow,
   * fce4LightGlow), hides the others: from the next frame on (what a frame draws is listed before its draws)
   */
  private updateShown(lod: LodLights) {
    const state = this.state;
    const tick = FceCarLights.tick();
    const dim = fceLightDim(this.ambientColor);
    for (const { light, sprite } of lod.objects) {
      sprite.visible =
        !this.disposed &&
        !this.broken.has(light.index) &&
        [1, -1].some(dot => {
          const glow =
            this.version === 3
              ? fce3LightGlow(light.name, dot, state, tick, dim)
              : fce4LightGlow(light.name, dot, state, tick, dim, light.position.y < 0);
          return !!glow && glow.alpha > 0 && glow.size > 0;
        });
    }
  }

  private createBeam(light: Light): Mesh | null {
    if (!/^H/i.test(light.name)) {
      return null;
    }
    const vertices = (BEAM_MAX_SEGMENTS + 1) * 2;
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new BufferAttribute(new Float32Array(vertices * 3), 3));
    geometry.setAttribute('color', new BufferAttribute(new Float32Array(vertices * 4), 4));
    geometry.setAttribute('uv', new BufferAttribute(new Float32Array(vertices * 2), 2));
    // quad i: near ring i, i + 1, far ring i + 1, i (near ring at 2 i, far ring at 2 i + 1)
    const index: number[] = [];
    for (let i = 0; i < BEAM_MAX_SEGMENTS; i++) {
      index.push(2 * i, 2 * i + 2, 2 * i + 3, 2 * i, 2 * i + 3, 2 * i + 1);
    }
    geometry.setIndex(index);
    geometry.setDrawRange(0, 0);
    const material = new MeshBasicMaterial({
      map: this.beamMap,
      vertexColors: true,
      transparent: true,
      blending: AdditiveBlending,
      depthWrite: false,
      side: DoubleSide,
    });
    this.beamMaterials.push(material);
    const beam = new Mesh(geometry, material);
    beam.name = `${light.name}_beam`;
    beam.frustumCulled = false;
    beam.raycast = noRaycast;
    return beam;
  }

  private readonly cameraPosition = new Vector3();
  private readonly lightPosition = new Vector3();
  private readonly viewPosition = new Vector3();
  private readonly forward = new Vector3();
  private readonly toCamera = new Vector3();
  private readonly ndc = new Vector3();
  private readonly placed = new Vector3();
  private readonly viewDirection = new Vector3();
  private readonly bodyView = new Matrix4();
  private readonly axes = new Matrix4();
  private readonly beamRight = new Vector3();
  private readonly beamForward = new Vector3();
  private readonly beamUp = new Vector3();
  private readonly inverse = new Matrix4();
  private readonly beamColor = new Color();

  /** The nearest view depth of a level's body (CarDraw_Part's result, the depth of the lights but sirens), once a frame */
  private nearestDepth(lod: LodLights, renderer: WebGLRenderer, camera: Camera): number {
    const frame = renderer.info.render.frame;
    const cached = this.nearest.get(lod);
    if (cached && cached.camera === camera && cached.frame === frame) {
      return cached.depth;
    }
    let depth = Infinity;
    const m = this.bodyView;
    for (const mesh of lod.bodies) {
      m.multiplyMatrices(camera.matrixWorldInverse, mesh.matrixWorld);
      const e = m.elements;
      const position = mesh.geometry.getAttribute('position');
      for (let i = 0; i < position.count; i++) {
        const z = e[2] * position.getX(i) + e[6] * position.getY(i) + e[10] * position.getZ(i) + e[14];
        depth = Math.min(depth, -z);
      }
    }
    this.nearest.set(lod, { camera, frame, depth });
    return depth;
  }

  /**
   * Fx_GlowSprite (nfs3 0x492370, nfs4 0x4e3020): a square facing the camera at the light's place on screen, its
   * corners `size` from the centre at the light's depth, turned by fceGlowRotation, at the depth of the body's nearest
   * vertex (but sirens) or 0.75 m before the light (S); none beyond 300 m (nearer than 1 m: nfs4) or with its centre
   * off screen. A THREE.Sprite of the same corners: side sqrt(2) size, the texture mirrored
   */
  private updateSprite(lod: LodLights, sprite: Sprite, light: Light, renderer: WebGLRenderer, camera: Camera) {
    const material = sprite.material;
    material.opacity = 0;
    if (this.disposed || this.broken.has(light.index)) {
      return;
    }
    const parent = lod.group;
    parent.updateWorldMatrix(true, false);
    const world = this.lightPosition.copy(light.position).applyMatrix4(parent.matrixWorld);
    const cameraPosition = camera.getWorldPosition(this.cameraPosition);
    const forward = this.forward.set(0, 1, 0).transformDirection(parent.matrixWorld);
    const toCamera = this.toCamera.copy(cameraPosition).sub(world).normalize();
    const dot = forward.dot(toCamera);
    const tick = FceCarLights.tick();
    const dim = fceLightDim(this.ambientColor);
    const glow =
      this.version === 3
        ? fce3LightGlow(light.name, dot, this.state, tick, dim)
        : fce4LightGlow(light.name, dot, this.state, tick, dim, light.position.y < 0);
    const view = this.viewPosition.copy(world).applyMatrix4(camera.matrixWorldInverse);
    const z = -view.z;
    if (!glow || !glow.alpha || !(glow.size > 0) || z <= (this.version === 3 ? 0 : 1) || z > 300) {
      return;
    }
    const ndc = this.ndc.copy(world).project(camera);
    if (Math.abs(ndc.x) > 1 || Math.abs(ndc.y) > 1) {
      return;
    }
    const isSiren = /^S/i.test(light.name);
    const depth = isSiren ? z - 0.75 : this.nearestDepth(lod, renderer, camera);
    const near = (camera as PerspectiveCamera).near ?? 0;
    if (!(depth > near)) {
      return;
    }
    const perspective = (camera as PerspectiveCamera).isPerspectiveCamera;
    // moved along the view ray to that depth: the same place and size on screen
    const share = perspective ? depth / z : 1;
    const placed = perspective
      ? this.placed.copy(world).sub(cameraPosition).multiplyScalar(share).add(cameraPosition)
      : this.placed.copy(world).add(camera.getWorldDirection(this.viewDirection).multiplyScalar(z - depth));
    const scale = parent.matrixWorld.getMaxScaleOnAxis() || 1;
    sprite.position.copy(placed.applyMatrix4(this.inverse.copy(parent.matrixWorld).invert()));
    sprite.scale.setScalar((Math.SQRT2 * glow.size * share) / scale);
    sprite.updateMatrixWorld();
    material.color.setHex(glow.color);
    material.opacity = glow.alpha / 255;
    material.rotation = (fceGlowRotation(this.version, view.x, view.y, z) * Math.PI) / 180;
  }

  /**
   * Fx_HeadlightBeam: an open cone along the car's forward direction from the lamp, radius 0.1 there (white, nfs4 the
   * light's colour; the fceBeamAlpha) to 0.75 six metres ahead (transparent), fceBeamSegments, starting at -0.25 x (1
   * + right . c + up . c) turns about it (c: the direction to the camera), texture U = segment / segments, V 1 - scroll
   * at the lamp and -scroll at the far end (fceBeamScrollStep / 2048), added with its alpha; a camera looking into it
   * (forward . c above 1 - BEAM_LOOK_FADE) fades it to nothing. For every lit headlight, whatever its facing; none
   * beyond 100 m
   */
  private updateBeam(lod: LodLights, beam: Mesh, light: Light, camera: Camera) {
    const geometry = beam.geometry;
    geometry.setDrawRange(0, 0);
    const tick = FceCarLights.tick();
    const state = this.state;
    const level: FceHeadlights =
      this.version === 3
        ? fce3HeadlightLit(light.name, state, tick)
          ? state.headlights === 1
            ? 1
            : 2
          : 0
        : fce4HeadlightLevel(light.name, state, tick);
    const alpha = level ? fceBeamAlpha(this.fogDensity, level) : 0;
    if (this.disposed || this.broken.has(light.index) || !this.beamsEnabled || !alpha) {
      return;
    }
    if (this.beamTick !== tick) {
      const ticks = this.beamTick === null ? 0 : tick - this.beamTick;
      this.beamScroll = fceBeamScrollStep(this.version, this.beamScroll, ticks, this.speed);
      this.beamTick = tick;
    }
    const parent = lod.group;
    parent.updateWorldMatrix(true, false);
    const world = this.lightPosition.copy(light.position).applyMatrix4(parent.matrixWorld);
    const toCamera = this.toCamera.copy(camera.getWorldPosition(this.cameraPosition)).sub(world);
    const distance = toCamera.length();
    if (!distance || distance > 100) {
      return;
    }
    toCamera.divideScalar(distance);
    const axes = this.axes.extractRotation(parent.matrixWorld);
    const right = this.beamRight.set(1, 0, 0).applyMatrix4(axes);
    const forward = this.beamForward.set(0, 1, 0).applyMatrix4(axes);
    const up = this.beamUp.set(0, 0, 1).applyMatrix4(axes);
    const looking = forward.dot(toCamera);
    const fade = looking > 1 - BEAM_LOOK_FADE ? 1 - (looking - (1 - BEAM_LOOK_FADE)) / BEAM_LOOK_FADE : 1;
    const segments = fceBeamSegments(distance);
    const start = -0.25 * (1 + right.dot(toCamera) + up.dot(toCamera));
    const scroll = this.beamScroll / 2048;
    const color = this.version === 3 ? 0xffffff : fce4LightColor(light.name);
    // the game's colour faded, set as sRGB: the vertex colours are in the working (linear) space
    const { r, g, b } = this.beamColor.setRGB(
      (((color >> 16) & 0xff) / 255) * fade,
      (((color >> 8) & 0xff) / 255) * fade,
      ((color & 0xff) / 255) * fade,
      SRGBColorSpace,
    );
    const positions = geometry.getAttribute('position') as BufferAttribute;
    const colors = geometry.getAttribute('color') as BufferAttribute;
    const uvs = geometry.getAttribute('uv') as BufferAttribute;
    const p = light.position;
    const a = (alpha / 255) * fade;
    for (let i = 0; i <= segments; i++) {
      const turn = (start + i / segments) * 2 * Math.PI;
      const [c, s] = [Math.cos(turn), Math.sin(turn)];
      // game x right, y up, z forward: (cos r, sin r, distance) in the model's axes
      positions.setXYZ(2 * i, p.x + c * BEAM_NEAR_RADIUS, p.y, p.z + s * BEAM_NEAR_RADIUS);
      positions.setXYZ(2 * i + 1, p.x + c * BEAM_FAR_RADIUS, p.y + BEAM_LENGTH, p.z + s * BEAM_FAR_RADIUS);
      colors.setXYZW(2 * i, r, g, b, a);
      colors.setXYZW(2 * i + 1, 0, 0, 0, 0);
      uvs.setXY(2 * i, i / segments, 1 - scroll);
      uvs.setXY(2 * i + 1, i / segments, -scroll);
    }
    positions.needsUpdate = true;
    colors.needsUpdate = true;
    uvs.needsUpdate = true;
    geometry.setDrawRange(0, segments * 6);
  }

  // The scene the beams are updated by (`addSceneBeams`); false when it was hooked already
  private hookedScene: Scene | null = null;
  private readonly beamUpdate: BeamUpdate = camera => this.updateBeams(camera);

  private hookScene(scene: Object3D): boolean {
    if (!(scene instanceof Scene) || scene === this.hookedScene) {
      return false;
    }
    this.unhookScene();
    this.hookedScene = scene;
    addSceneBeams(scene, this.beamUpdate);
    return true;
  }

  private unhookScene() {
    if (this.hookedScene) {
      removeSceneBeams(this.hookedScene, this.beamUpdate);
    }
    this.hookedScene = null;
  }

  // the beams of the shown levels of detail, for `camera`
  private updateBeams(camera: Camera) {
    for (const lod of this.lods) {
      for (const { light, beam } of lod.objects) {
        if (beam) {
          if (isShown(beam)) {
            this.updateBeam(lod, beam, light, camera);
          } else {
            beam.geometry.setDrawRange(0, 0);
          }
        }
      }
    }
  }

  dispose() {
    this.disposed = true;
    this.unhookScene();
    for (const lod of this.lods) {
      lod.group.removeFromParent();
      lod.shown.geometry.dispose();
      for (const { beam } of lod.objects) {
        beam?.geometry.dispose();
      }
    }
    for (const material of [...this.glowMaterials, ...this.beamMaterials]) {
      material.dispose();
    }
    this.glowMap?.dispose();
    this.beamMap?.dispose();
  }
}
