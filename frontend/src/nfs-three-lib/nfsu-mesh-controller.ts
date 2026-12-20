import {
  AdditiveBlending,
  BufferGeometry,
  CustomBlending,
  DoubleSide,
  FrontSide,
  Material,
  Matrix3,
  Mesh,
  MeshBasicMaterial,
  NormalBlending,
  Object3D,
  OneFactor,
  OneMinusSrcColorFactor,
  Scene,
  SRGBColorSpace,
  Texture,
  Vector2,
  Vector3,
  Vector4,
  ZeroFactor,
} from 'three';
import { AssetTextureLoader } from './asset-texture-loader';
import { SCENE_SKY_MEAN_GLSL, sceneSkyCube } from './scene-sky';
import { NFS6_PS2_RSQRT } from './nfs6-ps2-car-mesh-controller';
import { TextureAnimation, TextureAnimationFrames } from './texture-animation';

/**
 * The effect a mesh is drawn with: NFS Underground's fx\*.efx (Speed1.exe 0x40c890, by the mesh flags), NFS Underground
 * 2's and NFS Most Wanted's compiled effects of the same names (speed2.exe / speed.exe resources IDI_*_FX, tables
 * 0x7ff7d0 / 0x8f9b60): "world" (texel x vertex colour x 2; NFSMW lit), "worldreflect" (plus the scene mirrored, wet
 * roads), "worldbone" (skinned crowds, lit), "car"; NFSU2 only: "runwaylight" (world with the texture clamped across:
 * the runway lights, by their textures); NFSMW only (by the material): "worldnormalmap" (lit by its normal and
 * specular maps), "glossywindow", "tree" (billboards), "sky"
 */
export type NfsuEffect =
  'world' | 'worldreflect' | 'worldbone' | 'car' | 'runwaylight' | 'worldnormalmap' | 'glossywindow' | 'tree' | 'sky';

/** How a texture is drawn (its texture info, Speed1.exe 0x40f3d0, speed2.exe 0x5bcc30, speed.exe 0x6c68b0) */
export type NfsuObjectShading = {
  effect: NfsuEffect;
  // alpha_usage_type 1: alpha test, passing alpha > 0xAA in NFSU, 0x5f in NFSU2 / NFSMW (D3DCMP_GREATER,
  // `nfsuGameRules`)
  alpha_test: boolean;
  // alpha_blend_type: none (Z writes), alpha (SRCALPHA, INVSRCALPHA), additive (SRCALPHA, ONE), inverse_multiply
  // (NFSMW's ZERO, INVSRCCOLOR), no Z writes
  blend: 'none' | 'alpha' | 'additive' | 'inverse_multiply';
  // NFSMW: the back faces culled (else drawn from both sides), the texture clamped in U / V (else repeated)
  cull?: boolean;
  clamp?: [boolean, boolean];
  // texture scrolling (scroll_type, the effects with a TEXTUREOFFSET): 1 smooth, 2 in steps of `step` s, 3 fixed
  // `offset`; `speed` in texture lengths per second
  scroll?: { type: number; speed: [number, number]; step: number; offset: [number, number] };
  // an animated texture: frames per second, the exported textures of the frames from the object's own on
  animation?: TextureAnimation;
  // NFSMW worldnormalmap / worldreflect: the exported names of the material's normal and specular maps ("textures/")
  normal_map?: string;
  specular_map?: string;
  // NFS HP2 PS2: 1 for a texture drawn after the others (`drawn_late`, sorted by depth: Solid_DrawGroups 0x10dd58)
  render_order?: number;
  // NFS HP2 PS2: the VU1 passes of the part's draw groups besides the main one (TailsLab's `nfs6_ps2_part_passes`):
  // `specular` (vu_flags 0x40: the roads' specular texture `specular_texture`), `environment` (0x100: the sphere map of
  // the surroundings), `vectors` the 4 VU1 vectors of its lighting material (the race set); drawn by
  // `nfs6Ps2PassesGlsl` with the world's `Nfs6Ps2Passes`
  ps2?: { specular: boolean; environment: boolean; vectors: number[]; specular_texture?: string | null };
};

/**
 * What the NFS HP2 PS2 world's VU1 passes share (BlackBoxWorldMapEntity): `eye` the eye of the world's light context
 * (SetupWorldLightContext SLUS_203.62 0x107900: the camera's position - 10 x its forward + 4 up), the reflections of
 * the roads' specular pass are taken from; `environment` the sphere map of the surroundings (here a cube map rendered
 * at the camera, null while it is drawn: no feedback); `specular` / `environmentShown` 1 drawn, 0 not
 */
export type Nfs6Ps2Passes = {
  eye: { value: Vector3 };
  environment: { value: Texture | null };
  specular: { value: number };
  environmentShown: { value: number };
};

/**
 * The race's light 0 of a world mesh (elSetupLightContext SLUS_203.62 0x115978 for the world's light context of
 * identity matrix, 0x107900): towards the sun position (-0.74, 0, 0.55) x 10000 (0x2d5bf0 of _GLOBAL__I_LightTypeStrings
 * 0x117098, the scale 0x32fa40) from the origin, normalized; game axes, Z up
 */
export const NFS6_PS2_SUN_DIRECTION: [number, number, number] = [-0.74, 0, 0.55];

/**
 * The offset NFSU adds to the texture coordinates of a scrolling texture at `time` seconds of the world clock
 * (Speed1.exe 0x40f3d0, TextureOffset; 0x40ec20): the fraction (truncated toward zero) of time x speed for type 1, of
 * the number of whole steps of `step` seconds x speed for type 2 (its speed is per step), the fixed offset for type 3
 */
export const nfsuScrollOffset = (scroll: NonNullable<NfsuObjectShading['scroll']>, time: number): [number, number] => {
  if (scroll.type === 3) {
    return scroll.offset;
  }
  const t = scroll.type === 2 && scroll.step > 0 ? Math.trunc(time / scroll.step) : time;
  return scroll.speed.map(speed => {
    const v = t * speed;
    return v - Math.trunc(v);
  }) as [number, number];
};

/** "model.json" of TailsLab's NfsuSolidSerializer */
export type NfsuModelInfo = {
  format_version: number;
  // the game of the meshes, "nfsu" when absent (NFS HP2 PS2's track sceneries: "nfs6_ps2")
  game?: 'nfsu' | 'nfsu2' | 'nfsmw' | 'nfs6_ps2';
  // exported object name ("<mesh>__<texture>") -> its shading
  objects: { [name: string]: NfsuObjectShading };
  texture_names?: { [hash: string]: string };
  // NFSMW: the mesh header's flags (0x80: swayed by the wind in the players' views, `nfsmwSwayGlsl`)
  flags?: number;
};

/**
 * What differs in the games' effects: the factor of the alpha (texel alpha x vertex alpha x it), 2 in NFSU's world
 * effects (as the colour), 1 in NFSU2's and NFSMW's (`mul r0, t0, v0` + `add r0.xyz, r0, r0` of IDI_WORLD_FX,
 * IDI_RUNWAYLIGHT_FX, IDI_WORLDREFLECT_FX); the alpha test passes alpha above 0xAA in NFSU (Speed1.exe 0x408b20), above
 * 0x5f in NFSU2 and NFSMW (speed2.exe 0x5bcc30, speed.exe 0x6c68b0). NFS HP2 PS2's GS draws texel x vertex colour / 128
 * (the vertex colours' 1.0 is 0x80, the texel alpha doubled by the export): the factor 2 as the colour's, its alpha
 * test passing texel alpha x vertex alpha / 128 of 0x30 or more (0x30 / 128 of 255: above 0x5f)
 */
