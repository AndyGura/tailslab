import { ChangeDetectionStrategy, Component } from '@angular/core';
import {
  CurveAxis,
  CurveMarker,
  CurveMarkerChange,
  CurveSeries,
  CurveSeriesChange,
  CurveEditorComponent,
} from '../../common/curve-editor/curve-editor.component';
import { StatTile, StatTilesComponent } from '../../common/stat-tiles/stat-tiles.component';
import { SliderSpec, SliderFieldComponent } from '../../common/slider-field/slider-field.component';
import { CarSpecEditorBase, fmt, GEAR_COLORS, MPS_TO_KMH } from '../player-car-physics.block-ui/car-specs';
import {
  aeroDrag,
  bodyLift,
  camberOf,
  driveForce,
  driveLayout,
  ENGINE_INERTIA,
  frontalArea,
  frictionCircle,
  frontDownforce,
  KW_TO_HP,
  LATERAL_FORCE_CUT,
  modelTopSpeed,
  NFS6_PAVED_SURFACE,
  NFS6_SURFACES,
  Nfs6Car,
  nfs6Car,
  peakFrictionOf,
  powerKw,
  rearDownforce,
  resistance,
  rollingResistance,
  rpmPerMps,
  shiftSpeed,
  slowSpeedSlip,
  spinThreshold,
  steeringLimit,
  steeringLockDeg,
  stepsAcross,
  stepsToFullLock,
  Nfs6Tire,
  TIRE_CURVE_ENTRIES,
  TIRE_TYPE_LABELS,
  TIRE_TYPES,
  tireAligningMoment,
  tireFriction,
  tireGripFactor,
  tireLateralForce,
  tireRadius,
  topSpeed,
  torqueAt,
  TORQUE_ENTRIES,
  TORQUE_STEP_RPM,
  wheelLoadAtSpeed,
} from './nfs6-car-specs';
import { MatTooltip } from '@angular/material/tooltip';
import { BlockActionsComponent } from '../../common/block-actions/block-actions.component';
import { IniFileBlockUiComponent } from '../../common/ini-file.block-ui/ini-file.block-ui.component';
import { MatTabGroup, MatTab, MatTabContent } from '@angular/material/tabs';
import { NgTemplateOutlet } from '@angular/common';
import { MatCheckbox } from '@angular/material/checkbox';
import { FormsModule } from '@angular/forms';

export type Nfs6GearRow = {
  index: number;
  name: string;
  color: string;
  ratio: number | null;
  efficiency: number | null;
  rpmPerMps: number;
  redlineKmh: number;
  shiftKmh: number | null;
};

export type Nfs6TireRow = {
  section: string;
  axle: string;
  typeCode: number | null;
  width: number | null;
  aspect: number | null;
  diameter: number | null;
  radius: number;
  // the wheels' grip factor of the width (tireGripFactor)
  grip: number;
  // PeakFriction as the game keeps it (its floor applied), whether the floor raised it, and the friction the wheels
  // use on a grip 1 road: × the grip factor clamped to 0.95..1.05 (tireFriction)
  peakFriction: number | null;
  raised: boolean;
  friction: number | null;
  size: string;
};

const gearName = (i: number) => (i === 0 ? 'R' : i === 1 ? 'N' : String(i - 1));

// Rich editor of NFS Hot Pursuit 2 PC car physics: car.ini, car_hp.ini, car_cop.ini, carracer.ini (Nfs6CarIni and its
// subclasses, resources/eac/nfs6_car_specs.py). The derived numbers follow NFSHP2.exe as nfs6-car-specs.ts ports it
@Component({
  selector: 'app-nfs6-car-ini-block-ui',
  templateUrl: './nfs6-car-ini.block-ui.component.html',
  styleUrls: ['../player-car-physics.block-ui/player-car-physics.block-ui.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    MatTooltip,
    BlockActionsComponent,
    SliderFieldComponent,
    IniFileBlockUiComponent,
    StatTilesComponent,
    MatTabGroup,
    MatTab,
    MatTabContent,
    CurveEditorComponent,
    NgTemplateOutlet,
    MatCheckbox,
    FormsModule,
  ],
})
export class Nfs6CarIniBlockUiComponent extends CarSpecEditorBase {
  readonly tireTypeLabels = TIRE_TYPE_LABELS;
  readonly fmt = fmt;
  readonly steeringLockDeg = steeringLockDeg;

