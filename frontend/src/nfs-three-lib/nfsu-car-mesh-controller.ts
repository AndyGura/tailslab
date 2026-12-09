import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  DoubleSide,
  LinearFilter,
  Material,
  Matrix3,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  NormalBlending,
  Object3D,
  PerspectiveCamera,
  Scene,
  SRGBColorSpace,
  Texture,
  TextureLoader,
  Vector3,
  Vector4,
} from 'three';
import { SCENE_SKY_MEAN_GLSL, sceneSkyCube } from './scene-sky';

/** The car effect's parameters of a light material (TailsLab's nfsu_light_material_params, Speed1.exe 0x40fae0) */
export type NfsuLightMaterialParams = {
  diffuse_min: [number, number, number, number];
  diffuse_range: [number, number, number, number];
  specular_min: [number, number, number];
  specular_range: [number, number, number];
  envmap_min: [number, number, number];
  envmap_range: [number, number, number];
  specular_power: number;
  envmap_power: number;
};

/** How an exported object is drawn */
export type NfsuCarObject = {
  effect: string;
  alpha_test: boolean;
  blend: 'none' | 'alpha' | 'additive' | 'inverse_multiply';
  // a name of `light_materials`; CARSKIN: the paint's
  light_material: string | null;
  // the environment map terms: both, none (no material flag 0x100), only them (0x100 without 0x80)
  envmap: 'both' | 'none' | 'only';
  // the bucket the game draws it in (rendering_order 0..7, + 8 with apply_alpha_sorting: after all the others)
  render_order?: number;
};

/**
 * A part of a car slot: the meshes of its levels of detail A..D (exported mesh names, null for none; NFSU2: of its mesh
 * groups 0 and 1, 8 names)
 */
export type NfsuCarPart = {
  name: string;
  part: string;
  level: number;
  index: number;
  meshes: (string | null)[];
  // the slots it hides (NFSU: EXCLUDEDECAL; NFSU2: a wide body kit's bumpers, skirt, body...)
  hides: string[];
  // NFSU2: the parts it puts in other slots (the wide body kit's doors, the hood's hood under): slot -> part index
  sets?: { [slot: string]: number | null };
  // NFSU2: the file of a shared part's meshes relative to the game's CARS folder (SPOILER/GEOMETRY.BIN), null: the car's
  file?: string | null;
  // NFSU2 rims: their brand and size (rim and tyre, inches); a carbon fibre copy of a part
  brand?: string | null;
  size?: [number, number];
  carbon?: boolean;
};

/**
 * A slot of the car (NFSU: Speed1.exe table 0x6f0970; NFSU2: a car slot of speed2.exe's table 0x802de8): its parts, the
 * one of the stock car (null: none), NFSU2: whether the viewer offers its parts (else other slots' parts set them)
 */
export type NfsuCarSlot = { slot: string; stock: number | null; parts: NfsuCarPart[]; offered?: boolean };

/** A paint (a BASE_PAINT part): colour and gloss of the car skin, the light material of the painted meshes */
export type NfsuCarPaint = {
  name: string;
  part: string;
  category: string;
  color: [number, number, number];
  gloss: number;
  light_material: string | null;
};

/** A vinyl (a VINYL_LAYER0 part), `colors`: the colours the player picks (1..3) when `remap` */
export type NfsuCarVinyl = { name: string; part: string; group: string | null; remap: boolean; colors: number };

/** A wheel of the car type: X forward, Y left, Z up */
export type NfsuCarWheel = {
  position: [number, number, number];
  radius: number;
  width: number;
  right: number;
  outer_edge: number;
  wide_body_outer_edge: number;
};

/** A marker of a mesh (the dummies): its name, mesh (exported name), 4x4 matrix (rows: X, Y, Z axes, position) */
export type NfsuCarMarker = { name: string; mesh: string | null; matrix: number[] };

/** A layer of a light flare (Speed1.exe 0x5447c0): texture, size in pixels by the intensity, RGBA, exponent of the
 * facing, the clamp of the metres per pixel; NFSU2 (speed2.exe 0x490920): the metres it moves to the camera, the
 * sprite's width per size (NFSU 1.5), the alpha's factor (NFSU 1), the RGB of the headlight bulb */
export type NfsuCarFlareLayer = {
  texture: string;
  size: [number, number];
  color: [number, number, number, number];
  exponent: number;
  clamp: [number, number];
  offset?: number;
  span?: number;
  alpha?: number;
  bulb?: boolean;
};

/** NFSU2: a window tint (its light material the windshield's) or a headlight bulb (the headlight flares' RGB) */
export type NfsuCarWindowTint = { name: string; part: string; light_material: string | null };
export type NfsuCarBulb = { name: string; part: string; color: [number, number, number] };

/** "part.json" of the export of an NFSU2 shared part (`nfsu2_shared_part_export`): as car.json's */
export type NfsuCarPartInfo = {
  objects: { [name: string]: NfsuCarObject };
  light_materials: { [name: string]: NfsuLightMaterialParams };
  markers: NfsuCarMarker[];
};

/** "car.json" of TailsLab's NFSU car export (serializers/misc/nfsu_car.py `nfsu_car_json`) */
export type NfsuCarInfo = {
  format_version: number;
  game: 'nfsu' | 'nfsu2';
  car: string;
  // NFSU2: the TOP draws its FULLROOF meshes with a roof scoop (240SX, CIVIC, RSX, G35)
  full_roof?: boolean;
  // whether the painted meshes show the composited car skin (the paint, vinyls, door lines), not traffic cars' own
  composited_skin: boolean;
  // exported mesh name -> the index of its descriptor among the pack's chunks (an editor's handles of a mesh)
  mesh_chunks?: { [mesh: string]: number };
  // name hash -> exported texture name
  texture_names?: { [hash: string]: string };
  objects: { [name: string]: NfsuCarObject };
  light_materials: { [name: string]: NfsuLightMaterialParams };
  slots: NfsuCarSlot[];
  paints: NfsuCarPaint[];
  default_paint: string | null;
  vinyls: NfsuCarVinyl[];
  wheels: NfsuCarWheel[];
  markers: NfsuCarMarker[];
  // the brake lights' textures: off, on while braking
  light_textures: { kind: 'brakelight'; off: string; on: string }[];
  flares: { headlight?: NfsuCarFlareLayer[]; brakelight?: NfsuCarFlareLayer[] };
  // NFSU2: the colours a vinyl layer starts with (paint part hashes), the paint categories each swatch slot offers
  // (PAINT_SPOILER...), the window tints, the headlight bulbs, the flares' RGB without a bulb
  default_vinyl_colors?: (string | null)[];
  swatch_paints?: { [slot: string]: string[] };
  window_tints?: NfsuCarWindowTint[];
  default_window_tint?: string | null;
  bulbs?: NfsuCarBulb[];
  default_bulb?: string | null;
  no_bulb_color?: [number, number, number];
};