export const nfsuGameRules = (game: NfsuModelInfo['game']) =>
  game === 'nfsu2' || game === 'nfsmw'
    ? { alphaFactor: 1, alphaReference: 0x5f }
    : game === 'nfs6_ps2'
      ? { alphaFactor: 2, alphaReference: 0x5f }
      : { alphaFactor: 2, alphaReference: 0xaa };

/**
 * The lighting NFS Most Wanted gives its world effects (speed.exe: the sun object 0x9b392c, Sun_BlendLighting 0x769580,
 * the shared parameters 0x6c6300 / 0x6c6450 / 0x6d6aa0): the "sunny" set of the attribute class timeofdaylighting
 * (GLOBAL/attributes.bin) with the sun high, dry: DiffuseColour (the sun), AmbientColour x its alpha 4.0 (forced by
 * 0x769580), SpecularColour, SpecularPower 11.0 (0x8fadc0) and SpecularColour's alpha, the wetness of the rain (0 dry:
 * worldreflect draws no reflection). Display values. `sunDirection`: towards the sun in the world (z up), the game's at
 * its default time of day 0.45 (Sun_UpdateDirection 0x769360)
 */
export const NFSMW_SUNNY_LIGHTING = {
  diffuse: [1.0, 0.8, 0.3] as [number, number, number],
  ambient: [0.19 * 4, 0.24 * 4, 0.32 * 4] as [number, number, number],
  specular: [0.32, 0.28, 0.22] as [number, number, number],
  specularPower: 11,
  wetness: 0,
  sunDirection: [0.09, -0.46, 0.88] as [number, number, number],
};

/**
 * The light scattering of NFSMW's sky (Effects_SetFogAndSun speed.exe 0x6d6cf0, the sunny set of timeofdaylighting:
 * FogSkyColour (0.27, 0.46, 1.0) x (FogSkyColourScale 1 / 100 x 0.0099 + 0.0001), FogHazeColour (0.18, 0.24, 0.37) x
 * (FogHazeColourScale 0.1 / 100 x 0.0099 + 0.0001), FogSunFalloff g = 0, FogInLightScatter 10): Br, Bm and the
 * constants FOG_CONST_1 = Br x 3 / (16 pi), FOG_CONST_2 = Bm / (4 pi), FOG_CONST_3 = ((1 - g)^2, 1 + g^2, -2 g, 10)
 */
const NFSMW_SKY_BR: [number, number, number] = [0.27, 0.46, 1.0].map(c => c * ((1 / 100) * 0.0099 + 0.0001)) as any;
const NFSMW_SKY_BM: [number, number, number] = [0.18, 0.24, 0.37].map(c => c * ((0.1 / 100) * 0.0099 + 0.0001)) as any;
const NFSMW_SKY_FALLOFF = 0;
const NFSMW_SKY_IN_LIGHT_SCATTER = 10;
// FOGVALUE of NFSMW's world effects (0x6d6cf0: the sun object's +0xa0, timeofdaylighting FogDistanceScale of the sunny
// set): the distance the fog of a vertex is taken at, x the eye's distance, at most 2500
const NFSMW_FOG_DISTANCE_SCALE = 4;
// SkyShader_Start (0x6c60f0): SKY_TEXTURE_MISC_1..3 = SKY_NEXGEN_CAP_A, SKY_NEXGEN_CLOUDS_B, SKY_NEXGEN_CAP_B (their
// exported names: the name hashes); CloudIntensity (SKY_DIFFUSESCALE) = (clamp(c / 0.3), clamp(2 c^2, 0.8), clamp(c^2,
// 0.8)) of the view's cloud cover c, 0.1 when it is 0 (sunny); CloudScroll += sun speed 1 x 0.5 x the frame time x 0.04
export const NFSMW_SKY_TEXTURES = ['d8a80c6d', '4a31e2a4', 'd8a80c6e'];
const NFSMW_CLOUD_INTENSITY: [number, number, number] = [1 / 3, 0.02, 0.01];
const NFSMW_CLOUD_SCROLL_PER_SECOND = 0.02;
// the wind of the trees' sway (0x73cad0): its clock in degrees (45 a second, back to 0 past 360: 0x545184), the sway's
// amplitude in degrees
const NFSMW_WIND_DEGREES_PER_SECOND = 45;
const NFSMW_SWAY_DEGREES = 1.5;

/**
 * The wind sway of an NFSMW scenery object whose mesh header has flag 0x80 (Scenery_CullInstance speed.exe 0x729120,
 * 0x73cad0, the players' views): its phase int(60 x x) % 360 of the instance's x, a = 1.5 sin(phase + the wind clock)
 * degrees, its vertices turned by -a about the wind's direction in its own axes (the world's x, no car: the instance's
 * rotation undone) then by a about its z (D3D's row vectors: Raxis(a) x Rz(a) after the instance's matrix)
 */
const nfsmwSwayGlsl = `
  uniform float nfsmwSwayOn;
  mat3 nfsmwAxisRotation( vec3 u, float a ) {
    float c = cos( a );
    float s = sin( a );
    float t = 1.0 - c;
    return mat3(
      t * u.x * u.x + c, t * u.x * u.y + s * u.z, t * u.x * u.z - s * u.y,
      t * u.x * u.y - s * u.z, t * u.y * u.y + c, t * u.y * u.z + s * u.x,
      t * u.x * u.z + s * u.y, t * u.y * u.z - s * u.x, t * u.z * u.z + c
    );
  }
  mat3 nfsmwSway( mat4 instance, float windClock ) {
    float i = trunc( instance[3].x * 60.0 );
    float phase = sign( i ) * mod( abs( i ), 360.0 );
    float a = nfsmwSwayOn * radians( ${NFSMW_SWAY_DEGREES.toFixed(1)} * sin( radians( phase + windClock ) ) );
    vec3 u = transpose( mat3( instance ) ) * vec3( 1.0, 0.0, 0.0 );
    u = length( u ) > 0.0 ? normalize( u ) : vec3( 1.0, 0.0, 0.0 );
    return nfsmwAxisRotation( vec3( 0.0, 0.0, 1.0 ), a ) * nfsmwAxisRotation( u, -a );
  }`;

/**
 * The uniforms of a scene's sky in the shaders of the Black Box meshes and cars (NFSU_SKY_GLSL): its cube texture
 * (sceneSkyCube), the matrix looking a world direction up in it, 1 with a sky; set by updateNfsuSky
 */
export type NfsuSkyUniforms = {
  nfsuCube: { value: Texture | null };
  nfsuCubeMatrix: { value: Matrix3 };
  nfsuHasSky: { value: number };
};

export const nfsuSkyUniforms = (): NfsuSkyUniforms => ({
  nfsuCube: { value: null },
  nfsuCubeMatrix: { value: new Matrix3() },
  nfsuHasSky: { value: 0 },
});

/** Sets `sky` to the sky of `scene` (sceneSkyCube), returned */
export function updateNfsuSky(sky: NfsuSkyUniforms, scene: Scene): Texture | null {
  const cube = sceneSkyCube(scene, sky.nfsuCubeMatrix.value);
  sky.nfsuCube.value = cube;
  sky.nfsuHasSky.value = cube ? 1 : 0;
  return cube;
}

/** GLSL: the declarations of NfsuSkyUniforms */
export const NFSU_SKY_GLSL = `
uniform samplerCube nfsuCube;
uniform mat3 nfsuCubeMatrix;
uniform float nfsuHasSky;`;

