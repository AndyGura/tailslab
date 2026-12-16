import {
  Entity3d,
  GgDummy,
  LoadResultWithProps,
  MapGraph,
  MapGraph3dEntity,
  MapGraphNodeType,
  Pnt3,
  Point3,
} from '@gg-web-engine/core';
import { BehaviorSubject, distinctUntilChanged, Observable, Subject, takeUntil } from 'rxjs';
import {
  Camera,
  DoubleSide,
  Intersection,
  Material,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  Quaternion,
  RepeatWrapping,
  SphereGeometry,
  Texture,
  LoadingManager,
} from 'three';
import { ThreeDisplayObjectComponent, ThreeGgWorld, ThreeTypeDoc } from '@gg-web-engine/three';
import { AssetTextureLoader } from './asset-texture-loader';
import { setupNfs1Texture } from './nfs1-model-utils';
import { TextureAnimation, TextureAnimationFrames } from './texture-animation';
import { meshTextureName, TrackProp, TrackPropsAssets, TrackPropsController } from './track-props-controller';
import type { TrackChunkFiles } from './obj-track-chunk-source';
import { TrackController, TrackLightSource, TrackSceneOption, TrackSoundSource } from './track-controller';
import { SceneSun } from './scene-sky';

// The entities of a track: three.js objects in a gg-web-engine world
export type TrackEntity = Entity3d<ThreeTypeDoc>;

// A terrain chunk as its source loads it: its object (at the chunk's own coordinates: the entity puts it at its node's
// position), its dummies (props, lights...: gg-web-engine meta dummies, positions relative to the chunk) and the
// version of its files (changes when they are written again)
export interface TrackChunk {
  object: Object3D;
  dummies: GgDummy[];
  version: string;
}

// Where the chunks of a track come from, in which format: OBJ files of the converter (TailsLab's editor, written as the
// map asks for them: `ObjTrackChunkSource`), GLB blocks of its gg-web-engine export (nfs-web). Models and scenes of the
// export are in the same format
export interface TrackChunkSource {
  loadChunk(node: MapGraphNodeType): Promise<TrackChunk>;
  // A prop model exported into a folder (`TrackPropsAssets.loadModel`): a new copy, null if it cannot be loaded
  loadModel(dir: string, withMaterials: boolean): Promise<Object3D | null>;
  // A scene of the export (the race objects of a direction), at its own coordinates; `version` as a chunk's
  loadScene(path: string, version?: string): Promise<Object3D>;
  // Where the UVs of its meshes start in an image: its bottom row, as OBJ (the default: the textures the map draws on
  // them flipped, three's `flipY`), or its top row, as glTF ('top': GLB blocks)
  readonly uvOrigin?: 'top' | 'bottom';
  // How many times their export size its chunks are drawn (1, the default: as exported; nfs-web's NFS4 tracks in the
  // game's units): NFS2..NFS4 tracks take their fog's density per drawn unit
  readonly scale?: number;
}

// The objects a game draws in races of one direction only (NFS Hot Pursuit 2 PS2: barriers, start lines), a scene of
// the track export next to the chunks: "<path>" at `position` (viewer coordinates, Z up); `version` changes when the
// scene is written again (a part of its URL, so that the browser does not serve the old one)
export interface TrackRaceObjects {
  direction: string;
  path: string;
  position: Point3;
  version?: string;
}

// The race object scenes of "race_objects.json" written by the track serializer: `{<direction>: {x, y, z} | null}`
// (the pivot in game coordinates, Y up) for the scenes "<location>race_objects_<direction>"
export function raceObjectScenes(layout: any, location: string): TrackRaceObjects[] {
  return Object.entries(layout || {})
    .filter(([, scene]: [string, any]) => scene && typeof scene === 'object' && typeof scene.x === 'number')
    .map(([direction, scene]: [string, any]) => ({
      direction,
      path: `${location}race_objects_${direction}`,
      position: { x: scene.x, y: scene.z, z: scene.y },
    }));
}

