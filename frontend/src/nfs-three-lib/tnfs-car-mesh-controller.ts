import {
  Camera,
  ClampToEdgeWrapping,
  Color,
  Material,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  Texture,
  Vector3,
} from 'three';
import { AssetTextureLoader } from './asset-texture-loader';
import { setupNfs1Texture } from './nfs1-model-utils';
import { CarMeshController } from './car-mesh-controller';
import { SceneSun } from './scene-sky';
import { Pnt3, Point3 } from '@gg-web-engine/core';

// tnfs_car_data.tire_skid_front/rear bits, set by the player's physics (tnfs_car_tire_force): wheels locked (brakes,
// handbrake) or sliding sideways past the cutoff angle; wheelspin
export const TYRE_SKID_LOCKED = 1;
export const TYRE_SKID_SPIN = 2;

// gfx_car_tyre_textures: one drawn frame per 30 Hz tick; speeds in physics m/s (16.16 0x1999, 0xa0000, 0x1e0000)
export const TYRE_FRAME_MS = 1000 / 30;
const MAX_TYRE_FRAMES_PER_UPDATE = 4;
const TYRE_STILL_SPEED = 0x1999 / 0x10000;
const TYRE_FLICKER_SPEED = 10;
const TYRE_FAST_SPEED = 30;
// movement in a frame under which the front tyres stand (0x1999, the original's |dx| + |dy|)
const TYRE_STILL_MOVE = 0x1999 / 0x10000;
// interface index of CarMeshController.wheelPositions (front left, front right, rear left, rear right) -> `wheels` index
const WHEEL_OF_INTERFACE = [1, 0, 3, 2];

/*
 * How the original draws a car (DOS gfx_draw_car_model 0x74766, gfx_ori_sort_polys 0xa1a00; PSX and SE the same): the
 * model's polygons are in partitions, drawn one after the other, each depth-sorted on its own: `inside` (circ, the
 * inner tyre faces; shad, the tyre bottoms seen from the front and back), then `surface` (the body), then `outside`
 * (the four wheel quads). So the wheels are always painted over their own body when they face the camera (they are
 * single-sided: the far ones are culled), and the inside parts always under it. TailsLab writes the partition
 * of each mesh into its node extras (`userData.partition`); models converted before have none: see partitionOf.
 */
// The original has no depth test: it paints the wheels over their own body whatever the distance. In a z-buffer they
// are moved toward the camera along the view ray instead (the screen position stays, the depth shrinks), only as far as
// the own body can be in front of them: a body point between a wheel and the camera is at most `gap` farther out than
// the wheel (the body's widest point minus the wheel's innermost one, per axle; a steered front wheel's inner edge
// moves in), so along the ray at most gap / sin(angle between the ray and the car's side). Most cars: gap 0-5 cm, the
// Diablo's front 13 cm, the Warrior's rear 24 cm, plus up to ~22 cm on a fully steered front wheel. Up to this grazing
// angle (5 degrees, where the wheel is a sliver), beyond it the bias stays. Other cars and objects closer than the bias
// in front of a wheel get it over them
const WHEEL_BIAS_MIN_SIN = Math.sin((5 * Math.PI) / 180);
// against depth precision
const WHEEL_BIAS_MARGIN = 0.02;
// how far a steered front wheel's inner edge can move in when the model has no steering morphs (turned by rotation)
const WHEEL_STEER_ROTATION_GAP = 0.2;
// the inside parts lose against the body where they meet it
const INSIDE_POLYGON_OFFSET = 2;
// the outside parts but the wheels (the Japanese versions' number plates, wings, lights: the R390's brake lights lie on
// its body's faces) win against the body where they meet it
const OUTSIDE_POLYGON_OFFSET = -2;

// gfx_car_steer_wheel_morphs (DOS 0x73f7f, SE 0x458818): the front wheels (and their inner circ quads) are morphed
// toward left_turn / right_turn with weight -steer_angle / 0x200000 (both morphs turn their wheel left at a positive
// weight; 0x200000 = 45 degrees of steer_angle), each only while its side faces the camera: the direction to the camera
// at least 0xa0000 (14.06 degrees) away from the car's long axis. Not a rotation: the morph of weight 1 turns the wheel
// about 30 degrees. The game morphs the player's car only, here every car is
const STEER_MORPH_WEIGHT_PER_RAD = 1 / (Math.PI / 4);
const STEER_MORPH_MIN_SIDE = Math.sin((0xa0000 / 0x1000000) * 2 * Math.PI);

