import { Entity3d, GgDummy, MapGraph, MapGraphNodeType, Point3 } from '@gg-web-engine/core';
import { ThreeDisplayObjectComponent, ThreeGgWorld } from '@gg-web-engine/three';
import {
  Camera,
  ClampToEdgeWrapping,
  LinearFilter,
  Material,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  Quaternion,
  RepeatWrapping,
  SphereGeometry,
  SRGBColorSpace,
  Texture,
  Vector2,
  Vector3,
} from 'three';
import { takeUntil } from 'rxjs';
import { EacTrackMapEntity } from './eac-track-map-entity';
import { BuiltChunk, TrackEntity, TrackMapEntityOptions } from './track-map-entity';
import { TextureAnimationFrames } from './texture-animation';
import {
  NFS4_SKY_RENDER_ORDER,
  nfs4FogAt,
  nfs4FogDensity,
  nfs4Material,
  nfs4NearestSlice,
  nfs4ScrollShift,
  Nfs4Sky,
  nfs4SkyFogDensity,
  nfs4SkyMaterial,
  Nfs4SkyUniforms,
  nfs4TrackMaterial,
  Nfs4TrackShadingFile,
  Nfs4TrackUniforms,
} from './nfs4-track-shading';
import { TrackProp, TrackPropEntity, TrackPropsAssets, TrackPropsController } from './track-props-controller';
import {
  NFS4_TRACK_GLOW_SPRITES,
  spawnTrackLightGlows,
  TRACK_GLOWS_OPTION,
  TRACK_GLOWS_PROP,
  trackGlowsOption,
} from './track-light-glows';
import { onOffSceneOption, TrackSceneOption } from './track-controller';

// The tracks are 1 / 1.3 of their real size in the files: the export is in metres, the files' units x this
const NFS4_TRACK_SCALE = 1.3;

// The turn around the vertical axis (Z, viewer coordinates) that faces a billboard at `position` to the camera at
// `camera`: nfs4.exe turns the quad by atan2(dx, dz) of the game's camera -> object direction (Math_RotY, rows: v' =
// v R), so that the model's +z (the viewer's +y) points from the camera to it
export function nfs4BillboardTurn(position: Point3, camera: Point3): number {
  return Math.atan2(-(position.x - camera.x), position.y - camera.y);
}

const AXIS_Z = new Vector3(0, 0, 1);
const cameraPosition = new Vector3();
const rootPosition = new Vector3();
const turn = new Quaternion();
const local = new Matrix4();

// Turns a billboard prop's object to the camera it is drawn for, right before each of its meshes is drawn (any camera:
// the viewport's, a minimap's): the object keeps the turn, so that a pick between frames hits what was drawn
function faceCamera(root: Object3D) {
  const before = (mesh: Mesh) => (_renderer: unknown, _scene: unknown, camera: Camera) => {
    camera.getWorldPosition(cameraPosition);
    root.getWorldPosition(rootPosition);
    turn.setFromAxisAngle(AXIS_Z, nfs4BillboardTurn(rootPosition, cameraPosition));
    if (!root.quaternion.equals(turn)) {
      root.quaternion.copy(turn);
      root.updateMatrixWorld(true);
    }
    // the mesh's world matrix after the turn, without waiting for the next frame
    local.identity();
    for (let o: Object3D | null = mesh; o && o !== root; o = o.parent) {
      local.premultiply(o.matrix);
    }
    mesh.matrixWorld.multiplyMatrices(root.matrixWorld, local);
  };
  root.traverse(o => {
    if (o instanceof Mesh) {
      o.onBeforeRender = before(o) as any;
    }
  });
}

/**
 * The props of an NFS4 track: the extra objects as `TrackPropsController` spawns them, the billboards (type 2) facing
 * the camera around the vertical axis as nfs4.exe turns them (Render_XobjChunk 0x436a20), and the glows of the light
 * sources (`spawnTrackLightGlows`, nfs4.exe 0x4e1f10: `NFS4_TRACK_GLOW_SPRITES`) with the textures "<export>/glw0.png"
 * and "<export>/glw3.png"
 */
export class Nfs4TrackPropsController extends TrackPropsController {
  constructor(
    assets: TrackPropsAssets,
    propsPath: string,
    // the folder of the glow textures "glw0.png" and "glw3.png"
    private readonly glowTexturesPath: string,
    // the start light stage (nfs4.exe 0x5aebf0: 3, 2, 1 the last three seconds before the start, 0 from the start):
    // the glows of the start lights (`start_stage` n) are lit in stage n - 1
    private readonly startStage: () => number,
    // the race time in seconds: the blinking
    private readonly time: () => number,
  ) {
    super(assets, propsPath);
  }

