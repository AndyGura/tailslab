import { ChangeDetectionStrategy, Component } from '@angular/core';
import {
  CurveAxis,
  CurveMarker,
  CurveMarkerChange,
  CurvePoint,
  CurveSeries,
  CurveSeriesChange,
  CurveEditorComponent,
} from '../../common/curve-editor/curve-editor.component';
import { StatTile, StatTilesComponent } from '../../common/stat-tiles/stat-tiles.component';
import { SliderSpec, SliderFieldComponent } from '../../common/slider-field/slider-field.component';
import { CarSpecEditorBase, fmt, GEAR_COLORS, MPS_TO_KMH } from '../../eac/player-car-physics.block-ui/car-specs';
import { BlockSchema } from '../../types';
import { joinId } from '../../../../utils/join-id';
import {
  angle16ToDeg,
  applyUpgrades,
  BRAKES,
  degToAngle16,
  layerVolumes,
  shiftSoundSequence,
  shiftSoundVolume,
  soundRpm,
  SOUND_RPM_MAX,
  tachNeedle,
  VIEW_TYPES,
  viewFov,
  viewTarget,
  boxInertia,
  curveRpm,
  derivedTable,
  DERIVED_MAX_SPEED,
  displayStats,
  dragForce,
  driveAccel,
  DRIVE_TYPES,
  driveType,
  ECU,
  ENGINE,
  engineTorque,
  frictionTorque,
  maxWheelAngle,
  MPS_TO_MPH,
  NfsuDisplayStats,
  NfsuLevels,
  NfsuPhysics,
  nitrousTorque,
  NITROUS,
  powerHp,
  REV_LIMIT_MARGIN,
  rideRating,
  RPM_PER_RAD,
  rpmAt,
  shiftPoints,
  speedAt,
  springForce,
  STEER_TABLE_MAX_SPEED,
  stockLevels,
  SUSPENSION,
  TIRES,
  topGear,
  TRANSMISSION,
  TURBO,
  turningRadius,
  UPGRADE_CATEGORIES,
  WEIGHT,
} from './nfsu-car-specs';
import { MatTooltip } from '@angular/material/tooltip';
import { BlockActionsComponent } from '../../common/block-actions/block-actions.component';
import { CompoundBlockUiComponent } from '../../library/compound.block-ui/compound.block-ui.component';
import { MatTabGroup, MatTab, MatTabContent } from '@angular/material/tabs';
import { NgTemplateOutlet } from '@angular/common';
import { MatButton } from '@angular/material/button';

export type NfsuGearRow = {
  index: number;
  name: string;
  color: string;
  ratio: number;
  maxSpeed: number;
  shiftUp: number | null;
  shiftDown: number | null;
  peakAccel: number;
};

// a tuning of the garage: every category at one level, with or without the unique parts
export type NfsuTuningRow = {
  label: string;
  levels: NfsuLevels;
  physics: NfsuPhysics;
  stats: NfsuDisplayStats;
  peakTorque: number;
  mass: number;
  topSpeed: number;
  rating: number | null;
};

export const gearName = (g: number) => (g === 0 ? 'R' : g === 1 ? 'N' : `${g - 1}`);
const PATH_SEP = '/';
const TORQUE_POINTS = ['idle', '1', '2', '3', '4', '5', '6', '7', 'max'];

// Editor of the NFS Underground car types table (GLOBALB chunk 0x34600, `NfsuCarTypeInfos`): a list of the car types
// and, for the one picked, the garage's figures and tabs per subsystem with charts, every value computed as Speed1.exe
// does (`nfsu-car-specs.ts`). The charts show the ride of the picked upgrade levels (the tuning bar, the garage's
// RideInfo_ApplyUpgrades); a category at a level edits that level's row (gearbox, tyres, suspension, brakes, nitrous,
// turbo), the stock values otherwise
@Component({
  selector: 'app-nfsu-car-types-block-ui',
  templateUrl: './nfsu-car-types.block-ui.component.html',
  styleUrls: [
    '../../eac/player-car-physics.block-ui/player-car-physics.block-ui.component.scss',
    '../nfs6-ps2-car-types.block-ui/nfs6-ps2-car-types.block-ui.component.scss',
    './nfsu-car-types.block-ui.component.scss',
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    MatTooltip,
    BlockActionsComponent,
    CompoundBlockUiComponent,
    SliderFieldComponent,
    StatTilesComponent,
    MatTabGroup,
    MatTab,
    MatTabContent,
    CurveEditorComponent,
    NgTemplateOutlet,
    MatButton,
  ],
})
export class NfsuCarTypesBlockUiComponent extends CarSpecEditorBase {
  selected = 0;
  selectedTab = 0;
  filter = '';
  levels: NfsuLevels = stockLevels();
  readonly categories = UPGRADE_CATEGORIES;
  readonly fmt = fmt;
  readonly gearName = gearName;

  // the scalar fields of each subsystem, edited through the generic field editors
  readonly groups: { [sub: string]: string[] } = {
    engine: ['idle_rpm', 'redline_rpm', 'max_rpm', 'inertia'],
    drive_train: ['num_gears', 'clutch_stiffness', 'clutch_rate', 'shift_up_fraction', 'unused_4'],
    rigid_body: ['mass', 'dimensions', 'yaw_inertia_scale'],
    aero: ['drag', 'front_downforce', 'rear_downforce'],
    controls: ['yaw_boost', 'yaw_boost_ebrake', 'max_moment_z', 'max_moment_z_sim', 'speed_limiter'],
    brakes: ['brake_torque', 'handbrake_torque'],
    nitrous: ['tank_seconds', 'shots', 'torque_factor'],
    identity: ['name', 'base_model_name', 'manufacturer', 'geometry_path', 'compressed_geometry_path'],
    front_end: [
      'price',
      'default_status',
      'tyre_size',
      'default_paint',
      'car_type_index',
      'kind',
      'name_hash',
      'is_hp',
    ],
    paints: ['num_skins', 'skins', 'default_skin'],
    camera: ['num_views', 'num_split_screen_views'],
    engine_sound: [
      'turbo_spool_max',
      'shift_up_rpm_drop',
      'shift_up_drop_time',
      'shift_up_rpm_overshoot',
      'shift_up_settle_time',
      'shift_up_boost',
      'shift_up_boost_time',
      'shift_up_clunk_delay',
      'shift_down_rpm_drop',
      'shift_down_drop_time',
      'shift_down_blip',
      'shift_down_blip_time',
      'shift_down_blip_drop',
      'shift_down_blip_drop_time',
      'shift_down_settle_rate',
      'shift_down_clunk_delay',
      'load_rise_time',
      'load_rise_drop',
      'load_volume',
      'load_crossfade',
      'load_fall_time',
      'pitch_offset',
      'blow_off_volume_1',
    ],
    body: ['center_of_gravity'],
  };

  readonly sliders: { [sub: string]: [string, SliderSpec][] } = {
    drive_train: [['rear_torque_split', { min: 0, max: 1, step: 0.01, scale: 100, unit: '% rear' }]],
    aero: [['downforce_factor', { min: 0, max: 0.1, step: 0.001, unit: '×' }]],
    controls: [['steering_scale', { min: 0.5, max: 2, step: 0.01, unit: '×' }]],
    brakes: [['brake_balance', { min: 0, max: 1, step: 0.01, scale: 100, unit: '% rear' }]],
  };