type CarPartition = 'inside' | 'surface' | 'outside';

/**
 * `car_colors.json` TailsLab writes next to the textures of a TNFS car model (CFM): colors of the PNGs (`#rrggbb`)
 * that stand for palette indices the game draws in other colors (Win95 SE gfx_draw_car_model 0x458d4c,
 * gfx_shpi_remap_to_vga_palette 0x4470e0), and the textures having them. A PSX model (the PSH of a VSM / WSM car
 * archive) has the same file for the CLUT entries the PSX game writes over: `tail_lights`, and a `light_bar` of two
 * colors (red, blue) which other cars keep as in the PNGs (`blackLightBar` off). The same keys for every car: which role a car
 * has (a cop) is up to the game. TailsLab keeps these PNG colors unique
 */
export interface TnfsCarColors {
  /** colors the car's `!xxx` gives to its entries of the game's 256-color palette in 8-bit modes, not for the textures */
  palette_slice?: string[];
  /** index 254: the car's tail light palette entry, `on` while braking */
  tail_lights?: { texture_color: string; textures: string[]; off: string; on: string };
  /**
   * indices 250..253: a cop's light bar, `siren_colors` and `siren_colors_swapped` alternate during a police chase;
   * other cars have them black
   */
  light_bar?: {
    texture_colors: string[];
    textures: string[];
    siren_colors: string[];
    siren_colors_swapped: string[];
    swap_interval_ms: number;
  };
}

/**
 * How indices 250..253 are drawn: black (as the game does on cars; as in the PNGs without the controller's
 * `blackLightBar`), the cop's light bar, or as in the PNGs
 */
export type TnfsLightBarMode = 'black' | 'siren' | 'texture';

const hexColor = (color: string) => parseInt(color.substring(1), 16);

// Most colors a texture has replaced at once: the tail light and the four light bar colors
const MAX_RECOLORS = 5;
// How far (per channel, 0..1) a texel may be from a PNG color to be replaced: the texel is exact (nearest filter, no
// mipmaps) but goes through the GPU's sRGB decode and back, and paints have some light pixels a step or two off (the
// red Viper's tail lights). No other color of the textures and paints is that close to one of them (checked 2026-10-19)
const RECOLOR_TOLERANCE = 2.5 / 255;

/**
 * The colors a material draws replaced (see TnfsCarColors), as shader uniforms: the PNG colors (sRGB, 0..1) and their
 * replacements (linear), the first `count` of them. Replaced in the fragment shader, not in a recolored copy of the
 * texture: reading a canvas back gets noise from anti-fingerprinting (Safari 26 by default, Brave, Firefox's strict
 * mode), and then no pixel matches (the ZR1's tail lights stayed the PNG's green)
 */
class RecolorUniforms {
  readonly from = { value: Array.from({ length: MAX_RECOLORS }, () => new Vector3()) };
  readonly to = { value: Array.from({ length: MAX_RECOLORS }, () => new Color()) };
  readonly count = { value: 0 };

  /** These colors (0xRRGGBB) replaced, PNG color -> color */
  set(replacements: Map<number, number>) {
    let i = 0;
    for (const [from, to] of replacements) {
      if (i >= MAX_RECOLORS) break;
      this.from.value[i].set(from >> 16, (from >> 8) & 0xff, from & 0xff).divideScalar(255);
      this.to.value[i].setHex(to);
      i++;
    }
    this.count.value = i;
  }
}

/** The material draws the colors of `uniforms` replaced (on top of its other shader changes) */
function recolorInShader(material: Material, uniforms: RecolorUniforms) {
  const previous = material.onBeforeCompile;
  const previousKey = material.customProgramCacheKey;
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    shader.uniforms['tnfsRecolorFrom'] = uniforms.from;
    shader.uniforms['tnfsRecolorTo'] = uniforms.to;
    shader.uniforms['tnfsRecolorCount'] = uniforms.count;
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
        uniform vec3 tnfsRecolorFrom[${MAX_RECOLORS}];
        uniform vec3 tnfsRecolorTo[${MAX_RECOLORS}];
        uniform int tnfsRecolorCount;`,
      )
      .replace(
        '#include <map_fragment>',
        `#include <map_fragment>
        #ifdef USE_MAP
        {
          vec3 texel = sRGBTransferOETF( sampledDiffuseColor ).rgb;
          for ( int i = 0; i < ${MAX_RECOLORS}; i++ ) {
            if ( i >= tnfsRecolorCount ) break;
            if ( all( lessThan( abs( texel - tnfsRecolorFrom[ i ] ), vec3( ${RECOLOR_TOLERANCE.toFixed(6)} ) ) ) ) {
              diffuseColor.rgb = diffuse * tnfsRecolorTo[ i ];
              break;
            }
          }
        }
        #endif`,
      );
  };
  material.customProgramCacheKey = () => `${previousKey.call(material)}|tnfs-recolor`;
  material.needsUpdate = true;
}