/** The slots a wide body kit hides (Speed1.exe 0x57ea80; the WIDEBODY_DECAL slots are shown instead) */
export const NFSU_WIDE_BODY_HIDDEN_SLOTS = [
  'BODY',
  'FRONT_BUMPER',
  'REAR_BUMPER',
  'SKIRT',
  'DECAL_LEFT_DOOR',
  'DECAL_RIGHT_DOOR',
  'DECAL_LEFT_QUARTER',
  'DECAL_RIGHT_QUARTER',
];

// NFSU2's slots drawn only with the doors or trunk open (speed2.exe 0x620ae0) or never: the panels, sills, trunk under,
// the side mirrors of NFSU (the mirrors are WING_MIRROR), the rear brakes and wheels (the front ones drawn at all 4)
const NFSU2_CLOSED_SLOTS = [
  'DOOR_PANEL_LEFT',
  'DOOR_PANEL_RIGHT',
  'DOOR_SILL_LEFT',
  'DOOR_SILL_RIGHT',
  'TRUNK_UNDER',
  'LEFT_SIDE_MIRROR',
  'RIGHT_SIDE_MIRROR',
  'REAR_BRAKE',
  'REAR_WHEEL',
  'SPINNER',
];
// NFSU2's slots drawn at a marker of the BASE mesh (speed2.exe 0x620ae0), by mesh group
const NFSU2_PLACED_SLOTS: { [slot: string]: string[] } = {
  SPOILER: ['SPOILER'],
  ROOF: ['ROOF_SCOOP'],
  WING_MIRROR: ['MIRROR_BODY_LEFT', 'MIRROR_BODY_RIGHT'],
};
// the exhaust and rear license plate markers (speed2.exe 0x638190; NFSU: the first two)
const NFSU_EXHAUST_MARKERS = [
  'LEFT_EXHAUST',
  'RIGHT_EXHAUST',
  'CENTRE_EXHAUST',
  'EXHAUST',
  'EXHAUST_LEFT',
  'EXHAUST_RIGHT',
];
const NFSU_REAR_PLATE_MARKERS = ['REAR_LICENSE_PLATE', 'LICENSE_PLATE_REAR'];
// NFSU2's light materials a swatch paint replaces (speed2.exe 0x620ae0): the spoiler's and roof scoop's car skin, the
// mirrors, the exhaust tips, the calipers
const NFSU2_SWATCH_MATERIALS: { material: string; slot?: string; paint: string }[] = [
  { material: 'CARSKIN', slot: 'SPOILER', paint: 'PAINT_SPOILER' },
  { material: 'CARSKIN', slot: 'ROOF', paint: 'PAINT_ROOF' },
  { material: 'MIRROR', paint: 'PAINT_MIRROR' },
  { material: 'EXHAUST_TIP', paint: 'PAINT_EXHAUST' },
  { material: 'CALIPER', paint: 'PAINT_BRAKE' },
  { material: 'CALLIPER', paint: 'PAINT_BRAKE' },
];

/** A decal slot: drawn with DUMMY_DECAL textures, invisible (DEFAULTALPHA) until a decal is chosen (0x56c3d0) */
export const isNfsuDecalSlot = (slot: string) => slot.includes('DECAL');

/** The exported mesh name of an object ("<mesh>__<texture>__<light material>[__<envmap>]") */
export const nfsuMeshName = (object: { name: string }) => object.name.split('__')[0];

// the NFSU2 cars whose centre brake light is off with an aftermarket spoiler (speed2.exe 0x60c8a0)
const NFSU2_SPOILER_CENTRE_BRAKELIGHT_OFF = ['CIVIC', 'TIBURON', 'SENTRA', '3000GT', 'GTO', 'IMPREZAWRX'];

/**
 * The intensity of a light flare (Speed1.exe 0x56d8d0): headlights 1 (no switch; the centre one 0, never drawn),
 * brake lights 0.7, 1 while braking. NFSU2 (speed2.exe 0x615630): the left and right brake lights 0.85, the centre one
 * 0, 1 while braking
 */
export const nfsuFlareIntensity = (marker: string, braking: boolean, game: 'nfsu' | 'nfsu2' = 'nfsu'): number => {
  if (marker.endsWith('_HEADLIGHT')) {
    return marker === 'CENTRE_HEADLIGHT' ? 0 : 1;
  }
  if (!marker.endsWith('_BRAKELIGHT')) {
    return 0;
  }
  if (braking) {
    return 1;
  }
  return game === 'nfsu' ? 0.7 : marker === 'CENTRE_BRAKELIGHT' ? 0 : 0.85;
};

/**
 * A flare layer seen at `cosine` (of the direction to the camera and the light's) at an intensity, `metresPerPixel` at
 * its distance (Speed1.exe 0x5447c0 / 0x5443f0): its size (m, the sprite's width: the pixels lerped by t = cosine ^
 * exponent x intensity, x the clamped metres per pixel x 1.5) and colour (RGBA 0..1, x t). NFSU2 (speed2.exe 0x490920):
 * the width 2 x, the alpha 2 x t x the layer's (`span`, `alpha`), the headlights' RGB the bulb's (`bulb`), not x t
 */
export const nfsuFlareLayer = (
  layer: NfsuCarFlareLayer,
  intensity: number,
  cosine: number,
  metresPerPixel: number,
  bulb: [number, number, number] | null = null,
): { size: number; color: [number, number, number, number] } => {
  const t = Math.min(Math.pow(Math.max(cosine, 0), layer.exponent) * intensity, 1);
  const pixels = layer.size[0] + (layer.size[1] - layer.size[0]) * t;
  const scale = Math.min(Math.max(metresPerPixel, layer.clamp[0]), layer.clamp[1]);
  const rgb = layer.bulb && bulb ? bulb.map(c => c / 255) : layer.color.slice(0, 3).map(c => (c / 255) * t);
  const alpha = Math.min((layer.alpha ?? 1) * t * (layer.color[3] / 255), 1);
  return { size: pixels * scale * (layer.span ?? 1.5), color: [rgb[0], rgb[1], rgb[2], alpha] };
};

// the width of the wheel meshes the game scales to the car type's width (Speed1.exe 0x56dc30)
const NFSU_WHEEL_MESH_WIDTH = 0.184;
// the width of the game's screen, for the pixel sizes of the flares
const NFSU_SCREEN_WIDTH = 640;

/**
 * The matrix of the wheel `wheel` of the car type for a wheel mesh (Speed1.exe 0x56dc30): scaled across by width / 0.184,
 * centred on the wheel's place, the left wheels (front left, rear left) turned around; turned by `steering` (radians,
 * to the left) about Z and rolled forward by `spin` (radians) about its axle
 */
export const nfsuWheelMatrix = (wheel: NfsuCarWheel, index: number, spin = 0, steering = 0): Matrix4 => {
  const scale = wheel.width / NFSU_WHEEL_MESH_WIDTH;
  const left = index === 0 || index === 3;
  return new Matrix4()
    .makeTranslation(wheel.position[0], wheel.position[1], wheel.position[2])
    .multiply(new Matrix4().makeRotationZ(steering + (left ? Math.PI : 0)))
    .multiply(new Matrix4().makeRotationY(left ? -spin : spin))
    .multiply(new Matrix4().makeScale(1, scale, 1))
    .multiply(new Matrix4().makeTranslation(0, -NFSU_WHEEL_MESH_WIDTH / 2, 0));
};

