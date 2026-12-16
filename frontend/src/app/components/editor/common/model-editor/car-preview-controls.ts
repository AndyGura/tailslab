import { EditorControl } from './model-editor.types';
import { CarMeshController } from '../../../../../nfs-three-lib/car-mesh-controller';

// wheel speed slider, as nfs-web's /car-tex-debug: exponential, fine at low speeds (the TNFS tyre textures change at
// 0.1, 10 and 30 m/s), up to a bit over the fastest cars' top speed
const MAX_WHEEL_SPEED = 100;
const SPEED_SLIDER_CURVE = 4;
const MPS_TO_MPH = 3600 / 1609.344;

const sliderSpeed = (t: number) =>
  (MAX_WHEEL_SPEED * (Math.exp(SPEED_SLIDER_CURVE * t) - 1)) / (Math.exp(SPEED_SLIDER_CURVE) - 1);

/** Car preview's wheel speed slider, `change` gets the speed in m/s */
export const wheelSpeedControl = (change: (speed: number) => void): EditorControl => ({
  label: 'Wheel speed',
  type: 'slider',
  minValue: 0,
  maxValue: 1,
  valueStep: 0.001,
  value: 0,
  format: t => {
    const speed = sliderSpeed(t);
    return `${speed.toFixed(1)} m/s, ${(speed * MPS_TO_MPH).toFixed(0)} mph`;
  },
  change: t => change(sliderSpeed(t)),
});

/** Car preview's suspension slider, `change` gets the wheels' lift in m */
export const wheelLiftControl = (change: (lift: number) => void): EditorControl => ({
  label: 'Suspension lift',
  type: 'slider',
  minValue: -0.1,
  maxValue: 0.1,
  valueStep: 0.005,
  value: 0,
  format: v => `${(v * 100).toFixed(1)} cm`,
  change,
});

/** Car preview's steering slider, `change` gets the front wheels' angle in radians */
export const steeringControl = (change: (angle: number) => void): EditorControl => ({
  label: 'Steering angle',
  type: 'slider',
  minValue: -0.7,
  maxValue: 0.7,
  valueStep: 0.05,
  value: 0,
  change,
});

/** The title of the section of `carFeatureControls` */
export const CAR_FEATURES_TITLE = 'Car features';

/** A feature of `carFeatureControls` a component shows its own way instead */
export type CarFeature =
  'wheels' | 'wheelSlip' | 'headlights' | 'brakeLights' | 'reverseLights' | 'siren' | 'nitrous' | 'damage';

/**
 * Every car's "Car features" (CarMeshController): what the game's car has of what a race drives, the same controls for
 * every game: the wheels' speed (over the ground too), steering and suspension lift (all four wheels), the tyres'
 * slip per axle, the headlights, braking, reverse gear, the siren, nitrous, the damage of the whole car. `except`: the
 * features the component shows its own way (TNFS's light bar modes, FCE's low and high beams)
 */
export function carFeatureControls(c: CarMeshController, except: CarFeature[] = []): EditorControl[] {
  const shown = (feature: CarFeature, has: boolean) => has && !except.includes(feature);
  const checkbox = (label: string, value: boolean, change: (value: boolean) => void): EditorControl => ({
    label,
    type: 'checkbox',
    value,
    change,
  });
  const controls: EditorControl[] = [];
  if (shown('wheels', c.hasWheels)) {
    controls.push(
      wheelSpeedControl(v => {
        c.speed = v;
        c.groundSpeed = Math.abs(v);
      }),
      steeringControl(v => (c.steeringAngle = v)),
      wheelLiftControl(v => [0, 1, 2, 3].forEach(i => c.setWheelLift(i, v))),
    );
  }
  if (shown('wheelSlip', c.hasWheelSlip)) {
    controls.push(
      checkbox('Front wheelspin', c.frontWheelspin, v => (c.frontWheelspin = v)),
      checkbox('Rear wheelspin', c.rearWheelspin, v => (c.rearWheelspin = v)),
      checkbox('Front wheels locked', c.frontWheelsLocked, v => (c.frontWheelsLocked = v)),
      checkbox('Rear wheels locked', c.rearWheelsLocked, v => (c.rearWheelsLocked = v)),
    );
  }
  if (shown('headlights', c.hasHeadlights)) {
    controls.push(checkbox('Headlights', c.headlightsOn, v => (c.headlightsOn = v)));
  }
  if (shown('brakeLights', c.hasBrakeLights)) {
    controls.push(checkbox('Braking', c.brakeLightsOn, v => (c.brakeLightsOn = v)));
  }
  if (shown('reverseLights', c.hasReverseLights)) {
    controls.push(checkbox('Reverse gear', c.reverseLightsOn, v => (c.reverseLightsOn = v)));
  }
  if (shown('siren', c.hasSiren)) {
    controls.push(checkbox('Siren (cop)', c.sirenActive, v => (c.sirenActive = v)));
  }
  if (shown('nitrous', c.hasNitrous)) {
    controls.push(checkbox('Nitrous', c.nitrous, v => (c.nitrous = v)));
  }
  if (shown('damage', c.hasDamage)) {
    controls.push({
      label: 'Damage (whole car)',
      type: 'slider',
      minValue: 0,
      maxValue: 1,
      valueStep: 0.01,
      value: c.damage,
      format: v => `${Math.round(v * 100)} %`,
      change: v => (c.damage = v),
    });
  }
  return controls;
}
