import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  Camera,
  DataTexture,
  DoubleSide,
  Group,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  PerspectiveCamera,
  RepeatWrapping,
  SRGBColorSpace,
  Sprite,
  SpriteMaterial,
  Texture,
  Vector3,
  WebGLRenderer,
} from 'three';

/**
 * The lights of an NFS3 car.fce (FCE3) as nfs3.exe draws them (CarDraw_Lights 0x4b8740, after the parts of every level
 * of detail): glow sprites at the model's light dummies, beams in fog at the headlights, and the pop-up headlights
 * (part 12). No texture of the car changes (its texture is uploaded at load and on a repaint only).
 *
 * A dummy's name tells the light: [0] kind (H headlight, T tail light, S siren), [1] facing (F front, R rear: the
 * colour, alpha and size of H and T), [2] side (L: the siren's left colour), [3] the headlights' flash phase (O, E)
 * while a cop's siren is on, [4] N: no reflection on a wet road. Every car has HFLO, HFRE, TRLN, TRRN; the cops SMLN,
 * SMRN too.
 *
 * Every state is set by the app that draws the car (TailsLab's viewer: its controls; a game: its car's state), only the
 * siren and the beams' texture move by themselves (nfs3.exe's sim ticks, FCE3_LIGHT_TICKS_PER_SECOND).
 * Positions are in the model's axes as TailsLab exports them: x right, y forward, z up, metres.
 *
 * SKIPPED: the global fade [0x6fbc38] (hardware renderers, the chrome's too); the reflections on a wet road in the rain
 * (Fx_WetRoadReflection 0x491bc0: `glw4` quads on the road towards the camera); the headlight projector lighting the
 * track and other cars at night (0x42d160)
 */

/** nfs3.exe's sim ticks per second: the siren's phase and the beams' scroll count them */
export const FCE3_LIGHT_TICKS_PER_SECOND = 64;

/** The headlights (car+0x660): 0 off, 1 low beams, 2 high beams */
export type Fce3Headlights = 0 | 1 | 2;

/** What CarDraw_Lights reads of the car's state */
export type Fce3LightsState = {
  headlights: Fce3Headlights;
  // the ramped brake input (car+0x509) is not 0
  braking: boolean;
  // a cop (car+0x200 & 0x20) with its siren on (car+0x734)
  siren: boolean;
};

/** A light's glow: colour 0xRRGGBB, alpha 0..255, size (the distance of the sprite's corners from its centre, m) */
export type Fce3Glow = { color: number; alpha: number; size: number };

/** The siren colours (Car_UpdateSiren 0x42d020: car+0x7a4 the left dummies', car+0x7a8 the others') */
export const FCE3_SIREN_COLORS = { left: 0x8080ff, right: 0xff8080 };

// Fx_HeadlightBeam's cone: radius at the lamp, radius and distance of its far end (CarDraw_Lights' arguments)
const BEAM_NEAR_RADIUS = 0.1;
const BEAM_FAR_RADIUS = 0.75;
const BEAM_LENGTH = 6;
// the part of the turn about the beam within which a camera looking into it fades it: atan2(0.75, 6) turns x 5
const BEAM_LOOK_FADE = Math.min(Math.max((Math.atan2(BEAM_FAR_RADIUS, BEAM_LENGTH) / (2 * Math.PI)) * 5, 0.05), 1);
const BEAM_MAX_SEGMENTS = 12;

const byte = (value: number): number => Math.min(Math.max(Math.round(value), 0), 255);

/**
 * The dimming of every light by the car's ambient colour 0xRRGGBB (CarDraw_AmbientColor 0x4ba810: the track's vertex
 * shading under the car and its wheels, 0x7f7f7f off the track): 1 - 0.3 (r + g + b) / 765, 0.7..1
 */
export const fce3LightDim = (ambient: number): number => {
  const sum = ((ambient >> 16) & 0xff) + ((ambient >> 8) & 0xff) + (ambient & 0xff);
  return Math.min(Math.max(1 - (0.3 * sum) / 765, 0.7), 1);
};

/** The siren's phase 0..1 at a sim tick (Car_SirenPhase 0x42cff0: tick % 32 / 32, half a second) */
export const fce3SirenPhase = (tick: number): number => (tick % 32) / 32;

/**
 * Whether a headlight (a dummy of kind H) is lit: with the headlights on, or while a siren is on when name[3] is the
 * flash phase ('O' in the first half of the siren's phase, 'E' in the second; a name of 3 letters always). CarDraw_Lights
 * draws its beam then, its glow when it also faces the camera
 */