  // the level rows of each category on the Upgrades tab (generic field editors; their curves have charts)
  readonly upgradeRows: { key: string; label: string; category: number | null; names?: string[] }[] = [
    { key: 'weight_upgrades', label: 'Weight reduction', category: WEIGHT },
    {
      key: 'suspension_upgrades',
      label: 'Suspension (springs on the Chassis tab)',
      category: SUSPENSION,
      names: ['lowering', 'front_wheel_raise', 'rear_wheel_raise'],
    },
    {
      key: 'engine_upgrades',
      label: 'Engine (torque deltas in the chart)',
      category: ENGINE,
      names: ['idle_rpm', 'redline_rpm', 'max_rpm', 'inertia', 'friction_curve'],
    },
    {
      key: 'ecu_upgrades',
      label: 'ECU (torque deltas in the chart)',
      category: ECU,
      names: ['idle_rpm', 'redline_rpm', 'max_rpm', 'inertia', 'friction_curve'],
    },
    { key: 'nitrous_upgrades', label: 'Nitrous', category: NITROUS, names: ['tank_seconds', 'shots', 'torque_factor'] },
    {
      key: 'transmission_upgrades',
      label: 'Transmission (gearing on the Gearbox tab)',
      category: TRANSMISSION,
      names: ['front_final_drive', 'rear_final_drive', 'rear_torque_split', 'clutch_stiffness', 'clutch_rate'],
    },
    {
      key: 'brake_upgrades',
      label: 'Brakes',
      category: BRAKES,
      names: ['brake_torque', 'handbrake_torque', 'brake_balance'],
    },
    {
      key: 'aero_upgrades_9',
      label: 'Body aero, category 9 (level 3 only)',
      category: null,
      names: ['front_downforce', 'rear_downforce', 'downforce_factor'],
    },
    {
      key: 'aero_upgrades_10',
      label: 'Body aero, category 10 (level 3 only)',
      category: null,
      names: ['front_downforce', 'rear_downforce', 'downforce_factor'],
    },
  ];

  carSchema?: BlockSchema;
  ride?: NfsuPhysics;
  aeroLevel = 0;
  derived: number[] = [];
  rating: { rating: number | null; sum: number; topSpeed: number } = { rating: null, sum: 0, topSpeed: 0 };
  stats?: NfsuDisplayStats;
  tiles: StatTile[] = [];
  gears: NfsuGearRow[] = [];
  tunings: NfsuTuningRow[] = [];

  // engine
  engineSeries: CurveSeries[] = [];
  engineMarkers: CurveMarker[] = [];
  readonly rpmAxis: CurveAxis = { label: 'Engine speed (rpm)', min: 0, format: v => fmt(v, 0) };
  readonly torqueAxis: CurveAxis = { label: 'Torque (N·m)', min: 0 };
  readonly powerAxis: CurveAxis = { label: 'Power (hp)', min: 0 };
  readonly describeRpm = (rpm: number) => `${fmt(rpm, 0)} rpm`;

  // gearbox
  gearSeries: CurveSeries[] = [];
  gearMarkers: CurveMarker[] = [];
  accelSeries: CurveSeries[] = [];
  accelMarkers: CurveMarker[] = [];
  readonly speedAxis: CurveAxis = { label: 'Speed (km/h)', min: 0, format: v => fmt(v, 0) };
  readonly accelAxis: CurveAxis = { label: 'Acceleration (m/s²)', min: 0 };
  readonly describeSpeed = (kmh: number) =>
    `${fmt(kmh, 1)} km/h · ${fmt((kmh / MPS_TO_KMH) * MPS_TO_MPH, 1)} mph · ${fmt(kmh / MPS_TO_KMH, 1)} m/s`;

  // chassis
  wheelSeries: CurveSeries[] = [];
  readonly planXAxis: CurveAxis = { label: 'Y, left (m)', format: v => fmt(v, 2) };
  readonly planYAxis: CurveAxis = { label: 'X, forward (m)' };
  gripSeries: CurveSeries[] = [];
  readonly gripAxis: CurveAxis = {
    label: 'Grip',
    categories: ['Front lateral', 'Front sliding', 'Rear lateral', 'Rear sliding'],
  };
  readonly gripYAxis: CurveAxis = { label: 'Grip × load', min: 0 };
  springSeries: CurveSeries[] = [];
  readonly heightAxis: CurveAxis = { label: 'Suspension height (m, compression +)', format: v => fmt(v, 3) };
  readonly forceAxis: CurveAxis = { label: 'Spring force' };

  // aero and steering
  aeroSeries: CurveSeries[] = [];
  aeroMarkers: CurveMarker[] = [];
  readonly kNAxis: CurveAxis = { label: 'Force (kN)', min: 0 };
  steerSeries: CurveSeries[] = [];
  radiusSeries: CurveSeries[] = [];
  readonly steerAxis: CurveAxis = { label: 'Front wheels at full lock (°)', min: 0 };
  readonly radiusAxis: CurveAxis = { label: 'Turning radius (m)', min: 0 };

  // engine sound
  soundBlockPicked: number | null = null;
  volumeSeries: CurveSeries[] = [];
  balanceSeries: CurveSeries[] = [];
  balanceMarkers: CurveMarker[] = [];
  shiftVolumeSeries: CurveSeries[] = [];
  shiftSequenceSeries: CurveSeries[] = [];
  shiftSequenceNote = '';
  readonly msAxis: CurveAxis = { label: 'Time from the shift (ms)', min: 0, format: v => fmt(v, 0) };
  readonly volumeAxis: CurveAxis = { label: 'Volume (0..32767)', min: 0, max: 32767, format: v => fmt(v, 0) };
  readonly volumeKindAxis: CurveAxis = {
    label: 'Sound',
    categories: ['Turbo spool', 'Blow-off', 'Nitrous', 'Gear change', 'Layer A', 'Layer B'],
  };
  readonly balanceAxis: CurveAxis = { label: 'Layer balance (0..1024)', min: 0, max: 1024, format: v => fmt(v, 0) };
  readonly soundRpmAxis: CurveAxis = {
    label: 'Sound rpm (10000 = max rpm)',
    min: 0,
    max: SOUND_RPM_MAX,
    format: v => fmt(v, 0),
  };
  readonly volumeFields = [
    'turbo_spool_volume',
    'blow_off_volume',
    'nitrous_volume',
    'shift_volume',
    'layer_a_volume',
    'layer_b_volume',
  ];

  // camera and gauges
  readonly viewTypes = VIEW_TYPES;
  cameraSeries: CurveSeries[] = [];
  readonly distanceAxis: CurveAxis = { label: 'X, forward (m)', format: v => fmt(v, 1) };
  readonly camHeightAxis: CurveAxis = { label: 'Z, height (m)' };
  gaugeSeries: CurveSeries[] = [];
  readonly needleAxis: CurveAxis = { label: 'Needle angle (°)' };

  // front end
  weightSeries: CurveSeries[] = [];
  readonly weightGroupAxis: CurveAxis = {
    label: 'Track group (race number / 10 - 1)',
    categories: ['[0]', '[1]', '[2]', '[3]', '[4]'],
  };
  readonly weightAxis: CurveAxis = { label: 'Weight', min: 0 };

  // upgrades
  tuningSeries: CurveSeries[] = [];
  deltaSeries: { [key: string]: CurveSeries[] } = {};
  readonly pointAxis: CurveAxis = { label: 'Torque curve point (idle .. max rpm)', categories: TORQUE_POINTS };
  readonly deltaAxis: CurveAxis = { label: 'Torque (N·m)' };

  // ---------- data ----------

  get carTypes(): any[] {
    return (this.resourceData?.['car_types'] as any[]) || [];
  }

  get car(): any {
    return this.carTypes[this.selected];
  }

  get carId(): string {
    return joinId(this.resourceId!, 'car_types', this.selected);
  }

  get isTraffic(): boolean {
    return this.car?.kind !== 0;
  }

  get isHp(): boolean {
    return !!this.car?.is_hp;
  }

  subId(...path: (string | number)[]): string {
    return joinId(this.carId, ...path);
  }