/**
 * NFSU2's matrix of the wheel `wheel` of the car type for a wheel mesh (speed2.exe 0x620ae0; the mesh's y = 0 face its
 * outer face, 0.184 wide): scaled across by `width` / 0.184 (an aftermarket rim: the car type's width; the stock wheel
 * 0.184), its outer face on the outer edge `edge` (the wide body one with a wide body kit; + left, - right), the left
 * wheels (front left, rear left) turned around; turned by `steering` (radians, to the left) about Z and rolled forward
 * by `spin` (radians) about its axle
 */
export const nfsu2WheelMatrix = (
  wheel: NfsuCarWheel,
  index: number,
  width: number,
  edge: number,
  spin = 0,
  steering = 0,
): Matrix4 => {
  const left = index === 0 || index === 3;
  const y = Math.sign(edge) * (Math.abs(edge) - width / 2);
  return new Matrix4()
    .makeTranslation(wheel.position[0], y, wheel.position[2])
    .multiply(new Matrix4().makeRotationZ(steering))
    .multiply(new Matrix4().makeRotationY(spin))
    .multiply(new Matrix4().makeRotationZ(left ? Math.PI : 0))
    .multiply(new Matrix4().makeTranslation(0, -width / 2, 0))
    .multiply(new Matrix4().makeScale(1, width / NFSU_WHEEL_MESH_WIDTH, 1));
};

/**
 * NFSU2's matrix of a brake mesh at the wheel `wheel` (speed2.exe 0x620ae0): at the depth `brakeDepth` (the y of the
 * wheel mesh's MARKER_BRAKE, x the wheel's scale across) inside the outer edge `edge`, mirrored on the left, turned by
 * `steering` with the front wheels, not rolling
 */
export const nfsu2BrakeMatrix = (
  wheel: NfsuCarWheel,
  index: number,
  width: number,
  edge: number,
  brakeDepth: number,
  steering = 0,
): Matrix4 => {
  const left = index === 0 || index === 3;
  const y = Math.sign(edge) * (Math.abs(edge) - (width / NFSU_WHEEL_MESH_WIDTH) * brakeDepth);
  return new Matrix4()
    .makeTranslation(wheel.position[0], y, wheel.position[2])
    .multiply(new Matrix4().makeRotationZ(steering))
    .multiply(new Matrix4().makeScale(1, left ? -1 : 1, 1));
};

/**
 * The matrix an exhaust mesh is drawn with at a marker (Speed1.exe 0x56dc30: RotY(90) x the marker's matrix, row
 * vectors)
 */
export const nfsuExhaustMatrix = (marker: number[]): Matrix4 =>
  new Matrix4().fromArray(marker).multiply(new Matrix4().makeRotationY(Math.PI / 2));

/**
 * The car skin as the game has it: one level (no mipmaps), so the 4 x 4 swatches of the spoiler, engine... paints keep
 * their colour at a distance
 */
const setupSkinTexture = (texture: Texture) => {
  texture.generateMipmaps = false;
  texture.minFilter = LinearFilter;
  texture.needsUpdate = true;
};

/** Uniforms of a light material in the car effect */
type LightUniforms = {
  nfsuDiffuseMin: { value: Vector4 };
  nfsuDiffuseRange: { value: Vector4 };
  nfsuSpecularMin: { value: Vector3 };
  nfsuSpecularRange: { value: Vector3 };
  nfsuEnvmapMin: { value: Vector3 };
  nfsuEnvmapRange: { value: Vector3 };
  nfsuSpecularPower: { value: number };
  nfsuEnvmapPower: { value: number };
};

const lightUniforms = (): LightUniforms => ({
  nfsuDiffuseMin: { value: new Vector4(0.5, 0.5, 0.5, 1) },
  nfsuDiffuseRange: { value: new Vector4() },
  nfsuSpecularMin: { value: new Vector3() },
  nfsuSpecularRange: { value: new Vector3() },
  nfsuEnvmapMin: { value: new Vector3() },
  nfsuEnvmapRange: { value: new Vector3() },
  nfsuSpecularPower: { value: 1 },
  nfsuEnvmapPower: { value: 1 },
});

const setLightUniforms = (uniforms: LightUniforms, params: NfsuLightMaterialParams | undefined) => {
  if (!params) {
    return;
  }
  uniforms.nfsuDiffuseMin.value.fromArray(params.diffuse_min);
  uniforms.nfsuDiffuseRange.value.fromArray(params.diffuse_range);
  uniforms.nfsuSpecularMin.value.fromArray(params.specular_min);
  uniforms.nfsuSpecularRange.value.fromArray(params.specular_range);
  uniforms.nfsuEnvmapMin.value.fromArray(params.envmap_min);
  uniforms.nfsuEnvmapRange.value.fromArray(params.envmap_range);
  uniforms.nfsuSpecularPower.value = params.specular_power;
  uniforms.nfsuEnvmapPower.value = params.envmap_power;
};

/** Options of NfsuCarMeshController */
export type NfsuCarOptions = {
  // vertex colours read by three.js' OBJLoader (not read by the car effect)
  srgbVertexColors?: boolean;
};

/**
 * An NFS Underground car exported by TailsLab (geometry.obj + car.json, `NfsuCarInfo`) drawn as Speed1.exe draws it:
 * - parts: one per slot (`setPart`, the stock car first: Speed1.exe 0x57d340), the meshes of the parts chosen drawn
 *   (`isShown`; a wide body kit hides the body, bumpers and skirt, a part's EXCLUDEDECAL slot is hidden, an engine part
 *   hides the hood as the shop does, the decal slots are never drawn: their textures are invisible until a decal is
 *   chosen), the wheel at the car type's 4 wheels (`nfsuWheelMatrix`), the exhaust at every exhaust marker of the meshes
 *   drawn (`nfsuExhaustMatrix`); the wheels rolling by the car's `speed`, the front ones turned by `steeringAngle`;
 * - the car effect (fx\car.efx, technique car) per object with its light material (`NfsuLightMaterialParams`; CARSKIN:
 *   the paint's, `setPaint`): per vertex the diffuse = harmonic light(N) x (DiffuseMin + N.V x DiffuseRange) / 2, its
 *   alpha the diffuse scale's / 2, the specular = harmonic light(R) x lum^SpecularPower x (SpecularMin + (N.V)^SP x
 *   SpecularRange) / 2, both saturated; per pixel d = texel x diffuse, out = 2 d + 2 d.a (specular + 2 env x 2
 *   (EnvmapMin + (N.V)^EnvmapPower x EnvmapRange)), alpha 2 d.a; the car skin (`setSkin`: the composite of the paint,
 *   vinyls and door lines, gloss in its alpha) on the painted meshes; the objects drawn in the game's buckets
 *   (`render_order`: the driver's silhouette, alpha blended, before the windows over it);
 * - the lights: the brake lights' `_ON` textures while braking (`braking`), the flares at the head and brake light
 *   markers of the light meshes of level A (`nfsuFlareLayer`, additive, facing the camera).
 * SKIPPED: the harmonic lighting coefficients and the environment cube map are run-time values (the lights near the
 * car, 0x5437f0; a render of the world at the car): here the mean of the scene's sky above and below the horizon by
 * the direction's height (grey 0.5 without a sky) and the scene's sky; the brakes, rims, exhaust tips and license
 * plates of the shared files (Cars/BRAKES, WHEELS, EXHAUST, PLATES), the paints of the rims, spoiler, brakes and exhaust,
 * window tints, neon, decals, broken lights. Depends only on three.js, so it can be reused outside the GUI
 */