  // bounded factors as sliders: [section, key, spec]
  readonly bodySliders: [string, string, SliderSpec][] = [
    ['basic', 'FrontGripBias', { min: 0.3, max: 0.7, step: 0.005, scale: 100, unit: '% front' }],
    ['basic', 'YawInertiaFactor', { min: 0.3, max: 2, step: 0.05, unit: '×' }],
    ['basic', 'RearSlideFactor', { min: 0, max: 8, step: 0.05 }],
    ['basic', 'FrontAntiRoll', { min: 0, max: 1, step: 0.01 }],
    ['basic', 'RearAntiRoll', { min: 0, max: 1, step: 0.01 }],
  ];
  readonly driveSliders: [string, string, SliderSpec][] = [
    ['basic', 'FrontDriveRatio', { min: 0, max: 1, step: 0.01, scale: 100, unit: '% front' }],
    ['engineblock', 'FlyWheelInertiaFactor', { min: 0.25, max: 3, step: 0.05, unit: '×' }],
    ['transmission', 'GearShiftPointCoefficient', { min: 0.75, max: 1.2, step: 0.01, unit: '×' }],
  ];
  readonly steeringSliders: [string, string, SliderSpec][] = [
    ['basic', 'DampingLimit', { min: 0, max: 1, step: 0.01, scale: 100, unit: '% of lock' }],
  ];

  selectedTab = 0;
  automatic = true;
  car?: Nfs6Car;
  tiles: StatTile[] = [];

  torqueSeries: CurveSeries[] = [];
  torqueMarkers: CurveMarker[] = [];
  readonly rpmAxis: CurveAxis = { label: 'Engine speed (rpm)', min: 0, format: v => fmt(v, 0) };
  readonly torqueAxis: CurveAxis = { label: 'Torque (N·m)', softMin: 0 };
  readonly powerAxis: CurveAxis = { label: 'Power (hp)', softMin: 0 };
  readonly describeRpm = (rpm: number) => `${fmt(rpm, 0)} rpm · entry ${fmt(rpm / TORQUE_STEP_RPM, 2)}`;

  gears: Nfs6GearRow[] = [];
  gearSeries: CurveSeries[] = [];
  forceSeries: CurveSeries[] = [];
  forceMarkers: CurveMarker[] = [];
  readonly speedAxis: CurveAxis = { label: 'Speed (km/h)', min: 0, format: v => fmt(v, 0) };
  readonly gearRpmAxis: CurveAxis = { label: 'Engine speed (rpm)', min: 0, format: v => fmt(v, 0) };
  readonly forceAxis: CurveAxis = { label: 'Force (N)', softMin: 0, format: v => fmt(v, 0) };
  readonly describeSpeed = (kmh: number) => `${fmt(kmh, 1)} km/h · ${fmt(kmh / MPS_TO_KMH, 1)} m/s`;

  tires: Nfs6TireRow[] = [];
  readonly surfaces = NFS6_SURFACES;
  // the road, speed and turn the grip chart shows (not keys)
  gripSurface = NFS6_PAVED_SURFACE;
  gripSpeedKmh = 60;
  gripLateralG = 0;
  gripRollDeg = 0;
  gripOuter = true;
  gripNotice = '';
  gripSeries: CurveSeries[] = [];
  gripMarkers: CurveMarker[] = [];
  readonly slipAxis: CurveAxis = { label: 'Slip angle (°)', min: 0, format: v => fmt(v, 0) + '°' };
  readonly lateralAxis: CurveAxis = { label: 'Lateral force per wheel (N)', softMin: 0, format: v => fmt(v, 0) };
  readonly momentAxis: CurveAxis = { label: 'Aligning moment (N·m)', softMin: 0 };
  readonly describeSlip = (deg: number) => `${fmt(deg, 2)}° slip angle`;
  aeroSeries: CurveSeries[] = [];
  steeringSeries: CurveSeries[] = [];
  steeringMarkers: CurveMarker[] = [];
  readonly shareAxis: CurveAxis = { label: 'Steering available (% of full lock)', min: 0, max: 100 };

  override get d(): any {
    return this.resourceData || {};
  }