// Level of detail of a terrain mesh exported with `maps__save_all_lods`: "block_3_lod1__TEX" (NFS2-NFS4),
// "terrain_chunk_2_5_lod1_TEX" (NFS5); null for a mesh drawn at every level (objects, tracks without levels)
export function meshLod(mesh: Object3D): number | null {
  const match = /_lod(\d+)_/i.exec(mesh.userData['name'] || mesh.name);
  return match ? +match[1] : null;
}

// The game's vertex shading in a terrain material (the vertex colours, which three.js' loaders decode from sRGB: turned
// back into the game's values): NFS3 / NFS4 draw texel x colour (Direct3D modulate) on 8-bit values, in three's linear
// space texel x pow(colour, 2.2)
export const TRACK_VERTEX_SHADING_FRAGMENT = `
#if defined( USE_COLOR ) || defined( USE_COLOR_ALPHA )
	diffuseColor.rgb *= pow( sRGBTransferOETF( vec4( vColor.rgb, 1.0 ) ).rgb, vec3( 2.2 ) );
#endif
`;

// A copy of a terrain material drawing the vertex shading (`TRACK_VERTEX_SHADING_FRAGMENT`)
export function vertexShadingMaterial(material: MeshBasicMaterial): MeshBasicMaterial {
  const shaded = material.clone();
  shaded.vertexColors = true;
  shaded.onBeforeCompile = shader => {
    shader.fragmentShader = shader.fragmentShader.replace('#include <color_fragment>', TRACK_VERTEX_SHADING_FRAGMENT);
  };
  shaded.customProgramCacheKey = () => 'track-vertex-shading';
  return shaded;
}

// A loading manager adding `query` to the URLs of the images it loads (`TrackMapEntityOptions.assetQuery`)
export function textureQueryManager(query: string): LoadingManager {
  const manager = new LoadingManager();
  manager.setURLModifier(url => (/\.(png|jpe?g|bmp|tga)$/i.test(url) ? url + query : url));
  return manager;
}

export interface TrackMapEntityOptions {
  // the chunks' files and their format
  source: TrackChunkSource;
  // folder of the terrain textures "<name>.png", null: placeholder textures; then `extraTexturesPath` is looked in
  // (textures the track serializer adds to the archive's: the NFS2 road lines)
  texturesPath: string | null;
  // a query added to the URLs of the textures and model files: written again (a texture or model edited in its file's
  // tab), and the browser keeps what it loaded by URL
  assetQuery?: string;
  extraTexturesPath?: string | null;
  // folder of the track export: its "props/" (NFS2-NFS4 prop models)
  exportPath?: string;
  // the texture standing in for one that cannot be loaded
  placeholderTexturePath?: string;
  // graph hops around the loader cursor loaded (default 40)
  loadDepth?: number;
  // alpha test of the terrain materials (textures with alpha masks: foliage, fences)
  alphaTest?: number;
  // meshes with vertex colours draw them as the game (`vertexShadingMaterial`: NFS3 / NFS4)
  vertexShading?: boolean;
  // the terrain textures' wrapping and orientation (default: repeat both ways, `setupNfs1Texture`)
  setupTexture?: (texture: Texture) => void;
  // the animated terrain textures by name: their frames are shown by the time (frames loaded from `texturesPath`)
  textureAnimations?: Promise<{ [texture: string]: TextureAnimation }>;
  // the level of detail drawn (default 0), and the levels found in the loaded chunks
  lod$?: BehaviorSubject<number>;
  lodLevels$?: BehaviorSubject<number[]>;
  // the race objects of each direction, those of `raceDirection$` shown (`TrackController.raceDirection`)
  raceObjects?: TrackRaceObjects[];
  raceDirection$?: BehaviorSubject<string>;
  // the start light stage (`TrackController.startStage`: NFS4's start lights)
  startStage$?: BehaviorSubject<number>;
  // props reported unknown (a file of them missing) are hidden while it is true
  hideUnknown$?: Observable<boolean>;
  // graph hops past `loadDepth` a chunk stays loaded (default 2)
  inertia?: number;
  // the files of a chunk written when the map asks for them (TailsLab's partial export), and other files of the export
  // written on request (`asset`: what, `options`: which): for an entity reading other files than OBJ chunks
  chunkFiles?: (node: MapGraphNodeType) => Promise<TrackChunkFiles>;
  exportAssets?: (asset: string, options: { [key: string]: any }) => Promise<string[]>;
}

