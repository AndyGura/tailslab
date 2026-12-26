import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, fakeAsync, TestBed, tick } from '@angular/core/testing';
import { BehaviorSubject, Subject } from 'rxjs';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';
import { moreDecimals$ } from '../../../../utils/decimals';
import { Nfs6CarIniBlockUiComponent } from './nfs6-car-ini.block-ui.component';
import { fmt } from '../player-car-physics.block-ui/car-specs';
import {
  aeroDrag,
  camberOf,
  driveForce,
  driveLayout,
  frictionCircle,
  frontDownforce,
  gameTorqueCurve,
  G,
  modelTopSpeed,
  NFS6_PAVED_SURFACE,
  NFS6_SURFACES,
  nfs6Car,
  peakFrictionOf,
  rearDownforce,
  rollingFactor,
  rollingResistance,
  rpmPerMps,
  shiftSpeed,
  slowSpeedSlip,
  spinThreshold,
  staticWheelLoad,
  steeringLimit,
  steeringLockDeg,
  stepsAcross,
  stepsToFullLock,
  TIRE_TYPE_LABELS,
  TIRE_TYPES,
  tireAligningMoment,
  tireForceLoadFactor,
  tireFriction,
  tireGripFactor,
  tireLateralForce,
  tireMomentLoadFactor,
  tireRadius,
  tireRecords,
  topSpeed,
  torqueAt,
  wheelLoadAtSpeed,
} from './nfs6-car-specs';

// Cars/911t/car.ini as TailsLab reads it (keys the file has)
export const car911t = (): any => ({
  basic: {
    Mass: 1439.0,
    BodyShape: 6,
    WheelBase: 2.35,
    FrontTrackWidth: 1.465,
    RearTrackWidth: 1.522,
    VehicleHeight: 1.214,
    HeightOfGravity: 0.3517,
    RearSlideFactor: 0.0,
    FrontGripBias: 0.48,
    AeroDragCoefficient: 0.31,
    AeroFrontDownforceCoefficient: 9.0,
    AeroRearDownforceCoefficient: 10.0,
    BodyLiftCoefficient: 0.0,
    UnderBodyDragCoefficient: 8.0,
    SpeedGovernor: 0.0,
    TurningCircleRadius: 5.0,
    TurninRamp: 12.0,
    TurnoutRamp: 24.0,
    BaseDampingVelocity: 10.0,
    RangeDampingVelocity: 25.0,
    DampingLimit: 0.28,
    FrontDriveRatio: 0.4,
    driveWheels: [1, 1, 1, 1],
    YawInertiaFactor: 1.0,
    FrontRollStiffness: 2700.0,
    RearRollStiffness: 2800.0,
    AntiDive: 0.38,
    AntiSquat: 0.38,
    FrontAntiRoll: 0.85,
    RearAntiRoll: 0.75,
    Damper: 0.45,
    TravelFront: 0.3,
    TravelRear: 0.3,
    MaterialType: 4,
  },
  engineblock: {
    FlyWheelInertiaFactor: 1.0,
    MinRPM: 1500,
    RedLine: 7500,
    WarningLine: 6500,
    torqueCurve: [
      0.0,
      0.0,
      280.0,
      380.0,
      505.0,
      520.0,
      520.0,
      520.0,
      520.0,
      520.0,
      515.0,
      507.0,
      500.0,
      430.0,
      380.0,
      0.0,
      0.0,
      0.0,
      0.0,
      0.0,
      0.0,
      0.0,
      0.0,
      0.0,
      null,
    ],
  },
  transmission: {
    NumberOfGears: 8,
    GearShiftDelay: 4,
    Automatic: 1,
    GearRatios: [3.82, 0.0, 3.82, 2.05, 1.41, 1.12, 0.92, 0.75],
    GearEfficiency: [0.9, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0],
    TorqueConverterRatio: 1.5,
    TorqueConverterMaxRPM: 3000,
    GearShiftPointCoefficient: 0.95,
  },
  rearend: {
    FinalGearRatio: 3.44,
    FrontFinalGearRatio: 3.44,
  },
  tire_front: {
    TypeCode: 10,
    attach: 10,
    SectionWidth: 225,
    AspectRatio: 40,
    WheelDiameter: 18,
    RollingResistanceFactor: 0.9,
    PeakFriction: 1.6,
    ForceScale: 1.15,
    SlipAngleScale: 1.0,
    AligningMomentScale: 1.0,
    SlipRatio: 1.0,
    MaxRenderTravelUp: 0.0,
  },
  tire_rear: {
    TypeCode: 10,
    attach: 11,
    SectionWidth: 295,
    AspectRatio: 30,
    WheelDiameter: 18,
    RollingResistanceFactor: 0.9,
    PeakFriction: 1.6,
    ForceScale: 1.15,
    SlipAngleScale: 1.0,
    AligningMomentScale: 1.0,
    SlipRatio: 1.0,
    MaxRenderTravelUp: 0.0,
  },
});