  protected refresh() {
    const car = nfs6Car(this.d, this.automatic);
    this.car = car;
    this.refreshTiles(car);
    this.refreshEngine(car);
    this.refreshGears(car);
    this.refreshTires(car);
    this.refreshGrip(car);
    this.refreshAero(car);
    this.refreshSteering(car);
  }

  private refreshTiles(car: Nfs6Car) {
    let peakT = 0;
    let peakTRpm = 0;
    let peakP = 0;
    let peakPRpm = 0;
    for (let rpm = Math.max(car.minRpm, 0); rpm <= car.redLine; rpm += 50) {
      const t = torqueAt(car.torque, rpm, car.redLine);
      const p = powerKw(t, rpm);
      if (t > peakT) [peakT, peakTRpm] = [t, rpm];
      if (p > peakP) [peakP, peakPRpm] = [p, rpm];
    }
    const top = topSpeed(car);
    const modelTop = modelTopSpeed(car);
    const layout = driveLayout(this.d.basic?.driveWheels, this.d.basic?.FrontDriveRatio ?? 0);
    const gearsForward = Math.max(car.gears - 2, 0);
    this.tiles = [
      {
        label: 'Mass',
        value: `${fmt(car.mass, 0)} kg`,
        sub: `Mass ${fmt(this.d.basic?.Mass ?? 0, 0)} + 40 (brakes, tyres)`,
        hint: 'The game adds 8 kg per brake section and 12 kg per tyre section',
      },
      {
        label: 'Peak power',
        value: `${fmt(peakP * KW_TO_HP, 0)} hp`,
        sub: `${fmt(peakP, 0)} kW at ${fmt(peakPRpm, 0)} rpm`,
      },
      { label: 'Peak torque', value: `${fmt(peakT, 0)} N·m`, sub: `at ${fmt(peakTRpm, 0)} rpm` },
      {
        label: 'Top speed',
        value: `≈ ${fmt(top * MPS_TO_KMH, 0)} km/h`,
        sub:
          car.speedGovernor !== 0 && car.speedGovernor < modelTop
            ? `governor; gearbox model ${fmt(modelTop * MPS_TO_KMH, 0)} km/h`
            : 'gearbox model',
        hint: "An estimate from the automatic gearbox's model: where the top gears' drive force falls to air drag and rolling resistance, capped by SpeedGovernor (above it the engine gives no drive)",
      },
      {
        label: 'Weight',
        value: `${fmt(car.frontGripBias * 100, 1)} % front`,
        sub: `CG ${fmt((1 - car.frontGripBias) * car.wheelBase, 2)} m behind the front axle`,
      },
      {
        label: 'Drive',
        value: layout.name,
        sub:
          `${fmt(layout.front * 100, 0)} % front · ${gearsForward} gears` +
          `${car.gears > 8 ? ' (the game handles at most 8)' : ''} · ${car.automatic ? 'automatic' : 'manual'}`,
      },
      {
        label: 'Steering lock',
        value: `${fmt(steeringLockDeg(car), 1)}°`,
        sub: isFinite(stepsToFullLock(car)) ? `${stepsToFullLock(car)} steps to full lock` : 'never at full lock',
      },
      {
        label: 'Drag area',
        value: `${fmt(car.dragWithTires * frontalArea(car), 3)} m²`,
        sub: `Cd ${fmt(car.dragWithTires, 3)} × ${fmt(frontalArea(car), 2)} m²`,
      },
      {
        label: 'Engine inertia',
        value: `${fmt(ENGINE_INERTIA * (this.d.engineblock?.FlyWheelInertiaFactor ?? 1), 3)} kg·m²`,
      },
    ];
  }