/** A mesh's partition (see above), by TailsLab's extras, else by name for the models converted before */
function partitionOf(mesh: Mesh): CarPartition {
  const partition = mesh.userData?.['partition'];
  if (partition === 'inside' || partition === 'surface' || partition === 'outside') {
    return partition;
  }
  if (mesh.name.startsWith('lbl__lt_') || mesh.name.startsWith('lbl__rt_')) {
    return 'outside';
  }
  return ['circ', 'shad'].includes(mesh.name) ? 'inside' : 'surface';
}

/** Moves a wheel's vertices toward the camera along their view ray, for a body up to `gap` outside it (see above) */
function biasTowardCamera(material: Material, gap: { value: number }) {
  material.onBeforeCompile = shader => {
    shader.uniforms['wheelBiasGap'] = gap;
    shader.vertexShader = shader.vertexShader.replace(
      '#include <common>',
      '#include <common>\nuniform float wheelBiasGap;',
    );
    shader.vertexShader = shader.vertexShader.replace(
      '#include <project_vertex>',
      `#include <project_vertex>
      {
        float viewDistance = length(mvPosition.xyz);
        vec3 side = normalize((modelViewMatrix * vec4(1.0, 0.0, 0.0, 0.0)).xyz);
        float sinToSide = max(abs(dot(mvPosition.xyz, side)) / max(viewDistance, 1e-6), ${WHEEL_BIAS_MIN_SIN.toFixed(4)});
        float bias = wheelBiasGap / sinToSide + ${WHEEL_BIAS_MARGIN.toFixed(3)};
        float biased = max(viewDistance - bias, min(viewDistance, 0.2));
        gl_Position = projectionMatrix * vec4(mvPosition.xyz * (biased / max(viewDistance, 1e-6)), 1.0);
      }`,
    );
  };
  material.customProgramCacheKey = () => 'tnfs-wheel-bias';
}

/**
 * TNFS car (PC, PSX, Saturn): the tyre textures (`updateTyres`), steering, the tail lights the game lights while
 * braking (`tailLightsOn`), a cop's light bar (`lightBar`, `sirenActive`, `updateLights`), both by `update`.
 * CarMeshController: the wheel slip is the tyre skid bits; no headlights, reverse lights, nitrous, damage, dummies or
 * lighting (the cars are drawn unlit)
 */
export class TnfsCarMeshController implements CarMeshController {
  frontTyreMaterial: MeshBasicMaterial | null = null;
  rearTyreMaterial: MeshBasicMaterial | null = null;

  // the materials drawing colors of carColors replaced, by the names of the textures they draw, see recolor
  private readonly recolored: { names: string[]; uniforms: RecolorUniforms }[] = [];
  // time to the next swap of the siren colors, and whether they are swapped now
  private sirenTime = 0;
  private sirenSwapped = false;
  // tyr1..tyr4 on both axles: the game puts them on frntires and rertires, the Warrior's rear rty* are never shown
  tyreTextures: Texture[] = [];
  private frontTyreIndex = 0;
  private rearTyreIndex = 0;
  // the original's frame phases (start values as there), see updateTyres
  private tyreFrameTime = 0;
  private tyrePhase = 1;
  private tyrePhaseSlow = 1;
  // the Diablo's front tyres turn whether the car moves or not, see updateTyres
  private readonly frontTyresIgnoreMotion: boolean;

  // the model has the four wheels (labels lt_frnt, rt_frnt, lt_rear, rt_rear): the tyres and the steering work
  public readonly hasWheels: boolean;
  // order: front right, front left, rear right, rear left
  public wheels: Mesh[] = [];
  public wheelIdlePositions: Point3[] = [];
  // order: right, left
  public frontWheels: Mesh[] = [];