  subSchema(...path: (string | number)[]): BlockSchema | undefined {
    let s: BlockSchema | undefined = this.carSchema;
    for (const p of path) {
      if (!s) return undefined;
      if (typeof p === 'number') s = s['child_schema'];
      else {
        // a name under an array: its items' field
        if (!s.fields && s['child_schema']) s = s['child_schema'];
        s = s!.fields?.find((f: any) => f.name === p)?.schema;
      }
    }
    return s;
  }

  describe(...path: string[]): string {
    const name = path[path.length - 1];
    let parent = this.subSchema(...path.slice(0, -1));
    if (parent && !parent.fields && parent['child_schema']) parent = parent['child_schema'];
    return parent?.fields?.find((f: any) => f.name === name)?.description || '';
  }

  // the generic field editors of the sub-block at `path` (a list: templates take no spread arguments)
  pathId(path: (string | number)[]): string {
    return path.length ? this.subId(...path) : this.carId;
  }

  pathSchema(path: (string | number)[]): BlockSchema | undefined {
    return this.subSchema(...path);
  }

  pathData(path: (string | number)[]): any {
    let v = this.car;
    for (const p of path) v = v?.[p];
    return v;
  }

  pathName(path: (string | number)[]): string {
    return path.join(PATH_SEP) || this.car?.name;
  }

  get visibleCars(): { index: number; car: any }[] {
    const f = this.filter.trim().toUpperCase();
    return this.carTypes
      .map((car, index) => ({ index, car }))
      .filter(x => !f || `${x.car.name} ${x.car.manufacturer}`.toUpperCase().includes(f));
  }

  select(index: number) {
    this.selected = index;
    this.refresh();
    this.cdr.markForCheck();
  }

  setCar(path: (string | number)[], value: any) {
    this.setValue(['car_types', this.selected, ...path], value);
  }

  setCarField(path: (string | number)[], name: string, value: any) {
    this.setCar([...path, name], value);
  }

  onCarNumber(path: (string | number)[], raw: string, integer: boolean = false) {
    const v = parseFloat(raw);
    if (isFinite(v)) this.setCar(path, integer ? Math.round(v) : v);
  }

  round(v: number, digits: number): number {
    const k = Math.pow(10, digits);
    return Math.round(v * k) / k;
  }

  // ---------- the tuning (upgrade levels the charts show) ----------

  level(category: number): number {
    return this.levels.level[category] | 0;
  }

  // the category's values the ride takes at the picked level: its row, or the stock values
  get driveTrainPath(): (string | number)[] {
    const l = this.level(TRANSMISSION);
    return l ? ['transmission_upgrades', l - 1] : ['drive_train'];
  }

  tirePath(axle: number): (string | number)[] {
    const l = this.level(TIRES);
    return l ? ['tire_upgrades', l - 1, axle ? 'rear' : 'front'] : ['tires', axle];
  }

  suspensionPath(axle: number): (string | number)[] {
    const l = this.level(SUSPENSION);
    return l ? ['suspension_upgrades', l - 1, axle ? 'rear' : 'front'] : ['suspensions', axle];
  }

  get brakePath(): (string | number)[] {
    const l = this.level(BRAKES);
    return l ? ['brake_upgrades', l - 1] : ['controls'];
  }

  get nitrousPath(): (string | number)[] {
    const l = this.level(NITROUS);
    return l ? ['nitrous_upgrades', l - 1] : ['nitrous'];
  }

  get turboPath(): (string | number)[] {
    const l = this.level(TURBO);
    return l ? ['turbo_upgrades', l - 1, 'turbo_torque_curve'] : ['engine', 'turbo_torque_curve'];
  }

  // where a category's values come from, for the tabs' notes
  source(category: number): string {
    const l = this.level(category);
    return l ? `${UPGRADE_CATEGORIES[category]} level ${l}` : 'stock';
  }

  setLevel(category: number, value: string | number) {
    const level = [...this.levels.level];
    level[category] = +value | 0;
    this.levels = { ...this.levels, level };
    this.refresh();
  }

  setUnique(category: number, value: boolean) {
    const unique = [...this.levels.unique];
    unique[category] = value;
    this.levels = { ...this.levels, unique };
    this.refresh();
  }

  setDrift(value: boolean) {
    this.levels = { ...this.levels, drift: value };
    this.refresh();
  }

  setAllLevels(level: number, unique: boolean) {
    this.levels = { level: new Array(9).fill(level), unique: new Array(9).fill(unique), drift: this.levels.drift };
    this.refresh();
  }

  get isStockTuning(): boolean {
    return this.levels.level.every(x => !x) && this.levels.unique.every(x => !x) && !this.levels.drift;
  }

  // ---------- refresh ----------

  protected refresh(): void {
    const d = this.resourceData;
    if (!d || !Array.isArray(d['car_types']) || !d['car_types'].length) return;
    this.carSchema = this.resourceSchema?.fields?.find((f: any) => f.name === 'car_types')?.schema?.['child_schema'];
    if (this.selected >= this.carTypes.length) this.selected = 0;
    const car = this.car;
    if (!car?.engine || !car?.drive_train || !car?.unique_upgrades) return;
    const { physics, aeroLevel } = applyUpgrades(car, this.levels);
    this.ride = physics;
    this.aeroLevel = aeroLevel;
    this.derived = derivedTable(physics);
    this.rating = rideRating(physics, this.derived, this.isTraffic);
    this.stats = displayStats(physics);
    this.buildEngine();
    this.buildGears();
    this.buildChassis();
    this.buildAero();
    this.buildSteering();
    this.buildUpgrades();
    this.buildSound();
    this.buildCamera();
    this.buildGauges();
    this.buildFrontEnd();
    this.buildTiles();
    this.cdr.markForCheck();
  }

  // end of the speed axes: a bit past the top speed and the top gear at max rpm
  private get speedEnd(): number {
    const p = this.ride!;
    const top = speedAt(p, topGear(p.drive_train), p.engine.max_rpm);
    return Math.max(30, Math.min(DERIVED_MAX_SPEED * 1.2, Math.max(top, this.rating.topSpeed))) * 1.1;
  }

  // ---------- engine ----------

