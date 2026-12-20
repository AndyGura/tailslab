// NFS Underground car types (GLOBALB chunk 0x34600, `NfsuCarTypeInfo`): Speed1.exe's formulas over its values, as
// nfs-web's C port has them (src/nfsu/nfsu-physics/src: engine.c, drivetrain.c, upgrades.c, playersteering.c) and the
// garage's display stats 0x580590 (from its disassembly). Units: tonnes, metres, seconds, kN and kN·m (the curves work
// as kN·m with the mass in tonnes), rpm

export type NfsuEngine = {
  idle_rpm: number;
  redline_rpm: number;
  max_rpm: number;
  inertia: number;
  torque_curve: number[];
  turbo_torque_curve: number[];
  friction_curve: number[];
};

export type NfsuDriveTrain = {
  shift_up_fraction: number;
  front_final_drive: number;
  rear_final_drive: number;
  rear_torque_split: number;
  clutch_stiffness: number;
  num_gears: number;
  clutch_rate: number;
  gear_ratios: number[];
};

// the physics of a car type (`NfsuCarTypeInfo` +0x110..+0x3c0) and of a ride (RideInfo + 0x60): the same layout
export type NfsuPhysics = {
  center_of_gravity: number[];
  wheels: any[];
  tires: any[];
  rigid_body: { mass: number; dimensions: number[]; inertia_tensor: number[]; yaw_inertia_scale: number };
  suspensions: any[];
  drive_train: NfsuDriveTrain;
  engine: NfsuEngine;
  aero: { drag: number; front_downforce: number; rear_downforce: number; downforce_factor: number };
  controls: any;
  nitrous: { tank_seconds: number; shots: number; unused_8: number; torque_factor: number };
};

export const RPM_PER_RAD = 9.549304; // 0x6ccb78
export const MPS_TO_MPH = 2.237; // 0x6cc9f0, the garage's
export const HP_TORQUE_FACTOR = 1.05; // 0x700024
export const HP_PER_KNM_RPM = 0.14044943; // 0x6ccbdc: hp = torque (kN·m) x rpm x it
export const REV_LIMIT_MARGIN = 50; // 0x6b7214: the rev limiter cuts above max_rpm - 50
export const SPEED_STEP = 1.3410819; // 0x6b5bd4: 3 mph, the garage's speed tables
export const DERIVED_MAX_SPEED = 98.346; // 0x6ba018: 220 mph
export const RATING_THRESHOLDS = [0, 280, 390, 500]; // 0x6b5bd8
export const QUARTER_MILE = 400.5; // 0x6ccbd8, m
export const ZERO_SIXTY_FACTOR = 1.2; // 0x6b5c0c
export const SPLIT_REAR_DRIVEN = 0.001;
export const SPLIT_FRONT_DRIVEN = 0.999;
// 0x6fff34: the nitrous torque shape over idle..redline (x the nitrous torque factor)
export const NITRO_CURVE = [0.3, 0.4, 0.45, 0.5, 0.55, 0.6, 0.7, 1, 0.7];
// the steering lock (degrees) over the forward speed 0..160 m/s: keyboard 0x700178, analog 0x7001a0; the keyboard's
// held input widens it by the hold table 0x700220 (1.45 at a full input)
export const STEER_KEYBOARD = [45, 23, 11, 5.5, 4, 3.1, 2.9, 2.9, 2.9, 2.9];
export const STEER_ANALOG = [45, 15, 11, 8, 7, 7, 7, 7, 7, 7];
export const STEER_HOLD_FULL = 1.45;
export const STEER_TABLE_MAX_SPEED = 160;
export const MAX_STEER = 45;

// the upgrade categories in the ride's order (RideInfo + 8 + 4 x category; the garage's MU_GaragePerformanceTuner)
export const UPGRADE_CATEGORIES = [
  'Weight reduction',
  'Suspension',
  'Engine',
  'Turbo',
  'Nitrous',
  'ECU',
  'Transmission',
  'Tires',
  'Brakes',
];
export const WEIGHT = 0;
export const SUSPENSION = 1;
export const ENGINE = 2;
export const TURBO = 3;
export const NITROUS = 4;
export const ECU = 5;
export const TRANSMISSION = 6;
export const TIRES = 7;
export const BRAKES = 8;