  override async spawnChunkProps(dummies: GgDummy[], chunkPosition: Point3): Promise<TrackProp[]> {
    const props = await super.spawnChunkProps(dummies, chunkPosition);
    const lights = dummies.filter(d => d.type === 'light');
    const texture = (image: string) => this.texture(`${this.glowTexturesPath}${image}.png`);
    const glows = spawnTrackLightGlows(lights, chunkPosition, texture, {
      ticksPerSecond: 64,
      unitScale: NFS4_TRACK_SCALE,
      sprites: NFS4_TRACK_GLOW_SPRITES,
      startStage: this.startStage,
      time: this.time,
    });
    if (glows) {
      props.push({
        dummy: { name: TRACK_GLOWS_PROP, type: TRACK_GLOWS_PROP } as GgDummy,
        entity: glows,
        isUnknown: false,
      });
    }
    return props;
  }

  protected override createEntity(object: Object3D, dummy: GgDummy, chunkPosition: Point3): TrackPropEntity {
    const entity = super.createEntity(object, dummy, chunkPosition);
    if (dummy.billboard) {
      faceCamera(object);
    }
    return entity;
  }
}

// the scene options of the game's sky and the fog
const SKY_OPTION = 'sky';
const FOG_OPTION = 'fog';

/**
 * An NFS4 High Stakes track (`Data/Tracks/<track>/Tr.frd`) as the converter exports it, in metres (the files' units x
 * 1.3): a chunk per block (its terrain, block objects and lane markings), the extra objects as props of
 * "<export>/props/" (`Nfs4TrackPropsController`: billboards facing the camera, the light sources' glows). Drawn as
 * nfs4.exe draws it, by the export's "track_shading.json" (`nfs4-track-shading.ts`): every mesh and prop by its
 * material (`nfs4TrackMaterial`: texel x vertex colour, Render_TrackBlocks 0x437770, Render_XobjChunk 0x436a20; the
 * texture's kind, bilinear without mipmaps, clamped unless it repeats or scrolls; animated and scrolling textures at the race time),
 * the fog of the vroad slice nearest to the camera (Hrz_DrawHorizon 0x4cd4a0: its fog region, else the ini's), the
 * race's sky ("sky/*.png") around the camera with its own fog. Without the file the chunks are drawn with the terrain
 * materials (texel x vertex colour, alpha tested)
 */
export class Nfs4TrackMapEntity extends EacTrackMapEntity {
  private readonly uniforms: Nfs4TrackUniforms = {
    nfs4Fog: { value: new Vector2(0, 0) },
    nfs4FogColor: { value: new Vector3() },
  };
  private readonly skyUniforms: Nfs4SkyUniforms = {
    nfs4SkyFog: { value: new Vector2(0, 0) },
    nfs4FogColor: this.uniforms.nfs4FogColor,
  };
  private shading: Promise<Nfs4TrackShadingFile | null> | null = null;
  private shadingFile: Nfs4TrackShadingFile | null = null;
  // the textures by "<name>|<wrapped>", the materials by "<material>|<vertex colours>"
  private readonly textures = new Map<string, Promise<Texture>>();
  private readonly materials = new Map<string, MeshBasicMaterial>();
  private readonly frames = new Map<MeshBasicMaterial, TextureAnimationFrames>();
  private readonly scrolling = new Map<MeshBasicMaterial, { k: number; period: number }>();
  private sky: Mesh | null = null;
  private readonly skyTextures: Texture[] = [];
  private skyShown = true;
  private fogShown = true;
  private slice = -1;

  constructor(mapGraph: MapGraph, track: TrackMapEntityOptions) {
    super(mapGraph, { ...track, alphaTest: track.alphaTest ?? 0.5, vertexShading: track.vertexShading ?? true });
  }

  override onSpawned(world: ThreeGgWorld) {
    super.onSpawned(world);
    this.tick$.pipe(takeUntil(this._onRemoved$)).subscribe(() => {
      for (const [material, frames] of this.frames) {
        const frame = frames.at(this.raceTime);
        if (frame) {
          (material.userData['nfs4Map'] as { value: Texture | null }).value = frame;
        }
      }
      for (const [material, scroll] of this.scrolling) {
        (material.userData['nfs4Scroll'] as { value: number }).value = nfs4ScrollShift(scroll, this.raceTime);
      }
    });
    this.loadShading()
      .then(file => file?.sky && this.loadSky(file.sky))
      .catch(err => console.warn('Could not load the sky', err));
  }

