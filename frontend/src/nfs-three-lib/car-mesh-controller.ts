import { SceneSun } from './scene-sky';

/**
 * What a race drives on a car's mesh controller, the same for every game: nfs-web's cars and TailsLab's "Car features"
 * drive any car through it. A feature the game's car lacks is a no-op on it and its `has*` is false. What sets the car
 * up (parts, paints, skins, levels of detail, the game's lighting setups) and what only shows the model off (doors,
 * hood, trunk, convertible top, moving spoiler, the front end's rooms) are each controller's own.
 *
 * Each frame the app sets the inputs (speed, steering, slip, lights, wheel lifts...), then calls `update(deltaMs)` once:
 * every controller animates from its inputs there (the wheels rolling, the tyre textures, NFS2's sim ticks) or by its
 * own render-time clock (light flashes, animated textures, before a mesh is drawn). No controller runs a timer of its
 * own for what the inputs drive: a car not updated stands still.
 */
export interface CarMeshController {
  /** The model has wheels the controller rolls and steers */
  readonly hasWheels: boolean;
  /** Car speed in m/s along its length, negative in reverse: the wheels roll by it (TNFS, NFS2: the tyre textures) */
  speed: number;
  /** The front wheels' angle in radians, positive to the left */
  steeringAngle: number;

  /** The tyres slip, per axle (the games draw them so: TNFS, NFS2): spinning, locked (locked wins when both) */
  readonly hasWheelSlip: boolean;
  frontWheelspin: boolean;
  rearWheelspin: boolean;
  frontWheelsLocked: boolean;
  rearWheelsLocked: boolean;
  /**
   * The car's speed over the ground plane in any direction, m/s, at least 0 (TNFS: its front tyres stand when the car
   * moves less than 0.1 m per 1/30 s frame)
   */
  groundSpeed: number;

  /**
   * The wheels' centres at rest, in the model's own coordinates as its meshes are placed (no axis flips): front left,
   * front right, rear left, rear right (the car's own left / right); empty without wheels
   */
  readonly wheelPositions: readonly (readonly [number, number, number])[];
  /**
   * Wheel `index` of wheelPositions `lift` m above its rest place along the model's up (the suspension; 0 at rest);
   * the controller's own wheel motion (steering, spin, NFS2's bounce, FCE4's damage tilt) composes with it
   */
  setWheelLift(index: number, lift: number): void;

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
   * Once per frame after the inputs are set, the time since the last frame: animates what the inputs drive (TNFS: the
   * tyre textures and the siren's colours; NFS2: the 64 Hz sim ticks' tyre and brake light frames and wheel bounce;
   * the others: the wheels rolling by `speed`)
   */
  update(deltaMs: number): void;

  dispose(): void;
}