  private refreshEngine(car: Nfs6Car) {
    const raw: (number | null)[] = this.d.engineblock?.torqueCurve || [];
    const points = [];
    for (let i = 0; i < TORQUE_ENTRIES; i++) points.push({ x: i * TORQUE_STEP_RPM, y: raw[i] ?? 0 });
    const game = car.torque.map((y, i) => ({ x: i * TORQUE_STEP_RPM, y }));
    const power = [];
    for (let rpm = 0; rpm <= Math.max(car.redLine, 1000); rpm += 100) {
      power.push({ x: rpm, y: powerKw(torqueAt(car.torque, rpm, car.redLine), rpm) * KW_TO_HP });
    }
    this.torqueSeries = [
      {
        id: 'torque',
        label: 'torqueCurve (file)',
        color: '#3f51b5',
        points,
        editable: 'y',
        y: { min: 0 },
        pointLabels: points.map((_, i) => `torqueCurve_${i}`),
      },
      { id: 'game', label: 'As the game keeps it', color: '#9e9e9e', points: game, dashed: true },
      { id: 'power', label: 'Power', color: '#e91e63', points: power, axis: 'right' },
    ];
    const markers: CurveMarker[] = [
      { id: 'MinRPM', value: car.minRpm, label: 'MinRPM', color: '#009688', editable: true, constraints: { min: 0 } },
      {
        id: 'RedLine',
        value: car.redLine,
        label: 'RedLine',
        color: '#f44336',
        editable: true,
        constraints: { min: 0 },
      },
    ];
    const warning = this.d.engineblock?.WarningLine;
    markers.push({
      id: 'WarningLine',
      value: warning ?? Math.trunc((car.redLine * 7) / 8),
      label:
        warning === null || warning === undefined
          ? 'WarningLine (default)'
          : warning > car.redLine
            ? 'WarningLine (kept as RedLine)'
            : 'WarningLine',
      color: '#ff9800',
      editable: true,
      constraints: { min: 0 },
    });
    this.torqueMarkers = markers;
  }

  private refreshGears(car: Nfs6Car) {
    const ratios: (number | null)[] = this.d.transmission?.GearRatios || [];
    const effs: (number | null)[] = this.d.transmission?.GearEfficiency || [];
    const rows: Nfs6GearRow[] = [];
    for (let i = 0; i < 8; i++) {
      const per = rpmPerMps(car, i);
      const shift = shiftSpeed(car, i);
      rows.push({
        index: i,
        name: gearName(i),
        color: GEAR_COLORS[i % GEAR_COLORS.length],
        ratio: ratios[i] ?? null,
        efficiency: effs[i] ?? null,
        rpmPerMps: per,
        redlineKmh: per ? (car.redLine / Math.abs(per)) * MPS_TO_KMH : 0,
        shiftKmh: shift >= 0 ? shift * MPS_TO_KMH : null,
      });
    }
    this.gears = rows;
    const forward = rows.filter(r => r.index >= 2 && r.index < car.gears && r.rpmPerMps > 0);
    this.gearSeries = forward.map(r => ({
      id: `gear${r.index}`,
      label: `Gear ${r.name}`,
      color: r.color,
      points: [
        { x: 0, y: 0 },
        { x: r.redlineKmh, y: car.redLine },
      ],
    }));
    this.forceSeries = forward.map(r => {
      const points = [];
      // whole speeds 0..134 m/s, the tables of 0x419700 / 0x415780 / 0x419d70
      for (let v = 0; v < 135; v += 1) points.push({ x: v * MPS_TO_KMH, y: driveForce(car, r.index, v) });
      return { id: `force${r.index}`, label: `Gear ${r.name}`, color: r.color, points };
    });
    const res = [];
    for (let v = 0; v < 135; v += 1) res.push({ x: v * MPS_TO_KMH, y: resistance(car, v) });
    this.forceSeries.push({
      id: 'resistance',
      label: 'Drag + rolling (gearbox model)',
      color: '#000',
      points: res,
      dashed: true,
    });
    this.forceMarkers = forward
      .filter(r => r.shiftKmh !== null)
      .map(r => ({
        id: `shift${r.index}`,
        value: r.shiftKmh!,
        label: `${r.name}→${gearName(r.index + 1)}`,
        color: r.color,
        format: v => `${fmt(v, 0)} km/h`,
      }));
    const top = modelTopSpeed(car);
    if (top) {
      this.forceMarkers.push({
        id: 'top',
        value: top * MPS_TO_KMH,
        label: 'model top speed',
        color: '#000',
        format: v => `${fmt(v, 0)} km/h`,
      });
    }
    if (car.speedGovernor > 0) {
      this.forceMarkers.push({
        id: 'governor',
        value: car.speedGovernor * MPS_TO_KMH,
        label: 'SpeedGovernor',
        color: '#795548',
        format: v => `${fmt(v, 0)} km/h`,
      });
    }
  }