  private buildEngine(torques: number[] = this.car.engine.torque_curve, turbo?: number[]) {
    const car = this.car;
    const stock = { ...car.engine, torque_curve: torques };
    const turboCurve: number[] = turbo ?? this.pathData(this.turboPath);
    const nm = (v: number) => v * 1000;
    // the ride's engine with a dragged point previewed: the stock curve's change carries over
    const ride = this.ride!.engine;
    const delta = torques.map((t, i) => t - car.engine.torque_curve[i]);
    const turboDelta = turboCurve.map((t, i) => t - (this.pathData(this.turboPath) as number[])[i]);
    const e = { ...ride, torque_curve: ride.torque_curve.map((t, i) => t + delta[i] + turboDelta[i]) };
    const fine: CurvePoint[] = [];
    const power: CurvePoint[] = [];
    const boost: CurvePoint[] = [];
    const nos = this.ride!.nitrous;
    for (let rpm = e.idle_rpm; rpm <= e.max_rpm; rpm += 50) {
      const t = engineTorque(e, rpm, this.isHp);
      fine.push({ x: rpm, y: nm(t) });
      power.push({ x: rpm, y: powerHp(t, rpm) });
      if (nos.tank_seconds > 0) boost.push({ x: rpm, y: nm(t + nitrousTorque(e, nos.torque_factor, rpm)) });
    }
    const editable = (id: string, label: string, color: string, curve: number[], dashed = false): CurveSeries => ({
      id,
      label,
      color,
      dashed,
      points: curve.map((t, i) => ({ x: curveRpm(stock, i, curve.length), y: nm(t) })),
      style: 'points',
      editable: 'y',
      y: { min: 0, step: 1 },
      pointLabels: curve.map((_, i) => `point ${i}`),
      formatY: v => fmt(v, 0) + ' N·m',
    });
    this.engineSeries = [
      editable('torque_curve', 'Stock torque curve', '#3f51b5', torques),
      editable(
        'turbo_torque_curve',
        this.level(TURBO) ? `Turbo curve (level ${this.level(TURBO)})` : 'Stock turbo curve',
        '#00897b',
        turboCurve,
      ),
      {
        id: 'ride',
        label: this.isStockTuning ? 'Torque (curve + turbo)' : 'Torque of the tuning',
        color: '#7986cb',
        points: fine,
        formatY: v => fmt(v, 0) + ' N·m',
      },
      ...(boost.length
        ? [
            {
              id: 'nitrous',
              label: 'With nitrous',
              color: '#8e24aa',
              dashed: true,
              points: boost,
              formatY: (v: number) => fmt(v, 0) + ' N·m',
            },
          ]
        : []),
      {
        id: 'friction_curve',
        label: 'Engine braking',
        color: '#8d6e63',
        dashed: true,
        points: car.engine.friction_curve.map((t: number, i: number) => ({
          x: curveRpm(stock, i, car.engine.friction_curve.length),
          y: nm(t),
        })),
        editable: 'y',
        y: { min: 0, step: 1 },
        formatY: v => fmt(v, 0) + ' N·m',
      },
      {
        id: 'power',
        label: 'Power',
        color: '#e64a19',
        axis: 'right',
        points: power,
        formatY: v => `${fmt(v, 0)} hp`,
      },
    ];
    const marker = (id: string, label: string, color: string): CurveMarker => ({
      id,
      label,
      color,
      value: car.engine[id],
      editable: true,
      constraints: { min: 0, step: 50 },
      format: v => fmt(v, 0),
    });
    this.engineMarkers = [
      marker('idle_rpm', 'Idle', '#757575'),
      marker('redline_rpm', 'Redline', '#d32f2f'),
      marker('max_rpm', `Max (limiter from -${REV_LIMIT_MARGIN})`, '#424242'),
    ];
  }

  onEnginePreview(e: CurveSeriesChange) {
    if (e.seriesId === 'torque_curve') this.buildEngine(e.points.map(p => p.y / 1000));
    else if (e.seriesId === 'turbo_torque_curve')
      this.buildEngine(
        undefined,
        e.points.map(p => p.y / 1000),
      );
  }

  onEngineChange(e: CurveSeriesChange) {
    const path =
      e.seriesId === 'turbo_torque_curve'
        ? this.turboPath
        : e.seriesId === 'torque_curve' || e.seriesId === 'friction_curve'
          ? ['engine', e.seriesId]
          : null;
    if (!path) return;
    const curve = [...(this.pathData(path) as number[])];
    for (const i of e.changed) curve[i] = Math.max(0, Math.round(e.points[i].y) / 1000);
    this.setCar(path, curve);
  }

  onEngineMarker(e: CurveMarkerChange) {
    this.setCar(['engine', e.markerId], Math.round(e.value));
  }

  get frictionAt(): number {
    return frictionTorque(this.ride!.engine, this.ride!.engine.max_rpm) * 1000;
  }

  // ---------- gearbox ----------

  private buildGears(ratios: number[] = this.ride!.drive_train.gear_ratios) {
    const p: NfsuPhysics = { ...this.ride!, drive_train: { ...this.ride!.drive_train, gear_ratios: ratios } };
    const d = p.drive_train;
    const e = p.engine;
    const top = topGear(d);
    const { up, down } = shiftPoints(d, e);
    this.gears = [];
    let peak = 0;
    for (let rpm = e.idle_rpm; rpm < e.max_rpm; rpm += 50) peak = Math.max(peak, engineTorque(e, rpm, this.isHp));
    for (let g = 0; g <= top; g++) {
      const k = rpmAt(p, g, 1);
      this.gears.push({
        index: g,
        name: gearName(g),
        color: g >= 2 ? GEAR_COLORS[(g - 2) % GEAR_COLORS.length] : '#9e9e9e',
        ratio: ratios[g],
        maxSpeed: speedAt(p, g, e.max_rpm) * MPS_TO_KMH,
        shiftUp: g >= 2 && up[g] !== undefined ? up[g] : null,
        shiftDown: g >= 3 && down[g] !== undefined ? down[g] : null,
        // torque x ratio x final drive / radius / mass: rpmAt's rpm per m/s is ratio x final drive / radius x 9.549
        peakAccel: p.rigid_body.mass && k ? (peak * k) / RPM_PER_RAD / p.rigid_body.mass : 0,
      });
    }
    const forward = this.gears.filter(g => g.index >= 2 && g.ratio > 0);
    this.gearSeries = forward.map(g => ({
      id: 'gear-' + g.index,
      label: g.name,
      color: g.color,
      points: [
        { x: 0, y: 0 },
        { x: g.maxSpeed, y: e.max_rpm },
      ],
      editable: 'x' as const,
      lockedIndices: [0],
      x: { min: 1, step: 0.1 },
      pointLabels: ['', 'speed at max rpm, drag to change the ratio'],
      formatY: v => fmt(v, 0) + ' rpm',
    }));
    const shifts = forward.filter(g => g.shiftUp !== null && g.index < top);
    const drops: CurvePoint[] = [];
    for (const g of shifts) {
      const next = this.gears[g.index + 1];
      if (!next) continue;
      const v = speedAt(p, g.index, g.shiftUp!) * MPS_TO_KMH;
      drops.push({ x: v, y: g.shiftUp! }, { x: v, y: (g.shiftUp! * next.ratio) / g.ratio }, { x: NaN, y: NaN });
    }
    this.gearSeries.push(
      {
        id: 'drops',
        label: 'Rpm drop',
        color: '#9e9e9e',
        points: drops,
        dashed: true,
        strokeWidth: 1,
        hideInLegend: true,
        inTooltip: false,
      },
      {
        id: 'up',
        label: 'Shift up',
        color: '#424242',
        style: 'points',
        points: shifts.map(g => ({ x: speedAt(p, g.index, g.shiftUp!) * MPS_TO_KMH, y: g.shiftUp! })),
        pointLabels: shifts.map(g => `${g.name} → ${gearName(g.index + 1)}`),
        formatY: v => fmt(v, 0) + ' rpm',
      },
      {
        id: 'down',
        label: 'Shift down',
        color: '#90a4ae',
        style: 'points',
        points: forward
          .filter(g => g.shiftDown !== null)
          .map(g => ({ x: speedAt(p, g.index, g.shiftDown!) * MPS_TO_KMH, y: g.shiftDown! })),
        pointLabels: forward.filter(g => g.shiftDown !== null).map(g => `${g.name} → ${gearName(g.index - 1)}`),
        formatY: v => fmt(v, 0) + ' rpm',
      },
    );
    this.gearMarkers = [
      {
        id: 'redline_rpm',
        value: e.redline_rpm,
        orientation: 'horizontal',
        label: 'Redline',
        color: '#d32f2f',
        format: v => fmt(v, 0),
      },
    ];

    // acceleration from the drive force of each gear, the garage's table and the air drag, at full throttle
    const formatY = (v: number) => `${fmt(v, 2)} m/s²`;
    const mass = p.rigid_body.mass;
    this.accelSeries = forward.map(g => {
      const points: CurvePoint[] = [];
      for (let rpm = e.idle_rpm; rpm <= e.max_rpm; rpm += 100) {
        points.push({ x: speedAt(p, g.index, rpm) * MPS_TO_KMH, y: driveAccel(p, g.index, rpm, this.isHp) });
      }
      return { id: 'accel-' + g.index, label: g.name, color: g.color, points, formatY };
    });
    const drag: CurvePoint[] = [];
    for (let v = 0; v <= this.speedEnd; v += 1)
      drag.push({ x: v * MPS_TO_KMH, y: mass ? dragForce(p.aero.drag, v) / mass : 0 });
    this.accelSeries.push(
      {
        id: 'derived',
        label: "Garage's table",
        color: '#212121',
        dashed: true,
        strokeWidth: 1,
        points: this.derived.map((y, i) => ({ x: ((DERIVED_MAX_SPEED * i) / 63) * MPS_TO_KMH, y })),
        formatY,
      },
      { id: 'drag', label: 'Air drag', color: '#00897b', dashed: true, points: drag, formatY },
    );
    this.accelMarkers = [
      {
        id: 'top_speed',
        value: this.rating.topSpeed * MPS_TO_KMH,
        label: 'Top speed',
        color: '#455a64',
        format: v => `${fmt(v, 0)} km/h · ${fmt((v / MPS_TO_KMH) * MPS_TO_MPH, 0)} mph`,
      },
    ];
  }