export class NfsuCarMeshController {
  /** The slots the viewer offers parts of (not the decals) */
  readonly slots: NfsuCarSlot[];
  braking = false;

  private readonly choice = new Map<string, number | null>();
  private readonly entries: { mesh: Mesh; name: string }[] = [];
  // the parts drawing a mesh, the mesh group of it (NFSU2: 0, 1; NFSU: 0)
  private readonly partsOfMesh = new Map<string, { slot: string; part: number; group: number }[]>();
  private readonly nfsu2: boolean;
  // the light materials of the car and of its shared parts loaded (`addSharedPart`), the markers alike
  private readonly lightMaterials: { [name: string]: NfsuLightMaterialParams };
  private readonly markers: NfsuCarMarker[];
  // NFSU2: the paints of the swatch slots (PAINT_SPOILER...: their parts' light materials), their uniforms by slot and
  // the light material they replace; the window tint, the headlight bulb's colour
  private readonly swatchPaints = new Map<string, NfsuCarPaint | null>();
  private readonly swatchUniforms = new Map<string, { slot: string; own: string; uniforms: LightUniforms }>();
  private readonly windshieldUniforms = lightUniforms();
  private _windowTint: NfsuCarWindowTint | null = null;
  private _bulb: NfsuCarBulb | null = null;
  private _hoodOpen = false;
  private hiddenMeshes: ReadonlySet<Object3D> = new Set();
  private readonly copies = new Map<Mesh, Mesh[]>();
  private readonly materials: Material[] = [];
  private readonly textures: Texture[] = [];
  private readonly textureLoader = new TextureLoader();
  private readonly sky = {
    nfsuCube: { value: null as Texture | null },
    nfsuCubeMatrix: { value: new Matrix3() },
    nfsuHasSky: { value: 0 },
  };
  private readonly paintUniforms = lightUniforms();
  private readonly skinMaterials: MeshBasicMaterial[] = [];
  private readonly brakeMaterials: { material: MeshBasicMaterial; off: Texture | null; on: string }[] = [];
  private readonly flares: Mesh[] = [];
  private flareGeometry: BufferGeometry | null = null;
  private skin: Texture | null = null;
  private _paint: NfsuCarPaint | null = null;
  // the wheels: speed (m/s) and steering angle (radians, the front wheels), the angle they have rolled by
  private _speed = 0;
  private _steeringAngle = 0;
  private spin = 0;
  private lastTick = performance.now();

  constructor(
    private readonly root: Object3D,
    readonly info: NfsuCarInfo,
    private readonly baseUrl: string = '',
    options: NfsuCarOptions = {},
  ) {
    this.nfsu2 = info.game === 'nfsu2';
    this.lightMaterials = { ...info.light_materials };
    this.markers = [...info.markers];
    this.slots = info.slots.filter(x => !isNfsuDecalSlot(x.slot) && x.offered !== false);
    info.slots.forEach(slot => {
      this.choice.set(slot.slot, slot.stock);
      slot.parts.forEach((part, index) =>
        part.meshes.forEach((name, i) => {
          if (name) {
            const entry = { slot: slot.slot, part: index, group: i >> 2 };
            this.partsOfMesh.set(name, [...(this.partsOfMesh.get(name) ?? []), entry]);
          }
        }),
      );
    });
    // the stock parts' others: the stock (no) wide body kit's doors, the hood's hood under
    info.slots.forEach(slot => this.applySets(slot.slot));
    this._windowTint = info.window_tints?.find(x => x.part === info.default_window_tint) ?? null;
    this._bulb = info.bulbs?.find(x => x.part === info.default_bulb) ?? null;
    root.traverse(o => {
      if (o instanceof Mesh && !(o.material instanceof Array) && info.objects[o.name]) {
        this.entries.push({ mesh: o, name: nfsuMeshName(o) });
        this.shade(o, info.objects[o.name]);
      }
    });
    this.setupFlares();
    this.setPaint(info.paints.find(x => x.part === info.default_paint) ?? null);
    this.update();
  }

  /** The part chosen in a slot (an index of its `parts`), null for none */
  part(slot: string): number | null {
    return this.choice.get(slot) ?? null;
  }

  /** The part chosen in a slot, null for none */
  chosenPart(slot: string): NfsuCarPart | null {
    const index = this.part(slot);
    return index === null ? null : (this.info.slots.find(x => x.slot === slot)?.parts[index] ?? null);
  }

  /** A part chosen in a slot (an index of its `parts`, null for none), and the parts it sets in other slots (NFSU2) */
  setPart(slot: string, part: number | null) {
    this.choice.set(slot, part);
    this.applySets(slot);
    this.update();
  }

  /** The parts of the shared part files the parts chosen draw (NFSU2), to load with `addSharedPart` */
  get sharedParts(): NfsuCarPart[] {
    return this.info.slots
      .map(x => this.chosenPart(x.slot))
      .filter((x): x is NfsuCarPart => !!x?.file && x.meshes.some(name => !!name));
  }

  /**
   * The meshes of a shared part (the export of `nfsu2_shared_part_export`, `part`: its part.json) added under the root:
   * drawn as the car's (`isShown`, placed by their slot), shaded with their light materials
   */
  addSharedPart(meshes: Object3D[], part: NfsuCarPartInfo) {
    Object.assign(this.lightMaterials, part.light_materials);
    const known = new Set(this.markers.map(x => `${x.mesh}/${x.name}`));
    this.markers.push(...part.markers.filter(x => !known.has(`${x.mesh}/${x.name}`)));
    for (const object of meshes) {
      object.traverse(o => {
        if (o instanceof Mesh && !(o.material instanceof Array) && part.objects[o.name] && !o.userData['nfsuShaded']) {
          o.userData['nfsuShaded'] = true;
          this.entries.push({ mesh: o, name: nfsuMeshName(o) });
          this.shade(o, part.objects[o.name]);
        }
      });
      if (object.parent !== this.root) {
        this.root.add(object);
      }
    }
    this.update();
  }

  /** The door lines the car skin takes with the parts chosen (Speed1.exe 0x5a96b0): "wide_body", "kit" or "".
   * NFSU2 (speed2.exe 0x612b70): a wide body kit of level > 0, else a front or rear bumper or skirt of level > 0 */
  get doorLine(): string {
    const level = (slot: string) => this.chosenPart(slot)?.level ?? null;
    if (this.nfsu2 ? (level('WIDE_BODY') ?? 0) > 0 : this.part('WIDE_BODY') !== null) {
      return 'wide_body';
    }
    const slots = this.nfsu2 ? ['FRONT_BUMPER', 'REAR_BUMPER', 'SKIRT'] : ['FRONT_BUMPER', 'REAR_BUMPER', 'BODY'];
    return slots.some(slot => (level(slot) ?? 0) !== 0) ? 'kit' : '';
  }

