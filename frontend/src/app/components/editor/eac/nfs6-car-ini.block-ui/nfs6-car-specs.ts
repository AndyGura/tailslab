// NFS Hot Pursuit 2 PC car physics (car.ini, car_hp.ini, car_cop.ini, carracer.ini: Nfs6CarIni in
// resources/eac/nfs6_car_specs.py) as NFSHP2.exe computes from it. Every function cites the exe code it follows; the
// field descriptions of the Python definition say the same: keep the two in sync

export const G = 9.81;
// air density / 2 of the drag and lift (0x424660, 0x65db98)
export const HALF_AIR_DENSITY = 0.601;
// the automatic gearbox's air drag constant (0x415780, 0x65d888)
export const SHIFT_AIR_DRAG = 0.5905;
export const TORQUE_STEP_RPM = 500;
export const TORQUE_ENTRIES = 25;
// HCVehicle_Steering 0x4286f0: TurninRamp / TurnoutRamp per physics step
export const RAMP_SCALE = 1 / 128;
// each brake section adds 8 kg, each tyre section 12 kg (0x422bd0, 0x4222c0)
export const BRAKES_AND_TYRES_KG = 2 * 8 + 2 * 12;
// engine inertia per FlyWheelInertiaFactor, kg m^2 (HCVehicle_SetupDrivetrain 0x415d30)
export const ENGINE_INERTIA = 0.18076808750629425;
export const MAX_RPM = 12000;

