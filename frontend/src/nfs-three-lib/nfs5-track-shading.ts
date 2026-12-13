import {
  AddEquation,
  AdditiveBlending,
  BackSide,
  CustomBlending,
  DoubleSide,
  DstColorFactor,
  FrontSide,
  Material,
  MeshBasicMaterial,
  NormalBlending,
  OneMinusSrcAlphaFactor,
  Side,
  Texture,
  Vector2,
  Vector3,
  ZeroFactor,
} from 'three';
import { NFS5_ALPHA_REF } from './nfs5-car-parts';

// How Porsche.exe draws an NFS5 track's meshes and its sky, of the export's "track_shading.json" (the converter's
// `_write_track_shading`, serializers/misc/nfs5_track_shading.py; nfs-web decomp/nfs5/port-work/track-look/NOTES.md)

// A material of the track (`nfs5_track_material_shading`): its render method's `Rs` block (alpha blending, the blend
// mode, the D3D culling: 0 none, 1 CCW, 2 CW, the depth bias), the vertex colours drawn (`df` layer; else white), the
// `UV` layer's [mode, speed], the FakeSort draw
export interface Nfs5TrackMaterialShading {
  method: string;
  blend: boolean;
  blend_mode: number;
  cull: number;
  z_bias: number;
  vertex_colors: boolean;
  uv_animation: [number, number] | null;
  // drawn twice at the game's highest setting (without, then with depth writes): drawn once, with depth writes
  two_pass: boolean;
}

// A fog key of the sky settings (`nfs5_track_fog`): from its road slice on, the densities (cubed when drawn) and the
// colours (RGB 0..255) of the sky and of the world
export interface Nfs5FogKey {
  slice: number;
  sky_density: number;
  density: number;
  sky_color: [number, number, number];
  color: [number, number, number];
}

// The sky around the eye (`_write_track_shading`): its image (equirectangular, `sky_spherical.py`) and the geometry
// its fog is measured on: the dome y = s (h - k (x^2 + z^2)), the horizon band up to `horizon_top` on the cylinder
// of radius NFS5_HORIZON_RADIUS
export interface Nfs5Sky {
  image: string;
  dome_height: number;
  dome_curvature: number;
  dome_scale: number;
  horizon_top: number;
}

// "track_shading.json": the materials by `tm` index, the road slices' centres (CRP coordinates, Y up), the fog keys
export interface Nfs5TrackShadingFile {
  format_version: number;
  materials: { [index: string]: Nfs5TrackMaterialShading };
  slices: [number, number, number][];
  fog: Nfs5FogKey[];
  sky: Nfs5Sky | null;
}

// The radius of the horizon band's cylinder (SkyHorizon, Porsche.exe 0x5b25c4)
export const NFS5_HORIZON_RADIUS = 400;
// The game's timer: 128 ticks a second (TIMER_init 0x565030 with 0x80; the UV layer reads it, 0x53c2e0)
export const NFS5_TICKS_PER_SECOND = 128;
// A fog of this density or less is not drawn (FUN_0045d2e0 / FUN_0045d3b0)
export const NFS5_FOG_MIN_DENSITY = 3e-6;
// The draw order of the sky: before the track, without the depth test (FUN_0045d4f0: z write off, z test always)
export const NFS5_SKY_RENDER_ORDER = -1e9;

// The `tm` material of a chunk's mesh, "terrain_chunk_<k>_<j>[_lod<level>]_m<material>_<texture>" (the converter's
// `crp_mesh_material`), null for another name
export function nfs5MeshMaterial(name: string): number | null {
  const match = /_m(\d+)_[^_]*$/.exec(name);
  return match ? +match[1] : null;
}