  /** NFSU2: whether the car has an engine or hood under drawn with the hood open (not the traffic cars) */
  get hasEngine(): boolean {
    return this.info.slots.some(x => x.slot === 'ENGINE' || x.slot === 'HOOD_UNDER');
  }

  /** NFSU2: the hood taken off (the engine shop's view): the hood under and the engine drawn instead */
  get hoodOpen(): boolean {
    return this._hoodOpen;
  }

  set hoodOpen(value: boolean) {
    this._hoodOpen = value;
    this.update();
  }

  get windowTint(): NfsuCarWindowTint | null {
    return this._windowTint;
  }

  /** NFSU2: the window tint, the light material of the windshields (WINDSHIELD) */
  setWindowTint(tint: NfsuCarWindowTint | null) {
    this._windowTint = tint;
    this.refreshPaintUniforms();
  }

  get bulb(): NfsuCarBulb | null {
    return this._bulb;
  }

  /** NFSU2: the headlight bulb, the headlight flares' colour */
  setBulb(bulb: NfsuCarBulb | null) {
    this._bulb = bulb;
  }

  /** NFSU2: the paint of a swatch slot (PAINT_SPOILER...; null: none, the body's on the skin), its light material */
  setSwatchPaint(slot: string, paint: NfsuCarPaint | null) {
    this.swatchPaints.set(slot, paint);
    this.refreshPaintUniforms();
  }

  swatchPaint(slot: string): NfsuCarPaint | null {
    return this.swatchPaints.get(slot) ?? null;
  }

  private applySets(slot: string) {
    const sets = this.chosenPart(slot)?.sets ?? {};
    for (const [other, index] of Object.entries(sets)) {
      this.choice.set(other, index);
    }
  }

  get paint(): NfsuCarPaint | null {
    return this._paint;
  }

  /** The paint of the car: the light material of the painted meshes (CARSKIN); its colour is the skin's */
  setPaint(paint: NfsuCarPaint | null) {
    this._paint = paint;
    setLightUniforms(this.paintUniforms, this.lightMaterials[paint?.light_material ?? 'DEFAULT']);
    this.refreshPaintUniforms();
  }

  // the light materials the paints chosen put on objects (NFSU2, speed2.exe 0x620ae0): the swatch slots' paints, else
  // the body's (the spoiler and roof scoop's car skin) or the object's own; the window tint's on the windshields
  private refreshPaintUniforms() {
    for (const { slot, own, uniforms } of this.swatchUniforms.values()) {
      const paint = this.swatchPaints.get(slot);
      const material = paint?.light_material ?? (own === 'CARSKIN' ? (this._paint?.light_material ?? 'DEFAULT') : own);
      setLightUniforms(uniforms, this.lightMaterials[material]);
    }
    setLightUniforms(this.windshieldUniforms, this.lightMaterials[this._windowTint?.light_material ?? 'WINDSHIELD']);
  }

  /** The car skin drawn on the painted meshes (`<CAR>_SKIN1`), the one of the export without one */
  setSkin(url: string | null) {
    const texture = url ? this.textureLoader.load(url) : null;
    if (texture) {
      texture.colorSpace = SRGBColorSpace;
      setupSkinTexture(texture);
      this.textures.push(texture);
    }
    this.skinMaterials.forEach(material => {
      const own = material.userData['nfsuSkin'] as Texture | null;
      material.map = texture ?? own;
    });
    if (this.skin) {
      this.skin.dispose();
      this.textures.splice(this.textures.indexOf(this.skin), 1);
    }
    this.skin = texture;
  }

  setBraking(braking: boolean) {
    this.braking = braking;
    this.brakeMaterials.forEach(entry => {
      if (braking && !entry.material.userData['nfsuOn']) {
        const on = this.textureLoader.load(`${this.baseUrl}textures/${entry.on}.png`);
        on.colorSpace = SRGBColorSpace;
        this.textures.push(on);
        entry.material.userData['nfsuOn'] = on;
      }
      entry.material.map = braking ? entry.material.userData['nfsuOn'] : entry.off;
    });
  }

  /** Whether the car has its 4 wheels (the car type's) and a wheel mesh to draw at them */
  get hasWheels(): boolean {
    return this.info.wheels.length === 4 && this.entries.some(x => this.slotOfMesh(x.name) === this.wheelSlot);
  }

  // the slot of the wheels (NFSU2: the front wheels' part, drawn at all four as the game does with the rear's the same)
  private get wheelSlot(): string {
    return this.nfsu2 ? 'FRONT_WHEEL' : 'WHEEL';
  }

  get speed(): number {
    return this._speed;
  }

  /** The car's speed (m/s, negative in reverse): the wheels roll by speed / radius per second */
  set speed(value: number) {
    this._speed = value;
    this.lastTick = performance.now();
  }

  get steeringAngle(): number {
    return this._steeringAngle;
  }

  /** The front wheels' angle (radians, to the left) */
  set steeringAngle(value: number) {
    this._steeringAngle = value;
    this.placeWheels();
  }

  /** Whether the car draws a mesh with the parts chosen (its `visible` is that and not hidden by the app) */
  isShown(mesh: Object3D): boolean {
    return this.isMeshShown(nfsuMeshName(mesh));
  }

  /**
   * Meshes the app hides (a viewer's outliner): never drawn, the others as the car's parts draw them (`isShown`)
   */
  setHiddenMeshes(hidden: ReadonlySet<Object3D>) {
    this.hiddenMeshes = new Set(hidden);
    this.update();
  }

  /** A marker (the dummy `index` of `info.markers`) moved to `position` (export space): its flares and exhaust follow */
  moveDummy(index: number, position: [number, number, number]) {
    const marker = this.info.markers[index];
    if (marker) {
      marker.matrix[12] = position[0];
      marker.matrix[13] = position[1];
      marker.matrix[14] = position[2];
      this.update();
    }
  }

  private isSlotShown(slot: string): boolean {
    if (isNfsuDecalSlot(slot)) {
      return false;
    }
    if (this.nfsu2) {
      // speed2.exe 0x620ae0 with the doors, hood and trunk closed: the panels, sills and trunk under not drawn, the hood
      // under and engine only with the hood open (taken off here); the rear brakes and wheels drawn by the front ones
      if (NFSU2_CLOSED_SLOTS.includes(slot)) {
        return false;
      }
      if (slot === 'HOOD_UNDER' || slot === 'ENGINE') {
        return this._hoodOpen;
      }
      if (slot === 'HOOD' && this._hoodOpen) {
        return false;
      }
    } else {
      if (this.part('WIDE_BODY') !== null && NFSU_WIDE_BODY_HIDDEN_SLOTS.includes(slot)) {
        return false;
      }
      if (slot === 'HOOD' && this.part('ENGINE') !== null) {
        return false;
      }
    }
    return !this.info.slots.some(x => {
      const index = this.part(x.slot);
      return index !== null && x.parts[index]?.hides.includes(slot);
    });
  }

