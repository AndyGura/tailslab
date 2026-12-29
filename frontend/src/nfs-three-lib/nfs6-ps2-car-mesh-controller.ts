import {
  AdditiveBlending,
  BufferGeometry,
  DoubleSide,
  Material,
  Matrix3,
  Mesh,
  MeshBasicMaterial,
  NormalBlending,
  Object3D,
  RepeatWrapping,
  Scene,
  SRGBColorSpace,
  Texture,
  Vector2,
  Vector3,
  Vector4,
} from 'three';
import { AssetTextureLoader } from './asset-texture-loader';
import { SCENE_SKY_MEAN_GLSL, SceneSun, sceneSkyCube } from './scene-sky';
import { CarMeshController } from './car-mesh-controller';
import { faceCamera, flareQuadGeometry, halfWidthTan, viewDepth } from './flare-quad';
import { TextureAnimation, TextureAnimationFrames } from './texture-animation';

/** A paint of the car: "skins.json" of the TailsLab export */
export type Nfs6Ps2CarSkin = {
  name: string;
  label: string;
  texture: string;
  texture_b?: string;
  // the game's paint name, e.g. "Guards Red"
  paint_name?: string;
  // the lighting material of the paint, for the objects with lighting material "CARSKIN"
  lighting_material?: string;
};

/** GS settings of a material's texture ("textures" of car.json) */
export type Nfs6Ps2TextureSettings = {
  // GS ALPHA A, B, C, D: 0x0a opaque, 0x44 alpha blended, 0x48 added by alpha
  alpha_blend: number;
  // the lit vertex colours shade the environment map pass (car paints)
  vertex_lit_env: boolean;
  // texels with alpha below 0x30 (texture alpha * vertex alpha / 0x80) are not drawn
  alpha_test: boolean;
  repeat: [boolean, boolean];
  // an animated texture (TextureAnimPack): frames per second, the materials of the frames from this one on
  animation?: TextureAnimation;
};

/** "car.json" of the TailsLab export: wheels (X right, Y forward, Z up) and light textures by state, lighting */
export type Nfs6Ps2CarInfo = {
  model: string;
  car_type: string | null;
  wheels: { name: string; position: [number, number, number]; radius: number }[];
  lights: { [light: string]: { off?: string; on?: string; damaged?: string } };
  textures?: { [material: string]: Nfs6Ps2TextureSettings };
  // lighting of every object: its lighting material ("CARSKIN": the paint's) and VU1 flags (0x80 lit, 0x100 env)
  meshes?: { [name: string]: { lighting_material: string | null; vu_flags: number } };
  // the 4 VU1 vectors (16 floats) of every lighting material, front end and race sets
  lighting_materials?: { [name: string]: { frontend: number[]; race: number[] } };
  // the light flares at the model's position markers, their texture (GLOBALB's HEADLIGHTFLAREINNER)
  flares?: Nfs6Ps2CarFlare[];
  flare_texture?: string | null;
};

/** The light a flare shows ("light" of car.json "flares", by its position marker's name hash) */
export type Nfs6Ps2FlareLight =
  | 'headlight_left'
  | 'headlight_right'
  | 'brakelight_left'
  | 'brakelight_right'
  | 'brakelight_centre'
  | 'reverse_left'
  | 'reverse_right'
  | 'siren_red'
  | 'siren_blue'
  | 'siren_white'
  | 'siren_headlight_left'
  | 'siren_headlight_right';

/**
 * A light flare (CarRenderInfo::CreateCarLightFlares SLUS_203.62 0x120360): its position marker (the index of the
 * model's markers, the id of its dummy), light, flare type (NFS6_PS2_FLARE_TYPES), position and the direction it is the
 * brightest seen from (X right, Y forward, Z up)
 */
export type Nfs6Ps2CarFlare = {
  marker?: number;
  light: Nfs6Ps2FlareLight;
  type: number;
  position: [number, number, number];
  direction: [number, number, number];
};

/**
 * eLightFlareParams (SLUS_203.62 0x2d6080.., 15 floats; RenderSingleFlare 0x116118): the size (PS2 screen pixels) and
 * colour (RGBA 0..255, alpha 128 = 1) at the strengths 0 and 1, the power of the view angle's cosine, how far it is
 * drawn towards the camera (m), the bounds of the metres per pixel it is scaled by, its texture (always 0:
 * HEADLIGHTFLAREINNER, eLightUpdateTextures 0x116488)
 */
export type Nfs6Ps2FlareParams = {
  size: [number, number];
  color: [[number, number, number, number], [number, number, number, number]];
  power: number;
  offset: number;
  scale: [number, number];
};

const FLARE_HEADLIGHT_GLOW: Nfs6Ps2FlareParams = {
  size: [0, 64],
  color: [
    [0, 0, 0, 0],
    [100, 120, 170, 80],
  ],
  power: 1.45,
  offset: 0.8,
  scale: [0.01, 0.015],
};
const FLARE_HEADLIGHT_CORE: Nfs6Ps2FlareParams = {
  size: [28, 28],
  color: [
    [0, 0, 0, 0],
    [100, 120, 140, 20],
  ],
  power: 3,
  offset: 0.8,
  scale: [0.01, 0.015],
};
const flareParams = (
  size: [number, number],
  color0: [number, number, number, number],
  color1: [number, number, number, number],
  offset: number,
  scale: [number, number],
  power = 1,
): Nfs6Ps2FlareParams => ({ size, color: [color0, color1], power, offset, scale });

/** The flare types (the table 0x2d62d8: the params of the two layers drawn, the second one of the headlights only) */
export const NFS6_PS2_FLARE_TYPES: Nfs6Ps2FlareParams[][] = [
  [FLARE_HEADLIGHT_GLOW, FLARE_HEADLIGHT_CORE],
  [flareParams([20, 30], [0, 0, 0, 0], [128, 0, 0, 80], 0.2, [0.01, 0.02])],
  [flareParams([20, 20], [0, 0, 0, 0], [255, 255, 255, 128], 0.2, [0.005, 0.01], 1.2)],
  [flareParams([20, 20], [0, 0, 0, 0], [128, 128, 128, 128], 0.2, [0.005, 0.01])],
  [flareParams([30, 40], [128, 64, 64, 48], [128, 64, 64, 128], 1, [0.01, 0.02])],
  [flareParams([30, 40], [64, 64, 128, 48], [64, 64, 128, 128], 1, [0.01, 0.02])],
  [flareParams([30, 40], [128, 128, 128, 32], [128, 128, 128, 128], 1, [0.01, 0.02])],
  [FLARE_HEADLIGHT_GLOW, FLARE_HEADLIGHT_CORE],
  [FLARE_HEADLIGHT_GLOW, FLARE_HEADLIGHT_CORE],
];

/** The PS2 screen's width in pixels (0x32f6dc): a view's pixels per metre at 1 m are its half / tan(fov / 2), CalculateH 0x104448 */
export const NFS6_PS2_SCREEN_WIDTH = 512;

/**
 * The siren lights by the frame counter (CarModel_Draw 0x120ef8, 60 frames a second): in a pursuit (car +0x808 = 1)
 * a 16-step pattern of 2 frames a step, the player's police car switched on with the horn button (2) an 8-step pattern
 * of 1 frame; the headlights flashing in turn with either (the left one in the first 8 frames of 16)
 */
