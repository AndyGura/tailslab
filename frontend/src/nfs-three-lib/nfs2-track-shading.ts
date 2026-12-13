import {
  BackSide,
  CustomBlending,
  DoubleSide,
  MeshBasicMaterial,
  NormalBlending,
  OneMinusSrcAlphaFactor,
  SrcAlphaFactor,
  Texture,
  Vector2,
  Vector3,
} from 'three';
import { TextureAnimation } from './texture-animation';

// How nfs2sea.exe, the 3Dfx (Glide) build of NFS2 SE, draws a track, of the export's "track_shading.json" (the
// converter's `TrkMapSerializer._write_track_shading`, serializers/misc/nfs2_track_shading.py; nfs-web
// decomp/nfs2/port-work/track-look/NOTES.md): every polygon blended (SRC_ALPHA / ONE_MINUS_SRC_ALPHA) with an alpha
// test (GREATER 0x10), the texel x the corner shade (grey 50..218, the vertex colours of the export), bilinear without
// mipmaps, repeated, no culling; Glide's EXP table fog by the eye depth, the table and colour of the camera's slice;
// the screen's gamma 1.5

// How a track texture is drawn: with the opaque polygons (none: 16-bit 0565 images, the colour key dropped by the
// alpha test), 'translucent' (32-bit images: blended, sorted back to front)
export type Nfs2TextureKind = 'translucent';

// The fog of the track (`nfs2_track_fog`): its colour (RGB 0..255), the densities of the 20 fog tables (per metre of
// eye depth), the slices whose fog differs ([first, last, colour, table]: else the track's colour and table 0), the
// eye depth of the horizon's earth and strips (metres, 0: not fogged)
export interface Nfs2Fog {
  color: [number, number, number];
  densities: number[];
  zones: [number, number, [number, number, number], number][];
  band_depth: number;
}

// The sky of the race (`write_nfs2_race_sky`): its three layers (equirectangular images: `sky` the clear colour and
// the gradient, `clouds` the cloud dome, `band` the earth and the strips; straight colour and alpha), the eye depth
// of the band, the clouds' dome (y = offset + height cos(2 pi r / 4000) above the eye, metres, `reach` its half width)
export interface Nfs2Sky {
  images: { sky: string; clouds: string; band: string };
  band_depth: number;
  cloud: { mode: 'add' | 'blend'; offset: number; height: number; reach: number } | null;
}

// "track_shading.json": the screen's gamma, the alpha test's reference (0..255), the textures drawn otherwise than
// the opaque ones, the animated textures by material, the fog, the COL slice centres (game axes, metres, Y up), the
// sky
export interface Nfs2TrackShadingFile {
  format_version: number;
  gamma: number;
  alpha_reference: number;
  textures: { [texture: string]: Nfs2TextureKind };
  animations: { [material: string]: TextureAnimation };
  fog: Nfs2Fog | null;
  slices: [number, number, number][];
  sky: Nfs2Sky | null;
}

// The draw order of the sky: before the track, without the depth test (Hrz_DrawHorizon 0x42daf0: depth buffer off)
export const NFS2_SKY_RENDER_ORDER = -1e9;
// The cloud dome's period (r in metres: cos(r x 0.25 x 0.001 x 2 pi), `nfs2se_sky`)
const NFS2_CLOUD_PERIOD = 4000;

// A track material of the export: "<texture>[@a<frames>x<ticks>]" (`nfs2_animated_material`)
export interface Nfs2Material {
  texture: string;
  // an animated texture: the frames and the sim ticks per frame
  animation: { frames: number; ticks: number } | null;
}

/** The parts of a track material's name */
export function nfs2Material(name: string): Nfs2Material {
  const [texture, ...tokens] = name.split('@');
  const material: Nfs2Material = { texture, animation: null };
  for (const token of tokens) {
    const match = /^a(\d+)x(\d+)$/.exec(token);
    if (match) {
      material.animation = { frames: +match[1], ticks: +match[2] };
    }
  }
  return material;
}