  private _tailLightsOn: boolean = false;
  get tailLightsOn(): boolean {
    return this._tailLightsOn;
  }

  set tailLightsOn(value: boolean) {
    if (value === this._tailLightsOn) return;
    this._tailLightsOn = value;
    this.recolor(this.carColors?.tail_lights?.textures);
  }

  private _sirenActive: boolean = false;
  get sirenActive(): boolean {
    return this._sirenActive;
  }

  /**
   * The cop's light bar flashes (police chase, lightBar 'siren'): its colors swap every `swap_interval_ms` in
   * updateLights. When it stops, they stay as they are, as in the game
   */
  set sirenActive(value: boolean) {
    if (value === this._sirenActive) return;
    this._sirenActive = value;
    this.sirenTime = 0;
  }

  private _lightBar: TnfsLightBarMode = 'black';
  get lightBar(): TnfsLightBarMode {
    return this._lightBar;
  }

  /**
   * How indices 250..253 are drawn: 'black' for cars (as in the PNGs without `blackLightBar`), 'siren' for a cop (see
   * sirenActive), 'texture' as in the PNGs
   */
  set lightBar(value: TnfsLightBarMode) {
    if (value === this._lightBar) return;
    this._lightBar = value;
    this.recolor(this.carColors?.light_bar?.textures);
  }

  // CarMeshController

  /** The car's speed along its length (m/s, speed_local_lon): the tyre textures follow its size (updateTyres) */
  speed = 0;
  /** The car's movement over the ground (m/s): the front tyres stand below 0.1 m per frame (updateTyres) */
  groundSpeed = 0;

  /** The tyre skid bits (updateTyres), for a model with wheels */
  get hasWheelSlip(): boolean {
    return this.hasWheels;
  }

  /** TYRE_SKID_SPIN of the front axle */
  frontWheelspin = false;
  /** TYRE_SKID_SPIN of the rear axle */
  rearWheelspin = false;
  /** TYRE_SKID_LOCKED of the front axle (wins over the spin) */
  frontWheelsLocked = false;
  /** TYRE_SKID_LOCKED of the rear axle (wins over the spin) */
  rearWheelsLocked = false;

  private _wheelPositions: [number, number, number][] = [];
  /** wheelIdlePositions in the interface's order: front left, front right, rear left, rear right */
  get wheelPositions(): readonly (readonly [number, number, number])[] {
    return this._wheelPositions;
  }

  /** The wheel's mesh at its idle position + (0, 0, lift) */
  setWheelLift(index: number, lift: number): void {
    const i = WHEEL_OF_INTERFACE[index];
    const wheel = this.wheels[i];
    if (!wheel) {
      return;
    }
    const idle = this.wheelIdlePositions[i];
    wheel.position.set(idle.x, idle.y, idle.z + lift);
  }

  /** The tail lights are the brake lights: `tailLightsOn` */
  get hasBrakeLights(): boolean {
    return !!this.carColors?.tail_lights;
  }

  get brakeLightsOn(): boolean {
    return this.tailLightsOn;
  }

  set brakeLightsOn(value: boolean) {
    this.tailLightsOn = value;
  }

  /** A light bar flashes with `lightBar` 'siren' only */
  get hasSiren(): boolean {
    return !!this.carColors?.light_bar;
  }

  readonly hasHeadlights = false;
  headlightsOn = false;
  readonly hasReverseLights = false;
  reverseLightsOn = false;
  readonly hasNitrous = false;
  nitrous = false;
  readonly hasDamage = false;
  damage = 0;
  sceneLighting: SceneSun | null = null;

  moveDummy(_id: string, _position: [number, number, number]): void {}

  /** The tyre textures (`updateTyres`) and the siren (`updateLights`) */
  update(deltaMs: number): void {
    this.updateTyres(deltaMs);
    this.updateLights(deltaMs);
  }

  /** Lights over time (the siren), once per frame */
  updateLights(deltaMs: number): void {
    const lightBar = this.carColors?.light_bar;
    if (!lightBar || !this._sirenActive || this._lightBar !== 'siren') {
      return;
    }
    this.sirenTime += deltaMs;
    if (this.sirenTime < lightBar.swap_interval_ms) {
      return;
    }
    // swaps twice in a long stall are no swap
    const swaps = Math.floor(this.sirenTime / lightBar.swap_interval_ms);
    this.sirenTime -= swaps * lightBar.swap_interval_ms;
    if (swaps % 2) {
      this.sirenSwapped = !this.sirenSwapped;
      this.recolor(lightBar.textures);
    }
  }

