import { GgDummy, MapGraph, Point3 } from '@gg-web-engine/core';
import { FrdTrackMapEntity } from './frd-track-map-entity';
import { TrackMapEntityOptions } from './track-map-entity';
import { TrackProp, TrackPropsAssets, TrackPropsController } from './track-props-controller';
import { NFS3_TRACK_GLOW_SPRITES, spawnTrackLightGlows, TRACK_GLOWS_PROP } from './track-light-glows';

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
    const texture = (image: string) => this.texture(`${this.glowTexturesPath}${image}.png`);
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
 * (its terrain, block objects (POLYOBJ) and lane markings), the extra objects (XOBJ) as props of "<export>/props/" and
 * the light sources as glows (`Nfs3TrackPropsController`, the glow textures "<export>/glw0.png" and "glw3.png"). Drawn
 * as nfs3.exe draws it (`FrdTrackMapEntity`, nfs-web decomp/nfs3/port-work/track-look/NOTES.md): texel x vertex colour
 * (the block render 0x41cdc0, D3DTBLEND_MODULATEALPHA), every texture repeated (THRASH state 0xd = 1 at the 3D setup
 * 0x431b40), the additive ones and the lanes with depth writes (the poly handler 0x433840 leaves the z state as it is),
 * the animated textures at the race time (0x41b300, 0x41b640); the fog of the slice nearest to the camera
 * (Hrz_FogAtSlice 0x478e10: its fog region, else the HRZ's), the race's sky by day (the HRZ, the strips of the QFS,
 * SKY.FSH)
 */
export class Nfs3TrackMapEntity extends FrdTrackMapEntity {
  constructor(mapGraph: MapGraph, track: TrackMapEntityOptions) {
    super(mapGraph, track, {
      material: { additiveDepthWrite: true, laneDepthWrite: true },
      wrapAll: true,
      skyTooltip:
        "the race's sky by day (the HRZ's settings, the strips of the QFS, SKY.FSH's clouds and sun) around the " +
        'camera, drawn before the track, its earth, strips and clouds fogged (Hrz_DrawHorizon 0x47a880)',
      fogTooltip:
        'The fog of the game, exp(-density x the eye depth) (its Glide table fog): the density and colour of the ' +
        "HRZ's fog region holding the slice nearest to the camera, else of the HRZ (Hrz_FogAtSlice 0x478e10)",
    });
  }

  protected override createPropsController(): TrackPropsController | null {
    const exportPath = this.track.exportPath ?? '';
    return new Nfs3TrackPropsController(this, `${exportPath}props`, exportPath, () => this.raceTime);
  }
}