// A loaded chunk, made before it is added to the map (a reload makes the new one before the old one goes); `extra`:
// what a game's entity read of it besides
export interface BuiltChunk {
  entities: TrackEntity[];
  terrain: Object3D;
  lodMeshes: Mesh[];
  props: TrackProp[];
  dummies: GgDummy[];
  version: string;
  extra?: unknown;
}

// A spatial edit handle the viewer moves (TailsLab's track editor): its `match` names what draws it; its position and
// rotation (viewer coordinates, a quaternion [x, y, z, w]) when the drag began
export interface TrackHandleRef {
  id: string;
  match?: { [key: string]: any };
  position: number[];
  rotation?: number[] | null;
}

// A dummy of a loaded chunk (`TrackMapEntity.loadedDummies`): its chunk, the dummy, its position in the world
export interface TrackChunkDummy {
  node: MapGraphNodeType;
  dummy: GgDummy;
  position: Point3;
}

/**
 * A track streamed in chunks along gg-web-engine's map graph (`MapGraph3dEntity`): the chunks around the loader cursor
 * are loaded from the `TrackChunkSource` (the files' format), textured with the terrain textures "<name>.png" (meshes
 * named "<name>_<texture>"), their props spawned from their dummies by the game's props controller
 * (`createPropsController`, this entity being its `TrackPropsAssets`). The games' track entities extend it with what
 * they draw otherwise (`TnfsTrackMapEntity`...); TailsLab's track editor and nfs-web use the same ones. A chunk can be
 * loaded again (`reloadChunk`: its files were written again after an edit), the old one shown until the new one is
 * ready. What a race drives on it is `TrackController` (the race time of every animation, the race direction, the start
 * lights, the lights and sounds of the loaded chunks)
 */
export class TrackMapEntity extends MapGraph3dEntity<ThreeTypeDoc> implements TrackPropsAssets, TrackController {
  raceTime = 0;
  timeScale = 1;
  private _sceneLighting: SceneSun | null = null;
  protected readonly raceDirection$: BehaviorSubject<string>;
  protected readonly startStage$: BehaviorSubject<number>;
  public readonly textureLoader = new AssetTextureLoader();
  private readonly terrainMaterials: { [key: string]: MeshBasicMaterial } = {};
  // The same drawing the vertex shading (`vertexShadingMaterial`), for meshes with vertex colours
  private readonly shadedTerrainMaterials: { [key: string]: MeshBasicMaterial } = {};
  // The terrain textures loaded for them (the placeholders apart), disposed with the map
  private readonly terrainTextures = new Set<Texture>();
  private propsController: TrackPropsController | null = null;
  // the level of detail drawn and the levels found (`TrackMapEntityOptions.lod$` / `lodLevels$`, made here when the
  // host passes none)
  readonly lod$: BehaviorSubject<number>;
  readonly lodLevels$: BehaviorSubject<number[]>;
  // Terrain meshes with a level of detail, terrain object, props and files version of each loaded chunk
  private readonly lodMeshes = new Map<MapGraphNodeType, Mesh[]>();
  private readonly terrains = new Map<MapGraphNodeType, Object3D>();
  private readonly props = new Map<MapGraphNodeType, TrackProp[]>();
  // the dummy types whose props are hidden (`setPropTypeShown`)
  private readonly hiddenPropTypes = new Set<string>();
  private readonly dummies = new Map<MapGraphNodeType, GgDummy[]>();
  private readonly versions = new Map<MapGraphNodeType, string>();
  private readonly reloads = new Map<MapGraphNodeType, number>();
  // Chunks whose files could not be loaded (or written: TailsLab's partial export), loaded again by `retryFailedChunks`
  // while the camera loads them
  private readonly failedChunks = new Set<MapGraphNodeType>();
  // The race object scenes by direction, once loaded; the scenes asked for last (`reloadRaceObjects`)
  private readonly raceObjectEntities = new Map<string, TrackEntity>();
  private raceObjectScenes: TrackRaceObjects[] = [];
  // A chunk was loaded, reloaded or unloaded
  readonly chunksChanged$ = new Subject<MapGraphNodeType>();
  // The animated terrain textures and their frames, made once the texture is loaded
  private textureAnimations: { [matId: string]: TextureAnimation } = {};
  private readonly animationFrames: { [matId: string]: TextureAnimationFrames } = {};
  readonly unknownEntities = new Set<TrackEntity>();
  private hideUnknown = false;