// the built-in tyre table 0x691890 (13 records of 0xe8 bytes), indexed by TypeCode: the name, a base type (0 to 4,
// which CarIni_ReadTire 0x422550 copies to the tyre record +0x110) and two curves of 25 entries by slip angle, the
// lateral force (N) and the aligning moment (N·m); CarIni_ReadTire copies them after a 0 (+0x38, +0xa0)
export type Nfs6TireType = { name: string; kind: number; force: number[]; moment: number[] };
export const TIRE_TYPES: Nfs6TireType[] = [
  {
    name: 'Bias Ply',
    kind: 0,
    force: [
      697, 1326, 1846, 2250, 2551, 2771, 2931, 3048, 3134, 3198, 3246, 3283, 3312, 3334, 3351, 3365, 3376, 3385, 3376,
      3365, 3351, 3330, 3308, 3275, 3236,
    ],
    moment: [
      13.7, 27.9, 40.8, 48.4, 48.1, 41.6, 32.9, 24.4, 17.2, 11.4, 6.8, 3.1, 0.2, -2.2, -4.1, -5.7, -7, -8.2, -9.1, -10,
      -10.7, -11.3, -11.9, -12.4, -12.8,
    ],
  },
  {
    name: 'Bias Belted',
    kind: 1,
    force: [
      1770, 3200, 4235, 4975, 5525, 5950, 6290, 6575, 6800, 7010, 7190, 7345, 7400, 7450, 7500, 7550, 7600, 7650, 7700,
      7750, 7800, 7850, 7900, 7950, 8000,
    ],
    moment: [
      0, 80, 120, 160, 200, 240, 240, 280, 300, 320, 340, 360, 380, 400, 420, 440, 400, 360, 300, 240, 200, 160, 120,
      60, 0,
    ],
  },
  {
    name: 'Radial',
    kind: 2,
    force: [
      1395, 2587, 3441, 3940, 4160, 4200, 4142, 4037, 3914, 3791, 3672, 3562, 3462, 3370, 3287, 3212, 3144, 3082, 3026,
      2975, 2928, 2885, 2845, 2809, 2775,
    ],
    moment: [
      0, 0, 0, 10, 20, 40, 80, 120, 160, 200, 240, 280, 320, 360, 400, 440, 480, 520, 560, 600, 640, 680, 720, 760, 800,
    ],
  },
  {
    name: 'Performance',
    kind: 3,
    force: [
      1690, 2930, 3650, 4000, 4150, 4200, 4210, 4200, 4190, 4180, 4170, 4160, 4150, 4140, 4130, 4120, 4110, 4100, 4080,
      4060, 4040, 4020, 4000, 3960, 3920,
    ],
    moment: [
      62.5, 88.2, 92, 77.2, 62.5, 47.8, 36.4, 29.6, 24.4, 20.2, 16.9, 14.2, 11.9, 10, 8.4, 7, 5.8, 4.8, 3.9, 3, 2.3,
      1.6, 1, 0.5, -0.1,
    ],
  },
  {
    name: 'Stock Car',
    kind: 4,
    force: [
      2180, 4010, 5350, 6260, 6860, 7240, 7480, 7630, 7720, 7770, 7790, 7800, 7790, 7770, 7750, 7720, 7690, 7650, 7610,
      7570, 7530, 7490, 7450, 7410, 7370,
    ],
    moment: [
      65.1, 102, 110, 104, 92.6, 80.7, 70, 60.7, 52.7, 45.9, 40.1, 35.2, 30.9, 27.1, 23.8, 20.9, 18.3, 16, 14, 12.1,
      10.4, 8.8, 7.4, 6.1, 4.9,
    ],
  },
  {
    name: 'Bias Ply Rain',
    kind: 0,
    force: [
      767, 1459, 2031, 2475, 2806, 3048, 3224, 3353, 3447, 3518, 3571, 3611, 3643, 3667, 3686, 3702, 3714, 3724, 3714,
      3702, 3686, 3663, 3639, 3603, 3560,
    ],
    moment: [
      15.1, 30.7, 44.9, 53.2, 52.9, 45.8, 36.2, 26.8, 18.9, 12.5, 7.5, 3.4, 0.2, -2.4, -4.5, -6.3, -7.7, -9, -10, -11,
      -11.8, -12.4, -13.1, -13.6, -14.1,
    ],
  },
  {
    name: 'Bias Belted Rain',
    kind: 1,
    force: [
      975, 1760, 2329, 2736, 3038, 3273, 3460, 3615, 3744, 3857, 3953, 4039, 3994, 3949, 3905, 3861, 3817, 3773, 3729,
      3685, 3641, 3597, 3553, 3509, 3465,
    ],
    moment: [
      31.1, 59.3, 80.6, 91.9, 93, 86.6, 76.5, 65.2, 54.6, 44.9, 36.6, 29.5, 23.3, 18.2, 13.6, 9.8, 6.5, 3.5, 1, -1.3,
      -3.3, -5.2, -6.7, -8.3, -9.6,
    ],
  },
  {
    name: 'Radial Rain',
    kind: 2,
    force: [
      1395, 2587, 3441, 3940, 4160, 4200, 4142, 4037, 3914, 3791, 3672, 3562, 3462, 3370, 3287, 3212, 3144, 3082, 3026,
      2975, 2928, 2885, 2845, 2809, 2775,
    ],
    moment: [
      41.2, 77.5, 83.5, 63.2, 40.4, 23.3, 11.6, 3.5, -2.3, -6.6, -9.8, -12.3, -14.2, -15.8, -17.2, -18.3, -19.2, -20,
      -20.7, -21.3, -21.8, -22.3, -22.7, -23.1, -23.4,
    ],
  },
  {
    name: 'Performance Rain',
    kind: 3,
    force: [
      1690, 3606, 4492, 4923, 5180, 5169, 5182, 5135, 5089, 5042, 4996, 4949, 4903, 4856, 4810, 4763, 4717, 4670, 4624,
      4577, 4531, 4484, 4438, 4391, 4345,
    ],
    moment: [
      62.5, 88.2, 92, 77.2, 62.5, 47.8, 36.4, 29.6, 24.4, 20.2, 16.9, 14.2, 11.9, 10, 8.4, 7, 5.8, 4.8, 3.9, 3, 2.3,
      1.6, 1, 0.5, -0.1,
    ],
  },
  {
    name: 'Eagle GTS',
    kind: 4,
    force: [
      1459, 2680, 3542, 4058, 4315, 4408, 4408, 4359, 4286, 4204, 4121, 4041, 3965, 3894, 3828, 3768, 3712, 3661, 3613,
      3570, 3530, 3492, 3458, 3426, 3396,
    ],
    moment: [
      42.3, 65.2, 56.8, 38.7, 23.9, 13.7, 6.7, 1.7, -2, -4.7, -6.9, -8.6, -10, -11.1, -12.1, -12.9, -13.6, -14.2, -14.7,
      -15.2, -15.6, -16, -16.3, -16.6, -16.9,
    ],
  },
  {
    name: 'High Performance',
    kind: 3,
    force: [
      1240, 1860, 2915, 3970, 4940, 5415, 5620, 5690, 5700, 5650, 5600, 5550, 5500, 5440, 5390, 5340, 5290, 5240, 5190,
      5140, 5090, 5030, 4980, 4930, 4880,
    ],
    moment: [60, 110, 115, 95, 80, 60, 50, 40, 30, 25, 20, 18, 15, 12, 10, 9, 7, 6, 0, 0, 0, 0, 0, 0, 0],
  },
  {
    name: 'T7000 Radial',
    kind: 2,
    force: [
      1395, 2587, 3441, 3940, 4160, 4200, 4142, 4037, 3914, 3791, 3672, 3562, 3462, 3370, 3287, 3212, 3144, 3082, 3026,
      2975, 2928, 2885, 2845, 2809, 2775,
    ],
    moment: [
      41.2, 77.5, 83.5, 63.2, 40.4, 23.3, 11.6, 3.5, -2.3, -6.6, -9.8, -12.3, -14.2, -15.8, -17.2, -18.3, -19.2, -20,
      -20.7, -21.3, -21.8, -22.3, -22.7, -23.1, -23.4,
    ],
  },
  {
    name: 'MVD HP Radial Type II',
    kind: 3,
    force: [
      2025, 5050, 8425, 7500, 6630, 5100, 4280, 3820, 3540, 3360, 3230, 3140, 3070, 3020, 2975, 2940, 2910, 2885, 2865,
      2850, 2830, 2820, 2810, 2800, 2780,
    ],
    moment: [
      91.4, 207.7, 271.4, 230.7, 162, 109, 73.6, 50.1, 34, 22.7, 14.3, 8.1, 3.2, -0.6, -3.7, -6.2, -8.3, -10.1, -11.6,
      -12.9, -14, -15, -15.9, -16.6, -17.3,
    ],
  },
];

// the tyre types' names in a picker, with the types of the same curves: the table repeats some (7 and 11 are one
// record but for the name, 2 has their lateral force curve, 3 and 8 one aligning moment curve)
export const TIRE_TYPE_LABELS: string[] = TIRE_TYPES.map((type, i) => {
  const same = (a: number[], b: number[]) => a.every((v, k) => v === b[k]);
  const lateral = TIRE_TYPES.flatMap((other, j) => (j !== i && same(other.force, type.force) ? [j] : []));
  const twins = lateral.filter(j => same(TIRE_TYPES[j].moment, type.moment) && TIRE_TYPES[j].kind === type.kind);
  const partly = lateral.filter(j => !twins.includes(j));
  const moment = TIRE_TYPES.flatMap((other, j) =>
    j !== i && !lateral.includes(j) && same(other.moment, type.moment) ? [j] : [],
  );
  const notes = [
    ...(twins.length ? [`same as ${twins.join(', ')}`] : []),
    ...(partly.length ? [`lateral force as ${partly.join(', ')}`] : []),
    ...(moment.length ? [`aligning moment as ${moment.join(', ')}`] : []),
  ];
  return `${i} ${type.name}` + (notes.length ? ` (${notes.join('; ')})` : '');
});