// 0x6f0fc0: the drive type rows (FWD, AWD, RWD by the rear torque split < 0.2 / <= 0.8 / above), 27 floats each; drift
// races re-tune the ride by them (RideInfo_ApplyUpgrades 0x57f2b0)
export const DRIVE_TYPE_ROWS = [
  [
    -14, -11, -7, 0.55, 0.55, 0, 0.2, 0.3, 0.5, 0, 0.05, 0.1, 0.15, 1, 0.95, 0.9, 0.85, 0.35, 0.175, 0.55, 0.7, 0.85, 1,
    1, 0, -0.7, -0.9,
  ],
  [
    -9, -7.5, -5, 0.55, 0.5, 0, 0.2, 0.3, 0.5, 0, 0.05, 0.1, 0.15, 1, 0.95, 0.9, 0.85, 0.35, 0.5, 5, 4.6, 4.3, 4, 1.2,
    0, -0.7, -0.9,
  ],
  [
    -10, -9, -8, 0.55, 0.6, 0, 0.15, 0.2, 0.3, 0, 0.05, 0.1, 0.15, 1, 0.95, 0.9, 0.85, 0.35, 0.825, 1.3, 1.35, 1.4, 1.4,
    1.1, 0, -0.7, -0.9,
  ],
];
export const DRIVE_TYPES = ['FWD', 'AWD', 'RWD'];

// Table::GetValue 0x583ea0: `data` evenly spaced from min to max, linear between the points, x truncated to its index
// (just below min it still interpolates the first two points: the exe's quirk), the ends held
export function tableValue(data: number[], min: number, max: number, x: number): number {
  const count = data.length;
  if (!count) return 0;
  if (count === 1 || max <= min) return data[0];
  const t = ((x - min) * (count - 1)) / (max - min);
  const i = Math.trunc(t);
  if (!(i >= 0)) return data[0];
  if (i >= count - 1) return data[count - 1];
  const f = t - Math.floor(t);
  return (1 - f) * data[i] + f * data[i + 1];
}

// x of point i of a curve over idle..max rpm
export const curveRpm = (e: NfsuEngine, i: number, count: number) =>
  count > 1 ? e.idle_rpm + ((e.max_rpm - e.idle_rpm) * i) / (count - 1) : e.idle_rpm;

// Engine::GetTotalEngineTorque 0x46cff0 at full throttle without nitrous, heat or catch-up: the curve, x 1.05 for HP
export const engineTorque = (e: NfsuEngine, rpm: number, isHp: boolean = false) =>
  tableValue(e.torque_curve, e.idle_rpm, e.max_rpm, rpm) * (isHp ? HP_TORQUE_FACTOR : 1);

// the engine braking torque at zero throttle (subtracted, x (1 - throttle))
export const frictionTorque = (e: NfsuEngine, rpm: number) => tableValue(e.friction_curve, e.idle_rpm, e.max_rpm, rpm);

// the nitrous' extra torque: the nitro curve over idle..redline x the torque factor (GetTotalEngineTorque)
export const nitrousTorque = (e: NfsuEngine, torqueFactor: number, rpm: number) =>
  tableValue(NITRO_CURVE, e.idle_rpm, e.redline_rpm, rpm) * torqueFactor;

// power in hp of a torque (kN·m) at an rpm, as the garage computes it
export const powerHp = (torque: number, rpm: number) => torque * rpm * HP_PER_KNM_RPM;

export const topGear = (d: NfsuDriveTrain) => (d.num_gears | 0) + 1;

