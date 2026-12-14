import {
  DataTexture,
  DoubleSide,
  Material,
  MeshBasicMaterial,
  NormalBlending,
  RGBAFormat,
  Texture,
  Vector2,
  Vector3,
} from 'three';

// a 1 x 1 white texture: a texture of a part that is not loaded draws white
let white: DataTexture | null = null;

function whiteTexture(): DataTexture {
  if (!white) {
    white = new DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1, RGBAFormat);
    white.needsUpdate = true;
  }
  return white;
}

// How NFSHP2.exe draws an NFS Hot Pursuit 2 PC track's meshes: the microcodes of EAGL/eaglrm.o (technique 0 of each,
// ps.1.1; EaglEtt_ReadObject 0x5688f0) and the states of the track models (serializers/misc/nfs6_track.py)

// The fog's density factor of the vertex shaders (2^-(c16.w x the eye depth), c16.w = density x this: fog mode 2 of
// Nfs6Fog_Apply 0x436640, set at 0x567bed)
export const NFS6_FOG_SCALE = 1.2011224;
// The alpha test of the track models' states (GifState_Apply 0x5538e0: GREATER 16) for the microcodes keeping it
export const NFS6_ALPHA_REFERENCE = 16;

// A microcode: `opaque` its technique turns the alpha test off and draws ONE / ZERO (the textures' product), else
// the model's state blends SRCALPHA / INVSRCALPHA after the alpha test; `pixel` the pixel shader's colour of the
// texels of its textures (`t[i]` texture i of the render method, RGBA 0..1) before the vertex colour, null: the
// vertex colour alone; `base` the texture of its stage 0 (the material's `map`: the viewers' unlit mode shows it)
interface Nfs6Microcode {
  opaque: boolean;
  textures: number;
  pixel: ((t: string[]) => string) | null;
  base: number;
}

const SINGLE: Nfs6Microcode = { opaque: false, textures: 1, pixel: t => t[0], base: 0 };
const GOURAUD: Nfs6Microcode = { opaque: false, textures: 0, pixel: null, base: 0 };

// The pixel shaders of technique 0 (texture stage s <- render method texture p, as the techniques bind them): the
// product of the stages, then x the vertex colour (`mul r0, r0, v0`)
export const NFS6_MICROCODES: { [microcode: string]: Nfs6Microcode } = {
  NamedTexture: SINGLE,
  // slot 0; slot 1 (u mirrored) is drawn by no track view
  Mirror: SINGLE,
  EASTexture: SINGLE,
  // the coordinates moved by c17 x c18.x (the scroll x the race seconds)
  ScrollTexture: SINGLE,
  NamedGouraud: GOURAUD,
  EASGouraud: GOURAUD,
  // stage 0 <- 1, stage 1 <- 0 (a shadow map): t1 x t0
  ShadowTexture: { opaque: true, textures: 2, pixel: t => `${t[1]} * ${t[0]}`, base: 1 },
  // stage 0 <- 2, 1 <- 1, 2 <- 0
  TwoShadows: { opaque: true, textures: 3, pixel: t => `${t[2]} * ${t[1]} * ${t[0]}`, base: 2 },
  // stage 0 <- 1, 1 <- 0, 2 <- 2 (the mask): lrp r0, t2.a, t1, t0
  BlendedOverlay: { opaque: true, textures: 3, pixel: t => `mix( ${t[1]}, ${t[0]}, ${t[2]}.a )`, base: 1 },
  // stage 0 <- 2, 1 <- 1, 2 <- 3 (the mask), 3 <- 0 (a shadow map): lrp r0, t2.a, t1, t0; mul r0, r0, t3
  BlendedWithShadow: {
    opaque: true,
    textures: 4,
    pixel: t => `mix( ${t[2]}, ${t[1]}, ${t[3]}.a ) * ${t[0]}`,
    base: 2,
  },
};

/** The microcode drawing a render method (one the game's tracks lack: as NamedTexture with a texture) */
export function nfs6Microcode(shader: string, textures: number): Nfs6Microcode {
  return NFS6_MICROCODES[shader] ?? (textures ? SINGLE : GOURAUD);
}

/**
 * A pixel as the microcode draws it, RGBA 0..1 (display values): its texels (`texels[i]` of texture i), the vertex
 * colour; opaque microcodes write alpha 1. `null`: discarded by the alpha test
 */