// HCVehicle_SetupInertia 0x415570: (pitch, roll) factors of the inertia by BodyShape
export const bodyShapeFactors = (shape: number): { pitch: number; roll: number } => {
  if (shape === 1 || shape === 3 || shape === 7) return { pitch: 0.6, roll: 0.7 };
  if (shape === 4 || shape === 5) return { pitch: 0.65, roll: 0.85 };
  if (shape === 6) return { pitch: 0.65, roll: 0.8 };
  return { pitch: 0.83, roll: 0.84 };
};

const num = (v: any, fallback: number) => (typeof v === 'number' && isFinite(v) ? v : fallback);

// CarIni_ReadEngine 0x4218b0: the curve as the game keeps it. A missing entry is 0; past the last non-zero entry the
// curve falls: each entry the last one times r, r squared every step, r = the last decrease ratio (0.8 without one)
export const gameTorqueCurve = (curve: (number | null | undefined)[]): number[] => {
  const out: number[] = [];
  let last = 0;
  let lastIndex = 0;
  let ratio = 0.8;
  for (let i = 0; i < TORQUE_ENTRIES; i++) {
    const v = num(curve[i], 0);
    out.push(v);
    if (v !== 0) {
      if (last !== 0 && v < last) ratio = v / last;
      last = v;
      lastIndex = i;
    }
  }
  for (let i = lastIndex + 1; i < TORQUE_ENTRIES; i++) {
    last = ratio * last;
    ratio = ratio * ratio;
    out[i] = last;
  }
  return out;
};

// Engine_TorqueAtRpm 0x41fde0 over the game's curve
export const torqueAt = (curve: number[], rpm: number, redLine: number): number => {
  const r = Math.trunc(rpm);
  const i = Math.max(0, Math.trunc(r / TORQUE_STEP_RPM));
  const a = curve[Math.min(i, curve.length - 1)] ?? 0;
  const t = r - i * TORQUE_STEP_RPM;
  if (i <= Math.trunc(redLine / TORQUE_STEP_RPM)) {
    const b = curve[Math.min(i + 1, curve.length - 1)] ?? 0;
    return (b - a) * t * 0.002 + a;
  }
  const v = (-a / (redLine - i * TORQUE_STEP_RPM)) * t + a;
  return v <= 0 ? 0 : v;
};

export const powerKw = (torqueNm: number, rpm: number) => (torqueNm * rpm) / 9549.2966;
export const KW_TO_HP = 1.3410221;

// HCVehicle_SetupWheels 0x414a50: tyre radius, m
export const tireRadius = (sectionWidthMm: number, aspectRatio: number, wheelDiameterIn: number) =>
  (num(sectionWidthMm, 0) * 0.001 * num(aspectRatio, 0) * 0.01 * 2 + num(wheelDiameterIn, 0) * 0.0254) * 0.5;

export type Nfs6Car = {
  mass: number;
  wheelBase: number;
  frontTrack: number;
  rearTrack: number;
  height: number;
  frontGripBias: number;
  heightOfGravity: number;
  frontRollStiffness: number;
  rearRollStiffness: number;
  drag: number;
  frontDownforce: number;
  rearDownforce: number;
  lift: number;
  speedGovernor: number;
  turningCircle: number;
  turnIn: number;
  turnOut: number;
  baseDampingVelocity: number;
  rangeDampingVelocity: number;
  dampingLimit: number;
  minRpm: number;
  redLine: number;
  torque: number[];
  gears: number;
  ratios: number[];
  efficiencies: number[];
  finalGear: number;
  shiftPoint: number;
  automatic: boolean;
  rearRadius: number;
  frontRadius: number;
  // tyre widths over 215 mm add to the drag coefficient (CarIni_ReadTire 0x4222c0)
  dragWithTires: number;
  frontTire: Nfs6Tire;
  rearTire: Nfs6Tire;
};

// a tyre section's keys the force lookups read (CarIni_ReadTire 0x422550; missing: TypeCode none, PeakFriction 1.6,
// TractionCoefft 0.4, the others 1), PeakFriction raised to its floor and the wheels' grip factor of its SectionWidth
// (`tireGripFactor`)
export type Nfs6Tire = {
  typeCode: number | null;
  forceScale: number;
  slipAngleScale: number;
  momentScale: number;
  rollingResistance: number;
  peakFriction: number;
  tractionCoefft: number;
  grip: number;
};

const sectionOf = (data: any, name: string) => (data && data[name]) || {};

// CarIni_ReadTire 0x422a63: PeakFriction raised to the largest entry of the type's lateral force curve x ForceScale x
// 0.00025 (the friction of the curve's peak at a 4000 N load)
export const peakFrictionOf = (peakFriction: number, typeCode: number | null, forceScale: number) => {
  const type = typeCode === null ? undefined : TIRE_TYPES[typeCode];
  return (type?.force ?? []).reduce((max, entry) => Math.max(max, forceScale * entry * 0.00025), peakFriction);
};

