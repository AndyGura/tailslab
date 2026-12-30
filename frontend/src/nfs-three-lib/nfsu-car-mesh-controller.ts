import {
  AdditiveBlending,
  Box3,
  BufferAttribute,
  BufferGeometry,
  Camera,
  DoubleSide,
  Group,
  LinearFilter,
  Material,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  NormalBlending,
  Object3D,
  Quaternion,
  Scene,
  SRGBColorSpace,
  Texture,
  Vector2,
  Vector3,
  Vector4,
} from 'three';
import { AssetTextureLoader } from './asset-texture-loader';
import { NfsuCarEmitter, NfsuCarParticles, NfsuEmitterPlace, NfsuParticleSource } from './nfsu-car-particles';
import { SCENE_SKY_MEAN_GLSL, SceneSun } from './scene-sky';
import { CarMeshController } from './car-mesh-controller';
import {
  NFSU_MAP_TEXEL_GLSL,
  NFSU_SKY_GLSL,
  nfsuGameRules,
  NfsuEnvironmentMap,
  nfsuMapSrgbUniform,
  nfsuSkyUniforms,
  updateNfsuSky,
} from './nfsu-mesh-controller';
import { faceCamera, flareQuadGeometry, halfWidthTan, viewDepth } from './flare-quad';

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
  // NFSMW: a body kit's number (the wheels' track and width), a spoiler drawn at the BASE marker SPOILER2
  kit?: number;
  marker2?: boolean;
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
  /** 0 front left, 1 front right, 2 rear right, 3 rear left */
  index: number;
  outer_edge: number;
  wide_body_outer_edge: number;
};

/** A marker of a mesh (the dummies): its name, mesh (exported name), 4x4 matrix (rows: X, Y, Z axes, position) */
export type NfsuCarMarker = { name: string; mesh: string | null; matrix: number[] };

/** A layer of a light flare (Speed1.exe 0x5447c0): texture, size in pixels by the intensity, RGBA, exponent of the
 * facing, the clamp of the metres per pixel, the metres it moves to the camera; NFSU2 (speed2.exe 0x490920): the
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
  // NFSMW's cop lights: the intensity as it is, not weighted by the facing
  facing?: boolean;
};

/**
 * NFSMW's wheels by body kit (the `ecar` attributes of GLOBAL/attributes.bin): the track pushed outward (mm per kit,
 * front / rear), the tyre width scales (per kit, front / rear; 0 none), the camber (front / rear: 7 x value degrees, the
 * wheel lowered 0.03 x value), the left wheels mirrored instead of turned
 */
export type NfsmwWheelRig = {
  front_track_mm: number[];
  rear_track_mm: number[];
  kit_width_scales: [number, number][];
  camber: [number, number];
  mirror_left: boolean;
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
  game: 'nfsu' | 'nfsu2' | 'nfsmw';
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
  // by kind: headlight, brakelight; NFSMW: reverse, cop_red, cop_blue, cop_white, cop_bright_red, cop_bright_blue,
  // cop_orange
  flares: { [kind: string]: NfsuCarFlareLayer[] };
  // NFSU2: the colours a vinyl layer starts with (paint part hashes), the paint categories each swatch slot offers
  // (PAINT_SPOILER...), the window tints, the headlight bulbs, the flares' RGB without a bulb
  default_vinyl_colors?: (string | null)[];
  swatch_paints?: { [slot: string]: string[] };
  window_tints?: NfsuCarWindowTint[];
  default_window_tint?: string | null;
  bulbs?: NfsuCarBulb[];
  default_bulb?: string | null;
  no_bulb_color?: [number, number, number];
  // NFSMW: the wheels' body kit values, the vinyl layers the car takes (NFSU / NFSU2 4)
  wheel_rig?: NfsmwWheelRig;
  vinyl_layers?: number;
  // the car effects' emitters by CARFX group (the nitrous: CARFX_NITRO, NFSU's CARFX_NOS_BLOWOFF; the breaking glass:
  // CARFX_BREAK_*), the damage zones, NFSU2's NOS purge parts
  effects?: { [group: string]: NfsuCarEmitter[] };
  damage_zones?: NfsuCarDamageZone[];
  nos_purges?: NfsuCarNosPurge[];
};

/**
 * A damage zone of a car (`nfsu_damage_zones`, `nfsmw_damage_zones`): its level at a damage value counts the
 * `thresholds` reached (0 without its `marker` on the car), `effect` the CARFX group fired on a level change,
 * `windows` the texture of each window slot by level, `hides` / `shows` the slots not drawn / drawn from a level,
 * `damaged_parts` the slots taking their next (DAMAGE1) part from level 1
 */
export type NfsuCarDamageZone = {
  name: string;
  marker?: string;
  thresholds: number[];
  effect?: string;
  windows?: { [slot: string]: string[] };
  hides?: { [slot: string]: number };
  shows?: { [slot: string]: number };
  damaged_parts?: string[];
};

/** An NFSU2 NOS purge part (speed2.exe 0x634800): its nozzles and the (recoloured) emitters of the hood and wheels */
export type NfsuCarNosPurge = {
  name: string;
  part: string;
  level: number;
  nozzles: { hood_left: boolean; hood_right: boolean; wheel_left: boolean; wheel_right: boolean };
  hood: NfsuCarEmitter[];
  wheel: NfsuCarEmitter[];
};