// CalculateShiftPoints 0x46d1c0 with the optimal shift points (0x700030 = 1): up[1] the fraction of the range, up[g]
// for the forward gears 2..top - 1 the first rpm from the middle of idle..redline (50 rpm steps) where the next gear
// gives more wheel torque, else redline - 100; up[top] the redline; down[g + 1] = up[g] x next / ratio. The race adds a
// random offset of -100..0 to each (RandomizeShiftPoints)
export function shiftPoints(d: NfsuDriveTrain, e: NfsuEngine, optimal: boolean = true) {
  const up: number[] = [];
  const down: number[] = [];
  const torque = (rpm: number) => tableValue(e.torque_curve, e.idle_rpm, e.max_rpm, rpm);
  const fraction = (e.redline_rpm - e.idle_rpm) * d.shift_up_fraction + e.idle_rpm;
  up[1] = fraction;
  const n = (d.num_gears | 0) + 1;
  if (n <= 2) {
    up[2] = e.redline_rpm;
    return { up, down };
  }
  let g = 2;
  for (; g < n; g++) {
    const a = d.gear_ratios[g];
    const b = d.gear_ratios[g + 1];
    let u = fraction;
    if (optimal) {
      u = e.redline_rpm - 100;
      for (let x = (e.redline_rpm + e.idle_rpm) * 0.5; x < e.redline_rpm; x += 50) {
        const t2 = Math.abs(a) > 1e-5 ? (torque((x / a) * b) / a) * b : 0;
        if (t2 > torque(x)) {
          u = x;
          break;
        }
      }
    }
    up[g] = u;
    down[g + 1] = Math.abs(a) > 1e-5 ? (b / a) * u : 0;
  }
  up[g] = e.redline_rpm;
  return { up, down };
}

// the radius and final drive of the garage's speed tables (RideInfo_BuildDerivedTable 0x581b30, the display stats):
// the front and rear ones weighted by the rear torque split
export function driveRadius(p: NfsuPhysics): number {
  const split = p.drive_train.rear_torque_split;
  return split * (p.wheels[2]?.radius || 0) + (1 - split) * (p.wheels[0]?.radius || 0);
}

export function finalDrive(d: NfsuDriveTrain): number {
  const split = d.rear_torque_split;
  return (1 - split) * d.front_final_drive + split * d.rear_final_drive;
}

// road speed (m/s) at `rpm` in gear g, without slip (the garage's radius and final drive)
export function speedAt(p: NfsuPhysics, gear: number, rpm: number, d: NfsuDriveTrain = p.drive_train): number {
  const k = (Math.abs(d.gear_ratios[gear] || 0) * finalDrive(d) * RPM_PER_RAD) / (driveRadius(p) || 1);
  return k > 0 ? rpm / k : 0;
}

// the rpm in gear g at a road speed (m/s)
export function rpmAt(p: NfsuPhysics, gear: number, speed: number, d: NfsuDriveTrain = p.drive_train): number {
  return ((Math.abs(d.gear_ratios[gear] || 0) * finalDrive(d) * RPM_PER_RAD) / (driveRadius(p) || 1)) * speed;
}

// drive acceleration (m/s²) in gear g at `rpm`, full throttle, no slip or losses: torque x ratio x final drive / radius
// / mass
export function driveAccel(p: NfsuPhysics, gear: number, rpm: number, isHp: boolean = false): number {
  const d = p.drive_train;
  const r = driveRadius(p);
  const m = p.rigid_body.mass;
  return r && m ? (engineTorque(p.engine, rpm, isHp) * (d.gear_ratios[gear] || 0) * finalDrive(d)) / r / m : 0;
}

// Aerodynamics::ResolveForces 0x462f90: drag (kN) = v² x drag x (1 + (1 - throttle)), downforce (kN) = coefficient x v
export const dragForce = (drag: number, v: number, throttle: number = 1) => v * v * drag * (2 - throttle);

// the rear torque split's drive type (0x473fc0): 0 FWD < 0.2, 1 AWD <= 0.8, 2 RWD
export const driveType = (split: number) => (split > 0.8 ? 2 : split < 0.2 ? 0 : 1);

export type NfsuLevels = { level: number[]; unique: boolean[]; drift?: boolean };

export const stockLevels = (): NfsuLevels => ({ level: new Array(9).fill(0), unique: new Array(9).fill(false) });

const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v));

const applies = (level: number) => level > 0 && level < 4;