export function nfs6TrackPixel(shader: string, texels: number[][], color: number[]): number[] | null {
  const microcode = nfs6Microcode(shader, texels.length);
  const mul = (a: number[], b: number[]) => a.map((x, i) => x * b[i]);
  const mix = (a: number[], b: number[], f: number) => a.map((x, i) => x + (b[i] - x) * f);
  const t = texels;
  let pixel: number[];
  switch (shader) {
    case 'ShadowTexture':
      pixel = mul(t[1], t[0]);
      break;
    case 'TwoShadows':
      pixel = mul(mul(t[2], t[1]), t[0]);
      break;
    case 'BlendedOverlay':
      pixel = mix(t[1], t[0], t[2][3]);
      break;
    case 'BlendedWithShadow':
      pixel = mul(mix(t[2], t[1], t[3][3]), t[0]);
      break;
    default:
      pixel = microcode.pixel ? t[0] : [1, 1, 1, 1];
  }
  const out = mul(pixel, color).map(x => Math.min(1, Math.max(0, x)));
  if (microcode.opaque) {
    return [out[0], out[1], out[2], 1];
  }
  return Math.round(out[3] * 255) <= NFS6_ALPHA_REFERENCE ? null : out;
}

/** The fog's share kept of a pixel at the eye depth `depth` (m): 1 none, 0 the fog colour alone; `density` as applied */
export function nfs6FogFactor(density: number, depth: number): number {
  return Math.min(1, Math.max(0, Math.pow(2, -NFS6_FOG_SCALE * density * depth)));
}

/**
 * The density the game applies of a node's fog (drvpath.ini `[effectsN]`, Nfs6Fog_Apply 0x436640): SunFogDensity x
 * 0.01, the sky's SunFogSkyDensity x SunFogDensity x 0.04; at most 1, none below 0
 */
export function nfs6FogDensity(fog: { density: number; sky_density: number }, sky: boolean): number {
  const density = sky ? fog.sky_density * fog.density * 0.04 : fog.density * 0.01;
  return density < 0 ? 0 : Math.min(1, density);
}

/**
 * Uniforms shared by an NFS6 track's materials: the fog (x the coefficient NFS6_FOG_SCALE x density, y 1 drawn, 0
 * not), its colour (0..1 display values), the race seconds the scrolling textures move by
 */
export interface Nfs6TrackUniforms {
  nfs6Fog: { value: Vector2 };
  nfs6FogColor: { value: Vector3 };
  nfs6Time: { value: number };
}

// what decides the material of a part (`nfs6TrackMaterial`)
export interface Nfs6TrackShading {
  shader: string;
  // the textures of the render method, in its order: null for one not loaded (drawn white)
  textures: (Texture | null)[];
  // a ScrollTexture's coordinates per second
  scroll?: [number, number];
  // the vertex colours: the stored bytes (default), those of three.js' OBJLoader (decoded from sRGB, no alpha: the
  // levelG.o props), none (white)
  colors?: 'bytes' | 'srgb' | 'none';
}

/**
 * A material drawing a part as its microcode does (NFS6_MICROCODES): texels x the vertex colour (no doubling), the
 * alpha test and SRCALPHA / INVSRCALPHA blending of the track states or the opaque technique, the vertex fog blended
 * towards its colour; both sides drawn, depth written. Texture i of the part is read with the coordinates of the
 * geometry's attribute `nfs6Uv<i>` (`nfs6UvAttribute`), the colour of `color` (RGBA); its `map` is the microcode's
 * stage 0 texture, of the geometry's `uv` (`nfs6BaseTexture`)
 */