  onGearPreview(e: CurveSeriesChange) {
    if (!e.seriesId.startsWith('gear-')) return;
    const ratios = [...this.ride!.drive_train.gear_ratios];
    ratios[+e.seriesId.substring(5)] = this.ratioForSpeed(e.points[1].x);
    this.buildGears(ratios);
  }

  onGearChange(e: CurveSeriesChange) {
    if (!e.seriesId.startsWith('gear-')) return;
    this.setCar([...this.driveTrainPath, 'gear_ratios', +e.seriesId.substring(5)], this.ratioForSpeed(e.points[1].x));
  }

  onGearRatio(gear: number, raw: string) {
    this.onCarNumber([...this.driveTrainPath, 'gear_ratios', gear], raw);
  }

  // the gear ratio reaching `kmh` at max rpm
  ratioForSpeed(kmh: number): number {
    const p = this.ride!;
    const k = rpmAt({ ...p, drive_train: { ...p.drive_train, gear_ratios: [1] } }, 0, 1);
    return kmh > 0 && k > 0 ? this.round(p.engine.max_rpm / (kmh / MPS_TO_KMH) / k, 3) : 0;
  }

  get driveLayout(): string {
    const split = this.ride!.drive_train.rear_torque_split;
    return `${DRIVE_TYPES[driveType(split)]} · ${fmt(split * 100, 1)}% rear`;
  }

  // ---------- chassis ----------

  private buildChassis() {
    const c = this.car;
    const names = ['FL', 'FR', 'RR', 'RL'];
    const wheels: any[] = c.wheels;
    this.wheelSeries = [
      {
        id: 'wheels',
        label: 'Wheels',
        color: '#3f51b5',
        style: 'points',
        points: wheels.map(w => ({ x: w.position[1], y: w.position[0] })),
        editable: 'xy',
        x: { step: 0.005 },
        y: { step: 0.005 },
        pointLabels: names,
        formatY: v => fmt(v, 3) + ' m',
      },
      {
        id: 'edges',
        label: 'Outer edges',
        color: '#9fa8da',
        points: wheels.flatMap(w => [
          { x: w.outer_edge, y: w.position[0] - 0.1 },
          { x: w.outer_edge, y: w.position[0] + 0.1 },
          { x: NaN, y: NaN },
        ]),
        inTooltip: false,
        strokeWidth: 3,
      },
      {
        id: 'cog',
        label: 'Centre of gravity',
        color: '#e53935',
        style: 'points',
        points: [{ x: c.center_of_gravity[1], y: c.center_of_gravity[0] }],
        editable: 'xy',
        x: { step: 0.005 },
        y: { step: 0.005 },
        formatY: v => fmt(v, 3) + ' m',
      },
      {
        id: 'body',
        label: 'Body (dimensions)',
        color: '#9e9e9e',
        dashed: true,
        points: this.bodyOutline(),
        inTooltip: false,
      },
    ];
    const t = [this.ride!.tires[0], this.ride!.tires[1]];
    this.gripSeries = [
      {
        id: 'grip',
        label: this.level(TIRES) || this.levels.unique[TIRES] || this.levels.drift ? 'Grip of the tuning' : 'Grip',
        color: '#6d4c41',
        style: 'bars',
        points: [t[0].lateral_grip, t[0].longitudinal_grip, t[1].lateral_grip, t[1].longitudinal_grip].map((y, x) => ({
          x,
          y,
        })),
        editable: 'y',
        y: { min: 0, step: 0.01 },
        formatY: v => '× ' + fmt(v, 2),
      },
    ];
    this.springSeries = this.ride!.suspensions.map((s: any, i: number) => {
      const points: CurvePoint[] = [];
      const n = 40;
      for (let k = 0; k <= n; k++) {
        const h = s.min_height + ((s.max_height - s.min_height) * k) / n;
        points.push({ x: h, y: springForce(s.stiffness, s.progression, h) });
      }
      return {
        id: 'spring-' + i,
        label: i ? 'Rear' : 'Front',
        color: i ? '#f4511e' : '#1e88e5',
        points,
        formatY: (v: number) => fmt(v, 2),
      };
    });
  }

  private bodyOutline(): CurvePoint[] {
    const [l, w] = this.car.rigid_body.dimensions;
    const cog = this.car.center_of_gravity;
    const hl = l / 2;
    const hw = w / 2;
    return [
      { x: cog[1] - hw, y: cog[0] - hl },
      { x: cog[1] + hw, y: cog[0] - hl },
      { x: cog[1] + hw, y: cog[0] + hl },
      { x: cog[1] - hw, y: cog[0] + hl },
      { x: cog[1] - hw, y: cog[0] - hl },
    ];
  }

  onPlanChange(e: CurveSeriesChange) {
    const r = (v: number) => this.round(v, 4);
    if (e.seriesId === 'wheels') {
      const entries: [(string | number)[], any][] = [];
      for (const i of e.changed) {
        const pos = this.car.wheels[i].position;
        entries.push([
          ['car_types', this.selected, 'wheels', i, 'position'],
          [r(e.points[i].y), r(e.points[i].x), pos[2]],
        ]);
      }
      this.setValues(entries);
    } else if (e.seriesId === 'cog') {
      const pos = this.car.center_of_gravity;
      this.setCar(['center_of_gravity'], [r(e.points[0].y), r(e.points[0].x), pos[2]]);
    }
  }

  // a grip bar writes the tyres the tuning takes (a TIRES level's row, else the stock tyres); the unique and drift
  // changes stay on top of it
  onGripChange(e: CurveSeriesChange) {
    const keys: [number, string][] = [
      [0, 'lateral_grip'],
      [0, 'longitudinal_grip'],
      [1, 'lateral_grip'],
      [1, 'longitudinal_grip'],
    ];
    this.setValues(
      e.changed.map(i => {
        const [axle, key] = keys[i];
        const offset = this.ride!.tires[axle][key] - this.pathData(this.tirePath(axle))[key];
        return [['car_types', this.selected, ...this.tirePath(axle), key], this.round(e.points[i].y - offset, 3)];
      }),
    );
  }

  get wheelbase(): number {
    const w = this.car.wheels;
    return (w[0]?.position?.[0] || 0) - (w[3]?.position?.[0] || 0);
  }

  get track(): number {
    const w = this.car.wheels;
    return (w[0]?.position?.[1] || 0) - (w[1]?.position?.[1] || 0);
  }

  // the inertia tensor of the dimensions, as the weight upgrade writes it into every ride
  get boxTensor(): number[] {
    const rb = this.car.rigid_body;
    const [a, b, c] = boxInertia(rb.mass, rb.dimensions[0], rb.dimensions[1], rb.dimensions[2]);
    return [a, 0, 0, 0, 0, b, 0, 0, 0, 0, c, 0, 0, 0, 0, 1];
  }

