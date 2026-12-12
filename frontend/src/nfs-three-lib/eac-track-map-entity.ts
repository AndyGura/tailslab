import { TrackMapEntity } from './track-map-entity';
import { TrackPropsController } from './track-props-controller';

/**
 * An NFS2 (TRK), NFS3 or NFS4 (FRD) track, an NFS HP2 PC level: props are models the converter exports once each to
 * "<export>/props/<model>" (`TrackPropsController`), textured with the track's textures. The games' entities extend it
 * with what they draw otherwise
 */
export class EacTrackMapEntity extends TrackMapEntity {
  protected override createPropsController(): TrackPropsController | null {
    return new TrackPropsController(this, `${this.track.exportPath ?? ''}props`);
  }
}