  constructor(
    mapGraph: MapGraph,
    public readonly track: TrackMapEntityOptions,
  ) {
    super(mapGraph, { loadDepth: track.loadDepth ?? 40, inertia: track.inertia ?? 2 });
    this.lod$ = track.lod$ ?? new BehaviorSubject(0);
    this.lodLevels$ = track.lodLevels$ ?? new BehaviorSubject<number[]>([]);
    this.raceDirection$ = track.raceDirection$ ?? new BehaviorSubject('forward');
    this.startStage$ = track.startStage$ ?? new BehaviorSubject(0);
    if (track.assetQuery) {
      this.textureLoader.query = track.assetQuery;
    }
  }

  get sceneLighting(): SceneSun | null {
    return this._sceneLighting;
  }

  // three's `flipY` of the textures drawn on the source's meshes, as their UVs start (`TrackChunkSource.uvOrigin`)
  protected get terrainTextureFlipY(): boolean {
    return this.track.source.uvOrigin !== 'top';
  }

  // How many times their export size the source's chunks are drawn (`TrackChunkSource.scale`)
  protected get chunkScale(): number {
    return this.track.source.scale || 1;
  }

  set sceneLighting(sun: SceneSun | null) {
    this._sceneLighting = sun;
    this.applySceneLighting(sun);
  }

  // A track lit by the scene's sun takes it here; the others draw their own baked light
  protected applySceneLighting(_sun: SceneSun | null) {}

  get raceDirection(): string {
    return this.raceDirection$.value;
  }

  set raceDirection(direction: string) {
    this.raceDirection$.next(direction);
  }

  get startStage(): number {
    return this.startStage$.value;
  }

  set startStage(stage: number) {
    this.startStage$.next(stage);
  }

  // The time the props' animations are drawn at (`TrackPropsAssets`): the race time
  animationTime(): number {
    return this.raceTime;
  }

  // The light dummies of the loaded chunks (NFS3 / NFS4 glows; NFS5's flares, `Nfs5TrackMapEntity.lights`)
  lights(): TrackLightSource[] {
    return this.loadedDummies('light').map(({ dummy, position }) => ({
      position,
      ref: `${dummy['light_ref'] ?? dummy.name}`,
    }));
  }

  // The sound dummies of the loaded chunks (NFS5's audio scene, `Nfs5TrackMapEntity.sounds`)
  sounds(): TrackSoundSource[] {
    return this.loadedDummies('sound').map(({ dummy, position }) => ({
      position,
      ref: `${dummy['sound_ref'] ?? dummy.name}`,
    }));
  }

  // no drawing choices of its own (a Black Box world's sky time: `BlackBoxWorldMapEntity`); `sceneOptionsChanged$`
  // once spawned and when they change (a world's sky known once its layout is read)
  readonly sceneOptionsChanged$ = new Subject<void>();

  sceneOptions(): TrackSceneOption[] {
    return [];
  }

  setSceneOption(key: string, value: string) {}

  // folder of the terrain textures, null for placeholders
  get texturesPath(): string | null {
    return this.track.texturesPath;
  }

  // The game's props controller (none: the chunks' dummies are not drawn)
  protected createPropsController(): TrackPropsController | null {
    return null;
  }

  // The wrapping and orientation of a terrain texture
  protected setupTerrainTexture(texture: Texture) {
    texture.flipY = this.terrainTextureFlipY;
    if (this.track.setupTexture) {
      this.track.setupTexture(texture);
      return;
    }
    texture.wrapS = RepeatWrapping;
    texture.wrapT = RepeatWrapping;
    setupNfs1Texture(texture);
  }