  get tensorMatchesBox(): boolean {
    const t: number[] = this.car.rigid_body.inertia_tensor;
    return this.boxTensor.every((v, i) => Math.abs(v - t[i]) <= Math.max(1e-4, Math.abs(v) * 1e-4));
  }

  applyBoxTensor() {
    this.setCar(
      ['rigid_body', 'inertia_tensor'],
      this.boxTensor.map(v => Math.fround(v)),
    );
  }

  // ---------- aero and steering ----------

  private buildAero() {
    const a = this.ride!.aero;
    const drag: CurvePoint[] = [];
    const front: CurvePoint[] = [];
    const rear: CurvePoint[] = [];
    for (let v = 0; v <= this.speedEnd; v += 1) {
      drag.push({ x: v * MPS_TO_KMH, y: dragForce(a.drag, v) });
      front.push({ x: v * MPS_TO_KMH, y: a.front_downforce * v });
      rear.push({ x: v * MPS_TO_KMH, y: a.rear_downforce * v });
    }
    const formatY = (v: number) => fmt(v, 2) + ' kN';
    this.aeroSeries = [
      { id: 'drag', label: 'Drag, full throttle', color: '#00897b', points: drag, formatY },
      { id: 'front', label: 'Front downforce', color: '#1e88e5', points: front, formatY },
      { id: 'rear', label: 'Rear downforce', color: '#f4511e', points: rear, formatY },
    ];
    this.aeroMarkers = [
      {
        id: 'top_speed',
        value: this.rating.topSpeed * MPS_TO_KMH,
        label: 'Top speed',
        color: '#455a64',
        format: v => `${fmt(v, 0)} km/h`,
      },
    ];
  }

  private buildSteering() {
    const scale = this.car.controls.steering_scale || 0;
    const pad: CurvePoint[] = [];
    const keys: CurvePoint[] = [];
    const padR: CurvePoint[] = [];
    const keysR: CurvePoint[] = [];
    const end = Math.min(STEER_TABLE_MAX_SPEED, this.speedEnd);
    for (let v = 0; v <= end; v += 1) {
      const ap = maxWheelAngle(v, scale, false);
      const ak = maxWheelAngle(v, scale, true);
      pad.push({ x: v * MPS_TO_KMH, y: ap });
      keys.push({ x: v * MPS_TO_KMH, y: ak });
      padR.push({ x: v * MPS_TO_KMH, y: Math.min(2000, turningRadius(this.wheelbase, ap)) });
      keysR.push({ x: v * MPS_TO_KMH, y: Math.min(2000, turningRadius(this.wheelbase, ak)) });
    }
    const deg = (v: number) => fmt(v, 1) + '°';
    const m = (v: number) => fmt(v, 0) + ' m';
    this.steerSeries = [
      { id: 'pad', label: 'Analog', color: '#5e35b1', points: pad, formatY: deg },
      { id: 'keys', label: 'Keyboard, held', color: '#5e35b1', dashed: true, points: keys, formatY: deg },
    ];
    this.radiusSeries = [
      { id: 'pad', label: 'Analog', color: '#00897b', points: padR, formatY: m },
      { id: 'keys', label: 'Keyboard, held', color: '#00897b', dashed: true, points: keysR, formatY: m },
    ];
  }

  // ---------- upgrades ----------

  private buildUpgrades() {
    const car = this.car;
    const tuning = (label: string, level: number, unique: boolean): NfsuTuningRow => {
      const levels = { level: new Array(9).fill(level), unique: new Array(9).fill(unique), drift: this.levels.drift };
      const { physics } = applyUpgrades(car, levels);
      const table = derivedTable(physics);
      const r = rideRating(physics, table, this.isTraffic);
      let peakTorque = 0;
      for (let rpm = physics.engine.idle_rpm; rpm < physics.engine.max_rpm; rpm += 50)
        peakTorque = Math.max(peakTorque, engineTorque(physics.engine, rpm, this.isHp));
      return {
        label,
        levels,
        physics,
        stats: displayStats(physics),
        peakTorque,
        mass: physics.rigid_body.mass,
        topSpeed: r.topSpeed,
        rating: r.rating,
      };
    };
    this.tunings = [
      tuning('Stock', 0, false),
      tuning('Level 1', 1, false),
      tuning('Level 2', 2, false),
      tuning('Level 3', 3, false),
      tuning('Level 3 + unique', 3, true),
    ];
    const colors = ['#9e9e9e', '#42a5f5', '#1e88e5', '#3949ab', '#d81b60'];
    this.tuningSeries = this.tunings.map((t, i) => {
      const e = t.physics.engine;
      const points: CurvePoint[] = [];
      for (let rpm = e.idle_rpm; rpm <= e.max_rpm; rpm += 100)
        points.push({ x: rpm, y: engineTorque(e, rpm, this.isHp) * 1000 });
      return { id: 'tuning-' + i, label: t.label, color: colors[i], points, formatY: v => fmt(v, 0) + ' N·m' };
    });
    const nm = (v: number) => fmt(v, 0) + ' N·m';
    const delta = (key: string, rows: any[], field: string, label: string, color: string, i: number): CurveSeries => ({
      id: `${key}/${i}/${field}`,
      label,
      color,
      points: (rows[i]?.[field] as number[]).map((y, x) => ({ x, y: y * 1000 })),
      style: 'points',
      editable: 'y',
      y: { step: 1 },
      formatY: nm,
    });
    const levelColors = ['#42a5f5', '#1e88e5', '#3949ab'];
    const levelsOf = (key: string, field: string) =>
      [0, 1, 2].map(i => delta(key, car[key], field, `Level ${i + 1}`, levelColors[i], i));
    this.deltaSeries = {
      engine: levelsOf('engine_upgrades', 'torque_curve'),
      ecu: levelsOf('ecu_upgrades', 'torque_curve'),
      turbo: [
        {
          id: 'engine/turbo_torque_curve',
          label: 'Stock',
          color: '#9e9e9e',
          points: (car.engine.turbo_torque_curve as number[]).map((y, x) => ({ x, y: y * 1000 })),
          style: 'points',
          editable: 'y',
          y: { min: 0, step: 1 },
          formatY: nm,
        },
        ...[0, 1, 2].map(i => ({
          ...delta('turbo_upgrades', car.turbo_upgrades, 'turbo_torque_curve', `Level ${i + 1}`, levelColors[i], i),
          id: `turbo_upgrades/${i}/turbo_torque_curve`,
        })),
      ],
      unique: [
        ['engine_torque_curve', 'Engine', '#3949ab'],
        ['ecu_torque_curve', 'ECU', '#00897b'],
        ['turbo_torque_curve', 'Turbo', '#d81b60'],
      ].map(([field, label, color]) => ({
        id: `unique_upgrades/${field}`,
        label,
        color,
        points: (car.unique_upgrades[field] as number[]).map((y, x) => ({ x, y: y * 1000 })),
        style: 'points' as const,
        editable: 'y' as const,
        y: { step: 1 },
        formatY: nm,
      })),
    };
  }

  // a torque curve of an upgrade row (series id: its path under the car type, '/'-joined), in kN·m
  onDeltaChange(e: CurveSeriesChange) {
    const path = e.seriesId.split(PATH_SEP).map(x => (/^\d+$/.test(x) ? +x : x));
    const curve = [...(this.pathData(path) as number[])];
    for (const i of e.changed) curve[i] = Math.round(e.points[i].y) / 1000;
    this.setCar(path, curve);
  }

  isPicked(t: NfsuTuningRow): boolean {
    return (
      t.levels.level.every((x, i) => x === this.level(i)) &&
      t.levels.unique.every((x, i) => x === !!this.levels.unique[i])
    );
  }

  // ---------- engine sound ----------

  // the engine sound block the field editors show: the one the picked ENGINE level takes, unless picked here
  get soundBlock(): number {
    return this.soundBlockPicked ?? this.level(ENGINE);
  }