// RideInfo_ApplyUpgrades 0x57f2b0 -> PhysicsInfo_ApplyUpgrades 0x575960..: the physics of a ride of the car type `car`
// with the levels 1..3 of each category and the unique parts, re-tuned for a drift race (`drift`), with the body aero
// bonus. Also the levels of the derived aero categories 9 / 10
export function applyUpgrades(car: any, levels: NfsuLevels): { physics: NfsuPhysics; aeroLevel: number } {
  const lv = (c: number) => levels.level[c] | 0;
  const uq = (c: number) => !!levels.unique[c];
  const u = car.unique_upgrades;
  const dst: NfsuPhysics = clone({
    center_of_gravity: car.center_of_gravity,
    wheels: car.wheels,
    tires: car.tires,
    rigid_body: car.rigid_body,
    suspensions: car.suspensions,
    drive_train: car.drive_train,
    engine: car.engine,
    aero: car.aero,
    controls: car.controls,
    nitrous: car.nitrous,
  });
  // suspension 0x575a10: springs, wheel heights, the lowered centre of gravity
  if (applies(lv(SUSPENSION))) {
    const row = car.suspension_upgrades[lv(SUSPENSION) - 1];
    dst.suspensions = clone([row.front, row.rear]);
    for (const i of [0, 1]) dst.wheels[i].position[2] += row.front_wheel_raise;
    for (const i of [2, 3]) dst.wheels[i].position[2] += row.rear_wheel_raise;
    dst.center_of_gravity[2] -= row.lowering;
  }
  // tires 0x575a90
  if (applies(lv(TIRES))) {
    const row = car.tire_upgrades[lv(TIRES) - 1];
    dst.tires = clone([row.front, row.rear]);
  }
  if (uq(TIRES)) {
    dst.tires[0].lateral_grip += u.front_lateral_grip;
    dst.tires[0].longitudinal_grip += u.front_longitudinal_grip;
    dst.tires[1].lateral_grip += u.rear_lateral_grip;
    dst.tires[1].longitudinal_grip += u.rear_longitudinal_grip;
  }
  // (aero categories 10 and 9: 0 here, RideInfo_ApplyUpgrades clears them first)
  // brakes
  if (applies(lv(BRAKES))) {
    const row = car.brake_upgrades[lv(BRAKES) - 1];
    dst.controls.brake_torque = row.brake_torque;
    dst.controls.brake_balance = row.brake_balance;
    dst.controls.handbrake_torque = row.handbrake_torque;
  }
  if (uq(BRAKES)) dst.controls.brake_torque += u.brake_torque;
  // engine, ECU, turbo, nitrous 0x575bc0
  const e = dst.engine;
  for (const [c, rows] of [
    [ENGINE, car.engine_upgrades],
    [ECU, car.ecu_upgrades],
  ] as [number, any[]][]) {
    if (!applies(lv(c))) continue;
    const row = rows[lv(c) - 1];
    e.idle_rpm += row.idle_rpm;
    e.redline_rpm += row.redline_rpm;
    e.max_rpm += row.max_rpm;
    e.inertia += row.inertia;
    e.torque_curve = e.torque_curve.map((t, i) => t + row.torque_curve[i]);
    e.friction_curve = e.friction_curve.map((t, i) => t + row.friction_curve[i]);
  }
  if (applies(lv(TURBO))) e.turbo_torque_curve = [...car.turbo_upgrades[lv(TURBO) - 1].turbo_torque_curve];
  // the turbo curve goes into the torque curve, whatever the level
  e.torque_curve = e.torque_curve.map((t, i) => t + e.turbo_torque_curve[i]);
  for (let i = 0; i < 9; i++) {
    if (uq(ENGINE)) e.torque_curve[i] += u.engine_torque_curve[i];
    if (uq(ECU)) e.torque_curve[i] += u.ecu_torque_curve[i];
    if (uq(TURBO)) {
      e.torque_curve[i] += u.turbo_torque_curve[i];
      e.turbo_torque_curve[i] += u.turbo_torque_curve[i];
    }
  }
  if (applies(lv(NITROUS))) dst.nitrous = clone(car.nitrous_upgrades[lv(NITROUS) - 1]);
  if (uq(NITROUS)) dst.nitrous.torque_factor += u.nitrous_torque_factor;
  // transmission 0x576360: the row, its gear count recounted (the non-zero ratios from first on, at most 6)
  if (applies(lv(TRANSMISSION))) {
    const row = car.transmission_upgrades[lv(TRANSMISSION) - 1];
    let gears = 0;
    for (let i = 2; i < 8 && row.gear_ratios[i] !== 0; i++) gears++;
    dst.drive_train = { ...clone(row), num_gears: gears };
  }
  if (uq(TRANSMISSION)) dst.drive_train.rear_torque_split = u.rear_torque_split;
  // weight 0x576250: mass, centre of gravity x, yaw inertia scale, the box inertia of the dimensions
  let scale = 1;
  if (applies(lv(WEIGHT))) {
    const row = car.weight_upgrades[lv(WEIGHT) - 1];
    scale = row.mass_scale;
    dst.center_of_gravity[0] += row.center_of_gravity_x;
    dst.rigid_body.yaw_inertia_scale = row.yaw_inertia_scale;
  }
  if (uq(WEIGHT)) scale -= u.mass_scale;
  dst.rigid_body.mass = scale * car.rigid_body.mass;
  const [a, b, c] = boxInertia(dst.rigid_body.mass, ...(dst.rigid_body.dimensions as [number, number, number]));
  dst.rigid_body.inertia_tensor = [a, 0, 0, 0, 0, b, 0, 0, 0, 0, c, 0, 0, 0, 0, 1];
  // drift races: the drive type row re-tunes the weight and tires upgrades' effects and the torque split
  let f1 = 1;
  if (levels.drift) {
    const row = () => DRIVE_TYPE_ROWS[driveType(dst.drive_train.rear_torque_split)];
    const weight = lv(WEIGHT);
    const stock = car.rigid_body;
    dst.rigid_body.mass = row()[9 + weight] * (dst.rigid_body.mass - stock.mass) + stock.mass;
    dst.rigid_body.yaw_inertia_scale =
      (dst.rigid_body.yaw_inertia_scale - stock.yaw_inertia_scale) * row()[13 + weight] + stock.yaw_inertia_scale;
    const s = row()[5 + lv(TIRES)];
    for (const axle of [0, 1]) {
      const share = axle ? row()[4] : 1 - row()[4];
      for (const k of ['lateral_grip', 'longitudinal_grip']) {
        const st = car.tires[axle][k];
        dst.tires[axle][k] = (dst.tires[axle][k] - st) * share * s + st;
      }
    }
    f1 = row()[17];
    dst.drive_train.rear_torque_split = row()[18];
  }
  // the body aero bonus: the level 3 rows of categories 9 and 10 x (suspension + tires + weight levels) / 9
  const frac = (lv(SUSPENSION) + lv(TIRES) + lv(WEIGHT)) / 9;
  const a9 = car.aero_upgrades_9[2];
  const a10 = car.aero_upgrades_10[2];
  dst.aero.front_downforce += (a9.front_downforce + a10.front_downforce) * frac * f1;
  dst.aero.rear_downforce += (a10.rear_downforce + a9.rear_downforce) * frac * f1;
  dst.aero.downforce_factor += (a10.downforce_factor + a9.downforce_factor) * frac * f1;
  return { physics: dst, aeroLevel: Math.trunc(frac * 3) };
}