  override onSpawned(world: ThreeGgWorld) {
    super.onSpawned(world);
    this.propsController = this.createPropsController();
    this.track.hideUnknown$?.pipe(distinctUntilChanged(), takeUntil(this._onRemoved$)).subscribe(hide => {
      this.hideUnknown = hide;
      for (const e of this.unknownEntities) {
        e.visible = !hide;
      }
    });
    this.lod$.pipe(distinctUntilChanged(), takeUntil(this._onRemoved$)).subscribe(lod => {
      for (const meshes of this.lodMeshes.values()) {
        for (const mesh of meshes) {
          mesh.visible = meshLod(mesh) === lod;
        }
      }
    });
    this.raceDirection$.pipe(distinctUntilChanged(), takeUntil(this._onRemoved$)).subscribe(direction => {
      for (const [entityDirection, entity] of this.raceObjectEntities) {
        entity.visible = entityDirection === direction;
      }
    });
    this.reloadRaceObjects(this.track.raceObjects || []);
    this.track.textureAnimations
      ?.then(animations => (this.textureAnimations = animations))
      .catch(err => console.warn('Could not load the texture animations', err));
    this.tick$.pipe(takeUntil(this._onRemoved$)).subscribe(([, delta]) => {
      this.raceTime += (delta / 1000) * this.timeScale;
      this.animateTextures(this.raceTime);
    });
    // the options of a track known from the start (NFS3 / NFS4 light glows, NFS HP2 PC's sky and fog)
    this.sceneOptionsChanged$.next();
  }

  // The frame of every animated terrain texture at `time` seconds, on its materials
  private animateTextures(time: number) {
    for (const [matId, animation] of Object.entries(this.textureAnimations)) {
      const material = this.terrainMaterials[matId];
      if (!material?.map) {
        continue;
      }
      const frames = (this.animationFrames[matId] ||= new TextureAnimationFrames(material.map, animation, name =>
        this.textureLoader.loadAsync(`${this.texturesPath}/${name}.png`),
      ));
      const frame = frames.at(time);
      if (frame) {
        for (const m of [material, this.shadedTerrainMaterials[matId]]) {
          if (m) {
            m.map = frame;
          }
        }
      }
    }
  }

  // The race objects drawn instead of those loaded (the export wrote them again: TailsLab's track editor reversed the
  // race, its barriers and start lines now drawn in the other direction)
  reloadRaceObjects(scenes: TrackRaceObjects[]) {
    this.removeChildren([...this.raceObjectEntities.values()], true);
    this.raceObjectEntities.clear();
    this.raceObjectScenes = scenes;
    for (const scene of scenes) {
      this.loadRaceObjects(scene).catch(err => console.warn(`Could not load ${scene.path}`, err));
    }
  }

  // A race direction's objects: one scene for the whole track, textured as the chunks
  private async loadRaceObjects(scene: TrackRaceObjects) {
    const object = await this.track.source.loadScene(scene.path, scene.version);
    if (!this.world || !this.raceObjectScenes.includes(scene)) {
      // the map was removed meanwhile, or other scenes asked for
      return;
    }
    object.position.set(scene.position.x, scene.position.y, scene.position.z);
    object.traverse((child: any) => {
      if (child instanceof Mesh) {
        child.material = this.getTerrainMaterial(meshTextureName(child), this.drawsVertexShading(child));
      }
    });
    const entity: TrackEntity = new Entity3d({ object3D: new ThreeDisplayObjectComponent(object) });
    this.raceObjectEntities.set(scene.direction, entity);
    this.addChildren(entity);
    entity.visible = this.raceDirection$.value === scene.direction;
  }

  // The props of a dummy type (an effect the props controller spawns: NFS3 / NFS4 light glows, NFS5 flares) drawn or
  // not, in the loaded chunks and those loaded later
  protected setPropTypeShown(type: string, shown: boolean) {
    if (shown) {
      this.hiddenPropTypes.delete(type);
    } else {
      this.hiddenPropTypes.add(type);
    }
    for (const props of this.props.values()) {
      for (const prop of props) {
        if (prop.dummy.type === type) {
          (prop.entity as TrackEntity).visible = shown;
        }
      }
    }
  }

  protected isPropTypeShown(type: string): boolean {
    return !this.hiddenPropTypes.has(type);
  }