describe('nfs6-car-specs', () => {
  it('fills the torque curve past its last entry as CarIni_ReadEngine does', () => {
    const curve = gameTorqueCurve([100, 200, 150, null]);
    expect(curve.slice(0, 3)).toEqual([100, 200, 150]);
    // last decrease ratio 0.75, squared each entry
    expect(curve[3]).toBeCloseTo(150 * 0.75, 6);
    expect(curve[4]).toBeCloseTo(150 * 0.75 * 0.5625, 6);
    expect(curve.length).toBe(25);
    // without a decrease: 0.8
    expect(gameTorqueCurve([100, 200])[2]).toBeCloseTo(160, 6);
  });

  it('interpolates the torque every 500 rpm', () => {
    const curve = gameTorqueCurve([0, 0, 280, 380]);
    expect(torqueAt(curve, 1000, 7500)).toBe(280);
    expect(torqueAt(curve, 1250, 7500)).toBeCloseTo(330, 6);
  });

  it('computes the tyre radius and gearing like the exe', () => {
    expect(tireRadius(295, 30, 18)).toBeCloseTo(0.3171, 6);
    const car = nfs6Car(car911t());
    expect(car.mass).toBe(1439 + 40);
    expect(car.rearRadius).toBeCloseTo(0.3171, 6);
    expect(rpmPerMps(car, 2)).toBeCloseTo(395.7281506, 4);
    expect(rpmPerMps(car, 0)).toBeLessThan(0);
    expect(rpmPerMps(car, 1)).toBe(0);
    // a forward gear keeps the sign of ratio x final (0x419550)
    expect(rpmPerMps({ ...car, ratios: car.ratios.map((r, i) => (i === 2 ? -r : r)) }, 2)).toBeCloseTo(-395.7281506, 4);
    // 20 m/s in 1st: 7914 rpm, past the red line: no drive
    expect(driveForce(car, 2, 20)).toBe(0);
    expect(driveForce(car, 2, 10)).toBeGreaterThan(0);
    expect(steeringLockDeg(car)).toBeCloseTo((Math.atan(2.35 / 5) * 180) / Math.PI, 6);
  });

  it('derives shift speeds, top speed and the steering limit', () => {
    const car = nfs6Car(car911t());
    const s2 = shiftSpeed(car, 2);
    expect(s2).toBeGreaterThan(0);
    expect(s2 * rpmPerMps(car, 2)).toBeLessThanOrEqual(car.redLine * 1.2);
    // 0x419d70: top gear (6th forward) drive falls to the resistance between 93 and 94 m/s
    expect(modelTopSpeed(car)).toBe(94);
    expect(topSpeed(car)).toBe(94);
    expect(topSpeed({ ...car, speedGovernor: 80 })).toBe(80);
    // the exe tests SpeedGovernor != 0: a negative one leaves no drive
    expect(topSpeed({ ...car, speedGovernor: -1 })).toBe(0);
    // no drive in the top two gears: 20
    expect(modelTopSpeed({ ...car, torque: car.torque.map(() => 0) })).toBe(20);
    expect(steeringLimit(car, 0)).toBe(1);
    expect(steeringLimit(car, 100)).toBeCloseTo(car.dampingLimit, 6);
    // 0x4289a0: never above full lock, never below 0, RangeDampingVelocity 0 a step at the base speed
    expect(steeringLimit({ ...car, dampingLimit: 1.5 }, 100)).toBe(1);
    expect(steeringLimit({ ...car, dampingLimit: -0.5 }, 100)).toBe(0);
    expect(steeringLimit({ ...car, rangeDampingVelocity: 0 }, car.baseDampingVelocity - 1)).toBe(1);
    expect(steeringLimit({ ...car, rangeDampingVelocity: 0 }, car.baseDampingVelocity + 1)).toBeCloseTo(
      car.dampingLimit,
      6,
    );
    expect(steeringLockDeg({ ...car, turningCircle: 0 })).toBeCloseTo(90, 6);
    expect(driveLayout([1, 1, 1, 1], 0.4)).toEqual({ name: 'AWD', front: 0.4 });
    expect(driveLayout([0, 0, 0, 0], 0.4).name).toBe('RWD');
    expect(driveLayout([1, 1, 0, 0], 0).name).toBe('FWD');
    // named by the front share HCVehicle_SetupWheels 0x414a50 keeps; each value a byte
    expect(driveLayout([1, 1, 1, 1], 0).name).toBe('RWD');
    expect(driveLayout([1, 1, 1, 1], 1).name).toBe('FWD');
    expect(driveLayout([256, 1, 1, 1], 0.4)).toEqual({ name: 'RWD', front: 0 });
  });

  it('counts the steering steps as HCVehicle_Steering 0x4286f0', () => {
    const car = nfs6Car(car911t());
    // TurninRamp 12: 128 / 12 steps from the centre
    expect(stepsToFullLock(car)).toBe(11);
    // TurnoutRamp 24 for 6 steps (to -0.125), then TurninRamp 12 for the 0.875 left
    expect(stepsAcross(car)).toBe(16);
    expect(stepsAcross({ ...car, turnIn: 0 })).toBe(Infinity);
  });

  it('fills the tyre records by attach, [tire_rear] last, as CarIni_ReadTire 0x4222c0', () => {
    const f = { attach: 10, TypeCode: 1 };
    const r = { attach: 11, TypeCode: 2 };
    expect(tireRecords(f, r)).toEqual({ front: f, rear: r });
    expect(tireRecords({ ...f, attach: 11 }, { ...r, attach: 10 })).toEqual({
      front: { ...r, attach: 10 },
      rear: { ...f, attach: 11 },
    });
    // the same value twice: [tire_rear] fills that record, the other one stays as constructed
    expect(tireRecords(f, { ...r, attach: 10 })).toEqual({ front: { ...r, attach: 10 }, rear: {} });
    expect(tireRecords({ ...f, attach: 11 }, r)).toEqual({ front: {}, rear: r });
    const data = car911t();
    data.tire_front.attach = 11;
    const car = nfs6Car(data);
    expect(car.frontRadius).toBe(0);
    expect(car.frontTire.typeCode).toBeNull();
    expect(car.rearRadius).toBeCloseTo(0.3171, 6);
  });

  it('shares the MinRPM / RedLine variable as CarIni_ReadEngine 0x4218b0', () => {
    const data = car911t();
    delete data.engineblock.RedLine;
    expect(nfs6Car(data).redLine).toBe(1500);
    data.engineblock.RedLine = 7500;
    delete data.engineblock.MinRPM;
    expect(nfs6Car(data).redLine).toBe(0);
  });

  it("holds the exe's tyre table", () => {
    expect(TIRE_TYPES.length).toBe(13);
    expect(TIRE_TYPES[10].name).toBe('High Performance');
    expect(TIRE_TYPES[10].kind).toBe(3);
    expect(TIRE_TYPES[10].force[8]).toBe(5700);
    expect(TIRE_TYPES[12].moment[2]).toBe(271.4);
    for (const t of TIRE_TYPES) expect([t.force.length, t.moment.length]).toEqual([25, 25]);
  });

  it('names the tyre types the table repeats', () => {
    expect(TIRE_TYPE_LABELS[2]).toBe('2 Radial (lateral force as 7, 11)');
    expect(TIRE_TYPE_LABELS[7]).toBe('7 Radial Rain (same as 11; lateral force as 2)');
    expect(TIRE_TYPE_LABELS[11]).toBe('11 T7000 Radial (same as 7; lateral force as 2)');
    expect(TIRE_TYPE_LABELS[3]).toBe('3 Performance (aligning moment as 8)');
    expect(TIRE_TYPE_LABELS[8]).toBe('8 Performance Rain (aligning moment as 3)');
    expect(TIRE_TYPE_LABELS[10]).toBe('10 High Performance');
  });

  it('scales the tyre curves by the wheel load as 0x423f30 / 0x424080', () => {
    expect(tireForceLoadFactor(4000)).toBeCloseTo(1.24533 - 0.242574 + 0.00726, 6);
    expect(tireForceLoadFactor(0)).toBeCloseTo(0.00726, 6);
    expect(tireForceLoadFactor(1e6)).toBeCloseTo((1.24533 - 0.242574 * 2.5) * 2.5 + 0.00726, 6);
    expect(tireMomentLoadFactor(2000)).toBeCloseTo(0.5, 6);
    expect(tireMomentLoadFactor(4100)).toBe(1);
    expect(tireMomentLoadFactor(8000)).toBeCloseTo(3.66, 6);
    expect(tireMomentLoadFactor(1e6)).toBe(5);
  });

  it('reads the curves at the slip angle in half degrees x SlipAngleScale', () => {
    const tire = nfs6Car(car911t()).frontTire;
    // with the grip factor of the 225 mm front tyres
    const grip = Math.sqrt(225 / 215);
    const k = tireForceLoadFactor(4000) * grip;
    expect(Math.abs(tireLateralForce(tire, 0, 4000)!)).toBe(0);
    expect(tireLateralForce(tire, 1, 4000)).toBeCloseTo(620 * 1.15 * k, 3);
    expect(tireLateralForce(tire, 2, 4000)).toBeCloseTo(1240 * 1.15 * k, 3);
    expect(tireLateralForce(tire, 18, 4000)).toBeCloseTo(5700 * 1.15 * k, 3);
    expect(tireLateralForce(tire, 80, 4000)).toBeCloseTo(4880 * 1.15 * k, 3);
    expect(tireLateralForce({ ...tire, slipAngleScale: 2 }, 9, 4000)).toBeCloseTo(5700 * 1.15 * k, 3);
    expect(tireAligningMoment(tire, 4, 4000)).toBeCloseTo(110 * grip, 3);
    expect(tireLateralForce({ ...tire, typeCode: 13 }, 4, 4000)).toBeNull();
  });

  it('scales the tyre forces by the grip factor of SectionWidth, as HCVehicle_SetupWheels 0x414a50', () => {
    expect(tireGripFactor(215)).toBeCloseTo(1, 6);
    expect(tireGripFactor(245)).toBeCloseTo(Math.sqrt(245 / 215), 6);
    expect(tireGripFactor(174)).toBe(0.9);
    expect(tireGripFactor(500)).toBe(1.5);
    expect(tireGripFactor(undefined as any)).toBe(0.9);
    const data = car911t();
    const force = tireLateralForce(nfs6Car(data).rearTire, 18, 4000)!;
    const moment = tireAligningMoment(nfs6Car(data).rearTire, 4, 4000)!;
    data.tire_rear.SectionWidth = 335;
    expect(tireLateralForce(nfs6Car(data).rearTire, 18, 4000)! / force).toBeCloseTo(Math.sqrt(335 / 295), 6);
    expect(tireAligningMoment(nfs6Car(data).rearTire, 4, 4000)! / moment).toBeCloseTo(Math.sqrt(335 / 295), 6);
  });

  // the values NFSHP2.exe's 0x423f30 / 0x424080 / 0x4277d0 gave, run in an emulator on the same inputs
  it('adds the camber term to the size of the force at every slip angle, as the exe', () => {
    const tire = { ...nfs6Car(car911t()).frontTire, momentScale: 0.9, grip: 1.171 };
    expect(tireLateralForce(tire, 0, 3482, 0.03)).toBeCloseTo(-220.18078, 2);
    expect(tireAligningMoment(tire, 0, 3482, 0.03)).toBeCloseTo(33.02712, 3);
    expect(tireLateralForce(tire, 5, 3482)).toBeCloseTo(2917.74178, 2);
    expect(tireLateralForce(tire, 5, 3482, 0.03)).toBeCloseTo(3137.92255, 2);
    expect(tireAligningMoment(tire, 5, 3482, 0.03)).toBeCloseTo(136.23687, 3);
    expect(tireLateralForce(tire, -5, 3482, 0.03)).toBeCloseTo(-3137.92255, 2);
    // a 3° roll: 1.05 x 3 / 360 turn at the front, 1.02 x at the rear; at most 1/12 turn
    expect(camberOf(3, true)).toBeCloseTo((1.05 * 3) / 360, 9);
    expect(camberOf(-3, false)).toBeCloseTo((1.02 * 3) / 360, 9);
    expect(camberOf(60, true)).toBe(1 / 12);
    expect(camberOf(3, true) * 1.8).toBeCloseTo(0.01575, 6);
  });

  it('reads the curves at a smaller slip angle below 6 m/s and none below 0.25 m/s, as the exe', () => {
    expect(slowSpeedSlip(10, 0.1)).toBeNull();
    expect(slowSpeedSlip(10, 0.25)).toBeCloseTo(0.520945, 5);
    expect(slowSpeedSlip(10, 1)).toBeCloseTo(1.757343, 5);
    expect(slowSpeedSlip(10, 3)).toBeCloseTo(5.054406, 5);
    expect(slowSpeedSlip(10, -5)).toBeCloseTo(8.351469, 5);
    expect(slowSpeedSlip(10, 6)).toBe(10);
    const tire = nfs6Car(car911t()).frontTire;
    expect(tireLateralForce(tire, slowSpeedSlip(10, 3)!, 3482)).toBeCloseTo(2579.6155, 1);
  });

  it('turns the tyre forces round for negative scales, as the game', () => {
    const tire = nfs6Car(car911t()).frontTire;
    expect(tireLateralForce({ ...tire, forceScale: -1 }, 18, 4000)!).toBeLessThan(0);
    expect(tireLateralForce({ ...tire, slipAngleScale: -1 }, 18, 4000)!).toBeLessThan(0);
    expect(tireAligningMoment({ ...tire, slipAngleScale: -1 }, 4, 4000)!).toBeLessThan(0);
  });

  it("raises PeakFriction to the curve's peak at 4000 N, as CarIni_ReadTire 0x422550", () => {
    const peak = Math.max(...TIRE_TYPES[10].force);
    expect(peakFrictionOf(1.6, 10, 1.15)).toBeCloseTo(peak * 1.15 * 0.00025, 6);
    expect(peakFrictionOf(2, 10, 1.15)).toBe(2);
    expect(peakFrictionOf(1.6, 10, -1)).toBe(1.6);
    expect(peakFrictionOf(1.6, null, 1.15)).toBe(1.6);
    expect(nfs6Car(car911t()).frontTire.peakFriction).toBeCloseTo(peak * 1.15 * 0.00025, 6);
  });

  it("takes the road's friction from the surface table, the width factor clamped, as 0x4252a0", () => {
    expect(NFS6_SURFACES.length).toBe(23);
    expect(NFS6_SURFACES[NFS6_PAVED_SURFACE]).toEqual({ name: 'kPAVED_SURFACE', staticGrip: 1, slidingGrip: 0.95 });
    const car = nfs6Car(car911t());
    const paved = tireFriction(car.frontTire, NFS6_SURFACES[NFS6_PAVED_SURFACE]);
    expect(paved.static).toBeCloseTo(Math.sqrt(225 / 215) * car.frontTire.peakFriction, 6);
    expect(paved.sliding).toBeCloseTo(paved.static * 0.95, 6);
    // 295 mm: grip factor 1.17, the friction's clamped to 1.05
    const gravel = tireFriction(car.rearTire, NFS6_SURFACES[2]);
    expect(gravel.static).toBeCloseTo(0.8 * 1.05 * car.rearTire.peakFriction, 6);
    expect(gravel.sliding).toBeCloseTo(0.65 * 1.05 * car.rearTire.peakFriction, 6);
  });

  it('scales the forces above the static friction as the friction circle 0x427c50', () => {
    const friction = { static: 1.6, sliding: 1.52 };
    expect(frictionCircle(6000, 0, 100, 4000, friction)).toEqual({ lateral: 6000, longitudinal: 0, moment: 100 });
    expect(frictionCircle(6400, 0, 100, 4000, friction).lateral).toBe(6400);
    const over = frictionCircle(8000, 0, 100, 4000, friction);
    expect(over.lateral).toBeCloseTo(Math.sqrt(0.99 * 1.52 * 4000 * 8000), 3);
    expect(over.moment).toBeCloseTo((100 * 1.52 * 4000) / 8000, 6);
    // the combined force counts: a drive force takes its share
    const combined = frictionCircle(6000, 3000, 100, 4000, friction);
    const f = Math.hypot(6000, 3000);
    expect(combined.lateral).toBeCloseTo(6000 * Math.sqrt((0.99 * 1.52 * 4000) / f), 3);
    expect(combined.longitudinal).toBeCloseTo(3000 * Math.sqrt((0.99 * 1.52 * 4000) / f), 3);
  });

  it('adds the aerodynamic loads to the static wheel loads as 0x424660 / 0x424530', () => {
    const car = nfs6Car(car911t());
    expect(wheelLoadAtSpeed(car, true, 0)).toBe(staticWheelLoad(car, true));
    expect(wheelLoadAtSpeed(car, false, 0)).toBe(staticWheelLoad(car, false));
    const v = 50;
    const moment = 0.3517 * 0.9090909 * aeroDrag(car, v);
    expect(wheelLoadAtSpeed(car, true, -v)).toBeCloseTo(
      staticWheelLoad(car, true) - moment / (0.52 * 2.35) / 2 + frontDownforce(car, v) / 2,
      3,
    );
    expect(wheelLoadAtSpeed(car, false, v)).toBeCloseTo(
      staticWheelLoad(car, false) + moment / (0.48 * 2.35) / 2 + rearDownforce(car, v) / 2,
      3,
    );
    const lifting = nfs6Car({ ...car911t(), basic: { ...car911t().basic, BodyLiftCoefficient: 100 } });
    expect(wheelLoadAtSpeed(lifting, true, v)).toBeCloseTo(frontDownforce(lifting, v) / 2, 3);
  });

  // the loads NFSHP2.exe's 0x426e60 / 0x4271a0 gave in an emulator (static loads 3482 / 3772 N, no aero)
  it('moves load to the outer wheels in a turn and with the body roll, as 0x426e60 / 0x4271a0', () => {
    const data = car911t();
    Object.assign(data.basic, {
      AeroDragCoefficient: 0,
      AeroFrontDownforceCoefficient: 0,
      AeroRearDownforceCoefficient: 0,
    });
    data.tire_front.SectionWidth = data.tire_rear.SectionWidth = 215;
    const car = nfs6Car(data);
    const turn = (front: boolean, outer: boolean, lateralG: number, rollDeg: number, speed = 30) =>
      wheelLoadAtSpeed(car, front, speed, { lateralG, rollDeg, outer }) - staticWheelLoad(car, front);
    // 1 g: the radius the exe took was the 225 / 295 mm tyres', here both 215 mm, so compare the formula's parts
    const h = (r: number) => Math.max(0.3517 * 0.9090909 - 0.8 * r, 0);
    expect(turn(true, true, 1, 0)).toBeCloseTo(
      (G / 1.465) * h(car.frontRadius) * ((2 * staticWheelLoad(car, true)) / G),
      6,
    );
    expect(turn(false, false, 1, 0)).toBeCloseTo(
      -(G / 1.522) * h(car.rearRadius) * ((2 * staticWheelLoad(car, false)) / G),
      6,
    );
    // 3° of roll: the front wheels take the rear stiffness's share (338.5 N), the rear ones the front's (326.4 N)
    expect(turn(true, true, 0, 3)).toBeCloseTo(338.5, 0);
    expect(turn(true, false, 0, 3)).toBeCloseTo(-338.5, 0);
    expect(turn(false, true, 0, 3)).toBeCloseTo(326.4, 0);
    // no transfer at or below 6 m/s or 0.02 g, no roll shift below 0.25 m/s
    expect(turn(true, true, 1, 0, 5)).toBe(0);
    expect(turn(true, true, 0.01, 0)).toBe(0);
    expect(turn(true, true, 0, 3, 0.2)).toBe(0);
  });

  it('starts a wheel spinning above TractionCoefft x static friction x load, as 0x427dc0', () => {
    const tire = nfs6Car(car911t()).frontTire;
    expect(tire.tractionCoefft).toBe(0.4);
    expect(spinThreshold(tire, { static: 1.7 }, 3000)).toBeCloseTo(0.4 * 1.7 * 3000, 6);
  });

  it('computes the rolling resistance from RollingResistanceFactor, signed', () => {
    const car = nfs6Car(car911t());
    expect(staticWheelLoad(car, true) + staticWheelLoad(car, false)).toBeCloseTo((car.mass * G) / 2, 6);
    expect(rollingResistance(car, 1.5)).toBe(0);
    // the loads 0x426c20 reads include the aerodynamic ones
    const loads = wheelLoadAtSpeed(car, true, 30) + wheelLoadAtSpeed(car, false, 30);
    expect(rollingResistance(car, 30)).toBeCloseTo(rollingFactor(30) * 0.9 * 2 * loads, 6);
    expect(loads).toBeGreaterThan((car.mass * G) / 2);
    const data = car911t();
    data.tire_front.RollingResistanceFactor = -0.9;
    data.tire_rear.RollingResistanceFactor = -0.9;
    expect(rollingResistance(nfs6Car(data), 30)).toBeCloseTo(-rollingResistance(car, 30), 6);
  });
});