  // "<export>/track_shading.json", once; null without it (an older export: the terrain materials)
  private loadShading(): Promise<Nfs4TrackShadingFile | null> {
    this.shading ??= fetch(`${this.track.exportPath ?? ''}track_shading.json`, { cache: 'no-store' })
      .then(response => (response.ok ? (response.json() as Promise<Nfs4TrackShadingFile>) : null))
      .catch(() => null)
      .then(file => (this.shadingFile = file));
    return this.shading;
  }

  // The sky's layers on a sphere around the camera (`updateView`), drawn first
  private async loadSky(sky: Nfs4Sky) {
    const load = (image: string) =>
      this.textureLoader.loadAsync(`${this.track.exportPath ?? ''}${image}?t=${Date.now()}`).then(texture => {
        texture.colorSpace = SRGBColorSpace;
        texture.wrapS = RepeatWrapping;
        // no mipmaps: the image's seam at the heading 180 would pick the smallest
        texture.minFilter = LinearFilter;
        texture.generateMipmaps = false;
        return texture;
      });
    const [base, clouds, band] = await Promise.all([
      load(sky.images.sky),
      load(sky.images.clouds),
      load(sky.images.band),
    ]);
    this.skyTextures.push(base, clouds, band);
    if (!this.world) {
      return;
    }
    const mesh = new Mesh(
      new SphereGeometry(50, 64, 32),
      nfs4SkyMaterial(sky, { sky: base, clouds, band }, this.skyUniforms),
    );
    mesh.renderOrder = NFS4_SKY_RENDER_ORDER;
    mesh.frustumCulled = false;
    mesh.visible = this.skyShown;
    // not a mesh of the track: the viewers' shading modes leave it alone
    mesh.userData['viewModeIgnore'] = true;
    mesh.raycast = () => {};
    this.sky = mesh;
    const entity: TrackEntity = new Entity3d({ object3D: new ThreeDisplayObjectComponent(mesh) });
    (entity.object3D as ThreeDisplayObjectComponent).resourceOwnership = 'none';
    this.addChildren(entity);
  }

  // A texture of the track ("<textures>/<name>.png", else the export's own "textures/": the lanes' `lin<n>`), loaded
  // once per wrapping, filtered bilinearly without mipmaps as Direct3D draws it (MAG / MIN LINEAR; the track textures
  // are made without mip levels, THRASH_talloc), clamped (Direct3D CLAMP) unless `wrap`; the placeholder for one that
  // can't be loaded
  private texture(name: string, wrap: boolean): Promise<Texture> {
    const key = `${name}|${wrap}`;
    let texture = this.textures.get(key);
    if (!texture) {
      const extra = this.track.extraTexturesPath;
      texture = this.textureLoader
        .loadAsync(`${this.texturesPath}/${name}.png`)
        .catch(err => (extra ? this.textureLoader.loadAsync(`${extra}/${name}.png`) : Promise.reject(err)))
        .then(t => {
          t.colorSpace = SRGBColorSpace;
          t.wrapS = t.wrapT = wrap ? RepeatWrapping : ClampToEdgeWrapping;
          t.magFilter = LinearFilter;
          t.minFilter = LinearFilter;
          t.generateMipmaps = false;
          return t;
        })
        .catch(() => {
          console.warn(`Problem with loading terrain material ${name}`);
          return this.placeholderTexture();
        });
      this.textures.set(key, texture);
    }
    return texture;
  }

  protected override async buildChunk(node: MapGraphNodeType): Promise<BuiltChunk> {
    // the materials are made by the file
    await this.loadShading();
    return super.buildChunk(node);
  }