  /** The colors of these textures to replace now: PNG color -> color */
  private replacementsOf(names: string[]): Map<number, number> {
    const result = new Map<number, number>();
    const { tail_lights, light_bar }: TnfsCarColors = this.carColors ?? {};
    if (tail_lights?.textures.some(name => names.includes(name))) {
      result.set(hexColor(tail_lights.texture_color), hexColor(this._tailLightsOn ? tail_lights.on : tail_lights.off));
    }
    const lightBarRecolored = this._lightBar === 'siren' || (this._lightBar === 'black' && this.blackLightBar);
    if (light_bar?.textures.some(name => names.includes(name)) && lightBarRecolored) {
      const colors = this.sirenSwapped ? light_bar.siren_colors_swapped : light_bar.siren_colors;
      light_bar.texture_colors.forEach((c, i) =>
        result.set(hexColor(c), this._lightBar === 'siren' ? hexColor(colors[i]) : 0),
      );
    }
    return result;
  }

  /** Updates the replaced colors of the materials drawing these textures (all without names) */
  private recolor(names?: string[]) {
    for (const { names: drawn, uniforms } of this.recolored) {
      if (!names || drawn.some(name => names.includes(name))) {
        uniforms.set(this.replacementsOf(drawn));
      }
    }
  }

  /**
   * Tyre textures as the original animates the player's car (DOS gfx_car_tyre_textures 0x73c26, PSX 0x8004f370, SE
   * 0x458614), once per drawn frame. The game draws at most one frame per 30 Hz physics tick: here a frame is 1/30 s of
   * game time, whatever the render rate. Index 0..3 = tyr1..tyr4, on both axles.
   * - the speed (|speed_local_lon|, physics m/s): over 30 m/s tyr4, under 0.1 m/s tyr1, between them tyr3/tyr2 flipping
   *   every frame from 10 m/s, every second frame below;
   * - per axle the tyre skid bits override it: TYRE_SKID_LOCKED tyr1 (`frontWheelsLocked`, `rearWheelsLocked`), else
   *   TYRE_SKID_SPIN tyr4 (`frontWheelspin`, `rearWheelspin`);
   * - the front tyres also stand (tyr1) while the car moves less than 0.1 m in the frame (`groundSpeed` x 1/30 s),
   *   except on the Diablo (car model id 1; id 10 too, a car not identified yet). The original measures the position
   *   change on x and the height (a bug: driving along z it stops the front tyres), here the speed over the ground.
   * The original keeps the frame phases and the previous position in globals, for the player's car only: each car has
   * its own here, every car is animated (AI racers keep tyr4 in the original).
   */
  updateTyres(deltaMs: number): void {
    this.tyreFrameTime += deltaMs;
    let frames = Math.floor(this.tyreFrameTime / TYRE_FRAME_MS);
    if (frames < 1) {
      return;
    }
    this.tyreFrameTime -= frames * TYRE_FRAME_MS;
    if (frames > MAX_TYRE_FRAMES_PER_UPDATE) {
      // a long stall (tab in background): don't play the missed frames
      frames = MAX_TYRE_FRAMES_PER_UPDATE;
      this.tyreFrameTime = 0;
    }
    const s = Math.abs(this.speed);
    let index: number;
    if (s > TYRE_FAST_SPEED) {
      index = 3;
    } else if (s < TYRE_STILL_SPEED) {
      index = 0;
    } else {
      for (let i = 0; i < frames; i++) {
        this.tyrePhase = 1 - this.tyrePhase;
        if (this.tyrePhase) {
          this.tyrePhaseSlow = 1 - this.tyrePhaseSlow;
        }
      }
      index = (s >= TYRE_FLICKER_SPEED ? this.tyrePhase : this.tyrePhaseSlow) + 1;
    }
    const moved = (this.groundSpeed * TYRE_FRAME_MS) / 1000;
    const skidFront = (this.frontWheelsLocked ? TYRE_SKID_LOCKED : 0) | (this.frontWheelspin ? TYRE_SKID_SPIN : 0);
    const skidRear = (this.rearWheelsLocked ? TYRE_SKID_LOCKED : 0) | (this.rearWheelspin ? TYRE_SKID_SPIN : 0);
    const axle = (skid: number, i: number) => (skid & TYRE_SKID_LOCKED ? 0 : skid & TYRE_SKID_SPIN ? 3 : i);
    const rear = axle(skidRear, index);
    const front =
      skidFront & TYRE_SKID_LOCKED || (!this.frontTyresIgnoreMotion && moved < TYRE_STILL_MOVE)
        ? 0
        : axle(skidFront, index);
    this.setTyreIndices(front, rear);
  }

