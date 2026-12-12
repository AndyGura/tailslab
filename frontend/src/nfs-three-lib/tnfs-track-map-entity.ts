import { ClampToEdgeWrapping, RepeatWrapping, Texture } from 'three';
import { setupNfs1Texture } from './nfs1-model-utils';
import { TrackMapEntity } from './track-map-entity';
import { TnfsTrackPropsController } from './tnfs-track-props-controller';
import { TrackPropsController } from './track-props-controller';

/**
 * A TNFS track (`SIMDATA/MISC/*.TRI`, its chunks of 4 road points): terrain textures repeated along the road and
 * clamped across it, as the game maps them, of the track's FAM exported to `texturesPath` (its "background/"), props of
 * its "foreground/" and models (`TnfsTrackPropsController`)
 */
export class TnfsTrackMapEntity extends TrackMapEntity {
  protected override createPropsController(): TrackPropsController | null {
    return new TnfsTrackPropsController(this, this.texturesPath || '');
  }

  protected override setupTerrainTexture(texture: Texture) {
    texture.wrapS = RepeatWrapping;
    texture.wrapT = ClampToEdgeWrapping;
    setupNfs1Texture(texture);
    texture.flipY = true;
  }
}