/** The COL slice nearest to a point (game x, z in metres: the camera's slice), -1 without slices */
export function nfs2NearestSlice(slices: [number, number, number][], x: number, z: number): number {
  let best = -1;
  let bestDistance = Infinity;
  slices.forEach(([sx, , sz], i) => {
    const distance = (sx - x) * (sx - x) + (sz - z) * (sz - z);
    if (distance < bestDistance) {
      best = i;
      bestDistance = distance;
    }
  });
  return best;
}

/**
 * The fog at the camera's slice (nfs2sea.exe FUN_00429170, every frame): the zone holding the slice (its colour and
 * table), else the track's colour and table 0; the density per metre of eye depth
 */
export function nfs2FogAt(fog: Nfs2Fog, slice: number): { density: number; color: [number, number, number] } {
  const zone = fog.zones.find(([first, last]) => slice >= first && slice <= last);
  const table = zone ? zone[3] : 0;
  return {
    density: fog.densities[Math.min(Math.max(table, 0), fog.densities.length - 1)] ?? 0,
    color: [...(zone ? zone[2] : fog.color)],
  };
}

/** The share of a pixel kept at the eye depth `depth` (metres): Glide's EXP table fog, exp(-density x w) */
export function nfs2FogFactor(density: number, depth: number): number {
  return Math.exp(-density * Math.max(0, depth));
}

/**
 * A pixel as the game shows it, RGBA 0..1 (display values): the texel x the corner shade (alpha too), cut by the
 * alpha test (GREATER `alphaReference` / 255: null), fogged towards the fog colour by `fog` (the share kept,
 * `nfs2FogFactor`), through the screen's gamma (x ^ (1 / gamma)); the alpha is the blending's
 */
export function nfs2TrackPixel(
  texel: number[],
  color: number[],
  fog = 1,
  fogColor: number[] = [0, 0, 0],
  gamma = 1,
  alphaReference = 0x10,
): number[] | null {
  const c = [...color.slice(0, 3), color[3] ?? 1];
  const p = texel.map((x, i) => Math.min(1, Math.max(0, x * c[i])));
  if (Math.round(p[3] * 255) <= alphaReference) {
    return null;
  }
  return [...p.slice(0, 3).map((x, i) => Math.pow(fogColor[i] + (x - fogColor[i]) * fog, 1 / gamma)), p[3]];
}

/**
 * Uniforms shared by an NFS2 track's materials: the fog (x the density per metre of eye depth, y 1 drawn, 0 not), its
 * colour (0..1 display values), the screen's gamma
 */
export interface Nfs2TrackUniforms {
  nfs2Fog: { value: Vector2 };
  nfs2FogColor: { value: Vector3 };
  nfs2Gamma: { value: number };
}

/**
 * A material drawing a track mesh as nfs2sea.exe does (`nfs2TrackPixel`) with the texture of `userData.nfs2Map.value`
 * (set when loaded, swapped for the frames of an animated one; `textured` false: white): the texel x the vertex colour
 * of the OBJ (decoded from sRGB by three's loader: turned back into the game's bytes), the alpha test, the per-pixel
 * EXP fog of the eye depth, the gamma. Both sides drawn (R3dfx_PolyQuad culls none of the track's polygons); every
 * one blended: the opaque ones with the opaque meshes, the translucent ones after them, back to front by mesh
 */