  // The material of a mesh of a chunk or prop: its track material's (`nfs4Material`, `nfs4TrackMaterial`), shared by
  // the meshes of the same material and colours; the terrain material without "track_shading.json"
  override getTerrainMaterial(matId: string, vertexShading = false): Material {
    const file = this.shadingFile;
    if (!file) {
      return super.getTerrainMaterial(matId, vertexShading);
    }
    const key = `${matId}|${vertexShading}`;
    let material = this.materials.get(key);
    if (!material) {
      const parts = nfs4Material(matId);
      const textured = !!this.texturesPath;
      const created = nfs4TrackMaterial(
        file.textures[parts.texture] ?? null,
        parts,
        textured,
        vertexShading,
        this.uniforms,
      );
      material = created;
      this.materials.set(key, created);
      if (parts.scroll) {
        this.scrolling.set(created, parts.scroll);
      }
      if (textured) {
        created.visible = false;
        this.texture(parts.texture, parts.wrap).then(texture => {
          (created.userData['nfs4Map'] as { value: Texture | null }).value = texture;
          created.visible = true;
          const animation = parts.animation ? file.animations[matId] : undefined;
          if (animation) {
            this.frames.set(
              created,
              new TextureAnimationFrames(texture, animation, name =>
                this.textureLoader.loadAsync(`${this.texturesPath}/${name}.png`),
              ),
            );
          }
        });
      }
    }
    return material;
  }

  // The sky at the camera; the fog of the slice nearest to it (Hrz_DrawHorizon: the camera's slice)
  override updateView(camera: Camera, viewportHeight: number) {
    const position = camera.getWorldPosition(new Vector3());
    this.sky?.position.copy(position);
    const file = this.shadingFile;
    if (!file) {
      return;
    }
    // the world's x, y are the game's x, z
    const slice = nfs4NearestSlice(file.slices, position.x, position.y);
    if (slice !== this.slice) {
      this.slice = slice;
      this.applyFog();
    }
  }

  private applyFog() {
    const file = this.shadingFile;
    const fog = file?.fog && this.slice >= 0 ? nfs4FogAt(file.fog, this.slice) : null;
    const shown = this.fogShown && !!fog;
    this.uniforms.nfs4Fog.value.set(fog ? nfs4FogDensity(fog.density) / (file!.scale || 1) : 0, shown ? 1 : 0);
    const sky = file?.sky;
    this.skyUniforms.nfs4SkyFog.value.set(
      fog && sky ? nfs4SkyFogDensity(fog.density, file!.fog!.horizon, sky.radius) : 0,
      shown ? 1 : 0,
    );
    if (fog) {
      this.uniforms.nfs4FogColor.value.set(fog.color[0] / 255, fog.color[1] / 255, fog.color[2] / 255);
    }
  }

  protected override createPropsController(): TrackPropsController | null {
    const exportPath = this.track.exportPath ?? '';
    return new Nfs4TrackPropsController(
      this,
      `${exportPath}props`,
      exportPath,
      () => this.startStage,
      () => this.raceTime,
    );
  }

  override sceneOptions(): TrackSceneOption[] {
    return [
      {
        key: SKY_OPTION,
        title: 'Sky',
        tooltip:
          "The game's: the race's sky (sky.qfs with the ini's settings) around the camera, drawn before the track, " +
          "its earth, strips and clouds fogged (Hrz_DrawHorizon 0x4cd4a0); the viewer's: its own sky alone",
        choices: [
          { value: 'game', label: "The game's" },
          { value: 'viewer', label: "The viewer's" },
        ],
        value: this.skyShown ? 'game' : 'viewer',
      },
      onOffSceneOption(
        FOG_OPTION,
        'Fog',
        "Direct3D's EXP table fog of the game, exp(-density x the eye depth): the density and colour of the ini's fog " +
          'region holding the vroad slice nearest to the camera, else of its [fog] (FUN_004ca350)',
        this.fogShown,
      ),
      trackGlowsOption(this.isPropTypeShown(TRACK_GLOWS_PROP)),
    ];
  }

  override setSceneOption(key: string, value: string) {
    if (key === TRACK_GLOWS_OPTION) {
      this.setPropTypeShown(TRACK_GLOWS_PROP, value === 'on');
    } else if (key === SKY_OPTION) {
      this.skyShown = value === 'game';
      if (this.sky) {
        this.sky.visible = this.skyShown;
      }
    } else if (key === FOG_OPTION) {
      this.fogShown = value === 'on';
      this.applyFog();
    }
  }

  override dispose() {
    super.dispose();
    this.materials.forEach(material => material.dispose());
    this.frames.forEach(frames => frames.dispose());
    if (this.sky) {
      this.sky.geometry.dispose();
      (this.sky.material as Material).dispose();
    }
    this.skyTextures.forEach(texture => texture.dispose());
    for (const texture of this.textures.values()) {
      texture.then(t => t.dispose()).catch(() => {});
    }
  }
}
