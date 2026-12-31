import {
  createInlineTickController,
  Entity3d,
  MapGraph,
  MapGraphNodeType,
  Point3,
  SpriteBatch3dEntity,
  TickOrder,
  writeBatchSprite,
} from '@gg-web-engine/core';
import {
  ThreeDisplayObjectComponent,
  ThreeGgWorld,
  ThreeSpriteBatchComponent,
  ThreeVisualTypeDocRepo,
} from '@gg-web-engine/three';
import {
  BackSide,
  Box3,
  BufferAttribute,
  BufferGeometry,
  Camera,
  Color,
  CubeCamera,
  DoubleSide,
  Float32BufferAttribute,
  DynamicDrawUsage,
  FrontSide,
  Frustum,
  Group,
  InstancedMesh,
  Intersection,
  LinearFilter,
  Material,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  OrthographicCamera,
  PerspectiveCamera,
  PlaneGeometry,
  Quaternion,
  RepeatWrapping,
  Scene,
  ShaderMaterial,
  SRGBColorSpace,
  Texture,
  Vector2,
  Vector3,
  Vector4,
  WebGLCubeRenderTarget,
  WebGLRenderer,
  WebGLRenderTarget,
} from 'three';
import { takeUntil } from 'rxjs';
import { AssetTextureLoader } from './asset-texture-loader';
import {
  Nfs6Ps2Passes,
  NfsuEnvironmentMap,
  NfsuFog,
  NfsuMeshController,
  NfsuObjectShading,
  NfsuReflection,
} from './nfsu-mesh-controller';
import { NfsuCarFlareLayer, nfsuFlareLayer } from './nfsu-car-mesh-controller';
import { SceneSun } from './scene-sky';
import { BuiltChunk, TrackHandleRef, TrackMapEntity, TrackMapEntityOptions } from './track-map-entity';
import { onOffSceneOption, TrackSceneOption } from './track-controller';

/**
 * The Black Box games with an open world of streamed sections, and NFS Hot Pursuit 2 PS2's tracks (a track bundle's
 * sceneries in the same files: TailsLab's Nfs6Ps2TrackBundleSerializer)
 */
export type BlackBoxWorldGame = 'nfsu' | 'nfsu2' | 'nfsmw' | 'nfs6_ps2';

/**
 * "world_layout.json" of TailsLab's BlackBoxWorldSerializer (an NFSU race's, an NFSU2 or NFSMW world): the chunks of
 * the world (the sections holding sceneries)
 */
export interface BlackBoxWorldLayout {
  format_version: number;
  game: BlackBoxWorldGame;
  // the folder of the geometry's files ("world.json", "sections/", "props/", "textures/"), relative to the layout's:
  // the stream file's export ("../STREAM<location>.BUN/"), "" the same folder
  geometry?: string;
  // the textures of the layout's own folder (the light flares', an NFSU race's own), the others in the geometry's
  textures?: string[];
  chunks: BlackBoxWorldChunkInfo[];
  // the chunks drawn wherever the camera is (the Z sections; NFSU: Z0 and the race's; NFS HP2 PS2: the sections
  // 90..99)
  always: number[];
  // NFS HP2 PS2: the visible zones (chunk 0x34106) loading the chunks instead of the drivable sections
  // (`blackBoxZoneGraph`), and the chunks drawn with the camera in no zone (the sections below 100)
  zones?: BlackBoxVisibleZone[];
  outside?: number[];
  // the state of the files written once ("world_objects.json", "world_roads.json", "world_ground.json"): another one
  // when they were written again (another stream or roads file)
  files_version?: string;
}

/** An NFS HP2 PS2 visible zone: a polygon on the ground (x, y) and the chunks drawn with the camera over it */
export interface BlackBoxVisibleZone {
  number: number;
  boundary: [number, number][];
  visible: number[];
}

export interface BlackBoxWorldChunkInfo {
  name: string;
  number: number;
  // its section's file in the geometry's folder ("sections/<name>.json")
  file?: string;
  // index in the streaming sections table of the location bundle
  section: number;
  // the section holding it when it is a scenery a section holds for another number (NFSU's X99), else null
  holder?: string | null;
  // the map graph node, world (z up)
  position: [number, number, number];
  drivable: boolean;
  objects: number;
  // a drivable section's visible list: the chunks drawn while the camera is in it
  visible: number[];
  // its boundary polygon on the ground (x, y), null for none
  boundary: [number, number][] | null;
}

/** "sections/<name>.json": the objects of a chunk (its dummies) */
export interface BlackBoxWorldSection {
  format_version: number;
  name: string;
  number: number;
  position: [number, number, number];
  // the props its objects draw: their name (the folder in "props/"), mesh name, key (the mesh's place in its file) and
  // what the levels of detail read
  props: { [name: string]: BlackBoxWorldMeshStats & { name: string; key: string } };
  objects: BlackBoxWorldObject[];
  // NFSU2's light flares of the section: x, y, z (relative to `position`), type, flags, direction x, y, z
  flares?: number[][];
}

/** What the levels of detail read of a mesh: its header's triangle count, box volume (NFSU2) and triangle density */
export interface BlackBoxWorldMeshStats {
  triangles: number;
  density: number;
  volume?: number;
}

/** A placed object (a scenery instance): world = v.x row0 + v.y row1 + v.z row2 + position (`matrix`: the rows) */
export interface BlackBoxWorldObject {
  id: string;
  name: string;
  // its definition's props by slot (NFSU2: 0 full detail, 1 lower detail, 2 the reflections; NFSMW: 0 full detail,
  // 1 the fallback, 2 lower detail, 3 the reflections)
  props: (string | null)[];
  matrix: number[];
  // relative to the section's position
  position: [number, number, number];
  // the stored position, relative: the centre of the level of detail
  center: [number, number, number];
  // its bounding box (min x y z, max x y z), relative: what the view tests (View_TestBBox)
  box: number[];
  radius: number;
  flags: number;
  // NFSU, NFS HP2 PS2: the least size in pixels each slot is drawn at
  pixels?: number[];
  // NFS HP2 PS2: per slot 1 for a facade, turned about z towards the camera instead of its matrix
  facades?: number[];
}

/**
 * "props/<name>/model.json": a mesh ("geometry.obj": its vertices with their colours, texture coordinates and normals,
 * an object per part) and how each of its parts is drawn; the vertex alpha (`vertex_alpha`: one value for every
 * vertex, or a value per vertex; none: 255) and NFSMW's sky's second texture coordinates (`uv1`), which an OBJ can't
 * hold
 */
export interface BlackBoxWorldMeshInfo {
  format_version: number;
  name: string;
  key: string;
  mesh_id: number | null;
  triangles: number;
  density: number;
  game: BlackBoxWorldGame;
  vertices: number;
  parts: (NfsuObjectShading & { object: string; texture: string | null })[];
  vertex_alpha?: number | number[];
  uv1?: number[];
  // a mesh of the road surface (the ground of the roads)
  road?: boolean;
  // NFSMW: the header's flags (0x80 the trees' wind sway), the markers' type and position (the light flares)
  flags?: number;
  markers?: number[][];
}

/** A loaded mesh: a geometry per part (sharing the vertex arrays) and its JSON */
export interface BlackBoxWorldMesh {
  parts: { object: string; geometry: BufferGeometry }[];
  info: BlackBoxWorldMeshInfo;
}

/** A prop's OBJ as TailsLab writes it: the vertices in file order (shared by the objects), each object's triangles */
export interface BlackBoxPropObj {
  positions: Float32Array;
  // RGB 0..1 (the colours as stored / 255), null without
  colors: Float32Array | null;
  uvs: Float32Array;
  normals: Float32Array | null;
  objects: Map<string, Uint32Array>;
}

/** The vertices and objects of a prop's "geometry.obj" (`write_prop` of TailsLab: "v x y z [r g b]", "vt u v",
 * "vn x y z", "o <part>", "usemtl", "f a/a[/a] ..." with the same index for the vertex, its coordinates and normal) */
export function parseBlackBoxPropObj(text: string): BlackBoxPropObj {
  const positions: number[] = [];
  const colors: number[] = [];
  const uvs: number[] = [];
  const normals: number[] = [];
  const objects = new Map<string, number[]>();
  let current: number[] | null = null;
  let start = 0;
  while (start < text.length) {
    let end = text.indexOf('\n', start);
    if (end < 0) {
      end = text.length;
    }
    const line = text.slice(start, end);
    start = end + 1;
    const values = line.trim().split(/\s+/);
    switch (values[0]) {
      case 'v':
        positions.push(+values[1], +values[2], +values[3]);
        if (values.length >= 7) {
          colors.push(+values[4], +values[5], +values[6]);
        }
        break;
      case 'vt':
        uvs.push(+values[1], +values[2]);
        break;
      case 'vn':
        normals.push(+values[1], +values[2], +values[3]);
        break;
      case 'o':
        current = [];
        objects.set(values[1], current);
        break;
      case 'f':
        if (current) {
          for (let k = 1; k <= 3; k++) {
            current.push(parseInt(values[k], 10) - 1);
          }
        }
        break;
    }
  }
  const count = positions.length / 3;
  return {
    positions: new Float32Array(positions),
    colors: colors.length === count * 3 ? new Float32Array(colors) : null,
    uvs: uvs.length === count * 2 ? new Float32Array(uvs) : new Float32Array(count * 2),
    normals: normals.length === count * 3 ? new Float32Array(normals) : null,
    objects: new Map([...objects].map(([name, indices]) => [name, new Uint32Array(indices)])),
  };
}

/**
 * The geometries of a prop's parts from its "model.json" and "geometry.obj": `position`, `uv`, `normal` (when it has
 * them), `uv1` (NFSMW's sky), `color` uint8 RGBA as stored (the OBJ's RGB x 255 and `vertex_alpha`), every part's
 * triangles its index
 */
export function blackBoxPropGeometries(info: BlackBoxWorldMeshInfo, obj: BlackBoxPropObj): BlackBoxWorldMesh['parts'] {
  const count = obj.positions.length / 3;
  const attributes: [string, BufferAttribute][] = [
    ['position', new BufferAttribute(obj.positions, 3)],
    ['uv', new BufferAttribute(obj.uvs, 2)],
  ];
  if (obj.normals) {
    attributes.push(['normal', new BufferAttribute(obj.normals, 3)]);
  }
  if (info.uv1 && info.uv1.length === count * 2) {
    attributes.push(['uv1', new BufferAttribute(new Float32Array(info.uv1), 2)]);
  }
  if (obj.colors) {
    const colors = new Uint8Array(count * 4);
    const alpha = info.vertex_alpha ?? 255;
    for (let i = 0; i < count; i++) {
      colors[i * 4] = Math.round(obj.colors[i * 3] * 255);
      colors[i * 4 + 1] = Math.round(obj.colors[i * 3 + 1] * 255);
      colors[i * 4 + 2] = Math.round(obj.colors[i * 3 + 2] * 255);
      colors[i * 4 + 3] = typeof alpha === 'number' ? alpha : alpha[i];
    }
    attributes.push(['color', new BufferAttribute(colors, 4, true)]);
  }
  return info.parts
    .filter(part => obj.objects.has(part.object))
    .map(part => {
      const geometry = new BufferGeometry();
      attributes.forEach(([name, attribute]) => geometry.setAttribute(name, attribute));
      geometry.setIndex(new BufferAttribute(obj.objects.get(part.object)!, 1));
      return { object: part.object, geometry };
    });
}

/**
 * Where the world's files come from: `baseUrl` the folder of the location's export ("world_layout.json", its own
 * textures: `textures`), the geometry's folder by the layout's `geometry` (its "world.json", "sections/", "props/",
 * "textures/"; TailsLab's editor: the same folder). By default the files are there (nfs-web, a whole export);
 * TailsLab's editor writes a section's file and the props when they are asked for (`TrackMapEntityOptions.chunkFiles`
 * / `exportAssets`)
 */
export class BlackBoxWorldSource {
  // the layout's geometry folder (relative to `baseUrl`), its chunks' section files and the textures of `baseUrl`
  private geometry = '';
  private chunkFiles: string[] = [];
  private localTextures = new Set<string>();
  // the textures of the geometry's folder ("world.json" `textures`), null: unknown (TailsLab's editor writes the
  // textures its props draw, every one it finds)
  private geometryTextures: Set<string> | null = null;
  private layoutLoad: Promise<BlackBoxWorldLayout | null> | null = null;

  constructor(
    readonly baseUrl: string,
    private readonly options: Pick<TrackMapEntityOptions, 'chunkFiles' | 'exportAssets'> = {},
  ) {}

  // The geometry's folder
  get geometryUrl(): string {
    return `${this.baseUrl}${this.geometry}`;
  }

  // "world_layout.json" (read again when the last read failed: the editor writes it with the first sections)
  layout(): Promise<BlackBoxWorldLayout | null> {
    if (!this.layoutLoad) {
      const load = fetch(`${this.baseUrl}world_layout.json`, { cache: 'no-store' })
        .then(r => (r.ok ? r.json() : null))
        .catch(() => null)
        .then(async (layout: BlackBoxWorldLayout | null) => {
          if (layout) {
            this.geometry = layout.geometry || '';
            this.chunkFiles = layout.chunks.map(c => c.file || '');
            this.localTextures = new Set(layout.textures || []);
            if (!this.options.chunkFiles) {
              const world = await fetch(`${this.geometryUrl}world.json`)
                .then(r => (r.ok ? r.json() : null))
                .catch(() => null);
              this.geometryTextures = world?.textures ? new Set(world.textures) : null;
            }
          } else {
            this.layoutLoad = null;
          }
          return layout;
        });
      this.layoutLoad = load;
    }
    return this.layoutLoad;
  }

  // Whether a texture is there: the layout's own ones and the geometry's (a prop names an NFSU race's own texture, which
  // another race's export lacks)
  hasTexture(name: string): boolean {
    return this.localTextures.has(name) || !this.geometryTextures || this.geometryTextures.has(name);
  }

  // The URL of a texture: the layout's own ones in its folder, the others in the geometry's
  textureUrl(name: string): string {
    return `${this.localTextures.has(name) ? this.baseUrl : this.geometryUrl}textures/${name}.png`;
  }

  // The section of chunk `index` (TailsLab's editor: the file the backend writes for the node)
  async loadSection(
    node: MapGraphNodeType,
    index: string | null,
  ): Promise<{ section: BlackBoxWorldSection; version: string }> {
    let url = '';
    let version = '';
    if (this.options.chunkFiles) {
      const files = await this.options.chunkFiles(node);
      url = files.files?.find(f => f.endsWith('.json') && !f.endsWith('.collision.json')) || '';
      version = files.version;
    } else {
      await this.layout();
      const file = index !== null ? this.chunkFiles[+index] : undefined;
      url = file ? `${this.geometryUrl}${file}` : `${node.path}.json`;
    }
    const response = await fetch(version ? `${url}?v=${version}` : url);
    if (!response.ok) {
      throw new Error(`Could not load ${url}`);
    }
    return { section: await response.json(), version };
  }

  // The props of `names` (null: one that cannot be loaded); `query` added to their files' URLs (written again)
  async loadMeshes(names: string[], query: string = ''): Promise<{ [name: string]: BlackBoxWorldMesh | null }> {
    if (this.options.exportAssets) {
      await this.options.exportAssets('meshes', { keys: names });
    }
    await this.layout();
    const loaded = await Promise.all(
      names.map(async name => {
        try {
          const ok = (r: Response): Response => {
            if (!r.ok) {
              throw new Error(r.statusText);
            }
            return r;
          };
          const folder = `${this.geometryUrl}props/${encodeURIComponent(name)}/`;
          const [text, info] = await Promise.all([
            fetch(`${folder}geometry.obj${query}`).then(r => ok(r).text()),
            fetch(`${folder}model.json${query}`).then(r => ok(r).json()),
          ]);
          return [name, { parts: blackBoxPropGeometries(info, parseBlackBoxPropObj(text)), info }] as const;
        } catch (err) {
          console.error(`Could not load the prop ${name}`, err);
          return [name, null] as const;
        }
      }),
    );
    return Object.fromEntries(loaded);
  }
}

// The game's detail settings NFSMW's scenery is drawn at by default: world detail 3 (g_WorldLodLevel 0x9017f4, the PC
// game's highest: 0x6d2100) and shadow detail 0 (g_ShadowDetail 0x901830: the baked shadow meshes drawn; from 2 the
// game draws shadow maps instead, not drawn here)
export const NFSMW_WORLD_DETAIL = 3;
export const NFSMW_SHADOW_DETAIL = 0;
// objects the players' main views hide (their cull mask 0x10 | 0x2, View_SetupCull 0x4fae40): 0x2 drawn in the road
// reflection only, 0x10 shown at run time by the scenery overrides (race barriers, smackables)
const HIDDEN_IN_MAIN_VIEWS = 0x2 | 0x10;

/**
 * Whether speed.exe draws an object of these flags at these detail settings, in every view: a baked shadow mesh (flag
 * 0x100) below shadow detail 2 only (Scenery_CullInstance 0x729120, 0x6c29a0); one of flag 0x80000 at world detail 3
 * only, one of 0x40000 below it only unless it has 0x100 (Scenery_DrawView 0x723fa0; most baked shadow meshes SHD_*
 * have 0x40000 | 0x100: drawn at every world detail)
 */
function nfsmwDetailShown(flags: number, worldDetail: number, shadowDetail: number): boolean {
  if (flags & 0x100 && shadowDetail >= 2) {
    return false;
  }
  return worldDetail === 3 ? !(flags & 0x40000) || !!(flags & 0x100) : !(flags & 0x80000);
}

/**
 * Whether the players' main views draw an object of these flags at all: not one of `HIDDEN_IN_MAIN_VIEWS`
 * (Scenery_CullInstance 0x729120), drawn at the detail settings (`nfsmwDetailShown`)
 */
export function nfsmwObjectShown(
  flags: number,
  worldDetail: number = NFSMW_WORLD_DETAIL,
  shadowDetail: number = NFSMW_SHADOW_DETAIL,
): boolean {
  return !(flags & HIDDEN_IN_MAIN_VIEWS) && nfsmwDetailShown(flags, worldDetail, shadowDetail);
}

/**
 * The level of detail slot speed.exe's Scenery_CullInstance (0x729120) draws an object with in a player's main view,
 * null for none: not shown (`nfsmwObjectShown`), behind the camera plane, or smaller than 18 pixels. Its size is K x R
 * / max(d - R, R) pixels (View_GetPixelSize 0x729060: R = radius + 6, d its centre's distance from the camera, K the
 * focal length in pixels), + 10 with flag 0x2000000. Slot 0 at world detail 2 and 3, but slot 2 when its slot 0 mesh
 * has 40 triangles or more, it is 25 m away or more and size / max(that mesh's triangle density, 6) < 8.7; slot 2 below
 * world detail 2 (slot 1 is never chosen)
 */
