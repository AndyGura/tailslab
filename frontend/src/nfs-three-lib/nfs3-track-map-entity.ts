import { GgDummy, MapGraph, Point3 } from '@gg-web-engine/core';
import { EacTrackMapEntity } from './eac-track-map-entity';
import { TextureAnimation } from './texture-animation';
import { TrackMapEntityOptions } from './track-map-entity';
import { TrackProp, TrackPropsAssets, TrackPropsController } from './track-props-controller';
import {
  NFS3_TRACK_GLOW_SPRITES,
  spawnTrackLightGlows,
  TRACK_GLOWS_OPTION,
  TRACK_GLOWS_PROP,
  trackGlowsOption,
} from './track-light-glows';
import { TrackSceneOption } from './track-controller';

// nfs3.exe's sim ticks per second: the light blinking
const NFS3_SIM_TICKS_PER_SECOND = 64;

/**
 * The props of an NFS3 track: the models of the extra objects (`TrackPropsController`) and the light sources' glows
 * (dummies of type "light", nfs3.exe 0x41c9f0 -> 0x491190: `spawnTrackLightGlows` with `NFS3_TRACK_GLOW_SPRITES`,
 * blinking by the race time), with the textures "glw0.png" and "glw3.png" of `glowTexturesPath`
 */
export class Nfs3TrackPropsController extends TrackPropsController {
  constructor(
    assets: TrackPropsAssets,
    propsPath: string,
    private readonly glowTexturesPath: string,
    // the race time in seconds: the blinking
    private readonly time: () => number,
  ) {
    super(assets, propsPath);
  }

  override async spawnChunkProps(dummies: GgDummy[], chunkPosition: Point3): Promise<TrackProp[]> {
    const props = await super.spawnChunkProps(dummies, chunkPosition);
    const lights = dummies.filter(d => d.type === 'light');
    const texture = (image: string) => this.assets.loadTexture(`${this.glowTexturesPath}${image}.png`);
    const glows = spawnTrackLightGlows(lights, chunkPosition, texture, {
      ticksPerSecond: NFS3_SIM_TICKS_PER_SECOND,
      unitScale: 1,
      sprites: NFS3_TRACK_GLOW_SPRITES,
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
}

/**
 * An NFS3 Hot Pursuit track (`GameData/Tracks/TRK<nnn>/TR<nn>.FRD`) as the converter exports it: a chunk per FRD block
 * (its terrain and block objects, POLYOBJ), the extra objects (XOBJ) as props of "<export>/props/" and the light
 * sources as glows (`Nfs3TrackPropsController`, the glow textures "<export>/glw0.png" and "glw3.png"). Terrain, block objects and extra
 * objects draw their vertex shading as nfs3.exe (texel x colour, the block render 0x41cdc0, D3DTBLEND_MODULATEALPHA:
 * `vertexShading`); textures with alpha masks (trees, fences) are alpha tested. The animated textures
 * (`textureAnimations`, by default "<export>/texture_animations.json") change frame as nfs3.exe shows them: the
 * `texture_blocks` item of the first frame + (sim tick / ticks per frame) % frames (0x41b300, 0x41b640)
 */
export class Nfs3TrackMapEntity extends EacTrackMapEntity {
  constructor(mapGraph: MapGraph, track: TrackMapEntityOptions) {
    super(mapGraph, {
      ...track,
      alphaTest: track.alphaTest ?? 0.5,
      vertexShading: track.vertexShading ?? true,
      textureAnimations:
        track.textureAnimations ??
        fetch(`${track.exportPath ?? ''}texture_animations.json`, { cache: 'no-store' }).then(
          response => response.json() as Promise<{ [texture: string]: TextureAnimation }>,
        ),
    });
  }

  protected override createPropsController(): TrackPropsController | null {
    const exportPath = this.track.exportPath ?? '';
    return new Nfs3TrackPropsController(this, `${exportPath}props`, exportPath, () => this.raceTime);
  }

  override sceneOptions(): TrackSceneOption[] {
    return [trackGlowsOption(this.isPropTypeShown(TRACK_GLOWS_PROP))];
  }

  override setSceneOption(key: string, value: string) {
    if (key === TRACK_GLOWS_OPTION) {
      this.setPropTypeShown(TRACK_GLOWS_PROP, value === 'on');
    }
  }
}