  // NFSU2: whether a slot draws its mesh group 0 or 1 (the TOP: FULLROOF with a roof scoop on the 4 cars of `full_roof`)
  private isGroupShown(slot: string, group: number): boolean {
    if (!this.nfsu2) {
      return true;
    }
    if (slot === 'TOP') {
      const fullRoof = !!this.info.full_roof && (this.chosenPart('ROOF')?.level ?? 0) > 0;
      return group === (fullRoof ? 1 : 0);
    }
    // the brakes: group 1 (a stock part's rear brakes) never drawn, the front model at all 4 wheels
    return slot !== 'FRONT_BRAKE' || group === 0;
  }

  private isMeshShown(name: string): boolean {
    const parts = this.partsOfMesh.get(name);
    return (
      !parts ||
      parts.some(x => this.part(x.slot) === x.part && this.isSlotShown(x.slot) && this.isGroupShown(x.slot, x.group))
    );
  }

  private groupOfMesh(name: string): number {
    return this.partsOfMesh.get(name)?.[0]?.group ?? 0;
  }

  private slotOfMesh(name: string): string | null {
    return this.partsOfMesh.get(name)?.[0]?.slot ?? null;
  }

  private update() {
    // the markers of the meshes drawn (NFSU2: of every slot's), of a level of detail (none: A)
    const markersOf = (names: string[], lod: string) => {
      const of = (l: string) =>
        this.markers.filter(m => names.includes(m.name) && m.mesh?.endsWith(`_${l}`) && this.isMeshShown(m.mesh));
      return of(lod).length ? of(lod) : of('A');
    };
    for (const { mesh, name } of this.entries) {
      const shown = this.isMeshShown(name) && !this.hiddenMeshes.has(mesh);
      mesh.visible = shown;
      const slot = this.slotOfMesh(name);
      const lod = name.substring(name.length - 1);
      if (slot === this.wheelSlot && this.info.wheels.length === 4) {
        this.placeWheel(mesh);
      } else if (slot === 'FRONT_BRAKE' && this.info.wheels.length === 4) {
        this.placeBrake(mesh);
      } else if (slot === 'EXHAUST' || (this.nfsu2 && slot === 'LICENSE_PLATE')) {
        // speed2.exe 0x620ae0: the license plate at the rear plate markers as the exhaust at the exhaust markers
        const markers = markersOf(slot === 'EXHAUST' ? NFSU_EXHAUST_MARKERS : NFSU_REAR_PLATE_MARKERS, lod);
        this.place(
          mesh,
          markers.map(m => nfsuExhaustMatrix(m.matrix)),
        );
        mesh.visible = shown && markers.length > 0;
      } else if (this.nfsu2 && slot && NFSU2_PLACED_SLOTS[slot]) {
        this.place(mesh, [this.nfsu2PartMatrix(slot, this.groupOfMesh(name))]);
      }
    }
  }

  // the matrix NFSU2 draws a spoiler, roof scoop or aftermarket mirror with (speed2.exe 0x620ae0): at the BASE mesh's
  // marker (the right mirror's with its Y axis' y negated: its meshes are modelled on -y), else as stored
  private nfsu2PartMatrix(slot: string, group: number): Matrix4 {
    if (slot === 'WING_MIRROR' && (this.chosenPart(slot)?.level ?? 0) === 0) {
      return new Matrix4();
    }
    const names = NFSU2_PLACED_SLOTS[slot];
    const name = names[Math.min(group, names.length - 1)];
    const base = this.chosenPart('BASE')?.meshes[0];
    const marker =
      this.markers.find(m => m.name === name && m.mesh === base) ?? this.markers.find(m => m.name === name);
    if (!marker) {
      return new Matrix4();
    }
    const matrix = [...marker.matrix];
    if (name === 'MIRROR_BODY_RIGHT') {
      matrix[5] = -matrix[5];
    }
    return new Matrix4().fromArray(matrix);
  }

  // NFSU2: the rims' width and the outer edge of wheel `i` (speed2.exe 0x61fe10): an aftermarket rim the car type's
  // width, the stock wheel 0.184; the wide body edge with a wide body kit
  private nfsu2WheelPlace(i: number): { width: number; edge: number } {
    const wheel = this.info.wheels[i];
    const rim = this.chosenPart(this.wheelSlot);
    const width = (rim?.level ?? 0) > 0 ? wheel.width : NFSU_WHEEL_MESH_WIDTH;
    const wide = (this.chosenPart('WIDE_BODY')?.level ?? 0) > 0;
    return { width, edge: wide ? wheel.wide_body_outer_edge : wheel.outer_edge };
  }

  private placeWheel(mesh: Mesh) {
    this.place(
      mesh,
      this.info.wheels.map((wheel, i) => {
        const steering = i < 2 ? this._steeringAngle : 0;
        if (!this.nfsu2) {
          return nfsuWheelMatrix(wheel, i, this.spin, steering);
        }
        const { width, edge } = this.nfsu2WheelPlace(i);
        return nfsu2WheelMatrix(wheel, i, width, edge, this.spin, steering);
      }),
    );
  }

  // NFSU2's brakes at the 4 wheels, as deep inside them as the wheel mesh's MARKER_BRAKE (speed2.exe 0x620ae0)
  private placeBrake(mesh: Mesh) {
    const rim = this.chosenPart(this.wheelSlot)?.meshes[0];
    const marker = this.markers.find(m => m.name === 'MARKER_BRAKE' && m.mesh === rim);
    const depth = marker ? marker.matrix[13] : NFSU_WHEEL_MESH_WIDTH / 2;
    this.place(
      mesh,
      this.info.wheels.map((wheel, i) => {
        const { width, edge } = this.nfsu2WheelPlace(i);
        return nfsu2BrakeMatrix(wheel, i, width, edge, depth, i < 2 ? this._steeringAngle : 0);
      }),
    );
  }

  private placeWheels() {
    if (this.info.wheels.length !== 4) {
      return;
    }
    for (const { mesh, name } of this.entries) {
      const slot = this.slotOfMesh(name);
      if (slot === this.wheelSlot) {
        this.placeWheel(mesh);
      } else if (slot === 'FRONT_BRAKE') {
        this.placeBrake(mesh);
      }
    }
  }

  // the wheels rolled on by the time since the last frame (called before drawing a wheel mesh)
  private tickWheels() {
    const now = performance.now();
    const seconds = Math.min((now - this.lastTick) / 1000, 0.1);
    this.lastTick = now;
    const radius = this.info.wheels[0]?.radius || 0.3;
    if (this._speed !== 0 && seconds > 0) {
      this.spin = (this.spin + (this._speed * seconds) / radius) % (2 * Math.PI);
      this.placeWheels();
    }
  }