export const NFS6_PS2_SIREN_PATTERNS: { [mode: number]: { [light: string]: number[] } } = {
  1: {
    siren_red: [1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0],
    siren_blue: [0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1, 1],
    siren_white: [0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 0],
  },
  2: {
    siren_red: [1, 1, 1, 1, 0, 0, 0, 0],
    siren_blue: [0, 0, 1, 1, 1, 1, 0, 0],
    siren_white: [1, 1, 1, 1, 0, 0, 0, 0],
  },
};
const NFS6_PS2_WIG_WAG = [1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0];

/**
 * The texture slots of the lights (the export's materials, Nfs6Ps2CarSerializer) and the light of car.json "lights"
 * whose textures they take: each side switched apart (UpdateLightStateTextures 0x120130)
 */
export const NFS6_PS2_LIGHT_SLOTS: { [material: string]: string } = {
  headlight_left: 'headlight',
  headlight_right: 'headlight',
  brakelight_left: 'brakelight',
  brakelight_right: 'brakelight',
};

/** The state of the car's lights that CarModel_Draw (0x120ef8) draws the flares by */
export type Nfs6Ps2CarLights = {
  // the headlights switched on (car +0x834; a traffic car's are on without it, the flag flashes them off)
  headlights: boolean;
  // a race at night (the track's time of day 2..4, DAT_00330330 +0x44): the headlights at 0.75 of their strength but
  // a traffic car's
  night: boolean;
  // a traffic car (driver type 3): its tail lights at 0.7 of the brake lights' strength
  traffic: boolean;
  braking: boolean;
  reversing: boolean;
  // the siren: 0 off, 1 in a pursuit, 2 the player's police car (NFS6_PS2_SIREN_PATTERNS)
  siren: number;
};

/**
 * The strength (0..1) a flare's light is drawn at (CarModel_Draw 0x120ef8; broken lights not done): the headlights
 * 0.75 at night (not a traffic car) + 1 switched on, the brake lights 0.7 for a traffic car + 1 braking (the brake
 * x 16 past 0.05), the reverse lights in reverse gear, the siren lights and flashing headlights by the frame counter
 * `frame` with the siren on (NFS6_PS2_SIREN_PATTERNS); at most 1
 */
export const nfs6Ps2FlareStrength = (light: Nfs6Ps2FlareLight, lights: Nfs6Ps2CarLights, frame: number): number => {
  let strength = 0;
  if (light === 'headlight_left' || light === 'headlight_right') {
    strength = (lights.night && !lights.traffic ? 0.75 : 0) + (lights.headlights ? 1 : 0);
  } else if (light.startsWith('brakelight_')) {
    strength = (lights.traffic ? 0.7 : 0) + (lights.braking ? 1 : 0);
  } else if (light.startsWith('reverse_')) {
    strength = lights.reversing ? 1 : 0;
  } else if (lights.siren) {
    if (light === 'siren_headlight_left' || light === 'siren_headlight_right') {
      strength = (NFS6_PS2_WIG_WAG[frame & 15] !== 0) === (light === 'siren_headlight_left') ? 1 : 0;
    } else {
      const pattern = NFS6_PS2_SIREN_PATTERNS[lights.siren === 2 ? 2 : 1][light];
      strength = pattern?.[(lights.siren === 2 ? frame : frame >> 1) & (pattern.length - 1)] ? 1 : 0;
    }
  }
  return Math.min(strength, 1);
};

/**
 * Which light slots (NFS6_PS2_LIGHT_SLOTS) show their "on" texture (UpdateLightStateTextures 0x120130, the frame counter
 * `frame`): both headlights switched on or at night (a traffic car's too), else with the siren the left one in the
 * first 8 frames of 16 and the right one in the others (table 0x2e01e8, as the flashing flares); both brake lights
 * while braking
 */
export const nfs6Ps2LightSlotsOn = (lights: Nfs6Ps2CarLights, frame: number): { [material: string]: boolean } => {
  const head = lights.headlights || lights.night;
  const left = NFS6_PS2_WIG_WAG[frame & 15] !== 0;
  return {
    headlight_left: head || (lights.siren !== 0 && left),
    headlight_right: head || (lights.siren !== 0 && !left),
    brakelight_left: lights.braking,
    brakelight_right: lights.braking,
  };
};

/**
 * x to the power p as RenderSingleFlare computes it (0x116118): nfs6Ps2Pow with the bias float(bits(1.0)) - p x
 * float(bits(1.0)), x at least 0.01 (0x32d95c), float32 math
 */
export const nfs6Ps2FlarePow = (x: number, p: number): number => {
  const one = 1065353216;
  p = Math.fround(p);
  return nfs6Ps2Pow(Math.max(Math.fround(x), Math.fround(0.01)), p, Math.fround(one - Math.fround(p * one)));
};

/**
 * A flare layer drawn at a strength, seen at `cosine` (of the direction to the camera and the flare's direction), at
 * `depth` (m along the view) with `pixelsPerMetre` (at 1 m, CalculateH): the half size of its quad (m, 0: not drawn)
 * and its colour (RGBA bytes, alpha 128 = 1), RenderSingleFlare 0x116118
 */
export const nfs6Ps2FlareLayer = (
  params: Nfs6Ps2FlareParams,
  strength: number,
  cosine: number,
  depth: number,
  pixelsPerMetre: number,
): { half: number; color: [number, number, number, number] } => {
  const t = Math.fround(nfs6Ps2FlarePow(cosine, params.power) * strength);
  const size = params.size[0] + (params.size[1] - params.size[0]) * t;
  const scale = Math.min(Math.max(depth / pixelsPerMetre, params.scale[0]), params.scale[1]);
  const [c0, c1] = params.color;
  return {
    half: size > 0 ? size * scale : 0,
    color: c0.map((c, i) => Math.trunc(c + (c1[i] - c) * t) & 0xff) as [number, number, number, number],
  };
};

/**
 * The 3 directional lights and the ambient colour of the VU1 lighting (SLUS_203.62 0x115978 builds them into the VU1
 * light context, 18 vectors at VU address 0x35c): colours 0..255, directions towards the lights (normalized by the
 * shader), alpha of the ambient colour 128. Directions in "camera" space are PS2 camera axes (x right, y down, z
 * forward: inferred, the game turns them by the inverse of the view matrix), in "world" space TailsLab's export axes
 * (X right, Y forward, Z up)
 */
export type Nfs6Ps2Lighting = {
  space: 'camera' | 'world';
  directions: [number, number, number][];
  colors: [number, number, number][];
  ambient: [number, number, number];
};

/**
 * The car showroom of the front end (game state GAMEFLOW_STATE_IN_FRONTEND with front end cars, 0x115978): the light
 * colours and camera space directions of SLUS_203.62 0x1157c0 (data of Lighting_InitDefaults 0x117098: colours 0x3328c0,
 * 0x3328b0, 0x3328a0 plus a brightness of 0, directions 0x332840, 0x332830, 0x332820, ambient 0x332890)
 */
export const NFS6_PS2_FRONTEND_LIGHTING: Nfs6Ps2Lighting = {
  space: 'camera',
  directions: [
    [6.82, -6.1, -8.56],
    [-5, -1, 0],
    [1.28, -1.17, 1.28],
  ],
  colors: [
    [80, 80, 80],
    [64, 64, 64],
    [128, 128, 180],
  ],
  ambient: [32, 32, 32],
};

const f32 = new Float32Array(1);
const i32 = new Int32Array(f32.buffer);