export function nfsmwObjectSlot(
  flags: number,
  radius: number,
  center: Vector3,
  camera: Vector3,
  forward: Vector3,
  focalPixels: number,
  slot0: { triangles: number; density: number } | null,
  worldDetail: number = NFSMW_WORLD_DETAIL,
  shadowDetail: number = NFSMW_SHADOW_DETAIL,
): 0 | 2 | null {
  if (!nfsmwObjectShown(flags, worldDetail, shadowDetail)) {
    return null;
  }
  const r = radius + 6;
  const dx = center.x - camera.x;
  const dy = center.y - camera.y;
  const dz = center.z - camera.z;
  if (dx * forward.x + dy * forward.y + dz * forward.z < -r) {
    return null;
  }
  const d = Math.sqrt(dx * dx + dy * dy + dz * dz);
  let size = Math.trunc((focalPixels * r) / Math.max(d - r, r));
  if (size < 2) {
    return null;
  }
  if (flags & 0x2000000) {
    size += 10;
  }
  if (size < 18) {
    return null;
  }
  if (worldDetail < 2) {
    return 2;
  }
  const lowDetail = !!slot0 && slot0.triangles >= 40 && d >= 25 && size / Math.max(slot0.density, 6) < 8.7;
  return lowDetail ? 2 : 0;
}

/**
 * The mesh a slot draws: the scenery loader (0x7311f0) gives slots 0 and 2 the model of slot 1 when they have none
 */
export function nfsmwSlotMesh(meshes: (string | null)[], slot: number): string | null {
  return meshes[slot] || (slot === 0 || slot === 2 ? meshes[1] || null : null);
}

// The views of the cull mask 0x1800 of speed.exe (View_SetupCull 0x4fae40): the road reflection (view 4, mask 0x800 |
// 0x10, its scenery drawn only while it rains: nfs-web decomp/nfsmw/port-work/rendering/reflections.md) and the
// environment map faces (views 0x12..0x17, mask 0x1000 | 0x100 | 0x10 | 0x2), both with 0x8000040.
// Scenery_CullInstance 0x729120 hides an object when (its flags, 0x8000040 added to one of 0x40 or 0x8000000) ^
// 0xffffff60 & the mask & 0x80000ff: only objects of flag 0x40 (or 0x8000000), never those of 0x10, in the faces never
// those of 0x2 (the road reflection's own)

/**
 * Whether speed.exe draws an object of these flags in the road reflection (`environment` false) or the environment map
 * faces (`environment` true) at all: one of flag 0x40 or 0x8000000, not 0x10, in the faces not 0x2
 * (Scenery_CullInstance 0x729120), drawn at the detail settings (`nfsmwDetailShown`)
 */
export function nfsmwReflectionViewShown(
  flags: number,
  environment: boolean,
  worldDetail: number = NFSMW_WORLD_DETAIL,
  shadowDetail: number = NFSMW_SHADOW_DETAIL,
): boolean {
  if (!(flags & (0x40 | 0x8000000)) || flags & 0x10 || (environment && flags & 0x2)) {
    return false;
  }
  return nfsmwDetailShown(flags, worldDetail, shadowDetail);
}

/**
 * The slot speed.exe's Scenery_CullInstance (0x729120) draws an NFSMW object with in a view of the mask 0x1800 at a
 * size of `size` pixels (null: behind the camera plane), null for none: none below 2 pixels, the size + 10 with flag
 * 0x2000000, then from 32 pixels slot 2 for flag 0x80, slot 0 for 0x1000100 (the terrain, the baked shadows), else
 * slot 3; none without that slot's mesh (`nfsmwSlotMesh`: slots 0 and 2 fall back to slot 1, slot 3 to none)
 */
export function nfsmwReflectionViewSlot(
  flags: number,
  size: number | null,
  meshes: (string | null)[],
): 0 | 2 | 3 | null {
  if (size === null || size < 2) {
    return null;
  }
  if (flags & 0x2000000) {
    size += 10;
  }
  if (size < 32) {
    return null;
  }
  const slot = flags & 0x80 ? 2 : flags & 0x1000100 ? 0 : 3;
  return nfsmwSlotMesh(meshes, slot) ? slot : null;
}

// The environment map of speed.exe at its highest setting (___eDisplayFrame 0x6de300, after the road reflection; views
// 0x12..0x17 = render target records 5..10, the cube's faces +X, -X, +Y, -Y, +Z, -Z: 0x6bd0d0, 0x6bd4b0):
// - a 256 x 256 cube (0x8f8ff4), every face every frame (EnableEnvMap 3: the schedule 0x8f9028, 0x8f9018), at the car
//   the player's camera follows, EnvMapEyeOffset (0, 0, 0.95) above its geometry position (UpdateEnvironmentMapCameras
//   0x756060, 0x9053b0);
// - each face view 1's camera turned to it (eEnvMap::UpdateCameras 0x6da350: speed2.exe's turns, a cube in the world's
//   axes looked up by world directions), FOV 90 degrees (0x987db8), near 0.5, far 100 m (0x8f9010, 0x8f9014);
// - each face cleared to black (0x6bd3b0), the sky dome without depth at 0.0065 of its size at the face's camera
//   (StuffSkyLayer 0x6db310, layer 3), the scenery of the mask above with Car Reflection Detail 0x9017bc on
//   (Scenery_DrawView 0x723fa0 with 0: `nfsmwReflectionViewShown`, `nfsmwEnvironmentSlot`), its objects of flag 0x100
//   raised 2 m (0x902148), then the world's and the cars' light flares; no cars
/** The size of a face of NFSMW's environment map cube (speed.exe 0x8f8ff4) */
export const NFSMW_ENVIRONMENT_FACE_SIZE = 256;
/** The near and far planes of NFSMW's environment map faces (speed.exe 0x8f9010, 0x8f9014) */
export const NFSMW_ENVIRONMENT_NEAR = 0.5;
export const NFSMW_ENVIRONMENT_FAR = 100;
/** How far above the car's position NFSMW's environment map is rendered (EnvMapEyeOffset, speed.exe 0x9053b0) */
export const NFSMW_ENVIRONMENT_RAISE = 0.95;
/** The scale of the sky dome in NFSMW's environment map faces (StuffSkyLayer speed.exe 0x6db310, views 0x12..0x17) */
export const NFSMW_ENVIRONMENT_SKY_SCALE = 0.0065;
// how far the faces raise an object of flag 0x100 (a baked shadow) with a matrix (Scenery_CullInstance 0x729120,
// 0x902148)
const NFSMW_ENVIRONMENT_SHADOW_RAISE = 2;

/**
 * The slot speed.exe draws an NFSMW object with in the environment map faces, null for none: shown there
 * (`nfsmwReflectionViewShown`), its slot by its size (`nfsmwReflectionViewSlot`), R = radius + 6 from the cube's centre
 * with the faces' focal length in pixels (eView +0xc: half the screen's width / tan(45 degrees), 0x6be9f0), without
 * the camera plane test (each face has its own: an object behind one is in front of another)
 */
export function nfsmwEnvironmentSlot(
  flags: number,
  radius: number,
  center: Vector3,
  centre: Vector3,
  focalPixels: number,
  meshes: (string | null)[],
  worldDetail: number = NFSMW_WORLD_DETAIL,
  shadowDetail: number = NFSMW_SHADOW_DETAIL,
): 0 | 2 | 3 | null {
  if (!nfsmwReflectionViewShown(flags, true, worldDetail, shadowDetail)) {
    return null;
  }
  const r = radius + 6;
  const d = center.distanceTo(centre);
  return nfsmwReflectionViewSlot(flags, Math.trunc((focalPixels * r) / Math.max(d - r, r)), meshes);
}

/**
 * How far NFSMW's environment map faces raise an object of these flags (Scenery_CullInstance 0x729120: one of flag
 * 0x100, the baked shadows, 2 m; one without a matrix, flag 0x200, is drawn as stored)
 */
export function nfsmwEnvironmentRaise(flags: number): number {
  return flags & 0x200 || !(flags & 0x100) ? 0 : NFSMW_ENVIRONMENT_SHADOW_RAISE;
}

// What speed2.exe draws of the scenery (Scenery_CullInstance 0x5d6570) in a player's main view, one screen, in free
// roam (a forward race), at the highest world detail (Render_GetWorldDetail 0x5be1c0: 2)
export const NFSU2_WORLD_DETAIL = 2;
// objects the main views hide (View_SetupCull 0x4888a0: the view mask & (flags ^ 0x60)): 0x2 drawn in the reflections
// only, 0x8 hidden in forward races, 0x10 shown at run time by the scenery overrides (race barriers, smackables)
const NFSU2_HIDDEN_IN_MAIN_VIEWS = 0x2 | 0x8 | 0x10;

/** Whether a player's main view draws an NFSU2 object of these flags at all (not one of the hidden ones) */
export function nfsu2ObjectShown(flags: number): boolean {
  return !(flags & NFSU2_HIDDEN_IN_MAIN_VIEWS);
}

/**
 * The level of detail slot speed2.exe's Scenery_CullInstance (0x5d6570) draws an NFSU2 object with in a player's main
 * view, null for none: hidden by its flags (`NFSU2_HIDDEN_IN_MAIN_VIEWS`), behind the camera plane, or smaller than 17
 * pixels. Its size is K x R / max(d - R, R) pixels (View_GetPixelSize 0x5d64d0: R = radius + 6, d its centre's distance
 * from the camera, K the focal length in pixels); slot 0 at world detail 2 when its mesh has fewer than 40 triangles
 * or a box volume and size / max(its triangle density, 6) of 4 or more, else slot 1
 */
export function nfsu2ObjectSlot(
  flags: number,
  radius: number,
  center: Vector3,
  camera: Vector3,
  forward: Vector3,
  focalPixels: number,
  slot0: BlackBoxWorldMeshStats | null,
  worldDetail: number = NFSU2_WORLD_DETAIL,
): 0 | 1 | null {
  if (!nfsu2ObjectShown(flags)) {
    return null;
  }
  const size = objectPixelSize(radius + 6, center, camera, forward, focalPixels);
  if (size === null || size < 17) {
    return null;
  }
  const fullDetail =
    worldDetail >= 2 &&
    !!slot0 &&
    (slot0.triangles < 40 || ((slot0.volume ?? 0) > 0 && size / Math.max(slot0.density, 6) >= 4));
  return fullDetail ? 0 : 1;
}

/** The mesh a slot of an NFSU2 object draws: its own (none: not drawn, speed2.exe 0x5d6570) */
export function nfsu2SlotMesh(meshes: (string | null)[], slot: number): string | null {
  return meshes[slot] || null;
}

// What Speed1.exe draws of the scenery (0x445ec0) in a player's main view, one screen, in a forward race: objects the
// main view hides (the view mask & (flags ^ 0x60)): 0x2 drawn in the road reflection only, 0x8 hidden in forward races,
// 0x10 a smackable stands in for it
const NFSU_HIDDEN_IN_MAIN_VIEWS = 0x2 | 0x8 | 0x10;

/** Whether a player's main view draws an NFSU object of these flags at all (not one of the hidden ones) */
export function nfsuObjectShown(flags: number): boolean {
  return !(flags & NFSU_HIDDEN_IN_MAIN_VIEWS);
}

/**
 * The level of detail slot Speed1.exe (0x445ec0) draws an NFSU object with in a player's main view, null for none:
 * hidden by its flags (`NFSU_HIDDEN_IN_MAIN_VIEWS`), else `minPixelSizeSlot`
 */
export function nfsuObjectSlot(
  flags: number,
  radius: number,
  center: Vector3,
  camera: Vector3,
  forward: Vector3,
  focalPixels: number,
  meshes: (string | null)[],
  pixels: number[],
): number | null {
  return nfsuObjectShown(flags) ? minPixelSizeSlot(radius, center, camera, forward, focalPixels, meshes, pixels) : null;
}

/**
 * An object's size on the screen in pixels, K x R / max(d - R, R) (View_GetPixelSize: R its radius + the game's margin,
 * d its centre's distance from the camera, K the focal length in pixels), truncated; null behind the camera plane (its
 * centre more than R behind it)
 */
function objectPixelSize(
  r: number,
  center: Vector3,
  camera: Vector3,
  forward: Vector3,
  focalPixels: number,
): number | null {
  const dx = center.x - camera.x;
  const dy = center.y - camera.y;
  const dz = center.z - camera.z;
  if (dx * forward.x + dy * forward.y + dz * forward.z < -r) {
    return null;
  }
  const d = Math.sqrt(dx * dx + dy * dy + dz * dz);
  return Math.trunc((focalPixels * r) / Math.max(d - r, r));
}

// The road reflection view of Speed1.exe and speed2.exe (view 4, ROADREFLECTION, drawn at the highest road reflection
// setting into a 320 x 240 target, ReflectedTex): the player's camera, the view mask 0x800 | 0x10 | 0x8 (a forward
// race) | 0x40 (View_SetupCull Speed1.exe 0x53e290, speed2.exe 0x4888a0: the mask & (flags ^ 0x60) hides): only the
// objects of flag 0x40 are drawn there, never those of 0x10 or 0x8; each drawn with its matrix's m[2][2] negated
// (Scenery_CullInstance: flipped about its origin, below the road it stands on), one without a matrix as stored
const REFLECTION_HIDDEN = 0x10 | 0x8;

/** Whether the road reflection view draws an NFSU / NFSU2 object of these flags at all */
export function reflectionObjectShown(flags: number): boolean {
  return !!(flags & 0x40) && !(flags & REFLECTION_HIDDEN);
}

/**
 * The slot Speed1.exe (0x445ec0) draws an NFSU object with in the road reflection view, null for none: slot 4 when it
 * has a mesh and its size on the screen (as the main view's, R = radius + 4, more than 1 pixel) reaches its least size
 * (`pixels[4]`, the definition's `min_pixel_sizes`)
 */
export function nfsuReflectionSlot(
  flags: number,
  radius: number,
  center: Vector3,
  camera: Vector3,
  forward: Vector3,
  focalPixels: number,
  meshes: (string | null)[],
  pixels: number[],
): 4 | null {
  if (!reflectionObjectShown(flags) || !meshes[4]) {
    return null;
  }
  const size = objectPixelSize(radius + 4, center, camera, forward, focalPixels);
  return size !== null && size >= 2 && (pixels[4] ?? 0) <= size ? 4 : null;
}

// NFSU2's objects speed2.exe's road reflection culls but never draws: the view is drawn by Scenery_DrawView 0x5d6ad0
// with 8 alone (0x5caad0), which skips the entries of flag 0x400 (the terrain and a few overhangs, flags 0x560)
const NFSU2_REFLECTION_SKIPPED = 0x400;

/**
 * The slot speed2.exe's Scenery_CullInstance (0x5d6570) puts an NFSU2 object in with a view of the mask 0x1800 (the road
 * reflection 0x800, the environment map faces 0x1000) at a size of `size` pixels (null: behind the camera plane), null
 * for none: from 32 pixels, slot 2, slot 1 for an object of flag 0x400; none without that slot's mesh
 */
export function nfsu2ReflectionViewSlot(flags: number, size: number | null, meshes: (string | null)[]): 1 | 2 | null {
  if (!reflectionObjectShown(flags) || size === null || size < 32) {
    return null;
  }
  const slot = flags & 0x400 ? 1 : 2;
  return meshes[slot] ? slot : null;
}

/**
 * The slot speed2.exe draws an NFSU2 object with in the road reflection view, null for none: its slot of the view
 * (`nfsu2ReflectionViewSlot`, its size as the main view's, R = radius + 6: the same camera, View_UpdateMatrices
 * 0x5c7ec0), never one of flag 0x400 (culled with slot 1, but skipped by the view's drawing, `NFSU2_REFLECTION_SKIPPED`)
 */
export function nfsu2ReflectionSlot(
  flags: number,
  radius: number,
  center: Vector3,
  camera: Vector3,
  forward: Vector3,
  focalPixels: number,
  meshes: (string | null)[],
): 2 | null {
  if (flags & NFSU2_REFLECTION_SKIPPED) {
    return null;
  }
  const size = objectPixelSize(radius + 6, center, camera, forward, focalPixels);
  return nfsu2ReflectionViewSlot(flags, size, meshes) === 2 ? 2 : null;
}

// The environment map faces of speed2.exe (views 0x11, 0x13, 0x14, 0x15, 0x10, 0x12 = the cube's faces +X, -X, +Y, -Y,
// +Z, -Z, 0x5c33d0): a 128 x 128 A8R8G8B8 cube (0x5ba4b0, 0x7fee6c), rendered at the car the player's camera follows
// (0x61ab50: its position + 0.95 m up, 0x803e58) with view 1's camera turned to each face (EnvMap_SetupViews 0x5c3450:
// the cube in the camera's axes, which the car effect looks up by the reflected ray x WorldView: a cube in the world's
// axes looked up by world directions, emu_envmap.py), FOV 90 degrees (0x871b90), near 0.5, far 64 m (0x7fee88,
// 0x7fee8c), every face every frame at the highest setting (g_CarEnvironmentMapEnable 3: the schedule 0x7feea0,
// 0x7fee90), each cleared to black (0x5ba3c0), the sky dome SKYDOME_ENVMAP without depth (0x60f880: not in the game's
// files, nothing drawn), the scenery (g_CarEnvironmentMapUpdateData 1: Scenery_DrawView 0x5d6ad0 with 0) of the view
// mask 0x1000 | 0x40 | 0x10 | 0x8 (View_SetupCull 0x4888a0: objects of flag 0x40, not 0x10 or 0x8; `nfsu2EnvironmentSlot`)
// as stored, drawn with fx\worldnofog.efx (0x5c5930: every effect but the car's in a view drawn into a target: no fog,
// no road reflection), then the world's light flares (0x491860, 0x494270); no cars
/** The size of a face of NFSU2's environment map cube (speed2.exe 0x7fee6c) */
export const NFSU2_ENVIRONMENT_FACE_SIZE = 128;
/** How far above the car's position NFSU2's environment map is rendered (speed2.exe 0x803e58) */
export const NFSU2_ENVIRONMENT_RAISE = 0.95;
/**
 * The focal length in pixels NFSU2's environment map faces size the objects by (View_UpdateMatrices 0x5c7ec0: 256 /
 * tan(FOV / 2), 0x78d860, the faces' FOV 90 degrees)
 */