export function fce3HeadlightLit(name: string, state: Fce3LightsState, tick: number): boolean {
  const letters = name.toUpperCase();
  const flash = state.siren ? (fce3SirenPhase(tick) <= 0.5 ? 'O' : 'E') : '';
  return letters[0] === 'H' && (state.headlights !== 0 || (letters[3] ?? '') === flash);
}

/**
 * The glow CarDraw_Lights draws at a light dummy (Fx_GlowSprite 0x492370), null for none. `dot`: the car's forward
 * direction . the direction from the light to the camera; `dim`: fce3LightDim.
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
  state: Fce3LightsState,
  tick: number,
  dim: number,
): Fce3Glow | null {
  const letters = name.toUpperCase();
  const phase = fce3SirenPhase(tick);
  if (letters[0] === 'S') {
    if (!state.siren) {
      return null;
    }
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

/**
 * The alpha 0..255 of the headlight beams (Fx_HeadlightBeam 0x492980) by the fog density (g_fog_density 0x678b40: the
 * track's HRZ `fogDensity` or a fog region; the night tracks have 50..80, the day tracks 20 at most), 0 for none:
 * min((fog - 30) / 30, 1) x 228 above 30, half with the low beams
 */
export const fce3BeamAlpha = (fogDensity: number, headlights: Fce3Headlights): number =>
  fogDensity > 30 ? byte(Math.min((fogDensity - 30) / 30, 1) * (headlights === 1 ? 0.5 : 1) * 228) : 0;

/** The beam's segments by the camera's distance from the lamp (up to 100 m): 12 x (1 - distance / 100), 3..12 */
export const fce3BeamSegments = (distance: number): number =>
  Math.min(Math.max(Math.trunc(BEAM_MAX_SEGMENTS * (1 - distance / 100)), 3), BEAM_MAX_SEGMENTS);

/**
 * The scroll of the beams' texture (car+0x944, 0..2047 of a texture height of 2048): every sim tick passed adds
 * trunc(forward speed m/s + 1)
 */
export const fce3BeamScrollStep = (scroll: number, ticks: number, speed: number): number =>
  (scroll + Math.max(ticks, 0) * Math.trunc(speed + 1)) & 0x7ff;

// generated textures for a car without the game's (SFX.FSH glw3, glw1)
let fallbackGlow: DataTexture | null = null;
let fallbackBeam: DataTexture | null = null;

function glowFallback(): DataTexture {
  if (!fallbackGlow) {
    const size = 32;
    const data = new Uint8Array(size * size * 4);
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        const r = Math.hypot(x + 0.5 - size / 2, y + 0.5 - size / 2) / (size / 2);
        data.set([255, 255, 255, byte(255 * Math.max(1 - r, 0) ** 2)], (y * size + x) * 4);
      }
    }
    fallbackGlow = new DataTexture(data, size, size);
    fallbackGlow.colorSpace = SRGBColorSpace;
    fallbackGlow.needsUpdate = true;
  }
  return fallbackGlow;
}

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
type LodLights = { group: Group; bodies: Mesh[]; objects: LightObjects[] };

const noRaycast = () => {};

/**
 * nfs3.exe's car lights in a three.js scene: per level of detail (a body: part 0, 5, 10 or 11) a group of a sprite
 * per light dummy and a beam per headlight, set before each draw by the camera drawing them; `popUps`: the meshes of
 * part 12 (the pop-up headlights), with materials of their own, drawn with the headlights on (CarDraw_Race 0x4bb4c0:
 * with the high and medium bodies). Their materials' `visible` is the lights', the meshes' own stays the app's.
 */
export class Fce3CarLights {
  private readonly lods: LodLights[] = [];
  private readonly lights: Light[];
  private readonly glowMaterials: SpriteMaterial[] = [];
  private readonly beamMaterials: MeshBasicMaterial[] = [];
  private glowMap: Texture | null = null;
  private beamMap: Texture | null = null;
  private _glowTexture: Texture | null = null;
  private _beamTexture: Texture | null = null;
  private _headlights: Fce3Headlights = 0;
  // the beams' scroll (car+0x944) and the tick it was moved at
  private beamScroll = 0;
  private beamTick: number | null = null;
  // the nearest depth of each level's body, by camera and frame
  private readonly nearest = new Map<LodLights, { camera: Camera; frame: number; depth: number }>();
  private disposed = false;

  /** The brake input is not 0 (car+0x509): brighter tail lights, lit without the headlights */
  braking = false;

  /** A cop's siren is on (car+0x734): the S dummies flash, the headlights flash by their phase letter */
  siren = false;

