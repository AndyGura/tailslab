import { Point3 } from '@gg-web-engine/core';
import { Camera } from 'three';
import { SceneSun } from './scene-sky';

// A light source of a track, where a game draws its flare or glow: its place in the world and its reference (TailsLab's
// handle id where it has one, else the name of its dummy)
export interface TrackLightSource {
  position: Point3;
  ref: string;
}

// A sound source of a track, where a game plays its sound from
export interface TrackSoundSource {
  position: Point3;
  ref: string;
}

// A choice of how a track is drawn that its entity offers besides the others here (a Black Box world's sky time, its
// fog): `value` the one drawn, `choices` the values offered
export interface TrackSceneOption {
  key: string;
  title: string;
  tooltip?: string;
  choices: { value: string; label: string }[];
  value: string;
}

/**
 * How a track's fog is drawn: 'on' as the game draws it, 'zones' only where the game changes it (its fog zones or
 * regions: tunnels, TR04's orange cave; nfs-web's Classic World, under its own sky), 'off'
 */
export type TrackFogMode = 'on' | 'zones' | 'off';

/** The fog option of a track whose fog has zones (`TrackFogMode`) */
export function fogSceneOption(key: string, tooltip: string, mode: TrackFogMode): TrackSceneOption {
  return {
    key,
    title: 'Fog',
    tooltip: `${tooltip}; its zones only: where the game changes it (tunnels, caves)`,
    choices: [
      { value: 'on', label: 'On' },
      { value: 'zones', label: 'Its zones only' },
      { value: 'off', label: 'Off' },
    ],
    value: mode,
  };
}

/** An environment effect drawn or not ("on" / "off"), on as the game draws it */
export function onOffSceneOption(key: string, title: string, tooltip: string, shown: boolean): TrackSceneOption {
  return {
    key,
    title,
    tooltip,
    choices: [
      { value: 'on', label: 'On' },
      { value: 'off', label: 'Off' },
    ],
    value: shown ? 'on' : 'off',
  };
}

/**
 * What a race drives on a track's entity, the same for every game: nfs-web's tracks and TailsLab's track viewer drive
 * any track through it (`TrackMapEntity` and the games' entities, the Black Box worlds' `BlackBoxWorldMapEntity`). A
 * feature the game's track lacks is a no-op on it. What only the editor uses (handles, drag previews, chunks loaded
 * again after an edit) is each entity's own.
 */
export interface TrackController {
  /**
   * Seconds since the race started: every animation of the track is drawn at it, as the games draw them at their sim
   * tick (64 per second, 0 at the race start, NFS2-NFS4: the props' keyframes, the animated textures, the light glows'
   * blinking) or world clock (the Black Box games' scrolling and animated textures). The entity advances it at its
   * world's tick by `timeScale`; 0 restarts the animations as at the race start. None of the games starts a track
   * animation on the player's place: the moving ships and planes of NFS2 run from the race start
   */
  raceTime: number;
  /** How fast `raceTime` runs: 1 the game's pace, 0 stops the animations */
  timeScale: number;
  /**
   * The race direction drawn ("forward" / "backward"): NFS HP2 PS2's barriers and start lines of one direction only;
   * a track without such objects ignores it
   */
  raceDirection: string;
  /**
   * The start light stage: 3, 2, 1 in the last three seconds before the start, 0 from the start. NFS4's start lights
   * are lit by it; the other tracks ignore it
   */
  startStage: number;
  /** The sun of the scene: NFSMW's world is lit by it; the other tracks draw their own baked light and ignore it */
  sceneLighting: SceneSun | null;
  /**
   * The camera the track is seen from, every frame (before three updates the scene's matrices, or from the scene's
   * onBeforeRender, after: the track updates those of what it moves): the Black Box worlds and NFS HP2 PS2 tracks draw
   * their levels of detail, facades and sections for it; NFS2..NFS5 tracks put the game's sky around it and take the fog
   * of its slice; the others draw for any camera by themselves and ignore it
   */
  updateView(camera: Camera, viewportHeight: number): void;
  /** The light sources of the loaded chunks (NFS3 / NFS4 light glows, NFS5 flares); none on the other tracks */
  lights(): TrackLightSource[];
  /** The sound sources of the loaded chunks (NFS5's audio scene); none on the other tracks */
  sounds(): TrackSoundSource[];
  /**
   * The drawing choices the track offers (`TrackSceneOption`: the NFSU2 world's sky time...), changed by
   * `setSceneOption`; none on most tracks
   */
  sceneOptions(): TrackSceneOption[];
  setSceneOption(key: string, value: string): void;
  dispose(): void;
}
