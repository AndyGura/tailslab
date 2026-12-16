import { Group } from 'three';
import { CarMeshController } from '../../../../../nfs-three-lib/car-mesh-controller';
import { createTnfsCarMeshController } from '../../../../../nfs-three-lib/tnfs-skyline-memorial-car-mesh-controller';
import { Nfs2CarMeshController } from '../../../../../nfs-three-lib/nfs2-car-mesh-controller';
import { FceCarMeshController } from '../../../../../nfs-three-lib/fce-car-mesh-controller';
import { Nfs5CarMeshController } from '../../../../../nfs-three-lib/nfs5-car-mesh-controller';
import { Nfs6CarMeshController } from '../../../../../nfs-three-lib/nfs6-car-mesh-controller';
import { Nfs6Ps2CarInfo, Nfs6Ps2CarMeshController } from '../../../../../nfs-three-lib/nfs6-ps2-car-mesh-controller';
import { NfsuCarInfo, NfsuCarMeshController } from '../../../../../nfs-three-lib/nfsu-car-mesh-controller';
import { carFeatureControls } from './car-preview-controls';

const PS2_INFO: Nfs6Ps2CarInfo = { model: 'TEST', car_type: 'TEST', wheels: [], lights: {} };

const NFSU_INFO: NfsuCarInfo = {
  format_version: 1,
  game: 'nfsu',
  car: 'TEST',
  composited_skin: false,
  objects: {},
  light_materials: {},
  slots: [],
  paints: [],
  default_paint: null,
  vinyls: [],
  wheels: [],
  markers: [],
  light_textures: [],
  flares: {},
};

// every game's controller of a model without wheels, lights, dummies or damage
const CONTROLLERS: [string, () => CarMeshController][] = [
  ['TNFS', () => createTnfsCarMeshController(new Group(), null, 'assets', true)],
  ['NFS2', () => new Nfs2CarMeshController(new Group(), 'assets', { model: 'CALA' })],
  ['FCE3', () => new FceCarMeshController(new Group(), 3, [], [], () => null)],
  ['FCE4', () => new FceCarMeshController(new Group(), 4, [], [], () => null)],
  ['NFS5', () => new Nfs5CarMeshController(new Group())],
  ['NFS6 PC', () => new Nfs6CarMeshController(new Group(), [], [])],
  ['NFS6 PS2', () => new Nfs6Ps2CarMeshController(new Group(), PS2_INFO, [], '')],
  ['NFSU', () => new NfsuCarMeshController(new Group(), NFSU_INFO)],
];

const HAS = [
  'hasWheels',
  'hasWheelSlip',
  'hasHeadlights',
  'hasBrakeLights',
  'hasReverseLights',
  'hasSiren',
  'hasNitrous',
  'hasDamage',
] as const;

describe('CarMeshController', () => {
  for (const [game, create] of CONTROLLERS) {
    it(`${game}: has every feature, a car lacking them takes them as no-ops`, () => {
      const c = create();
      for (const has of HAS) {
        expect(c[has]).withContext(has).toBeFalse();
      }
      expect(c.wheelPositions).toEqual([]);
      expect(() => {
        c.speed = 20;
        c.steeringAngle = 0.3;
        c.groundSpeed = 20;
        c.frontWheelspin = true;
        c.rearWheelspin = true;
        c.frontWheelsLocked = true;
        c.rearWheelsLocked = true;
        [0, 1, 2, 3].forEach(i => c.setWheelLift(i, 0.05));
        c.headlightsOn = true;
        c.brakeLightsOn = true;
        c.reverseLightsOn = true;
        c.sirenActive = true;
        c.nitrous = true;
        c.damage = 0.5;
        c.sceneLighting = { direction: [0, 0, 1], color: [1, 1, 1] };
        c.moveDummy('0', [1, 2, 3]);
        c.update(16);
        c.damage = 0;
        c.speed = 0;
      }).not.toThrow();
      expect(c.steeringAngle).toBe(0.3);
      expect(() => c.dispose()).not.toThrow();
    });

    it(`${game}: runs no timer of its own for the inputs, only update animates them`, () => {
      const interval = spyOn(window, 'setInterval').and.callThrough();
      const c = create();
      c.speed = 20;
      c.groundSpeed = 20;
      c.steeringAngle = 0.3;
      c.brakeLightsOn = true;
      c.rearWheelspin = true;
      c.setWheelLift(0, 0.05);
      c.update(16);
      c.speed = 0;
      expect(interval).not.toHaveBeenCalled();
      c.dispose();
    });
  }

  it('shows the features a car has in "Car features", but those the component shows its own way', () => {
    const features = (has: Partial<Record<(typeof HAS)[number], boolean>>) =>
      ({ ...Object.fromEntries(HAS.map(x => [x, false])), ...has, damage: 0 }) as unknown as CarMeshController;
    expect(carFeatureControls(features({})).length).toBe(0);
    const all = features(Object.fromEntries(HAS.map(x => [x, true])));
    expect(carFeatureControls(all).map(x => x.label)).toEqual([
      'Wheel speed',
      'Steering angle',
      'Suspension lift',
      'Front wheelspin',
      'Rear wheelspin',
      'Front wheels locked',
      'Rear wheels locked',
      'Headlights',
      'Braking',
      'Reverse gear',
      'Siren (cop)',
      'Nitrous',
      'Damage (whole car)',
    ]);
    expect(carFeatureControls(all, ['headlights', 'siren']).map(x => x.label)).not.toContain('Headlights');
    expect(carFeatureControls(all, ['headlights', 'siren']).map(x => x.label)).not.toContain('Siren (cop)');
    const car = features({ hasBrakeLights: true });
    const braking = carFeatureControls(car)[0];
    expect(braking.type).toBe('checkbox');
    if (braking.type === 'checkbox') {
      braking.change(true);
    }
    expect(car.brakeLightsOn).toBeTrue();
  });

  it('drives the speed over the ground, the slip per axle and every wheel\'s lift from "Car features"', () => {
    const lifts: [number, number][] = [];
    const car = {
      hasWheels: true,
      hasWheelSlip: true,
      speed: 0,
      groundSpeed: 0,
      frontWheelspin: false,
      rearWheelspin: false,
      frontWheelsLocked: false,
      rearWheelsLocked: false,
      setWheelLift: (i: number, lift: number) => lifts.push([i, lift]),
    } as unknown as CarMeshController;
    const controls = carFeatureControls(car);
    const control = (label: string) => controls.find(x => x.label === label)! as { change: (v: unknown) => void };
    control('Wheel speed').change(0.5);
    expect(car.speed).toBeGreaterThan(5);
    expect(car.groundSpeed).toBe(car.speed);
    control('Suspension lift').change(-0.04);
    expect(lifts).toEqual([
      [0, -0.04],
      [1, -0.04],
      [2, -0.04],
      [3, -0.04],
    ]);
    control('Front wheelspin').change(true);
    control('Rear wheels locked').change(true);
    expect([car.frontWheelspin, car.rearWheelspin, car.frontWheelsLocked, car.rearWheelsLocked]).toEqual([
      true,
      false,
      false,
      true,
    ]);
    expect(carFeatureControls(car, ['wheelSlip']).map(x => x.label)).not.toContain('Front wheelspin');
  });
});