const tireOf = (t: any): Nfs6Tire => {
  const typeCode = typeof t.TypeCode === 'number' ? t.TypeCode : null;
  const forceScale = num(t.ForceScale, 1);
  return {
    typeCode,
    forceScale,
    slipAngleScale: num(t.SlipAngleScale, 1),
    momentScale: num(t.AligningMomentScale, 1),
    rollingResistance: num(t.RollingResistanceFactor, 1),
    peakFriction: peakFrictionOf(num(t.PeakFriction, 1.6), typeCode, forceScale),
    tractionCoefft: num(t.TractionCoefft, 0.4),
    grip: tireGripFactor(t.SectionWidth),
  };
};

// the tyre records CarIni_ReadTire 0x4222c0 fills: [tire_front] then [tire_rear], each into the record of its
// `attach` (10 front, any other value rear), so with the same value in both [tire_rear] wins and the other record
// keeps its constructed values (0x423e20: zeros, scales 1: here an empty section). A missing attach fails the car's
// load: here the section's own axle
export const tireRecords = (tireFront: any, tireRear: any): { front: any; rear: any } => {
  const records: { front: any; rear: any } = { front: {}, rear: {} };
  for (const [section, axle] of [
    [tireFront, 10],
    [tireRear, 11],
  ]) {
    if (num(section.attach, axle) === 10) records.front = section;
    else records.rear = section;
  }
  return records;
};

// the values the game derives from car.ini data (missing keys take the readers' defaults; a missing required key,
// which fails the game's load, a display value)
export const nfs6Car = (data: any, automatic = true): Nfs6Car => {
  const basic = sectionOf(data, 'basic');
  const engine = sectionOf(data, 'engineblock');
  const trans = sectionOf(data, 'transmission');
  const rear = sectionOf(data, 'rearend');
  const tireFront = sectionOf(data, 'tire_front');
  const tireRear = sectionOf(data, 'tire_rear');
  const { front, rear: back } = tireRecords(tireFront, tireRear);
  // CarIni_ReadEngine 0x4218b0: MinRPM and RedLine share a variable; a missing MinRPM skips the RedLine read (0), a
  // missing RedLine takes MinRPM's value
  const minRpm = num(engine.MinRPM, 0);
  const redLine = typeof engine.MinRPM !== 'number' ? 0 : num(engine.RedLine, minRpm);
  const extraDrag = (w: any) => {
    const width = num(w, 0);
    return width > 215 ? Math.min(Math.max((width - 215) * 0.00004, 0), 0.005) : 0;
  };
  const drag = num(basic.AeroDragCoefficient, 0);
  return {
    mass: num(basic.Mass, 0) + BRAKES_AND_TYRES_KG,
    wheelBase: num(basic.WheelBase, 0),
    frontTrack: num(basic.FrontTrackWidth, 0),
    rearTrack: num(basic.RearTrackWidth, 0),
    height: num(basic.VehicleHeight, 0),
    frontGripBias: num(basic.FrontGripBias, 0.5),
    heightOfGravity: num(basic.HeightOfGravity, 0),
    frontRollStiffness: num(basic.FrontRollStiffness, 0),
    rearRollStiffness: num(basic.RearRollStiffness, 0),
    drag,
    dragWithTires: drag + extraDrag(tireFront.SectionWidth) + extraDrag(tireRear.SectionWidth),
    frontDownforce: num(basic.AeroFrontDownforceCoefficient, 0),
    rearDownforce: num(basic.AeroRearDownforceCoefficient, 0),
    lift: num(basic.BodyLiftCoefficient, 0),
    speedGovernor: num(basic.SpeedGovernor, 0),
    turningCircle: num(basic.TurningCircleRadius, 0),
    turnIn: num(basic.TurninRamp, 0),
    turnOut: num(basic.TurnoutRamp, 0),
    baseDampingVelocity: num(basic.BaseDampingVelocity, 8.9406),
    rangeDampingVelocity: num(basic.RangeDampingVelocity, 22.3515),
    dampingLimit: num(basic.DampingLimit, 1),
    minRpm,
    redLine,
    torque: gameTorqueCurve(engine.torqueCurve || []),
    gears: num(trans.NumberOfGears, 0),
    ratios: (trans.GearRatios || []).map((v: any) => num(v, 0)),
    efficiencies: (trans.GearEfficiency || []).map((v: any) =>
      Math.min(Math.max(num(v, 1) * (automatic ? 0.97 : 1), 0), 1),
    ),
    finalGear: Math.max(num(rear.FinalGearRatio, 0), num(rear.FrontFinalGearRatio, 0)),
    shiftPoint: Math.min(Math.max(num(trans.GearShiftPointCoefficient, 0.9), 0.75), 1.2),
    automatic,
    frontRadius: tireRadius(front.SectionWidth, front.AspectRatio, front.WheelDiameter),
    rearRadius: tireRadius(back.SectionWidth, back.AspectRatio, back.WheelDiameter),
    frontTire: tireOf(front),
    rearTire: tireOf(back),
  };
};

// a wheel's static load, N: mass x 9.81 x the axle's share (FrontGripBias) / 2, the load 0x425c30 starts each physics
// step from, on a level road at rest (0x419a40 computes the same)
export const staticWheelLoad = (car: Nfs6Car, front: boolean) =>
  car.mass * G * (front ? car.frontGripBias : 1 - car.frontGripBias) * 0.5;

// the lookups' position on a curve at a slip angle (degrees): the angle in turns x SlipAngleScale x 180 (0x423f30,
// 0x424080), so entry i of the table lies at (i + 1) x 2° / SlipAngleScale
export const tireCurvePosition = (tire: Nfs6Tire, slipDeg: number) => (slipDeg / 360) * tire.slipAngleScale * 180;
export const TIRE_CURVE_ENTRIES = 25;