/** The uniform `nfsuMapSrgb` of a material (NFSU_MAP_TEXEL_GLSL): 1 while its map is an sRGB texture */
export const nfsuMapSrgbUniform = (material: Material) => ({
  get value() {
    return (material as MeshBasicMaterial).map?.colorSpace === SRGBColorSpace ? 1 : 0;
  },
});

/**
 * GLSL (fragment): `nfsuMapTexel( uv )` with a map (USE_MAP), a texel of the map in display values (the GPU decodes an
 * sRGB texture to linear: `nfsuMapSrgb`, nfsuMapSrgbUniform)
 */
export const NFSU_MAP_TEXEL_GLSL = `
uniform float nfsuMapSrgb;
#ifdef USE_MAP
vec4 nfsuMapTexel( vec2 uv ) {
  vec4 texel = texture2D( map, uv );
  return nfsuMapSrgb > 0.5 ? vec4( sRGBTransferOETF( texel ).rgb, texel.a ) : texel;
}
#endif`;

/** Uniforms shared by the shaded materials */
class SceneUniforms {
  readonly sky = nfsuSkyUniforms();
  // NFSMW: towards the sun, world (z up)
  readonly sunDirection = { value: new Vector3(...NFSMW_SUNNY_LIGHTING.sunDirection).normalize() };
}

const vec3Glsl = (v: [number, number, number]) => `vec3( ${v.map(x => x.toFixed(4)).join(', ')} )`;

/**
 * NFSU2's fog, shared by the materials of a world (speed2.exe 0x614300, the vertex shaders of IDI_WORLD_FX,
 * IDI_WORLDREFLECT_FX, IDI_RUNWAYLIGHT_FX, IDI_SKYMORPH_FX): `value` FogValue (x the end, y 1 / (end - start), z the
 * least fog factor) and w 1 while on; `color` FogColor (display values 0..1). The factor of a vertex is
 * clamp((x - view depth) x y, z, 1), the pixel's colour blended towards the fog colour by 1 - factor (D3D's vertex fog)
 */
export type NfsuFog = { value: Vector4; color: Vector3 };

/**
 * NFSU's and NFSU2's road reflection, shared by the materials of a world: `texture` the reflection view's render
 * (ReflectedTex: the scenery of the reflection drawn flipped about its origins, BlackBoxWorldMapEntity), `viewport` the
 * main view's viewport in the drawing buffer (x, y, width, height). worldreflect samples it at the pixel's own place on
 * the screen (the vertex shader's projected T1: (x / w + 1) / 2, (1 - y / w) / 2, Speed1.exe fx\worldreflect.efx,
 * speed2.exe IDI_WORLDREFLECT_FX)
 */
export type NfsuReflection = { texture: { value: Texture | null }; viewport: { value: Vector4 } };

/**
 * NFSU's environment map, the car effect's EnvMapTex (fx\car.efx, sampled with the reflected eye ray): the cube of the
 * surroundings rendered at the player's camera (Speed1.exe Render_DrawWorld 0x409580, views 10..15; `texture` a cube
 * render target looked up by world directions, null while none is rendered). BlackBoxWorldMapEntity.environmentMap
 */
export type NfsuEnvironmentMap = { texture: { value: Texture | null } };

/** How an object is drawn by `nfsuEffectInShader` */
type EffectSetup = {
  effect: NfsuEffect;
  game: NfsuModelInfo['game'];
  alphaTest: boolean;
  srgb: boolean;
  clamp: [boolean, boolean];
  normalMap: Texture | null;
  specularMap: Texture | null;
  // drawn without blending: the alpha only tests (the canvas is composited with the alpha written)
  opaque: boolean;
  // NFSMW: swayed by the wind (`nfsmwSwayGlsl`), while `windSway` is 1 (the world's switch; none: always)
  sway?: boolean;
  windSway?: { value: number };
  // the world clock in seconds (NFSMW's sky clouds and the wind)
  clock?: () => number;
  // NFSMW's sky: SKY_TEXTURE_MISC_1..3
  skyTextures?: (Texture | null)[];
  // NFSU2: the world's fog (the effects with fog: world, worldreflect, runwaylight)
  fog?: NfsuFog;
  // NFSU / NFSU2: the world's road reflection (worldreflect)
  reflection?: NfsuReflection;
  // NFS HP2 PS2: the part's VU1 passes, the world's shared values and the specular pass's texture
  ps2?: NonNullable<NfsuObjectShading['ps2']>;
  ps2Passes?: Nfs6Ps2Passes;
  ps2SpecularMap?: Texture | null;
};

/**
 * NFSMW's world effects in GLSL (IDI_WORLD_FX, IDI_WORLDNORMALMAP_FX, IDI_WORLDREFLECT_FX, IDI_GLOSSYWINDOW_FX,
 * IDI_TREE_FX; the shadow map left out; the fog of their vertex shaders while `NfsuFog` is on: the ambient term x the
 * extinction exp(-s (Br + Bm)) over s = min(the eye's distance x FOGVALUE 4, 2500), the light the sunny sky scatters
 * into the view over s added to the result, as the sky's), with `NFSMW_SUNNY_LIGHTING` A (ambient), D
 * (sun), S, P (specular), L (towards the sun), E (towards the eye), N the vertex normal, c the vertex colour:
 * - world, tree: 2 x texel x (c x A + max(N.L, 0) x D), the lighting per vertex; alpha texel alpha x c alpha (tree:
 *   texel alpha);
 * - glossywindow: 2 x (texel x (c x A + max(N.L, 0) x D) + 2 x texel alpha x max(R.E, 0)^10) + texel alpha x the
 *   reflection, R = L mirrored about N, per vertex; alpha the texel's;
 * - worldnormalmap: per pixel, n the normal map's (2 x texel - 1) in the tangent frame (tangent dP/du, bitangent dP/dv
 *   in the game's texture space, as its stored tangents: from the screen derivatives here), 2 x (texel x c x A + texel
 *   x max(n.L, 0) x D + max(R.E, 0)^P x S x specular texel), R = L mirrored about n; alpha texel alpha x c alpha;
 * - worldreflect: as worldnormalmap with the specular texel doubled, plus the reflection x texel alpha x c alpha x
 *   specular texel red x the wetness; alpha 1;
 * - sky (IDI_SKYBOX_FX, SKYDOME_XENON): the light scattered into the view (`NFSMW_SKY_BR`, per vertex as its vertex
 *   shader: (FOG_CONST_1 (1 + cos^2) + FOG_CONST_2 HG) / (Br + Bm) x (1 - 2^(-21640.4 (Br + Bm))) x FogInLightScatter,
 *   cos the angle between the sun and the eye seen from the vertex), under the clouds: pass 0 a = 2 x CloudIntensity.x x
 *   the alphas of the dome's texture at U - 0.4 x CloudScroll and U - (0.2 x CloudScroll + 0.3), colour (texel +
 *   SKY_TEXTURE_MISC_1 on the second coordinates) / 2 x a + the scattered light x (1 - a); passes 1 and 2 blend
 *   SKY_TEXTURE_MISC_2 (U - CloudScroll) by its alpha x CloudIntensity.y and SKY_TEXTURE_MISC_3 (second coordinates) by
 *   its alpha x CloudIntensity.z.
 */