// RideInfo_BuildDerivedTable 0x581b30: the drive acceleration (m/s², drive force / mass) over the speed, gear by gear at
// the shift points (75 points 3 mph apart, the exe's quirks kept: a new gear's first point takes the rpm of the gear
// before, the last point is cleared), resampled to 64 points over 0..98.346 m/s
export function derivedTable(p: NfsuPhysics): number[] {
  const d = p.drive_train;
  const e = p.engine;
  const radius = driveRadius(p);
  const fd = finalDrive(d);
  const mass = p.rigid_body.mass;
  const { up } = shiftPoints(d, e);
  const buffer = new Array(76).fill(0);
  let g = 2;
  let n = 0;
  let speed = 0;
  do {
    const rpm = (1 / radius) * speed * (d.gear_ratios[g] || 0) * fd * RPM_PER_RAD;
    if (!(rpm < (up[g] ?? 0))) {
      g++;
      if (g >= (d.num_gears | 0) + 2) break;
    }
    const t = tableValue(e.torque_curve, e.idle_rpm, e.max_rpm, rpm);
    n++;
    buffer[n] = (t * (d.gear_ratios[g] || 0) * fd * (1 / radius)) / mass;
    speed += SPEED_STEP;
  } while (n < 0x4b);
  for (let i = n; i <= 0x4b; i++) buffer[i] = 0;
  const curve = buffer.slice(1, 76);
  const table: number[] = [];
  for (let i = 0; i < 64; i++) table.push(tableValue(curve, 0, DERIVED_MAX_SPEED, (DERIVED_MAX_SPEED * i) / 63));
  return table;
}