// the curve between the entries around |position|, capped at the last one; the 0 put before the entries is position 0
export const tireCurveAt = (curve: number[], position: number): number => {
  const x = Math.min(Math.abs(position), TIRE_CURVE_ENTRIES);
  const i = Math.floor(x);
  const a = i === 0 ? 0 : curve[i - 1];
  const b = curve[Math.min(i, TIRE_CURVE_ENTRIES - 1)];
  return (b - a) * (x - i) + a;
};

const clamp = (v: number, min: number, max: number) => Math.min(Math.max(v, min), max);

// 0x423f30: the lateral force curve x clamp((1.24533 - 0.242574 k) k + 0.00726, 0, 1.65), k = clamp(load x 0.00025,
// 0, 2.5): about 1 at 4000 N
export const tireForceLoadFactor = (load: number) => {
  const k = clamp(load * 0.00025, 0, 2.5);
  return clamp((1.24533 - 0.242574 * k) * k + 0.00726, 0, 1.65);
};

// 0x424080: the aligning moment curve x k up to k = 1, above it clamp(2.83 k - 2, 1, 5), k = load x 0.00025
export const tireMomentLoadFactor = (load: number) => {
  const k = load * 0.00025;
  return k <= 1 ? Math.max(k, 0) : clamp(2.83 * k - 2, 1, 5);
};

// HCVehicle_SetupWheels 0x414a50: the grip factor of the axle's wheels (+0x10c), clamp(√(SectionWidth / 215), 0.9,
// 1.5), which the lateral force and the aligning moment are multiplied by (0x423f30, 0x424080): × 1 at 215 mm, 0.9 up
// to 174 mm, 1.5 from 484 mm
export const tireGripFactor = (sectionWidthMm: number) =>
  clamp(Math.sqrt((Math.max(num(sectionWidthMm, 0), 0) * 0.001) / 0.215), 0.9, 1.5);

// 0x423f30: a wheel's lateral force, N, at a slip angle (degrees) and wheel load, times its grip factor, plus the
// camber term (the wheel's +0x18, turns: `camberOf`) × 180 × 0.01 × load added to the size before the sign, so it adds
// grip at every slip angle. Signed as the slip (the game's is against it; at 0 the game's sign is kept, so the camber
// term points against a positive slip). A negative ForceScale or SlipAngleScale turns it round, as in the game. null:
// TypeCode out of the table. Checked against the exe's code run in an emulator (100k inputs)
export const tireLateralForce = (tire: Nfs6Tire, slipDeg: number, load: number, camber = 0): number | null => {
  const type = tire.typeCode === null ? undefined : TIRE_TYPES[tire.typeCode];
  if (!type) return null;
  const position = tireCurvePosition(tire, slipDeg);
  const curve = tireForceLoadFactor(load) * tireCurveAt(type.force, position) * tire.forceScale;
  const f = (curve + camber * 1.8 * load) * tire.grip;
  return position > 0 ? f : -f;
};

// 0x424080: a wheel's aligning moment, N·m, as tireLateralForce, the camber term × 0.15; signed as the slip, as the
// game's. The handling uses only the size of the four wheels' moments (0x4280d0: against the yaw rate)
export const tireAligningMoment = (tire: Nfs6Tire, slipDeg: number, load: number, camber = 0): number | null => {
  const type = tire.typeCode === null ? undefined : TIRE_TYPES[tire.typeCode];
  if (!type) return null;
  const position = tireCurvePosition(tire, slipDeg);
  const curve = tireMomentLoadFactor(load) * tireCurveAt(type.moment, position) * tire.momentScale;
  const m = (curve + camber * 1.8 * load * 0.15) * tire.grip;
  return position < 0 ? -m : m;
};

// 0x426600: a wheel's camber term +0x18, turns: |the body's roll +0x170 × 1.05| front, × 1.02 rear, at most 1/12 turn
// (0x428630; plus the tyre record's +0x10 / 180, always 0)
export const camberOf = (rollDeg: number, front: boolean) =>
  Math.min(Math.abs((rollDeg / 360) * (front ? 1.05 : 1.02)), 1 / 12);

// 0x4277d0: the slip angle (degrees) the curves read at a speed S, m/s (|forward speed| + |the larger CG-to-axle
// distance × yaw rate|; here the speed alone): below 0.25 m/s none (null: each wheel gets mass / 4 × −30 × the
// sideways speed instead, no moment); below 6 m/s, for a wheel whose slip ratio is under 0.15 (as a rolling one's),
// slip × f + (1 − f) × sin(slip) / 120 turn, f = (S − 0.25) / 5.75, clamped to ±1 turn
export const slowSpeedSlip = (slipDeg: number, speed: number): number | null => {
  const s = Math.abs(speed);
  if (s < 0.25) return null;
  if (s >= 6) return slipDeg;
  const f = (s - 0.25) * 0.173913;
  const turns = slipDeg / 360;
  return clamp(turns * f + (1 - f) * Math.sin(2 * Math.PI * turns) * (1 / 120), -1, 1) * 360;
};
// 0x4279ab: above S = 6 m/s a lateral force of 10 N or less is 0
export const LATERAL_FORCE_CUT = 10;