  /**
   * Front and rear tyre texture index, see updateTyres. Swapping one map for another keeps the shader program: no
   * `needsUpdate`, which had three work out the program parameters again at every swap (every car, several times a
   * second).
   */
  setTyreIndices(front: number, rear: number, force = false): void {
    if (!this.frontTyreMaterial || !this.rearTyreMaterial) {
      return;
    }
    if (force || front !== this.frontTyreIndex) {
      this.frontTyreIndex = front;
      this.frontTyreMaterial.map = this.tyreTextures[front];
    }
    if (force || rear !== this.rearTyreIndex) {
      this.rearTyreIndex = rear;
      this.rearTyreMaterial.map = this.tyreTextures[rear];
    }
  }

  // meshes with the steering morphs (front wheels, circ), see STEER_MORPH_WEIGHT_PER_RAD; none in models converted
  // before the morphs were exported: then the front wheels are turned
  private readonly steerMorphMeshes: Mesh[] = [];
  private steerMorphWeight = 0;
  // the wheels' depth bias gaps (see WHEEL_BIAS_MIN_SIN): the front one grows with the steering
  private readonly frontWheelGap = { value: 0 };
  private readonly rearWheelGap = { value: 0 };
  private frontWheelStraightGap = 0;
  // how far the steering morph of weight 1 moves a vertex sideways at most
  private steerMorphDx = 0;
  // the sign of x on the car's left side (the side of lt_frnt)
  private leftSideSign = 1;

  private _steeringAngle: number = 0;
  get steeringAngle(): number {
    return this._steeringAngle;
  }

  /** Steering angle of the front wheels in radians, positive to the left */
  set steeringAngle(value: number) {
    if (value === this._steeringAngle) return;
    this._steeringAngle = value;
    if (this.steerMorphMeshes.length > 0) {
      this.steerMorphWeight = value * STEER_MORPH_WEIGHT_PER_RAD;
      this.frontWheelGap.value = this.frontWheelStraightGap + Math.abs(this.steerMorphWeight) * this.steerMorphDx;
      return;
    }
    for (const wheel of this.frontWheels) {
      wheel.rotation.set(0, 0, value);
    }
  }

  /** Before each render of a morphed mesh: the steering morph of the side that faces this camera, see above */
  private applySteerMorphs(mesh: Mesh, camera: Camera) {
    const dictionary = mesh.morphTargetDictionary;
    const influences = mesh.morphTargetInfluences;
    if (!dictionary || !influences) {
      return;
    }
    const toCamera = this.mesh.worldToLocal(camera.getWorldPosition(this.cameraPosition));
    const horizontal = Math.hypot(toCamera.x, toCamera.y);
    const sideVisible = horizontal > 0 && Math.abs(toCamera.x) >= STEER_MORPH_MIN_SIDE * horizontal;
    const leftVisible = sideVisible && Math.sign(toCamera.x) === this.leftSideSign;
    const rightVisible = sideVisible && !leftVisible;
    if (dictionary['left_turn'] !== undefined) {
      influences[dictionary['left_turn']] = leftVisible ? this.steerMorphWeight : 0;
    }
    if (dictionary['right_turn'] !== undefined) {
      influences[dictionary['right_turn']] = rightVisible ? this.steerMorphWeight : 0;
    }
  }

  private readonly cameraPosition = new Vector3();
  // the outside parts' own materials, see OUTSIDE_POLYGON_OFFSET
  private readonly outsideMaterials: Material[] = [];

