import { Entity3d, GgDummy, MapGraph, MapGraphNodeType, Point3 } from '@gg-web-engine/core';
import { ThreeDisplayObjectComponent, ThreeGgWorld } from '@gg-web-engine/three';
import {
  BackSide,
  BufferAttribute,
  BufferGeometry,
  Camera,
  Group,
  Material,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  SphereGeometry,
  Texture,
  Vector2,
  Vector3,
} from 'three';
import { takeUntil } from 'rxjs';
import { EacTrackMapEntity } from './eac-track-map-entity';
import { extraJsonDummyToGgDummy } from './obj-track-chunk-source';
import { BuiltChunk, TrackEntity, TrackMapEntityOptions } from './track-map-entity';
import { meshTextureName, TrackPropEntity, TrackPropsController } from './track-props-controller';
import { onOffSceneOption, TrackSceneOption } from './track-controller';
import {
  NFS6_FOG_SCALE,
  NFS6_PERSISTENT_RENDER_ORDER,
  NFS6_PROPS_RENDER_ORDER,
  NFS6_SKY_RENDER_ORDER,
  nfs6BaseTexture,
  nfs6FogDensity,
  nfs6TrackMaterial,
  nfs6TrackRenderOrder,
  Nfs6TrackShading,
  Nfs6TrackUniforms,
  nfs6UvAttribute,
} from './nfs6-track-shading';

// The fog of a compartment's node of the level's drvpath.ini (`[effectsN]`): the density and sky density as stored,
// the colour RGB 0..255
export interface Nfs6TrackFog {
  density: number;
  sky_density: number;
  color: [number, number, number];
}

// A render method of a mesh file (serializers/misc/nfs6_track.py `write_nfs6_meshes`): its microcode, state group and
// place in the model's draw list, its attributes and triangles in the ".bin" ([byte offset, components], [byte offset,
// count]: `position` float32, `color` uint8 RGBA, `uv<i>` float32 the coordinates of texture i), its textures' files
// ("textures/<name>.png"), a ScrollTexture's scroll per second
export interface Nfs6TrackPart {
  name: string;
  shader: string;
  group: string | null;
  order: number;
  vertices: number;
  buffers: { [attribute: string]: [number, number] };
  indices: [number, number];
  textures: (string | null)[];
  scroll?: [number, number];
}

// A mesh file ("terrain_chunk_<k>.json", "sky.json", "persistent.json"): the box of its positions (the least and
// most x, y, z), a compartment's number and fog (null: not in the level's chain)
export interface Nfs6TrackMeshFile {
  format_version: number;
  box: number[] | null;
  compartment?: number;
  fog?: Nfs6TrackFog | null;
  parts: Nfs6TrackPart[];
}

/** The geometry of a part: its attributes and triangles, views of the mesh file's ".bin" */
export function nfs6PartGeometry(part: Nfs6TrackPart, buffer: ArrayBuffer): BufferGeometry {
  const geometry = new BufferGeometry();
  for (const [name, [offset, size]] of Object.entries(part.buffers)) {
    if (name === 'color') {
      geometry.setAttribute(
        name,
        new BufferAttribute(new Uint8Array(buffer, offset, part.vertices * size), size, true),
      );
    } else {
      const array = new Float32Array(buffer, offset, part.vertices * size);
      geometry.setAttribute(
        name.startsWith('uv') ? nfs6UvAttribute(+name.substring(2)) : name,
        new BufferAttribute(array, size),
      );
    }
  }
  geometry.setIndex(new BufferAttribute(new Uint32Array(buffer, part.indices[0], part.indices[1]), 1));
  geometry.computeBoundingSphere();
  return geometry;
}

// The eye is this far above the sky model's origin (Nfs6Persist_DrawSkyAndTrack 0x4387d0: SKY_EYE_HEIGHT 0x65de10)
export const NFS6_SKY_EYE_HEIGHT = 12.4;

// The compartment chain of a level (race_ground.json `chain`, `floors`): the chunk of each node of drvpath.ini (null:
// none), the edges [x0, y0, x1, y1] of each chunk's floor (compNN.viv, the outline of its quads; viewer axes)
export interface Nfs6ChainFloors {
  chain: (number | null)[];
  floors: { [chunk: string]: number[][] };
}

