import { Entity3d, GgDummy, MapGraph, MapGraphNodeType, Point3 } from '@gg-web-engine/core';
import { ThreeDisplayObjectComponent, ThreeGgWorld } from '@gg-web-engine/three';
import {
  Camera,
  LinearFilter,
  LinearMipmapLinearFilter,
  Material,
  Mesh,
  MeshBasicMaterial,
  RepeatWrapping,
  SphereGeometry,
  SRGBColorSpace,
  Texture,
  Vector2,
  Vector3,
} from 'three';
import { takeUntil } from 'rxjs';
import { BuiltChunk, meshLod, TrackEntity, TrackMapEntity, TrackMapEntityOptions } from './track-map-entity';
import { meshTextureName, TrackProp, TrackPropsAssets, TrackPropsController } from './track-props-controller';
import { Nfs5Flare, spawnNfs5Flares } from './nfs5-track-flares';
import { onOffSceneOption, TrackSceneOption } from './track-controller';
import {
  NFS5_SKY_RENDER_ORDER,
  nfs5FogAt,
  nfs5MeshMaterial,
  nfs5NearestSlice,
  nfs5SkyMaterial,
  nfs5TrackMaterial,
  Nfs5TrackShadingFile,
  Nfs5TrackUniforms,
  nfs5UvShift,
  setNfs5Fog,
} from './nfs5-track-shading';

// the scene options of the lights' flares (and the dummy type of a chunk's flares, the props controller's), the sky
// and the fog
const FLARES_OPTION = 'flares';
const FLARES_PROP = 'light_flares';
const SKY_OPTION = 'sky';
const FOG_OPTION = 'fog';

// A light of an NFS5 track (a "light" dummy of the converter's chunks, `_track_chunk_dummies`: an effect part of type
// 2 of a CRP article), in the world
export interface Nfs5TrackLight {
  position: Point3;
  // the tag of its flare in `GameData/Render/flare.dat` (`stry` a yellow street light, `tunb` a tunnel light...)
  flare: string;
  // its CRP article, and its handle in TailsLab's track editor ("<article>/<light of the article>")
  article: number;
  ref: string;
}

// A sound source of an NFS5 track (a "sound" dummy of the converter's chunks: an AUDIO_ELEMENT of the track's audio
// scene `<track>_audio.scn`, `Nfs5AudioElement`), in the world
export interface Nfs5TrackSound {
  position: Point3;
  // 1 a loop kept playing in reach, 2 not panned, 3 / 4 panned left / right, else panned by its direction
  mode: number;
  // an index of the track's sound table
  sound: number;
  // metres: heard within `distance`, taking a channel within `distance` + 100 m (`nfs5SoundReach`)
  distance: number;
  innerDistance: number;
  // ticks between two plays: `interval` + a random part of `intervalRandom` (when 2 or more)
  interval: number;
  intervalRandom: number;
  // times played again each time: `repeats` + a random number up to `repeatsRandom`
  repeats: number;
  repeatsRandom: number;
  // its element in the scene, its handle in TailsLab's track editor
  ref: string;
}

// How far a sound source is from the listener as Porsche.exe measures it (0x4aef30): in x / z (the game's ground
// plane, the viewer's x / y), the larger difference + 0.25 x the smaller one. A source takes a channel while this is
// below its `distance` + 100 m
export function nfs5SoundReach(source: Point3, listener: Point3): number {
  const dx = Math.abs(source.x - listener.x);
  const dy = Math.abs(source.y - listener.y);
  return Math.max(dx, dy) + 0.25 * Math.min(dx, dy);
}

/**
 * The lights' flares of an NFS5 track (`spawnNfs5Flares`): the flares of "<export>/flares.json" (the converter's
 * `nfs5_track_flares_json` of `flare.dat`), their images "<export>/flares/<image>.png", blinking by the race time
 */
export class Nfs5TrackPropsController extends TrackPropsController {
  private flares: Promise<{ [tag: string]: Nfs5Flare }> | null = null;

  constructor(
    assets: TrackPropsAssets,
    // the export's folder, "<export>/"
    private readonly exportPath: string,
    // the race time in seconds: the blinking
    private readonly time: () => number,
  ) {
    super(assets, `${exportPath}props`);
  }