const nfsmwColorGlsl = (effect: NfsuEffect) => {
  const lit = `vNfsmwLight`;
  switch (effect) {
    case 'worldnormalmap':
    case 'worldreflect': {
      const reflect = effect === 'worldreflect';
      return `
          vec3 N = normalize( vNfsmwNormal );
          // the tangent frame from the screen derivatives; the game's bitangent runs along its v, the export's opposite
          vec3 q0 = dFdx( vNfsuWorld );
          vec3 q1 = dFdy( vNfsuWorld );
          vec2 st0 = dFdx( uv );
          vec2 st1 = dFdy( uv );
          vec3 q1perp = cross( q1, N );
          vec3 q0perp = cross( N, q0 );
          vec3 T = q1perp * st0.x + q0perp * st1.x;
          vec3 B = q1perp * st0.y + q0perp * st1.y;
          float det = max( dot( T, T ), dot( B, B ) );
          float scale = det == 0.0 ? 0.0 : inversesqrt( det );
          vec3 m = texture2D( nfsmwNormalMap, uv ).rgb * 2.0 - 1.0;
          vec3 n = normalize( T * scale * m.x - B * scale * m.y + N * m.z );
          vec3 L = nfsmwSunDirection;
          vec3 E = normalize( cameraPosition - vNfsuWorld );
          float nl = dot( n, L );
          vec3 R = 2.0 * nl * n - L;
          vec4 specularTexel = texture2D( nfsmwSpecularMap, uv );
          vec3 specular = pow( clamp( dot( R, E ), 0.0, 1.0 ), ${NFSMW_SUNNY_LIGHTING.specularPower.toFixed(1)} )
            * ${vec3Glsl(NFSMW_SUNNY_LIGHTING.specular)} * specularTexel.rgb${reflect ? ' * 2.0' : ''};
          vec3 rgb = texel.rgb * c.rgb * ${vec3Glsl(NFSMW_SUNNY_LIGHTING.ambient)} * vNfsmwExtinction
            + texel.rgb * clamp( nl, 0.0, 1.0 ) * ${vec3Glsl(NFSMW_SUNNY_LIGHTING.diffuse)} + specular;
          ${
            reflect
              ? `vec3 reflected = nfsuHasSky > 0.5
            ? sRGBTransferOETF( vec4( textureCube( nfsuCube, nfsuCubeMatrix * reflect( -E, n ) ).rgb, 1.0 ) ).rgb
            : vec3( 0.0 );
          rgb += reflected * texel.a * c.a * specularTexel.r * ${NFSMW_SUNNY_LIGHTING.wetness.toFixed(1)};
          nfsuOut = vec4( clamp( rgb * 2.0, 0.0, 1.0 ), 1.0 );`
              : 'nfsuOut = vec4( clamp( rgb * 2.0, 0.0, 1.0 ), clamp( texel.a * c.a, 0.0, 1.0 ) );'
          }`;
    }
    case 'glossywindow':
      return `
          vec3 N = normalize( vNfsmwNormal );
          vec3 E = normalize( cameraPosition - vNfsuWorld );
          vec3 reflected = nfsuHasSky > 0.5
            ? sRGBTransferOETF( vec4( textureCube( nfsuCube, nfsuCubeMatrix * reflect( -E, N ) ).rgb, 1.0 ) ).rgb
            : vec3( 0.0 );
          vec3 rgb = 2.0 * ( texel.rgb * ${lit} + 2.0 * texel.a * vec3( vNfsmwSpecular ) ) + texel.a * reflected;
          nfsuOut = vec4( clamp( rgb, 0.0, 1.0 ), texel.a );`;
    case 'sky':
      return `
          #ifdef USE_MAP
          float cloudScroll = nfsmwClock * ${NFSMW_CLOUD_SCROLL_PER_SECOND.toFixed(3)};
          vec4 t0 = nfsuMapTexel( vec2( vMapUv.x - 0.4 * cloudScroll, vMapUv.y ) );
          vec4 t2 = nfsuMapTexel( vec2( vMapUv.x - ( 0.2 * cloudScroll + 0.3 ), vMapUv.y ) );
          vec4 t1 = texture2D( nfsmwSkyMisc1, vNfsmwUv1 );
          float a = clamp( t0.a * t2.a * 2.0 * ${NFSMW_CLOUD_INTENSITY[0].toFixed(6)}, 0.0, 1.0 );
          vec3 rgb = ( t1.rgb + t0.rgb ) * 0.5 * a + ( 1.0 - a ) * ${lit};
          vec4 m2 = texture2D( nfsmwSkyMisc2, vec2( vMapUv.x - cloudScroll, vMapUv.y ) );
          rgb = mix( rgb, m2.rgb, m2.a * ${NFSMW_CLOUD_INTENSITY[1].toFixed(6)} );
          vec4 m3 = texture2D( nfsmwSkyMisc3, vNfsmwUv1 );
          rgb = mix( rgb, m3.rgb, m3.a * ${NFSMW_CLOUD_INTENSITY[2].toFixed(6)} );
          nfsuOut = vec4( clamp( rgb, 0.0, 1.0 ), 1.0 );
          #else
          nfsuOut = vec4( ${lit}, 1.0 );
          #endif`;
    default:
      return `nfsuOut = clamp( vec4( texel.rgb * ${lit} * 2.0, texel.a${effect === 'tree' ? '' : ' * c.a'} ), 0.0, 1.0 );`;
  }
};

/**
 * The vertex values of NFS HP2 PS2's VU1 passes (SLUS_203.62 .vutext 0x3d), the vertex colour `c` (0..1 stored values,
 * 0x80 the GS's 1.0) at hand:
 * - .vutext 0x2c4: the ray from the eye to the vertex reflected by the game normal (not normalized, 2 N.V), times
 *   NFS6_PS2_RSQRT of its squared length; the eye the world's light context's (`Nfs6Ps2Passes.eye`) for the specular
 *   pass (the roads: meshes without a matrix), the camera's for the environment map (the objects' light context,
 *   StuffScenery 0x150eb8: the camera position);
 * - specular (0xc3): the vertex alpha of the main pass q3.z + q3.w x S, S = ps2Pow(max(R.L0, q0.z), q3.xy) of light 0
 *   (`NFS6_PS2_SUN_DIRECTION`), truncated in 0..255;
 * - environment (0x42b): its alpha q1.w + q2.w x R'z (the reflection's z in the environment map view: towards the
 *   camera), truncated, its low byte (nfs6Ps2EnvAlpha)
 */
function nfs6Ps2PassesVertexGlsl(specular: boolean, environment: boolean): string {
  const sun = new Vector3(...NFS6_PS2_SUN_DIRECTION).normalize();
  return `{
            vec3 ps2N = mat3( nfsuModel ) * normal;
            ps2N = length( ps2N ) > 0.0 ? normalize( ps2N ) * length( normal ) : vec3( 0.0 );
            vec3 ps2V = vNfsuWorld - ${specular ? 'ps2Eye' : 'cameraPosition'};
            vec3 ps2R = ps2V - 2.0 * dot( ps2N, ps2V ) * ps2N;
            ps2R *= ps2Pow( dot( ps2R, ps2R ), vec2( ${NFS6_PS2_RSQRT[0].toFixed(1)}, ${NFS6_PS2_RSQRT[1].toFixed(1)} ) );
            vPs2Reflect = ps2R;
            ${
              specular
                ? `if ( ps2SpecularOn > 0.5 ) {
              vec3 l0 = vec3( ${sun.x.toFixed(6)}, ${sun.y.toFixed(6)}, ${sun.z.toFixed(6)} );
              float s = ps2Pow( max( dot( ps2R, l0 ), ps2Vectors[ 0 ].z ), ps2Vectors[ 3 ].xy );
              vNfsuColor.a = floor( clamp( ps2Vectors[ 3 ].z + ps2Vectors[ 3 ].w * s, 0.0, 255.0 ) ) / 255.0;
            }`
                : ''
            }
            ${
              environment
                ? `vPs2EnvAlpha = mod( trunc( ps2Vectors[ 1 ].w
              + ps2Vectors[ 2 ].w * dot( ps2R, vec3( viewMatrix[ 0 ][ 2 ], viewMatrix[ 1 ][ 2 ], viewMatrix[ 2 ][ 2 ] ) ) ), 256.0 );`
                : 'vPs2EnvAlpha = 0.0;'
            }
          }`;
}