  private refreshTires(car: Nfs6Car) {
    this.tires = ['tire_front', 'tire_rear'].map(section => {
      const t = this.d[section] || {};
      const r = tireRadius(t.SectionWidth, t.AspectRatio, t.WheelDiameter);
      const typeCode = typeof t.TypeCode === 'number' ? t.TypeCode : null;
      const own = typeof t.PeakFriction === 'number' ? t.PeakFriction : 1.6;
      const peakFriction = typeCode === null ? null : peakFrictionOf(own, typeCode, t.ForceScale ?? 1);
      return {
        section,
        axle: t.attach === 10 ? 'front record' : 'rear record',
        typeCode: t.TypeCode ?? null,
        width: t.SectionWidth ?? null,
        aspect: t.AspectRatio ?? null,
        diameter: t.WheelDiameter ?? null,
        radius: r,
        grip: tireGripFactor(t.SectionWidth),
        peakFriction,
        raised: peakFriction !== null && peakFriction > own,
        friction:
          peakFriction === null ? null : Math.min(Math.max(tireGripFactor(t.SectionWidth), 0.95), 1.05) * peakFriction,
        size: `${t.SectionWidth ?? '?'}/${t.AspectRatio ?? '?'} R${t.WheelDiameter ?? '?'}`,
      };
    });
  }

  // the lateral force a front and a rear wheel give by slip angle at the picked road, speed and turn: the curve through
  // the slow-speed handling, with the camber term of the roll, through the friction circle (no drive or brake force);
  // the curve before the circle where it differs, the size of the aligning moment, the friction and spin lines
  private refreshGrip(car: Nfs6Car) {
    const surface = NFS6_SURFACES[this.gripSurface] ?? NFS6_SURFACES[NFS6_PAVED_SURFACE];
    const speed = this.gripSpeedKmh / MPS_TO_KMH;
    const turning = this.gripLateralG !== 0 || this.gripRollDeg !== 0;
    const wheel = turning ? (this.gripOuter ? ' outer' : ' inner') : '';
    this.gripSeries = [];
    this.gripMarkers = [];
    this.gripNotice =
      slowSpeedSlip(1, speed) === null
        ? 'Below 0.9 km/h the game uses no tyre curve: each wheel just stops the sideways slide.'
        : speed < 6
          ? 'Below 21.6 km/h the game reads the curve at a smaller slip angle, so the curve is stretched out.'
          : '';
    if (slowSpeedSlip(1, speed) === null) return;
    const axles: [string, Nfs6Tire, boolean, string][] = [
      ['Front', car.frontTire, true, '#1e88e5'],
      ['Rear', car.rearTire, false, '#f4511e'],
    ];
    // the curves end at 25 x 2° / |SlipAngleScale|; a wheel's slip angle stays below 90°
    const ends = axles.map(([, t]) => (t.slipAngleScale ? (TIRE_CURVE_ENTRIES * 2) / Math.abs(t.slipAngleScale) : 90));
    const maxDeg = Math.min(Math.max(...ends) * 1.1, 90);
    for (const [i, [axle, tire, front, color]] of axles.entries()) {
      const type = tire.typeCode === null ? undefined : TIRE_TYPES[tire.typeCode];
      if (!type) continue;
      const load = wheelLoadAtSpeed(car, front, speed, {
        lateralG: this.gripLateralG,
        rollDeg: this.gripRollDeg,
        outer: this.gripOuter,
      });
      const camber = camberOf(this.gripRollDeg, front);
      const friction = tireFriction(tire, surface);
      const limit = friction.static * load;
      const curveAt = (x: number) => {
        const f = Math.abs(tireLateralForce(tire, slowSpeedSlip(x, speed)!, load, camber) ?? 0);
        return speed > 6 && f <= LATERAL_FORCE_CUT ? 0 : f;
      };
      // the curves are straight between their entries, the friction circle bends them: 8 points an entry, and a point
      // a hair inside each crossing of the friction line (the force's peak is often where the curve reaches it)
      const entry = 2 / Math.abs(tire.slipAngleScale || 1);
      const step = Math.max(entry / 8, maxDeg / 2000);
      const xs: number[] = [];
      for (let k = 0; k * step < maxDeg; k++) xs.push(k * step);
      for (let k = 1; k * entry < maxDeg; k++) xs.push(k * entry);
      xs.push(maxDeg);
      xs.sort((a, b) => a - b);
      const crossings: number[] = [];
      for (let k = 1; k < xs.length; k++) {
        let [a, b] = [xs[k - 1], xs[k]];
        const below = curveAt(a) <= limit;
        if (below === curveAt(b) <= limit) continue;
        for (let n = 0; n < 50; n++) {
          const m = (a + b) / 2;
          if (curveAt(m) <= limit === below) a = m;
          else b = m;
        }
        crossings.push(below ? a : b);
      }
      const points = [...new Set([...xs, ...crossings])]
        .sort((a, b) => a - b)
        .map(x => {
          const curve = curveAt(x);
          const eased = slowSpeedSlip(x, speed)!;
          const m = Math.abs(tireAligningMoment(tire, eased, load, camber) ?? 0);
          const { lateral, moment } = frictionCircle(curve, 0, m, load, friction);
          return { x, curve, lateral, moment };
        });
      const peak = points.reduce((a, b) => (b.lateral > a.lateral + 1e-6 ? b : a), points[0]);
      const mu = load > 0 ? peak.lateral / load : 0;
      this.gripSeries.push({
        id: `force${i}`,
        label: `${axle}${wheel}: ${type.name}, ${fmt(load, 0)} N load, peak ${fmt(peak.lateral, 0)} N (${fmt(mu, 2)} × load)`,
        color,
        points: points.map(p => ({ x: p.x, y: p.lateral })),
      });
      if (points.some(p => Math.abs(p.curve - p.lateral) > 0.5)) {
        this.gripSeries.push({
          id: `curve${i}`,
          label: `${axle} curve before the friction circle`,
          color,
          points: points.map(p => ({ x: p.x, y: p.curve })),
          dashed: true,
          strokeWidth: 1,
        });
      }
      this.gripSeries.push({
        id: `moment${i}`,
        label: `${axle} aligning moment`,
        color,
        points: points.map(p => ({ x: p.x, y: p.moment })),
        axis: 'right',
        dashed: true,
      });
      this.gripMarkers.push(
        { id: `peak${i}`, value: peak.x, label: `${axle} peak`, color, format: v => fmt(v, 1) + '°' },
        {
          id: `friction${i}`,
          value: limit,
          orientation: 'horizontal',
          label: `${axle} friction`,
          color,
          format: v => fmt(v, 0) + ' N',
        },
        {
          id: `spin${i}`,
          value: spinThreshold(tire, friction, load),
          orientation: 'horizontal',
          label: `${axle} wheelspin`,
          color,
          format: v => fmt(v, 0) + ' N',
        },
      );
    }
  }