  override async spawnChunkProps(dummies: GgDummy[], chunkPosition: Point3): Promise<TrackProp[]> {
    const props = await super.spawnChunkProps(dummies, chunkPosition);
    const lights = dummies.filter(d => d.type === 'light');
    if (!lights.length) {
      return props;
    }
    this.flares ??= fetch(`${this.exportPath}flares.json`, { cache: 'no-store' })
      .then(response => (response.ok ? response.json() : {}))
      .catch(() => ({}));
    const texture = (image: string) => this.texture(`${this.exportPath}flares/${image}.png`);
    const flares = spawnNfs5Flares(lights, chunkPosition, await this.flares, texture, this.time);
    if (flares) {
      props.push({
        dummy: { name: FLARES_PROP, type: FLARES_PROP } as GgDummy,
        entity: flares,
        isUnknown: false,
      });
    }
    return props;
  }
}

/**
 * An NFS5 Porsche Unleashed track (`GameData/Track/<track>.crp`) as the converter exports it: a chunk per road piece
 * of the race route, its terrain and objects (the articles of the CRP) textured with the track's FSH, and its lights
 * and sound sources as dummies (`lights`, `sounds`: those of the loaded chunks, for a game's controller playing the
 * sounds; TailsLab's track editor shows them as icons). Drawn as Porsche.exe draws it, by the export's
 * "track_shading.json" (`nfs5-track-shading.ts`): each mesh by its material's render method (`nfs5TrackMaterial`:
 * texel x vertex colour, the alpha test, blending, culling, depth bias, scrolling textures), the fog of the road slice
 * nearest to the camera, the sky ("sky/spherical.png") around the camera with its own fog; the lights' flares
 * (`Nfs5TrackPropsController`). Without the file the chunks are drawn with the terrain materials. Porsche.exe draws
 * each article by its own sphere (0x47f890), not by chunks: the chunks loaded around the camera hold what it draws there
 */
export class Nfs5TrackMapEntity extends TrackMapEntity {
  private readonly uniforms: Nfs5TrackUniforms = {
    nfs5Fog: { value: new Vector2(0, 0) },
    nfs5FogColor: { value: new Vector3() },
  };
  private readonly skyUniforms: Nfs5TrackUniforms = {
    nfs5Fog: { value: new Vector2(0, 0) },
    nfs5FogColor: { value: new Vector3() },
  };
  private shading: Promise<Nfs5TrackShadingFile | null> | null = null;
  private shadingFile: Nfs5TrackShadingFile | null = null;
  private readonly textures = new Map<string, Promise<Texture>>();
  private readonly materials = new Map<string, MeshBasicMaterial>();
  // the materials of the scrolling textures and their UV layer
  private readonly animatedMaterials = new Map<MeshBasicMaterial, [number, number]>();
  private sky: Mesh | null = null;
  // the sky's entity, which shows or hides it (gg-web-engine sets the mesh's `visible` from it)
  private skyEntity: TrackEntity | null = null;
  private skyTexture: Texture | null = null;
  private skyShown = true;
  private fogShown = true;
  private slice = -1;

  constructor(mapGraph: MapGraph, options: TrackMapEntityOptions) {
    super(mapGraph, options);
  }

  override onSpawned(world: ThreeGgWorld) {
    super.onSpawned(world);
    this.tick$.pipe(takeUntil(this._onRemoved$)).subscribe(() => {
      for (const [material, animation] of this.animatedMaterials) {
        (material.userData['nfs5UvShift'] as Vector3).set(...nfs5UvShift(animation, this.raceTime));
      }
    });
    this.loadShading()
      .then(file => file?.sky && this.loadSky(file))
      .catch(err => console.warn('Could not load the sky', err));
  }

  // "<export>/track_shading.json", once; null without it (an older export: the terrain materials)
  private loadShading(): Promise<Nfs5TrackShadingFile | null> {
    this.shading ??= fetch(`${this.track.exportPath ?? ''}track_shading.json`, { cache: 'no-store' })
      .then(response => (response.ok ? (response.json() as Promise<Nfs5TrackShadingFile>) : null))
      .catch(() => null)
      .then(file => (this.shadingFile = file));
    return this.shading;
  }

