import {
  AddEquation,
  BackSide,
  CustomBlending,
  FrontSide,
  MeshBasicMaterial,
  NormalBlending,
  OneFactor,
  OneMinusSrcAlphaFactor,
  SrcAlphaFactor,
  Texture,
  Vector2,
  Vector3,
  ZeroFactor,
} from 'three';
import { TextureAnimation } from './texture-animation';

// How nfs4.exe draws an NFS4 track's polygons, its fog and its sky, of the export's "track_shading.json" (the
// converter's `Nfs4FrdMapSerializer._write_track_shading`; nfs-web decomp/nfs4/port-work/track-look/NOTES.md). Its
// Direct3D driver (d3da.dll) blends every polygon (SRCALPHA / INVSRCALPHA) with an alpha test (GREATER 0), multiplies
// the texel by the vertex colour (MODULATE, alpha too), filters bilinearly and fogs by Direct3D's EXP table fog.
// nfs3.exe draws an NFS3 track the same way but for its depth writes and wrapping (`FrdTrackLook`), the converter's
// `FrdMapSerializer._write_track_shading` writing the same file (nfs-web decomp/nfs3/port-work/track-look/NOTES.md)

// How a track texture is drawn (`nfs4_texture_kind`): with the opaque polygons (none: 8-bit images, alpha 0 or 1),
// 'translucent' (32-bit images: sorted back to front, depth writes), 'additive' (half its colour added, no depth writes)
export type Nfs4TextureKind = 'translucent' | 'additive';

// A `[fog region <n>]` of the track's ini (`nfs4_track_fog`): densities 0..100, colours RGB 0..255
export interface Nfs4FogRegion {
  start: number;
  center: number;
  end: number;
  start_color: [number, number, number];
  center_color: [number, number, number];
  end_color: [number, number, number];
  start_density: number;
  center_density: number;
  end_density: number;
}

// `[fog]` of the track's ini: the fog away from the regions, `horizon` (fogHorizon 0..1) and the regions;
// `every_region` (NFS3, Hrz_FogAtSlice 0x478e10): a region without a density counts too
export interface Nfs4Fog {
  color: [number, number, number];
  density: number;
  horizon: number;
  regions: Nfs4FogRegion[];
  every_region?: boolean;
}

// The sky of the race (`write_nfs4_race_sky`, NFS3 `write_nfs3_race_sky`): its three layers (equirectangular images:
// `sky` the clear colour, the gradient and the sun, `clouds` the cloud dome, `band` the earth and the strips; straight
// colour and alpha), the band's distance (file units), the clouds' dome (y = offset + height cos(2 pi r / 12000) above
// the eye, file units)
export interface Nfs4Sky {
  images: { sky: string; clouds: string; band: string };
  radius: number;
  clear_color: [number, number, number];
  cloud: { mode: 'add' | 'blend'; fog: boolean; offset: number; height: number } | null;
}

// "track_shading.json": metres per file unit, the textures drawn otherwise than the opaque ones, the animated
// textures by material, the fog, the vroad slice centres (game axes, metres, Y up), the sky
export interface Nfs4TrackShadingFile {
  format_version: number;
  scale: number;
  textures: { [texture: string]: Nfs4TextureKind };
  animations: { [material: string]: TextureAnimation };
  fog: Nfs4Fog | null;
  slices: [number, number, number][];
  sky: Nfs4Sky | null;
}

// The sim ticks per second the texture animations and the scrolling run at
export const NFS4_TICKS_PER_SECOND = 64;
// The draw order of the sky: before the track, without the depth test (Hrz_DrawHorizon 0x4cd4a0, every frame first)
export const NFS4_SKY_RENDER_ORDER = -1e9;
// The cloud dome's period (r in file units, Hrz_InitCloudDome 0x4c95a0) and the eye's reach of it
const NFS4_CLOUD_PERIOD = 12000;
const NFS4_CLOUD_REACH = 6000;

// A track material of the export (`nfs4_polygon_material`, `nfs4_lane_material`): "<texture>[@<token>...]"
export interface Nfs4Material {
  texture: string;
  // an animated texture: the frames and the sim ticks per frame (`@a<frames>x<ticks>`)
  animation: { frames: number; ticks: number } | null;
  // a scrolling texture: v + (tick % period) / period x k (`@s<k>x<period>`)
  scroll: { k: number; period: number } | null;
  // repeated (wrapped); every other one clamped (`@w`, a scrolling one too)
  wrap: boolean;
  // a lane marking: no depth writes, after the opaque polygons, back to front (`@l`)
  lane: boolean;
}