// The road slice nearest to a point (CRP x, z: the game's spline searches), -1 without slices
export function nfs5NearestSlice(slices: [number, number, number][], x: number, z: number): number {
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
 * The fog Porsche.exe draws at a road slice (FUN_0045a560: the keys around it, the slices counted around the spline of
 * `sliceCount`; the densities interpolated linearly, then cubed, 0x45a6a0 / 0x45a6e0; the colours interpolated, but
 * the earlier key's when the later has no density, 0x45a720 / 0x45a800), the sky's or the world's: null when none is
 * drawn (no keys, a density of NFS5_FOG_MIN_DENSITY or less). The colour RGB 0..255
 */
export function nfs5FogAt(
  keys: Nfs5FogKey[],
  slice: number,
  sliceCount: number,
  sky: boolean,
): { density: number; color: [number, number, number] } | null {
  if (keys.length < 2) {
    return null;
  }
  // the key pair holding the slice, else the last key and the first (around a circuit)
  let a = keys.length - 1;
  for (let i = 0; i < keys.length - 1; i++) {
    if (keys[i].slice <= slice && slice < keys[i + 1].slice) {
      a = i;
      break;
    }
  }
  const b = (a + 1) % keys.length;
  const around = (d: number) => (sliceCount > 0 ? ((d % sliceCount) + sliceCount) % sliceCount : d);
  const span = around(keys[b].slice - keys[a].slice);
  // the share of key a
  const t = span > 0 ? 1 - around(slice - keys[a].slice) / span : 1;
  const densityOf = (key: Nfs5FogKey) => (sky ? key.sky_density : key.density);
  const colorOf = (key: Nfs5FogKey) => (sky ? key.sky_color : key.color);
  const linear = densityOf(keys[a]) * t + (1 - t) * densityOf(keys[b]);
  const density = linear * linear * linear;
  if (!(density > NFS5_FOG_MIN_DENSITY)) {
    return null;
  }
  // in 16.16 fixed point
  const w = Math.round(t * 65536);
  const mixed = densityOf(keys[b]) > NFS5_FOG_MIN_DENSITY;
  const color = colorOf(keys[a]).map((c, i) =>
    mixed ? ((c * w) >> 16) + ((colorOf(keys[b])[i] * (65536 - w)) >> 16) : c,
  ) as [number, number, number];
  return { density, color };
}

/** The fog's share kept of a pixel at the eye depth `depth`: D3D's EXP table fog, exp(-density x depth) */
export function nfs5FogFactor(density: number, depth: number): number {
  return Math.exp(-density * Math.max(0, depth));
}

/**
 * The texture coordinates' shift of a `UV` layer at `time` seconds (0x448cc0, ticks of the 128 Hz timer), in three's
 * coordinates (u, 1 - v of the game's): [du, dv, k] with u' = u + du + k (1 - v), v' = v + dv; mode 0: v + frac(ticks
 * x speed x 0.0001), mode 2: u + (1 - v) x 0.06 sin(ticks x speed x 0.0002 turns) (the game adds a phase of the
 * mesh's memory address); none for mode 1 (texture strips: on no track)
 */
export function nfs5UvShift(animation: [number, number] | null, time: number): [number, number, number] {
  if (!animation) {
    return [0, 0, 0];
  }
  const [mode, speed] = animation;
  const ticks = Math.floor(time * NFS5_TICKS_PER_SECOND);
  if (mode === 0) {
    const scroll = ticks * speed * 0.0001;
    return [0, -(scroll - Math.floor(scroll)), 0];
  }
  if (mode === 2) {
    return [0, 0, 0.06 * Math.sin(2 * Math.PI * ticks * speed * 0.0002)];
  }
  return [0, 0, 0];
}

/**
 * The blend of an alpha-blended material (THRASH state 0x38, `blend_mode`): 0 SRCALPHA / INVSRCALPHA, 1 additive
 * (SRCALPHA / ONE), 2 ZERO / INVSRCALPHA, 3 DESTCOLOR / ZERO
 */
export function nfs5TrackBlending(material: Material, mode: number) {
  if (mode === 1) {
    material.blending = AdditiveBlending;
  } else if (mode === 2 || mode === 3) {
    material.blending = CustomBlending;
    material.blendEquation = AddEquation;
    material.blendSrc = mode === 2 ? ZeroFactor : DstColorFactor;
    material.blendDst = mode === 2 ? OneMinusSrcAlphaFactor : ZeroFactor;
  } else {
    material.blending = NormalBlending;
  }
}

/**
 * A pixel as the game draws it, RGBA 0..1 (display values): the texel x the vertex colour (D3D MODULATE; white without
 * the `df` layer), cut by the alpha test (GREATER NFS5_ALPHA_REF: null), opaque without alpha blending, fogged
 * towards the fog colour by `fog` (the share kept, `nfs5FogFactor`)
 */
export function nfs5TrackPixel(
  shading: Nfs5TrackMaterialShading,
  texel: number[],
  color: number[],
  fog = 1,
  fogColor: number[] = [0, 0, 0],
): number[] | null {
  const c = shading.vertex_colors ? color : [1, 1, 1, 1];
  const p = texel.map((x, i) => Math.min(1, Math.max(0, x * (c[i] ?? 1))));
  if (Math.round(p[3] * 255) <= NFS5_ALPHA_REF) {
    return null;
  }
  return [...p.slice(0, 3).map((x, i) => fogColor[i] + (x - fogColor[i]) * fog), shading.blend ? p[3] : 1];
}

/** The faces drawn of a material's culling (EaglRenderState state 2: D3DCULL_NONE, CCW, CW) in the export's axes */
export function nfs5TrackSide(cull: number): Side {
  // the OBJ swaps the CRP's y and z: its front faces (counter-clockwise) are those D3D draws with CULL_CCW
  return cull === 1 ? FrontSide : cull === 2 ? BackSide : DoubleSide;
}

/**
 * Uniforms shared by an NFS5 track's materials: the fog (x the density, y 1 drawn, 0 not), its colour (0..1 display
 * values)
 */
export interface Nfs5TrackUniforms {
  nfs5Fog: { value: Vector2 };
  nfs5FogColor: { value: Vector3 };
}

/**
 * A material drawing a track mesh as the game does (`nfs5TrackPixel`): the texel x the vertex colour of the OBJ
 * (decoded from sRGB by three's loader: turned back into the game's bytes), the alpha test, the blending of its
 * `blend_mode` with depth writes (`nfs5TrackBlending`) or opaque, the per-pixel EXP fog of the eye depth (D3D table
 * fog), the culling and depth bias (x 2^-15 of the depth range: 512 units of a 24-bit depth buffer) of its render
 * state, the UV animation (`nfs5UvShift`, set by the caller each frame in `userData.nfs5UvShift`). `texture` null:
 * untextured (white)
 */
export function nfs5TrackMaterial(
  shading: Nfs5TrackMaterialShading,
  texture: Texture | null,
  colors: boolean,
  uniforms: Nfs5TrackUniforms,
): MeshBasicMaterial {
  const textured = !!texture;
  const material = new MeshBasicMaterial({
    side: nfs5TrackSide(shading.cull),
    transparent: shading.blend,
    depthWrite: true,
    vertexColors: colors && shading.vertex_colors,
    toneMapped: false,
    fog: false,
    map: texture,
  });
  if (shading.blend) {
    nfs5TrackBlending(material, shading.blend_mode);
  }
  if (shading.z_bias) {
    material.polygonOffset = true;
    material.polygonOffsetFactor = 0;
    material.polygonOffsetUnits = shading.z_bias * 512;
  }
  const uvShift = { value: new Vector3() };
  material.userData['nfs5UvShift'] = uvShift.value;
  material.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, uniforms, { nfs5Map: { value: texture }, nfs5UvShift: uvShift });
    shader.vertexShader = shader.vertexShader
      .replace(
        '#include <common>',
        `#include <common>
        uniform vec3 nfs5UvShift;
        varying vec2 vNfs5Uv;
        varying float vNfs5Depth;`,
      )
      .replace(
        '#include <fog_vertex>',
        `#include <fog_vertex>
        vNfs5Uv = uv + nfs5UvShift.xy + vec2( nfs5UvShift.z * uv.y, 0.0 );
        vNfs5Depth = -mvPosition.z;`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
        uniform sampler2D nfs5Map;
        uniform vec2 nfs5Fog;
        uniform vec3 nfs5FogColor;
        varying vec2 vNfs5Uv;
        varying float vNfs5Depth;`,
      )
      .replace(
        '#include <opaque_fragment>',
        `#include <opaque_fragment>
        {
          // the texel and the vertex colour in display values (sRGB textures are decoded by the GPU)
          ${textured ? 'vec4 t = texture2D( nfs5Map, vNfs5Uv ); t.rgb = sRGBTransferOETF( t ).rgb;' : 'vec4 t = vec4( 1.0 );'}
          #if defined( USE_COLOR )
          vec3 c = sRGBTransferOETF( vec4( vColor.rgb, 1.0 ) ).rgb;
          #else
          vec3 c = vec3( 1.0 );
          #endif
          vec4 p = clamp( vec4( t.rgb * c, t.a ), 0.0, 1.0 );
          if ( floor( p.a * 255.0 + 0.5 ) <= ${NFS5_ALPHA_REF.toFixed(1)} ) discard;
          float f = nfs5Fog.y > 0.5 ? exp( -nfs5Fog.x * max( vNfs5Depth, 0.0 ) ) : 1.0;
          p.rgb = mix( nfs5FogColor, p.rgb, f );
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( p.rgb, 1.0 ) ).rgb, ${shading.blend ? 'p.a' : '1.0'} );
        }`,
      );
  };
  material.customProgramCacheKey = () => `nfs5-track-${textured ? 't' : 'u'}-${shading.blend ? 'b' : 'o'}`;
  return material;
}

/**
 * The distance from the eye to the sky's geometry along a direction (game axes: `up` its y, `across` its length in
 * x / z): the horizon band's cylinder up to its top, the dome above it (t s = S h - (k / S) t^2 c^2)
 */
export function nfs5SkyDistance(sky: Nfs5Sky, up: number, across: number): number {
  const scale = sky.dome_scale || 1;
  if (up * NFS5_HORIZON_RADIUS <= sky.horizon_top * across) {
    return across > 1e-6 ? NFS5_HORIZON_RADIUS / across : Infinity;
  }
  const h = sky.dome_height;
  const k = sky.dome_curvature;
  return (scale * 2 * h) / (up + Math.sqrt(Math.max(0, up * up + 4 * k * h * across * across)));
}

/**
 * The game's sky around the camera (FUN_0045d4f0: drawn first, without the depth test): its image `texture`
 * (equirectangular, column u at the heading 360 u - 180 clockwise from the game's +Z, the top row straight up; the
 * world's axes are the game's x, z, y) on a sphere centred on the camera, fogged per pixel by the sky's fog
 * (`uniforms`) at the eye depth of the sky's geometry in the pixel's direction (`nfs5SkyDistance`)
 */
export function nfs5SkyMaterial(sky: Nfs5Sky, texture: Texture, uniforms: Nfs5TrackUniforms): MeshBasicMaterial {
  const material = new MeshBasicMaterial({
    side: BackSide,
    depthTest: false,
    depthWrite: false,
    toneMapped: false,
    fog: false,
  });
  material.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, uniforms, {
      nfs5Sky: { value: texture },
      nfs5SkyDome: { value: new Vector3(sky.dome_height, sky.dome_curvature, sky.dome_scale || 1) },
      nfs5SkyTop: { value: sky.horizon_top },
    });
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', `#include <common>\nvarying vec3 vNfs5Direction;`)
      .replace('#include <fog_vertex>', `#include <fog_vertex>\nvNfs5Direction = position;`);
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
        uniform sampler2D nfs5Sky;
        uniform vec3 nfs5SkyDome;
        uniform float nfs5SkyTop;
        uniform vec2 nfs5Fog;
        uniform vec3 nfs5FogColor;
        varying vec3 vNfs5Direction;`,
      )
      .replace(
        '#include <opaque_fragment>',
        `#include <opaque_fragment>
        {
          vec3 d = normalize( vNfs5Direction );
          float across = length( d.xy );
          // the image's pixel: the heading atan2( x, z ) and the elevation of the game's axes
          vec2 skyUv = vec2( atan( d.x, d.y ) / ( 2.0 * PI ) + 0.5, 0.5 + asin( clamp( d.z, -1.0, 1.0 ) ) / PI );
          vec3 s = sRGBTransferOETF( texture2D( nfs5Sky, skyUv ) ).rgb;
          float distance = d.z * ${NFS5_HORIZON_RADIUS.toFixed(1)} <= nfs5SkyTop * across
            ? ${NFS5_HORIZON_RADIUS.toFixed(1)} / max( across, 1e-6 )
            : nfs5SkyDome.z * 2.0 * nfs5SkyDome.x
              / ( d.z + sqrt( max( 0.0, d.z * d.z + 4.0 * nfs5SkyDome.y * nfs5SkyDome.x * across * across ) ) );
          // the eye depth of the sky's point: along the camera's view direction
          vec3 forward = -vec3( viewMatrix[ 0 ][ 2 ], viewMatrix[ 1 ][ 2 ], viewMatrix[ 2 ][ 2 ] );
          float f = nfs5Fog.y > 0.5 ? exp( -nfs5Fog.x * max( distance * dot( d, forward ), 0.0 ) ) : 1.0;
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( mix( nfs5FogColor, s, f ), 1.0 ) ).rgb, 1.0 );
        }`,
      );
  };
  material.customProgramCacheKey = () => 'nfs5-sky';
  return material;
}

/** Applies a fog (`nfs5FogAt`, null: none) to the uniforms, drawn while `shown` */
export function setNfs5Fog(
  uniforms: Nfs5TrackUniforms,
  fog: { density: number; color: [number, number, number] } | null,
  shown: boolean,
) {
  uniforms.nfs5Fog.value.set(fog?.density ?? 0, shown && fog ? 1 : 0);
  if (fog) {
    uniforms.nfs5FogColor.value.set(fog.color[0] / 255, fog.color[1] / 255, fog.color[2] / 255);
  }
}