/** The folder of the export's textures, next to its car.json (`NFSU_CAR_ASSETS` of serializers/misc/nfsu_car.py) */
export const NFSU_CAR_ASSETS = 'assets';
/** The damage amounts of a damage zone's break effect by the level it reaches (Speed1.exe 0x6f0620) */
const NFSU_BREAK_AMOUNTS = [0.1, 0.4, 1.0];
// the speed from which NFSU2's nitrous draws flames, not the purge (5 mph, speed2.exe 0x5f5730)
const NFSU2_FLAME_SPEED = 5 / 2.237;
// the car's position lists the emitters fire at (Speed1.exe 0x56a130, speed2.exe 0x638190): marker names by kind
const NFSU_EMITTER_MARKERS: { [kind: number]: string[] } = {
  10: ['CENTRE_EXHAUST', 'LEFT_EXHAUST', 'RIGHT_EXHAUST', 'EXHAUST', 'EXHAUST_LEFT', 'EXHAUST_RIGHT'],
  12: ['FRONT_WINDOW', 'WINDOW_FRONT'],
  13: ['REAR_WINDOW', 'WINDOW_REAR'],
  14: ['LEFT_FRONT_WINDOW', 'WINDOW_LEFT_FRONT'],
  15: ['LEFT_REAR_WINDOW', 'WINDOW_LEFT_REAR'],
  16: ['RIGHT_FRONT_WINDOW', 'WINDOW_RIGHT_FRONT'],
  17: ['RIGHT_REAR_WINDOW', 'WINDOW_RIGHT_REAR'],
  20: ['LEFT_HEADLIGHT', 'HEADLIGHT_LEFT'],
  21: ['RIGHT_HEADLIGHT', 'HEADLIGHT_RIGHT'],
  22: ['LEFT_BRAKELIGHT', 'BRAKELIGHT_LEFT'],
  23: ['RIGHT_BRAKELIGHT', 'BRAKELIGHT_RIGHT'],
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
// NFSMW's car lights in the front end (speed.exe 0x502130, table 0x8f2d30): directions to the lights in the car's
// axes, colours x intensity
const NFSMW_LIGHTS = [
  { direction: [0, -0.669, 0.743], color: [0.98, 0.98, 0.931] },
  { direction: [-0.692, 0.716, -0.087], color: [0.415, 0.415, 0.5] },
  { direction: [0.888, 0.452, 0.087], color: [0.2905, 0.2905, 0.35] },
];
// NFSMW's slots never drawn (speed.exe 0x74e160): the rear wheels (the front model at all 4), spinners, plates
// (CARS\PLATES never loaded), the driver (not in the front end), the decal shapes (no decal chosen)
const NFSMW_HIDDEN_SLOTS = ['REAR_WHEEL', 'SPINNER', 'LICENSE_PLATE', 'DRIVER'];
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
export const nfsuFlareIntensity = (
  marker: string,
  braking: boolean,
  game: 'nfsu' | 'nfsu2' | 'nfsmw' = 'nfsu',
  reversing = false,
): number => {
  if (marker.endsWith('_HEADLIGHT')) {
    return marker === 'CENTRE_HEADLIGHT' ? 0 : 1;
  }
  // NFSMW (speed.exe 0x742950): the reverse lights while reversing
  if (marker.endsWith('_REVERSE')) {
    return reversing ? 1 : 0;
  }
  if (!marker.endsWith('_BRAKELIGHT')) {
    return 0;
  }
  if (braking) {
    return 1;
  }
  if (game === 'nfsu') {
    return 0.7;
  }
  return marker === 'CENTRE_BRAKELIGHT' ? 0 : game === 'nfsmw' ? 0.5 : 0.85;
};

// NFSMW's cop light markers and their flare kinds (speed.exe 0x74df10)
const NFSMW_COP_LIGHTS: { [marker: string]: string } = {
  COPLIGHTRED: 'cop_red',
  COPLIGHTBLUE: 'cop_blue',
  COPLIGHTWHITE: 'cop_white',
  COPLIGHTBRIGHTRED: 'cop_bright_red',
  COPLIGHTBRIGHTBLUE: 'cop_bright_blue',
  COPLIGHTORANGE: 'cop_orange',
};

/**
 * The intensities of NFSMW's siren flares at time `t` (s; speed.exe 0x742950), by marker index of `markers`: red
 * cos^2(24 t) while cos(8 t) > 0.2, blue while -cos(8 t) > 0.2 (each red / blue marker in turn takes the one before's
 * value as its own scale, the k-th cos^2k; the bright ones that scale), white sin(3 cos^2(24 t) cos(12 (t + 1.5 i))),
 * orange 1; the headlights' wig-wag factors (left cos(12 t), right 1 - cos(12 t)) with the sirens on
 */
export const nfsmwSirenIntensities = (
  markers: { name: string }[],
  t: number,
  on: boolean,
): { flares: Map<number, number>; wigwag: [number, number] } => {
  const flares = new Map<number, number>();
  const strobe = Math.cos(24 * t) ** 2;
  let red = on ? 1 : 0;
  let blue = on ? 1 : 0;
  markers.forEach((marker, i) => {
    switch (marker.name) {
      case 'COPLIGHTRED':
        red = Math.cos(8 * t) > 0.2 ? strobe * red : 0;
        flares.set(i, red);
        break;
      case 'COPLIGHTBLUE':
        blue = -Math.cos(8 * t) > 0.2 ? strobe * blue : 0;
        flares.set(i, blue);
        break;
      case 'COPLIGHTBRIGHTRED':
        flares.set(i, red);
        break;
      case 'COPLIGHTBRIGHTBLUE':
        flares.set(i, blue);
        break;
      case 'COPLIGHTWHITE':
        flares.set(i, on ? Math.sin(3 * strobe * Math.cos(12 * (t + 1.5 * i))) : 0);
        break;
      case 'COPLIGHTORANGE':
        flares.set(i, 1);
        break;
    }
  });
  const wigwag: [number, number] = on ? [Math.cos(12 * t), 1 - Math.cos(12 * t)] : [1, 1];
  return { flares, wigwag };
};

/**
 * A flare layer seen at `cosine` (of the direction to the camera and the light's) at an intensity, `metresPerPixel` at
 * its distance (Speed1.exe 0x5447c0 / 0x5443f0): its size (m, the sprite's width: the pixels lerped by t = cosine ^
 * exponent x intensity, x the clamped metres per pixel x 1.5) and colour (RGBA 0..1, x t, x `effect`: the factor of the
 * effect drawing it, NFSU's fx\world.efx 2 x the texel x the vertex colour, RGB and alpha). NFSU2 (speed2.exe
 * 0x490920): the width 2 x, the alpha 2 x t x the layer's (`span`, `alpha`), the headlights' RGB the bulb's (`bulb`),
 * not x t; NFSMW's cop lights not weighted by the facing (`facing` false)
 */
export const nfsuFlareLayer = (
  layer: NfsuCarFlareLayer,
  intensity: number,
  cosine: number,
  metresPerPixel: number,
  bulb: [number, number, number] | null = null,
  effect = 1,
): { size: number; color: [number, number, number, number] } => {
  const t =
    layer.facing === false
      ? Math.min(intensity, 1)
      : Math.min(Math.pow(Math.max(cosine, 0), layer.exponent) * intensity, 1);
  const pixels = layer.size[0] + (layer.size[1] - layer.size[0]) * t;
  const scale = Math.min(Math.max(metresPerPixel, layer.clamp[0]), layer.clamp[1]);
  const rgb = (layer.bulb && bulb ? bulb.map(c => c / 255) : layer.color.slice(0, 3).map(c => (c / 255) * t)).map(
    c => c * effect,
  );
  const alpha = Math.min((layer.alpha ?? 1) * t * (layer.color[3] / 255), 1) * effect;
  return { size: pixels * scale * (layer.span ?? 1.5), color: [rgb[0], rgb[1], rgb[2], alpha] };
};

// the width of the wheel meshes the game scales to the car type's width (Speed1.exe 0x56dc30)
const NFSU_WHEEL_MESH_WIDTH = 0.184;
// interface index of CarMeshController.wheelPositions (front left, front right, rear left, rear right) -> the car
// type's wheel (front left, front right, rear right, rear left)
const NFSU_WHEEL_OF_INTERFACE = [0, 1, 3, 2];
// the width of the game's screen, for the pixel sizes of the flares
const NFSU_SCREEN_WIDTH = 640;
// the factor of the effect drawing the car flares (`nfsuFlareLayer`'s `effect`): NFSU's fx\world.efx (effect 0, set by
// Render_DrawWorld 0x409aa7 before Render_DrawCarFlares) 2 x the texel x the vertex colour; NFSU2's and NFSMW's not
// looked at
const NFSU_FLARE_EFFECT: { [game: string]: number } = { nfsu: 2 };
// how far NFSU2's brake light glow is moved to the camera in the road reflection (speed2.exe 0x61ae90: 0x3eae147b into
// the layer's offset 0x7f3aa4 for the views 4 and 5)
const NFSU2_REFLECTED_BRAKE_GLOW_OFFSET = 0.34;
// the least sizes on the screen (pixels) of the car's levels of detail A..D (Speed1.exe 0x6b5dec)
const NFSU_CAR_LOD_PIXELS = [120, 45, 20, 0];
// NFSMW's nitrous light trail (speed.exe 0x744e20) keeps the car's matrices of this frame and the two before: a
// frame's length (the game's frames taken as 60 per second)
const NFSMW_TRAIL_FRAME_MS = 1000 / 60;
// the trail's points per segment between two of those matrices (FlareDiv 0x903694)
const NFSMW_TRAIL_POINTS = 8;
// its segments as the game walks them, by index (0 this frame's, 1 the one before, 2 the oldest): oldest -> middle,
// newest -> oldest, middle -> newest
const NFSMW_TRAIL_SEGMENTS: [number, number][] = [
  [2, 1],
  [0, 2],
  [1, 0],
];
// the least speed the trail is drawn at (m/s, 0x895074)
const NFSMW_TRAIL_SPEED = 0.2;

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
  shape: NfsmwWheelShape = {},
): Matrix4 => {
  const left = index === 0 || index === 3;
  const y = Math.sign(edge) * (Math.abs(edge) - width / 2);
  const meshWidth = shape.meshWidth ?? NFSU_WHEEL_MESH_WIDTH;
  const camber = shape.camber ?? 0;
  const radiusScale = shape.radiusScale ?? 1;
  return new Matrix4()
    .makeTranslation(wheel.position[0], y, wheel.position[2] - (shape.drop ?? 0))
    .multiply(new Matrix4().makeRotationX(left ? camber : -camber))
    .multiply(new Matrix4().makeRotationZ(steering))
    .multiply(new Matrix4().makeRotationY(spin))
    .multiply(
      left && shape.mirrorLeft ? new Matrix4().makeScale(1, -1, 1) : new Matrix4().makeRotationZ(left ? Math.PI : 0),
    )
    .multiply(new Matrix4().makeTranslation(0, -width / 2, 0))
    .multiply(new Matrix4().makeScale(radiusScale, width / meshWidth, radiusScale));
};

/**
 * NFSMW's wheel shape (speed.exe 0x74d780 / 0x74e160): the wheel mesh's own width (its bounding box's across, the
 * game's model width) and the radius scale (the attributes' radius / the mesh's), the camber (radians: + on the left,
 * - on the right) and how much the wheel is lowered with it, the left wheels mirrored (the `ecar` flag) instead of
 * turned
 */