  onGripSurface(index: string) {
    this.gripSurface = parseInt(index, 10);
    this.refresh();
  }

  onGripSpeed(raw: string) {
    const v = parseFloat(raw);
    this.gripSpeedKmh = isFinite(v) ? Math.min(Math.max(v, 0), 500) : 0;
    this.refresh();
  }

  onGripLateralG(raw: string) {
    const v = parseFloat(raw);
    this.gripLateralG = isFinite(v) ? Math.min(Math.max(v, 0), 5) : 0;
    this.refresh();
  }

  onGripRoll(raw: string) {
    const v = parseFloat(raw);
    this.gripRollDeg = isFinite(v) ? Math.min(Math.max(v, -30), 30) : 0;
    this.refresh();
  }

  onGripWheel(outer: string) {
    this.gripOuter = outer === 'outer';
    this.refresh();
  }

  private refreshAero(car: Nfs6Car) {
    const series = (id: string, label: string, color: string, f: (v: number) => number, dashed = false) => {
      // a point just below 2 m/s: the rolling resistance starts there with a step
      const points = [0, 1.999].map(v => ({ x: v * MPS_TO_KMH, y: f(v) }));
      for (let v = 2; v <= 100; v += 2) points.push({ x: v * MPS_TO_KMH, y: f(v) });
      return { id, label, color, points, dashed } as CurveSeries;
    };
    this.aeroSeries = [
      series('drag', 'Air drag', '#3f51b5', v => aeroDrag(car, v)),
      series('front', 'Front downforce', '#009688', v => frontDownforce(car, v)),
      series('rear', 'Rear downforce', '#ff9800', v => rearDownforce(car, v)),
      series('lift', 'Body lift (+ unloads)', '#e91e63', v => bodyLift(car, v), true),
      series('rolling', 'Rolling resistance', '#795548', v => rollingResistance(car, v)),
    ];
  }