/**
 * NFS HP2 PS2's passes after the main one, in one pass here, `nfsuOut` the main pass (display values, its alpha As /
 * 128 of texel alpha x vertex alpha):
 * - specular (GIF tag 0x320, View_UploadVuState 0x10ac50): SPECULARFALLOFF at the part's texture coordinates x the
 *   vertex colour (TFX modulate) added by the destination alpha (ALPHA 0x58: Cs x Ad + Cd), Ad the main pass's alpha;
 * - environment (GIF tag 0x318): the sphere map at the reflection x 128 (the colour of a texture without
 *   `vertex_lit_env`) added by its vertex alpha (ALPHA_2 0x48: Cs x As + Cd, the map's texel alpha 0x80);
 * a blended part's passes added after the blend (divided by its alpha here)
 */
function nfs6Ps2PassesFragmentGlsl(specular: boolean, environment: boolean, opaque: boolean): string {
  return `{
            vec3 ps2Add = vec3( 0.0 );
            ${
              specular
                ? `if ( ps2SpecularOn > 0.5 ) {
              #ifdef USE_MAP
              vec3 falloff = floor( texture2D( ps2SpecularMap, vMapUv ).rgb * 255.0 + 0.5 ) / 255.0;
              ps2Add += falloff * c.rgb * 2.0 * ( texel.a * c.a * 2.0 );
              #endif
            }`
                : ''
            }
            ${
              environment
                ? `if ( ps2EnvironmentOn > 0.5 ) {
              vec3 envTexel = sRGBTransferOETF( vec4( textureCube( ps2Environment, normalize( vPs2Reflect ) ).rgb, 1.0 ) ).rgb;
              ps2Add += envTexel * vPs2EnvAlpha / 128.0;
            }`
                : ''
            }
            nfsuOut.rgb = ${opaque ? 'clamp( nfsuOut.rgb + ps2Add, 0.0, 1.0 )' : 'nfsuOut.rgb + ps2Add / max( nfsuOut.a, 1.0 / 255.0 )'};
          }`;
}

/**
 * The game's effects in the shader of a material (three.js' lighting, tone mapping and alpha test not used), in 8-bit
 * display values as the D3D pixel shaders work:
 * - NFSU / NFSU2 world (NFSU fx\world.efx, NFSU2 IDI_WORLD_FX): texel x vertex colour x 2, saturated; alpha texel alpha
 *   x vertex alpha x `alphaFactor` (`nfsuGameRules`);
 * - NFSU / NFSU2 worldreflect (fx\worldreflect.efx, IDI_WORLDREFLECT_FX): that plus the reflected scene x vertex alpha
 *   x texel alpha, alpha 1; the reflected scene the world's road reflection (`NfsuReflection`) at the pixel's place on
 *   the screen;
 * - NFSU / NFSU2 worldbone / car: the vertex colour is not read, the vertex is lit (worldbone: harmonics x diffuse scale
 *   x texel x 2);
 * - NFSU2 runwaylight (IDI_RUNWAYLIGHT_FX): world with the texture's U clamped (AddressU CLAMP);
 * - NFSMW: `nfsmwColorGlsl` (its worldbone and car drawn as world).
 * The alpha test discards alpha <= `alphaReference`; a part drawn without blending writes alpha 1 (the game's alpha
 * only tests there, the canvas is composited with it). Drawn from both sides (the effects' CullMode NONE; NFSMW culls the
 * back faces of some textures: `NfsuObjectShading.cull`). Scrolling textures move their texture coordinates by
 * `nfsuScrollOffset` (the uniform nfsuUvOffset).
 * SKIPPED: without a world's road reflection (a mesh in the model editor; NFSMW's glossy windows: the texture
 * WINDOWREFLECTION), the reflection is the scene's sky in the direction of the view ray mirrored about the triangle; the harmonic lighting coefficients (HarmonicCoeff, DiffuseMin / DiffuseRange) are run-time values, here the
 * mean of the scene's sky above and below the horizon by the normal's height (grey 0.5 without a sky); NFSU2's skymorph
 * (IDI_SKYMORPH_FX: the world formula on a blend of the texture and a run-time one, alpha doubled), drawn for a model
 * "SKYDOME" no file holds; fog without `NfsuFog` (NFSU2's world gives it: `nfsu2Fog`; NFSMW's light scattering of its
 * world effects); NFSMW's shadow maps, the light
 * materials of its car and worldbone effects and its visual treatment (a colour grading of the screen); NFSU2's
 * headlight variants (worldheadlight*: the player's headlights projected on the world) and depth of field pass (the
 * focal range written to the alpha channel, by NFSU2's worldbone in its only pass: here its texel alpha); filtering of
 * the texels in linear values (D3D filters the stored values)
 */