  // Marks an entity as "unknown" (a prop whose model or texture could not be loaded): hidden with `hideUnknown$`
  markUnknown(entity: TrackEntity) {
    this.unknownEntities.add(entity);
    entity.visible = !this.hideUnknown;
  }

  private placeholderPromise: Promise<Texture> | null = null;
  private terrainPlaceholderPromise: Promise<Texture> | null = null;

  private getPlaceholderTexture(): Promise<Texture> {
    return (this.placeholderPromise ??= this.textureLoader.loadAsync(
      this.track.placeholderTexturePath ?? 'assets/placeholder_texture.png',
    ));
  }

  private getPlaceholderTerrainTexture(): Promise<Texture> {
    return (this.terrainPlaceholderPromise ??= this.getPlaceholderTexture().then(texture => {
      const copy = texture.clone();
      this.setupTerrainTexture(copy);
      copy.needsUpdate = true;
      return copy;
    }));
  }

  // the chunks being built by `loadChunk`: the map asks for a node again while its build runs (the camera moved back
  // and forth), which waits for that build instead of making a second one
  private readonly building = new Map<MapGraphNodeType, Promise<BuiltChunk>>();

  // A chunk that fails to load is left out (the map asks for it again when the cursor reaches another node), not the
  // other chunks loaded with it
  protected override async loadChunk(
    node: MapGraphNodeType,
  ): Promise<[TrackEntity[], LoadResultWithProps<ThreeTypeDoc>]> {
    const running = this.building.get(node);
    if (running) {
      await running.catch(() => null);
      return [[], null!];
    }
    const build = this.buildChunk(node);
    this.building.set(node, build);
    let built: BuiltChunk;
    try {
      built = await build;
    } catch (err) {
      this.failedChunks.add(node);
      console.warn(`Could not load the chunk ${node.path}`, err);
      return [[], null!];
    } finally {
      this.building.delete(node);
    }
    this.failedChunks.delete(node);
    if (this.loaded.has(node)) {
      this.discardBuilt(built);
      return [[], null!];
    }
    this.addChunk(node, built);
    return [built.entities, null!];
  }

  // A chunk built but not added (another build of its node was added first): its entities and geometries freed (the
  // materials are the map's)
  protected discardBuilt(built: BuiltChunk) {
    built.terrain.traverse(o => o instanceof Mesh && o.geometry.dispose());
    built.entities.forEach(entity => entity.dispose());
  }

  // Loads the chunks whose loading failed again (their files may be written now: after an edit fixing the data), those
  // the camera loads (within `loadDepth` of its nearest node); the others are forgotten, the map asks for them again
  // when the camera comes back to them
  async retryFailedChunks() {
    const near = new Set([...(this.nearestDummy?.walkRead(this.options.loadDepth) ?? [])].map(node => node.data));
    for (const node of this.failedChunks) {
      if (!near.has(node)) {
        this.failedChunks.delete(node);
      }
    }
    await Promise.all([...this.failedChunks].filter(node => !this.loaded.has(node)).map(node => this.loadChunk(node)));
  }

  // Loads the chunk's files again (written again after an edit), if it is loaded. The old version stays shown until
  // the new one is ready
  async reloadChunk(node: MapGraphNodeType) {
    if (!this.loaded.has(node)) {
      return;
    }
    const reload = (this.reloads.get(node) || 0) + 1;
    this.reloads.set(node, reload);
    const built = await this.buildChunk(node);
    if (this.reloads.get(node) !== reload || !this.loaded.has(node)) {
      this.discardBuilt(built);
      return;
    }
    this.disposeChunk(node);
    this.addChunk(node, built);
  }

  // Loaded chunk nodes and the version of their files
  get loadedChunks(): Map<MapGraphNodeType, string> {
    return new Map(this.versions);
  }

  // Terrain objects of the loaded chunks
  terrainObjects(): Object3D[] {
    return [...this.terrains.values()];
  }

  terrainObject(node: MapGraphNodeType): Object3D | null {
    return this.terrains.get(node) || null;
  }

