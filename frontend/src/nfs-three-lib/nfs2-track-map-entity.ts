import { MapGraph } from '@gg-web-engine/core';
import { EacTrackMapEntity } from './eac-track-map-entity';
import { TrackMapEntityOptions } from './track-map-entity';

// NFS2 draws the texels of a colour keyed texture (alpha 0 in the converter's PNGs) not at all
export const NFS2_TERRAIN_ALPHA_TEST = 0.5;

/**
 * An NFS2 / NFS2 SE track (`GAMEDATA/TRACKS/PC|SE/TR<nn>.TRK`, one chunk per TRK block): terrain textures of the
 * track's QFS (`texturesPath`, the road lines' `lin` images of `RENDER/PC/DTEXTURE.FSH` in `extraTexturesPath`),
 * colour keyed texels dropped, no vertex shading (the TRK has none); props of the blocks and of the COL file as
 * `EacTrackMapEntity` spawns them
 */
export class Nfs2TrackMapEntity extends EacTrackMapEntity {
  constructor(mapGraph: MapGraph, options: TrackMapEntityOptions) {
    super(mapGraph, { ...options, alphaTest: options.alphaTest ?? NFS2_TERRAIN_ALPHA_TEST, vertexShading: false });
  }
}