/** IEEE single bit pattern of a float, as a signed integer */
export const nfs6Ps2FloatBits = (x: number): number => {
  f32[0] = x;
  return i32[0];
};

/** The float of an IEEE single bit pattern */
export const nfs6Ps2BitsFloat = (bits: number): number => {
  i32[0] = bits;
  return f32[0];
};

/**
 * The VU1 power of .vutext 0x2c4 / 0x333 / 0x42b with float bit patterns: itof0 of the bits of x, times n plus bias,
 * ftoi0 (truncated) back to bits. With bias = float(bits(s)) - n * float(bits(1.0)) it is about s * x ^ n
 */
export const nfs6Ps2Pow = (x: number, n: number, bias: number): number =>
  nfs6Ps2BitsFloat(Math.trunc(Math.fround(Math.fround(Math.fround(nfs6Ps2FloatBits(x)) * n) + bias)));

/** Exponent and bias of nfs6Ps2Pow for s * x ^ n, float32 math of SLUS_203.62 0x116828 */
export const nfs6Ps2PowParams = (n: number, s: number): [number, number] => {
  n = Math.fround(n);
  return [n, Math.fround(Math.fround(nfs6Ps2FloatBits(Math.fround(s))) - Math.fround(n * 1065353216))];
};

/**
 * The reflection vector normalization of .vutext 0x2c4 and 0x42b: nfs6Ps2Pow of the squared length with the VU1
 * vector 0x29c that SLUS_203.62 0x10ac50 uploads, -0.5 and 0.9405 (0x32f750..0x32f75c): 0.94 / length
 */
export const NFS6_PS2_RSQRT = nfs6Ps2PowParams(-0.5, nfs6Ps2BitsFloat(0x3f70c49c));

/**
 * The colour of a lit vertex, 0..255 RGBA integers as the VU1 lighting (.vutext 0x333, `vu_flags` 0x80) writes it:
 * ambient (alpha 128) + per light colour * (diffuse * max(N.L, 0) + specular * pow(max(R.L, q0.z))), RGB times
 * 1 + (vertex colour - 255) * q0.w, clamped to 0..255, truncated. N the game normal (/ 127, not normalized), L unit
 * directions to the lights, R the reflected camera ray (nfs6Ps2Reflect). `q` the 4 VU1 vectors of the lighting
 * material: q0 (exponent, bias, least R.L, vertex colour weight), q1 diffuse, q2 specular, q3 the paint's exponent,
 * bias, alpha and alpha per specular. `paint` (texture `vertex_lit_env`, VU1 flag 4, 0x34b): every specular takes q3's
 * exponent and the alpha is q3.z + q3.w * specular of light 0
 */
export const nfs6Ps2VertexLight = (
  normal: Vector3,
  reflect: Vector3,
  color: [number, number, number],
  q: number[],
  lights: { directions: Vector3[]; colors: [number, number, number][]; ambient: [number, number, number] },
  paint: boolean,
): [number, number, number, number] => {
  const [n, bias] = paint ? [q[12], q[13]] : [q[0], q[1]];
  const rgb = [...lights.ambient];
  let alpha = paint ? q[14] : 128;
  const speculars = lights.directions.map(l => nfs6Ps2Pow(Math.max(reflect.dot(l), q[2]), n, bias));
  lights.directions.forEach((l, i) => {
    const d = Math.max(normal.dot(l), 0);
    for (let c = 0; c < 3; c++) {
      rgb[c] += lights.colors[i][c] * q[4 + c] * d;
    }
  });
  lights.directions.forEach((_, i) => {
    for (let c = 0; c < 3; c++) {
      rgb[c] += lights.colors[i][c] * q[8 + c] * speculars[i];
    }
  });
  if (paint) {
    alpha += q[15] * speculars[0];
  }
  const clamp = (v: number) => Math.trunc(Math.max(0, Math.min(255, v)));
  return [...rgb.map((v, c) => clamp(v * (1 + (color[c] - 255) * q[3]))), clamp(alpha)] as [
    number,
    number,
    number,
    number,
  ];
};

/**
 * .vutext 0x2c4: the camera ray to the vertex (vertex - eye) reflected by the game normal (not normalized, as the
 * VU1: 2 * N.V), times NFS6_PS2_RSQRT of its squared length
 */
export const nfs6Ps2Reflect = (normal: Vector3, eyeToVertex: Vector3): Vector3 => {
  const r = eyeToVertex.clone().addScaledVector(normal, -2 * normal.dot(eyeToVertex));
  return r.multiplyScalar(nfs6Ps2Pow(Math.fround(r.lengthSq()), ...NFS6_PS2_RSQRT));
};

/**
 * The vertex alpha of the environment map pass (.vutext 0x42b): q1.w + q2.w * the z of the reflection in the
 * environment map view (R'z = -R.forward: 1 where the reflection comes back towards the camera), truncated, the low
 * byte as the GS takes it
 */
export const nfs6Ps2EnvAlpha = (reflectZ: number, q: number[]): number =>
  Math.trunc(Math.fround(q[7] + Math.fround(q[11] * reflectZ))) & 0xff;

/** The GS MODULATE texture function of a channel: texture * vertex / 128, truncated, at most 255 */
export const nfs6Ps2Modulate = (texel: number, vertex: number): number => Math.min(255, (texel * vertex) >> 7);

/** Uniforms of the car shading, shared by its materials */
class LightingUniforms {
  readonly directions = { value: [new Vector3(), new Vector3(), new Vector3()] };
  readonly colors = { value: [new Vector3(), new Vector3(), new Vector3()] };
  readonly ambient = { value: new Vector4() };
  // 1: the directions are PS2 camera axes
  readonly cameraSpace = { value: 1 };
  readonly cube = { value: null as Texture | null };
  readonly cubeMatrix = { value: new Matrix3() };
  // 0 no environment pass, 1 front end (vertex alpha), 2 race (paints by the destination alpha)
  readonly envMode = { value: 1 };
  // 1: the ambient is the scene's sky (sceneSkyMean), light 0 its sun
  readonly sceneLight = { value: 0 };
}

/** Per material uniforms of the car shading */
class MaterialUniforms {
  // the 4 VU1 vectors of the lighting material
  readonly vectors = { value: [new Vector4(), new Vector4(), new Vector4(), new Vector4()] };
  readonly lit = { value: 0 };
  readonly env = { value: 0 };
  readonly paint = { value: 0 };
  readonly alphaTest = { value: 1 };
  readonly blend = { value: 0x0a };
  readonly repeat = { value: new Vector2() };
}

/**
 * The game's shading of the car in the shader of a material, replacing three.js' lighting (the material's own lights,
 * tone mapping and alpha test are not used):
 * - vertex shader: the VU1 microprogram's vertex colour (nfs6Ps2VertexLight from the game normal `_game_normal`,
 *   else `normal`, and the raw vertex colour, for `vu_flags` 0x80; else the vertex colour as it is), the reflected
 *   camera ray and the environment pass colour and alpha (nfs6Ps2EnvAlpha; 128 grey, the lit colour for a paint);
 * - fragment shader, GS math on 0..255 values: the stored texel (bilinear from texelFetch, the PNG holds the texture as
 *   stored, alpha doubled) times the vertex colour (nfs6Ps2Modulate), the alpha test, the environment pass added
 *   (environment texel * its vertex colour / 128 * alpha / 128; race paints by the main pass alpha), the result in the
 *   output colour space.
 * Lit by the scene (Nfs6Ps2CarMeshController.sceneLighting): the ambient is the scene's sky above and below the
 * horizon by the normal's height (sceneSkyMean, like the PC game's hemisphere ambient), light 0 the scene's sun.
 * SKIPPED: the GS interpolates vertex colours in screen space (no perspective), mipmaps, the environment map is the
 * scene's sky in the reflected direction instead of the game's run time sphere map of the surroundings (rendered
 * views of the car's position, SLUS_203.62 0x1175c8, alpha assumed 0x80), the environment pass over texels the alpha
 * test discards, GS alpha weights above 1
 */