// the garage's rating (RideInfo_ApplyUpgrades 0x57f2b0): the area between the derived table and the drag / mass up to
// their crossing; rating 3 - k for the highest k with the sum above RATING_THRESHOLDS[k] (0 the strongest); traffic
// cars are rated 3 without a sum. Also RideInfo_GetTopSpeed 0x580240: the first speed (3 mph steps) where the drag
// passes the drive
export function rideRating(p: NfsuPhysics, table: number[], traffic: boolean) {
  let x = 0;
  let sum = 0;
  while (x <= DERIVED_MAX_SPEED) {
    const t = tableValue(table, 0, DERIVED_MAX_SPEED, x);
    const drag = (x * p.aero.drag * x) / p.rigid_body.mass;
    if (t < drag) break;
    sum += (t - drag) * SPEED_STEP;
    x += SPEED_STEP;
  }
  let rating: number | null = traffic ? 3 : null;
  if (!traffic) {
    for (let i = 3; i >= 0; i--) {
      if (sum > RATING_THRESHOLDS[i]) {
        rating = 3 - i;
        break;
      }
    }
  }
  return { rating, sum: traffic ? 0 : sum, topSpeed: x };
}

export type NfsuDisplayStats = {
  peakHp: number;
  peakHpRpm: number;
  zeroToSixty: number;
  quarterMile: number;
  quarterMileSpeed: number;
};

// RideInfo_ComputeDisplayStats 0x580590, the garage's figures: the peak power over idle..max rpm in 50 rpm steps, and a
// launch at full throttle in steps of 1/60 s without slip (the garage's radius and final drive, the derived table's
// gears at the shift points - 100 rpm, each shift a clutch out at 3 / s and in at 1.5 / s taking every other step, the
// drag v² x drag): the 0-60 mph time x 1.2, the 400.5 m time and speed. Capped at 120 s here (the exe runs until all
// three are reached)
export function displayStats(p: NfsuPhysics): NfsuDisplayStats {
  const e = p.engine;
  const d = p.drive_train;
  let peakHp = 0;
  let peakHpRpm = 0;
  for (let rpm = e.idle_rpm; rpm < e.max_rpm; rpm += 50) {
    const hp = tableValue(e.torque_curve, e.idle_rpm, e.max_rpm, rpm) * rpm * HP_PER_KNM_RPM;
    if (hp > peakHp) {
      peakHp = hp;
      peakHpRpm = rpm;
    }
  }
  const mass = p.rigid_body.mass;
  const fd = finalDrive(d);
  const invRadius = 1 / driveRadius(p);
  const { up } = shiftPoints(d, e);
  const dt = 1 / 60;
  const top = topGear(d);
  let g = 2;
  let v = 0;
  let t = 0;
  let dist = 0;
  let progress = 1;
  let engaged = true; // the clutch is going out (else in)
  let skip = false; // a shift step was taken: this step drives
  let zeroToSixty = 0;
  let quarterMile = 0;
  let quarterMileSpeed = 0;
  for (let step = 0; step < 120 * 60 && (!zeroToSixty || !quarterMile || !quarterMileSpeed); step++) {
    const ratio = g <= Math.min(top, 7) ? d.gear_ratios[g] || 0 : 0;
    const rpm = invRadius * v * ratio * fd * RPM_PER_RAD;
    let a = 0;
    if (skip || !(rpm >= (up[g] ?? Infinity) - 100)) {
      skip = false;
      a = mass ? (tableValue(e.torque_curve, e.idle_rpm, e.max_rpm, rpm) * ratio * fd * invRadius) / mass : 0;
    } else {
      skip = true;
      progress += dt * (engaged ? -3 : 1.5);
      if (progress > 0) {
        if (progress >= 1) {
          g++;
          progress = 1;
          engaged = true;
          skip = false;
        }
      } else {
        progress = 0;
        engaged = false;
      }
    }
    const dv = (a - (v * p.aero.drag * v) / mass) * dt;
    t += dt;
    dist += (v + 0.5 * dv) * dt;
    v += dv;
    if (!zeroToSixty && v * MPS_TO_MPH >= 60) zeroToSixty = ZERO_SIXTY_FACTOR * t;
    if (!quarterMile && dist >= QUARTER_MILE) {
      quarterMile = t;
      quarterMileSpeed = v;
    }
  }
  return { peakHp, peakHpRpm, zeroToSixty, quarterMile, quarterMileSpeed };
}