// the road surfaces, 0x43e400: the table 0x6943a8 (23 records of 0x30 bytes, static grip +4, sliding grip +8; an index
// outside 0..22 reads entry 0), named by the force feedback keys 0x43e000 reads into them. Every surface counts as
// kPAVED_SURFACE for a car whose 0x414160 is true (no controller at its +0x1f34, or one whose virtual +0x2c and 0x4afdb0
// answer 0: which cars, not traced)
export type Nfs6Surface = { name: string; staticGrip: number; slidingGrip: number };
export const NFS6_SURFACES: Nfs6Surface[] = (
  [
    ['kNODRIVE_SURFACE', 1, 0.95],
    ['kPAVED_SURFACE', 1, 0.95],
    ['kGRAVEL_SURFACE', 0.8, 0.65],
    ['kGRASS_SURFACE', 0.7, 0.5],
    ['kLEAVES_SURFACE', 1, 0.95],
    ['kDIRT_SURFACE', 0.8, 0.55],
    ['kWATER_SURFACE', 0.5, 0.3],
    ['kWOOD_SURFACE', 0.95, 0.85],
    ['kICE_SURFACE', 0.1, 0.08],
    ['kSNOW_SURFACE', 0.1, 0.08],
    ['kSurface_Cobble', 1, 0.95],
    ['kSurface_Stairs', 1, 0.95],
    ['kSurface_Slabs', 1, 0.95],
    ['kSurface_RRTrack', 1, 0.95],
    ['kSurface_WetPaved', 0.5, 0.3],
    ['kSurface_Garbage', 0.8, 0.55],
    ['kSurface_MetalGrating', 0.9, 0.8],
    ['kSurface_GroovedPavement', 0.9, 0.6],
    ['kSurface_Concrete', 1, 0.95],
    ['kSurface_MetalPlate', 1, 0.95],
    ['kSurface_OilSlick', 1, 0.95],
    ['kSurface_CombedDirt', 0.8, 0.5],
    ['kSurface_Tar', 0.1, 0.06],
  ] as [string, number, number][]
).map(([name, staticGrip, slidingGrip]) => ({ name, staticGrip, slidingGrip }));
export const NFS6_PAVED_SURFACE = 1;

// HCVehicle_Update 0x4252a0: a wheel's static (+0x88) and sliding (+0x8c) friction, the surface's grips x
// clamp(the grip factor, 0.95, 1.05) x PeakFriction
export const tireFriction = (tire: Nfs6Tire, surface: Nfs6Surface) => {
  const k = clamp(tire.grip, 0.95, 1.05) * tire.peakFriction;
  return { static: surface.staticGrip * k, sliding: surface.slidingGrip * k };
};

// 0x427c50, the friction circle: when a wheel's combined force √(lateral² + longitudinal²) is above its static friction x
// the load, both forces × √(0.99 × sliding friction × load / force) and the aligning moment × sliding friction × load /
// force. (Below 18 m/s a spinning or locked wheel's are then scaled by the slip ratio curve too, 0x427ab0: not here)
export const frictionCircle = (
  lateral: number,
  longitudinal: number,
  moment: number,
  load: number,
  friction: { static: number; sliding: number },
) => {
  const force = Math.sqrt(lateral * lateral + longitudinal * longitudinal);
  if (!(friction.static * load < force) || !(force > 0)) return { lateral, longitudinal, moment };
  const r = (friction.sliding * load) / force;
  const s = Math.sqrt(r * 0.99);
  return { lateral: lateral * s, longitudinal: longitudinal * s, moment: moment * r };
};

// HCVehicle_SetupGeometry 0x415a30
export const frontalArea = (car: Nfs6Car) => car.height * car.frontTrack * 0.8;
// HCVehicle_SetupGeometry 0x415a30: the lock +0x7c = atan2(WheelBase, TurningCircleRadius), the outer front wheel's
// angle at a full steering output (0x427460)
export const steeringLockDeg = (car: Nfs6Car) => (Math.atan2(car.wheelBase, car.turningCircle) * 180) / Math.PI;

// Gearbox_ComputeRpmPerMps 0x419550: rpm per m/s of gear i (0 reverse, 1 neutral, 2.. forward): RedLine / its speed
// at the red line, so the sign of ratio x final in a forward gear; reverse always negative, neutral 0
export const rpmPerMps = (car: Nfs6Car, gear: number): number => {
  if (gear >= car.gears) return 0;
  const ratio = car.ratios[gear] ?? 0;
  if (!car.rearRadius || car.finalGear * ratio === 0) return 0;
  const v = (car.redLine / 60 / (car.finalGear * ratio)) * (2 * Math.PI * car.rearRadius);
  const r = v ? car.redLine / v : 0;
  return gear === 0 ? -Math.abs(r) : gear === 1 ? 0 : r;
};

// Gearbox_ThrustBySpeed 0x419700: drive force, N, at a speed in a gear
export const driveForce = (car: Nfs6Car, gear: number, speed: number): number => {
  let rpm = speed * rpmPerMps(car, gear);
  if (rpm < 0) rpm = 0;
  if (rpm >= MAX_RPM) rpm = MAX_RPM;
  if (rpm > car.redLine || rpm < car.minRpm || !car.rearRadius) return 0;
  return (
    (((car.efficiencies[gear] ?? 1) * car.finalGear * (car.ratios[gear] ?? 0)) / car.rearRadius) *
    torqueAt(car.torque, Math.round(rpm), car.redLine)
  );
};

// rolling resistance of the gearbox's model (0x426e30), times 9.81 x mass x 1.1 in 0x415780
export const rollingFactor = (speed: number) => (speed < 1 ? 0 : speed * speed * 2.74e-6 + 0.011);
export const resistance = (car: Nfs6Car, speed: number) =>
  G * car.mass * rollingFactor(speed) * 1.1 + speed * speed * car.dragWithTires * frontalArea(car) * SHIFT_AIR_DRAG;