  /** The fog density (g_fog_density, see fce3BeamAlpha): the headlight beams above 30 */
  fogDensity = 0;

  /** The car's ambient colour 0xRRGGBB, dims the lights (fce3LightDim) */
  ambientColor = 0x7f7f7f;

  /** The car's forward speed in m/s, scrolls the beams' texture (fce3BeamScrollStep) */
  speed = 0;

  /** The game's detail setting [0x6fbc30] 2 (the lowest) draws no beams */
  beamsEnabled = true;

  /** Whether the model has siren dummies */
  readonly hasSiren: boolean;

  /** The headlights (car+0x660): 0 off, 1 low beams, 2 high beams (1.5 x the glow, beams twice as bright) */
  get headlights(): Fce3Headlights {
    return this._headlights;
  }

  set headlights(value: Fce3Headlights) {
    this._headlights = value;
    this.updatePopUps();
  }

  /**
   * The glow sprites' texture, loaded: SFX.FSH `glw3` (32 x 32, a white star, Sfx_LoadTextures 0x4d5370; TailsLab's
   * export `assets/glw3.png`), null for a generated glow. Not owned by the lights
   */
  get glowTexture(): Texture | null {
    return this._glowTexture;
  }

  set glowTexture(texture: Texture | null) {
    this._glowTexture = texture;
    this.glowMap?.dispose();
    // the quad's corners turn the texture over (Fx_GlowSprite's corners in a THREE.Sprite: rotated and mirrored)
    this.glowMap = (texture ?? glowFallback()).clone();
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
   * @param bodies the meshes of each level's body (part 0, 5, 10, 11), the lights go into a group of the first one
   * @param dummies the model's dummies (names, positions); the lights are those of kind H, T, S
   * @param popUps the meshes of part 12, their materials already their own
   */
  constructor(
    bodies: Mesh[][],
    dummies: { name: string; position: [number, number, number] }[],
    private readonly popUps: Mesh[],
  ) {
    const lights: Light[] = dummies
      .map((d, index) => ({ index, name: d.name, position: new Vector3(...d.position) }))
      .filter(d => /^[HTS]/i.test(d.name));
    this.lights = lights;
    this.hasSiren = lights.some(l => /^S/i.test(l.name));
    this.glowTexture = null;
    this.beamTexture = null;
    if (lights.length > 0) {
      for (const meshes of bodies.filter(b => b.length > 0)) {
        const lod: LodLights = { group: new Group(), bodies: meshes, objects: [] };
        lod.group.name = 'fce3_lights';
        for (const light of lights) {
          lod.objects.push({ light, sprite: this.createSprite(lod, light), beam: this.createBeam(light) });
        }
        for (const { light, sprite, beam } of lod.objects) {
          lod.group.add(sprite);
          if (beam) {
            lod.group.add(beam);
            beam.onBeforeRender = (renderer, scene, camera) => this.updateBeam(lod, beam, light, camera);
          }
        }
        meshes[0].add(lod.group);
        this.lods.push(lod);
      }
    }
    this.updatePopUps();
  }

  /** Draws the light of the dummy `index` (of the model's dummies) at `position` (an edit of the model) */
  moveDummy(index: number, position: [number, number, number]) {
    this.lights.find(l => l.index === index)?.position.set(...position);
  }

  /** Whether the model has lights (H, T or S dummies) */
  get hasLights(): boolean {
    return this.lods.length > 0;
  }

  private get state(): Fce3LightsState {
    return { headlights: this._headlights, braking: this.braking, siren: this.siren && this.hasSiren };
  }

  private static tick(): number {
    return Math.floor((performance.now() * FCE3_LIGHT_TICKS_PER_SECOND) / 1000);
  }

  private updatePopUps() {
    for (const mesh of this.popUps) {
      for (const material of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) {
        material.visible = this._headlights !== 0;
      }
    }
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
    return sprite;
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
  private readonly inverse = new Matrix4();

  /** The nearest view depth of a level's body (CarDraw_Part's result, the depth of the lights H and T), once a frame */
  private nearestDepth(lod: LodLights, renderer: WebGLRenderer, camera: Camera): number {
    const frame = renderer.info.render.frame;
    const cached = this.nearest.get(lod);
    if (cached && cached.camera === camera && cached.frame === frame) {
      return cached.depth;
    }
    let depth = Infinity;
    const m = new Matrix4();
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
   * Fx_GlowSprite: a square facing the camera at the light's place on screen, its corners `size` from the centre at
   * the light's depth, turned by 0.25 x (1 + x / z) turns (x, z: the light in view space), at the depth of the body's
   * nearest vertex (H, T) or 0.75 m before the light (S); none beyond 300 m or with its centre off screen. A
   * THREE.Sprite of the same corners: side sqrt(2) size, the texture mirrored, rotated 135 + 90 x / z degrees
   */
  private updateSprite(lod: LodLights, sprite: Sprite, light: Light, renderer: WebGLRenderer, camera: Camera) {
    const material = sprite.material;
    material.opacity = 0;
    if (this.disposed) {
      return;
    }
    const parent = lod.group;
    parent.updateWorldMatrix(true, false);
    const world = this.lightPosition.copy(light.position).applyMatrix4(parent.matrixWorld);
    const cameraPosition = camera.getWorldPosition(this.cameraPosition);
    const forward = this.forward.set(0, 1, 0).transformDirection(parent.matrixWorld);
    const toCamera = this.toCamera.copy(cameraPosition).sub(world).normalize();
    const glow = fce3LightGlow(light.name, forward.dot(toCamera), this.state, Fce3CarLights.tick(), this.dim);
    const view = this.viewPosition.copy(world).applyMatrix4(camera.matrixWorldInverse);
    const z = -view.z;
    if (!glow || !glow.alpha || z <= 0 || z > 300) {
      return;
    }
    const ndc = world.clone().project(camera);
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
      ? world.clone().sub(cameraPosition).multiplyScalar(share).add(cameraPosition)
      : world.clone().add(camera.getWorldDirection(new Vector3()).multiplyScalar(z - depth));
    const scale = parent.matrixWorld.getMaxScaleOnAxis() || 1;
    sprite.position.copy(placed.applyMatrix4(this.inverse.copy(parent.matrixWorld).invert()));
    sprite.scale.setScalar((Math.SQRT2 * glow.size * share) / scale);
    sprite.updateMatrixWorld();
    material.color.setHex(glow.color);
    material.opacity = glow.alpha / 255;
    material.rotation = ((135 + (90 * view.x) / z) * Math.PI) / 180;
  }

  private get dim(): number {
    return fce3LightDim(this.ambientColor);
  }

  /**
   * Fx_HeadlightBeam: an open cone along the car's forward direction from the lamp, radius 0.1 there (white, the
   * fce3BeamAlpha) to 0.75 six metres ahead (transparent), fce3BeamSegments, starting at -0.25 x (1 + right . c + up
   * . c) turns about it (c: the direction to the camera), texture U = segment / segments, V 1 - scroll at the lamp
   * and -scroll at the far end (fce3BeamScrollStep / 2048), added with its alpha; a camera looking into it (forward
   * . c above 1 - BEAM_LOOK_FADE) fades it to nothing. None beyond 100 m
   */
  private updateBeam(lod: LodLights, beam: Mesh, light: Light, camera: Camera) {
    const geometry = beam.geometry;
    geometry.setDrawRange(0, 0);
    const tick = Fce3CarLights.tick();
    const alpha = fce3BeamAlpha(this.fogDensity, this._headlights);
    if (this.disposed || !this.beamsEnabled || !alpha || !fce3HeadlightLit(light.name, this.state, tick)) {
      return;
    }
    if (this.beamTick !== tick) {
      this.beamScroll = fce3BeamScrollStep(
        this.beamScroll,
        this.beamTick === null ? 0 : tick - this.beamTick,
        this.speed,
      );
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
    const axes = parent.matrixWorld.clone().extractRotation(parent.matrixWorld);
    const right = new Vector3(1, 0, 0).applyMatrix4(axes);
    const forward = new Vector3(0, 1, 0).applyMatrix4(axes);
    const up = new Vector3(0, 0, 1).applyMatrix4(axes);
    const looking = forward.dot(toCamera);
    const fade = looking > 1 - BEAM_LOOK_FADE ? 1 - (looking - (1 - BEAM_LOOK_FADE)) / BEAM_LOOK_FADE : 1;
    const segments = fce3BeamSegments(distance);
    const start = -0.25 * (1 + right.dot(toCamera) + up.dot(toCamera));
    const scroll = this.beamScroll / 2048;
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
      colors.setXYZW(2 * i, fade, fade, fade, a);
      colors.setXYZW(2 * i + 1, 0, 0, 0, 0);
      uvs.setXY(2 * i, i / segments, 1 - scroll);
      uvs.setXY(2 * i + 1, i / segments, -scroll);
    }
    positions.needsUpdate = true;
    colors.needsUpdate = true;
    uvs.needsUpdate = true;
    geometry.setDrawRange(0, segments * 6);
  }

  dispose() {
    this.disposed = true;
    for (const lod of this.lods) {
      lod.group.removeFromParent();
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