/** The parts of a track material's name */
export function nfs4Material(name: string): Nfs4Material {
  const [texture, ...tokens] = name.split('@');
  const material: Nfs4Material = { texture, animation: null, scroll: null, wrap: false, lane: false };
  for (const token of tokens) {
    const pair = /^([as])(\d+)x(\d+)$/.exec(token);
    if (pair && pair[1] === 'a') {
      material.animation = { frames: +pair[2], ticks: +pair[3] };
    } else if (pair) {
      material.scroll = { k: +pair[2], period: +pair[3] };
      material.wrap = true;
    } else if (token === 'w') {
      material.wrap = true;
    } else if (token === 'l') {
      material.lane = true;
    }
  }
  return material;
}

/** A scrolling texture's v shift at `time` seconds, in texture heights (image space, down): (tick % period) / period x k */
export function nfs4ScrollShift(scroll: { k: number; period: number }, time: number): number {
  const tick = Math.max(0, Math.floor(time * NFS4_TICKS_PER_SECOND));
  return ((tick % scroll.period) / scroll.period) * scroll.k;
}

/** The vroad slice nearest to a point (game x, z in metres: the camera's slice), -1 without slices */
export function nfs4NearestSlice(slices: [number, number, number][], x: number, z: number): number {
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
 * The fog region holding a slice: the first one with a density (any one with `every_region`), null for none (the
 * `[fog]` colour and density there)
 */
export function nfs4FogRegion(fog: Nfs4Fog, slice: number): Nfs4FogRegion | null {
  return (
    fog.regions.find(
      r =>
        (fog.every_region || r.start_density || r.center_density || r.end_density) &&
        slice >= r.start &&
        slice <= r.end,
    ) ?? null
  );
}

/**
 * The fog at a slice (FUN_004ca350, NFS3 Hrz_FogAtSlice 0x478e10): the first region with a density (any region with
 * `every_region`) holding the slice, its start values blended into the centre's before the centre (t = (centre -
 * slice) / (centre - start): trunc(c (1 - t) + s t)) and the centre's into the end's after it, else the `[fog]` colour
 * and density. Density 0..100, colour RGB 0..255
 */
export function nfs4FogAt(fog: Nfs4Fog, slice: number): { density: number; color: [number, number, number] } {
  const r = nfs4FogRegion(fog, slice);
  if (r) {
    let other: 'start' | 'end' | null = null;
    let t = 0;
    if (slice < r.center && r.center !== r.start) {
      other = 'start';
      t = (r.center - slice) / (r.center - r.start);
    } else if (slice > r.center && r.end !== r.center) {
      other = 'end';
      t = (slice - r.center) / (r.end - r.center);
    }
    if (!other) {
      return { density: r.center_density, color: [...r.center_color] };
    }
    const mix = (c: number, o: number) => Math.trunc(c * (1 - t) + o * t);
    const otherColor = other === 'start' ? r.start_color : r.end_color;
    return {
      density: mix(r.center_density, other === 'start' ? r.start_density : r.end_density),
      color: r.center_color.map((c, i) => mix(c, otherColor[i])) as [number, number, number],
    };
  }
  return { density: fog.density, color: [...fog.color] };
}

/** The track's fog density per file unit of eye depth (Fog_SetDensity 0x4bfb30: 1 / (clamp(100 - d, 1, 100) x 5), 0 for d 0) */
export function nfs4FogDensity(density: number): number {
  return density ? 1 / (Math.min(Math.max(100 - density, 1), 100) * 5) : 0;
}

/**
 * The sky's fog density per file unit (FUN_004bfbb0): 1 / (clamp(100 - d, 1, 100) x 5 x round((1 - fogHorizon) x
 * hrzfRadius x 0.01)), 0 when the second factor is 0
 */
export function nfs4SkyFogDensity(density: number, horizon: number, radius: number): number {
  const k = Math.round((1 - horizon) * radius * 0.01);
  return k ? 1 / (Math.min(Math.max(100 - density, 1), 100) * 5 * k) : 0;
}

/** The fog's share kept of a pixel at the eye depth `depth`: Direct3D's EXP table fog */
export function nfs4FogFactor(density: number, depth: number): number {
  return Math.exp(-density * Math.max(0, depth));
}

/**
 * A pixel as the game draws it, RGBA 0..1 (display values): the texel x the vertex colour (an additive texture's
 * corners 0x7f7f7f7f, its alpha halved too), cut by the alpha test (GREATER 0: null), fogged towards the fog colour by
 * `fog` (the share kept, `nfs4FogFactor`); the alpha is the blending's
 */
export function nfs4TrackPixel(
  kind: Nfs4TextureKind | null,
  texel: number[],
  color: number[],
  fog = 1,
  fogColor: number[] = [0, 0, 0],
): number[] | null {
  const half = 0x7f / 255;
  const c = kind === 'additive' ? [half, half, half, half] : [...color.slice(0, 3), color[3] ?? 1];
  const p = texel.map((x, i) => Math.min(1, Math.max(0, x * c[i])));
  if (Math.round(p[3] * 255) <= 0) {
    return null;
  }
  return [...p.slice(0, 3).map((x, i) => fogColor[i] + (x - fogColor[i]) * fog), p[3]];
}

// The depth writes of the materials that nfs3.exe and nfs4.exe draw otherwise: of the additive textures (NFS3 on) and
// of the lanes (NFS3 on); off when not given
export interface Nfs4TrackMaterialOptions {
  additiveDepthWrite?: boolean;
  laneDepthWrite?: boolean;
}

/**
 * Uniforms shared by an NFS4 track's materials: the fog (x the density per metre of eye depth, y 1 drawn, 0 not), its
 * colour (0..1 display values)
 */
export interface Nfs4TrackUniforms {
  nfs4Fog: { value: Vector2 };
  nfs4FogColor: { value: Vector3 };
}

/**
 * A material drawing a track mesh as the game does (`nfs4TrackPixel`) with the texture of `userData.nfs4Map.value`
 * (set when loaded, swapped for the frames of an animated one; `textured` false: white): the texel x the vertex colour of the OBJ (decoded from sRGB by three's loader: turned
 * back into the game's bytes; an additive texture's 0x7f7f7f7f), the alpha test, the per-pixel EXP fog of the eye
 * depth. Every one is blended (SRCALPHA / INVSRCALPHA, an additive one SRCALPHA / ONE): the opaque ones (8-bit
 * textures) drawn with the opaque meshes, the translucent ones (32-bit), the lanes and the additive ones after them,
 * back to front by mesh; the additive ones and the lanes without depth writes (unless `options` say so: NFS3), the
 * lanes pulled towards the eye a little (they lie on the road). The faces drawn are the export's front faces (the game
 * tests the back face; a two-sided polygon has a back face of its own). A scrolling texture's v shift is
 * `userData.nfs4Scroll` (set each frame by the caller, in texture heights)
 */
export function nfs4TrackMaterial(
  kind: Nfs4TextureKind | null,
  material: Nfs4Material,
  textured: boolean,
  colors: boolean,
  uniforms: Nfs4TrackUniforms,
  options: Nfs4TrackMaterialOptions = {},
): MeshBasicMaterial {
  const additive = kind === 'additive';
  const sorted = additive || kind === 'translucent' || material.lane;
  const result = new MeshBasicMaterial({
    side: FrontSide,
    transparent: sorted,
    depthWrite: additive ? !!options.additiveDepthWrite : material.lane ? !!options.laneDepthWrite : true,
    vertexColors: colors && !additive,
    toneMapped: false,
    fog: false,
  });
  // blended, but drawn with the opaque meshes (three blends a material that is not transparent only with a custom
  // blending)
  result.blending = additive || !sorted ? CustomBlending : NormalBlending;
  result.blendEquation = AddEquation;
  result.blendSrc = SrcAlphaFactor;
  result.blendDst = additive ? OneFactor : OneMinusSrcAlphaFactor;
  // the canvas kept opaque (blended as the colour, an edge of partial alpha left it see-through there)
  result.blendSrcAlpha = additive ? ZeroFactor : OneFactor;
  result.blendDstAlpha = additive ? OneFactor : OneMinusSrcAlphaFactor;
  if (material.lane) {
    result.polygonOffset = true;
    result.polygonOffsetFactor = -1;
    result.polygonOffsetUnits = -4;
  }
  const scroll = { value: 0 };
  const map: { value: Texture | null } = { value: null };
  result.userData['nfs4Scroll'] = scroll;
  result.userData['nfs4Map'] = map;
  result.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, uniforms, { nfs4Scroll: scroll, nfs4Map: map });
    shader.vertexShader = shader.vertexShader
      .replace(
        '#include <common>',
        `#include <common>
        uniform float nfs4Scroll;
        varying vec2 vNfs4Uv;
        varying float vNfs4Depth;`,
      )
      .replace(
        '#include <fog_vertex>',
        `#include <fog_vertex>
        vNfs4Uv = uv - vec2( 0.0, nfs4Scroll );
        vNfs4Depth = -mvPosition.z;`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
        uniform sampler2D nfs4Map;
        uniform vec2 nfs4Fog;
        uniform vec3 nfs4FogColor;
        varying vec2 vNfs4Uv;
        varying float vNfs4Depth;`,
      )
      .replace(
        '#include <opaque_fragment>',
        `#include <opaque_fragment>
        {
          // the texel and the vertex colour in display values (sRGB textures are decoded by the GPU)
          ${textured ? 'vec4 t = texture2D( nfs4Map, vNfs4Uv ); t.rgb = sRGBTransferOETF( t ).rgb;' : 'vec4 t = vec4( 1.0 );'}
          ${
            additive
              ? 'vec4 c = vec4( 127.0 / 255.0 );'
              : `#if defined( USE_COLOR )
          vec4 c = vec4( sRGBTransferOETF( vec4( vColor.rgb, 1.0 ) ).rgb, 1.0 );
          #else
          vec4 c = vec4( 1.0 );
          #endif`
          }
          vec4 p = clamp( t * c, 0.0, 1.0 );
          if ( floor( p.a * 255.0 + 0.5 ) <= 0.0 ) discard;
          float f = nfs4Fog.y > 0.5 ? exp( -nfs4Fog.x * max( vNfs4Depth, 0.0 ) ) : 1.0;
          p.rgb = mix( nfs4FogColor, p.rgb, f );
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( p.rgb, 1.0 ) ).rgb, p.a );
        }`,
      );
  };
  result.customProgramCacheKey = () => `nfs4-track-${textured ? 't' : 'u'}-${additive ? 'a' : 'n'}`;
  return result;
}

/**
 * The distance from the eye to the cloud dome along a direction of the game's axes (`up` its y, `across` its length in
 * x / z), in file units: the first t with t up >= offset + height cos(2 pi t across / 12000) (marched, then bisected),
 * null when the ray does not reach it within 6000 units
 */
export function nfs4CloudDistance(offset: number, height: number, up: number, across: number): number | null {
  const below = (t: number) => t * up < offset + height * Math.cos((2 * Math.PI * t * across) / NFS4_CLOUD_PERIOD);
  if (!below(0)) {
    return 0;
  }
  const steps = 48;
  let lo = 0;
  for (let i = 1; i <= steps; i++) {
    const t = (NFS4_CLOUD_REACH * i) / steps;
    if (!below(t)) {
      let hi = t;
      for (let k = 0; k < 16; k++) {
        const mid = (lo + hi) / 2;
        if (below(mid)) {
          lo = mid;
        } else {
          hi = mid;
        }
      }
      return hi;
    }
    lo = t;
  }
  return null;
}

/**
 * Uniforms of the sky: its fog (x the density per file unit, y 1 drawn, 0 not) and colour (0..1 display values)
 */
export interface Nfs4SkyUniforms {
  nfs4SkyFog: { value: Vector2 };
  nfs4FogColor: { value: Vector3 };
}

/**
 * The game's sky around the camera (Hrz_DrawHorizon 0x4cd4a0: drawn first, without the depth test) from its layers
 * (equirectangular images, column u at the heading 360 u - 180 clockwise from the game's +Z, the top row straight up;
 * the world's axes are the game's x, z, y) on a sphere centred on the camera: the sky (gradient, sun: no fog), the
 * clouds added or blended over it, fogged at the dome's eye depth (`nfs4CloudDistance`) with `cloudFog`, the band
 * (earth, strips) over both, fogged at the band's eye depth: the wall across the view hrzfRadius away. The sky's fog
 * of `uniforms` (`nfs4SkyFogDensity`)
 */
export function nfs4SkyMaterial(
  sky: Nfs4Sky,
  textures: { sky: Texture; clouds: Texture; band: Texture },
  uniforms: Nfs4SkyUniforms,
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
      nfs4SkyBase: { value: textures.sky },
      nfs4SkyClouds: { value: textures.clouds },
      nfs4SkyBand: { value: textures.band },
      nfs4SkyRadius: { value: sky.radius },
      nfs4CloudDome: { value: new Vector2(cloud?.offset ?? 0, cloud?.height ?? 0) },
    });
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', `#include <common>\nvarying vec3 vNfs4Direction;`)
      .replace('#include <fog_vertex>', `#include <fog_vertex>\nvNfs4Direction = position;`);
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
        uniform sampler2D nfs4SkyBase;
        uniform sampler2D nfs4SkyClouds;
        uniform sampler2D nfs4SkyBand;
        uniform float nfs4SkyRadius;
        uniform vec2 nfs4CloudDome;
        uniform vec2 nfs4SkyFog;
        uniform vec3 nfs4FogColor;
        varying vec3 vNfs4Direction;
        bool nfs4BelowDome( float t, float up, float across ) {
          return t * up < nfs4CloudDome.x + nfs4CloudDome.y * cos( 2.0 * PI * t * across / ${NFS4_CLOUD_PERIOD.toFixed(1)} );
        }
        // the eye's distance to the cloud dome along a direction (nfs4CloudDistance), -1 when out of reach
        float nfs4CloudDistance( float up, float across ) {
          if ( !nfs4BelowDome( 0.0, up, across ) ) return 0.0;
          float lo = 0.0;
          for ( int i = 1; i <= 48; i++ ) {
            float t = ${NFS4_CLOUD_REACH.toFixed(1)} * float( i ) / 48.0;
            if ( !nfs4BelowDome( t, up, across ) ) {
              float hi = t;
              for ( int k = 0; k < 16; k++ ) {
                float mid = ( lo + hi ) * 0.5;
                if ( nfs4BelowDome( mid, up, across ) ) lo = mid; else hi = mid;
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
          vec3 d = normalize( vNfs4Direction );
          float across = length( d.xy );
          // the images' pixel: the heading atan2( x, z ) and the elevation of the game's axes
          vec2 skyUv = vec2( atan( d.x, d.y ) / ( 2.0 * PI ) + 0.5, 0.5 + asin( clamp( d.z, -1.0, 1.0 ) ) / PI );
          vec3 s = sRGBTransferOETF( texture2D( nfs4SkyBase, skyUv ) ).rgb;
          vec4 cl = texture2D( nfs4SkyClouds, skyUv );
          cl.rgb = sRGBTransferOETF( cl ).rgb;
          vec4 bd = texture2D( nfs4SkyBand, skyUv );
          bd.rgb = sRGBTransferOETF( bd ).rgb;
          // the eye depth along the camera's view direction
          vec3 forward = -vec3( viewMatrix[ 0 ][ 2 ], viewMatrix[ 1 ][ 2 ], viewMatrix[ 2 ][ 2 ] );
          bool fogged = nfs4SkyFog.y > 0.5;
          ${
            cloud
              ? `{
            float t = nfs4CloudDistance( d.z, across );
            float fc = ${cloud.fog ? '' : 'false && '}fogged && t >= 0.0 ? exp( -nfs4SkyFog.x * max( t * dot( d, forward ), 0.0 ) ) : 1.0;
            vec3 contribution = fc * cl.rgb * cl.a + ( 1.0 - fc ) * nfs4FogColor * cl.a;
            s = ${cloud.mode === 'add' ? 's + contribution' : 's * ( 1.0 - cl.a ) + contribution'};
          }`
              : ''
          }
          float fb = fogged ? exp( -nfs4SkyFog.x * nfs4SkyRadius ) : 1.0;
          s = mix( s, mix( nfs4FogColor, bd.rgb, fb ), bd.a );
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( clamp( s, 0.0, 1.0 ), 1.0 ) ).rgb, 1.0 );
        }`,
      );
  };
  material.customProgramCacheKey = () => `nfs4-sky-${cloud ? cloud.mode + (cloud.fog ? 'f' : '') : 'none'}`;
  return material;
}