// 0x426c20: the rolling resistance of the four wheels while driving, N: each wheel rollingFactor(speed) x its axle's
// RollingResistanceFactor x its load, signed (a negative factor pushes the car), 0 below 2 m/s (the horizontal speed
// |+0xc3c|); the loads as 0x426600 has them when it calls 0x426c20, after the aerodynamic ones (wheelLoadAtSpeed); here
// without slip, on a level road of surface factor 1. The gearbox model's resistance does not read the factor
export const rollingResistance = (car: Nfs6Car, speed: number) => {
  if (Math.abs(speed) < 2) return 0;
  const r = rollingFactor(Math.abs(speed));
  return (
    2 *
    r *
    (car.frontTire.rollingResistance * wheelLoadAtSpeed(car, true, speed) +
      car.rearTire.rollingResistance * wheelLoadAtSpeed(car, false, speed))
  );
};

// HCVehicle_AeroDrag 0x424660 / HCVehicle_Downforce 0x424530: forces at a speed, N
export const aeroDrag = (car: Nfs6Car, speed: number) =>
  HALF_AIR_DENSITY * car.dragWithTires * frontalArea(car) * speed * speed;
export const frontDownforce = (car: Nfs6Car, speed: number) => car.frontDownforce * Math.abs(speed) * G;
export const rearDownforce = (car: Nfs6Car, speed: number) => car.rearDownforce * Math.abs(speed) * G;
export const bodyLift = (car: Nfs6Car, speed: number) => HALF_AIR_DENSITY * car.lift * frontalArea(car) * speed * speed;

// a steady turn for `wheelLoadAtSpeed`: the sideways acceleration, g, the body's roll towards the outer wheels,
// degrees, and which wheel of the axle
export type Nfs6Cornering = { lateralG: number; rollDeg: number; outer: boolean };
export const NO_CORNERING: Nfs6Cornering = { lateralG: 0, rollDeg: 0, outer: true };

// a wheel's load at a forward speed on a level road, N, in 0x426600's order (the loads checked against the exe's code
// run in an emulator):
// - the static load (0x425c30)
// - in a turn (0x426e60, above 6 m/s and 0.02 g): ± the acceleration / the axle's track × max(HeightOfGravity × 0.909
//   − 0.8 × the axle's tyre radius, 0) × the axle's load / 9.81, clamped at 0
// - the body's roll (0x4271a0, above 0.25 m/s): ± sin(roll) × the sprung weight (Mass × 0.9 × 9.81) × the OTHER axle's
//   roll stiffness / the sum, clamped at 0
// - the air drag's pitch moment, front wheels − / rear wheels + HeightOfGravity × 0.909 × drag / the axle's distance to
//   the centre of gravity / 2, and the body lift, −bodyLift / 4 each (0x424660; both while the rigid body's word +0x254
//   is 0, as while driving; the lift with the four wheels on the ground; the body's pitch taken as 0)
// - the axle's downforce / 2 (0x424530)
// each clamped at 0. Without the longitudinal transfer and pitch of acceleration and braking
export const wheelLoadAtSpeed = (car: Nfs6Car, front: boolean, speed: number, cornering = NO_CORNERING) => {
  const v = Math.abs(speed);
  const side = cornering.outer ? 1 : -1;
  const axleLoad = staticWheelLoad(car, front) * 2;
  let load = axleLoad / 2;
  const accel = cornering.lateralG * G;
  if (v > 6 && Math.abs(accel) > G * 0.02) {
    const track = front ? car.frontTrack : car.rearTrack;
    const radius = front ? car.frontRadius : car.rearRadius;
    const height = Math.max(car.heightOfGravity * 0.9090909 - 0.8 * radius, 0);
    if (track) load = Math.max(load + (side * accel * height * axleLoad) / G / track, 0);
  }
  const stiffness = car.frontRollStiffness + car.rearRollStiffness;
  if (v > 0.25 && cornering.rollDeg && stiffness) {
    const share = (front ? car.rearRollStiffness : car.frontRollStiffness) / stiffness;
    const sprungWeight = (car.mass - BRAKES_AND_TYRES_KG) * 0.9 * G;
    load = Math.max(load + side * Math.sin((cornering.rollDeg * Math.PI) / 180) * share * sprungWeight, 0);
  }
  const distance = (front ? 1 - car.frontGripBias : car.frontGripBias) * car.wheelBase;
  const shift = distance ? (car.heightOfGravity * 0.9090909 * aeroDrag(car, v)) / distance / 2 : 0;
  load = Math.max(load + (front ? -shift : shift), 0);
  load = Math.max(load - bodyLift(car, v) / 4, 0);
  return Math.max(load + (front ? frontDownforce(car, v) : rearDownforce(car, v)) / 2, 0);
};

// 0x427dc0: a wheel starts to spin up or lock once its combined force (before the friction circle) is above
// TractionCoefft × static friction × load
export const spinThreshold = (tire: Nfs6Tire, friction: { static: number }, load: number) =>
  tire.tractionCoefft * friction.static * load;