function ps2ShadingInShader(
  material: Material,
  lighting: LightingUniforms,
  uniforms: MaterialUniforms,
  gameNormals: boolean,
  srgbVertexColors: boolean,
) {
  const previous = material.onBeforeCompile;
  const previousKey = material.customProgramCacheKey;
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    Object.assign(shader.uniforms, {
      ps2LightDirections: lighting.directions,
      ps2LightColors: lighting.colors,
      ps2Ambient: lighting.ambient,
      ps2CameraSpace: lighting.cameraSpace,
      ps2Cube: lighting.cube,
      ps2CubeMatrix: lighting.cubeMatrix,
      ps2EnvMode: lighting.envMode,
      ps2SceneLight: lighting.sceneLight,
      ps2Vectors: uniforms.vectors,
      ps2Lit: uniforms.lit,
      ps2Env: uniforms.env,
      ps2Paint: uniforms.paint,
      ps2AlphaTest: uniforms.alphaTest,
      ps2Blend: uniforms.blend,
      ps2Repeat: uniforms.repeat,
    });
    shader.uniforms['ps2MapSrgb'] = {
      get value() {
        return (material as MeshBasicMaterial).map?.colorSpace === SRGBColorSpace ? 1 : 0;
      },
    };
    shader.vertexShader = shader.vertexShader
      .replace(
        '#include <fog_pars_vertex>',
        `#include <fog_pars_vertex>
        ${gameNormals ? 'attribute vec3 _game_normal;' : ''}
        uniform vec3 ps2LightDirections[ 3 ];
        uniform vec3 ps2LightColors[ 3 ];
        uniform vec4 ps2Ambient;
        uniform float ps2CameraSpace;
        uniform vec4 ps2Vectors[ 4 ];
        uniform float ps2Lit;
        uniform float ps2Paint;
        uniform float ps2EnvMode;
        uniform float ps2Env;
        uniform float ps2SceneLight;
        uniform samplerCube ps2Cube;
        uniform mat3 ps2CubeMatrix;
        varying vec4 vPs2Color;
        varying vec4 vPs2EnvColor;
        varying vec3 vPs2Reflect;
        ${SCENE_SKY_MEAN_GLSL}
        // nfs6Ps2Pow
        float ps2Pow( float x, vec2 q ) {
          return intBitsToFloat( int( float( floatBitsToInt( x ) ) * q.x + q.y ) );
        }`,
      )
      .replace(
        '#include <fog_vertex>',
        `#include <fog_vertex>
        {
          vec3 n = ${gameNormals ? '_game_normal' : 'normal'};
          vec3 ps2N = length( n ) > 0.0 ? normalize( mat3( modelMatrix ) * n ) * length( n ) : vec3( 0.0 );
          vec3 ps2V = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz - cameraPosition;
          vec3 ps2R = ps2V - 2.0 * dot( ps2N, ps2V ) * ps2N;
          // nfs6Ps2Reflect, NFS6_PS2_RSQRT
          ps2R *= ps2Pow( dot( ps2R, ps2R ), vec2( ${NFS6_PS2_RSQRT[0].toFixed(1)}, ${NFS6_PS2_RSQRT[1].toFixed(1)} ) );
          vPs2Reflect = ps2R;
          // the raw vertex colour, 0..255 (OBJ colours are sRGB to three.js, GLB COLOR_0 alpha is / 128)
          #if defined( USE_COLOR_ALPHA )
          vec4 c = vec4( color.rgb, color.a * 128.0 / 255.0 );
          #elif defined( USE_COLOR )
          vec4 c = vec4( color.rgb, 128.0 / 255.0 );
          #else
          vec4 c = vec4( 128.0 / 255.0 );
          #endif
          ${
            srgbVertexColors
              ? 'c.rgb = mix( c.rgb * 12.92, pow( max( c.rgb, 0.0 ), vec3( 1.0 / 2.4 ) ) * 1.055 - 0.055, step( 0.0031308, c.rgb ) );'
              : ''
          }
          c = floor( c * 255.0 + 0.5 );
          vec4 q0 = ps2Vectors[ 0 ];
          vec4 q3 = ps2Vectors[ 3 ];
          if ( ps2Lit > 0.5 ) {
            // nfs6Ps2VertexLight
            vec2 q = ps2Paint > 0.5 ? q3.xy : q0.xy;
            vec3 rgb = ps2Ambient.rgb;
            if ( ps2SceneLight > 0.5 ) {
              // the hemisphere ambient of the scene's sky, 128 = 1
              float up = length( ps2N ) > 0.0 ? normalize( ps2N ).z * 0.5 + 0.5 : 0.5;
              rgb = mix( sceneSkyMean( ps2Cube, ps2CubeMatrix, -1.0 ), sceneSkyMean( ps2Cube, ps2CubeMatrix, 1.0 ), up )
                * 128.0;
            }
            float alpha = ps2Paint > 0.5 ? q3.z : ps2Ambient.w;
            float s0 = 0.0;
            for ( int i = 0; i < 3; i++ ) {
              vec3 l = ps2CameraSpace > 0.5
                ? transpose( mat3( viewMatrix ) ) * ( ps2LightDirections[ i ] * vec3( 1.0, -1.0, -1.0 ) )
                : ps2LightDirections[ i ];
              l = normalize( l );
              float s = ps2Pow( max( dot( ps2R, l ), q0.z ), q );
              s0 = i == 0 ? s : s0;
              rgb += ps2LightColors[ i ] * ( ps2Vectors[ 1 ].rgb * max( dot( ps2N, l ), 0.0 ) + ps2Vectors[ 2 ].rgb * s );
            }
            alpha += q3.w * s0 * ps2Paint;
            rgb *= 1.0 + ( c.rgb - 255.0 ) * q0.w;
            vPs2Color = floor( clamp( vec4( rgb, alpha ), 0.0, 255.0 ) );
          } else {
            vPs2Color = c;
          }
          // nfs6Ps2EnvAlpha: R'z of the environment map view, the camera's (forward = -z of the view matrix rows)
          vec3 forward = -vec3( viewMatrix[ 0 ][ 2 ], viewMatrix[ 1 ][ 2 ], viewMatrix[ 2 ][ 2 ] );
          float envAlpha = mod( trunc( ps2Vectors[ 1 ].w + ps2Vectors[ 2 ].w * -dot( ps2R, forward ) ), 256.0 );
          vPs2EnvColor = vec4( ps2Paint > 0.5 ? vPs2Color.rgb : vec3( 128.0 ), envAlpha );
        }`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <fog_pars_fragment>',
        `#include <fog_pars_fragment>
        uniform samplerCube ps2Cube;
        uniform mat3 ps2CubeMatrix;
        uniform float ps2EnvMode;
        uniform float ps2Env;
        uniform float ps2Paint;
        uniform float ps2AlphaTest;
        uniform float ps2Blend;
        uniform float ps2MapSrgb;
        uniform vec2 ps2Repeat;
        varying vec4 vPs2Color;
        varying vec4 vPs2EnvColor;
        varying vec3 vPs2Reflect;
        #ifdef USE_MAP
        // a texel as stored, 0..255 RGB, alpha 0..128 (the PNG alpha is doubled)
        vec4 ps2Texel( ivec2 p ) {
          ivec2 size = textureSize( map, 0 );
          p = ivec2(
            ps2Repeat.x > 0.5 ? ( p.x % size.x + size.x ) % size.x : clamp( p.x, 0, size.x - 1 ),
            ps2Repeat.y > 0.5 ? ( p.y % size.y + size.y ) % size.y : clamp( p.y, 0, size.y - 1 ) );
          vec4 t = texelFetch( map, p, 0 );
          if ( ps2MapSrgb > 0.5 ) {
            t = vec4( sRGBTransferOETF( t ).rgb, t.a );
          }
          t = floor( t * 255.0 + 0.5 );
          return vec4( t.rgb, t.a >= 255.0 ? 128.0 : floor( t.a / 2.0 ) );
        }
        #endif`,
      )
      .replace(
        '#include <opaque_fragment>',
        `#include <opaque_fragment>
        {
          #ifdef USE_MAP
          // bilinear (GS TEX1 MMAG 1)
          vec2 p = vMapUv * vec2( textureSize( map, 0 ) ) - 0.5;
          ivec2 i0 = ivec2( floor( p ) );
          vec2 f = p - floor( p );
          vec4 texel = mix(
            mix( ps2Texel( i0 ), ps2Texel( i0 + ivec2( 1, 0 ) ), f.x ),
            mix( ps2Texel( i0 + ivec2( 0, 1 ) ), ps2Texel( i0 + ivec2( 1, 1 ) ), f.x ),
            f.y );
          texel = floor( texel );
          #else
          vec4 texel = vec4( 128.0 );
          #endif
          // nfs6Ps2Modulate
          vec4 ps2Out = min( floor( texel * vPs2Color / 128.0 ), 255.0 );
          if ( ps2AlphaTest > 0.5 && ps2Out.a < 48.0 ) {
            discard;
          }
          vec3 ps2Add = vec3( 0.0 );
          if ( ps2Env > 0.5 && ps2EnvMode > 0.5 ) {
            vec3 d = normalize( vPs2Reflect );
            vec3 envTexel = floor(
              sRGBTransferOETF( vec4( textureCube( ps2Cube, ps2CubeMatrix * d ).rgb, 1.0 ) ).rgb * 255.0 + 0.5 );
            vec3 cs = min( floor( envTexel * vPs2EnvColor.rgb / 128.0 ), 255.0 );
            // front end: the vertex alpha (environment texel alpha 0x80); race paints: the main pass alpha
            float a = ps2EnvMode > 1.5 && ps2Paint > 0.5 ? ps2Out.a : vPs2EnvColor.a;
            ps2Add = floor( cs * a / 128.0 );
          }
          float alpha = ps2Blend == 10.0 ? 1.0 : min( ps2Out.a / 128.0, 1.0 );
          // blending adds the environment pass whole
          vec3 rgb = ps2Blend == 10.0
            ? min( ps2Out.rgb + ps2Add, 255.0 )
            : ps2Out.rgb + ps2Add / max( alpha, 1.0 / 255.0 );
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( clamp( rgb / 255.0, 0.0, 1.0 ), 1.0 ) ).rgb, alpha );
        }`,
      );
  };
  material.customProgramCacheKey = () =>
    `${previousKey.call(material)}|nfs6-ps2-car-${gameNormals ? 'game' : 'normal'}-${srgbVertexColors ? 'srgb' : 'linear'}`;
  material.needsUpdate = true;
}