  // The sky's image on a sphere around the camera (`updateView`), drawn first
  private async loadSky(file: Nfs5TrackShadingFile) {
    const texture = await this.textureLoader.loadAsync(
      `${this.track.exportPath ?? ''}${file.sky!.image}?t=${Date.now()}`,
    );
    if (!this.world) {
      texture.dispose();
      return;
    }
    texture.colorSpace = SRGBColorSpace;
    texture.wrapS = RepeatWrapping;
    // no mipmaps: the image's seam at the heading 180 would pick the smallest
    texture.minFilter = LinearFilter;
    texture.generateMipmaps = false;
    this.skyTexture = texture;
    const sky = new Mesh(new SphereGeometry(50, 64, 32), nfs5SkyMaterial(file.sky!, texture, this.skyUniforms));
    sky.renderOrder = NFS5_SKY_RENDER_ORDER;
    sky.frustumCulled = false;
    // not a mesh of the track: the viewers' shading modes leave it alone
    sky.userData['viewModeIgnore'] = true;
    sky.raycast = () => {};
    this.sky = sky;
    const entity: TrackEntity = new Entity3d({ object3D: new ThreeDisplayObjectComponent(sky) });
    (entity.object3D as ThreeDisplayObjectComponent).resourceOwnership = 'none';
    entity.visible = this.skyShown;
    this.skyEntity = entity;
    this.addChildren(entity);
  }

  // A texture of the track's FSH ("<textures>/<name>.png"), loaded once, filtered bilinearly as Direct3D (THRASH
  // state 7 = 1); the placeholder for one that can't be loaded
  private texture(name: string): Promise<Texture> {
    let texture = this.textures.get(name);
    if (!texture) {
      texture = this.textureLoader
        .loadAsync(`${this.texturesPath}/${name}.png`)
        .then(t => {
          t.colorSpace = SRGBColorSpace;
          t.flipY = this.terrainTextureFlipY;
          t.wrapS = RepeatWrapping;
          t.wrapT = RepeatWrapping;
          t.magFilter = LinearFilter;
          t.minFilter = LinearMipmapLinearFilter;
          return t;
        })
        .catch(() => {
          console.warn(`Problem with loading terrain material ${name}`);
          return this.placeholderTexture();
        });
      this.textures.set(name, texture);
    }
    return texture;
  }

  // The material of a chunk's mesh: its `tm` material's (`nfs5MeshMaterial`), shared by the meshes of the same
  // texture and colours; the terrain material without one
  private async meshMaterial(mesh: Mesh, file: Nfs5TrackShadingFile | null): Promise<Material> {
    const index = nfs5MeshMaterial(mesh.name);
    const shading = index !== null ? file?.materials[index] : undefined;
    const name = meshTextureName(mesh);
    if (!shading) {
      return this.getTerrainMaterial(name);
    }
    const colors = !!mesh.geometry.getAttribute('color');
    const key = `${index}|${name}|${colors}`;
    let material = this.materials.get(key);
    if (!material) {
      const texture = this.texturesPath && name !== 'untextured' ? await this.texture(name) : null;
      material = this.materials.get(key);
      if (!material) {
        material = nfs5TrackMaterial(shading, texture, colors, this.uniforms);
        this.materials.set(key, material);
        if (shading.uv_animation) {
          this.animatedMaterials.set(material, shading.uv_animation);
        }
      }
    }
    return material;
  }

  protected override async buildChunk(node: MapGraphNodeType): Promise<BuiltChunk> {
    const [chunk, file] = await Promise.all([this.track.source.loadChunk(node), this.loadShading()]);
    const object = chunk.object;
    object.position.set(node.position.x, node.position.y, node.position.z);
    const meshes: Mesh[] = [];
    object.traverse(child => child instanceof Mesh && meshes.push(child));
    await Promise.all(meshes.map(async mesh => (mesh.material = await this.meshMaterial(mesh, file))));
    const props = await this.spawnChunkProps(node, chunk.dummies);
    const entity: TrackEntity = new Entity3d({ object3D: new ThreeDisplayObjectComponent(object) });
    // the materials are the map's
    (entity.object3D as ThreeDisplayObjectComponent).resourceOwnership = 'none';
    return {
      entities: [entity, ...props.map(p => p.entity as TrackEntity)],
      terrain: object,
      lodMeshes: meshes.filter(mesh => meshLod(mesh) !== null),
      props,
      dummies: chunk.dummies,
      version: chunk.version,
    };
  }

  protected override disposeChunk(node: MapGraphNodeType) {
    // the chunk's geometries (its materials are the map's)
    this.terrainObject(node)?.traverse(o => o instanceof Mesh && o.geometry.dispose());
    super.disposeChunk(node);
  }