  pickSoundBlock(value: string | number) {
    this.soundBlockPicked = +value | 0;
    this.buildSound();
  }

  private buildSound() {
    const blocks: any[] = this.car.engine_sounds || [];
    const colors = ['#757575', '#42a5f5', '#1e88e5', '#3949ab'];
    const label = (i: number) => (i ? `Level ${i}` : 'Stock');
    this.volumeSeries = blocks.map((b, i) => ({
      id: `engine_sounds/${i}`,
      label: label(i),
      color: colors[i],
      style: 'points' as const,
      points: this.volumeFields.map((f, x) => ({ x, y: b[f] })),
      editable: 'y' as const,
      y: { min: 0, max: 32767, step: 100 },
      formatY: (v: number) => fmt(v, 0),
    }));
    this.shiftVolumeSeries = blocks.map((b, i) => {
      const points: CurvePoint[] = [];
      for (let r = 0; r <= SOUND_RPM_MAX; r += 250) points.push({ x: r, y: shiftSoundVolume(b.shift_volume, r) });
      return { id: `shift-${i}`, label: label(i), color: colors[i], points, formatY: (v: number) => fmt(v, 0) };
    });
    const b = blocks[this.soundBlock];
    if (!b) return;
    const a: CurvePoint[] = [];
    const bb: CurvePoint[] = [];
    for (let x = 0; x <= 1024; x += 16) {
      const v = layerVolumes(b.layer_a_volume, b.layer_b_volume, x);
      a.push({ x, y: v.a });
      bb.push({ x, y: v.b });
    }
    this.balanceSeries = [
      { id: 'a', label: 'Layer A', color: '#3949ab', points: a, formatY: v => fmt(v, 0) },
      { id: 'b', label: 'Layer B', color: '#00897b', points: bb, formatY: v => fmt(v, 0) },
    ];
    const marker = (id: string, text: string, color: string): CurveMarker => ({
      id,
      label: text,
      color,
      value: b[id],
      editable: true,
      constraints: { min: 0, max: 1024, step: 1 },
      format: v => fmt(v, 0),
    });
    this.balanceMarkers = [
      marker('layer_balance', 'Balance', '#d81b60'),
      marker('mode_2_layer_balance', 'Mode 2', '#8e24aa'),
    ];
    this.buildShiftSequences(b);
  }

  // the sound rpm over the ride's 1st -> 2nd up-shift and 3rd -> 2nd down-shift (its shift points)
  private buildShiftSequences(block: any) {
    const p = this.ride!;
    const d = p.drive_train;
    const r = d.gear_ratios;
    const max = p.engine.max_rpm;
    const { up, down } = shiftPoints(d, p.engine);
    const series = (
      id: string,
      text: string,
      color: string,
      from: number,
      to: number,
      isUp: boolean,
      gear: number,
    ) => ({
      id,
      label: text,
      color,
      points: shiftSoundSequence(block, soundRpm(from, max), soundRpm(to, max), isUp, gear).map(x => ({
        x: x.t,
        y: x.rpm,
      })),
      formatY: (v: number) => fmt(v, 0),
    });
    this.shiftSequenceSeries = [];
    const notes: string[] = [];
    if (r[2] && r[3] && up[2] !== undefined) {
      this.shiftSequenceSeries.push(series('up', 'Up 1st → 2nd', '#3949ab', up[2], (up[2] * r[3]) / r[2], true, 3));
      notes.push(`up at ${fmt(up[2], 0)} rpm`);
    }
    if (r[3] && r[4] && down[4] !== undefined) {
      this.shiftSequenceSeries.push(
        series('down', 'Down 3rd → 2nd', '#d81b60', down[4], (down[4] * r[3]) / r[4], false, 3),
      );
      notes.push(`down at ${fmt(down[4], 0)} rpm`);
    }
    this.shiftSequenceNote = notes.join(', ');
  }

  // a volume dot: series id `engine_sounds/<block>`, the point the volume field
  onVolumeChange(e: CurveSeriesChange) {
    const block = +e.seriesId.split(PATH_SEP)[1];
    this.setValues(
      e.changed.map(i => [
        ['car_types', this.selected, 'engine_sounds', block, this.volumeFields[i]],
        Math.max(0, Math.min(32767, Math.round(e.points[i].y))),
      ]),
    );
  }

  onBalanceMarker(e: CurveMarkerChange) {
    this.setCar(['engine_sounds', this.soundBlock, e.markerId], Math.max(0, Math.min(1024, Math.round(e.value))));
  }

  // ---------- camera and gauges ----------

  private buildCamera() {
    const cam = this.car.camera;
    if (!cam) return;
    const views = (key: 'views' | 'split_screen_views', count: number, color: string, text: string): CurveSeries[] => {
      const shown: any[] = (cam[key] as any[]).slice(0, Math.max(0, Math.min(5, count)));
      const sight: CurvePoint[] = shown.flatMap(v => {
        const [x, y] = viewTarget(v);
        return [
          { x: v.distance, y: v.height },
          { x, y },
          { x: NaN, y: NaN },
        ];
      });
      return [
        {
          id: key,
          label: text,
          color,
          style: 'points',
          points: shown.map(v => ({ x: v.distance, y: v.height })),
          editable: 'xy',
          x: { step: 0.01 },
          y: { step: 0.01 },
          pointLabels: shown.map(
            (v, i) => `view ${i}: ${VIEW_TYPES[v.type] ?? 'type ' + v.type}, pitch ${fmt(angle16ToDeg(v.pitch), 1)}°`,
          ),
          formatY: v => fmt(v, 2) + ' m',
        },
        {
          id: key + '-sight',
          label: text + ': line of sight',
          color,
          dashed: key !== 'views',
          strokeWidth: 1,
          points: sight,
          inTooltip: false,
          hideInLegend: true,
        },
      ];
    };
    this.cameraSeries = [
      ...views('views', cam.num_views, '#3949ab', 'Views'),
      ...views('split_screen_views', cam.num_split_screen_views, '#00897b', 'Split screen views'),
      {
        id: 'car',
        label: 'Car (wheels, body length)',
        color: '#9e9e9e',
        points: this.carSideOutline(),
        inTooltip: false,
      },
    ];
  }

  // the car's side outline for the camera chart: the body's length and height over the ground at the wheels' radius
  private carSideOutline(): CurvePoint[] {
    const [l, , h] = this.car.rigid_body.dimensions;
    const cog = this.car.center_of_gravity;
    const ground = (this.car.wheels[0]?.position?.[2] || 0) - (this.car.wheels[0]?.radius || 0);
    return [
      { x: cog[0] - l / 2, y: ground },
      { x: cog[0] + l / 2, y: ground },
      { x: cog[0] + l / 2, y: ground + h },
      { x: cog[0] - l / 2, y: ground + h },
      { x: cog[0] - l / 2, y: ground },
    ];
  }

  onCameraChange(e: CurveSeriesChange) {
    if (e.seriesId !== 'views' && e.seriesId !== 'split_screen_views') return;
    const r = (v: number) => this.round(v, 3);
    this.setValues(
      e.changed.map(i => [
        ['car_types', this.selected, 'camera', e.seriesId, i],
        { ...this.car.camera[e.seriesId][i], distance: r(e.points[i].x), height: r(e.points[i].y) },
      ]),
    );
  }

  readonly viewFov = viewFov;

  pitchDeg(v: number): number {
    return this.round(angle16ToDeg(v), 2);
  }

  setPitch(key: string, i: number, raw: string) {
    const deg = parseFloat(raw);
    if (isFinite(deg)) this.setCar(['camera', key, i, 'pitch'], degToAngle16(deg));
  }

