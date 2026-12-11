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
  TextureLoader,
  Vector2,
  Vector3,
  ZeroFactor,
} from 'three';
import { SCENE_SKY_MEAN_GLSL, sceneSkyCube } from './scene-sky';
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
};

/**
 * The offset NFSU adds to the texture coordinates of a scrolling texture at `time` seconds of the world clock
 * (Speed1.exe 0x40f3d0, TextureOffset): the fraction (truncated toward zero) of time x speed, the time in steps of
 * `step` for type 2, the fixed offset for type 3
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

/** Uniforms shared by the shaded materials */
class SceneUniforms {
  readonly cube = { value: null as Texture | null };
  readonly cubeMatrix = { value: new Matrix3() };
  readonly hasSky = { value: 0 };
  // NFSMW: towards the sun, world (z up)
  readonly sunDirection = { value: new Vector3(...NFSMW_SUNNY_LIGHTING.sunDirection).normalize() };
}

const vec3Glsl = (v: [number, number, number]) => `vec3( ${v.map(x => x.toFixed(4)).join(', ')} )`;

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
};

/**
 * NFSMW's world effects in GLSL (IDI_WORLD_FX, IDI_WORLDNORMALMAP_FX, IDI_WORLDREFLECT_FX, IDI_GLOSSYWINDOW_FX,
 * IDI_TREE_FX; the fog of their vertex shaders and the shadow map left out), with `NFSMW_SUNNY_LIGHTING` A (ambient), D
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
 * - sky: the texel (the cloud layers, run-time textures, left out).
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
          vec3 rgb = texel.rgb * c.rgb * ${vec3Glsl(NFSMW_SUNNY_LIGHTING.ambient)}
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
      return 'nfsuOut = texel;';
    default:
      return `nfsuOut = clamp( vec4( texel.rgb * ${lit} * 2.0, texel.a${effect === 'tree' ? '' : ' * c.a'} ), 0.0, 1.0 );`;
  }
};

/**
 * The game's effects in the shader of a material (three.js' lighting, tone mapping and alpha test not used), in 8-bit
 * display values as the D3D pixel shaders work:
 * - NFSU / NFSU2 world (NFSU fx\world.efx, NFSU2 IDI_WORLD_FX): texel x vertex colour x 2, saturated; alpha texel alpha
 *   x vertex alpha x `alphaFactor` (`nfsuGameRules`);
 * - NFSU / NFSU2 worldreflect (fx\worldreflect.efx, IDI_WORLDREFLECT_FX): that plus the reflected scene x vertex alpha
 *   x texel alpha, alpha 1;
 * - NFSU / NFSU2 worldbone / car: the vertex colour is not read, the vertex is lit (worldbone: harmonics x diffuse scale
 *   x texel x 2);
 * - NFSU2 runwaylight (IDI_RUNWAYLIGHT_FX): world with the texture's U clamped (AddressU CLAMP);
 * - NFSMW: `nfsmwColorGlsl` (its worldbone and car drawn as world).
 * The alpha test discards alpha <= `alphaReference`; a part drawn without blending writes alpha 1 (the game's alpha
 * only tests there, the canvas is composited with it). Drawn from both sides (the effects' CullMode NONE; NFSMW culls the
 * back faces of some textures: `NfsuObjectShading.cull`). Scrolling textures move their texture coordinates by
 * `nfsuScrollOffset` (the uniform nfsuUvOffset).
 * SKIPPED: the reflection is the game's render of the scene mirrored about the road (ReflectedTex; NFSMW's glossy
 * windows: the texture WINDOWREFLECTION), here the scene's sky in the direction of the view ray mirrored about the
 * triangle; the harmonic lighting coefficients (HarmonicCoeff, DiffuseMin / DiffuseRange) are run-time values, here the
 * mean of the scene's sky above and below the horizon by the normal's height (grey 0.5 without a sky); NFSU2's skymorph
 * (IDI_SKYMORPH_FX: the world formula on a blend of the texture and a run-time one, alpha doubled), drawn for a model
 * "SKYDOME" no file holds; fog (FogValue, NFSMW's light scattering: run-time values); NFSMW's shadow maps, the light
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
  const previous = material.onBeforeCompile;
  const previousKey = material.customProgramCacheKey;
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    Object.assign(shader.uniforms, {
      nfsuCube: scene.cube,
      nfsuCubeMatrix: scene.cubeMatrix,
      nfsuHasSky: scene.hasSky,
      nfsuUvOffset: uvOffset,
      nfsmwSunDirection: scene.sunDirection,
      nfsmwNormalMap: { value: setup.normalMap },
      nfsmwSpecularMap: { value: setup.specularMap },
    });
    shader.uniforms['nfsuMapSrgb'] = {
      get value() {
        return (material as MeshBasicMaterial).map?.colorSpace === SRGBColorSpace ? 1 : 0;
      },
    };
    shader.vertexShader = shader.vertexShader
      .replace(
        '#include <fog_pars_vertex>',
        `#include <fog_pars_vertex>
        uniform samplerCube nfsuCube;
        uniform mat3 nfsuCubeMatrix;
        uniform float nfsuHasSky;
        uniform vec3 nfsmwSunDirection;
        varying vec4 vNfsuColor;
        varying vec3 vNfsuWorld;
        varying vec3 vNfsmwNormal;
        varying vec3 vNfsmwLight;
        varying float vNfsmwSpecular;
        ${SCENE_SKY_MEAN_GLSL}`,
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
          ${
            nfsmw
              ? `{
            // NFSMW's lighting per vertex: the vertex colour x the ambient, the sun by the normal
            vec3 n = mat3( nfsuModel ) * normal;
            vNfsmwNormal = length( n ) > 0.0 ? normalize( n ) : vec3( 0.0, 0.0, 1.0 );
            vec3 L = nfsmwSunDirection;
            float nl = dot( vNfsmwNormal, L );
            vNfsmwLight = vNfsuColor.rgb * ${vec3Glsl(NFSMW_SUNNY_LIGHTING.ambient)}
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
        uniform samplerCube nfsuCube;
        uniform mat3 nfsuCubeMatrix;
        uniform float nfsuHasSky;
        uniform float nfsuMapSrgb;
        uniform vec2 nfsuUvOffset;
        uniform vec3 nfsmwSunDirection;
        uniform sampler2D nfsmwNormalMap;
        uniform sampler2D nfsmwSpecularMap;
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
          vec4 texel = texture2D( map, uv );
          if ( nfsuMapSrgb > 0.5 ) {
            texel = vec4( sRGBTransferOETF( texel ).rgb, texel.a );
          }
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
          if ( ${alphaTest ? '1' : '0'} == 1 && floor( nfsuOut.a * 255.0 + 0.5 ) <= ${alphaReference.toFixed(1)} ) {
            discard;
          }
          ${
            !nfsmw && effect === 'worldreflect'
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
          // without blending the game's alpha tests only: a pixel written opaque (the vertex alpha of NFSMW's terrain and
          // walls is a mask, 0..127 on many)
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( nfsuOut.rgb, 1.0 ) ).rgb, ${setup.opaque ? '1.0' : 'nfsuOut.a'} );
        }`,
      );
  };
  material.customProgramCacheKey = () =>
    `${previousKey.call(material)}|nfsu-${setup.game ?? 'nfsu'}-${effect}-${alphaTest ? 'test' : 'none'}-` +
    `${srgb ? 'srgb' : 'linear'}-${clamp[0] ? 'u' : ''}${clamp[1] ? 'v' : ''}-${opaque ? 'opaque' : 'alpha'}`;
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
  texture?: (name: string) => Texture;
  // the world clock in seconds the scrolling and animated textures move by (a world's race time,
  // `TrackController.raceTime`); by default the seconds since the controller was made
  clock?: () => number;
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
  private readonly textureLoader = new TextureLoader();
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
    });
    const map = (material as MeshBasicMaterial).map;
    const frames =
      shading.animation && map
        ? new TextureAnimationFrames(map, shading.animation, name =>
            this.textureLoader.loadAsync(`${this.baseUrl}textures/${name}.png`),
          )
        : null;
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
    const sky = sceneSkyCube(scene, this.scene.cubeMatrix.value);
    this.scene.cube.value = sky;
    this.scene.hasSky.value = sky ? 1 : 0;
  }

  dispose() {
    this.materials.forEach(m => m.dispose());
    this.textures.forEach(t => t.dispose());
  }
}