  // The sky at the camera; the fog of the road slice nearest to it (FUN_0045d4f0: Spline_NearestSlice of the camera)
  override updateView(camera: Camera, viewportHeight: number) {
    const position = camera.getWorldPosition(new Vector3());
    if (this.sky) {
      this.sky.position.copy(position);
      // its matrix now: three's may have been updated already (`updateView` from a scene's onBeforeRender)
      this.sky.updateMatrixWorld();
    }
    const file = this.shadingFile;
    if (!file) {
      return;
    }
    // the world's x, y are the game's x, z
    const slice = nfs5NearestSlice(file.slices, position.x, position.y);
    if (slice !== this.slice) {
      this.slice = slice;
      this.applyFog();
    }
  }

  private applyFog() {
    const file = this.shadingFile;
    const fog = (sky: boolean) =>
      file && this.slice >= 0 ? nfs5FogAt(file.fog, this.slice, file.slices.length, sky) : null;
    setNfs5Fog(this.uniforms, fog(false), this.fogShown);
    setNfs5Fog(this.skyUniforms, fog(true), this.fogShown);
  }

  protected override createPropsController(): TrackPropsController | null {
    return new Nfs5TrackPropsController(this, this.track.exportPath ?? '', () => this.raceTime);
  }

  override sceneOptions(): TrackSceneOption[] {
    return [
      {
        key: SKY_OPTION,
        title: 'Sky',
        tooltip:
          "The game's: the track's sky (Sky/<track>.fsh, .txt, .bin) around the camera, drawn before the track with " +
          "the sky's fog (FUN_0045d4f0); the viewer's: its own sky alone",
        choices: [
          { value: 'game', label: "The game's" },
          { value: 'viewer', label: "The viewer's" },
        ],
        value: this.skyShown ? 'game' : 'viewer',
      },
      onOffSceneOption(
        FOG_OPTION,
        'Fog',
        "Direct3D's EXP table fog of the game, exp(-density x the eye depth): the density (cubed) and colour of the " +
          "fog keys of the sky's .bin around the road slice nearest to the camera (FUN_0045a560), the sky's own",
        this.fogShown,
      ),
      onOffSceneOption(
        FLARES_OPTION,
        'Light flares',
        "The flares of the track's lights as Porsche.exe draws them (0x451940: their flare.dat records, blinking by the race time)",
        this.isPropTypeShown(FLARES_PROP),
      ),
    ];
  }

  override setSceneOption(key: string, value: string) {
    if (key === FLARES_OPTION) {
      this.setPropTypeShown(FLARES_PROP, value === 'on');
    } else if (key === SKY_OPTION) {
      this.skyShown = value === 'game';
      if (this.skyEntity) {
        this.skyEntity.visible = this.skyShown;
      }
    } else if (key === FOG_OPTION) {
      this.fogShown = value === 'on';
      this.applyFog();
    }
  }

  override dispose() {
    super.dispose();
    this.materials.forEach(material => material.dispose());
    if (this.sky) {
      this.sky.geometry.dispose();
      (this.sky.material as Material).dispose();
    }
    this.skyTexture?.dispose();
    for (const texture of this.textures.values()) {
      texture.then(t => t.dispose()).catch(() => {});
    }
  }

  // The lights of the loaded chunks
  override lights(): Nfs5TrackLight[] {
    return this.loadedDummies('light').map(({ dummy, position }) => ({
      position,
      flare: dummy['flare'] ?? '',
      article: +(dummy['article'] ?? -1),
      ref: `${dummy['light_ref'] ?? ''}`,
    }));
  }

  // The sound sources of the loaded chunks
  override sounds(): Nfs5TrackSound[] {
    return this.loadedDummies('sound').map(({ dummy, position }) => ({
      position,
      mode: +(dummy['mode'] ?? 0),
      sound: +(dummy['sound'] ?? -1),
      distance: +(dummy['distance'] ?? 0),
      innerDistance: +(dummy['inner_distance'] ?? 0),
      interval: +(dummy['interval'] ?? 0),
      intervalRandom: +(dummy['interval_random'] ?? 0),
      repeats: +(dummy['repeats'] ?? 0),
      repeatsRandom: +(dummy['repeats_random'] ?? 0),
      ref: `${dummy['sound_ref'] ?? ''}`,
    }));
  }

  // The sound sources a listener at `listener` (world) is in reach of: those Porsche.exe gives a channel (0x4aef30)
  soundsInReach(listener: Point3): Nfs5TrackSound[] {
    return this.sounds().filter(s => nfs5SoundReach(s.position, listener) < s.distance + 100);
  }
}
