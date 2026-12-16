import { Entity3d, MapGraph, MapGraphNodeType } from '@gg-web-engine/core';
import { ThreeDisplayObjectComponent, ThreeGgWorld } from '@gg-web-engine/three';
import {
  Camera,
  ClampToEdgeWrapping,
  LinearFilter,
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
import { EacTrackMapEntity } from './eac-track-map-entity';
import { BuiltChunk, TrackEntity, TrackMapEntityOptions } from './track-map-entity';
import { TextureAnimationFrames } from './texture-animation';
import {
  NFS2_SKY_RENDER_ORDER,
  nfs2FogAt,
  nfs2FogZone,
  nfs2Material,
  nfs2NearestSlice,
  Nfs2Sky,
  nfs2SkyMaterial,
  Nfs2SkyUniforms,
  nfs2TrackMaterial,
  Nfs2TrackShadingFile,
  Nfs2TrackUniforms,
} from './nfs2-track-shading';
import { fogSceneOption, TrackFogMode, TrackSceneOption } from './track-controller';

// NFS2 draws the texels of a colour keyed texture (alpha 0 in the converter's PNGs) not at all: the alpha test of an
// export without "track_shading.json"
export const NFS2_TERRAIN_ALPHA_TEST = 0.5;

// the scene options of the game's sky and the fog
const SKY_OPTION = 'sky';
const FOG_OPTION = 'fog';

/**
 * An NFS2 / NFS2 SE track (`GAMEDATA/TRACKS/PC|SE/TR<nn>.TRK`, one chunk per TRK block) as the converter exports it:
 * terrain textures of the track's QFS (`texturesPath`, the road lines' `lin` images of `RENDER/PC/DTEXTURE.FSH` in
 * `extraTexturesPath`), the props of the blocks and of the COL file as `EacTrackMapEntity` spawns them. Drawn as
 * nfs2sea.exe (the 3Dfx build) draws it by the export's "track_shading.json" (`nfs2-track-shading.ts`): texel x the
 * polygons' corner shades (the vertex colours), both sides, the colour key and translucent texels as the game blends
 * them, animated textures at the race time; the fog of the slice nearest to the camera (FUN_00429170: the camera's
 * slice), the race's sky ("sky/*.png") around the camera, the gamma 1.5 of the screen. Without the file the chunks
 * are drawn with the terrain materials (texel alone, alpha tested)
 */
export class Nfs2TrackMapEntity extends EacTrackMapEntity {
  private readonly uniforms: Nfs2TrackUniforms = {
    nfs2Fog: { value: new Vector2(0, 0) },
    nfs2FogColor: { value: new Vector3() },
    nfs2Gamma: { value: 1 },
  };
  private shading: Promise<Nfs2TrackShadingFile | null> | null = null;
  private shadingFile: Nfs2TrackShadingFile | null = null;
  private readonly textures = new Map<string, Promise<Texture>>();
  // by "<material>|<vertex colours>"
  private readonly materials = new Map<string, MeshBasicMaterial>();
  private readonly frames = new Map<MeshBasicMaterial, TextureAnimationFrames>();
  private sky: Mesh | null = null;
  // the sky's entity, which shows or hides it (gg-web-engine sets the mesh's `visible` from it)
  private skyEntity: TrackEntity | null = null;
  private readonly skyTextures: Texture[] = [];
  private skyShown = true;
  private fogMode: TrackFogMode = 'on';
  private slice = -1;

  constructor(mapGraph: MapGraph, options: TrackMapEntityOptions) {
    super(mapGraph, {
      ...options,
      alphaTest: options.alphaTest ?? NFS2_TERRAIN_ALPHA_TEST,
      vertexShading: options.vertexShading ?? true,
    });
  }

  override onSpawned(world: ThreeGgWorld) {
    super.onSpawned(world);
    this.tick$.pipe(takeUntil(this._onRemoved$)).subscribe(() => {
      for (const [material, frames] of this.frames) {
        const frame = frames.at(this.raceTime);
        if (frame) {
          (material.userData['nfs2Map'] as { value: Texture | null }).value = frame;
        }
      }
    });
    this.loadShading()
      .then(file => file?.sky && this.loadSky(file.sky))
      .catch(err => console.warn('Could not load the sky', err));
  }

  // "<export>/track_shading.json", once; null without it (an older export: the terrain materials)
  private loadShading(): Promise<Nfs2TrackShadingFile | null> {
    this.shading ??= fetch(`${this.track.exportPath ?? ''}track_shading.json`, { cache: 'no-store' })
      .then(response => (response.ok ? (response.json() as Promise<Nfs2TrackShadingFile>) : null))
      .catch(() => null)
      .then(file => {
        this.shadingFile = file;
        this.uniforms.nfs2Gamma.value = file?.gamma || 1;
        return file;
      });
    return this.shading;
  }

  // The sky's layers on a sphere around the camera (`updateView`), drawn first
  private async loadSky(sky: Nfs2Sky) {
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
    const uniforms: Nfs2SkyUniforms = this.uniforms;
    const mesh = new Mesh(new SphereGeometry(50, 64, 32), nfs2SkyMaterial(sky, { sky: base, clouds, band }, uniforms));
    mesh.renderOrder = NFS2_SKY_RENDER_ORDER;
    mesh.frustumCulled = false;
    // not a mesh of the track: the viewers' shading modes leave it alone
    mesh.userData['viewModeIgnore'] = true;
    mesh.raycast = () => {};
    this.sky = mesh;
    const entity: TrackEntity = new Entity3d({ object3D: new ThreeDisplayObjectComponent(mesh) });
    (entity.object3D as ThreeDisplayObjectComponent).resourceOwnership = 'none';
    entity.visible = this.skyShown;
    this.skyEntity = entity;
    this.addChildren(entity);
  }

  // A texture of the track ("<textures>/<name>.png", else the export's own "textures/": the road lines' `lin<n>`),
  // loaded once, filtered bilinearly without mipmaps and clamped as Glide draws it (grTexFilterMode bilinear,
  // grTexClampMode CLAMP on s and t at the init 0x497318, only the cars' reflection pass wraps: every polygon maps its
  // whole image, a wrapped edge would take in the opposite one, e.g. a half tree's trunk); the placeholder for one
  // that can't be loaded
  private texture(name: string): Promise<Texture> {
    let texture = this.textures.get(name);
    if (!texture) {
      const extra = this.track.extraTexturesPath;
      texture = this.textureLoader
        .loadAsync(`${this.texturesPath}/${name}.png`)
        .catch(err => (extra ? this.textureLoader.loadAsync(`${extra}/${name}.png`) : Promise.reject(err)))
        .then(t => {
          t.colorSpace = SRGBColorSpace;
          t.flipY = this.terrainTextureFlipY;
          t.wrapS = t.wrapT = ClampToEdgeWrapping;
          t.magFilter = LinearFilter;
          t.minFilter = LinearFilter;
          t.generateMipmaps = false;
          // drawn with the game's 32-bit load rules (`nfs2LoadedTexel`; the frames copy it)
          t.userData['nfs2Image32'] = this.shadingFile?.textures[name] === 'translucent';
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

  protected override async buildChunk(node: MapGraphNodeType): Promise<BuiltChunk> {
    // the materials are made by the file
    await this.loadShading();
    return super.buildChunk(node);
  }

  // The material of a mesh of a chunk or prop (`nfs2TrackMaterial`), shared by the meshes of the same material and
  // colours; the terrain material without "track_shading.json"
  override getTerrainMaterial(matId: string, vertexShading = false): Material {
    const file = this.shadingFile;
    if (!file) {
      return super.getTerrainMaterial(matId, false);
    }
    const key = `${matId}|${vertexShading}`;
    let material = this.materials.get(key);
    if (!material) {
      const parts = nfs2Material(matId);
      const textured = !!this.texturesPath;
      const animation = parts.animation ? file.animations[matId] : undefined;
      // sorted when a texture it shows has texels of partial alpha (an animation's frames may differ)
      const kinds = [parts.texture, ...(animation?.frames ?? [])].map(name => (name && file.textures[name]) || null);
      const created = nfs2TrackMaterial(
        kinds.find(kind => kind === 'translucent') ?? kinds.find(kind => kind === 'keyed') ?? null,
        textured,
        vertexShading,
        this.uniforms,
        file.alpha_reference ?? 0x10,
      );
      material = created;
      this.materials.set(key, created);
      if (textured) {
        created.visible = false;
        this.texture(parts.texture).then(texture => {
          (created.userData['nfs2Map'] as { value: Texture | null }).value = texture;
          created.visible = true;
          if (animation) {
            this.frames.set(created, new TextureAnimationFrames(texture, animation, name => this.texture(name)));
          }
        });
      }
    }
    return material;
  }

  // The sky at the camera; the fog of the slice nearest to it (the game: the camera's slice)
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
    const slice = nfs2NearestSlice(file.slices, position.x, position.y);
    if (slice !== this.slice) {
      this.slice = slice;
      this.applyFog();
    }
  }

  private applyFog() {
    const file = this.shadingFile?.fog && this.slice >= 0 ? this.shadingFile.fog : null;
    const fog = file ? nfs2FogAt(file, this.slice) : null;
    const shown = !!fog && (this.fogMode === 'on' || (this.fogMode === 'zones' && !!nfs2FogZone(file!, this.slice)));
    // per metre of the export: per drawn unit
    this.uniforms.nfs2Fog.value.set((fog?.density ?? 0) / this.chunkScale, shown ? 1 : 0);
    if (fog) {
      this.uniforms.nfs2FogColor.value.set(fog.color[0] / 255, fog.color[1] / 255, fog.color[2] / 255);
    }
  }

  override sceneOptions(): TrackSceneOption[] {
    return [
      {
        key: SKY_OPTION,
        title: 'Sky',
        tooltip:
          "The game's: the race's sky (the HRZ's settings, the strips of the QFS, SKY.FSH's clouds) around the " +
          'camera, drawn before the track, its earth and strips fogged 100 m away and its clouds at their depth ' +
          "(Hrz_DrawHorizon 0x42daf0); the viewer's: its own sky alone",
        choices: [
          { value: 'game', label: "The game's" },
          { value: 'viewer', label: "The viewer's" },
        ],
        value: this.skyShown ? 'game' : 'viewer',
      },
      fogSceneOption(
        FOG_OPTION,
        "Glide's EXP table fog of the game, exp(-density x the eye depth): the table and colour nfs2sea.exe picks by " +
          "the slice nearest to the camera (FUN_00429170), else the track's (Hrz_SetTrackFog 0x42cd64)",
        this.fogMode,
      ),
    ];
  }

  override setSceneOption(key: string, value: string) {
    if (key === SKY_OPTION) {
      this.skyShown = value === 'game';
      if (this.skyEntity) {
        this.skyEntity.visible = this.skyShown;
      }
    } else if (key === FOG_OPTION) {
      this.fogMode = value === 'zones' ? 'zones' : value === 'on' ? 'on' : 'off';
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
