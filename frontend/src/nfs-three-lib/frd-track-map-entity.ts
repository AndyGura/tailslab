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
  NFS4_SKY_RENDER_ORDER,
  nfs4FogAt,
  nfs4FogDensity,
  nfs4FogRegion,
  nfs4Material,
  nfs4NearestSlice,
  nfs4ScrollShift,
  Nfs4Sky,
  nfs4SkyFogDensity,
  nfs4SkyMaterial,
  Nfs4SkyUniforms,
  nfs4TrackMaterial,
  Nfs4TrackMaterialOptions,
  Nfs4TrackShadingFile,
  Nfs4TrackUniforms,
} from './nfs4-track-shading';
import { TRACK_GLOWS_OPTION, TRACK_GLOWS_PROP, trackGlowsOption } from './track-light-glows';
import { fogSceneOption, TrackFogMode, TrackSceneOption } from './track-controller';

// What nfs3.exe and nfs4.exe draw otherwise, the rest of an FRD track's look being the same
export interface FrdTrackLook {
  // the materials' depth writes (`nfs4TrackMaterial`)
  material: Nfs4TrackMaterialOptions;
  // every texture repeated (Direct3D WRAP), else clamped unless its material repeats or scrolls it
  wrapAll: boolean;
  // the tooltips of the scene options "Sky" (the game's) and "Fog"
  skyTooltip: string;
  fogTooltip: string;
}

// the scene options of the game's sky and the fog
const SKY_OPTION = 'sky';
const FOG_OPTION = 'fog';

/**
 * An NFS3 or NFS4 FRD track as the converter exports it, drawn as the game draws it by the export's
 * "track_shading.json" (`nfs4-track-shading.ts`, the games' differences in `FrdTrackLook`): every mesh and prop by its
 * material (`nfs4TrackMaterial`: texel x vertex colour; the texture's kind, bilinear without mipmaps; animated and
 * scrolling textures at the race time), the fog of the slice nearest to the camera (its fog region, else the track's),
 * the race's sky ("sky/*.png") around the camera with its own fog. Without the file the chunks are drawn with the
 * terrain materials (texel x vertex colour, alpha tested)
 */
export abstract class FrdTrackMapEntity extends EacTrackMapEntity {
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
  // the sky's entity, which shows or hides it (gg-web-engine sets the mesh's `visible` from it)
  private skyEntity: TrackEntity | null = null;
  private readonly skyTextures: Texture[] = [];
  private skyShown = true;
  private fogMode: TrackFogMode = 'on';
  private slice = -1;

  protected constructor(
    mapGraph: MapGraph,
    track: TrackMapEntityOptions,
    private readonly look: FrdTrackLook,
  ) {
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

  // A texture of the track ("<textures>/<name>.png", else the export's own "textures/": the lanes' `lin<n>`), loaded
  // once per wrapping, filtered bilinearly without mipmaps as Direct3D draws it (MAG / MIN LINEAR; the track textures
  // are made without mip levels), clamped (Direct3D CLAMP) unless `wrap`; the placeholder for one that can't be loaded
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
          t.flipY = this.terrainTextureFlipY;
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
        this.look.material,
      );
      material = created;
      this.materials.set(key, created);
      if (parts.scroll) {
        this.scrolling.set(created, parts.scroll);
      }
      if (textured) {
        created.visible = false;
        this.texture(parts.texture, parts.wrap || this.look.wrapAll).then(texture => {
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

  // The sky at the camera; the fog of the slice nearest to it (the games: the camera's slice)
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
    const slice = nfs4NearestSlice(file.slices, position.x, position.y);
    if (slice !== this.slice) {
      this.slice = slice;
      this.applyFog();
    }
  }

  private applyFog() {
    const file = this.shadingFile;
    const fog = file?.fog && this.slice >= 0 ? nfs4FogAt(file.fog, this.slice) : null;
    const shown =
      !!fog && (this.fogMode === 'on' || (this.fogMode === 'zones' && !!nfs4FogRegion(file!.fog!, this.slice)));
    // per file unit: per metre of the export, per drawn unit
    const density = fog ? nfs4FogDensity(fog.density) / (file!.scale || 1) / this.chunkScale : 0;
    this.uniforms.nfs4Fog.value.set(density, shown ? 1 : 0);
    const sky = file?.sky;
    this.skyUniforms.nfs4SkyFog.value.set(
      fog && sky ? nfs4SkyFogDensity(fog.density, file!.fog!.horizon, sky.radius) : 0,
      shown ? 1 : 0,
    );
    if (fog) {
      this.uniforms.nfs4FogColor.value.set(fog.color[0] / 255, fog.color[1] / 255, fog.color[2] / 255);
    }
  }

  override sceneOptions(): TrackSceneOption[] {
    return [
      {
        key: SKY_OPTION,
        title: 'Sky',
        tooltip: `The game's: ${this.look.skyTooltip}; the viewer's: its own sky alone`,
        choices: [
          { value: 'game', label: "The game's" },
          { value: 'viewer', label: "The viewer's" },
        ],
        value: this.skyShown ? 'game' : 'viewer',
      },
      fogSceneOption(FOG_OPTION, this.look.fogTooltip, this.fogMode),
      trackGlowsOption(this.isPropTypeShown(TRACK_GLOWS_PROP)),
    ];
  }

  override setSceneOption(key: string, value: string) {
    if (key === TRACK_GLOWS_OPTION) {
      this.setPropTypeShown(TRACK_GLOWS_PROP, value === 'on');
    } else if (key === SKY_OPTION) {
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