export const NFSU2_ENVIRONMENT_FOCAL = 256;

/**
 * The slot speed2.exe draws an NFSU2 object with in the environment map faces, null for none: its slot of the view
 * (`nfsu2ReflectionViewSlot`: slot 1 with flag 0x400, the terrain among them, else slot 2; Scenery_DrawView 0x5d6ad0
 * with 0 draws them all), its size R = radius + 6 from the cube's centre with the faces' focal length
 * (`NFSU2_ENVIRONMENT_FOCAL`), taken without the camera plane test (each face has its own: an object behind one is in
 * front of another)
 */
export function nfsu2EnvironmentSlot(
  flags: number,
  radius: number,
  center: Vector3,
  centre: Vector3,
  focalPixels: number,
  meshes: (string | null)[],
): 1 | 2 | null {
  const r = radius + 6;
  const d = center.distanceTo(centre);
  return nfsu2ReflectionViewSlot(flags, Math.trunc((focalPixels * r) / Math.max(d - r, r)), meshes);
}

/**
 * The matrix an object is drawn with in the road reflection view: its matrix with m[2][2] negated (Speed1.exe 0x445ec0,
 * speed2.exe 0x5d6570), the matrix of an object without one (`noMatrix`) as it is; `into` is set and returned
 */
export function reflectionMatrix(matrix: Matrix4, noMatrix: boolean, into: Matrix4 = new Matrix4()): Matrix4 {
  into.copy(matrix);
  if (!noMatrix) {
    into.elements[10] = -into.elements[10];
  }
  return into;
}

// The environment map views of Speed1.exe (views 10..15, ENVMAP: the 6 faces of a 128 x 128 A8R8G8B8 cube, 0x40b340,
// table 0x702a84): each face a camera at the player's camera (0x40ad60: view 1's camera matrix turned to the face, near
// 0.5, far 64 m: 0x702aa4, 0x702aa8), every face every frame at the highest setting (EnvMap 3: the schedule 0x702ac0,
// 0x702aac), cleared to black (0x40abd0), the sky dome SKYDOME_ENVMAP drawn without depth (0x571870), then the scenery
// at the view mask 0x1000 | 0x100 | 0x20 | 0x10 | 0x8 (a forward race; View_SetupCull 0x53e290, the mask's low byte &
// (flags ^ 0x60) hides: only objects of flag 0x20, never those of 0x10 or 0x8), each object's slot 5 (Scenery_CullInstance
// 0x445ec0), an object of flag 0x100 raised 2 m (0x6b7810); no cars (Render_DrawWorld 0x409580 draws none there)
const ENVIRONMENT_HIDDEN = 0x10 | 0x8;
/** The size of a face of NFSU's environment map cube (Speed1.exe 0x702a84) */
export const NFSU_ENVIRONMENT_FACE_SIZE = 128;
/** The near and far planes of NFSU's environment map views (Speed1.exe 0x702aa4, 0x702aa8: the cameras' +0xbc, +0xc0) */
export const NFSU_ENVIRONMENT_NEAR = 0.5;
export const NFSU_ENVIRONMENT_FAR = 64;
// how far an object of flag 0x100 is raised in the environment map views (Scenery_CullInstance 0x445ec0, 0x6b7810)
const NFSU_ENVIRONMENT_RAISE = 2;

/**
 * The slot Speed1.exe (0x445ec0) draws an NFSU object with in the environment map views, null for none: slot 5 when the
 * object has flag 0x20 (not 0x10 or 0x8), a mesh in slot 5 and its size (R = radius + 4, K the face's focal length in
 * pixels) more than 1 pixel and at least its least size (`pixels[5]`). The size is taken without the camera plane test
 * (each face has its own: an object behind one is in front of another)
 */
export function nfsuEnvironmentSlot(
  flags: number,
  radius: number,
  center: Vector3,
  camera: Vector3,
  focalPixels: number,
  meshes: (string | null)[],
  pixels: number[],
): 5 | null {
  if (!(flags & 0x20) || flags & ENVIRONMENT_HIDDEN || !meshes[5]) {
    return null;
  }
  const r = radius + 4;
  const d = center.distanceTo(camera);
  const size = Math.trunc((focalPixels * r) / Math.max(d - r, r));
  return size >= 2 && (pixels[5] ?? 0) <= size ? 5 : null;
}

/**
 * How far NFSU's environment map views raise an object of these flags (Speed1.exe 0x445ec0: flag 0x100, 2 m; an object
 * without a matrix, flag 0x200, is drawn as stored)
 */
export function nfsuEnvironmentRaise(flags: number): number {
  return flags & 0x200 || !(flags & 0x100) ? 0 : NFSU_ENVIRONMENT_RAISE;
}

/**
 * The slot of an object drawn by the least size of each slot (NFSU's Speed1.exe 0x445ec0, NFS HP2 PS2's
 * ScenerySectionHeader::DrawAScenery SLUS_203.62 0x14fe18), null for none: behind the camera plane, smaller than 2
 * pixels, or no slot of 0..3 with a mesh whose least size (`pixels`, the definition's `min_pixel_sizes`) its size
 * reaches. Its size is K x R / max(d - R, R) pixels (R = radius + 4, d its centre's distance from the camera, K the
 * focal length in pixels: Speed1.exe 0x445e10, eView::GetPixelSize 0x1075b8)
 */
export function minPixelSizeSlot(
  radius: number,
  center: Vector3,
  camera: Vector3,
  forward: Vector3,
  focalPixels: number,
  meshes: (string | null)[],
  pixels: number[],
): number | null {
  const size = objectPixelSize(radius + 4, center, camera, forward, focalPixels);
  if (size === null || size < 2) {
    return null;
  }
  for (let slot = 0; slot < 4; slot++) {
    if (meshes[slot] && (pixels[slot] ?? 0) <= size) {
      return slot;
    }
  }
  return null;
}

// NFS HP2 PS2 objects drawn in races of one direction only (SetupSceneryCullInfo SLUS_203.62 0x10f858: the barriers
// closing the roads the race does not drive, the start lines), and those drawn in no view (0x10)
const NFS6_PS2_DIRECTION_FLAGS: { [direction: string]: number } = { forward: 0x4, backward: 0x8 };
const NFS6_PS2_NEVER_DRAWN = 0x10;

/**
 * Whether NFS HP2 PS2's main view draws an object of these flags (ScenerySectionHeader::DrawAScenery 0x14fe18: flags &
 * the view's cull mask of SetupSceneryCullInfo 0x10f858): never with 0x10, one of a race direction (0x4 forward, 0x8
 * backward) in races of that `direction` only (forward without one), one of 0x1 not in the view modes 3 and 4
 * (eGetCurrentViewMode: `viewMode`); 0x2 is hidden in the views 4..9 only (not the players' main views 1, 2), which
 * also raise the objects of 0x100 by 2 m: both drawn as stored here
 */
export function nfs6Ps2ObjectShown(flags: number, direction: string = 'forward', viewMode: number = 0): boolean {
  if (flags & NFS6_PS2_NEVER_DRAWN) {
    return false;
  }
  if (flags & 0x1 && (viewMode === 3 || viewMode === 4)) {
    return false;
  }
  const own = NFS6_PS2_DIRECTION_FLAGS[direction] ?? 0x4;
  return !(flags & (0x4 | 0x8) & ~own);
}

/**
 * The matrix of an NFS HP2 PS2 facade (CreateFacadeMatrix SLUS_203.62 0x14fda8): turned about z by the heading from
 * the camera to its position (bATan(dx, dy) = atan2(dy, dx)), at its position; `into` is set and returned
 */
export function nfs6Ps2FacadeMatrix(position: Vector3, camera: Vector3, into: Matrix4 = new Matrix4()): Matrix4 {
  return into.makeRotationZ(Math.atan2(position.y - camera.y, position.x - camera.x)).setPosition(position);
}

/** An object as the levels of detail see it */
export interface BlackBoxWorldLodObject {
  flags: number;
  radius: number;
  // the centre of its level of detail
  center: Vector3;
  meshes: (string | null)[];
  // NFSU: the least size in pixels of each slot
  pixels?: number[];
  // what its slot 0 mesh's header says (NFSU2, NFSMW)
  slot0: BlackBoxWorldMeshStats | null;
}

/** The game's detail settings a world is drawn at (NFSMW's g_WorldLodLevel 0..3 and g_ShadowDetail) */
export interface BlackBoxWorldDetail {
  world: number;
  shadow: number;
  // NFS HP2 PS2's view mode (`BlackBoxWorldRules.viewModes`)
  view?: number;
}

/** How a game draws its world's objects in a player's main view */
export interface BlackBoxWorldRules {
  game: BlackBoxWorldGame;
  // the levels of detail the viewer offers: -1 as the game, else a slot drawn everywhere
  lodLevels: number[];
  // the detail settings the viewer offers (NFSMW), none for a game drawing at one
  detail?: { world: number[]; shadow: number[]; worldTooltip: string; shadowTooltip: string };
  // the view modes whose drawing differs (NFS HP2 PS2), none for a game drawing every view mode alike
  viewModes?: { choices: number[]; labels: string[]; tooltip: string };
  // whether an object of these flags is drawn at all, in a race of `direction` (the viewer's "Race objects": NFS HP2
  // PS2's objects of one direction), at the `detail` settings
  shown(flags: number, direction?: string, detail?: BlackBoxWorldDetail): boolean;
  // the slot it draws by its size on the screen (`nfsuObjectSlot`, `nfsmwObjectSlot`, `nfsu2ObjectSlot`,
  // `minPixelSizeSlot`)
  slot(
    o: BlackBoxWorldLodObject,
    camera: Vector3,
    forward: Vector3,
    focalPixels: number,
    direction?: string,
    detail?: BlackBoxWorldDetail,
  ): number | null;
  // the mesh a slot draws
  slotMesh(meshes: (string | null)[], slot: number): string | null;
  // the road reflection view (NFSU, NFSU2); none: the game draws none in the viewer's weather
  reflection?: {
    // the slot an object draws there (`nfsuReflectionSlot`, `nfsu2ReflectionSlot`)
    slot(o: BlackBoxWorldLodObject, camera: Vector3, forward: Vector3, focalPixels: number): number | null;
    // the flag of the objects without a matrix: drawn as stored, not flipped
    noMatrixFlag: number;
    // the scene drawn blurred before the light flares (NFSU2's g_RoadReflectionEnable 3: `NFSU2_REFLECTION_BLUR`)
    blur?: boolean;
  };
  // the cars' environment map (NFSU, NFSU2, NFSMW; `environmentMap`); none: the game renders none the entity does
  environment?: {
    // the slot an object draws in the faces by its size from the cube's centre at the faces' focal length in pixels
    // and the detail settings (`nfsuEnvironmentSlot`, `nfsu2EnvironmentSlot`, `nfsmwEnvironmentSlot`)
    slot(o: BlackBoxWorldLodObject, centre: Vector3, focalPixels: number, detail?: BlackBoxWorldDetail): number | null;
    // how far an object is raised in the faces
    raise(flags: number): number;
    // the faces' focal length in pixels by the main view's viewport width (NFSMW's: half the screen's width)
    focalPixels(viewportWidth: number): number;
    // the cube's face size in pixels, the faces' near and far planes
    faceSize: number;
    near: number;
    far: number;
    // whether the faces draw the world's sky dome, `skyScale` times its size about the cube's centre (NFSMW's, within
    // the faces' far plane)
    sky: boolean;
    skyScale?: number;
    // the cube `carRaise` above the car given (`setEnvironmentCar`), else at the camera
    carRaise?: number;
    // rendered after the road reflection (the game's order), else before it
    afterReflection?: boolean;
    // whether the faces keep the world's fog (NFSMW: no swap to a fog-less effect found for render targets)
    fog?: boolean;
  };
}

export const NFSU_WORLD_RULES: BlackBoxWorldRules = {
  game: 'nfsu',
  lodLevels: [-1, 0, 1, 2, 3, 4, 5],
  shown: nfsuObjectShown,
  slot: (o, camera, forward, focal) =>
    nfsuObjectSlot(o.flags, o.radius, o.center, camera, forward, focal, o.meshes, o.pixels || []),
  // a slot without a mesh draws nothing (0x445ec0)
  slotMesh: nfsu2SlotMesh,
  reflection: {
    slot: (o, camera, forward, focal) =>
      nfsuReflectionSlot(o.flags, o.radius, o.center, camera, forward, focal, o.meshes, o.pixels || []),
    noMatrixFlag: 0x200,
  },
  environment: {
    slot: (o, camera, focal) =>
      nfsuEnvironmentSlot(o.flags, o.radius, o.center, camera, focal, o.meshes, o.pixels || []),
    raise: nfsuEnvironmentRaise,
    // taken as a face's half size / tan(45 degrees) (Speed1.exe's View_GetFocalLengthPixels not traced for the faces)
    focalPixels: () => NFSU_ENVIRONMENT_FACE_SIZE / 2,
    faceSize: NFSU_ENVIRONMENT_FACE_SIZE,
    near: NFSU_ENVIRONMENT_NEAR,
    far: NFSU_ENVIRONMENT_FAR,
    // the world's SKYDOME in place of SKYDOME_ENVMAP, which the export lacks
    sky: true,
  },
};

export const NFSU2_WORLD_RULES: BlackBoxWorldRules = {
  game: 'nfsu2',
  lodLevels: [-1, 0, 1, 2],
  shown: nfsu2ObjectShown,
  slot: (o, camera, forward, focal) => nfsu2ObjectSlot(o.flags, o.radius, o.center, camera, forward, focal, o.slot0),
  slotMesh: nfsu2SlotMesh,
  reflection: {
    slot: (o, camera, forward, focal) =>
      nfsu2ReflectionSlot(o.flags, o.radius, o.center, camera, forward, focal, o.meshes),
    noMatrixFlag: 0x100,
    blur: true,
  },
  environment: {
    slot: (o, centre, focal) => nfsu2EnvironmentSlot(o.flags, o.radius, o.center, centre, focal, o.meshes),
    // speed2.exe's Scenery_CullInstance raises nothing (NFSU's flag 0x100 raise is gone; 0x100 has no matrix)
    raise: () => 0,
    focalPixels: () => NFSU2_ENVIRONMENT_FOCAL,
    faceSize: NFSU2_ENVIRONMENT_FACE_SIZE,
    near: NFSU_ENVIRONMENT_NEAR,
    far: NFSU_ENVIRONMENT_FAR,
    // SKYDOME_ENVMAP (0x60f880, 0x72923c81) is in none of the game's files: the faces show no sky
    sky: false,
    carRaise: NFSU2_ENVIRONMENT_RAISE,
    // 0x5caad0 draws the road reflection (view 4) before the faces (views 0x10..0x15)
    afterReflection: true,
  },
};

export const NFSMW_WORLD_RULES: BlackBoxWorldRules = {
  game: 'nfsmw',
  lodLevels: [-1, 0, 2, 3],
  detail: {
    world: [0, 1, 2, 3],
    shadow: [0, 1, 2],
    worldTooltip:
      "g_WorldLodLevel (speed.exe 0x9017f4): 3 the PC game's highest, drawing the objects of flag 0x80000 (SKYDOME_XENON) and hiding those of 0x40000 unless they have 0x100 (the baked shadows SHD_*), below 3 the other way round (Scenery_DrawView 0x723fa0); 2 and 3 draw slot 0 near the camera, 0 and 1 slot 2 everywhere (Scenery_CullInstance 0x729120)",
    shadowTooltip:
      'g_ShadowDetail: below 2 the baked shadow meshes (flag 0x100) are drawn, from 2 the game draws shadow maps instead (not drawn here)',
  },
  shown: (flags, _direction, detail) => nfsmwObjectShown(flags, detail?.world, detail?.shadow),
  slot: (o, camera, forward, focal, _direction, detail) =>
    nfsmwObjectSlot(o.flags, o.radius, o.center, camera, forward, focal, o.slot0, detail?.world, detail?.shadow),
  slotMesh: nfsmwSlotMesh,
  // no road reflection: speed.exe draws its scenery and cars only while it rains (the view's rain amount above 0.01,
  // ___eDisplayFrame 0x6de300), and the roads add it x the rain amount (worldreflect, SpecularColour.w: 0x6d71f0); the
  // viewer's world is dry (`NFSMW_SUNNY_LIGHTING`): nothing of it would show (nfs-web
  // decomp/nfsmw/port-work/rendering/reflections.md)
  environment: {
    slot: (o, centre, focal, detail) =>
      nfsmwEnvironmentSlot(o.flags, o.radius, o.center, centre, focal, o.meshes, detail?.world, detail?.shadow),
    raise: nfsmwEnvironmentRaise,
    // eView +0xc: half the screen's width / tan(FOV / 2), 0x6be9f0, the faces' FOV 90 degrees
    focalPixels: viewportWidth => viewportWidth / 2,
    faceSize: NFSMW_ENVIRONMENT_FACE_SIZE,
    near: NFSMW_ENVIRONMENT_NEAR,
    far: NFSMW_ENVIRONMENT_FAR,
    sky: true,
    skyScale: NFSMW_ENVIRONMENT_SKY_SCALE,
    carRaise: NFSMW_ENVIRONMENT_RAISE,
    // ___eDisplayFrame 0x6de300 draws the road reflection (view 4) before the faces (views 0x12..0x17)
    afterReflection: true,
    // the faces are drawn with the world effects as the main view (no effect swap found for render targets), their fog
    // from the face's camera
    fog: true,
  },
};

// What SLUS_203.62 draws of an NFS HP2 PS2 track's sceneries (ScenerySectionHeader::DrawAScenery 0x14fe18): the
// objects of the race direction, each at the first of its 3 slots whose least size its size on the screen reaches,
// its facades turned towards the camera
export const NFS6_PS2_WORLD_RULES: BlackBoxWorldRules = {
  game: 'nfs6_ps2',
  lodLevels: [-1, 0, 1, 2],
  viewModes: {
    choices: [0, 3],
    labels: ['0..2', '3, 4'],
    tooltip:
      "The game's view mode (eGetCurrentViewMode, SetupSceneryCullInfo SLUS_203.62 0x10f858): in the view modes 3 and 4 the objects of flag 0x1 are hidden",
  },
  shown: (flags, direction, detail) => nfs6Ps2ObjectShown(flags, direction, detail?.view),
  slot: (o, camera, forward, focal, direction, detail) =>
    nfs6Ps2ObjectShown(o.flags, direction, detail?.view)
      ? minPixelSizeSlot(o.radius, o.center, camera, forward, focal, o.meshes, o.pixels || [])
      : null,
  slotMesh: nfsu2SlotMesh,
};