// Gearbox_ShiftSpeed 0x415780: automatic up-shift speed out of gear (2.. top - 1), m/s; -1 for no up-shift
export const shiftSpeed = (car: Nfs6Car, gear: number): number => {
  if (gear < 2 || gear > car.gears - 2) return -1;
  const net = (g: number) => {
    const a: number[] = [];
    for (let v = 0; v < 135; v++) a.push(Math.max(driveForce(car, g, v) - resistance(car, v), 0));
    return a;
  };
  const lo = net(gear);
  const hi = net(gear + 1);
  for (let v = 1; v < 135; v++) {
    if (lo[v] < hi[v] && hi[v - 1] <= lo[v - 1]) {
      const x =
        (v * lo[v - 1] + ((v - 1) * hi[v] - v * hi[v - 1]) - (v - 1) * lo[v]) / (lo[v - 1] - lo[v] + hi[v] - hi[v - 1]);
      if (Math.round(rpmPerMps(car, gear) * x) >= Math.trunc((car.redLine + car.minRpm) / 2)) return car.shiftPoint * x;
    }
  }
  const per = rpmPerMps(car, gear);
  if (!per) return -1;
  return gear === 2 ? Math.trunc((car.redLine * 7) / 10) / per : Math.trunc((car.redLine * 3) / 4) / per;
};

// 0x419d70 (from HCVehicle_SetupGeometry 0x415a30): the gearbox model's top speed HCVehicle +0x104, m/s. For the top
// two gears (NumberOfGears - 1, - 2) the first whole speed v from 135 down where the drive force (0x419700) falls to
// the resistance (drive(v) <= C(v) and drive(v - 1) >= C(v - 1)) or ends above it (drive(v) = 0 and drive(v - 1) >
// C(v - 1)), 20 when none above 20; the larger of the two. Its tables hold v = 0..134: at v = 135 the exe reads the
// words after them, its local copy of the drag coefficient as drive(135) and drive(0) as C(135). No SpeedGovernor;
// readers of +0x104 not traced
export const modelTopSpeed = (car: Nfs6Car): number => {
  const c: number[] = [];
  for (let v = 0; v < 135; v++) c.push(resistance(car, v));
  const top = (gear: number) => {
    const d: number[] = [];
    for (let v = 0; v < 135; v++) d.push(driveForce(car, gear, v));
    const drive = [...d, car.dragWithTires];
    const res = [...c, d[0]];
    for (let v = 135; v > 20; v--) {
      if (drive[v] === 0 && drive[v - 1] !== 0 && drive[v - 1] > res[v - 1]) return v;
      if (drive[v] <= res[v] && drive[v - 1] >= res[v - 1]) return v;
    }
    return 20;
  };
  return Math.max(top(car.gears - 1), top(car.gears - 2));
};

// an estimate of the car's top speed, m/s: the gearbox model's (modelTopSpeed), capped by SpeedGovernor: at or above it
// (forward speed +0xc60) Engine_Update 0x429210 drops the engine's positive torque and 0x4294a0 the drive torque. The exe
// tests SpeedGovernor != 0 (0x429357, 0x4294fa): a negative one leaves no drive from standstill
export const topSpeed = (car: Nfs6Car): number => {
  const model = modelTopSpeed(car);
  return car.speedGovernor !== 0 ? Math.min(model, Math.max(car.speedGovernor, 0)) : model;
};

// HCVehicle_SteeringLimit 0x4289a0: the share of full lock a full steering position gives at a speed without a slide:
// clamp(DampingLimit x f + 1 - f, 0, 1), f = clamp((|speed| - BaseDampingVelocity) / RangeDampingVelocity, 0, 1),
// speed the forward velocity +0xc60. RangeDampingVelocity 0: f = 0 below the base speed, 1 above (division by 0), at
// it the slide bound alone (0 here). The output never exceeds the shaped position (at most 1), and with
// DampingLimit x f + 1 - f below 0 the bounds leave only the slide bound
export const steeringLimit = (car: Nfs6Car, speed: number) => {
  const f = Math.min(Math.max((Math.abs(speed) - car.baseDampingVelocity) / car.rangeDampingVelocity, 0), 1);
  return isNaN(f) ? 0 : Math.min(Math.max(car.dampingLimit * f + 1 - f, 0), 1);
};

// HCVehicle_Steering 0x4286f0: physics steps from the centre to full lock (TurninRamp)
export const stepsToFullLock = (car: Nfs6Car) => (car.turnIn > 0 ? Math.ceil(1 / (car.turnIn * RAMP_SCALE)) : Infinity);
// lock to lock: TurnoutRamp until the wheel reaches the centre (it may step past it), then TurninRamp
export const stepsAcross = (car: Nfs6Car) => {
  if (car.turnOut <= 0 || car.turnIn <= 0) return Infinity;
  const out = car.turnOut * RAMP_SCALE;
  const n = Math.ceil(1 / out);
  const rest = 1 + Math.max(1 - n * out, -1);
  return n + (rest > 0 ? Math.ceil(rest / (car.turnIn * RAMP_SCALE)) : 0);
};

// HCVehicle_SetupWheels 0x414a50: the front axle's share of the drive torque (+0x230): FrontDriveRatio with four driven
// wheels, 1 with the front two only, otherwise 0 (all four 0 drive 2 and 3, 0x420af8; each value kept as a byte,
// 0x42094e); HCVehicle_SetupDrivetrain 0x415d30 gives each front wheel share / 2, each rear one (1 - share) / 2. Named
// by the share
export const driveLayout = (wheels: (number | null | undefined)[], frontDriveRatio: number) => {
  const w = [0, 1, 2, 3].map(i => (Math.trunc(num(wheels?.[i], 0)) & 0xff) !== 0);
  const front = w.every(x => x) ? num(frontDriveRatio, 0) : w[0] && w[1] && !w[2] && !w[3] ? 1 : 0;
  return { name: front >= 1 ? 'FWD' : front <= 0 ? 'RWD' : 'AWD', front };
};