  private buildGauges() {
    const g = this.car.gauges;
    if (!g) return;
    const max = this.ride!.engine.max_rpm;
    const line = (id: string, text: string, color: string, min: number, maxAngle: number, dashed = false) => {
      const points: CurvePoint[] = [];
      for (let rpm = 0; rpm <= max; rpm += max / 50) points.push({ x: rpm, y: tachNeedle(rpm, max, min, maxAngle) });
      return { id, label: text, color, dashed, points, formatY: (v: number) => fmt(v, 1) + '°' };
    };
    this.gaugeSeries = [
      line('tach', 'Drag race tachometer', '#d32f2f', g.tach_min_angle, g.tach_max_angle),
      line(
        'split',
        'Two players (never used)',
        '#9e9e9e',
        g.split_screen_tach_min_angle,
        g.split_screen_tach_max_angle,
        true,
      ),
    ];
  }

  // ---------- front end ----------

  private buildFrontEnd() {
    const w: number[] = this.car.traffic_weights || [];
    this.weightSeries = [
      {
        id: 'traffic_weights',
        label: 'Weight',
        color: '#6d4c41',
        style: 'bars',
        points: w.map((y, x) => ({ x, y })),
        editable: 'y',
        y: { min: 0, step: 0.1 },
        formatY: v => fmt(v, 2),
      },
    ];
  }

  onWeightChange(e: CurveSeriesChange) {
    const w = [...this.car.traffic_weights];
    for (const i of e.changed) w[i] = Math.max(0, this.round(e.points[i].y, 2));
    this.setCar(['traffic_weights'], w);
  }

  // ---------- summary ----------

  private buildTiles() {
    const p = this.ride!;
    const e = p.engine;
    const s = this.stats!;
    const mass = p.rigid_body.mass;
    let torque = { value: 0, rpm: e.idle_rpm };
    for (let rpm = e.idle_rpm; rpm < e.max_rpm; rpm += 50) {
      const t = engineTorque(e, rpm, this.isHp);
      if (t > torque.value) torque = { value: t, rpm };
    }
    const stock = this.isStockTuning;
    const r = this.rating;
    const nos = p.nitrous;
    this.tiles = [
      {
        id: 'peak_power',
        label: 'Peak power',
        value: `${fmt(s.peakHp, 0)} hp`,
        edit: stock ? { value: Math.round(s.peakHp), step: 1, min: 1, unit: 'hp' } : undefined,
        sub: `@ ${fmt(s.peakHpRpm, 0)} rpm`,
        hint: "The garage's (RideInfo_ComputeDisplayStats 0x580590): the highest torque x rpm x 0.1404 from idle to max rpm in 50 rpm steps, the turbo curve included. Editable at the stock tuning: a new value scales the torque and turbo curves",
        tone: 'accent',
      },
      {
        id: 'peak_torque',
        label: 'Peak torque',
        value: `${fmt(torque.value * 1000, 0)} N·m`,
        edit: stock ? { value: Math.round(torque.value * 1000), step: 1, min: 1, unit: 'N·m' } : undefined,
        sub: `@ ${fmt(torque.rpm, 0)} rpm`,
        hint: 'The torque curve plus the turbo curve (the ride adds them, 0x575bc0) and the upgrades picked. Editable at the stock tuning: scales the torque and turbo curves',
        tone: 'accent',
      },
      {
        id: 'mass',
        label: 'Mass',
        value: `${fmt(mass * 1000, 0)} kg`,
        edit:
          !this.level(WEIGHT) && !this.levels.unique[WEIGHT] && !this.levels.drift
            ? { value: Math.round(mass * 1000), step: 5, min: 1, unit: 'kg' }
            : undefined,
        sub: `${fmt(mass ? s.peakHp / mass : 0, 0)} hp/t`,
        hint: 'rigid_body.mass (tonnes); the weight reduction scales it. Editable without weight upgrades picked',
      },
      {
        label: '0-60 mph',
        value: s.zeroToSixty ? `${fmt(s.zeroToSixty, 2)} s` : '–',
        sub: "the garage's",
        hint: "The garage's launch (0x580590): full throttle without slip with the garage's gearing, the shifts at the shift points - 100 rpm with the clutch out and in again, the air drag; the 0-60 mph time x 1.2",
      },
      {
        label: '¼ mile',
        value: s.quarterMile ? `${fmt(s.quarterMile, 2)} s` : '–',
        sub: `@ ${fmt(s.quarterMileSpeed * MPS_TO_MPH, 0)} mph`,
        hint: "The garage's launch (0x580590): the time and speed at 400.5 m",
      },
      {
        label: 'Top speed',
        value: `${fmt(r.topSpeed * MPS_TO_KMH, 0)} km/h`,
        sub: `${fmt(r.topSpeed * MPS_TO_MPH, 0)} mph`,
        hint: "RideInfo_GetTopSpeed 0x580240: the first speed, in 3 mph steps, where the drag / mass passes the garage's drive table (the AI and the steering's collision rule read it)",
      },
      {
        label: 'Performance rating',
        value: r.rating === null ? '–' : `${r.rating}`,
        sub: this.isTraffic ? 'traffic: 3' : `area ${fmt(r.sum, 0)}`,
        hint: 'RideInfo_ApplyUpgrades 0x57f2b0: the area between the drive and drag curves up to their crossing; 3 above 0, 2 above 280, 1 above 390, 0 (the strongest) above 500. The menus and the drift tables read it',
        tone: 'muted',
      },
      {
        label: 'Drivetrain',
        value: DRIVE_TYPES[driveType(p.drive_train.rear_torque_split)],
        sub: `${p.drive_train.num_gears}-speed · ${fmt(p.drive_train.rear_torque_split * 100, 0)}% rear`,
        hint: 'rear_torque_split: front wheels driven below 0.999, rear ones from 0.001; the drive type table by < 0.2 / <= 0.8 / above',
      },
      {
        id: 'price',
        label: 'Price',
        value: this.isTraffic ? '–' : `$${fmt(this.car.price, 0)}`,
        edit: this.isTraffic ? undefined : { value: this.car.price, step: 500, min: 0, unit: '$' },
        sub: this.car.default_status ? 'locked until unlocked' : 'available from the start',
        hint: "price: the career car lot's (0x4c44c0, bought 0x5a2540); default_status not 0: in the car lists only once unlocked",
        tone: 'muted',
      },
      {
        label: 'Nitrous',
        value: nos.tank_seconds > 0 ? `${fmt(nos.tank_seconds, 1)} s` : 'none',
        sub: nos.tank_seconds > 0 ? `${nos.shots} shots · × ${fmt(nos.torque_factor, 3)}` : 'without the upgrade',
        hint: 'The tank in seconds, filled once a race, used while the button is held; extra torque = the nitrous curve (0.3 .. 1 over idle..redline) x the torque factor',
        tone: 'muted',
      },
    ];
    if (!mass) this.tiles.push({ label: 'Mass', value: '0', sub: 'the car cannot move', tone: 'warn' });
  }

  onTileChange(e: { id: string; value: number }) {
    if (e.id === 'peak_power' || e.id === 'peak_torque') {
      const old =
        e.id === 'peak_power' ? this.stats!.peakHp : this.tiles.find(t => t.id === 'peak_torque')!.edit!.value;
      if (!old) return;
      const k = e.value / old;
      const scale = (curve: number[]) => curve.map(t => this.round(Math.max(0, t * k), 4));
      this.setValues([
        [['car_types', this.selected, 'engine', 'torque_curve'], scale(this.car.engine.torque_curve)],
        [['car_types', this.selected, 'engine', 'turbo_torque_curve'], scale(this.car.engine.turbo_torque_curve)],
      ]);
    } else if (e.id === 'mass') {
      this.setCar(['rigid_body', 'mass'], this.round(e.value / 1000, 4));
    } else if (e.id === 'price') {
      this.setCar(['price'], Math.max(0, Math.round(e.value)));
    }
  }
}