function nfsuEffectInShader(
  material: Material,
  scene: SceneUniforms,
  uvOffset: { value: Vector2 },
  setup: EffectSetup,
) {
  const { effect, alphaTest, srgb, clamp, opaque } = setup;
  const { alphaFactor, alphaReference } = nfsuGameRules(setup.game);
  const nfsmw = setup.game === 'nfsmw';
  const nfsuLit = !nfsmw && (effect === 'worldbone' || effect === 'car');
  const nfsmwSky = nfsmw && effect === 'sky';
  const fogged = !!setup.fog && !nfsmw && (effect === 'world' || effect === 'worldreflect' || effect === 'runwaylight');
  // NFSMW: the fog of the world effects' vertex shaders (the sky scatters its own light)
  const nfsmwFogged = !!setup.fog && nfsmw && effect !== 'sky';
  // NFSU / NFSU2 worldreflect in a world drawing the road reflection
  const reflected = !!setup.reflection && !nfsmw && effect === 'worldreflect';
  // NFS HP2 PS2: the VU1 passes of the part's draw groups
  const ps2 = setup.game === 'nfs6_ps2' && setup.ps2 && setup.ps2Passes ? setup.ps2 : null;
  const ps2Specular = !!ps2?.specular && !!setup.ps2SpecularMap;
  const ps2Environment = !!ps2?.environment;
  const previous = material.onBeforeCompile;
  const previousKey = material.customProgramCacheKey;
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    Object.assign(shader.uniforms, {
      ...scene.sky,
      nfsuUvOffset: uvOffset,
      nfsmwSunDirection: scene.sunDirection,
      nfsmwNormalMap: { value: setup.normalMap },
      nfsmwSpecularMap: { value: setup.specularMap },
      nfsmwSkyMisc1: { value: setup.skyTextures?.[0] ?? null },
      nfsmwSkyMisc2: { value: setup.skyTextures?.[1] ?? null },
      nfsmwSkyMisc3: { value: setup.skyTextures?.[2] ?? null },
      nfsuFog: setup.fog
        ? {
            get value() {
              return setup.fog!.value;
            },
          }
        : { value: new Vector4() },
      nfsuFogColor: setup.fog
        ? {
            get value() {
              return setup.fog!.color;
            },
          }
        : { value: new Vector3() },
      nfsmwSwayOn: setup.windSway ?? { value: 1 },
      nfsuReflected: setup.reflection
        ? {
            get value() {
              return setup.reflection!.texture.value;
            },
          }
        : { value: null },
      nfsuReflectedViewport: setup.reflection
        ? {
            get value() {
              return setup.reflection!.viewport.value;
            },
          }
        : { value: new Vector4(0, 0, 1, 1) },
    });
    if (ps2) {
      const passes = setup.ps2Passes!;
      Object.assign(shader.uniforms, {
        ps2Vectors: { value: [0, 4, 8, 12].map(k => new Vector4(...ps2.vectors.slice(k, k + 4))) },
        ps2Eye: passes.eye,
        ps2Environment: passes.environment,
        ps2SpecularOn: passes.specular,
        ps2EnvironmentOn: passes.environmentShown,
        ps2SpecularMap: { value: setup.ps2SpecularMap ?? null },
      });
    }
    const start = performance.now();
    shader.uniforms['nfsmwClock'] = {
      get value() {
        return setup.clock ? setup.clock() : (performance.now() - start) / 1000;
      },
    };
    shader.uniforms['nfsuMapSrgb'] = nfsuMapSrgbUniform(material);
    shader.vertexShader = shader.vertexShader
      .replace(
        '#include <fog_pars_vertex>',
        `#include <fog_pars_vertex>
        ${NFSU_SKY_GLSL}
        uniform vec3 nfsmwSunDirection;
        varying vec4 vNfsuColor;
        varying vec3 vNfsuWorld;
        varying vec3 vNfsmwNormal;
        varying vec3 vNfsmwLight;
        varying float vNfsmwSpecular;
        uniform float nfsmwClock;
        varying vec2 vNfsmwUv1;
        varying float vNfsuFogDepth;
        varying vec3 vNfsmwExtinction;
        varying vec3 vNfsmwInscatter;
        uniform vec4 nfsuFog;
        mat3 nfsmwSwayRotation = mat3( 1.0 );
        ${nfsmwSky ? '#ifndef USE_UV1\n        attribute vec2 uv1;\n        #endif' : ''}
        ${setup.sway ? nfsmwSwayGlsl : ''}
        ${
          ps2
            ? `uniform vec4 ps2Vectors[ 4 ];
        uniform vec3 ps2Eye;
        uniform float ps2SpecularOn;
        varying vec3 vPs2Reflect;
        varying float vPs2EnvAlpha;
        // the VU1's power of a float bit pattern (nfs6Ps2Pow)
        float ps2Pow( float x, vec2 q ) {
          return intBitsToFloat( int( float( floatBitsToInt( x ) ) * q.x + q.y ) );
        }`
            : ''
        }
        ${SCENE_SKY_MEAN_GLSL}`,
      )
      .replace(
        '#include <begin_vertex>',
        `#include <begin_vertex>
        ${
          setup.sway
            ? `#ifdef USE_INSTANCING
        nfsmwSwayRotation = nfsmwSway( instanceMatrix, mod( nfsmwClock * ${NFSMW_WIND_DEGREES_PER_SECOND.toFixed(1)}, 360.0 ) );
        transformed = nfsmwSwayRotation * transformed;
        #endif`
            : ''
        }`,
      )
      .replace(
        '#include <fog_vertex>',
        `#include <fog_vertex>
        {
          // an instance of an InstancedMesh (NFSMW's world objects) placed by its instance matrix
          #ifdef USE_INSTANCING
          mat4 nfsuModel = modelMatrix * instanceMatrix;
          #else
          mat4 nfsuModel = modelMatrix;
          #endif
          vNfsuWorld = ( nfsuModel * vec4( transformed, 1.0 ) ).xyz;
          vNfsuFogDepth = -mvPosition.z;
          // the vertex colour as stored, 0..1 (OBJ colours are sRGB to three.js)
          #if defined( USE_COLOR_ALPHA )
          vec4 c = color;
          #elif defined( USE_COLOR )
          vec4 c = vec4( color.rgb, 1.0 );
          #else
          vec4 c = vec4( 0.5 );
          #endif
          ${srgb ? 'c.rgb = mix( c.rgb * 12.92, pow( max( c.rgb, 0.0 ), vec3( 1.0 / 2.4 ) ) * 1.055 - 0.055, step( 0.0031308, c.rgb ) );' : ''}
          ${
            nfsuLit
              ? `{
            // lit: the sky above and below the horizon by the normal's height, 0.5 without a sky
            vec3 n = mat3( nfsuModel ) * normal;
            float up = length( n ) > 0.0 ? normalize( n ).z * 0.5 + 0.5 : 0.5;
            vec3 light = nfsuHasSky > 0.5
              ? mix( sceneSkyMean( nfsuCube, nfsuCubeMatrix, -1.0 ), sceneSkyMean( nfsuCube, nfsuCubeMatrix, 1.0 ), up )
              : vec3( 0.5 );
            // the texel alpha passes as it is (NFSU2's worldbone writes the focal range instead: SKIPPED)
            c = vec4( light, ${(1 / alphaFactor).toFixed(1)} );
          }`
              : ''
          }
          vNfsuColor = floor( c * 255.0 + 0.5 ) / 255.0;
          ${ps2 ? nfs6Ps2PassesVertexGlsl(ps2Specular, ps2Environment) : ''}
          vNfsmwExtinction = vec3( 1.0 );
          vNfsmwInscatter = vec3( 0.0 );
          ${nfsmwSky ? 'vNfsmwUv1 = uv1;' : ''}
          ${
            nfsmwSky
              ? `{
            // NFSMW's sky: the light scattered into the view at the vertex
            vec3 eye = normalize( cameraPosition - vNfsuWorld );
            float cosT = dot( normalize( nfsmwSunDirection ), eye );
            vec3 br = ${vec3Glsl(NFSMW_SKY_BR)};
            vec3 bm = ${vec3Glsl(NFSMW_SKY_BM)};
            float g = ${NFSMW_SKY_FALLOFF.toFixed(2)};
            float hg = ( 1.0 - g ) * ( 1.0 - g ) * pow( max( 1.0 + g * g - 2.0 * g * cosT, 1e-6 ), -1.5 );
            vec3 scattered = ( br * ${(3 / (16 * Math.PI)).toFixed(6)} * ( 1.0 + cosT * cosT ) + bm * ${(1 / (4 * Math.PI)).toFixed(6)} * hg )
              / ( br + bm ) * ( 1.0 - exp2( -21640.4 * ( br + bm ) ) ) * ${NFSMW_SKY_IN_LIGHT_SCATTER.toFixed(1)};
            vNfsmwLight = clamp( scattered, 0.0, 1.0 );
            vNfsmwNormal = vec3( 0.0, 0.0, 1.0 );
            vNfsmwSpecular = 0.0;
          }`
              : nfsmw
                ? `{
            // NFSMW's lighting per vertex: the vertex colour x the ambient, the sun by the normal
            vec3 n = mat3( nfsuModel ) * ( nfsmwSwayRotation * normal );
            vNfsmwNormal = length( n ) > 0.0 ? normalize( n ) : vec3( 0.0, 0.0, 1.0 );
            vec3 L = nfsmwSunDirection;
            float nl = dot( vNfsmwNormal, L );
            ${
              nfsmwFogged
                ? `if ( nfsuFog.w > 0.5 ) {
              // the fog of the world effects' vertex shaders: the ambient light dimmed by the extinction over the eye's
              // distance x FOGVALUE (at most 2500), the light the sunny sky scatters into the view added
              vec3 toEye = cameraPosition - vNfsuWorld;
              float s = clamp( length( toEye ) * ${NFSMW_FOG_DISTANCE_SCALE.toFixed(1)}, 0.0, 2500.0 );
              vec3 br = ${vec3Glsl(NFSMW_SKY_BR)};
              vec3 bm = ${vec3Glsl(NFSMW_SKY_BM)};
              vNfsmwExtinction = exp( -s * ( br + bm ) );
              float cosT = dot( L, normalize( toEye ) );
              float g = ${NFSMW_SKY_FALLOFF.toFixed(2)};
              float hg = ( 1.0 - g ) * ( 1.0 - g ) * pow( max( 1.0 + g * g - 2.0 * g * cosT, 1e-6 ), -1.5 );
              vNfsmwInscatter = clamp(
                ( br * ${(3 / (16 * Math.PI)).toFixed(6)} * ( 1.0 + cosT * cosT ) + bm * ${(1 / (4 * Math.PI)).toFixed(6)} * hg )
                  / ( br + bm ) * ( 1.0 - vNfsmwExtinction ) * ${NFSMW_SKY_IN_LIGHT_SCATTER.toFixed(1)},
                0.0,
                1.0
              );
            }`
                : ''
            }
            vNfsmwLight = vNfsuColor.rgb * ${vec3Glsl(NFSMW_SUNNY_LIGHTING.ambient)} * vNfsmwExtinction
              + clamp( nl, 0.0, 1.0 ) * ${vec3Glsl(NFSMW_SUNNY_LIGHTING.diffuse)};
            vec3 E = normalize( cameraPosition - vNfsuWorld );
            float re = clamp( dot( 2.0 * nl * vNfsmwNormal - L, E ), 0.0, 1.0 );
            vNfsmwSpecular = pow( re, 10.0 );
          }`
                : ''
          }
        }`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <fog_pars_fragment>',
        `#include <fog_pars_fragment>
        ${NFSU_SKY_GLSL}
        uniform vec2 nfsuUvOffset;
        uniform vec3 nfsmwSunDirection;
        uniform sampler2D nfsmwNormalMap;
        uniform sampler2D nfsmwSpecularMap;
        uniform sampler2D nfsmwSkyMisc1;
        uniform sampler2D nfsmwSkyMisc2;
        uniform sampler2D nfsmwSkyMisc3;
        uniform float nfsmwClock;
        varying vec2 vNfsmwUv1;
        uniform vec4 nfsuFog;
        uniform vec3 nfsuFogColor;
        ${reflected ? 'uniform sampler2D nfsuReflected;\n        uniform vec4 nfsuReflectedViewport;' : ''}
        ${
          ps2
            ? `uniform samplerCube ps2Environment;
        uniform float ps2EnvironmentOn;
        uniform float ps2SpecularOn;
        uniform sampler2D ps2SpecularMap;
        varying vec3 vPs2Reflect;
        varying float vPs2EnvAlpha;`
            : ''
        }
        varying float vNfsuFogDepth;
        varying vec3 vNfsmwExtinction;
        varying vec3 vNfsmwInscatter;
        ${NFSU_MAP_TEXEL_GLSL}
        varying vec4 vNfsuColor;
        varying vec3 vNfsuWorld;
        varying vec3 vNfsmwNormal;
        varying vec3 vNfsmwLight;
        varying float vNfsmwSpecular;`,
      )
      .replace(
        '#include <opaque_fragment>',
        `#include <opaque_fragment>
        {
          #ifdef USE_MAP
          vec2 uv = vMapUv + nfsuUvOffset;
          ${
            clamp[0] || clamp[1]
              ? `{
            // D3D's CLAMP addressing on a repeating texture: kept within the outer texel centres
            vec2 halfTexel = 0.5 / vec2( textureSize( map, 0 ) );
            ${clamp[0] ? 'uv.x = clamp( uv.x, halfTexel.x, 1.0 - halfTexel.x );' : ''}
            ${clamp[1] ? 'uv.y = clamp( uv.y, halfTexel.y, 1.0 - halfTexel.y );' : ''}
          }`
              : ''
          }
          vec4 texel = nfsuMapTexel( uv );
          #else
          vec2 uv = vec2( 0.0 );
          vec4 texel = vec4( 1.0 );
          #endif
          texel = floor( texel * 255.0 + 0.5 ) / 255.0;
          vec4 c = vNfsuColor;
          vec4 nfsuOut;
          ${
            nfsmw
              ? nfsmwColorGlsl(effect)
              : `nfsuOut = clamp( vec4( texel.rgb * c.rgb * 2.0, texel.a * c.a * ${alphaFactor.toFixed(1)} ), 0.0, 1.0 );`
          }
          ${
            nfsmwFogged
              ? `// the light scattered into the view (2 x the lit colour + the in-scatter)
          nfsuOut.rgb = clamp( nfsuOut.rgb + vNfsmwInscatter, 0.0, 1.0 );`
              : ''
          }
          if ( ${alphaTest ? '1' : '0'} == 1 && floor( nfsuOut.a * 255.0 + 0.5 ) <= ${alphaReference.toFixed(1)} ) {
            discard;
          }
          ${ps2 ? nfs6Ps2PassesFragmentGlsl(ps2Specular, ps2Environment, opaque) : ''}
          ${
            reflected
              ? `{
            // the reflection view's render at the pixel's place on the screen (display values: an sRGB target), by the
            // vertex and texel alphas
            vec2 screen = ( gl_FragCoord.xy - nfsuReflectedViewport.xy ) / nfsuReflectedViewport.zw;
            vec3 reflected = sRGBTransferOETF( texture2D( nfsuReflected, screen ) ).rgb;
            nfsuOut = vec4( clamp( nfsuOut.rgb + c.a * texel.a * reflected, 0.0, 1.0 ), 1.0 );
          }`
              : !nfsmw && effect === 'worldreflect'
                ? `{
            // the scene mirrored about the triangle, by the vertex and texel alphas
            vec3 n = normalize( cross( dFdx( vNfsuWorld ), dFdy( vNfsuWorld ) ) );
            vec3 v = normalize( vNfsuWorld - cameraPosition );
            vec3 reflected = nfsuHasSky > 0.5
              ? sRGBTransferOETF( vec4( textureCube( nfsuCube, nfsuCubeMatrix * reflect( v, n ) ).rgb, 1.0 ) ).rgb
              : vec3( 0.0 );
            nfsuOut = vec4( clamp( nfsuOut.rgb + c.a * texel.a * reflected, 0.0, 1.0 ), 1.0 );
          }`
                : ''
          }
          ${
            fogged
              ? `if ( nfsuFog.w > 0.5 ) {
            // D3D's vertex fog: the pixel blended towards the fog colour
            float f = clamp( ( nfsuFog.x - vNfsuFogDepth ) * nfsuFog.y, nfsuFog.z, 1.0 );
            nfsuOut.rgb = mix( nfsuFogColor, nfsuOut.rgb, f );
          }`
              : ''
          }
          // without blending the game's alpha tests only: a pixel written opaque (the vertex alpha of NFSMW's terrain and
          // walls is a mask, 0..127 on many)
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( nfsuOut.rgb, 1.0 ) ).rgb, ${setup.opaque ? '1.0' : 'nfsuOut.a'} );
        }`,
      );
  };
  material.customProgramCacheKey = () =>
    `${previousKey.call(material)}|nfsu-${setup.game ?? 'nfsu'}-${effect}-${alphaTest ? 'test' : 'none'}-` +
    `${srgb ? 'srgb' : 'linear'}-${clamp[0] ? 'u' : ''}${clamp[1] ? 'v' : ''}-${opaque ? 'opaque' : 'alpha'}` +
    `${setup.sway ? '-sway' : ''}${fogged || nfsmwFogged ? '-fog' : ''}${reflected ? '-reflected' : ''}` +
    `${ps2Specular ? '-ps2specular' : ''}${ps2Environment ? '-ps2environment' : ''}`;
  material.needsUpdate = true;
}

/** Options of NfsuMeshController */
export type NfsuMeshOptions = {
  // vertex colours read by three.js' OBJLoader (sRGB values to linear); a GLB's COLOR_0 are the raw values / 255
  srgbVertexColors?: boolean;
  // NFSMW: towards the sun in the world (z up), the game's (`NFSMW_SUNNY_LIGHTING`) when absent
  sunDirection?: [number, number, number];
  // the texture of "textures/<name>.png" (NFSMW's normal and specular maps), shared by the meshes of a world: by
  // default each controller loads its own
  texture?: (name: string) => Texture | null;
  // a frame of an animated texture, "textures/<name>.png" as loaded, shared by the meshes of a world: by default each
  // controller loads its own (the controller draws copies of it, `TextureAnimationFrames`)
  frameTexture?: (name: string) => Promise<Texture>;
  // the world clock in seconds the scrolling and animated textures move by (a world's race time,
  // `TrackController.raceTime`); by default the seconds since the controller was made
  clock?: () => number;
  // NFSU2: the world's fog, shared by its controllers (`NfsuFog`)
  fog?: NfsuFog;
  // NFSU / NFSU2: the world's road reflection, shared by its controllers (`NfsuReflection`): worldreflect adds it
  reflection?: NfsuReflection;
  // NFSMW: the world's wind sway switch, shared by its controllers (1 swayed as the game, 0 still)
  windSway?: { value: number };
  // NFS HP2 PS2: the values the world's VU1 passes share (`Nfs6Ps2Passes`)
  ps2Passes?: Nfs6Ps2Passes;
};

/**
 * NFS Underground, NFS Underground 2 and NFS Most Wanted models exported by TailsLab's NfsuSolidSerializer (props,
 * scenery objects) drawn with the game's effects (`nfsuEffectInShader`): the objects of "model.json" `objects` get a
 * material of their own, their scrolling and animated textures move with the time (the world clock of the game: seconds
 * since the controller was made; the game draws an animation only when every frame is in the texture pack loaded last,
 * not checked). `baseUrl`: the folder of model.json (the animation frames' textures and NFSMW's normal and specular
 * maps are in its "textures/"). Depends only on three.js, so it can be reused outside the GUI
 */
export class NfsuMeshController {
  private readonly scene = new SceneUniforms();
  private readonly materials: Material[] = [];
  private readonly textures: Texture[] = [];
  private readonly animations: TextureAnimationFrames[] = [];
  private readonly textureLoader = new AssetTextureLoader();
  private readonly start = performance.now();

  /** Whether the export has the game's shading (model.json "objects") */
  readonly hasGameShading: boolean;

  constructor(
    mesh: Object3D,
    readonly info: NfsuModelInfo,
    private readonly baseUrl: string = '',
    private readonly options: NfsuMeshOptions = {},
  ) {
    if (options.sunDirection) {
      this.scene.sunDirection.value.set(...options.sunDirection).normalize();
    }
    let shaded = false;
    mesh.traverse(o => {
      if (!(o instanceof Mesh) || o.material instanceof Array) {
        return;
      }
      const shading = info.objects?.[o.name] || info.objects?.[o.parent?.name || ''];
      if (!shading) {
        return;
      }
      shaded = true;
      this.shade(o, shading, !!options.srgbVertexColors);
    });
    this.hasGameShading = shaded;
  }

  private texture(name: string | undefined): Texture | null {
    if (!name) {
      return null;
    }
    if (this.options.texture) {
      return this.options.texture(name);
    }
    const texture = this.textureLoader.load(`${this.baseUrl}textures/${name}.png`);
    this.textures.push(texture);
    return texture;
  }

  private shade(mesh: Mesh, shading: NfsuObjectShading, srgbColors: boolean) {
    const material = (mesh.material as Material).clone();
    mesh.material = material;
    this.materials.push(material);
    material.side = shading.cull ? FrontSide : DoubleSide;
    material.transparent = shading.blend !== 'none';
    if (shading.blend === 'inverse_multiply') {
      material.blending = CustomBlending;
      material.blendSrc = ZeroFactor;
      material.blendDst = OneMinusSrcColorFactor;
      // the colours only: the canvas's alpha kept (three's canvas is composited with it)
      material.blendSrcAlpha = ZeroFactor;
      material.blendDstAlpha = OneFactor;
    } else {
      material.blending = shading.blend === 'additive' ? AdditiveBlending : NormalBlending;
    }
    material.depthWrite = shading.blend === 'none';
    material.alphaTest = 0;
    material.toneMapped = false;
    if ((mesh.geometry as BufferGeometry).getAttribute('color')) {
      material.vertexColors = true;
    }
    const uvOffset = { value: new Vector2() };
    const normalMap = this.texture(shading.normal_map);
    const specularMap = this.texture(shading.specular_map);
    // a normal-mapped NFSMW object without its maps (not in the files read; the game would not draw it) as world
    const mapped = shading.effect === 'worldnormalmap' || shading.effect === 'worldreflect';
    nfsuEffectInShader(material, this.scene, uvOffset, {
      effect: this.info.game === 'nfsmw' && mapped && !(normalMap && specularMap) ? 'world' : shading.effect,
      game: this.info.game,
      alphaTest: shading.alpha_test,
      srgb: srgbColors,
      clamp: shading.clamp ?? [shading.effect === 'runwaylight', false],
      normalMap,
      specularMap,
      opaque: shading.blend === 'none',
      sway: this.info.game === 'nfsmw' && !!((this.info.flags ?? 0) & 0x80),
      windSway: this.options.windSway,
      clock: this.options.clock,
      fog: this.options.fog,
      reflection: this.options.reflection,
      ps2: shading.ps2,
      ps2Passes: this.options.ps2Passes,
      ps2SpecularMap: shading.ps2?.specular_texture ? this.texture(shading.ps2.specular_texture) : null,
      skyTextures:
        this.info.game === 'nfsmw' && shading.effect === 'sky'
          ? NFSMW_SKY_TEXTURES.map(name => this.texture(name))
          : undefined,
    });
    const map = (material as MeshBasicMaterial).map;
    const frames =
      shading.animation && map
        ? new TextureAnimationFrames(map, shading.animation, name =>
            this.options.frameTexture
              ? this.options.frameTexture(name)
              : // the controller's own: disposed with it
                this.textureLoader.loadAsync(`${this.baseUrl}textures/${name}.png`).then(texture => {
                  this.textures.push(texture);
                  return texture;
                }),
          )
        : null;
    if (frames) {
      this.animations.push(frames);
    }
    const previous = mesh.onBeforeRender;
    mesh.onBeforeRender = (renderer, scene, camera, ...rest) => {
      previous.call(mesh, renderer, scene, camera, ...rest);
      this.updateScene(scene);
      const time = this.options.clock ? this.options.clock() : (performance.now() - this.start) / 1000;
      if (shading.scroll) {
        uvOffset.value.set(...nfsuScrollOffset(shading.scroll, time));
      }
      const frame = frames?.at(time);
      if (frame) {
        (material as MeshBasicMaterial).map = frame;
      }
    };
  }

  /** NFSMW: towards the sun in the world (z up), the light of its world effects */
  set sunDirection(direction: [number, number, number]) {
    this.scene.sunDirection.value.set(...direction).normalize();
  }

  private updateScene(scene: Scene) {
    updateNfsuSky(this.scene.sky, scene);
  }

  dispose() {
    this.materials.forEach(m => m.dispose());
    this.textures.forEach(t => t.dispose());
    this.animations.forEach(a => a.dispose());
  }
}