export function nfs6TrackMaterial(shading: Nfs6TrackShading, uniforms: Nfs6TrackUniforms): Material {
  const microcode = nfs6Microcode(shading.shader, shading.textures.length);
  // every texture the microcode reads, one not given or not loaded white
  const count = Math.min(Math.max(shading.textures.length, microcode.textures), 4);
  const textures = Array.from({ length: count }, (_, i) => shading.textures[i] ?? whiteTexture());
  const colors = shading.colors ?? 'bytes';
  const material = new MeshBasicMaterial({
    side: DoubleSide,
    transparent: true,
    blending: NormalBlending,
    depthWrite: true,
    vertexColors: colors !== 'none',
    toneMapped: false,
    map: shading.textures[microcode.base] ?? null,
  });
  const indices = [...Array(count).keys()];
  const scroll = new Vector2(...(shading.scroll ?? [0, 0]));
  material.onBeforeCompile = shader => {
    indices.forEach(i => (shader.uniforms[`nfs6Map${i}`] = { value: textures[i] }));
    Object.assign(shader.uniforms, uniforms, { nfs6Scroll: { value: scroll } });
    shader.vertexShader = shader.vertexShader
      .replace(
        '#include <common>',
        `#include <common>
        ${indices.map(i => `attribute vec2 nfs6Uv${i};\nvarying vec2 vNfs6Uv${i};`).join('\n')}
        uniform vec2 nfs6Fog;
        uniform vec2 nfs6Scroll;
        uniform float nfs6Time;
        varying float vNfs6Fog;`,
      )
      .replace(
        '#include <fog_vertex>',
        `#include <fog_vertex>
        ${indices.map(i => `vNfs6Uv${i} = nfs6Uv${i}${i === 0 ? ' + nfs6Scroll * nfs6Time' : ''};`).join('\n')}
        // D3D's vertex fog: 2^-(c16.w x the eye depth), interpolated
        vNfs6Fog = nfs6Fog.y > 0.5 ? clamp( exp2( -nfs6Fog.x * -mvPosition.z ), 0.0, 1.0 ) : 1.0;`,
      );
    const texels = indices.map(i => `t${i}`);
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
        ${indices.map(i => `uniform sampler2D nfs6Map${i};\nvarying vec2 vNfs6Uv${i};`).join('\n')}
        uniform vec3 nfs6FogColor;
        varying float vNfs6Fog;`,
      )
      .replace(
        '#include <opaque_fragment>',
        `#include <opaque_fragment>
        {
          // the textures in display values (sRGB textures are decoded by the GPU)
          ${indices
            .map(i => `vec4 t${i} = texture2D( nfs6Map${i}, vNfs6Uv${i} ); t${i}.rgb = sRGBTransferOETF( t${i} ).rgb;`)
            .join('\n')}
          #if defined( USE_COLOR_ALPHA )
          vec4 c = vColor;
          #elif defined( USE_COLOR )
          vec4 c = vec4( vColor.rgb, 1.0 );
          #else
          vec4 c = vec4( 1.0 );
          #endif
          ${colors === 'srgb' ? 'c.rgb = sRGBTransferOETF( vec4( c.rgb, 1.0 ) ).rgb;' : ''}
          vec4 p = clamp( ${microcode.pixel ? `( ${microcode.pixel(texels)} ) * c` : 'c'}, 0.0, 1.0 );
          ${
            microcode.opaque
              ? 'p.a = 1.0;'
              : `if ( floor( p.a * 255.0 + 0.5 ) <= ${NFS6_ALPHA_REFERENCE.toFixed(1)} ) discard;`
          }
          p.rgb = mix( nfs6FogColor, p.rgb, vNfs6Fog );
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( p.rgb, 1.0 ) ).rgb, p.a );
        }`,
      );
  };
  material.customProgramCacheKey = () =>
    `nfs6-track-${shading.shader}-${count}-${colors}-${microcode.opaque ? 'o' : 'a'}`;
  return material;
}

/** The texture of a microcode's stage 0 (the material's `map`, read with the geometry's `uv`) */
export function nfs6BaseTexture(shader: string, textures: number): number {
  return nfs6Microcode(shader, textures).base;
}

/** The geometry attribute of texture `index`'s coordinates (`nfs6TrackMaterial`) */
export const nfs6UvAttribute = (index: number) => `nfs6Uv${index}`;

/**
 * The draw order of a part (`Object3D.renderOrder`): a compartment is drawn with its "opaqueLOD" state, then its
 * "opaque" one, and only then every compartment's alpha states together (Nfs6Track_Draw 0x439810: 0x437870 then
 * 0x437980 for each node), each in the model's draw list order; `chunk` the compartment's place. The sky and the
 * persistent model after them (Nfs6Persist_DrawSkyAndTrack 0x4387d0), the props between the passes
 */
export function nfs6TrackRenderOrder(group: string | null, order: number, chunk: number): number {
  const pass = group === 'opaqueLOD' ? 0 : group?.startsWith('alpha') ? 2 : 1;
  return pass * 1e6 + chunk * 1e3 + Math.min(order, 999);
}

export const NFS6_PROPS_RENDER_ORDER = 1.5e6;
export const NFS6_SKY_RENDER_ORDER = 3e6;
export const NFS6_PERSISTENT_RENDER_ORDER = 3.5e6;