export function nfs2TrackMaterial(
  kind: Nfs2TextureKind | null,
  textured: boolean,
  colors: boolean,
  uniforms: Nfs2TrackUniforms,
  alphaReference: number,
): MeshBasicMaterial {
  const translucent = kind === 'translucent';
  const result = new MeshBasicMaterial({
    side: DoubleSide,
    transparent: translucent,
    vertexColors: colors,
    toneMapped: false,
    fog: false,
  });
  // blended, but drawn with the opaque meshes (three blends a material that is not transparent only with a custom
  // blending)
  result.blending = translucent ? NormalBlending : CustomBlending;
  result.blendSrc = SrcAlphaFactor;
  result.blendDst = OneMinusSrcAlphaFactor;
  const map: { value: Texture | null } = { value: null };
  result.userData['nfs2Map'] = map;
  result.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, uniforms, { nfs2Map: map });
    shader.vertexShader = shader.vertexShader
      .replace(
        '#include <common>',
        `#include <common>
        varying vec2 vNfs2Uv;
        varying float vNfs2Depth;`,
      )
      .replace(
        '#include <fog_vertex>',
        `#include <fog_vertex>
        vNfs2Uv = uv;
        vNfs2Depth = -mvPosition.z;`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
        uniform sampler2D nfs2Map;
        uniform vec2 nfs2Fog;
        uniform vec3 nfs2FogColor;
        uniform float nfs2Gamma;
        varying vec2 vNfs2Uv;
        varying float vNfs2Depth;`,
      )
      .replace(
        '#include <opaque_fragment>',
        `#include <opaque_fragment>
        {
          // the texel and the vertex colour in display values (sRGB textures are decoded by the GPU)
          ${textured ? 'vec4 t = texture2D( nfs2Map, vNfs2Uv ); t.rgb = sRGBTransferOETF( t ).rgb;' : 'vec4 t = vec4( 1.0 );'}
          #if defined( USE_COLOR )
          vec4 c = vec4( sRGBTransferOETF( vec4( vColor.rgb, 1.0 ) ).rgb, 1.0 );
          #else
          vec4 c = vec4( 1.0 );
          #endif
          vec4 p = clamp( t * c, 0.0, 1.0 );
          if ( floor( p.a * 255.0 + 0.5 ) <= ${alphaReference.toFixed(1)} ) discard;
          float f = nfs2Fog.y > 0.5 ? exp( -nfs2Fog.x * max( vNfs2Depth, 0.0 ) ) : 1.0;
          p.rgb = pow( mix( nfs2FogColor, p.rgb, f ), vec3( 1.0 / nfs2Gamma ) );
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( p.rgb, 1.0 ) ).rgb, p.a );
        }`,
      );
  };
  result.customProgramCacheKey = () => `nfs2-track-${textured ? 't' : 'u'}-${alphaReference}`;
  return result;
}

/**
 * Uniforms of the sky: its fog (x the density per metre, y 1 drawn, 0 not), colour (0..1 display values) and the
 * screen's gamma (the track's)
 */
export interface Nfs2SkyUniforms {
  nfs2Fog: { value: Vector2 };
  nfs2FogColor: { value: Vector3 };
  nfs2Gamma: { value: number };
}

/**
 * The game's sky around the camera (Hrz_DrawHorizon 0x42daf0: drawn first, without the depth buffer) from its layers
 * (equirectangular images, column u at the heading 360 u - 180 clockwise from the game's +Z, the top row straight up;
 * the world's axes are the game's x, z, y) on a sphere centred on the camera: the gradient (at oow 0.99999: no fog),
 * the clouds added or blended over it, fogged at the eye depth of the dome (Hrz_DrawClouds: their own depth), the band
 * (earth, strips) over both, fogged at `band_depth` (oow 0.01: 100 m; TR00 not), through the gamma
 */
export function nfs2SkyMaterial(
  sky: Nfs2Sky,
  textures: { sky: Texture; clouds: Texture; band: Texture },
  uniforms: Nfs2SkyUniforms,
): MeshBasicMaterial {
  const material = new MeshBasicMaterial({
    side: BackSide,
    depthTest: false,
    depthWrite: false,
    toneMapped: false,
    fog: false,
  });
  const cloud = sky.cloud;
  material.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, uniforms, {
      nfs2SkyBase: { value: textures.sky },
      nfs2SkyClouds: { value: textures.clouds },
      nfs2SkyBand: { value: textures.band },
      nfs2BandDepth: { value: sky.band_depth },
      nfs2CloudDome: { value: new Vector3(cloud?.offset ?? 0, cloud?.height ?? 0, cloud?.reach ?? 0) },
    });
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', `#include <common>\nvarying vec3 vNfs2Direction;`)
      .replace('#include <fog_vertex>', `#include <fog_vertex>\nvNfs2Direction = position;`);
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
        uniform sampler2D nfs2SkyBase;
        uniform sampler2D nfs2SkyClouds;
        uniform sampler2D nfs2SkyBand;
        uniform float nfs2BandDepth;
        uniform vec3 nfs2CloudDome;
        uniform vec2 nfs2Fog;
        uniform vec3 nfs2FogColor;
        uniform float nfs2Gamma;
        varying vec3 vNfs2Direction;
        bool nfs2BelowDome( float t, float up, float across ) {
          return t * up < nfs2CloudDome.x + nfs2CloudDome.y * cos( 2.0 * PI * t * across / ${NFS2_CLOUD_PERIOD.toFixed(1)} );
        }
        // the eye's distance to the cloud dome along a direction, -1 when out of its reach (marched, then bisected)
        float nfs2CloudDistance( float up, float across ) {
          if ( !nfs2BelowDome( 0.0, up, across ) ) return 0.0;
          float reach = nfs2CloudDome.z / max( across, 1e-3 );
          float lo = 0.0;
          for ( int i = 1; i <= 32; i++ ) {
            float t = reach * float( i ) / 32.0;
            if ( !nfs2BelowDome( t, up, across ) ) {
              float hi = t;
              for ( int k = 0; k < 12; k++ ) {
                float mid = ( lo + hi ) * 0.5;
                if ( nfs2BelowDome( mid, up, across ) ) lo = mid; else hi = mid;
              }
              return hi;
            }
            lo = t;
          }
          return -1.0;
        }`,
      )
      .replace(
        '#include <opaque_fragment>',
        `#include <opaque_fragment>
        {
          vec3 d = normalize( vNfs2Direction );
          float across = length( d.xy );
          // the images' pixel: the heading atan2( x, z ) and the elevation of the game's axes
          vec2 skyUv = vec2( atan( d.x, d.y ) / ( 2.0 * PI ) + 0.5, 0.5 + asin( clamp( d.z, -1.0, 1.0 ) ) / PI );
          vec3 s = sRGBTransferOETF( texture2D( nfs2SkyBase, skyUv ) ).rgb;
          vec4 cl = texture2D( nfs2SkyClouds, skyUv );
          cl.rgb = sRGBTransferOETF( cl ).rgb;
          vec4 bd = texture2D( nfs2SkyBand, skyUv );
          bd.rgb = sRGBTransferOETF( bd ).rgb;
          vec3 forward = -vec3( viewMatrix[ 0 ][ 2 ], viewMatrix[ 1 ][ 2 ], viewMatrix[ 2 ][ 2 ] );
          bool fogged = nfs2Fog.y > 0.5;
          ${
            cloud
              ? `{
            float t = nfs2CloudDistance( d.z, across );
            float fc = fogged && t >= 0.0 ? exp( -nfs2Fog.x * max( t * dot( d, forward ), 0.0 ) ) : 1.0;
            vec3 contribution = ( fc * cl.rgb + ( 1.0 - fc ) * nfs2FogColor ) * cl.a;
            s = ${cloud.mode === 'add' ? 's + contribution' : 's * ( 1.0 - cl.a ) + contribution'};
          }`
              : ''
          }
          float fb = fogged ? exp( -nfs2Fog.x * nfs2BandDepth ) : 1.0;
          s = mix( s, mix( nfs2FogColor, bd.rgb, fb ), bd.a );
          s = pow( clamp( s, 0.0, 1.0 ), vec3( 1.0 / nfs2Gamma ) );
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( s, 1.0 ) ).rgb, 1.0 );
        }`,
      );
  };
  material.customProgramCacheKey = () => `nfs2-sky-${cloud ? cloud.mode : 'none'}`;
  return material;
}