// the diagonal of the inertia tensor the weight upgrade writes into every ride (0x576250): the box of the dimensions
export const boxInertia = (mass: number, l: number, w: number, h: number) => [
  (mass / 12) * (w * w + h * h),
  (mass / 12) * (l * l + h * h),
  (mass / 12) * (l * l + w * w),
];

// Suspension::ComputeAuxiliaries 0x588580: spring force at a height (m, compression positive), without damping
export const springForce = (stiffness: number, progression: number, height: number) =>
  (Math.max(height, 0) * progression + 1) * stiffness * height;

// PlayerSteering::GetMaxAngle 0x460a80 / ComputeAngle 0x460970: the front wheels' angle at full lock (degrees) at a
// forward speed (m/s): the analog table, or the keyboard's widened by a held full input (full throttle, no brake, no
// counter-steering), at most 45, x steering_scale, at most 45
export function maxWheelAngle(speed: number, steeringScale: number, keyboard: boolean): number {
  const lock = keyboard
    ? Math.min(MAX_STEER, tableValue(STEER_KEYBOARD, 0, STEER_TABLE_MAX_SPEED, speed) * STEER_HOLD_FULL)
    : Math.min(MAX_STEER, tableValue(STEER_ANALOG, 0, STEER_TABLE_MAX_SPEED, speed));
  return Math.min(MAX_STEER, lock * steeringScale);
}

// turning circle radius (m) of the front wheel angle, Ackermann
export const turningRadius = (wheelbase: number, angleDeg: number) =>
  angleDeg > 0 ? wheelbase / Math.tan((angleDeg * Math.PI) / 180) : Infinity;

const clamp01 = (v: number) => Math.max(0, Math.min(1, v));

// the engine sounds' rpm (0x523c30): 10000 at the ride's max rpm
export const SOUND_RPM_MAX = 10000;
export const soundRpm = (rpm: number, maxRpm: number) => (maxRpm ? (rpm / maxRpm) * SOUND_RPM_MAX : 0);

// the gear change sound's volume at a sound rpm ("SND: Shift" 0x529100)
export const shiftSoundVolume = (volume: number, srpm: number) =>
  volume * Math.sin((0.1 + 0.9 * clamp01((srpm - 1500) / 6500)) * (Math.PI / 2));

// the engine voice's two layer volumes at a balance 0..1024, without load or a shift boost (0x5235a0 / 0x529cd0: B x
// table[balance / 2] >> 15, A x table[(1024 - balance) / 2] >> 15, the table 0x6f7220 of 32767 x cos(i / 512 x 90
// degrees); here without the integer rounding)
export const layerVolumes = (a: number, b: number, balance: number) => {
  const t = (Math.max(0, Math.min(1024, balance)) / 1024) * (Math.PI / 2);
  return { a: a * Math.sin(t), b: b * Math.cos(t) };
};