  constructor(
    private readonly mesh: Object3D,
    private readonly carColors: TnfsCarColors | null,
    private readonly assetsPath: string,
    /** lightBar 'black' draws indices 250..253 black, as the game does; false: as in the PNGs */
    private readonly blackLightBar: boolean,
  ) {
    const { tail_lights, light_bar }: TnfsCarColors = carColors ?? {};
    const recoloredNames = new Set([...(tail_lights?.textures || []), ...(light_bar?.textures || [])]);
    // materials of the body by texture name (the OBJ's are named as their texture, the GLB's textures are)
    // (a set: meshes can share a material, the OBJ loader's do, and its shader must be changed once)
    const recoloredMaterials = new Map<string, Set<MeshBasicMaterial>>();
    // car model id 1 in gfx_car_tyre_textures
    // the PC model LDIABL.CFM, the PSX ones ZLDIABL.VSM / .WSM
    this.frontTyresIgnoreMotion = /LDIABL\.(CFM|VSM|WSM)/i.test(assetsPath);
    this.wheels = [null!, null!, null!, null!];
    this.frontWheels = [null!, null!];
    // for the wheels' depth bias: the body's widest |x|, the innermost |x| of each wheel and how far a steering morph
    // moves its vertices sideways
    let bodyHalfWidth = 0;
    const wheelInnerX = [Infinity, Infinity, Infinity, Infinity];
    // the outside parts' materials (see OUTSIDE_POLYGON_OFFSET) by the material they copy
    const outsideCopies = new Map<Material, Material>();
    mesh.traverse(o => {
      if (!(o instanceof Mesh)) {
        return;
      }
      let wheelIndex = -1;
      if (o.name.startsWith('lbl__rt_frnt')) {
        wheelIndex = 0;
      } else if (o.name.startsWith('lbl__lt_frnt')) {
        wheelIndex = 1;
      } else if (o.name.startsWith('lbl__rt_rear')) {
        wheelIndex = 2;
      } else if (o.name.startsWith('lbl__lt_rear')) {
        wheelIndex = 3;
      }
      if (wheelIndex > -1) {
        this.wheels[wheelIndex] = o;
        if (wheelIndex < 2) {
          this.frontWheels[wheelIndex] = o;
        }
        if (!o.geometry.boundingBox) {
          o.geometry.computeBoundingBox();
        }
        const box = o.geometry.boundingBox!;
        wheelInnerX[wheelIndex] = Math.min(Math.abs(box.min.x + o.position.x), Math.abs(box.max.x + o.position.x));
        const wheelPos = Pnt3.avg(box.min, box.max);
        o.geometry!.translate(...Pnt3.spr(Pnt3.neg(wheelPos)));
        o.position.set(...Pnt3.spr(wheelPos));
        this.wheelIdlePositions[wheelIndex] = wheelPos;
      }
      if (
        o.morphTargetDictionary?.['left_turn'] !== undefined ||
        o.morphTargetDictionary?.['right_turn'] !== undefined
      ) {
        this.steerMorphMeshes.push(o);
        for (const target of o.geometry.morphAttributes['position'] ?? []) {
          for (let i = 0; i < target.count; i++) {
            this.steerMorphDx = Math.max(this.steerMorphDx, Math.abs(target.getX(i)));
          }
        }
        o.onBeforeRender = (_renderer, _scene, camera) => this.applySteerMorphs(o, camera);
      }
      if (wheelIndex < 0 && partitionOf(o) === 'inside') {
        for (const material of Array.isArray(o.material) ? o.material : [o.material]) {
          material.polygonOffset = true;
          material.polygonOffsetFactor = INSIDE_POLYGON_OFFSET;
          material.polygonOffsetUnits = INSIDE_POLYGON_OFFSET;
        }
      }
      if (wheelIndex < 0 && partitionOf(o) === 'outside') {
        // copies: a texture's material is shared by its meshes of every partition
        const copied = (Array.isArray(o.material) ? o.material : [o.material]).map(material => {
          if (!outsideCopies.has(material)) {
            const copy = material.clone();
            copy.polygonOffset = true;
            copy.polygonOffsetFactor = OUTSIDE_POLYGON_OFFSET;
            copy.polygonOffsetUnits = OUTSIDE_POLYGON_OFFSET;
            outsideCopies.set(material, copy);
          }
          return outsideCopies.get(material)!;
        });
        o.material = Array.isArray(o.material) ? copied : copied[0];
      }
      if (wheelIndex < 0 && partitionOf(o) === 'surface') {
        if (!o.geometry.boundingBox) {
          o.geometry.computeBoundingBox();
        }
        const box = o.geometry.boundingBox!;
        bodyHalfWidth = Math.max(bodyHalfWidth, Math.abs(box.min.x + o.position.x), Math.abs(box.max.x + o.position.x));
      }
      if (wheelIndex < 0) {
        for (const material of Array.isArray(o.material) ? o.material : [o.material]) {
          // any material with a texture (the GUI's OBJ ones and the GLB's are MeshBasicMaterial, as written)
          const map = (material as MeshBasicMaterial).map;
          // "<texture>__cutout" / "<texture>__opaque": a texture used with and without the colour key
          const name = map && (map.name || material.name).replace(/__(cutout|opaque)$/, '');
          if (name && recoloredNames.has(name)) {
            recoloredMaterials.set(
              name,
              (recoloredMaterials.get(name) || new Set()).add(material as MeshBasicMaterial),
            );
          }
        }
      }
    });
    this.outsideMaterials.push(...outsideCopies.values());
    // no wheels: a model without the wheel labels (COPMUST, low-poly models), only the lights work
    this.hasWheels = this.wheels.every(wheel => !!wheel);
    if (!this.hasWheels) {
      this.wheels = [];
      this.frontWheels = [];
    } else {
      this._wheelPositions = WHEEL_OF_INTERFACE.map(i => {
        const { x, y, z } = this.wheelIdlePositions[i];
        return [x, y, z];
      });
    }
    if (this.wheelIdlePositions[1]) {
      this.leftSideSign = Math.sign(this.wheelIdlePositions[1].x) || 1;
    }

    for (const [name, materials] of recoloredMaterials) {
      const uniforms = new RecolorUniforms();
      materials.forEach(material => recolorInShader(material, uniforms));
      this.recolored.push({ names: [name], uniforms });
    }
    if (!this.hasWheels) {
      this.recolor();
      return;
    }

    const loader = new AssetTextureLoader();
    // the GLB's UVs, as its own (embedded, identical) tyre images: not flipped, unlike the loader's default
    const loadTyres = (name: string) =>
      [1, 2, 3, 4].map(i => {
        const t = loader.load(`${assetsPath}/${name}${i}.png`);
        setupNfs1Texture(t);
        t.flipY = false;
        t.wrapS = ClampToEdgeWrapping;
        t.wrapT = ClampToEdgeWrapping;
        return t;
      });
    this.tyreTextures = loadTyres('tyr');
    // the outside partition: over the own body, see WHEEL_BIAS_MIN_SIN
    const gap = (wheels: number[]) => Math.max(0, ...wheels.map(i => bodyHalfWidth - wheelInnerX[i]));
    // turned by rotation (no morphs): the steering's allowance all the time
    this.frontWheelStraightGap = gap([0, 1]) + (this.steerMorphMeshes.length > 0 ? 0 : WHEEL_STEER_ROTATION_GAP);
    this.frontWheelGap.value = this.frontWheelStraightGap;
    this.rearWheelGap.value = gap([2, 3]);
    const tyreMaterial = (map: Texture, gap: { value: number }) => {
      const material = new MeshBasicMaterial({ map });
      material.transparent = true;
      material.alphaTest = 0.5;
      biasTowardCamera(material, gap);
      return material;
    };
    this.frontTyreMaterial = tyreMaterial(this.tyreTextures[0], this.frontWheelGap);
    this.rearTyreMaterial = tyreMaterial(this.tyreTextures[0], this.rearWheelGap);
    for (const [i, o] of this.wheels.entries()) {
      o.material = i < 2 ? this.frontTyreMaterial : this.rearTyreMaterial;
    }
    // the game remaps the tyre textures too (light bar colors black): the colors of any of them on both axles, the
    // others don't have them
    const tyreNames = [1, 2, 3, 4].map(i => `tyr${i}`).filter(name => recoloredNames.has(name));
    if (tyreNames.length > 0) {
      const uniforms = new RecolorUniforms();
      recolorInShader(this.frontTyreMaterial, uniforms);
      recolorInShader(this.rearTyreMaterial, uniforms);
      this.recolored.push({ names: tyreNames, uniforms });
    }
    this.recolor();
  }

  public dispose() {
    this.recolored.length = 0;
    this.outsideMaterials.forEach(material => material.dispose());
    this.outsideMaterials.length = 0;
    this.frontTyreMaterial?.dispose();
    this.frontTyreMaterial = null;
    this.rearTyreMaterial?.dispose();
    this.rearTyreMaterial = null;
  }
}