  /** Draws a mesh at each of the matrices: itself at the first, copies (its children) at the others */
  private place(mesh: Mesh, matrices: Matrix4[]) {
    let copies = this.copies.get(mesh);
    if (!copies) {
      copies = [];
      this.copies.set(mesh, copies);
    }
    const first = matrices[0] ?? new Matrix4();
    mesh.matrixAutoUpdate = false;
    mesh.matrix.copy(first);
    mesh.matrixWorldNeedsUpdate = true;
    const inverse = first.clone().invert();
    while (copies.length < matrices.length - 1) {
      const copy = new Mesh(mesh.geometry, mesh.material);
      copy.name = `${mesh.name}_copy`;
      copy.matrixAutoUpdate = false;
      copy.renderOrder = mesh.renderOrder;
      copy.onBeforeRender = mesh.onBeforeRender;
      mesh.add(copy);
      copies.push(copy);
    }
    copies.forEach((copy, i) => {
      copy.visible = i < matrices.length - 1;
      if (copy.visible) {
        copy.matrix.multiplyMatrices(inverse, matrices[i + 1]);
        copy.matrixWorldNeedsUpdate = true;
      }
    });
  }

  private shade(mesh: Mesh, object: NfsuCarObject) {
    const material = (mesh.material as MeshBasicMaterial).clone();
    mesh.material = material;
    this.materials.push(material);
    material.side = DoubleSide;
    material.transparent = object.blend !== 'none';
    material.blending = object.blend === 'additive' ? AdditiveBlending : NormalBlending;
    material.depthWrite = object.blend === 'none';
    material.alphaTest = 0;
    material.toneMapped = false;
    material.vertexColors = false;
    // the game's buckets: the driver's silhouette before the windows over it
    mesh.renderOrder = object.render_order ?? 0;
    const uniforms = this.objectUniforms(nfsuMeshName(mesh), object);
    if (material.name === `${this.info.car}_SKIN1`) {
      if (material.map) {
        setupSkinTexture(material.map);
      }
      material.userData['nfsuSkin'] = material.map;
      this.skinMaterials.push(material);
    }
    const brake = this.info.light_textures.find(x => material.name === x.off);
    if (brake) {
      this.brakeMaterials.push({ material, off: material.map, on: brake.on });
    }
    const envmap = object.envmap;
    // NFSU2's car effect doubles the specular term (IDI_CAR_FX)
    const specular = this.nfsu2 ? '2.0' : '1.0';
    material.onBeforeCompile = shader => {
      Object.assign(shader.uniforms, uniforms, this.sky);
      shader.uniforms['nfsuMapSrgb'] = {
        get value() {
          return material.map?.colorSpace === SRGBColorSpace ? 1 : 0;
        },
      };
      shader.vertexShader = shader.vertexShader
        .replace(
          '#include <fog_pars_vertex>',
          `#include <fog_pars_vertex>
          uniform samplerCube nfsuCube;
          uniform mat3 nfsuCubeMatrix;
          uniform float nfsuHasSky;
          uniform vec4 nfsuDiffuseMin;
          uniform vec4 nfsuDiffuseRange;
          uniform vec3 nfsuSpecularMin;
          uniform vec3 nfsuSpecularRange;
          uniform float nfsuSpecularPower;
          uniform float nfsuEnvmapPower;
          varying vec4 vNfsuDiffuse;
          varying vec4 vNfsuSpecular;
          varying vec3 vNfsuReflect;
          ${SCENE_SKY_MEAN_GLSL}`,
        )
        .replace(
          '#include <fog_vertex>',
          `#include <fog_vertex>
          {
            vec3 world = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;
            vec3 n = normalize( transpose( inverse( mat3( modelMatrix ) ) ) * objectNormal );
            vec3 v = normalize( cameraPosition - world );
            float vdotn = max( 0.01, dot( v, n ) );
            float specvdotn = pow( vdotn, nfsuSpecularPower );
            float envvdotn = pow( vdotn, nfsuEnvmapPower );
            vec4 diffuseScale = nfsuDiffuseMin + vdotn * nfsuDiffuseRange;
            vec3 specularScale = nfsuSpecularMin + specvdotn * nfsuSpecularRange;
            vec3 below = vec3( 0.5 );
            vec3 above = vec3( 0.5 );
            if ( nfsuHasSky > 0.5 ) {
              below = sceneSkyMean( nfsuCube, nfsuCubeMatrix, -1.0 );
              above = sceneSkyMean( nfsuCube, nfsuCubeMatrix, 1.0 );
            }
            vec3 r = 2.0 * vdotn * n - v;
            vec3 light = mix( below, above, n.z * 0.5 + 0.5 );
            vec3 specular = mix( below, above, r.z * 0.5 + 0.5 );
            float lum = pow( clamp( dot( specular, vec3( 0.29, 0.54, 0.17 ) ), 0.0, 1.0 ), nfsuSpecularPower );
            vNfsuDiffuse = clamp( vec4( light * diffuseScale.rgb, diffuseScale.a ) * 0.5, 0.0, 1.0 );
            vNfsuSpecular = clamp( vec4( specular * lum * specularScale * 0.5, envvdotn ), 0.0, 1.0 );
            vNfsuReflect = r;
          }`,
        );
      shader.fragmentShader = shader.fragmentShader
        .replace(
          '#include <fog_pars_fragment>',
          `#include <fog_pars_fragment>
          uniform samplerCube nfsuCube;
          uniform mat3 nfsuCubeMatrix;
          uniform float nfsuHasSky;
          uniform float nfsuMapSrgb;
          uniform vec3 nfsuEnvmapMin;
          uniform vec3 nfsuEnvmapRange;
          varying vec4 vNfsuDiffuse;
          varying vec4 vNfsuSpecular;
          varying vec3 vNfsuReflect;`,
        )
        .replace(
          '#include <opaque_fragment>',
          `#include <opaque_fragment>
          {
            #ifdef USE_MAP
            vec4 texel = texture2D( map, vMapUv );
            if ( nfsuMapSrgb > 0.5 ) {
              texel = vec4( sRGBTransferOETF( texel ).rgb, texel.a );
            }
            #else
            vec4 texel = vec4( 1.0 );
            #endif
            vec4 d = texel * vNfsuDiffuse;
            vec3 specular = vNfsuSpecular.rgb;
            vec3 env = nfsuHasSky > 0.5
              ? sRGBTransferOETF( vec4( textureCube( nfsuCube, nfsuCubeMatrix * normalize( vNfsuReflect ) ).rgb, 1.0 ) ).rgb
              : vec3( 0.0 );
            env *= 2.0 * ( nfsuEnvmapMin + vNfsuSpecular.w * nfsuEnvmapRange );
            ${envmap === 'none' ? 'env = vec3( 0.0 );' : envmap === 'only' ? 'd = vec4( 0.0 ); specular = vec3( 0.0 );' : ''}
            vec3 rgb = 2.0 * d.rgb + 2.0 * d.a * ( ${specular} * specular + 2.0 * env );
            float a = clamp( 2.0 * d.a, 0.0, 1.0 );
            if ( ${object.alpha_test ? '1' : '0'} == 1 && floor( texel.a * 255.0 + 0.5 ) <= 170.0 ) {
              discard;
            }
            gl_FragColor = vec4( sRGBTransferEOTF( vec4( clamp( rgb, 0.0, 1.0 ), 1.0 ) ).rgb, ${
              object.blend === 'none' ? '1.0' : 'a'
            } );
          }`,
        );
    };
    material.customProgramCacheKey = () =>
      `nfsu-car-${envmap}-${object.alpha_test ? 'test' : 'none'}-${object.blend === 'none' ? 'opaque' : 'blend'}-${specular}`;
    material.needsUpdate = true;
    const previous = mesh.onBeforeRender;
    const wheel = [this.wheelSlot, 'FRONT_BRAKE'].includes(this.slotOfMesh(nfsuMeshName(mesh)) ?? '');
    mesh.onBeforeRender = (renderer, scene, camera, ...rest) => {
      previous.call(mesh, renderer, scene, camera, ...rest);
      this.updateScene(scene);
      if (wheel) {
        this.tickWheels();
      }
    };
  }