/** Whether a point (x, y) is inside a polygon (even-odd rule) */
export function insidePolygon(x: number, y: number, polygon: [number, number][]): boolean {
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const [xi, yi] = polygon[i];
    const [xj, yj] = polygon[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) {
      inside = !inside;
    }
  }
  return inside;
}

/** The distance from a point (x, y) to a polygon's edges */
function polygonDistance(x: number, y: number, polygon: [number, number][]): number {
  let best = Infinity;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const [ax, ay] = polygon[j];
    const [bx, by] = polygon[i];
    const lx = bx - ax;
    const ly = by - ay;
    const t = Math.max(0, Math.min(1, ((x - ax) * lx + (y - ay) * ly) / (lx * lx + ly * ly || 1)));
    best = Math.min(best, Math.hypot(ax + lx * t - x, ay + ly * t - y));
  }
  return best;
}

/**
 * The world's chunks as a gg-web-engine map graph loading what the game loads: the camera's drivable section is the
 * one whose boundary holds its position, else the one of the nearest boundary (VisibleSections_FindDrivableSection,
 * speed.exe 0x72ca00; speed2.exe 0x5e00d0 takes it within 0.1 m only, else draws the loaded sections of number % 100
 * below 10; Speed1.exe 0x446fd0 likewise); it loads that section's visible list and the Z sections (speed.exe 0x731870,
 * the track streamer 0x72dd70; speed2.exe Scenery_GetDrawnSections 0x5e96b0; Speed1.exe 0x446400: the loaded Z
 * sections). Every node is one of these; a node's `walkRead(1)` is its visible list (the adjacency, undirected, only
 * links the nodes)
 */
export class BlackBoxSectionGraph extends MapGraph {
  visible: BlackBoxSectionGraph[] = [];
  boundary: [number, number][] | null = null;
  drivable = false;
  private lastNearest: BlackBoxSectionGraph | null = null;

  override getNearestDummy(thisNodes: MapGraph[], cursor: Point3): MapGraph {
    const last = this.lastNearest;
    if (last?.boundary && insidePolygon(cursor.x, cursor.y, last.boundary)) {
      return last;
    }
    const drivable = (thisNodes as BlackBoxSectionGraph[]).filter(n => n.drivable && n.boundary);
    let nearest = drivable.find(n => insidePolygon(cursor.x, cursor.y, n.boundary!)) || null;
    if (!nearest && drivable.length) {
      nearest = drivable.reduce((a, b) =>
        polygonDistance(cursor.x, cursor.y, a.boundary!) <= polygonDistance(cursor.x, cursor.y, b.boundary!) ? a : b,
      );
    }
    if (!nearest) {
      return super.getNearestDummy(thisNodes, cursor) as MapGraph;
    }
    this.lastNearest = nearest;
    return nearest;
  }

  override walkRead(depth: number): Set<any> {
    if (depth < 0 || !this.drivable) {
      return super.walkRead(depth);
    }
    return new Set<any>([this, ...(depth > 0 ? this.visible : [])]);
  }

  override walkReadPreserveDepth(depth: number): Set<any>[] {
    if (depth < 0 || !this.drivable) {
      return super.walkReadPreserveDepth(depth);
    }
    return depth > 0 ? [new Set<any>([this]), new Set<any>(this.visible.filter(n => n !== this))] : [new Set([this])];
  }
}

// How near (m, between the boxes of their boundaries) the drivable sections a drivable section loads besides its
// visible list are: the game's lists leave out what a car on its roads does not see (behind the buildings), which a
// camera over the streets does (about 4 sections more than the lists' 22)
export const BLACKBOX_NEAR_SECTIONS = 100;

