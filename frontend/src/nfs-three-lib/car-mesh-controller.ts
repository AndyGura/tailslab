import { SceneSun } from './scene-sky';

/**
 * What a race drives on a car's mesh controller, the same for every game: nfs-web's cars and TailsLab's "Car features"
 * drive any car through it. A feature the game's car lacks is a no-op on it and its `has*` is false. What sets the car
 * up (parts, paints, skins, levels of detail, the game's lighting setups) and what only shows the model off (doors,
 * hood, trunk, convertible top, moving spoiler, the front end's rooms) are each controller's own.
 */
export interface CarMeshController {
  /** The model has wheels the controller rolls and steers */
  readonly hasWheels: boolean;
  /** Car speed in m/s, negative in reverse: the wheels roll by it (TNFS: the tyre textures, advanced by `update`) */
  speed: number;
  /** The front wheels' angle in radians, positive to the left */
  steeringAngle: number;

  /** Headlights (and the tail lights lit with them) */
  readonly hasHeadlights: boolean;
  headlightsOn: boolean;
  /** Brake lights: the brake pedal is down */
  readonly hasBrakeLights: boolean;
  brakeLightsOn: boolean;
  /** Reverse lights: in reverse gear */
  readonly hasReverseLights: boolean;
  reverseLightsOn: boolean;
  /** A cop's light bar or sirens flashing */
  readonly hasSiren: boolean;
  sirenActive: boolean;

  /** Nitrous: the exhaust flames while it burns */
  readonly hasNitrous: boolean;
  nitrous: boolean;

  /** The damage of the whole car alike, 0 none .. 1 the most; 0 repairs. Hits at a place are the controller's own */
  readonly hasDamage: boolean;
  damage: number;

  /** The sun of the scene drawing the car: the cars the game lights by a sun take it, the others ignore it */
  sceneLighting: SceneSun | null;

  /**
   * A dummy moved, by the id of its handle (TailsLab's spatial edit kind `dummy`, `position` in the model's axes): what
   * is drawn at it (a light's glow, a flare) follows; a car without dummies ignores it
   */
  moveDummy(id: string, position: [number, number, number]): void;

  /**
   * Once per frame, the time since the last: advances what the controller does not animate by its own clock (TNFS: the
   * tyre textures by `speed` and the siren's colours); the others animate by themselves and do nothing here
   */
  update(deltaMs: number): void;

  dispose(): void;
}