  private refreshSteering(car: Nfs6Car) {
    const points = [];
    for (let v = 0; v <= 100; v += 1) points.push({ x: v * MPS_TO_KMH, y: steeringLimit(car, v) * 100 });
    this.steeringSeries = [{ id: 'limit', label: 'Steering limit', color: '#3f51b5', points }];
    this.steeringMarkers = [
      {
        id: 'BaseDampingVelocity',
        value: car.baseDampingVelocity * MPS_TO_KMH,
        label: 'BaseDampingVelocity',
        color: '#009688',
        editable: true,
        constraints: { min: 0 },
        format: v => `${fmt(v, 0)} km/h (${fmt(v / MPS_TO_KMH, 2)} m/s)`,
      },
      {
        id: 'RangeEnd',
        value: (car.baseDampingVelocity + car.rangeDampingVelocity) * MPS_TO_KMH,
        label: '+ RangeDampingVelocity',
        color: '#f44336',
        editable: true,
        constraints: { min: 0 },
        format: v => `${fmt(v, 0)} km/h (range ${fmt(v / MPS_TO_KMH - car.baseDampingVelocity, 2)} m/s)`,
      },
    ];
  }

  stepsAcross(): number {
    return this.car ? stepsAcross(this.car) : 0;
  }

  stepsToLock(): number {
    return this.car ? stepsToFullLock(this.car) : 0;
  }

  // edits

  onTorqueChange(change: CurveSeriesChange) {
    if (change.seriesId !== 'torque') return;
    const old: (number | null)[] = [...(this.d.engineblock?.torqueCurve || [])];
    while (old.length < TORQUE_ENTRIES) old.push(null);
    const next = old.map((v, i) => (change.changed.includes(i) ? Math.round(change.points[i].y * 10) / 10 : v));
    this.setValue(['engineblock', 'torqueCurve'], next);
  }

  onRpmMarker(change: CurveMarkerChange) {
    this.setValue(['engineblock', change.markerId], Math.round(change.value));
  }

  onSteeringMarker(change: CurveMarkerChange) {
    const v = Math.max(change.value / MPS_TO_KMH, 0);
    if (change.markerId === 'BaseDampingVelocity') {
      this.setValue(['basic', 'BaseDampingVelocity'], Math.round(v * 1000) / 1000);
    } else if (this.car) {
      this.setValue(
        ['basic', 'RangeDampingVelocity'],
        Math.round(Math.max(v - this.car.baseDampingVelocity, 0.1) * 1000) / 1000,
      );
    }
  }

  onGearInput(field: 'GearRatios' | 'GearEfficiency', index: number, raw: string) {
    const v = raw.trim() === '' ? null : parseFloat(raw);
    if (v !== null && !isFinite(v)) return;
    const list: (number | null)[] = [...(this.d.transmission?.[field] || [])];
    while (list.length < 8) list.push(null);
    list[index] = v;
    this.setValue(['transmission', field], list);
  }

  onTireInput(section: string, key: string, raw: string | number) {
    const v = typeof raw === 'number' ? raw : raw.trim() === '' ? null : Math.round(parseFloat(raw));
    if (v !== null && !isFinite(v)) return;
    this.setValue([section, key], v);
  }

  onAutomaticChange(value: boolean) {
    this.automatic = value;
    this.refresh();
  }

  sectionValue(section: string, key: string): any {
    return this.d[section]?.[key];
  }

  sectionDescription(section: string, key: string): string {
    const s = this.resourceSchema?.fields?.find((f: any) => f.name === section)?.schema;
    return s?.fields?.find((f: any) => f.name === key)?.description || '';
  }

  round(v: number | null, digits: number): string {
    return v === null || v === undefined || !isFinite(v) ? '' : String(Math.round(v * 10 ** digits) / 10 ** digits);
  }
}