/** The box of a boundary (min x, min y, max x, max y) */
function boundaryBox(points: [number, number][]): [number, number, number, number] {
  const xs = points.map(p => p[0]);
  const ys = points.map(p => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

/**
 * The map graph of a world's chunk nodes (viewer coordinates: the world's, z up) and its layout: each drivable
 * chunk sees its visible list, the drivable chunks within `near` metres of its boundary (`BLACKBOX_NEAR_SECTIONS`)
 * and the `always` chunks; the root is the first drivable chunk
 */
export function blackBoxSectionGraph(
  nodes: MapGraphNodeType[],
  layout: BlackBoxWorldLayout,
  near: number = BLACKBOX_NEAR_SECTIONS,
): MapGraph {
  const graphs = nodes.map(n => new BlackBoxSectionGraph(n));
  const boxes = layout.chunks.map(c => (c.drivable && c.boundary?.length ? boundaryBox(c.boundary) : null));
  const gap = (a: number[], b: number[]) =>
    Math.hypot(
      Math.max(0, Math.max(a[0], b[0]) - Math.min(a[2], b[2])),
      Math.max(0, Math.max(a[1], b[1]) - Math.min(a[3], b[3])),
    );
  layout.chunks.forEach((chunk, i) => {
    const graph = graphs[i];
    if (!graph) {
      return;
    }
    graph.drivable = chunk.drivable && !!chunk.boundary;
    graph.boundary = chunk.boundary;
    if (graph.drivable) {
      const box = boxes[i];
      const nearby = box ? boxes.flatMap((other, j) => (other && gap(box, other) <= near ? [j] : [])) : [];
      graph.visible = [...new Set([...chunk.visible, ...nearby, ...layout.always])]
        .filter(j => j !== i && graphs[j])
        .map(j => graphs[j]);
    }
  });
  // every node reachable from the root (for `nodes()`): each one linked to the drivable chunks seeing it, the rest to
  // the root
  const root = graphs.find(g => g.drivable) || graphs[0] || new BlackBoxSectionGraph(nodes[0]);
  for (const graph of graphs) {
    graph.visible.forEach(v => graph.addAdjacent(v));
    if (graph !== root) {
      graph.addAdjacent(root);
    }
  }
  return root;
}

/**
 * A camera place of NFS HP2 PS2's visible zones: the chunks drawn there (GrandSceneryCullInfo::WhatSectionsShouldWeDraw
 * SLUS_203.62 0x150950: in a zone its list and the sections 90..99, in none the sections below 100). Not a chunk: its
 * `walkRead` gives the chunks only
 */
class VisibleZoneGraph extends MapGraph {
  constructor(
    data: MapGraphNodeType,
    readonly boundary: [number, number][] | null,
    readonly chunks: MapGraph[],
  ) {
    super(data);
  }

  override walkRead(depth: number): Set<any> {
    return new Set<any>(this.chunks);
  }

  override walkReadPreserveDepth(depth: number): Set<any>[] {
    return [new Set<any>(this.chunks)];
  }
}

/**
 * The map graph of an NFS HP2 PS2 track's chunk nodes loading what the game draws by its visible zones (`layout.zones`,
 * chunk 0x34106; FindVisibleZone 0x14f2b0: the first zone whose polygon holds the camera's x, y, the zone of the last
 * time tried first): the zone's chunks and `always`, with the camera in no zone the `outside` chunks; `all`: every
 * chunk wherever the camera is. The root is a chunk node, every chunk node linked to it (`nodes()`)
 */
export function blackBoxZoneGraph(nodes: MapGraphNodeType[], layout: BlackBoxWorldLayout, all = false): MapGraph {
  const graphs = nodes.map(n => new MapGraph(n));
  const root = graphs[0] || new MapGraph(nodes[0] || { path: '', position: { x: 0, y: 0, z: 0 }, loadOptions: {} });
  graphs.slice(1).forEach(g => root.addAdjacent(g));
  const chunksOf = (indices: number[]) => [...new Set(indices)].filter(k => graphs[k]).map(k => graphs[k]);
  const place = (name: string, boundary: [number, number][] | null, indices: number[]) =>
    new VisibleZoneGraph({ path: name, position: { x: 0, y: 0, z: 0 }, loadOptions: {} }, boundary, chunksOf(indices));
  const everywhere = place(
    'all',
    null,
    graphs.map((_, k) => k),
  );
  const outside = place('outside', null, layout.outside || []);
  const zones = (layout.zones || []).map(z => place(`zone_${z.number}`, z.boundary, [...z.visible, ...layout.always]));
  let last: VisibleZoneGraph | null = null;
  root.getNearestDummy = (thisNodes: MapGraph[], cursor: Point3): MapGraph => {
    if (all) {
      return everywhere;
    }
    if (last && insidePolygon(cursor.x, cursor.y, last.boundary!)) {
      return last;
    }
    last = zones.find(z => insidePolygon(cursor.x, cursor.y, z.boundary!)) || null;
    return last || outside;
  };
  return root;
}

// The game's sky dome of the world export's layout ("world_layout.json" `sky`): its mesh, its instance's matrix rows
// and position (NFSU: drawn there) or none (NFSU2: centred on the camera at scale 1, speed2.exe 0x60f880), the dome's
// textures the sky code draws as those of a time of day (`replaced` -> `times[time]`, in the same order; NFSU2's
// sunrise, night, sunset of LOC4DYNTEX.BIN) and the time the game draws first
export interface BlackBoxWorldSky {
  mesh: string;
  matrix: number[] | null;
  position: [number, number, number] | null;
  replaced: string[];
  times: { [time: string]: string[] };
  default: string | null;
}

// A data map of the location bundle ("world_layout.json" `fog`, the backend's `data_map`): the area of its quad tree,
// its nodes (a leaf's first value 0, its second the record), the fields of each record
export interface BlackBoxDataMap {
  bounds: [number, number, number, number];
  nodes: number[][];
  records: number[][];
}

/** The record of a data map at a place of the ground plane (speed2.exe 0x5f0930 / 0x5f0a30: the quad tree halving the
 * area towards the leaf holding it; the first record without a tree) */
export function blackBoxDataMapRecord(map: BlackBoxDataMap, x: number, y: number): number[] {
  let [minX, minY, maxX, maxY] = map.bounds;
  let node = 0;
  for (let depth = 0; map.nodes[node] && map.nodes[node][0] !== 0 && depth < 64; depth++) {
    const midX = (minX + maxX) / 2;
    const midY = (minY + maxY) / 2;
    const children = map.nodes[node];
    if (x < midX) {
      maxX = midX;
      node = y < midY ? ((maxY = midY), children[0]) : ((minY = midY), children[1]);
    } else {
      minX = midX;
      node = y < midY ? ((maxY = midY), children[2]) : ((minY = midY), children[3]);
    }
  }
  const leaf = map.nodes.length ? (map.nodes[node]?.[1] ?? 0) : 0;
  return map.records[leaf] ?? map.records[0] ?? [];
}

// NFSU2's fog (speed2.exe 0x614300 and its caller 0x5cb020): the fields of "Normal Fog" / "Night Normal Fog" at the
// camera blended by the sky's night share: 0 the density, 1 the start, 2..4 the colour; FogValue = (250, 1 / (250 -
// start), min(1 - density, 0.6))
const NFSU2_FOG_END = 250;
const NFSU2_FOG_LEAST_FACTOR = 0.6;

/** NFSU2's FogValue and FogColor (0..1) from the fog's records by day and by night, `night` the night share 0..1 */
export function nfsu2Fog(day: number[], night: number[], nightShare: number): { value: Vector4; color: Vector3 } {
  const v = (k: number) => (day[k] ?? 0) * (1 - nightShare) + (night[k] ?? 0) * nightShare;
  const range = NFSU2_FOG_END - v(1);
  return {
    value: new Vector4(NFSU2_FOG_END, range > 0 ? 1 / range : 1e6, Math.min(1 - v(0), NFSU2_FOG_LEAST_FACTOR), 1),
    color: new Vector3(v(2) / 255, v(3) / 255, v(4) / 255),
  };
}

// the scene option of NFSU2's fog: on (the game's), off
const FOG_OPTION = 'fog';
const REFLECTION_OPTION = 'reflection';
const FLARES_OPTION = 'flares';
const WIND_OPTION = 'wind';
const PS2_SPECULAR_OPTION = 'ps2Specular';
const PS2_ENVIRONMENT_OPTION = 'ps2Environment';
const ENVIRONMENT_OPTION = 'environment';
// NFS HP2 PS2's environment map: the size of a face of the cube rendered at the camera (the game's sphere map is 256 x
// 256, View_UploadVuState SLUS_203.62 0x10ac50), one face drawn a frame (EnvMap_SetupViews 0x1175c8: one of the 6 views a
// frame but in the view modes 1 and 2, the schedule 0x2d6fd0)
const PS2_ENVIRONMENT_FACE_SIZE = 128;
// the eye of the world's light context (SetupWorldLightContext 0x107900): the camera's position - 10 x its forward
// (the third column of the camera matrix) + 4 up
const PS2_WORLD_EYE_BACK = 10;
const PS2_WORLD_EYE_UP = 4;
// the road reflection's target (Speed1.exe 0x40a890, speed2.exe 0x5ba060: 320 x 240, sampled bilinearly)
const REFLECTION_WIDTH = 320;
const REFLECTION_HEIGHT = 240;
/**
 * NFSU2's blur of the road reflection at its highest setting (g_RoadReflectionEnable 3, in races and free roam:
 * 0x5c7e40 after the scenery and cars, before the light flares): fx\filter.efx's 4-tap pass (0x5c5f70: each pixel's
 * texel centre + the taps' offsets in texels, the weights summed; bilinear sampling, clamped) from the reflection into
 * a second 320 x 240 target (0x5ba060, DAT_0087089c) along u (taps 0x7ff1cc), then back along v (taps 0x7ff19c): the
 * texels 1 and 3 away on each side, 1/3 and 1/6 each, the pixel's own not
 */
export const NFSU2_REFLECTION_BLUR: { weight: number; offset: number }[] = [
  { weight: Math.fround(1 / 3), offset: 1 },
  { weight: Math.fround(1 / 6), offset: 3 },
  { weight: Math.fround(1 / 3), offset: -1 },
  { weight: Math.fround(1 / 6), offset: -3 },
];

// a pass of the blur (`NFSU2_REFLECTION_BLUR`): a quad over the target, the source's texels at each pixel's texel
// centre + the taps' offsets (`offsets`, set per pass), the weighted sum of their display values
function reflectionBlurPass(): { scene: Scene; camera: OrthographicCamera; material: ShaderMaterial } {
  const material = new ShaderMaterial({
    uniforms: {
      source: { value: null },
      offsets: { value: NFSU2_REFLECTION_BLUR.map(() => new Vector2()) },
      weights: { value: NFSU2_REFLECTION_BLUR.map(tap => tap.weight) },
    },
    vertexShader: `varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = vec4( position.xy, 0.0, 1.0 );
      }`,
    fragmentShader: `uniform sampler2D source;
      uniform vec2 offsets[ ${NFSU2_REFLECTION_BLUR.length} ];
      uniform float weights[ ${NFSU2_REFLECTION_BLUR.length} ];
      varying vec2 vUv;
      void main() {
        vec3 sum = vec3( 0.0 );
        for ( int k = 0; k < ${NFSU2_REFLECTION_BLUR.length}; k++ ) {
          sum += weights[ k ] * sRGBTransferOETF( texture2D( source, vUv + offsets[ k ] ) ).rgb;
        }
        gl_FragColor = vec4( sRGBTransferEOTF( vec4( clamp( sum, 0.0, 1.0 ), 1.0 ) ).rgb, 1.0 );
      }`,
    depthTest: false,
    depthWrite: false,
    toneMapped: false,
  });
  const quad = new Mesh(new PlaneGeometry(2, 2), material);
  quad.frustumCulled = false;
  const scene = new Scene();
  scene.add(quad);
  return { scene, camera: new OrthographicCamera(-1, 1, 1, -1, 0, 1), material };
}

// NFSU2's scenery groups the viewer offers: the free roam's (`FREE_ROAM*`: shop beams, spotlights, street posts whose
// flag 0x10 the game clears in free roam, Race_EnableBarriers 0x578060), or none (as stored: hidden)
const GROUPS_OPTION = 'groups';
// NFSMW's world detail and shadow detail (g_WorldLodLevel, g_ShadowDetail)
const WORLD_DETAIL_OPTION = 'world_detail';
const SHADOW_DETAIL_OPTION = 'shadow_detail';
// NFS HP2 PS2's view mode
const VIEW_MODE_OPTION = 'view_mode';
const GROUPS_NONE = 'none';
// instance flag 0x10: hidden until a scenery group showing it is enabled
const GROUP_HIDDEN = 0x10;

// the scene option of the sky: a time of day of the game's sky code, the dome as stored, or the viewer's sky alone
const SKY_OPTION = 'sky';
const SKY_GAME = 'game';
const SKY_VIEWER = 'viewer';

// how often a mesh is asked for before it is left out
const MESH_ATTEMPTS = 2;

// a chunk's objects as the entity draws them
interface WorldObject extends BlackBoxWorldLodObject {
  id: string;
  // the instance's flags as stored (`flags` without 0x10 while a scenery group shown lists it)
  storedFlags: number;
  // placed in the world (viewer coordinates)
  matrix: Matrix4;
  mirrored: boolean;
  box: Box3;
  // its position (NFS HP2 PS2's facades: turned about it), the slots drawn as facades and the matrix it is drawn with
  // this frame (a facade's towards the camera, else `matrix`)
  position: Vector3;
  facades?: number[];
  drawMatrix: Matrix4;
  // the matrix it is drawn with in the road reflection (`reflectionMatrix`), made when first drawn there
  reflectionMatrix?: Matrix4;
  // it as drawn in the road reflection (its `drawMatrix` the reflection's of this frame), made when first drawn there
  reflected?: WorldObject;
  // it as drawn in the environment map (its `drawMatrix` raised by the rules' `environment`), made when first drawn there
  environmental?: WorldObject;
}

interface LoadedSection {
  node: MapGraphNodeType;
  section: BlackBoxWorldSection;
  objects: WorldObject[];
  flares: WorldFlare[];
}

// NFSU2's light flare of a loaded section (world coordinates)
interface WorldFlare {
  position: Vector3;
  direction: Vector3;
  type: number;
  flags: number;
  // NFSMW's flare of a mesh's marker: its marker type's layers (else the layout's of `type`)
  layers?: NfsuCarFlareLayer[];
}

// the flares of a flare layer drawn this frame: a sprite each, in one batch
interface FlareBatch {
  layer: NfsuCarFlareLayer;
  entity: SpriteBatch3dEntity<ThreeVisualTypeDocRepo>;
}

// speed2.exe LightFlare_Draw 0x490920: the flares fade from 1 to 0 between these squared distances to the camera (m2)
const FLARE_FADE_START = 32000;
const FLARE_FADE_END = 40000;
// the game's screen width, for the flares' sizes in pixels
const FLARE_SCREEN_WIDTH = 640;
// most flares of a layer drawn at once
const FLARE_BATCH_CAPACITY = 1024;

// A part of a loaded mesh drawn instanced: its material, the one of mirrored objects (back faces when it culls), and
// the instanced meshes filled each frame with the objects drawing it
interface MeshPart {
  geometry: Mesh['geometry'];
  material: Material;
  mirroredMaterial: Material;
  source: Mesh;
  batches: [InstancedMesh | null, InstancedMesh | null];
  ids: [string[], string[]];
  // the instanced meshes of the road reflection's objects (`BlackBoxWorldMapEntity.reflectionScene`)
  reflectionBatches: [InstancedMesh | null, InstancedMesh | null];
  // the instanced meshes of the environment map's objects (`BlackBoxWorldMapEntity.environmentScene`)
  environmentBatches: [InstancedMesh | null, InstancedMesh | null];
}

interface WorldMeshEntry {
  state: 'loading' | 'ready' | 'failed';
  parts: MeshPart[];
  controller: NfsuMeshController | null;
  // NFSMW: the mesh's markers (type, x, y, z in the vertices' frame)
  markers?: number[][];
}

// a chunk whose section is being added: kept in `BuiltChunk.extra`
interface SectionChunk {
  section: BlackBoxWorldSection;
}

/**
 * NFS Underground's (a race's), NFS Underground 2's or NFS Most Wanted's world (TailsLab's BlackBoxWorldSerializer
 * export) streamed as the game streams it: the chunks are the sections holding sceneries, loaded by `blackBoxSectionGraph` (the camera's drivable
 * section's visible list); each loaded section's objects are drawn instanced (one InstancedMesh per mesh part, filled
 * every frame with the objects drawing it: their slot by the game's `rules`, or the slot of `lod$` when it is one;
 * -1: as the game), the meshes loaded when an object first draws them and released when no loaded section's object
 * has them any more, shaded with the game's effects
 * (`NfsuMeshController`: NFSU's and NFSU2's baked vertex colours, NFSMW's lighting from the sun, normal and specular maps, alpha
 * test and blending, scrolling and animated textures). The camera is given each frame (`updateView`), the instances
 * filled for it just before the world renders the frame
 */
export class BlackBoxWorldMapEntity extends TrackMapEntity {
  readonly source: BlackBoxWorldSource;
  private readonly group = new Group();
  // the game's sky dome (`BlackBoxWorldSky`): drawn first, behind everything, never picked; its parts' materials and
  // the textures the mesh names
  private readonly skyGroup = new Group();
  private sky: BlackBoxWorldSky | null = null;
  private skyTime: string | null = null;
  private skyParts: { material: MeshBasicMaterial; texture: string | null | undefined }[] = [];
  private skyController: NfsuMeshController | null = null;
  // NFSU2's fog: the data maps by day and by night (the layout's `fog`), shown or not, the uniforms of the world's
  // materials
  private fogMaps: { day: BlackBoxDataMap; night: BlackBoxDataMap } | null = null;
  private fogShown = true;
  private readonly fog: NfsuFog = { value: new Vector4(0, 0, 1, 0), color: new Vector3() };
  // NFSU2's light flares: the layers of each type (the layout's `flare_layers`), a batch per type and layer
  private flareLayers: { [type: string]: NfsuCarFlareLayer[] } = {};
  private readonly flareBatches = new Map<string, FlareBatch>();
  // NFSU2's scenery groups of the layout (name -> instance ids), the one shown and the ids it lists
  private groups: { [name: string]: string[] } = {};
  // the names of the groups offered (those starting with one of them: the layout's `group_choices`)
  private groupChoices: string[] = [];
  private shownGroup: string = GROUPS_NONE;
  // the world and shadow detail drawn (the rules' `detail`: NFSMW)
  private detail: BlackBoxWorldDetail = { world: NFSMW_WORLD_DETAIL, shadow: NFSMW_SHADOW_DETAIL };
  // NFSMW's light flares of the drawn meshes' markers: the layers of each marker type, those of this frame (the first
  // `markerFlareCount`, the records kept for the next frames)
  private markerFlareLayers: { [type: string]: NfsuCarFlareLayer[] } = {};
  private readonly markerFlares: WorldFlare[] = [];
  private markerFlareCount = 0;
  // the layers of a flare as drawn facing the camera or not (`nfsuFlareLayer`'s `facing`: the flare's flag 4)
  private readonly flareLayerFacing = new WeakMap<NfsuCarFlareLayer, [NfsuCarFlareLayer, NfsuCarFlareLayer]>();
  // the camera of the objects drawn last: the depth the parts drawn late are sorted by
  private readonly viewPosition = new Vector3();
  private readonly viewForward = new Vector3();
  private readonly sortCentre = new Vector3();
  // scratch values of the draws, set before each use
  private readonly frustum = new Frustum();
  private readonly viewProjection = new Matrix4();
  private readonly scratch = {
    position: new Vector3(),
    forward: new Vector3(),
    toCamera: new Vector3(),
    view: new Vector3(),
    skyPosition: new Vector3(),
    counts: new Map<string, number>(),
  };
  private groupIds = new Set<string>();
  private readonly sections = new Map<MapGraphNodeType, LoadedSection>();
  private readonly meshes = new Map<string, WorldMeshEntry>();
  // a section unloaded: the meshes no loaded section's object has are released at the next drawing (a section loaded
  // again at once, an edit's reload, keeps its meshes)
  private releaseMeshes = false;
  private readonly requested = new Set<string>();
  // the meshes that could not be loaded and how often: asked for again once more (an export error of their batch)
  private readonly failures = new Map<string, number>();
  private requestTimer: any = null;
  // the meshes edited in their file's tab while being loaded: asked for again once loaded (`reloadMeshes`), and how
  // often meshes were loaded again (a query of their files' URLs)
  private readonly staleMeshes = new Set<string>();
  private meshReloads = 0;
  // the textures by name: a part's colours ("map:<name>", sRGB) and its normal and specular maps (raw data)
  private readonly textures = new Map<string, Texture>();
  // the frames of the animated textures as loaded, once for every mesh (`frameTexture`)
  private readonly frameTextures = new Map<string, Promise<Texture>>();
  private readonly loader = new AssetTextureLoader();
  // objects placed elsewhere while a drag previews their move, until their section is loaded again
  private readonly overrides = new Map<string, Matrix4>();
  private camera: Camera | null = null;
  private viewportHeight = 1;
  private sunDirection: [number, number, number] | undefined;
  private dirty = true;
  // the camera's place and projection the objects were drawn for: drawn again when either changes (a move, a resize)
  private readonly lastView = new Matrix4();
  private readonly lastProjection = new Matrix4();
  // NFSU's and NFSU2's road reflection (the rules' `reflection`): its objects' instanced meshes in a scene of their
  // own, drawn with the camera into a 320 x 240 target before the world (`renderReflection`, from a mesh drawn
  // first), which the worldreflect materials sample (`NfsuReflection`); shown or not, the objects drawn this frame
  private readonly reflectionScene = new Scene();
  private readonly reflectionGroup = new Group();
  private readonly reflectionTrigger = new Group();
  private reflectionShown = true;
  private reflectionTarget: WebGLRenderTarget | null = null;
  private readonly reflection: NfsuReflection = {
    texture: { value: null },
    viewport: { value: new Vector4(0, 0, 1, 1) },
  };
  private reflectionCount = 0;
  // objects of the app drawn in the road reflection besides the scenery (NFSU: the cars' reflections,
  // `addReflectedObject`), in the reflection scene, and their light flares, drawn after the blur (`addReflectedGlow`)
  private readonly reflectedObjects = new Set<Object3D>();
  private readonly reflectionGlowScene = new Scene();
  // NFSU2's blur of the road reflection (the rules' `reflection.blur`): the second target, its quad and pass
  private reflectionBlurTarget: WebGLRenderTarget | null = null;
  private reflectionBlur: { scene: Scene; camera: OrthographicCamera; material: ShaderMaterial } | null = null;
  // the cars' environment map (the rules' `environment`): its objects' instanced meshes in a scene of their own,
  // rendered into a cube before the world (`renderEnvironment`, from a mesh drawn first) once something asked for it
  // (`environmentMap`: the cars' EnvMapTex), every face every frame; at the camera (NFSU) or above the car given (NFSU2,
  // NFSMW: `setEnvironmentCar`); `lastEnvironmentCentre` the centre its objects were last chosen around
  private readonly environmentScene = new Scene();
  private readonly environmentGroup = new Group();
  private readonly environmentBackground = new Scene();
  private environmentShown = true;
  private environmentWanted = false;
  private environmentCount = 0;
  private environmentCamera: CubeCamera | null = null;
  private readonly environment: NfsuEnvironmentMap = { texture: { value: null } };
  private environmentCar: Object3D | null = null;
  private readonly environmentCentre = new Vector3();
  private readonly lastEnvironmentCentre = new Vector3(NaN, NaN, NaN);
  // the light flares (NFSU2's, NFSMW's of the markers) and NFSMW's wind sway drawn or not (shared by the world's
  // controllers)
  private flaresShown = true;
  private readonly windSway = { value: 1 };
  // NFS HP2 PS2: the VU1 passes' shared values (the roads' specular pass, the objects' environment map), the cube of the
  // surroundings rendered at the camera a face a frame (from a mesh drawn first, `renderPs2Environment`) while a mesh
  // drawn this frame draws the environment map pass (`ps2EnvironmentMeshes`, `ps2EnvironmentDrawn`)
  private readonly ps2Passes: Nfs6Ps2Passes = {
    eye: { value: new Vector3() },
    environment: { value: null },
    specular: { value: 1 },
    environmentShown: { value: 1 },
  };
  private ps2CubeCamera: CubeCamera | null = null;
  private ps2CubeFace = 0;
  private readonly ps2EnvironmentMeshes = new Set<string>();
  // an object drawn in the last drawing of the objects has a mesh of the environment map pass
  private ps2EnvironmentDrawn = false;
  private readonly ps2Background = new Scene();

  constructor(
    mapGraph: MapGraph,
    options: TrackMapEntityOptions,
    readonly rules: BlackBoxWorldRules,
    sunDirection?: [number, number, number],
  ) {
    super(mapGraph, { ...options, loadDepth: 1, inertia: 0 });
    if (options.assetQuery) {
      this.loader.query = options.assetQuery;
    }
    this.source = new BlackBoxWorldSource(options.exportPath || '', options);
    this.sunDirection = sunDirection;
    // -1: as the game (the level drawn when the host passes none)
    if (!options.lod$) {
      this.lod$.next(-1);
    }
    this.lodLevels$.next(rules.lodLevels);
  }

  override onSpawned(world: ThreeGgWorld) {
    super.onSpawned(world);
    this.addChildren(new Entity3d({ object3D: new ThreeDisplayObjectComponent(this.group) }));
    this.addChildren(new Entity3d({ object3D: new ThreeDisplayObjectComponent(this.skyGroup) }));
    if (this.rules.reflection) {
      this.reflectionScene.add(this.reflectionGroup);
      // drawn first: the road reflection is drawn into its target before anything samples it
      const trigger = new Mesh(
        new BufferGeometry().setAttribute('position', new Float32BufferAttribute(new Array(9).fill(0), 3)),
        new MeshBasicMaterial({ colorWrite: false, depthWrite: false, depthTest: false }),
      );
      trigger.frustumCulled = false;
      trigger.renderOrder = -1e9;
      trigger.onBeforeRender = (renderer, _scene, camera) => this.renderReflection(renderer, camera);
      this.reflectionTrigger.add(trigger);
      this.addChildren(new Entity3d({ object3D: new ThreeDisplayObjectComponent(this.reflectionTrigger) }));
    }
    if (this.rules.environment) {
      this.environmentScene.add(this.environmentGroup);
      // drawn first: the environment map is rendered before a car samples it
      const trigger = new Mesh(
        new BufferGeometry().setAttribute('position', new Float32BufferAttribute(new Array(9).fill(0), 3)),
        new MeshBasicMaterial({ colorWrite: false, depthWrite: false, depthTest: false }),
      );
      trigger.frustumCulled = false;
      // before the road reflection, whose cars sample it (NFSU), or after it where the game draws the faces after it
      // (`afterReflection`, NFSU2 0x5caad0, NFSMW 0x6de300: the reflection's car samples the cube of the frame before)
      trigger.renderOrder = this.rules.environment.afterReflection ? -1e9 + 1 : -1e9 - 1;
      trigger.onBeforeRender = (renderer, scene, camera) => this.renderEnvironment(renderer, scene, camera);
      this.reflectionTrigger.add(trigger);
      if (!this.rules.reflection) {
        this.addChildren(new Entity3d({ object3D: new ThreeDisplayObjectComponent(this.reflectionTrigger) }));
      }
    }
    if (this.rules.game === 'nfs6_ps2') {
      // drawn first: the world eye and the environment map's face of this frame before anything reads them
      const trigger = new Mesh(
        new BufferGeometry().setAttribute('position', new Float32BufferAttribute(new Array(9).fill(0), 3)),
        new MeshBasicMaterial({ colorWrite: false, depthWrite: false, depthTest: false }),
      );
      trigger.frustumCulled = false;
      trigger.renderOrder = -1e9;
      trigger.onBeforeRender = (renderer, scene, camera) => this.renderPs2Environment(renderer, scene, camera);
      const group = new Group();
      group.add(trigger);
      this.addChildren(new Entity3d({ object3D: new ThreeDisplayObjectComponent(group) }));
    }
    // after the camera moved (input, controllers), before the frame is rendered: the objects culled and their levels of
    // detail picked for the camera drawing them
    createInlineTickController(world, TickOrder.RENDERING - 1)
      .pipe(takeUntil(this._onRemoved$))
      .subscribe(() => this.drawObjects());
    this.loadSky().catch(err => console.warn('Could not load the sky', err));
    this.lod$.pipe(takeUntil(this._onRemoved$)).subscribe(() => (this.dirty = true));
    this.raceDirection$.pipe(takeUntil(this._onRemoved$)).subscribe(() => (this.dirty = true));
  }

  // the race objects are objects of the sections (NFS HP2 PS2's barriers and start lines, drawn by the race direction:
  // `rules.shown`), no scenes of their own
  override reloadRaceObjects() {
    this.dirty = true;
  }

  // NFSMW's sun of the world effects and the sky dome (towards it, world z up; NFSU2's and NFSU's are lit by their
  // vertex colours)
  protected override applySceneLighting(sun: SceneSun | null) {
    if (!sun) {
      return;
    }
    const direction = sun.direction;
    this.sunDirection = direction;
    for (const entry of this.meshes.values()) {
      if (entry.controller) {
        entry.controller.sunDirection = direction;
      }
    }
    if (this.skyController) {
      this.skyController.sunDirection = direction;
    }
  }

  override updateView(camera: Camera, viewportHeight: number) {
    if (viewportHeight !== this.viewportHeight) {
      // the levels of detail by pixels
      this.dirty = true;
    }
    this.camera = camera;
    this.viewportHeight = viewportHeight;
  }

  override terrainObjects(): Object3D[] {
    return [this.group];
  }

  // the sky: a time of day of the game's sky code (NFSU2), the game's dome as stored (NFSU), or the viewer's sky alone
  override sceneOptions(): TrackSceneOption[] {
    const options: TrackSceneOption[] = [];
    const offered = Object.keys(this.groups).filter(name => this.groupChoices.some(choice => name.startsWith(choice)));
    if (offered.length) {
      options.push({
        key: GROUPS_OPTION,
        title: 'Scenery group',
        tooltip:
          this.rules.game === 'nfsmw'
            ? "The objects a scenery group of the game shows (flag 0x10 cleared): SMOKEABLE, the smackables (the game's smackable objects stand at their places until hit, in free roam too), SCENERY_GROUP_DOOR, or none (hidden as stored)"
            : "The objects a scenery group of the game shows (flag 0x10 cleared): free roam's FREE_ROAM (shop beams, spotlights; FREE_ROAM_STAGE0 / _STAGE0A at the career's start), or none (hidden as stored)",
        choices: [...offered.map(name => ({ value: name, label: name })), { value: GROUPS_NONE, label: 'None' }],
        value: this.shownGroup,
      });
    }
    if (this.fogMaps || this.rules.game === 'nfsmw') {
      options.push({
        key: FOG_OPTION,
        title: 'Fog',
        tooltip:
          this.rules.game === 'nfsmw'
            ? "The fog of the game's world effects (speed.exe 0x6d6cf0, the sunny time of day): the ambient light dimmed over the distance x 4 (at most 2500), the light the sky scatters into the view added"
            : 'The fog of the game (speed2.exe 0x614300): the location\'s "Normal Fog" and "Night Normal Fog" data maps at the camera, blended by the sky\'s night share; from 250 m on the fog factor is at its least, min(1 - density, 0.6)',
        choices: [
          { value: 'on', label: 'On' },
          { value: 'off', label: 'Off' },
        ],
        value: this.fogShown ? 'on' : 'off',
      });
    }
    if (this.rules.reflection) {
      options.push({
        key: REFLECTION_OPTION,
        title: 'Road reflection',
        tooltip:
          this.rules.game === 'nfsu2'
            ? "The game's road reflection at its highest setting (speed2.exe 0x5caad0, view 4): the objects of flag 0x40 (not 0x400: the terrain is culled but not drawn) with their slot 2 from 32 pixels, flipped about their origins, with the camera into a 320 x 240 target cleared black, without fog, the player's car mirrored about the ground, then blurred (1/3 and 1/6 of the texels 1 and 3 away, across, then down) and the car's light flares added; worldreflect adds it x vertex alpha x texel alpha at each pixel's place on the screen"
            : "The game's road reflection at its highest setting (Speed1.exe 0x409580): the objects of flag 0x40 drawn flipped about their origins (their slot 4) with the camera into a 320 x 240 target, which worldreflect adds x vertex alpha x texel alpha at each pixel's place on the screen",
        choices: [
          { value: 'on', label: 'On' },
          { value: 'off', label: 'Off' },
        ],
        value: this.reflectionShown ? 'on' : 'off',
      });
    }
    if (this.rules.environment) {
      options.push(
        onOffSceneOption(
          ENVIRONMENT_OPTION,
          'Environment map',
          this.rules.game === 'nfsmw'
            ? "The cars' environment map as the game renders it at its highest setting (speed.exe 0x6de300, views 0x12..0x17): a 256 x 256 cube 0.95 m above the car, every face every frame, near 0.5 m, far 100 m, cleared black, the sky dome at 0.0065 of its size without depth, the objects of flag 0x40 (not 0x10 or 0x2) from 32 pixels (half the screen's width the faces' focal length) with their slot 2 for flag 0x80, slot 0 for 0x1000100, else slot 3, the baked shadows raised 2 m, with fog; no cars; rendered while a car asks for it"
            : this.rules.game === 'nfsu2'
              ? "The cars' environment map as the game renders it at its highest setting (speed2.exe 0x5caad0, views 0x10..0x15): a 128 x 128 cube 0.95 m above the car, every face every frame, near 0.5 m, far 64 m, cleared black, no sky (SKYDOME_ENVMAP is in none of the game's files), the objects of flag 0x40 with their slot 2 (slot 1 with flag 0x400: the terrain) from 32 pixels, without fog; no cars; rendered while a car asks for it"
              : "The cars' environment map as the game renders it at its highest setting (Speed1.exe 0x409580, views 10..15): a 128 x 128 cube at the camera, every face every frame, near 0.5 m, far 64 m, cleared black, the sky dome, the objects of flag 0x20 with their slot 5 (those of flag 0x100 raised 2 m), no cars; rendered while a car asks for it",
          this.environmentShown,
        ),
      );
    }
    if (Object.keys(this.flareLayers).length || Object.keys(this.markerFlareLayers).length) {
      options.push(
        onOffSceneOption(
          FLARES_OPTION,
          'Light flares',
          this.rules.game === 'nfsmw'
            ? "The light flares of the drawn meshes' markers as the game draws them (speed.exe 0x729120: traffic lights, median poles, cat's eyes)"
            : 'The light flares of the sections as the game draws them (speed2.exe LightFlare_Draw 0x490920: the street lamps, faded out beyond about 200 m)',
          this.flaresShown,
        ),
      );
    }
    if (this.rules.game === 'nfsmw') {
      options.push(
        onOffSceneOption(
          WIND_OPTION,
          'Wind sway',
          'The trees, bushes and boats (mesh flag 0x80) swayed by the wind as the game sways them (speed.exe 0x73cad0: 1.5 degrees by the race time)',
          this.windSway.value > 0,
        ),
      );
    }
    if (this.rules.game === 'nfs6_ps2') {
      options.push(
        onOffSceneOption(
          PS2_SPECULAR_OPTION,
          'Road specular',
          'The roads\' specular pass as the game draws it (vu_flags 0x40, SLUS_203.62 .vutext 0xc3 and GIF tag 0x320): the main pass\'s alpha made the highlight of the sun in the road (the lighting material "Road" of GLOBALB), SPECULARFALLOFF added by it',
          this.ps2Passes.specular.value > 0,
        ),
        onOffSceneOption(
          PS2_ENVIRONMENT_OPTION,
          'Environment map',
          "The environment map pass of the objects drawing one (vu_flags 0x100, .vutext 0x42b: the fire trucks, the gas tanker): the surroundings in the reflected eye ray added by the lighting material's alpha. The game renders them from the player's car (EnvMap_SetupViews 0x1175c8), here a cube at the camera, a face a frame",
          this.ps2Passes.environmentShown.value > 0,
        ),
      );
    }
    const views = this.rules.viewModes;
    if (views) {
      options.push({
        key: VIEW_MODE_OPTION,
        title: 'View mode',
        tooltip: views.tooltip,
        choices: views.choices.map((mode, k) => ({ value: `${mode}`, label: views.labels[k] })),
        value: `${this.detail.view ?? views.choices[0]}`,
      });
    }
    const detail = this.rules.detail;
    if (detail) {
      options.push(
        {
          key: WORLD_DETAIL_OPTION,
          title: 'World detail',
          tooltip: detail.worldTooltip,
          choices: detail.world.map(level => ({ value: `${level}`, label: `${level}` })),
          value: `${this.detail.world}`,
        },
        {
          key: SHADOW_DETAIL_OPTION,
          title: 'Shadow detail',
          tooltip: detail.shadowTooltip,
          choices: detail.shadow.map(level => ({ value: `${level}`, label: `${level}` })),
          value: `${this.detail.shadow}`,
        },
      );
    }
    const sky = this.sky;
    if (!sky) {
      return options;
    }
    const times = Object.keys(sky.times);
    const choices = times.length
      ? times.map(time => ({ value: time, label: `${time.charAt(0).toUpperCase()}${time.slice(1)}` }))
      : [{ value: SKY_GAME, label: "The game's" }];
    return [
      ...options,
      {
        key: SKY_OPTION,
        title: 'Sky',
        tooltip: times.length
          ? "The game's sky dome SKYDOME with the textures of a time of day of its sky code (LOC4DYNTEX.BIN: it starts at sunrise and turns through night, sunset, night), or the viewer's sky alone"
          : this.rules.game === 'nfsmw'
            ? "The game's sky dome SKYDOME_XENON centred on the camera with its sky effect (the light scattered by the sunny sky, the clouds drifting by the race time), or the viewer's sky alone"
            : "The game's sky dome SKYDOME where its instance stands, or the viewer's sky alone",
        choices: [...choices, { value: SKY_VIEWER, label: "The viewer's" }],
        value: this.skyTime || SKY_VIEWER,
      },
    ];
  }

  override setSceneOption(key: string, value: string) {
    if (key === SKY_OPTION) {
      this.skyTime = value;
      this.applySkyTime();
      // the fog by day or by night
      this.dirty = true;
    } else if (key === FOG_OPTION) {
      this.fogShown = value === 'on';
      this.dirty = true;
    } else if (key === REFLECTION_OPTION) {
      this.reflectionShown = value === 'on';
      this.dirty = true;
    } else if (key === ENVIRONMENT_OPTION) {
      this.environmentShown = value === 'on';
      this.dirty = true;
    } else if (key === FLARES_OPTION) {
      this.flaresShown = value === 'on';
      this.flareBatches.forEach(batch => (batch.entity.visible = this.flaresShown));
      this.dirty = true;
    } else if (key === WIND_OPTION) {
      this.windSway.value = value === 'on' ? 1 : 0;
    } else if (key === PS2_SPECULAR_OPTION) {
      this.ps2Passes.specular.value = value === 'on' ? 1 : 0;
    } else if (key === PS2_ENVIRONMENT_OPTION) {
      this.ps2Passes.environmentShown.value = value === 'on' ? 1 : 0;
    } else if (key === GROUPS_OPTION) {
      this.showGroup(value);
    } else if (key === VIEW_MODE_OPTION) {
      this.detail = { ...this.detail, view: +value };
      this.dirty = true;
    } else if (key === WORLD_DETAIL_OPTION || key === SHADOW_DETAIL_OPTION) {
      this.detail = {
        ...this.detail,
        [key === WORLD_DETAIL_OPTION ? 'world' : 'shadow']: +value,
      };
      this.dirty = true;
    }
  }

  // the objects of a scenery group shown (their flag 0x10 cleared), those of the group shown before as stored
  private showGroup(name: string) {
    this.shownGroup = name;
    this.groupIds = new Set(this.groups[name] || []);
    for (const { objects } of this.sections.values()) {
      for (const o of objects) {
        o.flags = this.groupIds.has(o.id) ? o.storedFlags & ~GROUP_HIDDEN : o.storedFlags;
      }
    }
    this.dirty = true;
  }

  // The scenery groups and the game's sky dome of the layout: the dome's mesh shaded as the world's (2 x texel x vertex colour, as IDI_SKYMORPH_FX
  // draws a time's texture alone), drawn first without depth writes, placed at its instance (NFSU) or each frame at
  // the camera (NFSU2)
  private async loadSky() {
    const layout: any = (await this.source.layout()) || {};
    const groups: { [name: string]: string[] } = layout.groups || {};
    if (!this.world) {
      return;
    }
    this.flareLayers = layout.flare_layers || {};
    this.fogMaps = layout.fog?.day && layout.fog?.night ? layout.fog : null;
    this.markerFlareLayers = layout.marker_flare_layers || {};
    this.dirty = true;
    this.groupChoices = layout.group_choices || [];
    if (Object.keys(groups).some(name => this.groupChoices.some(choice => name.startsWith(choice)))) {
      this.groups = groups;
      // the world as free roam shows it
      this.showGroup(layout.group_default && groups[layout.group_default] ? layout.group_default : GROUPS_NONE);
    }
    this.sceneOptionsChanged$.next();
    const sky: BlackBoxWorldSky | null = layout.sky || null;
    if (!sky) {
      return;
    }
    const mesh = (await this.source.loadMeshes([sky.mesh]))[sky.mesh];
    if (!mesh || !this.world) {
      return;
    }
    const entry = this.readyMesh(sky.mesh, mesh);
    const textures = new Map(mesh.info.parts.map(p => [p.object, p.texture]));
    this.skyParts = entry.parts.map(part => {
      const material = part.material as MeshBasicMaterial;
      // the sky is drawn from both sides, never mirrored: no copy for mirrored objects
      if (part.mirroredMaterial !== part.material) {
        part.mirroredMaterial.dispose();
        part.mirroredMaterial = material;
      }
      material.depthWrite = false;
      material.side = DoubleSide;
      part.source.renderOrder = -1000;
      part.source.frustumCulled = false;
      this.skyGroup.add(part.source);
      return { material, texture: textures.get(part.source.name) };
    });
    this.skyController = entry.controller;
    if (sky.matrix && sky.position) {
      const [a, b, c, d, e, f, g, h, i] = sky.matrix;
      const [x, y, z] = sky.position;
      this.skyGroup.matrixAutoUpdate = false;
      this.skyGroup.matrix.set(a, d, g, x, b, e, h, y, c, f, i, z, 0, 0, 0, 1);
    }
    this.sky = sky;
    this.skyTime ??= sky.default || SKY_GAME;
    this.applySkyTime();
    this.sceneOptionsChanged$.next();
  }

  private applySkyTime() {
    const sky = this.sky;
    if (!sky) {
      return;
    }
    this.skyGroup.visible = this.skyTime !== SKY_VIEWER;
    const names = this.skyTime ? sky.times[this.skyTime] : undefined;
    for (const { material, texture } of this.skyParts) {
      const index = texture ? sky.replaced.indexOf(texture) : -1;
      const name = names && index >= 0 ? names[index] : texture;
      material.map = name && this.source.hasTexture(name) ? this.texture(name, true) : null;
    }
  }

  protected override async buildChunk(node: MapGraphNodeType): Promise<BuiltChunk> {
    const { section, version } = await this.source.loadSection(node, this.chunkIndex(node));
    const object = new Group();
    return {
      entities: [new Entity3d({ object3D: new ThreeDisplayObjectComponent(object) })],
      terrain: object,
      lodMeshes: [],
      props: [],
      dummies: [],
      version,
      extra: { section } as SectionChunk,
    };
  }

  protected override addChunk(node: MapGraphNodeType, built: BuiltChunk) {
    const { section } = built.extra as SectionChunk;
    const origin = new Vector3(section.position[0], section.position[1], section.position[2]);
    const objects = section.objects.map(o => this.worldObject(o, origin, section));
    for (const o of objects) {
      this.overrides.delete(o.id);
    }
    const flares = (section.flares || []).map(([x, y, z, type, flags, dx, dy, dz]) => ({
      position: origin.clone().add(new Vector3(x, y, z)),
      direction: new Vector3(dx, dy, dz),
      type,
      flags,
    }));
    this.sections.set(node, { node, section, objects, flares });
    this.dirty = true;
    super.addChunk(node, built);
  }

  protected override disposeChunk(node: MapGraphNodeType) {
    if (this.sections.delete(node)) {
      this.releaseMeshes = true;
      this.dirty = true;
    }
    super.disposeChunk(node);
  }

  // The loaded meshes no object of a loaded section has, disposed (their geometries, materials, instanced meshes): a
  // section loaded again asks for them again
  private releaseUnusedMeshes() {
    const used = new Set<string>();
    for (const { objects } of this.sections.values()) {
      for (const o of objects) {
        o.meshes.forEach(name => name && used.add(name));
      }
    }
    for (const [key, entry] of this.meshes) {
      if (entry.state === 'ready' && !used.has(key)) {
        this.disposeMesh(key, entry);
        this.meshes.delete(key);
      }
    }
  }

  private worldObject(o: BlackBoxWorldObject, origin: Vector3, section: BlackBoxWorldSection): WorldObject {
    const [a, b, c, d, e, f, g, h, i] = o.matrix;
    const p = origin.clone().add(new Vector3(...o.position));
    const matrix = new Matrix4().set(a, d, g, p.x, b, e, h, p.y, c, f, i, p.z, 0, 0, 0, 1);
    const slot0 = this.rules.slotMesh(o.props, 0);
    return {
      id: o.id,
      storedFlags: o.flags,
      meshes: o.props,
      matrix,
      drawMatrix: matrix,
      position: p,
      facades: o.facades?.some(x => x) ? o.facades : undefined,
      mirrored: matrix.determinant() < 0,
      center: origin.clone().add(new Vector3(...o.center)),
      box: new Box3(
        origin.clone().add(new Vector3(o.box[0], o.box[1], o.box[2])),
        origin.clone().add(new Vector3(o.box[3], o.box[4], o.box[5])),
      ),
      radius: o.radius,
      flags: this.groupIds.has(o.id) ? o.flags & ~GROUP_HIDDEN : o.flags,
      pixels: o.pixels,
      slot0: slot0 ? section.props[slot0] || null : null,
    };
  }

  // the objects of the loaded sections and the slot each one draws, into the instanced meshes of their meshes
  private drawObjects() {
    const camera = this.camera as PerspectiveCamera | null;
    if (!camera) {
      return;
    }
    camera.updateMatrixWorld();
    if (this.sky && !this.sky.matrix) {
      // NFSU2's dome centred on the camera
      this.skyGroup.position.setFromMatrixPosition(camera.matrixWorld);
    }
    // the environment map's objects while it is rendered (asked for by `environmentMap`), around its centre
    const environment = this.environmentShown && this.environmentWanted ? this.rules.environment : undefined;
    const centre = environment ? this.placeEnvironment(camera, this.environmentCentre) : null;
    if (
      !this.dirty &&
      camera.matrixWorld.equals(this.lastView) &&
      camera.projectionMatrix.equals(this.lastProjection) &&
      (!centre || centre.equals(this.lastEnvironmentCentre))
    ) {
      return;
    }
    this.lastView.copy(camera.matrixWorld);
    this.lastProjection.copy(camera.projectionMatrix);
    if (centre) {
      this.lastEnvironmentCentre.copy(centre);
    }
    this.dirty = false;
    if (this.releaseMeshes) {
      this.releaseMeshes = false;
      this.releaseUnusedMeshes();
    }
    const position = this.scratch.position.setFromMatrixPosition(camera.matrixWorld);
    this.updateFog(position);
    const forward = this.scratch.forward.set(0, 0, -1).transformDirection(camera.matrixWorld);
    const fov = (camera.fov ?? 60) * (Math.PI / 180);
    const focal = this.viewportHeight / 2 / Math.tan(fov / 2);
    const environmentFocal = environment ? environment.focalPixels(this.viewportHeight * (camera.aspect || 1)) : 0;
    const frustum = this.frustum.setFromProjectionMatrix(
      this.viewProjection.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse),
    );
    const forced = this.lod$.value;
    const direction = this.raceDirection$.value;
    const drawn = new Map<string, [WorldObject[], WorldObject[]]>();
    const reflection = this.reflectionShown ? this.rules.reflection : undefined;
    const reflected = new Map<string, [WorldObject[], WorldObject[]]>();
    this.reflectionCount = 0;
    const environmental = new Map<string, [WorldObject[], WorldObject[]]>();
    this.environmentCount = 0;
    this.markerFlareCount = 0;
    this.viewPosition.copy(position);
    this.viewForward.copy(forward);
    for (const { objects } of this.sections.values()) {
      for (const o of objects) {
        if (reflection) {
          this.addReflected(o, reflection, reflected, position, forward, focal, frustum);
        }
        if (environment && centre) {
          this.addEnvironmental(o, environment, environmental, centre, environmentFocal);
        }
        let slot: number | null;
        if (forced >= 0) {
          slot = this.rules.shown(o.flags, direction, this.detail) ? forced : null;
        } else {
          slot = this.rules.slot(o, position, forward, focal, direction, this.detail);
        }
        const key = slot === null ? null : this.rules.slotMesh(o.meshes, slot);
        if (!key) {
          continue;
        }
        if (o.facades?.[slot!]) {
          o.drawMatrix = nfs6Ps2FacadeMatrix(
            o.position,
            position,
            o.drawMatrix === o.matrix ? new Matrix4() : o.drawMatrix,
          );
        } else {
          o.drawMatrix = o.matrix;
        }
        // the view test of the game: the object's box (its level of detail sphere need not hold the mesh); an object
        // dragged elsewhere is not tested
        if (!this.overrides.has(o.id) && !frustum.intersectsBox(o.box)) {
          continue;
        }
        const entry = this.meshes.get(key);
        if (!entry) {
          this.requestMesh(key);
          continue;
        }
        if (entry.state !== 'ready') {
          continue;
        }
        let lists = drawn.get(key);
        if (!lists) {
          drawn.set(key, (lists = [[], []]));
        }
        lists[o.mirrored ? 1 : 0].push(o);
        if (entry.markers) {
          this.addMarkerFlares(o, entry.markers);
        }
      }
    }
    this.ps2EnvironmentDrawn = [...drawn.keys()].some(key => this.ps2EnvironmentMeshes.has(key));
    for (const [key, entry] of this.meshes) {
      if (entry.state === 'ready') {
        this.fill(entry, drawn.get(key) || [[], []]);
        if (this.rules.reflection) {
          this.fill(entry, reflected.get(key) || [[], []], 'reflection');
        }
        if (this.rules.environment) {
          this.fill(entry, environmental.get(key) || [[], []], 'environment');
        }
      }
    }
    this.drawFlares(camera, position);
  }

  // an object drawn in the road reflection view (its slot by the rules' `reflection`, the view test of its box as the
  // main view's: the same camera), flipped about its origin (`reflectionMatrix`)
  private addReflected(
    o: WorldObject,
    reflection: NonNullable<BlackBoxWorldRules['reflection']>,
    reflected: Map<string, [WorldObject[], WorldObject[]]>,
    position: Vector3,
    forward: Vector3,
    focal: number,
    frustum: Frustum,
  ) {
    const slot = reflection.slot(o, position, forward, focal);
    const key = slot === null ? null : this.rules.slotMesh(o.meshes, slot);
    if (!key || (!this.overrides.has(o.id) && !frustum.intersectsBox(o.box))) {
      return;
    }
    const entry = this.meshes.get(key);
    if (!entry) {
      this.requestMesh(key);
      return;
    }
    if (entry.state !== 'ready') {
      return;
    }
    const noMatrix = !!(o.storedFlags & reflection.noMatrixFlag);
    const override = this.overrides.get(o.id);
    const matrix = override
      ? reflectionMatrix(override, noMatrix)
      : (o.reflectionMatrix ||= reflectionMatrix(o.matrix, noMatrix));
    let lists = reflected.get(key);
    if (!lists) {
      reflected.set(key, (lists = [[], []]));
    }
    // carried along by `fill` (its matrix of this frame)
    const shown = (o.reflected ??= { ...o });
    shown.box = o.box;
    shown.drawMatrix = matrix;
    lists[matrix.determinant() < 0 ? 1 : 0].push(shown);
    this.reflectionCount++;
  }

  // an object drawn in the environment map views (its slot by the rules' `environment` from the cube's centre with the
  // focal length of the faces, within the views' far plane), raised by the rules
  private addEnvironmental(
    o: WorldObject,
    environment: NonNullable<BlackBoxWorldRules['environment']>,
    environmental: Map<string, [WorldObject[], WorldObject[]]>,
    centre: Vector3,
    focal: number,
  ) {
    // beyond every face's far plane: NFSU2 and NFSMW by the object's box (a face reaches its far plane x sqrt(3) in its
    // corners; the terrain's level of detail spheres span the city), NFSU by its sphere
    const beyond =
      this.rules.game === 'nfsu'
        ? o.center.distanceTo(centre) > environment.far + o.radius
        : o.box.distanceToPoint(centre) > environment.far * Math.sqrt(3);
    if (beyond) {
      return;
    }
    const slot = environment.slot(o, centre, focal, this.detail);
    const key = slot === null ? null : this.rules.slotMesh(o.meshes, slot);
    if (!key) {
      return;
    }
    const entry = this.meshes.get(key);
    if (!entry) {
      this.requestMesh(key);
      return;
    }
    if (entry.state !== 'ready') {
      return;
    }
    const base = this.overrides.get(o.id) || o.matrix;
    const shown = (o.environmental ??= { ...o, drawMatrix: new Matrix4() });
    shown.box = o.box;
    shown.drawMatrix.copy(base);
    shown.drawMatrix.elements[14] += environment.raise(o.storedFlags);
    let lists = environmental.get(key);
    if (!lists) {
      environmental.set(key, (lists = [[], []]));
    }
    lists[o.mirrored ? 1 : 0].push(shown);
    this.environmentCount++;
  }

  /**
   * The cars' environment map (their EnvMapTex, `NfsuCarMeshController.setEnvironmentMap`): asking for it starts its
   * rendering (`renderEnvironment`); null for a game without one (the rules' `environment`)
   */
  get environmentMap(): NfsuEnvironmentMap | null {
    if (!this.rules.environment) {
      return null;
    }
    if (!this.environmentWanted) {
      this.environmentWanted = true;
      this.dirty = true;
    }
    return this.environment;
  }

  /**
   * The car the environment map is rendered above in a game rendering it at a car (the rules' `carRaise`: NFSU2
   * speed2.exe 0x61ab50, NFSMW speed.exe 0x756060, the car the player's camera follows), `carRaise` above the object's
   * world position (its model's origin); at the camera without one, and in a game rendering it there (NFSU)
   */
  setEnvironmentCar(object: Object3D | null) {
    this.environmentCar = object;
    this.dirty = true;
  }

  // the environment map's centre this frame: `carRaise` above the car given (NFSU2, NFSMW), else the camera
  private placeEnvironment(camera: Camera, into: Vector3): Vector3 {
    const raise = this.rules.environment?.carRaise;
    if (raise !== undefined && this.environmentCar) {
      this.environmentCar.updateWorldMatrix(true, false);
      into.setFromMatrixPosition(this.environmentCar.matrixWorld);
      into.z += raise;
      return into;
    }
    return into.setFromMatrixPosition(camera.matrixWorld);
  }

  /**
   * An object drawn in the road reflection besides the scenery, with the camera of the world's view (NFSU, NFSU2: a
   * car's reflection, `NfsuCarMeshController.createReflection`), until `removeReflectedObject`
   */
  addReflectedObject(object: Object3D) {
    this.reflectedObjects.add(object);
    this.reflectionScene.add(object);
  }

  /**
   * Light flares drawn in the road reflection after the rest (and NFSU2's blur: speed2.exe 0x5caad0 draws the flares
   * after 0x5c7e40), with the camera of the world's view (a car's mirrored flares,
   * `NfsuCarMeshController.createReflectionFlares`), until `removeReflectedObject`
   */
  addReflectedGlow(object: Object3D) {
    this.reflectedObjects.add(object);
    this.reflectionGlowScene.add(object);
  }

  removeReflectedObject(object: Object3D) {
    this.reflectedObjects.delete(object);
    this.reflectionScene.remove(object);
    this.reflectionGlowScene.remove(object);
  }

  // The environment map (`mesh.onBeforeRender` of a mesh drawn first): the 6 faces of the rules' cube every frame
  // (Speed1.exe EnvMap 3, speed2.exe g_CarEnvironmentMapEnable 3, speed.exe EnableEnvMap 3) at its centre
  // (`placeEnvironment`: NFSU the camera, NFSU2 and NFSMW above the car), each cleared to black, the sky dome without
  // depth where the rules draw one (NFSU: the world's SKYDOME for the game's SKYDOME_ENVMAP, which the export lacks;
  // NFSU2 none; NFSMW its dome, scaled about the centre), then the environment scene's objects. The road reflection is
  // not sampled meanwhile (as the world effect without it); the fog is off unless the rules keep it (NFSU2's
  // worldnofog; NFSMW keeps it)
  private renderEnvironment(renderer: WebGLRenderer, _scene: Scene, camera: Camera) {
    const rules = this.rules.environment;
    if (camera !== this.camera || !rules) {
      return;
    }
    if (!this.environmentShown || !this.environmentWanted) {
      this.environment.texture.value = null;
      return;
    }
    if (!this.environmentCamera) {
      const target = new WebGLCubeRenderTarget(rules.faceSize, {
        colorSpace: SRGBColorSpace,
        minFilter: LinearFilter,
        magFilter: LinearFilter,
        generateMipmaps: false,
      });
      this.environmentCamera = new CubeCamera(rules.near, rules.far, target);
    }
    const cube = this.environmentCamera;
    if (cube.coordinateSystem !== renderer.coordinateSystem) {
      cube.coordinateSystem = renderer.coordinateSystem;
      cube.updateCoordinateSystem();
    }
    this.placeEnvironment(camera, cube.position);
    cube.updateMatrixWorld(true);
    const previousTarget = renderer.getRenderTarget();
    const previousFace = renderer.getActiveCubeFace();
    const previousMipmap = renderer.getActiveMipmapLevel();
    const previousAutoClear = renderer.autoClear;
    const previousClear = renderer.getClearColor(new Color());
    const previousAlpha = renderer.getClearAlpha();
    const previousXr = renderer.xr.enabled;
    const reflection = this.reflection.texture.value;
    const fog = this.fog.value.w;
    renderer.xr.enabled = false;
    this.environment.texture.value = null;
    this.reflection.texture.value = null;
    if (!rules.fog) {
      this.fog.value.w = 0;
    }
    this.environmentBackground.background = null;
    renderer.setClearColor(0x000000, 1);
    // NFSMW: the dome at the cube's centre, scaled into the faces' far plane (a dome placed by its instance's matrix
    // stays as it is)
    const skyScaled = rules.skyScale !== undefined && this.skyGroup.matrixAutoUpdate;
    const skyPosition = this.scratch.skyPosition.copy(this.skyGroup.position);
    if (skyScaled) {
      this.skyGroup.position.copy(cube.position);
      this.skyGroup.scale.setScalar(rules.skyScale!);
    }
    for (let face = 0; face < 6; face++) {
      const view = cube.children[face] as Camera;
      renderer.setRenderTarget(cube.renderTarget, face);
      renderer.autoClear = true;
      renderer.render(this.environmentBackground, view);
      renderer.autoClear = false;
      if (rules.sky && this.skyGroup.visible) {
        renderer.render(this.skyGroup, view);
      }
      if (this.environmentCount) {
        renderer.render(this.environmentScene, view);
      }
    }
    if (skyScaled) {
      this.skyGroup.position.copy(skyPosition);
      this.skyGroup.scale.setScalar(1);
      this.skyGroup.updateMatrixWorld(true);
    }
    this.fog.value.w = fog;
    renderer.setClearColor(previousClear, previousAlpha);
    renderer.autoClear = previousAutoClear;
    renderer.xr.enabled = previousXr;
    renderer.setRenderTarget(previousTarget, previousFace, previousMipmap);
    this.reflection.texture.value = reflection;
    this.environment.texture.value = cube.renderTarget.texture;
  }

  // NFS HP2 PS2, from a mesh drawn first: the eye of the world's light context for the roads' specular pass, and a
  // face of the environment map's cube at the camera (the world's objects and the sky over the scene's background)
  // while an object drawn draws a mesh of the environment map pass; the materials drawn into it read no environment (no
  // feedback)
  private renderPs2Environment(renderer: WebGLRenderer, scene: Scene, camera: Camera) {
    if (camera !== this.camera) {
      return;
    }
    const position = this.scratch.position.setFromMatrixPosition(camera.matrixWorld);
    const forward = camera.getWorldDirection(this.scratch.forward);
    this.ps2Passes.eye.value.copy(position).addScaledVector(forward, -PS2_WORLD_EYE_BACK);
    this.ps2Passes.eye.value.z += PS2_WORLD_EYE_UP;
    if (!this.ps2Passes.environmentShown.value || !this.ps2EnvironmentDrawn) {
      return;
    }
    if (!this.ps2CubeCamera) {
      const target = new WebGLCubeRenderTarget(PS2_ENVIRONMENT_FACE_SIZE, {
        colorSpace: SRGBColorSpace,
        minFilter: LinearFilter,
        magFilter: LinearFilter,
        generateMipmaps: false,
      });
      this.ps2CubeCamera = new CubeCamera(0.5, (camera as PerspectiveCamera).far || 10000, target);
    }
    const cube = this.ps2CubeCamera;
    if (cube.coordinateSystem !== renderer.coordinateSystem) {
      cube.coordinateSystem = renderer.coordinateSystem;
      cube.updateCoordinateSystem();
    }
    cube.position.copy(position);
    cube.updateMatrixWorld(true);
    const face = this.ps2CubeFace;
    this.ps2CubeFace = (face + 1) % 6;
    const previousTarget = renderer.getRenderTarget();
    const previousFace = renderer.getActiveCubeFace();
    const previousMipmap = renderer.getActiveMipmapLevel();
    const previousAutoClear = renderer.autoClear;
    const previousXr = renderer.xr.enabled;
    renderer.xr.enabled = false;
    this.ps2Passes.environment.value = null;
    this.ps2Background.background = scene.background;
    this.ps2Background.backgroundRotation.copy(scene.backgroundRotation);
    renderer.setRenderTarget(cube.renderTarget, face);
    renderer.autoClear = true;
    renderer.render(this.ps2Background, cube.children[face] as Camera);
    renderer.autoClear = false;
    renderer.render(this.skyGroup, cube.children[face] as Camera);
    renderer.render(this.group, cube.children[face] as Camera);
    renderer.autoClear = previousAutoClear;
    renderer.xr.enabled = previousXr;
    renderer.setRenderTarget(previousTarget, previousFace, previousMipmap);
    this.ps2Passes.environment.value = cube.renderTarget.texture;
  }

  // The road reflection drawn into its target with the camera of the world's view (`mesh.onBeforeRender` of a mesh
  // drawn first): cleared to black (Speed1.exe 0x40abd0, speed2.exe 0x5ba3c0: 0xff000000), the objects of the
  // reflection scene without the fog (speed2.exe 0x5caad0: FOGON 0, every effect but the car's drawn with
  // fx\worldnofog.efx in a target, 0x5c5930), NFSU2's blur (`NFSU2_REFLECTION_BLUR`), then the light flares
  // (`addReflectedGlow`); the materials drawn into it sample nothing (no feedback), those drawn after sample it at their
  // pixel's place in the main view's viewport
  private renderReflection(renderer: WebGLRenderer, camera: Camera) {
    if (camera !== this.camera || !this.reflectionShown || !(this.reflectionCount || this.reflectedObjects.size)) {
      if (camera === this.camera) {
        this.reflection.texture.value = null;
      }
      return;
    }
    const target = (this.reflectionTarget ||= new WebGLRenderTarget(REFLECTION_WIDTH, REFLECTION_HEIGHT, {
      colorSpace: SRGBColorSpace,
      minFilter: LinearFilter,
      magFilter: LinearFilter,
      generateMipmaps: false,
    }));
    renderer.getCurrentViewport(this.reflection.viewport.value);
    const previousTarget = renderer.getRenderTarget();
    const previousClear = renderer.getClearColor(new Color());
    const previousAlpha = renderer.getClearAlpha();
    const previousAutoClear = renderer.autoClear;
    const previousXr = renderer.xr.enabled;
    const fog = this.fog.value.w;
    renderer.xr.enabled = false;
    this.reflection.texture.value = null;
    this.fog.value.w = 0;
    renderer.setRenderTarget(target);
    renderer.setClearColor(0x000000, 1);
    // cleared by the render: three.js makes the colour and depth writable first, which `renderer.clear` alone does not
    // (a mesh drawn just before can leave them masked: NFSU's environment map trigger, colorWrite false)
    renderer.autoClear = true;
    renderer.render(this.reflectionScene, camera);
    renderer.autoClear = false;
    this.fog.value.w = fog;
    if (this.rules.reflection?.blur) {
      this.blurReflection(renderer, target);
    }
    if (this.reflectionGlowScene.children.length) {
      renderer.setRenderTarget(target);
      renderer.render(this.reflectionGlowScene, camera);
    }
    renderer.setClearColor(previousClear, previousAlpha);
    renderer.autoClear = previousAutoClear;
    renderer.xr.enabled = previousXr;
    renderer.setRenderTarget(previousTarget);
    this.reflection.texture.value = target.texture;
  }

  // NFSU2's blur of the road reflection (`NFSU2_REFLECTION_BLUR`, speed2.exe 0x5c7e40): across into the second target,
  // then down back into the reflection (its depth kept for the flares); the taps weighed in the game's values (the
  // targets are sRGB: their texels are the display values the game's 8-bit targets hold)
  private blurReflection(renderer: WebGLRenderer, target: WebGLRenderTarget) {
    const second = (this.reflectionBlurTarget ||= new WebGLRenderTarget(REFLECTION_WIDTH, REFLECTION_HEIGHT, {
      colorSpace: SRGBColorSpace,
      minFilter: LinearFilter,
      magFilter: LinearFilter,
      generateMipmaps: false,
      depthBuffer: false,
    }));
    const blur = (this.reflectionBlur ||= reflectionBlurPass());
    const uniforms = blur.material.uniforms;
    // across (0x7ff1cc), then down (0x7ff19c)
    for (const [from, to, du, dv] of [
      [target, second, 1 / REFLECTION_WIDTH, 0],
      [second, target, 0, 1 / REFLECTION_HEIGHT],
    ] as const) {
      uniforms['source'].value = from.texture;
      (uniforms['offsets'].value as Vector2[]).forEach((offset, k) =>
        offset.set(NFSU2_REFLECTION_BLUR[k].offset * du, NFSU2_REFLECTION_BLUR[k].offset * dv),
      );
      renderer.setRenderTarget(to);
      renderer.render(blur.scene, blur.camera);
    }
  }

  // NFSU2's fog at the camera: the data maps' records there, by day or by night as the sky shows (the viewer's sky: by
  // day)
  private updateFog(position: Vector3) {
    const maps = this.fogMaps;
    if (this.rules.game === 'nfsmw') {
      // NFSMW's fog is the world effects' own: on or off
      this.fog.value.w = this.fogShown ? 1 : 0;
      return;
    }
    if (!maps || !this.fogShown) {
      this.fog.value.w = 0;
      return;
    }
    const night = this.skyTime === 'night' ? 1 : 0;
    const fog = nfsu2Fog(
      blackBoxDataMapRecord(maps.day, position.x, position.y),
      blackBoxDataMapRecord(maps.night, position.x, position.y),
      night,
    );
    this.fog.value.copy(fog.value);
    this.fog.color.copy(fog.color);
  }

  // NFSMW's light flares of a drawn object's mesh (Scenery_CullInstance speed.exe 0x729120, the players' views): one per
  // marker of its layers (marker type + 14 of the table 0x8f2868), at the marker placed by the object's matrix; marker
  // types 3..5 weighted by the facing (flag 4), their direction from the object's position to the flare's in the
  // ground plane. SKIPPED: the game keeps 50 flares a frame (0x4fc780: the first ones its cull reaches, the cars' and
  // the sun's among them), here every one is drawn
  private addMarkerFlares(o: WorldObject, markers: number[][]) {
    for (const [type, x, y, z] of markers) {
      const layers = this.markerFlareLayers[type];
      if (!layers) {
        continue;
      }
      const flare = (this.markerFlares[this.markerFlareCount++] ??= {
        position: new Vector3(),
        direction: new Vector3(),
        type: 0,
        flags: 0,
      });
      const position = flare.position.set(x, y, z).applyMatrix4(o.drawMatrix);
      const directional = type >= 3 && type <= 5;
      if (directional) {
        flare.direction.set(position.x - o.position.x, position.y - o.position.y, 0).normalize();
      } else {
        flare.direction.set(0, 0, 0);
      }
      flare.type = 14 + type;
      flare.flags = directional ? 4 : 2;
      flare.layers = layers;
    }
  }

  // NFSU2's light flares of the loaded sections as LightFlare_Draw (speed2.exe 0x490920) draws them in the main view:
  // per layer of its type a sprite facing the camera, `nfsuFlareLayer`'s size and colour (weighted by the facing with
  // flag 4 only), moved by the layer's offset to the camera, faded out between 32000 and 40000 m2 from it; additive
  private drawFlares(camera: PerspectiveCamera, cameraPosition: Vector3) {
    if (!this.flaresShown) {
      return;
    }
    const { toCamera, view, counts } = this.scratch;
    counts.clear();
    const tanHalf = Math.tan(((camera.fov ?? 60) * Math.PI) / 360) * (camera.aspect ?? 1);
    const draw = (flare: WorldFlare) => {
      const layers = flare.layers || this.flareLayers[flare.type];
      if (!layers) {
        return;
      }
      const squared = flare.position.distanceToSquared(cameraPosition);
      if (squared >= FLARE_FADE_END) {
        return;
      }
      const fade = Math.min((FLARE_FADE_END - squared) / (FLARE_FADE_END - FLARE_FADE_START), 1);
      const distance = Math.sqrt(squared);
      toCamera.subVectors(cameraPosition, flare.position).normalize();
      const depth = -view.copy(flare.position).applyMatrix4(camera.matrixWorldInverse).z;
      if (depth <= 0) {
        return;
      }
      for (let k = 0; k < layers.length; k++) {
        const layer = layers[k];
        const { size, color: rgba } = nfsuFlareLayer(
          this.facingLayer(layer, (flare.flags & 4) !== 0),
          1,
          toCamera.dot(flare.direction),
          (depth * 2 * tanHalf) / FLARE_SCREEN_WIDTH,
        );
        const offset = layer.offset ?? 0;
        // moved past the camera: not drawn
        if (size <= 0 || offset >= distance) {
          continue;
        }
        const key = `${flare.type}/${k}`;
        const sprites = this.flareBatch(key, layer).entity.batch.sprites;
        const n = counts.get(key) || 0;
        if (n >= FLARE_BATCH_CAPACITY) {
          continue;
        }
        sprites.position[n * 3] = flare.position.x;
        sprites.position[n * 3 + 1] = flare.position.y;
        sprites.position[n * 3 + 2] = flare.position.z;
        // the offset along its ray drawn as a depth bias, which keeps the size on the screen: the size it has there
        const share = (distance - offset) / distance;
        sprites.size[n * 2] = sprites.size[n * 2 + 1] = size / share;
        sprites.depthBias[n] = depth * (1 - share);
        // the game's colour as the screen shows it, the alpha in it (the sprite opaque)
        const alpha = Math.min(rgba[3] * fade, 1);
        sprites.color.set([rgba[0] * alpha, rgba[1] * alpha, rgba[2] * alpha, 1], n * 4);
        counts.set(key, n + 1);
      }
    };
    for (const { flares } of this.sections.values()) {
      flares.forEach(draw);
    }
    for (let i = 0; i < this.markerFlareCount; i++) {
      draw(this.markerFlares[i]);
    }
    for (const [key, { entity }] of this.flareBatches) {
      entity.batch.sprites.count = counts.get(key) || 0;
      entity.batch.changed();
    }
  }

  // a flare layer as drawn by a flare facing the camera (its flag 4) or not: `nfsuFlareLayer`'s `facing`
  private facingLayer(layer: NfsuCarFlareLayer, facing: boolean): NfsuCarFlareLayer {
    let layers = this.flareLayerFacing.get(layer);
    if (!layers) {
      layers = [
        { ...layer, facing: false },
        { ...layer, facing: true },
      ];
      this.flareLayerFacing.set(layer, layers);
    }
    return layers[facing ? 1 : 0];
  }

  // the sprites of a flare layer: additive, without depth writes, after the world, not tone mapped
  private flareBatch(key: string, layer: NfsuCarFlareLayer): FlareBatch {
    let batch = this.flareBatches.get(key);
    if (!batch) {
      const sprites = new ThreeSpriteBatchComponent({
        capacity: FLARE_BATCH_CAPACITY,
        texture: this.texture(layer.texture, true),
        blending: 'additive',
        sort: false,
        renderOrder: 100,
      });
      sprites.nativeMaterial.toneMapped = false;
      // what drawFlares leaves as it is: the whole texture, centred on the flare, not turned
      for (let i = 0; i < FLARE_BATCH_CAPACITY; i++) {
        writeBatchSprite(sprites.sprites, i, { position: { x: 0, y: 0, z: 0 } });
      }
      const entity = new SpriteBatch3dEntity<ThreeVisualTypeDocRepo>(sprites);
      entity.visible = this.flaresShown;
      this.addChildren(entity);
      batch = { layer, entity };
      this.flareBatches.set(key, batch);
    }
    return batch;
  }

  // `view`: the road reflection's batches (in `reflectionGroup`) or the environment map's (in `environmentGroup`), not
  // picked, else the world's
  private fill(
    entry: WorldMeshEntry,
    lists: [WorldObject[], WorldObject[]],
    view: 'world' | 'reflection' | 'environment' = 'world',
  ) {
    const reflected = view !== 'world';
    const batches = (part: MeshPart) =>
      view === 'reflection' ? part.reflectionBatches : view === 'environment' ? part.environmentBatches : part.batches;
    const group =
      view === 'reflection' ? this.reflectionGroup : view === 'environment' ? this.environmentGroup : this.group;
    for (const part of entry.parts) {
      for (const side of [0, 1] as const) {
        // a part drawn from both sides draws its mirrored objects with the others
        const objects =
          side === 1 && part.mirroredMaterial === part.material
            ? []
            : side === 0 && part.mirroredMaterial === part.material
              ? [...lists[0], ...lists[1]]
              : lists[side];
        if (part.source.renderOrder > 0 && objects.length > 1) {
          // NFS HP2 PS2's textures drawn late (Solid_DrawGroups 0x10dd58: an alpha sort key of the box's Z depth),
          // the objects of the part back to front; the parts of other meshes are not sorted among them
          const depth = (o: WorldObject) =>
            o.box.getCenter(this.sortCentre).sub(this.viewPosition).dot(this.viewForward);
          objects.sort((a, b) => depth(b) - depth(a));
        }
        let batch = batches(part)[side];
        if (!objects.length) {
          if (batch) {
            batch.count = 0;
            batch.visible = false;
          }
          continue;
        }
        if (!batch || batch.instanceMatrix.count < objects.length) {
          if (batch) {
            group.remove(batch);
            batch.dispose();
          }
          const capacity = Math.max(4, 2 ** Math.ceil(Math.log2(objects.length)));
          batch = new InstancedMesh(part.geometry, side ? part.mirroredMaterial : part.material, capacity);
          batch.instanceMatrix.setUsage(DynamicDrawUsage);
          batch.frustumCulled = false;
          batch.onBeforeRender = part.source.onBeforeRender;
          if (side && part.mirroredMaterial !== part.material) {
            const source = part.source;
            batch.onBeforeRender = (...args) => {
              source.onBeforeRender(...args);
              // an animated texture's frame
              (part.mirroredMaterial as MeshBasicMaterial).map = (part.material as MeshBasicMaterial).map;
            };
          }
          batch.renderOrder = part.source.renderOrder;
          batches(part)[side] = batch;
          group.add(batch);
        }
        const ids: string[] = [];
        objects.forEach((o, n) => {
          batch!.setMatrixAt(n, reflected ? o.drawMatrix : this.overrides.get(o.id) || o.drawMatrix);
          ids.push(o.id);
        });
        if (!reflected) {
          part.ids[side] = ids;
        }
        batch.count = objects.length;
        batch.visible = true;
        batch.instanceMatrix.needsUpdate = true;
        // raycasts measure the instances again
        batch.boundingSphere = null;
        batch.boundingBox = null;
      }
    }
  }

  private requestMesh(key: string) {
    this.meshes.set(key, { state: 'loading', parts: [], controller: null });
    this.requested.add(key);
    if (this.requestTimer === null) {
      // the meshes asked for within a few ms in one request
      this.requestTimer = setTimeout(() => this.loadRequested(), 20);
    }
  }

  private async loadRequested() {
    this.requestTimer = null;
    const keys = [...this.requested];
    this.requested.clear();
    let loaded: { [key: string]: BlackBoxWorldMesh | null } = {};
    const query = [this.track.assetQuery?.slice(1), this.meshReloads ? `m=${this.meshReloads}` : '']
      .filter(x => x)
      .join('&');
    try {
      loaded = await this.source.loadMeshes(keys, query ? `?${query}` : '');
    } catch (err) {
      console.error('Could not load the meshes', err);
    }
    if (!this.world) {
      return;
    }
    for (const key of keys) {
      const mesh = loaded[key];
      if (this.staleMeshes.delete(key)) {
        // edited meanwhile: the next frame drawing it asks for it again
        this.meshes.delete(key);
        continue;
      }
      if (mesh) {
        this.meshes.set(key, this.readyMesh(key, mesh));
        continue;
      }
      const failures = (this.failures.get(key) || 0) + 1;
      this.failures.set(key, failures);
      if (failures < MESH_ATTEMPTS) {
        // the next frame drawing it asks for it again
        this.meshes.delete(key);
      } else {
        this.meshes.set(key, { state: 'failed', parts: [], controller: null });
      }
    }
    this.dirty = true;
  }

  /**
   * The meshes of `keys` drawn again from their files, written again (edited in their file's tab, TailsLab's "Edit
   * model"): a loaded one dropped, the next frame drawing it asks for it again; one being loaded asked for again once
   * loaded. True when every key is a mesh of the loaded sections' objects (false: nothing done)
   */
  reloadMeshes(keys: string[]): boolean {
    // the props of the meshes' keys
    const props = new Map<string, string>();
    for (const { section } of this.sections.values()) {
      Object.entries(section.props).forEach(([name, prop]) => props.set(prop.key, name));
    }
    if (!keys.length || keys.some(key => !props.has(key))) {
      return false;
    }
    this.meshReloads++;
    for (const key of keys.map(k => props.get(k)!)) {
      const entry = this.meshes.get(key);
      this.failures.delete(key);
      if (!entry) {
        continue;
      }
      if (entry.state === 'loading') {
        this.staleMeshes.add(key);
        continue;
      }
      this.disposeMesh(key, entry);
      this.meshes.delete(key);
    }
    this.dirty = true;
    return true;
  }

  private disposeMesh(key: string, entry: WorldMeshEntry) {
    this.ps2EnvironmentMeshes.delete(key);
    entry.controller?.dispose();
    for (const part of entry.parts) {
      part.batches.forEach(b => {
        if (b) {
          this.group.remove(b);
          b.dispose();
        }
      });
      part.reflectionBatches.forEach(b => {
        if (b) {
          this.reflectionGroup.remove(b);
          b.dispose();
        }
      });
      part.environmentBatches.forEach(b => {
        if (b) {
          this.environmentGroup.remove(b);
          b.dispose();
        }
      });
      part.geometry.dispose();
      // the controller disposes the part's own material, not the copy drawing its mirrored objects
      if (part.mirroredMaterial !== part.material) {
        part.mirroredMaterial.dispose();
      }
    }
  }

  // `colors`: a part's colours (decoded from sRGB), else a normal or specular map (its values as stored)
  private texture(name: string, colors: boolean): Texture {
    const key = `${colors ? 'map' : 'data'}:${name}`;
    let texture = this.textures.get(key);
    if (!texture) {
      // one that fails to load (black) is asked for again by the next mesh drawing it
      texture = this.loader.load(this.source.textureUrl(name), undefined, err => {
        console.error(`Could not load the texture ${name}`, err);
        this.textures.delete(key);
      });
      if (colors) {
        texture.colorSpace = SRGBColorSpace;
      }
      texture.wrapS = RepeatWrapping;
      texture.wrapT = RepeatWrapping;
      texture.anisotropy = 8;
      this.textures.set(key, texture);
    }
    return texture;
  }

  // a frame of an animated texture, loaded once for every mesh drawing it (one that fails to load is asked for again by
  // the next mesh)
  private frameTexture(name: string): Promise<Texture> {
    let frame = this.frameTextures.get(name);
    if (!frame) {
      frame = this.loader.loadAsync(this.source.textureUrl(name));
      frame.catch(() => this.frameTextures.delete(name));
      this.frameTextures.set(name, frame);
    }
    return frame;
  }

  // A loaded mesh shaded as the game: a material per part with its texture, the game's effect in its shader
  private readyMesh(key: string, mesh: BlackBoxWorldMesh): WorldMeshEntry {
    const parts = new Map(mesh.info.parts.map(p => [p.object, p]));
    const root = new Group();
    const sources: Mesh[] = mesh.parts.map(({ object, geometry }) => {
      const part = parts.get(object)!;
      const source = new Mesh(
        geometry,
        new MeshBasicMaterial({
          map: part.texture && this.source.hasTexture(part.texture) ? this.texture(part.texture, true) : null,
        }),
      );
      source.name = object;
      // drawn after the others (NFS HP2 PS2's textures drawn late, Solid_DrawGroups 0x10dd58)
      source.renderOrder = part.render_order ?? 0;
      root.add(source);
      return source;
    });
    // the vertex colours as stored (not decoded from sRGB as an OBJ's)
    const controller = new NfsuMeshController(
      root,
      {
        format_version: 1,
        game: mesh.info.game,
        objects: Object.fromEntries(mesh.info.parts.map(p => [p.object, p])),
        flags: mesh.info.flags,
      },
      this.source.geometryUrl,
      {
        srgbVertexColors: false,
        sunDirection: this.sunDirection,
        // a texture neither the layout nor the geometry has (an NFSU race's own of another race) is not asked for
        texture: name => (this.source.hasTexture(name) ? this.texture(name, false) : null),
        frameTexture: name =>
          this.source.hasTexture(name) ? this.frameTexture(name) : Promise.reject(new Error(`No texture ${name}`)),
        // the scrolling and animated textures by the race time (the game's world clock)
        clock: () => this.raceTime,
        fog: this.fog,
        reflection: this.rules.reflection ? this.reflection : undefined,
        windSway: this.windSway,
        ps2Passes: this.rules.game === 'nfs6_ps2' ? this.ps2Passes : undefined,
      },
    );
    if (mesh.info.parts.some(p => p.ps2?.environment)) {
      this.ps2EnvironmentMeshes.add(key);
    }
    return {
      state: 'ready',
      controller,
      markers: mesh.info.markers,
      parts: sources.map(source => {
        const material = source.material as Material;
        let mirroredMaterial = material;
        if (material.side === FrontSide) {
          // a mirrored object's front faces wind the other way
          mirroredMaterial = material.clone();
          mirroredMaterial.onBeforeCompile = material.onBeforeCompile;
          mirroredMaterial.customProgramCacheKey = material.customProgramCacheKey;
          mirroredMaterial.side = BackSide;
        }
        return {
          geometry: source.geometry,
          material,
          mirroredMaterial,
          source,
          batches: [null, null],
          ids: [[], []],
          reflectionBatches: [null, null],
          environmentBatches: [null, null],
        } as MeshPart;
      }),
    };
  }

  // the object drawn where a ray hit (an instance of an instanced mesh), for the kinds "object" and "section"
  override handleAt(hit: Intersection, kind: string): string | null {
    if (!(hit.object instanceof InstancedMesh) || hit.instanceId === undefined) {
      return null;
    }
    for (const entry of this.meshes.values()) {
      for (const part of entry.parts) {
        const side = part.batches.indexOf(hit.object);
        if (side >= 0) {
          const id = part.ids[side][hit.instanceId];
          if (!id) {
            return null;
          }
          if (kind === 'object') {
            return id;
          }
          return kind === 'section' ? this.chunkOfObject(id) : null;
        }
      }
    }
    return null;
  }

  // the chunk (index of the graph's nodes in layout order, as `chunkIndex` gives it) of a loaded object
  private chunkOfObject(id: string): string | null {
    for (const loaded of this.sections.values()) {
      if (loaded.objects.some(o => o.id === id)) {
        return this.chunkIndex(loaded.node);
      }
    }
    return null;
  }

  // The index of a chunk node as the host numbers them (the layout's chunks): set by the host (TailsLab's viewer), the
  // path's number by default ("<...>_<k>")
  chunkIndex = (node: MapGraphNodeType): string | null => {
    const match = /(\d+)$/.exec(node.path);
    return match ? match[1] : null;
  };

  // a drag of an object (its pivot: `position`) or a section (all its objects about its node) shows them moved
  override previewMove(handle: TrackHandleRef): ((position: Point3, rotation: Quaternion | null) => void) | null {
    const objectId = handle.match?.['object'] as string | undefined;
    const sectionIndex = handle.match?.['section'] as number | undefined;
    const objects: WorldObject[] = [];
    for (const loaded of this.sections.values()) {
      if (objectId !== undefined) {
        objects.push(...loaded.objects.filter(o => o.id === objectId));
      } else if (sectionIndex !== undefined && this.chunkIndex(loaded.node) === String(sectionIndex)) {
        objects.push(...loaded.objects);
      }
    }
    if (!objects.length) {
      return null;
    }
    // the handle's place when the drag began: the moves are relative to it
    const start = new Vector3().fromArray(handle.position);
    const startRotation = handle.rotation ? new Quaternion().fromArray(handle.rotation) : new Quaternion();
    return (position, rotation) => {
      const turn = rotation ? rotation.clone().multiply(startRotation.clone().invert()) : new Quaternion();
      const transform = new Matrix4()
        .makeTranslation(position.x, position.y, position.z)
        .multiply(new Matrix4().makeRotationFromQuaternion(turn))
        .multiply(new Matrix4().makeTranslation(-start.x, -start.y, -start.z));
      for (const o of objects) {
        this.overrides.set(o.id, transform.clone().multiply(o.matrix));
      }
      this.dirty = true;
    };
  }

  override dispose() {
    super.dispose();
    clearTimeout(this.requestTimer);
    for (const [key, entry] of this.meshes) {
      this.disposeMesh(key, entry);
    }
    this.skyParts.forEach(p => p.material.dispose());
    this.skyGroup.children.forEach(o => (o as Mesh).geometry?.dispose());
    this.skyController?.dispose();
    this.flareBatches.forEach(batch => batch.entity.batch.dispose());
    this.textures.forEach(t => t.dispose());
    this.frameTextures.forEach(frame => frame.then(t => t.dispose()).catch(() => {}));
    this.reflectionTarget?.dispose();
    this.reflectionBlurTarget?.dispose();
    if (this.reflectionBlur) {
      this.reflectionBlur.material.dispose();
      this.reflectionBlur.scene.children.forEach(o => (o as Mesh).geometry.dispose());
    }
    this.ps2CubeCamera?.renderTarget.dispose();
    this.environmentCamera?.renderTarget.dispose();
    this.reflectionTrigger.children.forEach(o => {
      (o as Mesh).geometry.dispose();
      ((o as Mesh).material as Material).dispose();
    });
  }
}