  // the light uniforms of an object: CARSKIN the paint's (NFSU2: the spoiler's and roof scoop's that of their swatch
  // paint, else the body's), NFSU2's mirror, exhaust tip and calipers their swatch paint's, else their own; the
  // windshields the window tint's (speed2.exe 0x620ae0)
  private objectUniforms(name: string, object: NfsuCarObject): LightUniforms {
    const own = object.light_material ?? 'DEFAULT';
    if (this.nfsu2) {
      const slot = this.slotOfMesh(name) ?? '';
      const swatch = NFSU2_SWATCH_MATERIALS.find(x => x.material === own && (!x.slot || x.slot === slot));
      if (swatch) {
        const key = `${swatch.paint}/${own}`;
        let entry = this.swatchUniforms.get(key);
        if (!entry) {
          entry = { slot: swatch.paint, own, uniforms: lightUniforms() };
          this.swatchUniforms.set(key, entry);
          this.refreshPaintUniforms();
        }
        return entry.uniforms;
      }
      if (own === 'WINDSHIELD') {
        return this.windshieldUniforms;
      }
    }
    if (own === 'CARSKIN') {
      return this.paintUniforms;
    }
    const uniforms = lightUniforms();
    setLightUniforms(uniforms, this.lightMaterials[own]);
    return uniforms;
  }

  private updateScene(scene: Scene) {
    const cube = sceneSkyCube(scene, this.sky.nfsuCubeMatrix.value);
    this.sky.nfsuCube.value = cube;
    this.sky.nfsuHasSky.value = cube ? 1 : 0;
  }

  private texture(name: string): Texture {
    const texture = this.textureLoader.load(`${this.baseUrl}textures/${name}.png`);
    texture.colorSpace = SRGBColorSpace;
    this.textures.push(texture);
    return texture;
  }

  /** The flares of the head and brake light markers of the light meshes of level A */
  private setupFlares() {
    const geometry = new BufferGeometry();
    geometry.setAttribute(
      'position',
      new BufferAttribute(new Float32Array([-0.5, -0.5, 0, 0.5, -0.5, 0, 0.5, 0.5, 0, -0.5, 0.5, 0]), 3),
    );
    geometry.setAttribute('uv', new BufferAttribute(new Float32Array([0, 0, 1, 0, 1, 1, 0, 1]), 2));
    geometry.setIndex([0, 1, 2, 0, 2, 3]);
    this.flareGeometry = geometry;
    const textures = new Map<string, Texture>();
    const camera = new Vector3();
    const toCamera = new Vector3();
    const direction = new Vector3();
    const position = new Vector3();
    const right = new Vector3();
    const up = new Vector3();
    this.info.markers.forEach((marker, index) => {
      const kind = marker.name.endsWith('_HEADLIGHT')
        ? 'headlight'
        : marker.name.endsWith('_BRAKELIGHT')
          ? 'brakelight'
          : null;
      const slot = marker.mesh ? this.slotOfMesh(marker.mesh) : null;
      // NFSU2 (speed2.exe 0x6204d0): the light markers of every slot's meshes of level A
      const slotted = this.nfsu2 || slot === 'HEADLIGHT' || slot === 'BRAKELIGHT' || slot === 'BODY';
      if (!kind || !marker.mesh?.endsWith('_A') || !slotted) {
        return;
      }
      (this.info.flares[kind] ?? []).forEach((layer, k) => {
        if (!textures.has(layer.texture)) {
          textures.set(layer.texture, this.texture(layer.texture));
        }
        const material = new MeshBasicMaterial({
          map: textures.get(layer.texture),
          transparent: true,
          blending: AdditiveBlending,
          depthWrite: false,
          side: DoubleSide,
          toneMapped: false,
        });
        this.materials.push(material);
        const mesh = new Mesh(geometry, material);
        mesh.name = `flare_${marker.name}_${index}_${k}`;
        mesh.matrixAutoUpdate = false;
        mesh.frustumCulled = false;
        // after every bucket of the car
        mesh.renderOrder = 16;
        mesh.onBeforeRender = (renderer, scene, view) => {
          const intensity = this.isMeshShown(marker.mesh!) ? this.flareIntensity(marker.name) : 0;
          this.root.updateWorldMatrix(true, false);
          position.set(marker.matrix[12], marker.matrix[13], marker.matrix[14]).applyMatrix4(this.root.matrixWorld);
          camera.setFromMatrixPosition(view.matrixWorld);
          toCamera.subVectors(camera, position).normalize();
          direction
            .set(marker.matrix[8], marker.matrix[9], marker.matrix[10])
            .transformDirection(this.root.matrixWorld);
          const depth = -position.clone().applyMatrix4(view.matrixWorldInverse).z;
          const tanHalf = view instanceof PerspectiveCamera ? Math.tan((view.fov * Math.PI) / 360) * view.aspect : 1;
          const { size, color } = nfsuFlareLayer(
            layer,
            intensity,
            toCamera.dot(direction),
            (depth * 2 * tanHalf) / NFSU_SCREEN_WIDTH,
            this._bulb?.color ?? this.info.no_bulb_color ?? null,
          );
          // NFSU2: moved to the camera (speed2.exe 0x490920)
          position.addScaledVector(toCamera, layer.offset ?? 0);
          material.opacity = size > 0 ? color[3] : 0;
          material.color.setRGB(color[0], color[1], color[2]);
          right.setFromMatrixColumn(view.matrixWorld, 0).normalize().multiplyScalar(size);
          up.setFromMatrixColumn(view.matrixWorld, 1).normalize().multiplyScalar(size);
          mesh.matrixWorld.makeBasis(right, up, toCamera).setPosition(position);
        };
        this.root.add(mesh);
        this.flares.push(mesh);
      });
    });
  }

  // a flare's intensity (`nfsuFlareIntensity`); NFSU2: no centre brake light with an aftermarket spoiler on some cars
  private flareIntensity(marker: string): number {
    if (
      this.nfsu2 &&
      marker === 'CENTRE_BRAKELIGHT' &&
      NFSU2_SPOILER_CENTRE_BRAKELIGHT_OFF.includes(this.info.car) &&
      (this.chosenPart('SPOILER')?.level ?? 0) > 0
    ) {
      return 0;
    }
    return nfsuFlareIntensity(marker, this.braking, this.info.game);
  }

  dispose() {
    this.flares.forEach(x => x.removeFromParent());
    this.copies.forEach(copies => copies.forEach(x => x.removeFromParent()));
    this.flareGeometry?.dispose();
    this.materials.forEach(x => x.dispose());
    this.textures.forEach(x => x.dispose());
  }
}