// a sound ramp segment (Ramp_AddSegment 0x532670): linear (0), squared (2) or 1 - (1 - t)² (3), a duration of 0 or less
// taken as 10 ms
const RAMP_CURVES: { [curve: number]: (t: number) => number } = { 0: t => t, 2: t => t * t, 3: t => 1 - (1 - t) ** 2 };

// the player car's sound rpm over a gear change, in ms from the shift (the sequence 0x5292b0 (up) / 0x5293e0 (down)
// starts and 0x529530 steps, each step the frame after the previous ramp ends: not drawn), from the sound rpm `from` to
// the new gear's `to`, the engine rpm taken as the new gear's at once and held. Up (from sound rpm 3000 only, else no
// sequence: the sound follows the engine): a linear drop by shift_up_rpm_drop, then a jump to to + overshoot settling
// linearly to it. Down (not into neutral): a linear drop, a blip to to + shift_down_blip (curve 3), a fall by
// shift_down_blip_drop (curve 2), both x 0.7 into a gear below 2nd (new gear index < 3), then linearly to `to` over
// |difference| x shift_down_settle_rate ms, at most 800
export function shiftSoundSequence(
  s: any,
  from: number,
  to: number,
  up: boolean,
  newGear: number,
): { t: number; rpm: number }[] {
  const points = [{ t: 0, rpm: from }];
  let t = 0;
  const ramp = (start: number, end: number, ms: number, curve: number) => {
    const d = ms > 0 ? ms : 10;
    for (let k = 1; k <= 20; k++) {
      const f = k / 20;
      points.push({ t: t + d * f, rpm: start + (end - start) * RAMP_CURVES[curve](f) });
    }
    t += d;
    return end;
  };
  if (up ? from < 3000 : newGear === 1) return [{ t: 0, rpm: to }];
  if (up) {
    ramp(from, from - s.shift_up_rpm_drop, s.shift_up_drop_time, 0);
    points.push({ t, rpm: to + s.shift_up_rpm_overshoot });
    ramp(to + s.shift_up_rpm_overshoot, to, s.shift_up_settle_time, 0);
  } else {
    const k = newGear < 3 ? 0.7 : 1;
    let r = ramp(from, from - s.shift_down_rpm_drop, s.shift_down_drop_time, 0);
    r = ramp(r, to + s.shift_down_blip, s.shift_down_blip_time * k, 3);
    r = ramp(r, r - s.shift_down_blip_drop, s.shift_down_blip_drop_time * k, 2);
    ramp(r, to, Math.min(Math.abs(r - to) * s.shift_down_settle_rate, 800), 0);
  }
  return points;
}

// the camera views' types (the key the drive cameras look a view up by, 0x47d680) and fields of view (0x6fbdf4)
export const VIEW_TYPES = ['far chase', 'near chase', 'bumper', "driver's seat", 'high chase'];
export const viewFov = (type: number) => (type === 2 || type === 3 ? 90 : 71.5);
export const angle16ToDeg = (a: number) => (a * 360) / 0x10000;
export const degToAngle16 = (deg: number) => Math.max(-0x8000, Math.min(0x7fff, Math.round((deg * 0x10000) / 360)));

// the point a camera view looks at in car coordinates (x forward, z up; 0x48b8c0 without the run-time pitch offset):
// an outside view (types 0, 1, 4) at the car's centre line, an inside one (2, 3) one metre ahead of its eye
export function viewTarget(view: { type: number; pitch: number; distance: number; height: number }): [number, number] {
  const tan = Math.tan((angle16ToDeg(view.pitch) * Math.PI) / 180);
  return view.type === 2 || view.type === 3
    ? [view.distance + 1, view.height - tan]
    : [0, view.height + view.distance * tan];
}

// the drag race tachometer's needle angle (degrees) at an rpm (0x4a57d0)
export function tachNeedle(rpm: number, maxRpm: number, minAngle: number, maxAngle: number): number {
  const span = maxAngle - minAngle + (maxAngle <= minAngle ? 360 : 0);
  let a = minAngle + span * clamp01(maxRpm ? rpm / maxRpm : 0);
  if (a > 360) a -= 360;
  if (a < -360) a += 360;
  return a;
}