/** Whether the floor of these outline edges holds the point x, y (even-odd crossings) */
export function nfs6FloorHolds(edges: number[][], x: number, y: number): boolean {
  let inside = false;
  for (const [x0, y0, x1, y1] of edges) {
    if (y0 > y !== y1 > y && x < x0 + ((y - y0) / (y1 - y0)) * (x1 - x0)) {
      inside = !inside;
    }
  }
  return inside;
}

/**
 * The view's node of a chain as NFSHP2.exe moves it (Nfs6Track_CheckViews 0x43a3f0: kept while the floor of its
 * compartment holds the point, else the next or the previous node's holding it); a point in none of them takes the
 * first node in chain order whose floor holds it, the last node stays where none does (node 0 at first, where every
 * race starts)
 */
export function nfs6ChainNode(floors: Nfs6ChainFloors, current: number | null, x: number, y: number): number {
  const count = floors.chain.length;
  const holds = (node: number) => {
    const chunk = floors.chain[node];
    return chunk !== null && !!floors.floors[chunk] && nfs6FloorHolds(floors.floors[chunk], x, y);
  };
  if (current !== null) {
    for (const node of [current, (current + 1) % count, (current - 1 + count) % count]) {
      if (holds(node)) {
        return node;
      }
    }
  }
  for (let node = 0; node < count; node++) {
    if (holds(node)) {
      return node;
    }
  }
  return current ?? 0;
}

/**
 * The chunks NFSHP2.exe draws at a node (Nfs6Track_Draw 0x439810): of the node, the next and the previous one and one
 * more ahead (the game takes it in the view's direction along the chain: here the race's, the next but one)
 */
export function nfs6DrawnChunks(floors: Nfs6ChainFloors, node: number): number[] {
  const count = floors.chain.length;
  const nodes = [node, node + 1, node - 1, node + 2].map(n => ((n % count) + count) % count);
  return [...new Set(nodes.map(n => floors.chain[n]).filter((k): k is number => k !== null))];
}