describe('Nfs6CarIniBlockUiComponent', () => {
  let fixture: ComponentFixture<Nfs6CarIniBlockUiComponent>;
  let component: Nfs6CarIniBlockUiComponent;
  let appendChanges: jasmine.Spy;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    await TestBed.configureTestingModule({
      imports: [Nfs6CarIniBlockUiComponent],
      providers: [
        { provide: MainService, useValue: { focusedResourceId$: new BehaviorSubject(null) } },
        {
          provide: ChangesService,
          useValue: {
            change$: new Subject<string>(),
            appendChanges,
            subscribeComponent: () => {},
            unsubscribeComponent: () => {},
          },
        },
      ],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(Nfs6CarIniBlockUiComponent);
    component = fixture.componentInstance;
    component.resourceId = 'car.ini';
    component.resourceSchema = { block_class_mro: 'Nfs6CarIni__IniFile__DataBlock', fields: [] };
    component.resourceData = car911t();
    fixture.detectChanges();
  });

  afterEach(() => moreDecimals$.next(false));

  it('summarizes the car', () => {
    const labels = component.tiles.map(t => t.label);
    expect(labels).toContain('Peak power');
    expect(component.tiles.find(t => t.label === 'Drive')!.value).toBe('AWD');
    expect(component.tiles.find(t => t.label === 'Mass')!.value).toBe('1,479 kg');
    expect(component.gears.length).toBe(8);
    expect(component.torqueSeries[0].points.length).toBe(25);
    expect(component.tires[1].size).toBe('295/30 R18');
    expect(component.tires[1].grip).toBeCloseTo(Math.sqrt(295 / 215), 6);
  });

  it("draws both axles' grip by slip angle through the friction circle and the rolling resistance", () => {
    // at 60 km/h the downforce keeps the 911's front curve below its friction on paved road, the rear one not
    expect(component.gripSpeedKmh).toBe(60);
    expect(component.gripSeries.map(s => s.id)).toEqual(['force0', 'moment0', 'force1', 'curve1', 'moment1']);
    expect(component.gripSeries[0].label).toContain('Front: High Performance');
    const car = nfs6Car(car911t());
    const load = wheelLoadAtSpeed(car, true, 60 / 3.6);
    const friction = tireFriction(car.frontTire, NFS6_SURFACES[NFS6_PAVED_SURFACE]);
    // at the curve's peak (18°) the circle lets less through than the curve
    const at18 = component.gripSeries[0].points.find(p => p.x === 18)!;
    expect(at18.y).toBeCloseTo(
      frictionCircle(tireLateralForce(car.frontTire, 18, load)!, 0, 0, load, friction).lateral,
      6,
    );
    const top = Math.max(...component.gripSeries[0].points.map(p => p.y));
    const peak = component.gripMarkers.find(m => m.id === 'peak0')!.value;
    expect(component.gripSeries[0].points.find(p => p.x === peak)!.y).toBe(top);
    expect(component.gripMarkers.find(m => m.id === 'friction0')!.value).toBeCloseTo(friction.static * load, 6);
    expect(component.gripMarkers.find(m => m.id === 'spin0')!.value).toBeCloseTo(0.4 * friction.static * load, 6);
    // the aligning moment as its size
    expect(Math.min(...component.gripSeries[1].points.map(p => p.y))).toBeGreaterThanOrEqual(0);
    expect(component.aeroSeries.map(s => s.id)).toContain('rolling');
  });

  it('draws the grip on another road, at a speed and in a turn', () => {
    const peak = () => Math.max(...component.gripSeries[0].points.map(p => p.y));
    const peakAngle = () => component.gripMarkers.find(m => m.id === 'peak0')!.value;
    const paved = peak();
    component.onGripSurface('2');
    expect(peak()).toBeLessThan(paved);
    component.onGripSurface(String(NFS6_PAVED_SURFACE));
    component.onGripSpeed('200');
    const car = nfs6Car(car911t());
    expect(component.gripSeries[0].label).toContain(`${fmt(wheelLoadAtSpeed(car, true, 200 / 3.6), 0)} N load`);
    expect(peak()).toBeGreaterThan(paved);
    // below 21.6 km/h the curve stretches out, below 0.9 km/h there's none
    component.onGripSpeed('60');
    const fast = peakAngle();
    component.onGripSpeed('10');
    expect(peakAngle()).toBeGreaterThan(fast);
    expect(component.gripNotice).toContain('21.6 km/h');
    component.onGripSpeed('');
    expect(component.gripSpeedKmh).toBe(0);
    expect(component.gripSeries).toEqual([]);
    expect(component.gripNotice).toContain('0.9 km/h');
    // a turn: the outer wheel more loaded than the inner one
    component.onGripSpeed('100');
    component.onGripLateralG('1.5');
    component.onGripRoll('4');
    expect(component.gripSeries[0].label).toContain('Front outer');
    const cornering = { lateralG: 1.5, rollDeg: 4, outer: true };
    expect(component.gripSeries[0].label).toContain(
      `${fmt(wheelLoadAtSpeed(car, true, 100 / 3.6, cornering), 0)} N load`,
    );
    component.onGripWheel('inner');
    expect(component.gripSeries[0].label).toContain('Front inner');
    expect(component.gripSeries[0].label).toContain(
      `${fmt(wheelLoadAtSpeed(car, true, 100 / 3.6, { ...cornering, outer: false }), 0)} N load`,
    );
  });

  it('writes a dragged torque point as one change', () => {
    const points = component.torqueSeries[0].points.map(p => ({ ...p }));
    points[5] = { x: 2500, y: 600 };
    component.onTorqueChange({ seriesId: 'torque', points, changed: [5] });
    expect(appendChanges).toHaveBeenCalledTimes(1);
    const change = appendChanges.calls.mostRecent().args[0];
    expect(change.op).toBe('set');
    expect(change.id).toBe('car.ini__engineblock/torqueCurve');
    expect(change.newValue[5]).toBe(600);
    expect(change.newValue[4]).toBe(505);
    expect(change.newValue[24]).toBeNull();
  });

  it('sets a missing gear value to null', () => {
    component.onGearInput('GearRatios', 7, '');
    const change = appendChanges.calls.mostRecent().args[0];
    expect(change.newValue[7]).toBeNull();
  });

  it('shows the derived values with two more decimals on View → More Decimals', fakeAsync(() => {
    const lock = () => component.tiles.find(t => t.label === 'Steering lock')!.value;
    // atan2(2.35, 5) = 25.1735°
    expect(lock()).toBe('25.2°');
    moreDecimals$.next(true);
    tick(20);
    expect(lock()).toBe('25.174°');
    moreDecimals$.next(false);
    tick(20);
    expect(lock()).toBe('25.2°');
  }));
});