// object "<lod>_<part>__<material>": wheel parts at a wheel
const WHEEL_PART_REGEX = /^(?:hp|mp|lp|vlp)_(tire|brake|wheel_blur)_(fl|fr|rr|rl)(?:__|$)/;
// car.json's wheel names in CarMeshController.wheelPositions' order
const WHEEL_NAMES = ['fl', 'fr', 'rl', 'rr'];

/** Options of Nfs6Ps2CarMeshController */
export type Nfs6Ps2CarMeshOptions = {
  // vertex colours read by three.js' OBJLoader (sRGB values to linear); a GLB's COLOR_0 are the raw values / 255
  srgbVertexColors?: boolean;
};

/**
 * NFS Hot Pursuit 2 (PS2) car model, exported by TailsLab's Nfs6Ps2CarSerializer (OBJ or gg-web-engine GLB): objects
 * "<lod>_<part>__<material>[__<n>]", X right, Y forward, Z up, with "skins.json" and "car.json" in the same folder
 * (`baseUrl`, with trailing slash). Draws the car as the game (ps2ShadingInShader: the VU1 lighting of the front end
 * showroom, NFS6_PS2_FRONTEND_LIGHTING, the environment map pass, GS texture and blend math; every object with a
 * car.json "meshes" entry gets a material of its own), switches paints (materials "skin" and "skin_b", and the
 * lighting material "CARSKIN"), the lights (setLights: the materials of the light slots get their "on" textures,
 * the light flares of car.json "flares" are drawn as the game does, setupFlares), spins
 * and steers the wheels (tyres and blur discs spin by `update`, brakes steer only), shows the animated textures'
 * frames by the time (car.json "textures" `animation`: the props' neon barriers and bulbs). An export without "meshes"
 * (older) shows its vertex colours. Depends only on three.js, so it can be reused outside the GUI.
 * CarMeshController: the lights' state (`setLights`; the siren of a pursuit), the wheels' lifts; no wheel slip,
 * nitrous or damage (the scuffs are a level of detail's meshes); lit by `sceneLighting`
 */
export class Nfs6Ps2CarMeshController implements CarMeshController {
  // the wheel parts: their wheel (WHEEL_NAMES index), whether a tyre, and position at rest
  private wheels: { mesh: Mesh; isFront: boolean; spins: boolean; wheel: number; tyre: boolean; rest: Vector3 }[] = [];
  private spinAngle = 0;
  private readonly materials: { [name: string]: Material[] } = {};
  private readonly originalMaps = new Map<Material, Texture | null>();
  private readonly textureLoader = new AssetTextureLoader();
  private readonly textures: { [url: string]: Promise<Texture> } = {};
  private readonly animations: TextureAnimationFrames[] = [];
  // the clock of the animated textures: seconds since the controller was made
  private readonly start = performance.now();
  private readonly lightingUniforms = new LightingUniforms();
  // shaded objects: their uniforms and lighting material ("CARSKIN": the paint's)
  private readonly shaded: { uniforms: MaterialUniforms; lightingMaterial: string | null }[] = [];

  /**
   * Environment map pass: the scene's sky (sceneSkyCube: the cube texture `scene.userData[SCENE_SKY_CUBE]` or
   * `scene.background`) reflected, else none
   */
  envEnabled = true;

  private _skin: string | null = null;
  get skin(): string | null {
    return this._skin;
  }