  // The dummies of the loaded chunks (of a `type`: the lights, sound sources... a game's controller handles), placed in
  // the world
  loadedDummies(type?: string): TrackChunkDummy[] {
    const found: TrackChunkDummy[] = [];
    for (const [node, dummies] of this.dummies) {
      for (const dummy of dummies) {
        if (type === undefined || dummy.type === type) {
          found.push({ node, dummy, position: Pnt3.add(node.position, dummy.position) });
        }
      }
    }
    return found;
  }

  // Loaded props whose dummy has these property values
  findProps(match: { [key: string]: any }): TrackProp[] {
    const found: TrackProp[] = [];
    for (const props of this.props.values()) {
      for (const prop of props) {
        if (Object.entries(match).every(([key, value]) => prop.dummy[key] === value)) {
          found.push(prop);
        }
      }
    }
    return found;
  }

  // The camera drawing the map and the height of its view in pixels, every frame: an entity choosing what it draws by
  // it (the levels of detail of NFSMW's objects) reads them
  updateView(camera: Camera, viewportHeight: number) {}

  // The handle of an edit kind drawn where a ray hit the map (`hit` of a raycast of `terrainObjects`), null for none:
  // the objects an entity draws itself are picked by it
  handleAt(hit: Intersection, kind: string): string | null {
    return null;
  }

  // A drag of a handle drawn by the entity itself: a function placing what draws it at the handle's position and
  // rotation (viewer coordinates) until its chunk is loaded again, null for one the entity does not draw
  previewMove(handle: TrackHandleRef): ((position: Point3, rotation: Quaternion | null) => void) | null {
    return null;
  }

  protected async buildChunk(node: MapGraphNodeType): Promise<BuiltChunk> {
    const chunk = await this.track.source.loadChunk(node);
    const object = chunk.object;
    object.position.set(node.position.x, node.position.y, node.position.z);
    const lodMeshes: Mesh[] = [];
    object.traverse((child: any) => {
      if (child instanceof Mesh) {
        child.material = this.getTerrainMaterial(meshTextureName(child), this.drawsVertexShading(child));
        const lod = meshLod(child);
        if (lod !== null) {
          lodMeshes.push(child);
          child.visible = lod === this.lod$.value;
        }
      }
    });
    const props = await this.spawnChunkProps(node, chunk.dummies);
    const entity: TrackEntity = new Entity3d({ object3D: new ThreeDisplayObjectComponent(object) });
    return {
      entities: [entity, ...props.map(p => p.entity as TrackEntity)],
      terrain: object,
      lodMeshes,
      props,
      dummies: chunk.dummies,
      version: chunk.version,
    };
  }

  protected addChunk(node: MapGraphNodeType, built: BuiltChunk) {
    const levels = new Set(this.lodLevels$.value);
    for (const mesh of built.lodMeshes) {
      levels.add(meshLod(mesh)!);
      mesh.visible = meshLod(mesh) === this.lod$.value;
    }
    if (levels.size !== this.lodLevels$.value.length) {
      this.lodLevels$.next([...levels].sort((a, b) => a - b));
    }
    this.lodMeshes.set(node, built.lodMeshes);
    this.terrains.set(node, built.terrain);
    this.props.set(node, built.props);
    this.dummies.set(node, built.dummies);
    this.versions.set(node, built.version);
    for (const prop of built.props) {
      if (prop.isUnknown) {
        this.markUnknown(prop.entity as TrackEntity);
      }
      if (this.hiddenPropTypes.has(prop.dummy.type)) {
        (prop.entity as TrackEntity).visible = false;
      }
    }
    const [terrain, ...props] = built.entities;
    this.addChildren(terrain, ...props);
    this.loaded.set(node, built.entities);
    this.chunksChanged$.next(node);
  }

  protected async spawnChunkProps(node: MapGraphNodeType, dummies: GgDummy[]): Promise<TrackProp[]> {
    if (!this.propsController || !dummies.length) {
      return [];
    }
    const props = await this.propsController.spawnChunkProps(dummies, node.position);
    // the controller gives the meshes the terrain materials without the vertex shading
    for (const prop of props) {
      prop.entity.object3D?.nativeMesh.traverse(o => {
        if (o instanceof Mesh && this.drawsVertexShading(o)) {
          o.material = this.getTerrainMaterial(meshTextureName(o), true);
        }
      });
    }
    return props;
  }

