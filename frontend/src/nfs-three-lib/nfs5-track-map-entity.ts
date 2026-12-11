import { GgDummy, MapGraph, Point3 } from '@gg-web-engine/core';
import { TrackMapEntity, TrackMapEntityOptions } from './track-map-entity';
import { TrackProp, TrackPropsAssets, TrackPropsController } from './track-props-controller';
import { Nfs5Flare, spawnNfs5Flares } from './nfs5-track-flares';
import { onOffSceneOption, TrackSceneOption } from './track-controller';

// the scene option of the lights' flares and the dummy type of a chunk's flares (the props controller's)
const FLARES_OPTION = 'flares';
const FLARES_PROP = 'light_flares';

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
    const texture = (image: string) => this.assets.loadTexture(`${this.exportPath}flares/${image}.png`);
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
 * sounds; TailsLab's track editor shows them as icons). The lights' flares are drawn as Porsche.exe draws them
 * (`Nfs5TrackPropsController`). Porsche.exe draws each article by its own sphere (0x47f890), not by chunks: the chunks
 * loaded around the camera hold what it draws there
 */
export class Nfs5TrackMapEntity extends TrackMapEntity {
  constructor(mapGraph: MapGraph, options: TrackMapEntityOptions) {
    super(mapGraph, options);
  }

  protected override createPropsController(): TrackPropsController | null {
    return new Nfs5TrackPropsController(this, this.track.exportPath ?? '', () => this.raceTime);
  }

  override sceneOptions(): TrackSceneOption[] {
    return [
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