  set skin(name: string | null) {
    const skin = this.skins.find(x => x.name === name);
    if (!skin) {
      return;
    }
    this._skin = name;
    this.setMap('skin', skin.texture);
    if (skin.texture_b) {
      this.setMap('skin_b', skin.texture_b);
    }
    this.updateMaterials();
  }

  private _raceMaterials = false;
  /** The race parameter sets of the lighting materials and the race environment pass (else the front end's) */
  get raceMaterials(): boolean {
    return this._raceMaterials;
  }

  set raceMaterials(value: boolean) {
    this._raceMaterials = value;
    this.updateMaterials();
  }

  private _lighting: Nfs6Ps2Lighting = NFS6_PS2_FRONTEND_LIGHTING;
  /** The lights of the VU1 lighting, NFS6_PS2_FRONTEND_LIGHTING by default */
  get lighting(): Nfs6Ps2Lighting {
    return this._lighting;
  }

  set lighting(value: Nfs6Ps2Lighting) {
    this._lighting = value;
    this.updateLights();
  }

  private _sceneLighting: SceneSun | null = null;
  /**
   * Lit by the scene drawing the car instead of `lighting`: the ambient from its sky (sceneSkyCube: the cube texture
   * `scene.userData[SCENE_SKY_CUBE]` or `scene.background`, sceneSkyMean) and this sun as light 0, the other lights
   * off. Null: `lighting`
   */
  get sceneLighting(): SceneSun | null {
    return this._sceneLighting;
  }

  set sceneLighting(value: SceneSun | null) {
    this._sceneLighting = value;
    this.updateLights();
  }

  /** Whether the export has the game's lighting (car.json "meshes") */
  get hasGameShading(): boolean {
    return this.shaded.length > 0;
  }

  private readonly _lights: Nfs6Ps2CarLights = {
    headlights: false,
    night: false,
    traffic: false,
    braking: false,
    reversing: false,
    siren: 0,
  };

  /** The state of the car's lights (a copy) */
  get lights(): Nfs6Ps2CarLights {
    return { ...this._lights };
  }

  /**
   * Changes the state of the car's lights: the flares (nfs6Ps2FlareStrength) and the light textures as
   * CarRenderInfo 0x120130 switches them (nfs6Ps2LightSlotsOn; the siren's flashing headlights by the frame, as their
   * meshes are drawn)
   */
  setLights(lights: Partial<Nfs6Ps2CarLights>) {
    Object.assign(this._lights, lights);
    this.updateLightSlots();
    for (const flare of this.flares) {
      flare.mesh.visible = this.mayShow(flare.flare);
    }
  }

  // the frame counter of the lights: 60 a second since the controller was made
  private get frame(): number {
    return Math.floor(((performance.now() - this.start) * 60) / 1000);
  }

  // whether each light slot shows its "on" texture
  private readonly slotsOn = new Map<string, boolean>();

  private updateLightSlots() {
    for (const [material, on] of Object.entries(nfs6Ps2LightSlotsOn(this._lights, this.frame))) {
      if (this.slotsOn.get(material) !== on) {
        this.slotsOn.set(material, on);
        const states = this.info.lights[NFS6_PS2_LIGHT_SLOTS[material]];
        const url = on ? states?.on : states?.off;
        if (url) {
          this.setMap(material, url);
        }
      }
    }
  }

  get headlightsOn(): boolean {
    return this._lights.headlights;
  }

  set headlightsOn(value: boolean) {
    this.setLights({ headlights: value });
  }

  get brakeLightsOn(): boolean {
    return this._lights.braking;
  }

  set brakeLightsOn(value: boolean) {
    this.setLights({ braking: value });
  }

  // CarMeshController

  // whether a flare of the car is a light of this kind
  private hasFlare(prefix: string): boolean {
    return this.flareLights.some(x => x.startsWith(prefix));
  }

  /** Light slots with an "on" texture, or headlight flares */
  get hasHeadlights(): boolean {
    return this.hasLights || this.hasFlare('headlight_');
  }

  /** Light slots with an "on" texture, or brake light flares */
  get hasBrakeLights(): boolean {
    return this.hasLights || this.hasFlare('brakelight_');
  }

  get hasReverseLights(): boolean {
    return this.hasFlare('reverse_');
  }

  get reverseLightsOn(): boolean {
    return this._lights.reversing;
  }

  set reverseLightsOn(value: boolean) {
    this.setLights({ reversing: value });
  }

  get hasSiren(): boolean {
    return this.hasFlare('siren_');
  }

  get sirenActive(): boolean {
    return this._lights.siren !== 0;
  }

  /** On: a pursuit's siren unless the player's police car's is on (`setLights` `siren`) */
  set sirenActive(value: boolean) {
    this.setLights({ siren: value ? this._lights.siren || 1 : 0 });
  }

  readonly hasNitrous = false;
  nitrous = false;
  readonly hasDamage = false;
  damage = 0;

  /** The wheels spun at `speed` for `deltaMs`; the flares and animated textures change by their own clocks */
  update(deltaMs: number): void {
    if (this.speed === 0) {
      return;
    }
    // negative angle rolls wheels forward
    this.spinAngle -= (this.speed / this.wheelRadius) * (deltaMs / 1000);
    this.updateWheels();
  }

  readonly hasWheelSlip = false;
  frontWheelspin = false;
  rearWheelspin = false;
  frontWheelsLocked = false;
  rearWheelsLocked = false;
  groundSpeed = 0;

  /**
   * The tyres' centres at rest (their pivots, car.json's wheel positions), front left, front right, rear left, rear
   * right; empty without the four tyres
   */
  get wheelPositions(): readonly (readonly [number, number, number])[] {
    const tyres = WHEEL_NAMES.map((_, i) => this.wheels.find(w => w.wheel === i && w.tyre));
    return tyres.every(w => !!w) ? tyres.map(w => w!.rest.toArray()) : [];
  }

  /** The parts of wheel `index` (wheelPositions) `lift` m up */
  setWheelLift(index: number, lift: number): void {
    for (const { mesh, wheel, rest } of this.wheels) {
      if (wheel === index) {
        mesh.position.set(rest.x, rest.y, rest.z + lift);
      }
    }
  }

  /** The lights of the car's flares (none without "flares" in car.json) */
  get flareLights(): Nfs6Ps2FlareLight[] {
    return [...new Set(this.flares.map(x => x.flare.light))];
  }

  /** Car speed in m/s, the wheels spin at it in `update` */
  speed = 0;

  private _steeringAngle = 0;
  /** Front wheels' angle in radians, positive to the left */
  get steeringAngle(): number {
    return this._steeringAngle;
  }

  set steeringAngle(value: number) {
    this._steeringAngle = value;
    this.updateWheels();
  }

  get hasWheels(): boolean {
    return this.wheels.length > 0;
  }

  get hasLights(): boolean {
    return Object.entries(NFS6_PS2_LIGHT_SLOTS).some(
      ([slot, light]) => !!this.info.lights[light] && !!this.materials[slot],
    );
  }

  private get wheelRadius(): number {
    return this.info.wheels[0]?.radius || 0.33;
  }