  // The track draws vertex shading and the mesh has vertex colours
  private drawsVertexShading(mesh: Mesh): boolean {
    return !!this.track.vertexShading && !!mesh.geometry.getAttribute('color');
  }

  // `TrackPropsAssets`: models of the source's format
  loadModel(dir: string, withMaterials: boolean): Promise<Object3D | null> {
    return this.track.source.loadModel(dir, withMaterials);
  }

  async loadTexture(path: string): Promise<Texture | null> {
    return this.textureLoader.loadAsync(path).catch(() => null);
  }

  placeholderModel(): Object3D {
    const material = new MeshBasicMaterial();
    this.getPlaceholderTexture().then(texture => {
      material.map = texture;
      material.needsUpdate = true;
    });
    return new Mesh(new SphereGeometry(5), material);
  }

  placeholderTexture(): Promise<Texture> {
    return this.getPlaceholderTexture();
  }

  // The map and what it made for its chunks: the props' images, the terrain materials, their textures and animation
  // frames, the placeholders
  override dispose() {
    super.dispose();
    this.propsController?.dispose();
    for (const material of [...Object.values(this.terrainMaterials), ...Object.values(this.shadedTerrainMaterials)]) {
      material.dispose();
    }
    Object.values(this.animationFrames).forEach(frames => frames.dispose());
    this.terrainTextures.forEach(texture => texture.dispose());
    for (const placeholder of [this.placeholderPromise, this.terrainPlaceholderPromise]) {
      placeholder?.then(texture => texture.dispose()).catch(() => {});
    }
  }

  protected override disposeChunk(node: MapGraphNodeType) {
    const wasLoaded = this.loaded.has(node);
    this.lodMeshes.delete(node);
    this.terrains.delete(node);
    this.props.delete(node);
    this.dummies.delete(node);
    this.versions.delete(node);
    for (const c of this.loaded.get(node) || []) {
      this.unknownEntities.delete(c as TrackEntity);
    }
    super.disposeChunk(node);
    if (wasLoaded) {
      this.chunksChanged$.next(node);
    }
  }

  // The material of a terrain texture; `vertexShading`: the one drawing the vertex colours as the game does. An
  // animated texture's own material `<texture>@<animation>` (one texture drawn with several animations: NFS3) shows
  // `<texture>.png` until its animation (`textureAnimations`) is loaded
  getTerrainMaterial(matId: string, vertexShading = false): Material {
    if (!this.terrainMaterials[matId]) {
      this.terrainMaterials[matId] = new MeshBasicMaterial({
        side: DoubleSide,
        transparent: true,
        visible: false,
        alphaTest: this.track.alphaTest || 0,
      });
      const applyTexture = (texture: Texture) => {
        for (const material of [this.terrainMaterials[matId], this.shadedTerrainMaterials[matId]]) {
          if (material) {
            material.map = texture;
            material.needsUpdate = true;
            material.visible = true;
          }
        }
      };
      if (this.texturesPath) {
        const extra = this.track.extraTexturesPath;
        const file = matId.split('@')[0];
        this.textureLoader
          .loadAsync(`${this.texturesPath}/${file}.png`)
          .catch(err => (extra ? this.textureLoader.loadAsync(`${extra}/${file}.png`) : Promise.reject(err)))
          .then(texture => {
            this.setupTerrainTexture(texture);
            this.terrainTextures.add(texture);
            applyTexture(texture);
          })
          .catch(() => {
            console.warn(`Problem with loading terrain material ${matId}`);
            this.getPlaceholderTerrainTexture().then(applyTexture);
          });
      } else {
        this.getPlaceholderTerrainTexture().then(applyTexture);
      }
    }
    if (!vertexShading) {
      return this.terrainMaterials[matId];
    }
    if (!this.shadedTerrainMaterials[matId]) {
      // the texture (when it is there yet) with it
      this.shadedTerrainMaterials[matId] = vertexShadingMaterial(this.terrainMaterials[matId]);
    }
    return this.shadedTerrainMaterials[matId];
  }
}