export type NfsmwWheelShape = {
  meshWidth?: number;
  radiusScale?: number;
  camber?: number;
  drop?: number;
  mirrorLeft?: boolean;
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
  shape: NfsmwWheelShape = {},
): Matrix4 => {
  const left = index === 0 || index === 3;
  const meshWidth = shape.meshWidth ?? NFSU_WHEEL_MESH_WIDTH;
  const y = Math.sign(edge) * (Math.abs(edge) - (width / meshWidth) * brakeDepth);
  return new Matrix4()
    .makeTranslation(wheel.position[0], y, wheel.position[2] - (shape.drop ?? 0))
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
 *   drawn (`nfsuExhaustMatrix`); the wheels rolling by the car's `speed` (`update`), the front ones turned by
 *   `steeringAngle`, each lifted by its own (`setWheelLift`);
 * - the car effect (fx\car.efx, technique car) per object with its light material (`NfsuLightMaterialParams`; CARSKIN:
 *   the paint's, `setPaint`): per vertex the diffuse = harmonic light(N) x (DiffuseMin + N.V x DiffuseRange) / 2, its
 *   alpha the diffuse scale's / 2, the specular = harmonic light(R) x lum^SpecularPower x (SpecularMin + (N.V)^SP x
 *   SpecularRange) / 2, both saturated; per pixel d = texel x diffuse, out = 2 d + 2 d.a (specular + 2 env x 2
 *   (EnvmapMin + (N.V)^EnvmapPower x EnvmapRange)), alpha 2 d.a; the car skin (`setSkin`: the composite of the paint,
 *   vinyls and door lines, gloss in its alpha) on the painted meshes; the objects drawn in the game's buckets
 *   (`render_order`: the driver's silhouette, alpha blended, before the windows over it);
 * - the lights: the brake lights' `_ON` textures while braking (`braking`: light_textures, the LEFT / RIGHT slots the
 *   game swaps, 0x56cae0), the flares at the head and brake light markers of the light meshes of level A
 *   (`nfsuFlareLayer`, additive, facing the camera);
 * - the level of detail drawn (`lod`: every level, the game's by the car's size on the screen, or one), the environment
 *   map (`setEnvironmentMap`: the cube the world renders, NFSU's at the camera, NFSU2's and NFSMW's above the car;
 *   else the scene's sky), the car in the road reflection (`createReflection`, its flares `createReflectionFlares`).
 * SKIPPED: the harmonic lighting coefficients are run-time values (the lights near the car, 0x5437f0): here the mean
 * of the scene's sky above and below the horizon by the direction's height (grey 0.5 without a sky); the brakes, rims, exhaust tips and license
 * plates of the shared files (Cars/BRAKES, WHEELS, EXHAUST, PLATES), the paints of the rims, spoiler, brakes and exhaust,
 * window tints, neon, decals, broken lights. Depends only on three.js, so it can be reused outside the GUI.
 * CarMeshController: brake lights, NFSMW's reverse lights and sirens, nitrous, the damage, the wheels' lifts; no wheel
 * slip; the headlights are always lit (the games have no switch); lit by the scene's sky (the harmonics), not by a sun. Parts, paints, vinyls, window
 * tints and bulbs set the car up; NFSU2's hood open shows it off
 */
export class NfsuCarMeshController implements CarMeshController {
  /** The slots the viewer offers parts of (not the decals) */
  readonly slots: NfsuCarSlot[];
  private _braking = false;

  private readonly choice = new Map<string, number | null>();
  private readonly entries: { mesh: Mesh; name: string }[] = [];
  // the parts drawing a mesh, the mesh group of it (NFSU2: 0, 1; NFSU: 0), its level of detail (0..3: A..D)
  private readonly partsOfMesh = new Map<string, { slot: string; part: number; group: number; lod: number }[]>();
  private readonly nfsu2: boolean;
  private readonly nfsmw: boolean;
  // NFSMW: reversing (the reverse lights), the sirens of a cop car on, a random phase of the sirens
  private _reversing = false;
  private _sirens = false;
  private readonly sirenPhase = Math.random();
  private sirenFrame: { time: number; flares: Map<number, number>; wigwag: [number, number] } | null = null;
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
  private readonly textureLoader = new AssetTextureLoader();
  private readonly sky = nfsuSkyUniforms();
  private readonly paintUniforms = lightUniforms();
  // NFSMW's 3 directional lights in the world (`NFSMW_LIGHTS`)
  private readonly nfsmwLights = {
    nfsmwLightDirections: { value: NFSMW_LIGHTS.map(x => new Vector3().fromArray(x.direction)) },
    nfsmwLightColors: { value: NFSMW_LIGHTS.map(x => new Vector3().fromArray(x.color)) },
  };
  private readonly skinMaterials: MeshBasicMaterial[] = [];
  private readonly brakeMaterials: { material: MeshBasicMaterial; off: Texture | null; on: string }[] = [];
  private readonly flares: Mesh[] = [];
  private flareGeometry: BufferGeometry | null = null;
  private skin: Texture | null = null;
  private _paint: NfsuCarPaint | null = null;
  // the wheels: speed (m/s) and steering angle (radians, the front wheels), the angle they have rolled by, each one's
  // lift (m; the car type's order: front left, front right, rear right, rear left)
  private _speed = 0;
  private _steeringAngle = 0;
  private spin = 0;
  private readonly wheelLifts = [0, 0, 0, 0];
  // the car effects: the nitrous on, the damage (0..1, the same for every zone) and the zones' levels, NFSU2's NOS
  // purge part, the particles, the time of their last frame
  private _nitrous = false;
  private _damage = 0;
  private readonly zoneLevels = new Map<string, number>();
  private _nosPurge: NfsuCarNosPurge | null = null;
  private readonly particles: NfsuCarParticles;
  private readonly particleDriver: Mesh;
  private lastParticleTick = performance.now();
  // NFSMW's nitrous light trail: the car's world matrices of the last frames (time in ms), the three of this frame
  // while it is drawn (newest, middle, oldest), its flares (copies of the brake light flares)
  private readonly trailSamples: { time: number; matrix: Matrix4 }[] = [];
  private trailMatrices: Matrix4[] | null = null;
  private readonly trailFlares: Mesh[] = [];
  private readonly windowTextures = new Map<string, Texture>();
  // the game's environment map (`setEnvironmentMap`) as the car effect's EnvMapTex, else the scene's sky
  private environmentMap: NfsuEnvironmentMap | null = null;
  private readonly environmentUniforms = {
    nfsuEnvCube: { value: null as Texture | null },
    nfsuHasEnvCube: { value: 0 },
  };
  // the level of detail of the meshes drawn (`lod`): every level, the game's by the size on the screen, or one; the
  // game's of this frame (0..3, -1: not drawn)
  private _lod: 'all' | 'game' | number = 'all';
  private gameLod = 0;
  // the road reflection's copy of the car (`createReflection`): its meshes by their originals; its flares
  // (`createReflectionFlares`)
  private reflection: Group | null = null;
  private reflectionFlares: Group | null = null;
  private readonly reflectedMeshes = new Map<Mesh, Mesh>();
  private readonly reflectionMatrix = new Matrix4();
  private reflectionFrame = -1;
  // the flares drawn for a root matrix (the car's, its reflection's: `reflected`), by flare mesh
  private readonly flareDraws = new Map<
    Mesh,
    (target: Mesh, view: Camera, rootMatrix: Matrix4, reflected?: boolean) => void
  >();

  constructor(
    private readonly root: Object3D,
    readonly info: NfsuCarInfo,
    private readonly baseUrl: string = '',
    options: NfsuCarOptions = {},
  ) {
    this.nfsu2 = info.game === 'nfsu2';
    this.nfsmw = info.game === 'nfsmw';
    this.lightMaterials = { ...info.light_materials };
    this.markers = [...info.markers];
    this.slots = info.slots.filter(x => !isNfsuDecalSlot(x.slot) && x.offered !== false);
    info.slots.forEach(slot => {
      this.choice.set(slot.slot, slot.stock);
      slot.parts.forEach((part, index) =>
        part.meshes.forEach((name, i) => {
          if (name) {
            const entry = { slot: slot.slot, part: index, group: i >> 2, lod: i & 3 };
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
    this.particles = new NfsuCarParticles(name => this.texture(name), this.nfsmw);
    root.add(this.particles.object);
    // a mesh drawing nothing, its draw call each frame moving the particles
    const driverGeometry = new BufferGeometry();
    driverGeometry.setAttribute('position', new BufferAttribute(new Float32Array(9), 3));
    driverGeometry.setDrawRange(0, 0);
    this.particleDriver = new Mesh(driverGeometry, new MeshBasicMaterial());
    this.materials.push(this.particleDriver.material as Material);
    this.particleDriver.name = 'nfsu_car_particle_driver';
    this.particleDriver.frustumCulled = false;
    this.particleDriver.onBeforeRender = (renderer, scene, camera) => this.tickParticles(camera, renderer);
    this.particles.object.add(this.particleDriver);
    this.setPaint(info.paints.find(x => x.part === info.default_paint) ?? null);
    this.refresh();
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
    this.refresh();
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
    this.refresh();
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
    this.refresh();
  }

  get windowTint(): NfsuCarWindowTint | null {
    return this._windowTint;
  }

  /** NFSU2 / NFSMW: the window tint, the light material of the windshields (WINDSHIELD) */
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

  /** The brake lights' textures and flares (`brakeLightsOn`) */
  get hasBrakeLights(): boolean {
    return this.brakeMaterials.length > 0 || this.info.markers.some(x => /BRAKELIGHT/.test(x.name));
  }

  get brakeLightsOn(): boolean {
    return this._braking;
  }

  /** Braking: the brake lights' `_ON` textures and their flares at full intensity */
  set brakeLightsOn(braking: boolean) {
    this._braking = braking;
    this.brakeMaterials.forEach(entry => {
      if (braking && !entry.material.userData['nfsuOn']) {
        const on = this.textureLoader.load(`${this.baseUrl}${NFSU_CAR_ASSETS}/${entry.on}.png`);
        on.colorSpace = SRGBColorSpace;
        // laid on the UVs as the off texture is (a GLB's textures are not flipped, an OBJ's are)
        if (entry.off) {
          on.flipY = entry.off.flipY;
          on.wrapS = entry.off.wrapS;
          on.wrapT = entry.off.wrapT;
        }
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
    return this.nfsu2 || this.nfsmw ? 'FRONT_WHEEL' : 'WHEEL';
  }

  get speed(): number {
    return this._speed;
  }

  /** The car's speed (m/s, negative in reverse): the wheels roll by speed / radius per second (`update`) */
  set speed(value: number) {
    this._speed = value;
  }

  readonly hasWheelSlip = false;
  frontWheelspin = false;
  rearWheelspin = false;
  frontWheelsLocked = false;
  rearWheelsLocked = false;
  groundSpeed = 0;

  /**
   * The tyres' centres at rest (X forward, Y left, Z up) with the parts chosen: NFSU the car type's wheels, NFSU2 and
   * NFSMW across at their outer edge less half the rim's width, NFSMW's lowered by the camber; front left, front right,
   * rear left, rear right
   */
  get wheelPositions(): readonly (readonly [number, number, number])[] {
    if (!this.hasWheels) {
      return [];
    }
    return NFSU_WHEEL_OF_INTERFACE.map(i => {
      const [x, y, z] = this.info.wheels[i].position;
      if (!this.nfsu2 && !this.nfsmw) {
        return [x, y, z];
      }
      const { width, edge, shape } = this.nfsu2WheelPlace(i);
      return [x, Math.sign(edge) * (Math.abs(edge) - width / 2), z - (shape.drop ?? 0)];
    });
  }

  /** Wheel `index` (wheelPositions) and its brake `lift` m up */
  setWheelLift(index: number, lift: number): void {
    const i = NFSU_WHEEL_OF_INTERFACE[index];
    if (i === undefined) {
      return;
    }
    this.wheelLifts[i] = lift;
    this.placeWheels();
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
    this.refresh();
  }

  /** A marker (the dummy of index `id` of `info.markers`) moved to `position` (export space): its flares and exhaust follow */
  moveDummy(id: string, position: [number, number, number]) {
    const marker = this.info.markers[+id];
    if (marker) {
      marker.matrix[12] = position[0];
      marker.matrix[13] = position[1];
      marker.matrix[14] = position[2];
      this.refresh();
    }
  }

  private isSlotShown(slot: string): boolean {
    if (isNfsuDecalSlot(slot)) {
      return false;
    }
    // the damage zones' slots not drawn (NFSU's side mirrors, plate) or drawn (NFSMW's scratches) from a level
    for (const zone of this.info.damage_zones ?? []) {
      const level = this.zoneLevels.get(zone.name) ?? 0;
      if (zone.hides?.[slot] !== undefined && level >= zone.hides[slot]) {
        return false;
      }
      if (zone.shows?.[slot] !== undefined && level >= zone.shows[slot]) {
        return true;
      }
    }
    if (this.nfsmw) {
      // speed.exe 0x755800 / 0x74e160: the damage zones hidden while undamaged, the universal spoiler base with an
      // aftermarket spoiler only, no driver (the front end's), no rear wheel / spinner / plate model
      if (NFSMW_HIDDEN_SLOTS.includes(slot) || slot.startsWith('DAMAGE0_')) {
        return false;
      }
      if (slot === 'UNIVERSAL_SPOILER_BASE') {
        return (this.chosenPart('SPOILER')?.level ?? 0) > 0;
      }
    } else if (this.nfsu2) {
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

  private refresh() {
    // the markers of the meshes drawn (NFSU2: of every slot's), of a level of detail (none: A)
    const markersOf = (names: string[], lod: string) => {
      const of = (l: string) =>
        this.markers.filter(m => names.includes(m.name) && m.mesh?.endsWith(`_${l}`) && this.isMeshShown(m.mesh));
      return of(lod).length ? of(lod) : of('A');
    };
    for (const { mesh, name } of this.entries) {
      const shown = this.isMeshShown(name) && !this.hiddenMeshes.has(mesh) && this.isLodShown(name, this.drawnLod);
      mesh.visible = shown;
      const slot = this.slotOfMesh(name);
      const lod = name.substring(name.length - 1);
      if (slot === this.wheelSlot && this.info.wheels.length === 4) {
        this.placeWheel(mesh);
      } else if ((slot === 'FRONT_BRAKE' || slot === 'REAR_BRAKE') && this.info.wheels.length === 4) {
        this.placeBrake(mesh, slot);
      } else if (slot === 'EXHAUST' || (this.nfsu2 && slot === 'LICENSE_PLATE')) {
        // speed2.exe 0x620ae0: the license plate at the rear plate markers as the exhaust at the exhaust markers
        const markers = markersOf(slot === 'EXHAUST' ? NFSU_EXHAUST_MARKERS : NFSU_REAR_PLATE_MARKERS, lod);
        this.place(
          mesh,
          markers.map(m => nfsuExhaustMatrix(m.matrix)),
        );
        mesh.visible = shown && markers.length > 0;
      } else if ((this.nfsu2 || this.nfsmw) && slot && NFSU2_PLACED_SLOTS[slot]) {
        this.place(mesh, [this.nfsu2PartMatrix(slot, this.groupOfMesh(name))]);
      }
    }
    this.syncReflection();
  }

  /**
   * The level of detail of the meshes drawn: 'all' every level (the GUI's filters pick), 'game' as Speed1.exe's car
   * drawing (0x56dc30) picks it by the car's size on the screen each frame, or one level (0..3: A..D; the wheels at most
   * C, the game's clamp)
   */
  get lod(): 'all' | 'game' | number {
    return this._lod;
  }

  set lod(value: 'all' | 'game' | number) {
    this._lod = value;
    this.refresh();
  }

  // the level drawn now: null every level, -1 none
  private get drawnLod(): number | null {
    return this._lod === 'all' ? null : this._lod === 'game' ? this.gameLod : this._lod;
  }

  // whether a mesh is drawn at a level (null: every level): a part's mesh of that level (the wheels' and brakes' of at
  // most C: 0x56dc30 clamps their index to 2), any other mesh always
  private isLodShown(name: string, level: number | null): boolean {
    if (level === null) {
      return true;
    }
    const lod = this.partsOfMesh.get(name)?.[0]?.lod;
    if (lod === undefined) {
      return level >= 0;
    }
    const slot = this.slotOfMesh(name);
    const wheel = slot === this.wheelSlot || slot === 'FRONT_BRAKE' || slot === 'REAR_BRAKE';
    return level >= 0 && lod === (wheel ? Math.min(level, 2) : level);
  }

  /**
   * The game's level of detail of the car for a camera (Speed1.exe 0x56dc30): its size on the screen (0x545180: 0
   * behind the camera plane by more than 3 m, else K x 3 / (d - 3), 2 K within 4.5 m; K the focal length in pixels),
   * not drawn below 4 pixels, else the first of A..D whose least size (0x6b5dec: 120, 45, 20, 0 pixels) it reaches,
   * from A (the CarLOD setting's highest, 0x40a580)
   */
  static gameLod(position: Vector3, camera: Camera, viewportHeight: number): number {
    const cameraPosition = new Vector3().setFromMatrixPosition(camera.matrixWorld);
    const forward = new Vector3(0, 0, -1).transformDirection(camera.matrixWorld);
    const r = 3;
    const delta = position.clone().sub(cameraPosition);
    if (delta.dot(forward) < -r) {
      return -1;
    }
    const fov = ((camera as { fov?: number }).fov ?? 60) * (Math.PI / 180);
    const k = viewportHeight / 2 / Math.tan(fov / 2);
    const d = delta.length() - r;
    const size = Math.trunc(d > r * 0.5 ? (k / d) * r : 2 * k);
    if (size < 4) {
      return -1;
    }
    let level = 0;
    while (level < 3 && size < NFSU_CAR_LOD_PIXELS[level]) {
      level++;
    }
    return level;
  }

  /** The game's environment map (BlackBoxWorldMapEntity.environmentMap) as the car effect's EnvMapTex; null: the sky */
  setEnvironmentMap(environment: NfsuEnvironmentMap | null) {
    this.environmentMap = environment;
  }

  /**
   * How many wheels touch the ground (the car's +0x3cc): with 3 or more the reflection is the car mirrored along its
   * own up axis, else along the world's (0x570db0)
   */
  reflectionWheelsOnGround = 4;

  /**
   * The ground's height under a point of the world (TopologyCoordinate::GetElevation under the car, 0x56dc30): the
   * reflection's mirror plane; null: under the wheels (the mean height of their lowest points)
   */
  reflectionGround: ((x: number, y: number) => number) | null = null;

  /** The level of detail of the reflection (0x570db0: D for the player's car alone; the wheels at most C) */
  reflectionLod = 3;

  /**
   * The car as Speed1.exe and speed2.exe draw it in the road reflection view (Render_DrawWorld 0x409580 -> 0x570db0 ->
   * 0x56dc30, speed2.exe 0x5caad0 -> 0x631250 -> 0x620ae0, with the reflection flag): its meshes of `reflectionLod` (D:
   * the body's level D, the wheels' C), mirrored along its up axis (3 or more wheels on the ground; else along the
   * world's up) about the ground under it (z = 2 ground - z); the same materials (lights, env map). Shared geometry and
   * materials: add it to the world's reflection (BlackBoxWorldMapEntity.addReflectedObject); the game draws only the
   * player's car there (the others only in replays and the like). Its light flares: `createReflectionFlares`
   */
  createReflection(): Object3D {
    if (!this.reflection) {
      this.reflection = new Group();
      this.reflection.name = 'nfsu_car_reflection';
      this.reflection.matrixAutoUpdate = false;
      this.syncReflection();
    }
    return this.reflection;
  }

  /**
   * The car's light flares in the road reflection view, mirrored with it (Speed1.exe 0x570d00 -> 0x56d8d0, speed2.exe
   * 0x61ae90 with the reflection flag; NFSU2's brake light glow moved 0.34 m to the camera there, not 0.2:
   * `NFSU2_REFLECTED_BRAKE_GLOW_OFFSET`): add them to the world's reflection after the rest
   * (BlackBoxWorldMapEntity.addReflectedGlow: speed2.exe draws them after the blur)
   */
  createReflectionFlares(): Object3D {
    if (!this.reflectionFlares) {
      this.reflectionFlares = new Group();
      this.reflectionFlares.name = 'nfsu_car_reflection_flares';
      this.reflectionFlares.matrixAutoUpdate = false;
      for (const flare of this.flares) {
        const draw = this.flareDraws.get(flare);
        if (!draw) {
          continue;
        }
        const copy = new Mesh(flare.geometry, flare.material);
        copy.name = `${flare.name}_reflection`;
        copy.matrixAutoUpdate = false;
        copy.frustumCulled = false;
        copy.renderOrder = flare.renderOrder;
        copy.onBeforeRender = (renderer, scene, view) => {
          this.updateReflectionMatrix(renderer.info.render.frame);
          draw(copy, view, this.reflectionMatrix, true);
        };
        this.reflectionFlares.add(copy);
      }
    }
    return this.reflectionFlares;
  }

  // the reflection's meshes: one per mesh and copy of the car (`place`), drawn as its level of detail's
  private syncReflection() {
    const group = this.reflection;
    if (!group) {
      return;
    }
    for (const { mesh, name } of this.entries) {
      const shown = this.isMeshShown(name) && !this.hiddenMeshes.has(mesh) && this.isLodShown(name, this.reflectionLod);
      const sources = [mesh, ...(this.copies.get(mesh) ?? [])];
      sources.forEach((source, i) => {
        let copy = this.reflectedMeshes.get(source);
        if (!copy) {
          const created = new Mesh(source.geometry, source.material);
          created.name = `${source.name}_reflection`;
          created.matrixAutoUpdate = false;
          created.frustumCulled = false;
          created.renderOrder = source.renderOrder;
          created.onBeforeRender = renderer => {
            this.updateReflectionMatrix(renderer.info.render.frame);
            created.matrixWorld.multiplyMatrices(this.reflectionMatrix, this.rootInverse).multiply(source.matrixWorld);
          };
          group.add(created);
          this.reflectedMeshes.set(source, created);
          copy = created;
        }
        copy.material = source.material;
        copy.visible = shown && (i === 0 || source.visible);
      });
    }
  }

  private readonly rootInverse = new Matrix4();

  // the reflection's matrix of a frame: the car's root mirrored (0x570db0: its Z axis negated with 3 or more wheels on
  // the ground, else the world's z of its axes), at z = 2 ground - z (0x56dc30); the root's inverse
  private updateReflectionMatrix(frame: number) {
    if (frame === this.reflectionFrame) {
      return;
    }
    this.reflectionFrame = frame;
    this.root.updateWorldMatrix(true, true);
    const world = this.root.matrixWorld;
    this.rootInverse.copy(world).invert();
    const e = this.reflectionMatrix.copy(world).elements;
    if (this.reflectionWheelsOnGround >= 3) {
      e[8] = -e[8];
      e[9] = -e[9];
      e[10] = -e[10];
    } else {
      e[2] = -e[2];
      e[6] = -e[6];
      e[10] = -e[10];
    }
    const x = world.elements[12];
    const y = world.elements[13];
    let ground = world.elements[14];
    if (this.reflectionGround) {
      ground = this.reflectionGround(x, y);
    } else if (this.info.wheels.length) {
      const point = new Vector3();
      ground =
        this.info.wheels.reduce(
          (sum, wheel) =>
            sum +
            point.set(wheel.position[0], wheel.position[1], wheel.position[2] - wheel.radius).applyMatrix4(world).z,
          0,
        ) / this.info.wheels.length;
    }
    e[14] = 2 * ground - world.elements[14];
  }

  // the matrix NFSU2 draws a spoiler, roof scoop or aftermarket mirror with (speed2.exe 0x620ae0): at the BASE mesh's
  // marker (the right mirror's with its Y axis' y negated: its meshes are modelled on -y), else as stored
  private nfsu2PartMatrix(slot: string, group: number): Matrix4 {
    const level = this.chosenPart(slot)?.level ?? 0;
    // NFSMW (speed.exe 0x755800): the stock spoiler as stored, an aftermarket one at SPOILER (SPOILER2 for USEMARKER2)
    if ((slot === 'WING_MIRROR' || (this.nfsmw && slot === 'SPOILER')) && level === 0) {
      return new Matrix4();
    }
    const names = NFSU2_PLACED_SLOTS[slot];
    const name =
      this.nfsmw && slot === 'SPOILER' && this.chosenPart(slot)?.marker2
        ? 'SPOILER2'
        : names[Math.min(group, names.length - 1)];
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
  private nfsu2WheelPlace(i: number): { width: number; edge: number; shape: NfsmwWheelShape } {
    const wheel = this.info.wheels[i];
    const rim = this.chosenPart(this.wheelSlot);
    if (this.nfsmw) {
      return this.nfsmwWheelPlace(i);
    }
    const width = (rim?.level ?? 0) > 0 ? wheel.width : NFSU_WHEEL_MESH_WIDTH;
    const wide = (this.chosenPart('WIDE_BODY')?.level ?? 0) > 0;
    return { width, edge: wide ? wheel.wide_body_outer_edge : wheel.outer_edge, shape: {} };
  }

  // NFSMW's wheel `i` (speed.exe 0x755800 / 0x74d780): the rim mesh's own size (its bounding box: width across,
  // radius half its length), the body kit's track and tyre width scale, the attributes' radius, the camber
  private nfsmwWheelPlace(i: number): { width: number; edge: number; shape: NfsmwWheelShape } {
    const wheel = this.info.wheels[i];
    const rig = this.info.wheel_rig;
    const rear = i >= 2 ? 1 : 0;
    const kit = this.chosenPart('BODY')?.kit ?? 0;
    const { width: meshWidth, radius: meshRadius } = this.wheelMeshSize();
    const kitScale = rig?.kit_width_scales[kit]?.[rear] ?? 1;
    const widthScale = kitScale * wheel.width > 0 ? (kitScale * wheel.width) / meshWidth : 1;
    const track = ((rear ? rig?.rear_track_mm : rig?.front_track_mm)?.[kit] ?? 0) / 1000;
    const camber = rig?.camber[rear] ?? 0;
    return {
      width: widthScale * meshWidth,
      edge: wheel.outer_edge + Math.sign(wheel.outer_edge) * track,
      shape: {
        meshWidth,
        radiusScale: wheel.radius / meshRadius,
        camber: (7 * camber * Math.PI) / 180,
        drop: 0.03 * camber,
        mirrorLeft: rig?.mirror_left,
      },
    };
  }

  // the size of the wheel mesh drawn (level of detail A of the rims chosen; NFSMW's defaults 0.225 x 0.32)
  private wheelMeshSize(): { width: number; radius: number } {
    const name = this.chosenPart(this.wheelSlot)?.meshes[0];
    // the GLB splits a mesh by material (rim, tyre, tread, a valve...): the mesh's size is all its pieces' together
    const pieces = this.entries.filter(x => x.name === name).map(x => x.mesh);
    if (!pieces.length) {
      return { width: 0.225, radius: 0.32 };
    }
    const box = new Box3();
    for (const mesh of pieces) {
      // measured once per geometry (an edit of the model loads it again)
      if (!mesh.geometry.boundingBox) {
        mesh.geometry.computeBoundingBox();
      }
      box.union(mesh.geometry.boundingBox!);
    }
    return { width: box.max.y - box.min.y || 0.225, radius: (box.max.x - box.min.x) / 2 || 0.32 };
  }

  // a wheel's matrix lifted by its lift (setWheelLift), up the car's Z
  private lifted(matrix: Matrix4, i: number): Matrix4 {
    return this.wheelLifts[i] ? matrix.premultiply(new Matrix4().makeTranslation(0, 0, this.wheelLifts[i])) : matrix;
  }

  private placeWheel(mesh: Mesh) {
    this.place(
      mesh,
      this.info.wheels.map((wheel, i) => {
        const steering = i < 2 ? this._steeringAngle : 0;
        if (!this.nfsu2 && !this.nfsmw) {
          return this.lifted(nfsuWheelMatrix(wheel, i, this.spin, steering), i);
        }
        const { width, edge, shape } = this.nfsu2WheelPlace(i);
        return this.lifted(nfsu2WheelMatrix(wheel, i, width, edge, this.spin, steering, shape), i);
      }),
    );
  }

  // the brakes at the wheels, as deep inside them as the wheel mesh's MARKER_BRAKE (NFSU2, speed2.exe 0x620ae0: the
  // front brakes at all 4); NFSMW's front brakes at the front wheels, the rear ones at the rear, by the wheel mesh's
  // FRONT_BRAKE / REAR_BRAKE marker (speed.exe 0x74e160)
  private placeBrake(mesh: Mesh, slot: string) {
    const rim = this.chosenPart(this.wheelSlot)?.meshes[0];
    const depthOf = (name: string) => this.markers.find(m => m.name === name && m.mesh === rim)?.matrix[13];
    const depth = this.nfsmw
      ? (depthOf(slot) ?? depthOf('FRONT_BRAKE') ?? 0.1)
      : (depthOf('MARKER_BRAKE') ?? NFSU_WHEEL_MESH_WIDTH / 2);
    const wheels = this.info.wheels
      .map((wheel, i) => ({ wheel, i }))
      .filter(({ i }) => !this.nfsmw || (slot === 'FRONT_BRAKE') === i < 2);
    this.place(
      mesh,
      wheels.map(({ wheel, i }) => {
        const { width, edge, shape } = this.nfsu2WheelPlace(i);
        return this.lifted(nfsu2BrakeMatrix(wheel, i, width, edge, depth, i < 2 ? this._steeringAngle : 0, shape), i);
      }),
    );
  }

  // `shownOnly`: the meshes drawn (a mesh shown again is placed by refresh)
  private placeWheels(shownOnly = false) {
    if (this.info.wheels.length !== 4) {
      return;
    }
    for (const { mesh, name } of this.entries) {
      if (shownOnly && !mesh.visible && !this.reflectedMeshes.get(mesh)?.visible) {
        continue;
      }
      const slot = this.slotOfMesh(name);
      if (slot === this.wheelSlot) {
        this.placeWheel(mesh);
      } else if (slot === 'FRONT_BRAKE' || slot === 'REAR_BRAKE') {
        this.placeBrake(mesh, slot);
      }
    }
  }

  /**
   * The wheels (the shown ones and their brakes) rolled on by `speed` for `deltaMs` (at most 0.1 s); the flares and
   * particles change by their own clocks
   */
  update(deltaMs: number): void {
    const seconds = Math.min(deltaMs / 1000, 0.1);
    const radius = this.info.wheels[0]?.radius || 0.3;
    if (this._speed !== 0 && seconds > 0) {
      this.spin = (this.spin + (this._speed * seconds) / radius) % (2 * Math.PI);
      this.placeWheels(true);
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
    if (this.nfsmw) {
      this.shadeNfsmw(mesh, material, uniforms, object);
      return;
    }
    // NFSU2's car effect doubles the specular term (IDI_CAR_FX)
    const specular = this.nfsu2 ? '2.0' : '1.0';
    // the alpha test passes texel alpha above the game's reference (`nfsuGameRules`: NFSU 0xaa, NFSU2 0x5f, the car
    // effect's BLENDSTATE of speed2.exe 0x5bcc30)
    const alphaReference = nfsuGameRules(this.info.game).alphaReference.toFixed(1);
    material.onBeforeCompile = shader => {
      Object.assign(shader.uniforms, uniforms, this.sky, this.environmentUniforms);
      shader.uniforms['nfsuMapSrgb'] = nfsuMapSrgbUniform(material);
      shader.vertexShader = shader.vertexShader
        .replace(
          '#include <fog_pars_vertex>',
          `#include <fog_pars_vertex>
          ${NFSU_SKY_GLSL}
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
          ${NFSU_SKY_GLSL}
          ${NFSU_MAP_TEXEL_GLSL}
          uniform vec3 nfsuEnvmapMin;
          uniform vec3 nfsuEnvmapRange;
          uniform samplerCube nfsuEnvCube;
          uniform float nfsuHasEnvCube;
          varying vec4 vNfsuDiffuse;
          varying vec4 vNfsuSpecular;
          varying vec3 vNfsuReflect;`,
        )
        .replace(
          '#include <opaque_fragment>',
          `#include <opaque_fragment>
          {
            #ifdef USE_MAP
            vec4 texel = nfsuMapTexel( vMapUv );
            #else
            vec4 texel = vec4( 1.0 );
            #endif
            vec4 d = texel * vNfsuDiffuse;
            vec3 specular = vNfsuSpecular.rgb;
            // the game's environment map (a cube rendered at the camera or above the car, looked up by world directions:
            // speed2.exe's cube in the camera's axes looked up by the ray x WorldView is the same), else the sky
            vec3 env = nfsuHasEnvCube > 0.5
              ? sRGBTransferOETF( vec4( textureCube( nfsuEnvCube, normalize( vNfsuReflect ) ).rgb, 1.0 ) ).rgb
              : nfsuHasSky > 0.5
                ? sRGBTransferOETF( vec4( textureCube( nfsuCube, nfsuCubeMatrix * normalize( vNfsuReflect ) ).rgb, 1.0 ) ).rgb
                : vec3( 0.0 );
            env *= 2.0 * ( nfsuEnvmapMin + vNfsuSpecular.w * nfsuEnvmapRange );
            ${envmap === 'none' ? 'env = vec3( 0.0 );' : envmap === 'only' ? 'd = vec4( 0.0 ); specular = vec3( 0.0 );' : ''}
            vec3 rgb = 2.0 * d.rgb + 2.0 * d.a * ( ${specular} * specular + 2.0 * env );
            float a = clamp( 2.0 * d.a, 0.0, 1.0 );
            if ( ${object.alpha_test ? '1' : '0'} == 1 && floor( texel.a * 255.0 + 0.5 ) <= ${alphaReference} ) {
              discard;
            }
            gl_FragColor = vec4( sRGBTransferEOTF( vec4( clamp( rgb, 0.0, 1.0 ), 1.0 ) ).rgb, ${
              object.blend === 'none' ? '1.0' : 'a'
            } );
          }`,
        );
    };
    material.customProgramCacheKey = () =>
      `nfsu-car-${envmap}-${object.alpha_test ? `test${alphaReference}` : 'none'}-${object.blend === 'none' ? 'opaque' : 'blend'}-${specular}`;
    material.needsUpdate = true;
    const previous = mesh.onBeforeRender;
    mesh.onBeforeRender = (renderer, scene, camera, ...rest) => {
      previous.call(mesh, renderer, scene, camera, ...rest);
      this.updateScene(scene);
    };
  }

  /**
   * NFSMW's car effect (IDI_CAR_FX, speed.exe 0x6c76e0) as the player's view draws the car at the highest settings: a
   * shader technique of a shadow level (shader 3, ps_2_x; 0x6e0ab0 gives the car's draw entries in the player view a
   * level >= 1 within 400 m when shadows are on, 0x6e0200 sets the effect's technique of that level; technique 0, the
   * ps_1_1 one with 2 (N.H)^8 and the env term x 1, only in the other views and with shadows off). 3 directional lights
   * (the front end's rig, `NFSMW_LIGHTS`); per vertex (vs_1_1, its colour outputs saturated) ao = clamp(2 x the vertex
   * colour's red), D = DiffuseMin + N.V x DiffuseRange, oD0 = (ao x light x D.rgb, D.a), S = ao x (SpecularMin +
   * (N.V)^SP x SpecularRange), E = ao x (EnvmapMin + (N.V)^EP x EnvmapRange) (red), oD1 = (S, E); per pixel
   * (tex x oD0 + 2 (R_L.V)^16 x D.a x S) x shadow + 0.5 x env x E x D.a (R_L the first light reflected about N; shadow
   * 1: no car shadow map here), alpha tex.a x D.a; env the world's environment map (`setEnvironmentMap`: 0.95 m above
   * the car), else the scene's sky
   */
  private shadeNfsmw(mesh: Mesh, material: MeshBasicMaterial, uniforms: LightUniforms, object: NfsuCarObject) {
    const occlusion = !!mesh.geometry.getAttribute('color');
    material.vertexColors = occlusion;
    const lights = this.nfsmwLights;
    // the render flag 0x100 without 0x80 with the environment map on (EnableEnvMap, the game's highest): diffuse and
    // specular 0 (speed.exe 0x6c76e0); no flag test for the environment term itself (every material gets it)
    const envOnly = object.envmap === 'only';
    material.onBeforeCompile = shader => {
      Object.assign(shader.uniforms, uniforms, this.sky, lights, this.environmentUniforms);
      shader.uniforms['nfsuMapSrgb'] = nfsuMapSrgbUniform(material);
      shader.vertexShader = shader.vertexShader
        .replace(
          '#include <fog_pars_vertex>',
          `#include <fog_pars_vertex>
          uniform vec4 nfsuDiffuseMin;
          uniform vec4 nfsuDiffuseRange;
          uniform vec3 nfsuSpecularMin;
          uniform vec3 nfsuSpecularRange;
          uniform float nfsuSpecularPower;
          uniform float nfsuEnvmapPower;
          uniform vec3 nfsmwLightDirections[ 3 ];
          uniform vec3 nfsmwLightColors[ 3 ];
          uniform vec3 nfsuEnvmapMin;
          uniform vec3 nfsuEnvmapRange;
          varying vec4 vNfsuDiffuse;
          varying vec4 vNfsuSpecular;
          varying vec3 vNfsuReflect;
          varying vec3 vNfsmwNormal;
          varying vec3 vNfsmwView;
          // the sRGB encoding of a linear value (the vertex colour's byte)
          float nfsmwSrgb( float c ) {
            return c <= 0.0031308 ? 12.92 * c : 1.055 * pow( c, 1.0 / 2.4 ) - 0.055;
          }`,
        )
        .replace(
          '#include <fog_vertex>',
          `#include <fog_vertex>
          {
            vec3 world = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;
            vec3 n = normalize( transpose( inverse( mat3( modelMatrix ) ) ) * objectNormal );
            vec3 v = normalize( cameraPosition - world );
            float vdotn = max( 0.01, dot( v, n ) );
            float ao = 1.0;
            #if defined( USE_COLOR ) || defined( USE_COLOR_ALPHA )
            ao = clamp( 2.0 * nfsmwSrgb( vColor.r ), 0.0, 1.0 );
            #endif
            vec3 light = vec3( 0.0 );
            for ( int k = 0; k < 3; k++ ) {
              light += clamp( dot( n, nfsmwLightDirections[ k ] ) + 0.1, 0.0, 1.0 ) * nfsmwLightColors[ k ];
            }
            vec4 diffuse = nfsuDiffuseMin + vdotn * nfsuDiffuseRange;
            // oD0 and oD1, saturated as vs_1_1's colour outputs are
            vNfsuDiffuse = clamp( vec4( ao * light * diffuse.rgb, diffuse.a ), 0.0, 1.0 );
            vNfsuSpecular = clamp(
              vec4(
                ao * ( nfsuSpecularMin + pow( vdotn, nfsuSpecularPower ) * nfsuSpecularRange ),
                ao * ( nfsuEnvmapMin.x + pow( vdotn, nfsuEnvmapPower ) * nfsuEnvmapRange.x )
              ),
              0.0,
              1.0
            );
            vNfsuReflect = 2.0 * vdotn * n - v;
            vNfsmwNormal = n;
            vNfsmwView = v;
          }`,
        );
      shader.fragmentShader = shader.fragmentShader
        .replace(
          '#include <fog_pars_fragment>',
          `#include <fog_pars_fragment>
          ${NFSU_SKY_GLSL}
          ${NFSU_MAP_TEXEL_GLSL}
          uniform samplerCube nfsuEnvCube;
          uniform float nfsuHasEnvCube;
          uniform vec3 nfsmwLightDirections[ 3 ];
          varying vec4 vNfsuDiffuse;
          varying vec4 vNfsuSpecular;
          varying vec3 vNfsuReflect;
          varying vec3 vNfsmwNormal;
          varying vec3 vNfsmwView;`,
        )
        .replace(
          '#include <opaque_fragment>',
          `#include <opaque_fragment>
          {
            #ifdef USE_MAP
            vec4 texel = nfsuMapTexel( vMapUv );
            #else
            vec4 texel = vec4( 1.0 );
            #endif
            // the interpolated normal and view vector as they come (ps_2_x: not normalized again)
            vec3 n = vNfsmwNormal;
            vec3 l = nfsmwLightDirections[ 0 ];
            float rv = clamp( dot( 2.0 * dot( n, l ) * n - l, vNfsmwView ), 0.0, 1.0 );
            float da = vNfsuDiffuse.a;
            vec3 specular = 2.0 * pow( rv, 16.0 ) * da * vNfsuSpecular.rgb;
            // the game's environment map (the world's cube 0.95 m above the car, looked up by world directions:
            // speed.exe's cube in the camera's axes looked up by the ray x WorldView is the same), else the sky
            vec3 env = nfsuHasEnvCube > 0.5
              ? sRGBTransferOETF( vec4( textureCube( nfsuEnvCube, normalize( vNfsuReflect ) ).rgb, 1.0 ) ).rgb
              : nfsuHasSky > 0.5
                ? sRGBTransferOETF( vec4( textureCube( nfsuCube, nfsuCubeMatrix * normalize( vNfsuReflect ) ).rgb, 1.0 ) ).rgb
                : vec3( 0.0 );
            env *= 0.5 * vNfsuSpecular.w * da;
            vec3 diffuse = texel.rgb * vNfsuDiffuse.rgb;
            ${envOnly ? 'diffuse = vec3( 0.0 ); specular = vec3( 0.0 );' : ''}
            vec3 rgb = diffuse + specular + env;
            float a = clamp( texel.a * da, 0.0, 1.0 );
            if ( ${object.alpha_test ? '1' : '0'} == 1 && floor( texel.a * 255.0 + 0.5 ) <= 95.0 ) {
              discard;
            }
            gl_FragColor = vec4( sRGBTransferEOTF( vec4( clamp( rgb, 0.0, 1.0 ), 1.0 ) ).rgb, ${
              object.blend === 'none' ? '1.0' : 'a'
            } );
          }`,
        );
    };
    material.customProgramCacheKey = () =>
      `nfsmw-car-${object.alpha_test ? 'test' : 'none'}-${object.blend === 'none' ? 'opaque' : 'blend'}-${occlusion}-${envOnly ? 'envonly' : 'all'}`;
    material.needsUpdate = true;
    const previous = mesh.onBeforeRender;
    mesh.onBeforeRender = (renderer, scene, camera, ...rest) => {
      previous.call(mesh, renderer, scene, camera, ...rest);
      this.updateScene(scene);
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
    }
    // NFSU2 / NFSMW: the windshields take the window tint's light material (speed.exe 0x501640)
    if ((this.nfsu2 || this.nfsmw) && own === 'WINDSHIELD') {
      return this.windshieldUniforms;
    }
    if (own === 'CARSKIN') {
      return this.paintUniforms;
    }
    const uniforms = lightUniforms();
    setLightUniforms(uniforms, this.lightMaterials[own]);
    return uniforms;
  }

  private updateScene(scene: Scene) {
    updateNfsuSky(this.sky, scene);
    const environment = this.environmentMap?.texture.value ?? null;
    this.environmentUniforms.nfsuEnvCube.value = environment;
    this.environmentUniforms.nfsuHasEnvCube.value = environment ? 1 : 0;
    if (this.nfsmw) {
      // the car's light rig turned with the car into the world
      this.root.updateWorldMatrix(true, false);
      NFSMW_LIGHTS.forEach(({ direction }, k) =>
        this.nfsmwLights.nfsmwLightDirections.value[k].fromArray(direction).transformDirection(this.root.matrixWorld),
      );
    }
  }

  private texture(name: string): Texture {
    const texture = this.textureLoader.load(`${this.baseUrl}${NFSU_CAR_ASSETS}/${name}.png`);
    texture.colorSpace = SRGBColorSpace;
    this.textures.push(texture);
    return texture;
  }

  /** The flares of the head and brake light markers of the light meshes of level A */
  private setupFlares() {
    const geometry = flareQuadGeometry();
    this.flareGeometry = geometry;
    const textures = new Map<string, Texture>();
    const camera = new Vector3();
    const toCamera = new Vector3();
    const direction = new Vector3();
    const position = new Vector3();
    this.info.markers.forEach((marker, index) => {
      const kind = marker.name.endsWith('_HEADLIGHT')
        ? 'headlight'
        : marker.name.endsWith('_BRAKELIGHT')
          ? 'brakelight'
          : marker.name.endsWith('_REVERSE')
            ? 'reverse'
            : (NFSMW_COP_LIGHTS[marker.name] ?? null);
      const slot = marker.mesh ? this.slotOfMesh(marker.mesh) : null;
      // NFSU2 (speed2.exe 0x6204d0) / NFSMW (speed.exe 0x74df10): the light markers of every slot's meshes of level A
      const slotted = this.nfsu2 || this.nfsmw || slot === 'HEADLIGHT' || slot === 'BRAKELIGHT' || slot === 'BODY';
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
        // NFSU2's brake light glow (the layer 0x7f3a88) in the road reflection: 0x61ae90 sets its offset to 0.34 m for
        // the views 4 and 5, 0.2 (0x7f3a20) for the others
        const reflectedOffset =
          this.nfsu2 && kind === 'brakelight' && k === 0 ? NFSU2_REFLECTED_BRAKE_GLOW_OFFSET : (layer.offset ?? 0);
        // drawn for a root matrix: the car's, or its reflection's (`createReflectionFlares`: Speed1.exe 0x56d8d0,
        // speed2.exe 0x61ae90 with the reflection flag, the marker mirrored with the car)
        const draw = (target: Mesh, view: Camera, rootMatrix: Matrix4, reflected = false) => {
          const intensity = this.isMeshShown(marker.mesh!) ? this.flareIntensity(marker.name, index) : 0;
          position.set(marker.matrix[12], marker.matrix[13], marker.matrix[14]).applyMatrix4(rootMatrix);
          camera.setFromMatrixPosition(view.matrixWorld);
          toCamera.subVectors(camera, position).normalize();
          direction.set(marker.matrix[8], marker.matrix[9], marker.matrix[10]).transformDirection(rootMatrix);
          const { size, color } = nfsuFlareLayer(
            layer,
            intensity,
            toCamera.dot(direction),
            (viewDepth(view, position) * 2 * halfWidthTan(view)) / NFSU_SCREEN_WIDTH,
            this._bulb?.color ?? this.info.no_bulb_color ?? null,
            NFSU_FLARE_EFFECT[this.info.game] ?? 1,
          );
          // moved to the camera (Speed1.exe 0x5443f0, speed2.exe 0x490920)
          position.addScaledVector(toCamera, reflected ? reflectedOffset : (layer.offset ?? 0));
          const targetMaterial = target.material as MeshBasicMaterial;
          targetMaterial.opacity = size > 0 ? color[3] : 0;
          // the game's colour as the screen shows it
          targetMaterial.color.setRGB(color[0], color[1], color[2], SRGBColorSpace);
          faceCamera(target.matrixWorld, view, size / 2, toCamera, position);
        };
        this.flareDraws.set(mesh, draw);
        mesh.onBeforeRender = (renderer, scene, view) => {
          this.root.updateWorldMatrix(true, false);
          draw(mesh, view, this.root.matrixWorld);
        };
        this.root.add(mesh);
        this.flares.push(mesh);
        if (this.nfsmw && kind === 'brakelight') {
          this.addTrailFlares(mesh, draw);
        }
      });
    });
  }

  /**
   * NFSMW's nitrous light trail of a brake light flare (speed.exe 0x744e20, the player views, not the reflection): while
   * the nitrous is on (render info +0x117c) and the car moves faster than 0.2 m/s, CarRenderInfo::RenderFlaresOnCar
   * 0x742950 again with the headlights off (flags 8) for the type 1 flares only (mode 2: the brake lights, their own
   * intensities) at 8 points along each of 3 segments between the car's matrices of this frame and the two before
   * (`NFSMW_TRAIL_SEGMENTS`), each point i / 8 of the way with the matrix of its segment's start: a streak of tail
   * light glows behind the car
   */
  private addTrailFlares(
    flare: Mesh,
    draw: (target: Mesh, view: Camera, rootMatrix: Matrix4, reflected?: boolean) => void,
  ) {
    const rootMatrix = new Matrix4();
    const from = new Vector3();
    const to = new Vector3();
    NFSMW_TRAIL_SEGMENTS.forEach(([start, end]) => {
      for (let i = 1; i <= NFSMW_TRAIL_POINTS; i++) {
        const material = (flare.material as MeshBasicMaterial).clone();
        this.materials.push(material);
        const mesh = new Mesh(flare.geometry, material);
        mesh.name = `${flare.name}_trail`;
        mesh.matrixAutoUpdate = false;
        mesh.frustumCulled = false;
        mesh.renderOrder = flare.renderOrder;
        mesh.visible = false;
        mesh.onBeforeRender = (renderer, scene, view) => {
          const matrices = this.trailMatrices;
          if (!matrices) {
            material.opacity = 0;
            return;
          }
          from.setFromMatrixPosition(matrices[start]);
          to.setFromMatrixPosition(matrices[end]);
          rootMatrix.copy(matrices[start]).setPosition(from.lerp(to, i / NFSMW_TRAIL_POINTS));
          draw(mesh, view, rootMatrix);
        };
        this.root.add(mesh);
        this.trailFlares.push(mesh);
      }
    });
  }

  // NFSMW: this frame's car matrix into the trail's history (0x744e20 keeps the last 3 frames'), the trail's matrices
  // while the nitrous is on and the car moves; its flares shown from the next frame
  private updateTrail(now: number) {
    if (!this.trailFlares.length) {
      return;
    }
    const samples = this.trailSamples;
    samples.push({ time: now, matrix: this.root.matrixWorld.clone() });
    const oldest = now - 2 * NFSMW_TRAIL_FRAME_MS;
    while (samples.length > 2 && samples[1].time <= oldest) {
      samples.shift();
    }
    const shown = this._nitrous && Math.abs(this._speed) > NFSMW_TRAIL_SPEED;
    this.trailMatrices = shown ? [0, 1, 2].map(k => this.trailMatrixAt(now - k * NFSMW_TRAIL_FRAME_MS)) : null;
    this.trailFlares.forEach(mesh => (mesh.visible = shown));
  }

  // the car's world matrix at `time` (ms) of the history: its positions interpolated, its rotations slerped; the
  // oldest before the history
  private trailMatrixAt(time: number): Matrix4 {
    const samples = this.trailSamples;
    let i = samples.length - 1;
    while (i > 0 && samples[i].time > time) {
      i--;
    }
    const a = samples[i];
    const b = samples[i + 1];
    if (!b || a.time >= time || b.time <= a.time) {
      return a.matrix.clone();
    }
    const f = (time - a.time) / (b.time - a.time);
    const [pa, qa, sa] = [new Vector3(), new Quaternion(), new Vector3()];
    const [pb, qb, sb] = [new Vector3(), new Quaternion(), new Vector3()];
    a.matrix.decompose(pa, qa, sa);
    b.matrix.decompose(pb, qb, sb);
    return new Matrix4().compose(pa.lerp(pb, f), qa.slerp(qb, f), sa.lerp(sb, f));
  }

  // a flare's intensity (`nfsuFlareIntensity`); NFSU2: no centre brake light with an aftermarket spoiler on some cars
  private flareIntensity(marker: string, index: number): number {
    if (
      this.nfsu2 &&
      marker === 'CENTRE_BRAKELIGHT' &&
      NFSU2_SPOILER_CENTRE_BRAKELIGHT_OFF.includes(this.info.car) &&
      (this.chosenPart('SPOILER')?.level ?? 0) > 0
    ) {
      return 0;
    }
    if (this.nfsmw && (NFSMW_COP_LIGHTS[marker] || marker.endsWith('_HEADLIGHT'))) {
      const sirens = this.sirenIntensities();
      if (NFSMW_COP_LIGHTS[marker]) {
        return sirens.flares.get(index) ?? 0;
      }
      const wigwag =
        marker === 'LEFT_HEADLIGHT' ? sirens.wigwag[0] : marker === 'RIGHT_HEADLIGHT' ? sirens.wigwag[1] : 1;
      return nfsuFlareIntensity(marker, this._braking, this.info.game) * wigwag;
    }
    return nfsuFlareIntensity(marker, this._braking, this.info.game, this._reversing);
  }

  // NFSMW's siren intensities of this frame (`nfsmwSirenIntensities`), computed once per frame
  private sirenIntensities(): { flares: Map<number, number>; wigwag: [number, number] } {
    const time = performance.now() / 1000;
    if (!this.sirenFrame || Math.abs(this.sirenFrame.time - time) > 0.001) {
      this.sirenFrame = { time, ...nfsmwSirenIntensities(this.info.markers, time + this.sirenPhase, this._sirens) };
    }
    return this.sirenFrame;
  }

  /** NFSMW: whether the car has reverse lights / cop lights (sirens) */
  get hasReverseLights(): boolean {
    return this.info.markers.some(x => x.name.endsWith('_REVERSE'));
  }

  get hasSiren(): boolean {
    return this.info.markers.some(x => NFSMW_COP_LIGHTS[x.name] && x.name !== 'COPLIGHTORANGE');
  }

  get reverseLightsOn(): boolean {
    return this._reversing;
  }

  set reverseLightsOn(value: boolean) {
    this._reversing = value;
  }

  get sirenActive(): boolean {
    return this._sirens;
  }

  set sirenActive(value: boolean) {
    this._sirens = value;
  }

  /** The headlights are always lit: the games have no switch */
  readonly hasHeadlights = false;
  headlightsOn = true;

  /** Lit by the scene's sky (the car effect's harmonics), not by a sun */
  sceneLighting: SceneSun | null = null;

  /** Damage zones (`info.damage_zones`) */
  get hasDamage(): boolean {
    return !!this.info.damage_zones?.length;
  }

  /** Whether the car has a nitrous effect: emitters of CARFX_NITRO, or NFSU2's NOS purge parts */
  get hasNitrous(): boolean {
    return !!this.info.effects?.['CARFX_NITRO']?.length || !!this.info.nos_purges?.length;
  }

  get nitrous(): boolean {
    return this._nitrous;
  }

  /**
   * The nitrous on: NFSU the flames at the exhausts and the blow-off smoke at the front axle (Speed1.exe 0x4286a0),
   * NFSU2 the flames from 5 mph on, below it the NOS purge part's smoke (speed2.exe 0x5f5730), NFSMW the flames and
   * glow of `fxcar_nos` at the exhausts (speed.exe 0x7561c0)
   */
  set nitrous(value: boolean) {
    this._nitrous = value;
  }

  get nosPurge(): NfsuCarNosPurge | null {
    return this._nosPurge;
  }

  /** NFSU2: the NOS purge part (null: none, no purge) */
  set nosPurge(value: NfsuCarNosPurge | null) {
    this._nosPurge = value;
  }

  get damage(): number {
    return this._damage;
  }

  /**
   * The car's damage (0..1, every zone the same): each zone's level, the window textures of the levels, the slots
   * the levels hide or show, the DAMAGE1 parts (NFSMW's cops); a zone reaching a new level fires its break effect once
   */
  set damage(value: number) {
    this._damage = value;
    const markers = new Set(this.info.markers.map(x => x.name));
    const windows = new Map<string, string>();
    let parts = false;
    for (const zone of this.info.damage_zones ?? []) {
      const present = !zone.marker || markers.has(zone.marker);
      const level = present ? zone.thresholds.filter(x => value >= x).length : 0;
      const before = this.zoneLevels.get(zone.name) ?? 0;
      this.zoneLevels.set(zone.name, level);
      if (level > before && zone.effect) {
        const emitters = this.info.effects?.[zone.effect] ?? [];
        this.particles.burst(emitters, kind => this.emitterPlaces(kind), NFSU_BREAK_AMOUNTS[level - 1], this.velocity);
      }
      Object.entries(zone.windows ?? {}).forEach(([slot, textures]) => windows.set(slot, textures[level]));
      for (const slot of zone.damaged_parts ?? []) {
        this.choice.set(slot, level >= 1 ? 1 : 0);
        parts = true;
      }
    }
    this.showWindows(windows);
    if (parts || this.info.damage_zones?.some(x => x.hides || x.shows)) {
      this.refresh();
    }
  }

  // the window slots' objects (`<mesh>__<slot>...`) drawn with the textures of their damage levels
  private showWindows(windows: Map<string, string>) {
    for (const { mesh } of this.entries) {
      const slot = mesh.name.split('__')[1];
      const texture = slot !== undefined ? windows.get(slot) : undefined;
      const material = mesh.material as MeshBasicMaterial;
      if (texture === undefined || !material.map) {
        continue;
      }
      material.userData['nfsuWindow'] ??= material.map;
      if (texture === slot) {
        material.map = material.userData['nfsuWindow'];
      } else {
        if (!this.windowTextures.has(texture)) {
          this.windowTextures.set(texture, this.texture(texture));
        }
        material.map = this.windowTextures.get(texture)!;
      }
    }
  }

  // the car's velocity in its own axes (forward X), by the wheels' speed
  private get velocity(): Vector3 {
    return new Vector3(this._speed, 0, 0);
  }

  // the places of a position list (Speed1.exe 0x56a130, speed2.exe 0x638190 / 0x634800, speed.exe 0x750610): the
  // markers of the meshes drawn (level of detail A), the front axle, the NOS purge nozzles
  private emitterPlaces(kind: number): NfsuEmitterPlace[] {
    const wheels = this.info.wheels;
    if (kind === 1) {
      return wheels.length >= 2
        ? [
            {
              position: new Vector3()
                .fromArray(wheels[0].position)
                .add(new Vector3().fromArray(wheels[1].position))
                .multiplyScalar(0.5),
            },
          ]
        : [];
    }
    const markerPlaces = (names: string[], filter: (marker: NfsuCarMarker) => boolean = () => true) =>
      this.markers
        .filter(m => names.includes(m.name) && m.mesh?.endsWith('_A') && this.isMeshShown(m.mesh) && filter(m))
        .map(m => {
          const axes = new Matrix4().fromArray(m.matrix);
          return { position: new Vector3().setFromMatrixPosition(axes), axes };
        });
    const purge = this._nosPurge;
    if (kind === 28) {
      // the hood nozzles at the BASE model's markers, the right one mirrored
      const base = (m: NfsuCarMarker) => this.slotOfMesh(m.mesh ?? '') === 'BASE';
      return [
        ...(purge?.nozzles.hood_left ? markerPlaces(['NOS_PURGE_LEFT'], base) : []),
        ...(purge?.nozzles.hood_right
          ? markerPlaces(['NOS_PURGE_RIGHT'], base).map(x => ({ ...x, mirrorY: true }))
          : []),
      ];
    }
    if (kind === 29) {
      // the wheel nozzles at the front edges of the front tyres, at their centres' height, the left one mirrored
      const edge = (wheel: NfsuCarWheel) =>
        new Vector3().fromArray(wheel.position).add(new Vector3(wheel.radius, 0, 0));
      return wheels.length < 2
        ? []
        : [
            ...(purge?.nozzles.wheel_left ? [{ position: edge(wheels[0]), mirrorY: true }] : []),
            ...(purge?.nozzles.wheel_right ? [{ position: edge(wheels[1]) }] : []),
          ];
    }
    return markerPlaces(NFSU_EMITTER_MARKERS[kind] ?? []);
  }

  // the effects fired this frame while the nitrous is on
  private nitrousSources(): NfsuParticleSource[] {
    if (!this._nitrous) {
      return [];
    }
    const places = (kind: number) => this.emitterPlaces(kind);
    const effects = this.info.effects ?? {};
    const source = (emitters: NfsuCarEmitter[] | undefined) => ({ emitters: emitters ?? [], places, intensity: 1 });
    if (this.nfsu2 && Math.abs(this._speed) < NFSU2_FLAME_SPEED) {
      // standing: the purge, the hood nozzles then the wheel ones
      return this._nosPurge ? [source(this._nosPurge.hood), source(this._nosPurge.wheel)] : [];
    }
    return [
      source(effects['CARFX_NITRO']),
      ...(this.nfsu2 || this.nfsmw ? [] : [source(effects['CARFX_NOS_BLOWOFF'])]),
    ];
  }

  // once per frame (the driver mesh's draw): fires the nitrous, moves the particles, builds their quads
  private tickParticles(camera: Camera, renderer?: { getDrawingBufferSize(target: Vector2): Vector2 }) {
    if (this._lod === 'game' && renderer) {
      this.root.updateWorldMatrix(true, false);
      const height = renderer.getDrawingBufferSize(new Vector2()).y;
      const level = NfsuCarMeshController.gameLod(
        new Vector3().setFromMatrixPosition(this.root.matrixWorld),
        camera,
        height,
      );
      // the meshes of the level drawn from the next frame (their visibility is decided before this one's draws)
      if (level !== this.gameLod) {
        this.gameLod = level;
        this.refresh();
      }
    }
    const now = performance.now();
    const seconds = Math.min((now - this.lastParticleTick) / 1000, 0.1);
    if (seconds <= 0.0005) {
      this.particles.draw(camera, this.root);
      return;
    }
    this.lastParticleTick = now;
    this.particles.tick(seconds, this.velocity, this.nitrousSources());
    this.root.updateWorldMatrix(true, false);
    this.updateTrail(now);
    this.particles.draw(camera, this.root);
  }

  dispose() {
    this.reflection?.removeFromParent();
    this.reflectionFlares?.removeFromParent();
    this.particles.dispose();
    this.particleDriver.geometry.dispose();
    this.flares.forEach(x => x.removeFromParent());
    this.trailFlares.forEach(x => x.removeFromParent());
    this.copies.forEach(copies => copies.forEach(x => x.removeFromParent()));
    this.flareGeometry?.dispose();
    this.materials.forEach(x => x.dispose());
    this.textures.forEach(x => x.dispose());
  }
}