class Nfs6DrawnChunks extends MapGraph {
  constructor(
    data: MapGraphNodeType,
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

/** The root of `nfs6ChainGraph`: the camera's node and the chunk of its compartment, as last found */
export class Nfs6ChainGraph extends MapGraph {
  node: number | null = null;

  constructor(
    data: MapGraphNodeType,
    readonly floors: Nfs6ChainFloors,
  ) {
    super(data);
  }

  get chunk(): number | null {
    return this.node === null ? null : this.floors.chain[this.node];
  }
}

/**
 * The map graph of an NFS HP2 PC level's chunk nodes loading what the game draws: the camera's node of the chain
 * (`nfs6ChainNode`) and the chunks drawn there (`nfs6DrawnChunks`); `all`: every chunk wherever the camera is (the
 * node still followed, for the fog). The root is chunk 0's node, every chunk node linked to it (`nodes()`)
 */
export function nfs6ChainGraph(nodes: MapGraphNodeType[], floors: Nfs6ChainFloors, all = false): Nfs6ChainGraph {
  const root = new Nfs6ChainGraph(nodes[0] || { path: '', position: { x: 0, y: 0, z: 0 }, loadOptions: {} }, floors);
  const graphs = [root, ...nodes.slice(1).map(n => new MapGraph(n))];
  graphs.slice(1).forEach(g => root.addAdjacent(g));
  const place = (name: string, chunks: number[]) =>
    new Nfs6DrawnChunks(
      { path: name, position: { x: 0, y: 0, z: 0 }, loadOptions: {} },
      chunks.filter(k => graphs[k]).map(k => graphs[k]),
    );
  const everywhere = place(
    'all',
    graphs.map((_, k) => k),
  );
  const places = floors.chain.map((_, node) => place(`node_${node}`, nfs6DrawnChunks(floors, node)));
  root.getNearestDummy = (thisNodes: MapGraph[], cursor: Point3): MapGraph => {
    root.node = floors.chain.length ? nfs6ChainNode(floors, root.node, cursor.x, cursor.y) : null;
    return all || root.node === null ? everywhere : places[root.node];
  };
  return root;
}

const SKY_OPTION = 'sky';
const FOG_OPTION = 'fog';
const DETAIL_OPTION = 'detail';

const fetchOk = async (url: string): Promise<Response> => {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Could not load ${url}: ${response.status}`);
  }
  return response;
};

/**
 * An NFS Hot Pursuit 2 PC level as NFSHP2.exe draws it, of the track viewer's export (serializers/misc/nfs6_track.py):
 * a compartment per chunk ("terrain_chunk_<k>.bin" / ".json", world coordinates), each render method drawn by its
 * microcode (`nfs6TrackMaterial`: shadow maps, blended overlays, scrolling textures, the alpha test and blending of the
 * track states), in the game's draw order (`nfs6TrackRenderOrder`: neighbouring compartments share their border
 * triangles, drawn in a fixed order), with the vertex fog of the camera's node (`nfs6ChainGraph`; else of the
 * compartment whose box holds the camera); the location's sky ("sky", skyg.o) around the camera 12.4 below the eye
 * with the sky's fog over the game's black clear, the persistent model ("persistent", trackg.o) after it; the level's
 * props (levelG.o models,
 * the chunks' dummies) as NamedTexture meshes. "Scene": the game's sky or the viewer's, the fog, the track detail
 * (the states "opaqueLOD", "alpha<n>LOD": drawn at the higher graphics details)
 */
export class Nfs6TrackMapEntity extends EacTrackMapEntity {
  private readonly uniforms: Nfs6TrackUniforms = {
    nfs6Fog: { value: new Vector2(0, 0) },
    nfs6FogColor: { value: new Vector3() },
    nfs6Time: { value: 0 },
  };
  private readonly skyUniforms: Nfs6TrackUniforms = {
    nfs6Fog: { value: new Vector2(0, 0) },
    nfs6FogColor: this.uniforms.nfs6FogColor,
    nfs6Time: this.uniforms.nfs6Time,
  };
  private readonly textures = new Map<string, Promise<Texture | null>>();
  private readonly materials = new Map<string, Material>();
  private readonly skyMaterials = new Map<string, Material>();
  // the mesh file of each loaded chunk, its geometries (the chunk's own; the materials are the map's)
  private readonly chunkFiles = new Map<MapGraphNodeType, Nfs6TrackMeshFile>();
  private readonly chunkGeometries = new Map<MapGraphNodeType, BufferGeometry[]>();
  private readonly modelGeometries: BufferGeometry[] = [];
  private sky: Object3D | null = null;
  // the sky's entity, which shows or hides it (gg-web-engine sets the object's `visible` from it)
  private skyEntity: TrackEntity | null = null;
  private persistent: Object3D | null = null;
  // the game's clear colour (black, every view of NFSHP2.exe) around the camera, drawn first with the game's sky: the
  // track's alpha blended edges are drawn over it before the sky, which their depth then keeps out
  private readonly clear = new Mesh(
    new SphereGeometry(100, 8, 6),
    new MeshBasicMaterial({ color: 0x000000, side: BackSide, depthTest: false, depthWrite: false, fog: false }),
  );
  private fog: Nfs6TrackFog | null = null;
  private skyShown = true;
  private fogShown = true;
  private detailShown = true;

  constructor(mapGraph: MapGraph, options: TrackMapEntityOptions) {
    super(mapGraph, options);
  }

  override onSpawned(world: ThreeGgWorld) {
    super.onSpawned(world);
    this.tick$.pipe(takeUntil(this._onRemoved$)).subscribe(() => (this.uniforms.nfs6Time.value = this.raceTime));
    this.clear.renderOrder = -1e9;
    this.clear.frustumCulled = false;
    // not a mesh of the track: the viewers' shading modes leave it alone
    this.clear.userData['viewModeIgnore'] = true;
    const clear: TrackEntity = new Entity3d({ object3D: new ThreeDisplayObjectComponent(this.clear) });
    (clear.object3D as ThreeDisplayObjectComponent).resourceOwnership = 'none';
    this.addChildren(clear);
    for (const [key, order] of [
      ['sky', NFS6_SKY_RENDER_ORDER],
      ['persistent', NFS6_PERSISTENT_RENDER_ORDER],
    ] as const) {
      this.loadModel3d(key, order).catch(err => console.warn(`Could not load the ${key} model`, err));
    }
  }

  // "<export>/<key>.json" / ".bin": the sky (drawn at the camera, `updateView`) or the persistent model
  private async loadModel3d(key: 'sky' | 'persistent', renderOrder: number) {
    const base = `${this.track.exportPath ?? ''}${key}`;
    const query = this.track.assetQuery ?? '';
    const [file, buffer] = await Promise.all([
      fetchOk(`${base}.json${query}`).then(r => r.json() as Promise<Nfs6TrackMeshFile>),
      fetchOk(`${base}.bin${query}`).then(r => r.arrayBuffer()),
    ]);
    const object = await this.buildMeshes(file, buffer, part => renderOrder + part.order, key === 'sky');
    if (!this.world) {
      return;
    }
    object.traverse(o => o instanceof Mesh && this.modelGeometries.push(o.geometry));
    const entity: TrackEntity = new Entity3d({ object3D: new ThreeDisplayObjectComponent(object) });
    (entity.object3D as ThreeDisplayObjectComponent).resourceOwnership = 'none';
    if (key === 'sky') {
      this.sky = object;
      this.skyEntity = entity;
      entity.visible = this.skyShown;
    } else {
      this.persistent = object;
    }
    this.addChildren(entity);
  }

  // The meshes of a mesh file's parts, each drawn by its microcode
  private async buildMeshes(
    file: Nfs6TrackMeshFile,
    buffer: ArrayBuffer,
    renderOrder: (part: Nfs6TrackPart) => number,
    sky = false,
  ): Promise<Group> {
    const group = new Group();
    const meshes = await Promise.all(
      file.parts.map(async part => {
        const textures = await Promise.all(part.textures.map(name => (name ? this.texture(name) : null)));
        const geometry = nfs6PartGeometry(part, buffer);
        const uv = geometry.getAttribute(nfs6UvAttribute(nfs6BaseTexture(part.shader, part.textures.length)));
        if (uv) {
          geometry.setAttribute('uv', uv);
        }
        const mesh = new Mesh(geometry, this.material({ shader: part.shader, textures, scroll: part.scroll }, sky));
        mesh.name = part.name;
        mesh.renderOrder = renderOrder(part);
        mesh.userData['nfs6Group'] = part.group;
        mesh.visible = this.detailShown || !part.group?.endsWith('LOD');
        return mesh;
      }),
    );
    meshes.forEach(mesh => group.add(mesh));
    return group;
  }

  // A texture of the export's "textures/", loaded once (null: not loaded, drawn white)
  private texture(name: string): Promise<Texture | null> {
    let texture = this.textures.get(name);
    if (!texture) {
      texture = this.textureLoader
        .loadAsync(`${this.texturesPath}/${name}.png`)
        .then(t => {
          this.setupTerrainTexture(t);
          return t;
        })
        .catch(() => {
          console.warn(`Problem with loading terrain material ${name}`);
          return null;
        });
      this.textures.set(name, texture);
    }
    return texture;
  }

  // The material of a shading, shared by the parts having it
  private material(shading: Nfs6TrackShading, sky: boolean): Material {
    const materials = sky ? this.skyMaterials : this.materials;
    const key = JSON.stringify([
      shading.shader,
      shading.textures.map(t => t?.uuid ?? null),
      shading.scroll,
      shading.colors,
    ]);
    let material = materials.get(key);
    if (!material) {
      material = nfs6TrackMaterial(shading, sky ? this.skyUniforms : this.uniforms);
      materials.set(key, material);
    }
    return material;
  }

  // A material of the props (levelG.o, NamedTexture or Mirror meshes of the OBJ export): `colors` of the OBJ
  async propMaterial(textureName: string, colors: 'srgb' | 'none'): Promise<Material> {
    const texture = await this.texture(textureName);
    return this.material({ shader: 'NamedTexture', textures: [texture], colors }, false);
  }

  protected override createPropsController(): TrackPropsController | null {
    return new Nfs6TrackPropsController(this, `${this.track.exportPath ?? ''}props`);
  }

  // The chunk's mesh file, its ".bin" and its props' extra JSON (TailsLab's partial export writes them on request)
  private async loadChunkFiles(
    node: MapGraphNodeType,
  ): Promise<{ file: Nfs6TrackMeshFile; buffer: ArrayBuffer; dummies: GgDummy[]; version: string }> {
    let json = `${node.path}.json`;
    let bin = `${node.path}.bin`;
    let extra: string | null = `${node.path}_extra.json`;
    let version = '';
    if (this.track.chunkFiles) {
      const files = await this.track.chunkFiles(node);
      const listed = files.files ?? [];
      json = listed.find(f => f.endsWith('.json') && !f.endsWith('_extra.json')) ?? json;
      bin = listed.find(f => f.endsWith('.bin')) ?? bin;
      extra = files.extra;
      version = files.version;
    }
    const query = version ? `?v=${version}` : '';
    const [file, buffer] = await Promise.all([
      fetchOk(json + query).then(r => r.json() as Promise<Nfs6TrackMeshFile>),
      fetchOk(bin + query).then(r => r.arrayBuffer()),
    ]);
    let dummies: GgDummy[] = [];
    if (extra) {
      try {
        dummies = ((await (await fetchOk(extra + query)).json()).dummies || []).map(extraJsonDummyToGgDummy);
      } catch (err) {
        if (this.track.chunkFiles) {
          console.warn(`Could not load the dummies of ${node.path}`, err);
        }
      }
    }
    return { file, buffer, dummies, version };
  }

  // the chunk's index: of its node's path "terrain_chunk_<k>"
  private chunkIndex(node: MapGraphNodeType): number {
    return +(/(\d+)$/.exec(node.path)?.[1] ?? 0);
  }

  protected override async buildChunk(node: MapGraphNodeType): Promise<BuiltChunk> {
    const { file, buffer, dummies, version } = await this.loadChunkFiles(node);
    const chunk = this.chunkIndex(node);
    const object = await this.buildMeshes(file, buffer, part => nfs6TrackRenderOrder(part.group, part.order, chunk));
    const props = await this.spawnChunkProps(node, dummies);
    const terrain = new ThreeDisplayObjectComponent(object);
    // the materials are the map's: the chunk's geometries are disposed with it (`disposeChunk`)
    terrain.resourceOwnership = 'none';
    const entity: TrackEntity = new Entity3d({ object3D: terrain });
    return {
      entities: [entity, ...props.map(p => p.entity as TrackEntity)],
      terrain: object,
      lodMeshes: [],
      props,
      dummies,
      version,
      extra: file,
    };
  }

  protected override addChunk(node: MapGraphNodeType, built: BuiltChunk) {
    this.chunkFiles.set(node, built.extra as Nfs6TrackMeshFile);
    const geometries: BufferGeometry[] = [];
    built.terrain.traverse(o => o instanceof Mesh && geometries.push(o.geometry));
    this.chunkGeometries.set(node, geometries);
    super.addChunk(node, built);
  }

  protected override disposeChunk(node: MapGraphNodeType) {
    this.chunkGeometries.get(node)?.forEach(g => g.dispose());
    this.chunkGeometries.delete(node);
    this.chunkFiles.delete(node);
    super.disposeChunk(node);
  }

  override updateView(camera: Camera, viewportHeight: number) {
    const position = camera.getWorldPosition(new Vector3());
    if (this.sky) {
      this.sky.position.set(position.x, position.y, position.z - NFS6_SKY_EYE_HEIGHT);
    }
    this.clear.position.copy(position);
    this.clear.visible = this.skyShown && !!this.sky;
    const fog = this.fogAt(position);
    if (fog) {
      this.fog = fog;
    }
    this.applyFog();
  }

  // The fog of the compartment of the camera's node (`nfs6ChainGraph`), else of the compartment the camera is in: of
  // the loaded chunks with a fog, the nearest centre among those whose box holds the camera's x, y, else the nearest
  // centre
  private fogAt(position: Vector3): Nfs6TrackFog | null {
    const chunk = this.mapGraph instanceof Nfs6ChainGraph ? this.mapGraph.chunk : null;
    if (chunk !== null) {
      for (const [node, file] of this.chunkFiles) {
        if (file.fog && this.chunkIndex(node) === chunk) {
          return file.fog;
        }
      }
    }
    let best: Nfs6TrackFog | null = null;
    let bestHolds = false;
    let bestDistance = Infinity;
    for (const file of this.chunkFiles.values()) {
      const box = file.box;
      if (!file.fog || !box) {
        continue;
      }
      const holds = position.x >= box[0] && position.x <= box[3] && position.y >= box[1] && position.y <= box[4];
      const distance = Math.hypot((box[0] + box[3]) / 2 - position.x, (box[1] + box[4]) / 2 - position.y);
      if ((holds && !bestHolds) || (holds === bestHolds && distance < bestDistance)) {
        best = file.fog;
        bestHolds = holds;
        bestDistance = distance;
      }
    }
    return best;
  }

  private applyFog() {
    const fog = this.fog;
    const shown = this.fogShown && !!fog ? 1 : 0;
    this.uniforms.nfs6Fog.value.set(fog ? NFS6_FOG_SCALE * nfs6FogDensity(fog, false) : 0, shown);
    this.skyUniforms.nfs6Fog.value.set(fog ? NFS6_FOG_SCALE * nfs6FogDensity(fog, true) : 0, shown);
    if (fog) {
      this.uniforms.nfs6FogColor.value.set(fog.color[0] / 255, fog.color[1] / 255, fog.color[2] / 255);
    }
  }

  override sceneOptions(): TrackSceneOption[] {
    return [
      {
        key: SKY_OPTION,
        title: 'Sky',
        tooltip:
          "The game's: the location's sky model (persist.viv skyg.o) around the camera, 12.4 m below the eye, " +
          "with the sky's fog (Nfs6Persist_DrawSkyAndTrack 0x4387d0); the viewer's: its own sky alone",
        choices: [
          { value: 'game', label: "The game's" },
          { value: 'viewer', label: "The viewer's" },
        ],
        value: this.skyShown ? 'game' : 'viewer',
      },
      onOffSceneOption(
        FOG_OPTION,
        'Fog',
        'The vertex fog of the game (Nfs6Fog_Apply 0x436640): 2^-(1.2011 x density x the eye depth), the density of ' +
          "the drvpath.ini node of the compartment the camera is in (SunFogDensity x 0.01; the sky's SunFogSkyDensity " +
          'x SunFogDensity x 0.04), blended towards its colour',
        this.fogShown,
      ),
      {
        key: DETAIL_OPTION,
        title: 'Track detail',
        tooltip:
          'High: the compartments\' "opaqueLOD" and "alpha<n>LOD" states drawn too, as the game does at its higher ' +
          'graphics details (0x437870 / 0x437980); low: without them',
        choices: [
          { value: 'high', label: 'High' },
          { value: 'low', label: 'Low' },
        ],
        value: this.detailShown ? 'high' : 'low',
      },
    ];
  }

  override setSceneOption(key: string, value: string) {
    if (key === SKY_OPTION) {
      this.skyShown = value === 'game';
      if (this.skyEntity) {
        this.skyEntity.visible = this.skyShown;
      }
    } else if (key === FOG_OPTION) {
      this.fogShown = value === 'on';
      this.applyFog();
    } else if (key === DETAIL_OPTION) {
      this.detailShown = value === 'high';
      for (const object of [...this.terrainObjects(), ...(this.persistent ? [this.persistent] : [])]) {
        object.traverse(o => {
          if (o instanceof Mesh && (o.userData['nfs6Group'] as string | null)?.endsWith('LOD')) {
            o.visible = this.detailShown;
          }
        });
      }
    }
  }

  override dispose() {
    super.dispose();
    for (const material of [...this.materials.values(), ...this.skyMaterials.values()]) {
      material.dispose();
    }
    this.modelGeometries.forEach(g => g.dispose());
    this.clear.geometry.dispose();
    (this.clear.material as Material).dispose();
    for (const texture of this.textures.values()) {
      texture.then(t => t?.dispose()).catch(() => {});
    }
  }
}

/**
 * The props of an NFS HP2 PC level (levelG.o models, `TrackPropsController`): drawn as the game's NamedTexture
 * meshes with their vertex colours (`Nfs6TrackMapEntity.propMaterial`), between the compartments' passes
 */
export class Nfs6TrackPropsController extends TrackPropsController {
  constructor(
    private readonly map: Nfs6TrackMapEntity,
    propsPath: string,
  ) {
    super(map, propsPath);
  }

  // each mesh shown once its material is made; its texture read with the OBJ's coordinates
  protected override applyTerrainMaterials(object: Object3D) {
    object.traverse(o => {
      if (o instanceof Mesh) {
        const mesh = o;
        mesh.visible = false;
        mesh.renderOrder = NFS6_PROPS_RENDER_ORDER;
        const uv = mesh.geometry.getAttribute('uv');
        if (uv && !mesh.geometry.getAttribute(nfs6UvAttribute(0))) {
          mesh.geometry.setAttribute(nfs6UvAttribute(0), uv);
        }
        const colors = mesh.geometry.getAttribute('color') ? 'srgb' : 'none';
        this.map
          .propMaterial(meshTextureName(mesh), colors)
          .then(material => {
            mesh.material = material;
            mesh.visible = true;
          })
          .catch(() => {});
      }
    });
  }

  // the materials are the map's, the geometries the loaded model's (shared by its copies)
  protected override createEntity(object: Object3D, dummy: GgDummy, chunkPosition: Point3): TrackPropEntity {
    const entity = super.createEntity(object, dummy, chunkPosition);
    (entity.object3D as ThreeDisplayObjectComponent).resourceOwnership = 'none';
    return entity;
  }
}