  constructor(
    mesh: Object3D,
    readonly info: Nfs6Ps2CarInfo,
    readonly skins: Nfs6Ps2CarSkin[],
    private readonly baseUrl: string,
    options: Nfs6Ps2CarMeshOptions = {},
  ) {
    this.lighting = NFS6_PS2_FRONTEND_LIGHTING;
    const lightSlotMeshes: Mesh[] = [];
    mesh.traverse(o => {
      if (!(o instanceof Mesh)) {
        return;
      }
      const geometry = o.geometry as BufferGeometry;
      const lighting = info.meshes?.[o.name] || info.meshes?.[o.parent?.name || ''];
      if (lighting && !(o.material instanceof Array)) {
        this.shade(o, lighting, !!options.srgbVertexColors);
      }
      for (const material of o.material instanceof Array ? o.material : [o.material]) {
        // the game's shading in the vertex colours (exports without lighting). A shaded object's material reads them
        // in its shader (`shade`), with `vertexColors` on too: a GLB's COLOR_0 turns it on already (GLTFLoader)
        if (!lighting && geometry.getAttribute('color') && !material.vertexColors) {
          material.vertexColors = true;
          material.needsUpdate = true;
        }
        const list = (this.materials[material.name] ||= []);
        if (!list.includes(material)) {
          list.push(material);
          this.originalMaps.set(material, (material as MeshBasicMaterial).map || null);
        }
        if (NFS6_PS2_LIGHT_SLOTS[material.name] && !lightSlotMeshes.includes(o)) {
          lightSlotMeshes.push(o);
        }
      }
      const match = WHEEL_PART_REGEX.exec(o.name);
      const wheel = match && info.wheels.find(w => w.name === match[2]);
      if (match && wheel) {
        const pivot = new Vector3(...wheel.position);
        geometry.translate(-pivot.x, -pivot.y, -pivot.z);
        o.position.add(pivot);
        o.rotation.order = 'ZXY';
        this.wheels.push({
          mesh: o,
          isFront: match[2].startsWith('f'),
          spins: match[1] !== 'brake',
          wheel: WHEEL_NAMES.indexOf(match[2]),
          tyre: match[1] === 'tire',
          rest: o.position.clone(),
        });
      }
    });
    if (this.skins.length > 0 && this.materials['skin']) {
      this._skin = this.skins[0].name;
    }
    this.updateMaterials();
    this.setupFlares(mesh);
    // the siren flashes the headlights' textures by the frame
    for (const o of lightSlotMeshes) {
      const previous = o.onBeforeRender;
      o.onBeforeRender = (...args) => {
        previous.apply(o, args);
        if (this._lights.siren) {
          this.updateLightSlots();
        }
      };
    }
  }

  // the layers of the light flares (setupFlares), at their positions
  private readonly flares: { flare: Nfs6Ps2CarFlare; layer: number; mesh: Mesh; position: Vector3 }[] = [];
  private flareGeometry: BufferGeometry | null = null;

  /**
   * A mesh per layer of each flare (eRenderLightFlare 0x1164f0, RenderSingleFlare 0x116118): drawn when its position
   * is in the view (the VU clip test), at the strength of its light (nfs6Ps2FlareStrength) and the view angle (the
   * cosine of the direction to the camera and its direction, either side for the red and blue siren lights), a square
   * facing the camera (its right and up axes) of nfs6Ps2FlareLayer's size and colour, moved the layer's offset towards
   * the camera; the texture times the colour, added (the texture's GS ALPHA 0x48), no depth writes
   */
  private setupFlares(root: Object3D) {
    if (!this.info.flares?.length) {
      return;
    }
    const geometry = flareQuadGeometry();
    this.flareGeometry = geometry;
    const settings = this.info.textures?.['HEADLIGHTFLAREINNER'];
    const texture = this.info.flare_texture ? this.texture(this.info.flare_texture) : null;
    const camera = new Vector3();
    const toCamera = new Vector3();
    const direction = new Vector3();
    const clip = new Vector4();
    const p = new Vector3();
    for (const flare of this.info.flares) {
      NFS6_PS2_FLARE_TYPES[flare.type]?.forEach((params, layer) => {
        const material = new MeshBasicMaterial({
          transparent: true,
          blending: (settings?.alpha_blend ?? 0x48) === 0x44 ? NormalBlending : AdditiveBlending,
          depthWrite: false,
          side: DoubleSide,
          toneMapped: false,
        });
        // the GS colours as they are: the texel x colour (clamped) is the output
        material.onBeforeCompile = shader => {
          shader.fragmentShader = shader.fragmentShader.replace(
            '#include <opaque_fragment>',
            `#include <opaque_fragment>
            gl_FragColor.rgb = sRGBTransferEOTF( vec4( clamp( gl_FragColor.rgb, 0.0, 1.0 ), 1.0 ) ).rgb;`,
          );
        };
        material.customProgramCacheKey = () => 'nfs6-ps2-flare';
        texture?.then(
          map => {
            material.map = map;
            material.needsUpdate = true;
          },
          err => console.warn(`Could not load the flare texture ${this.info.flare_texture}`, err),
        );
        const mesh = new Mesh(geometry, material);
        mesh.name = `flare_${flare.light}_${layer}`;
        mesh.matrixAutoUpdate = false;
        mesh.frustumCulled = false;
        mesh.renderOrder = 3;
        mesh.visible = false;
        const position = new Vector3(...flare.position);
        const twoSided = flare.type === 4 || flare.type === 5;
        mesh.onBeforeRender = (renderer, scene, view) => {
          const frame = this.frame;
          const strength = nfs6Ps2FlareStrength(flare.light, this._lights, frame);
          root.updateWorldMatrix(true, false);
          p.copy(position).applyMatrix4(root.matrixWorld);
          clip.set(p.x, p.y, p.z, 1).applyMatrix4(view.matrixWorldInverse).applyMatrix4(view.projectionMatrix);
          const inView = Math.abs(clip.x) <= clip.w && Math.abs(clip.y) <= clip.w && Math.abs(clip.z) <= clip.w;
          camera.setFromMatrixPosition(view.matrixWorld);
          toCamera.subVectors(camera, p).normalize();
          direction.set(...flare.direction).transformDirection(root.matrixWorld);
          const cosine = twoSided ? Math.abs(toCamera.dot(direction)) : toCamera.dot(direction);
          const { half, color } = nfs6Ps2FlareLayer(
            params,
            strength,
            cosine,
            viewDepth(view, p),
            NFS6_PS2_SCREEN_WIDTH / 2 / halfWidthTan(view),
          );
          material.opacity = inView && strength > 0 && half > 0 ? color[3] / 128 : 0;
          material.color.setRGB(color[0] / 128, color[1] / 128, color[2] / 128);
          faceCamera(mesh.matrixWorld, view, half, toCamera, p.addScaledVector(toCamera, params.offset));
        };
        root.add(mesh);
        this.flares.push({ flare, layer, mesh, position });
      });
    }
  }

  /**
   * A dummy (a position marker, by its index: "marker" of the flares) shown at `position` (the model's axes) while the
   * model editor drags it: its flare follows
   */
  moveDummy(id: string, position: [number, number, number]) {
    const marker = +id;
    for (const x of this.flares) {
      if (x.flare.marker === marker) {
        x.position.set(...position);
      }
    }
  }

  /** Whether a flare's light may be drawn in the state of the lights (its pattern and the view angle aside) */
  private mayShow(flare: Nfs6Ps2CarFlare): boolean {
    const l = this._lights;
    if (flare.light.startsWith('headlight_')) {
      return l.headlights || (l.night && !l.traffic);
    }
    if (flare.light.startsWith('brakelight_')) {
      return l.braking || l.traffic;
    }
    if (flare.light.startsWith('reverse_')) {
      return l.reversing;
    }
    return l.siren !== 0;
  }

  /** A material of its own for `mesh`, drawn with the game's shading (ps2ShadingInShader) */
  private shade(mesh: Mesh, lighting: { lighting_material: string | null; vu_flags: number }, srgbColors: boolean) {
    const material = (mesh.material as Material).clone();
    mesh.material = material;
    const settings = this.info.textures?.[material.name];
    const uniforms = new MaterialUniforms();
    uniforms.lit.value = lighting.vu_flags & 0x80 ? 1 : 0;
    uniforms.env.value = lighting.vu_flags & 0x100 ? 1 : 0;
    uniforms.paint.value = settings?.vertex_lit_env ? 1 : 0;
    uniforms.alphaTest.value = settings ? (settings.alpha_test ? 1 : 0) : 0;
    uniforms.blend.value = settings?.alpha_blend ?? 0x0a;
    const map = (material as MeshBasicMaterial).map;
    uniforms.repeat.value.set(
      settings ? (settings.repeat[0] ? 1 : 0) : map?.wrapS === RepeatWrapping ? 1 : 0,
      settings ? (settings.repeat[1] ? 1 : 0) : map?.wrapT === RepeatWrapping ? 1 : 0,
    );
    // GS ALPHA: 0x0a opaque, 0x44 blended by alpha, 0x48 added by alpha
    material.transparent = uniforms.blend.value !== 0x0a;
    material.blending = uniforms.blend.value === 0x48 ? AdditiveBlending : NormalBlending;
    if (uniforms.blend.value !== 0x0a) {
      material.depthWrite = false;
    }
    material.alphaTest = 0;
    material.toneMapped = false;
    const geometry = mesh.geometry as BufferGeometry;
    if (geometry.getAttribute('color')) {
      material.vertexColors = true;
    }
    ps2ShadingInShader(material, this.lightingUniforms, uniforms, !!geometry.getAttribute('_game_normal'), srgbColors);
    this.shaded.push({ uniforms, lightingMaterial: lighting.lighting_material });
    const frames =
      settings?.animation && map
        ? new TextureAnimationFrames(map, settings.animation, name => this.texture(`textures/${name}.png`))
        : null;
    if (frames) {
      this.animations.push(frames);
    }
    const previous = mesh.onBeforeRender;
    mesh.onBeforeRender = (renderer, scene, camera, ...rest) => {
      previous.call(mesh, renderer, scene, camera, ...rest);
      this.updateEnvironment(scene);
      const frame = frames?.at((performance.now() - this.start) / 1000);
      if (frame) {
        (material as MeshBasicMaterial).map = frame;
      }
    };
  }

  /** The VU1 lights of `lighting`, or the scene's sun (colours 0..255, 128 = 1) */
  private updateLights() {
    const u = this.lightingUniforms;
    const sun = this._sceneLighting;
    const value: Nfs6Ps2Lighting = sun
      ? {
          space: 'world',
          directions: [sun.direction, [0, 0, 1], [0, 0, 1]],
          colors: [sun.color.map(c => c * 128) as [number, number, number], [0, 0, 0], [0, 0, 0]],
          ambient: this._lighting.ambient,
        }
      : this._lighting;
    value.directions.forEach((d, i) => u.directions.value[i].set(...d));
    value.colors.forEach((c, i) => u.colors.value[i].set(...c));
    u.ambient.value.set(...value.ambient, 128);
    u.cameraSpace.value = value.space === 'camera' ? 1 : 0;
  }

  /** The lighting material vectors of every shaded object, the paint's for "CARSKIN" */
  private updateMaterials() {
    const paint = this.skins.find(x => x.name === this._skin)?.lighting_material || null;
    for (const { uniforms, lightingMaterial } of this.shaded) {
      const name = lightingMaterial === 'CARSKIN' ? paint : lightingMaterial;
      const sets = (name && this.info.lighting_materials?.[name]) || this.info.lighting_materials?.['Default'];
      const vectors = sets ? (this._raceMaterials ? sets.race : sets.frontend) : new Array(16).fill(0);
      uniforms.vectors.value.forEach((v, i) => v.fromArray(vectors, i * 4));
    }
  }

  /** The environment pass source and mode and the scene's lighting, before an object is drawn in `scene` */
  private updateEnvironment(scene: Scene) {
    const u = this.lightingUniforms;
    const sky = sceneSkyCube(scene, u.cubeMatrix.value);
    u.cube.value = sky;
    u.envMode.value = this.envEnabled && sky ? (this._raceMaterials ? 2 : 1) : 0;
    u.sceneLight.value = this._sceneLighting && sky ? 1 : 0;
  }

  // a texture loaded once; one that failed to load is loaded again when asked for again
  private texture(url: string): Promise<Texture> {
    let texture = this.textures[url];
    if (!texture) {
      texture = this.textures[url] = this.textureLoader.loadAsync(this.baseUrl + url);
      texture.catch(() => {
        if (this.textures[url] === texture) {
          delete this.textures[url];
        }
      });
    }
    return texture;
  }

  // the map each material is to show (setMap), the copies of textures with the settings of the maps they replace
  private readonly wantedMaps = new Map<Material, string>();
  private readonly mapCopies = new Map<string, Promise<Texture>>();

  private setMap(materialName: string, url: string | null) {
    for (const material of this.materials[materialName] || []) {
      const original = this.originalMaps.get(material);
      if (!url || !original || this.wantedMaps.get(material) === url) {
        continue;
      }
      this.wantedMaps.set(material, url);
      const key = `${original.uuid}\n${url}`;
      let copy = this.mapCopies.get(key);
      if (!copy) {
        copy = this.texture(url).then(loaded => {
          const texture = loaded.clone();
          texture.flipY = original.flipY;
          texture.wrapS = original.wrapS;
          texture.wrapT = original.wrapT;
          texture.colorSpace = original.colorSpace;
          texture.anisotropy = original.anisotropy;
          texture.magFilter = original.magFilter;
          texture.minFilter = original.minFilter;
          texture.needsUpdate = true;
          return texture;
        });
        this.mapCopies.set(key, copy);
      }
      copy.then(
        texture => {
          const m = material as MeshBasicMaterial;
          if (this.wantedMaps.get(material) === url && m.map !== texture) {
            m.map = texture;
            m.needsUpdate = true;
          }
        },
        err => {
          // tried again by the next choice of it
          if (this.mapCopies.get(key) === copy) {
            this.mapCopies.delete(key);
          }
          if (this.wantedMaps.get(material) === url) {
            this.wantedMaps.delete(material);
          }
          console.warn(`Could not load ${url}`, err);
        },
      );
    }
  }

  private updateWheels() {
    for (const { mesh, isFront, spins } of this.wheels) {
      mesh.rotation.set(spins ? this.spinAngle : 0, 0, isFront ? this._steeringAngle : 0);
    }
  }

  dispose() {
    for (const { mesh } of this.flares) {
      mesh.removeFromParent();
      (mesh.material as Material).dispose();
    }
    this.flareGeometry?.dispose();
    // the copies, then the textures loaded (the animation frames' and the maps' originals, the flares')
    for (const copy of this.mapCopies.values()) {
      copy.then(texture => texture.dispose()).catch(() => {});
    }
    this.animations.forEach(a => a.dispose());
    for (const texture of Object.values(this.textures)) {
      texture.then(t => t.dispose()).catch(() => {});
    }
  }
}
