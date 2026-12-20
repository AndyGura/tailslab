import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { BehaviorSubject, Subject } from 'rxjs';
import { NfsuCarTypesBlockUiComponent } from './nfsu-car-types.block-ui.component';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';
import { nfsu350z, nfsuCoupe } from './nfsu-car-types.spec-data';
import {
  applyUpgrades,
  derivedTable,
  displayStats,
  maxWheelAngle,
  NfsuLevels,
  rideRating,
  shiftPoints,
  shiftSoundSequence,
  shiftSoundVolume,
  stockLevels,
  tableValue,
  tachNeedle,
  viewTarget,
  TIRES,
  TRANSMISSION,
} from './nfsu-car-specs';

const ID = 'GLOBALB.BUN__chunks/63/data';

const all = (level: number, unique = false, drift = false): NfsuLevels => ({
  level: new Array(9).fill(level),
  unique: new Array(9).fill(unique),
  drift,
});

// the figures of a ride as nfs-web's C port of Speed1.exe computes them (src/nfsu/nfsu-physics: RideInfo_ApplyUpgrades,
// RideInfo_GetTopSpeed, CalculateShiftPoints over GLOBALB's car types)
const ride = (car: any, levels: NfsuLevels) => {
  const { physics } = applyUpgrades(car, levels);
  const table = derivedTable(physics);
  return { physics, table, ...rideRating(physics, table, car.kind !== 0) };
};

describe('nfsu-car-specs', () => {
  it('looks tables up as Table::GetValue', () => {
    expect(tableValue([1, 3, 5], 0, 10, 2.5)).toBe(2);
    expect(tableValue([1, 3, 5], 0, 10, 50)).toBe(5);
    expect(tableValue([1, 3, 5], 0, 10, -20)).toBe(1);
    // just below min the index truncates to 0 and the fraction is taken from the floor: the exe's quirk
    expect(tableValue([1, 3, 5], 0, 10, -2.5)).toBe(2);
  });

  it('rates the stock 350Z as the C port does', () => {
    const r = ride(nfsu350z(), stockLevels());
    expect(r.physics.engine.torque_curve[4]).toBeCloseTo(0.304, 6);
    expect(r.table[0]).toBeCloseTo(5.85278511, 4);
    expect(r.table[12]).toBeCloseTo(4.41501951, 4);
    expect(r.rating).toBe(3);
    expect(r.sum).toBeCloseTo(253.069458, 2);
    expect(r.topSpeed).toBeCloseTo(72.4184418, 3);
    const { up, down } = shiftPoints(r.physics.drive_train, r.physics.engine);
    expect(up.slice(1, 8)).toEqual([5760, 6900, 6900, 6900, 6900, 6900, 7000]);
    expect(down[3]).toBeCloseTo((6900 * 2.32) / 3.79, 2);
  });

  it('applies the upgrade levels and unique parts as RideInfo_ApplyUpgrades', () => {
    const l3 = ride(nfsu350z(), all(3));
    expect(l3.physics.rigid_body.mass).toBeCloseTo(1.2325, 5);
    expect(l3.physics.engine.max_rpm).toBe(9000);
    expect(l3.physics.aero.front_downforce).toBeCloseTo(0.21, 6);
    expect(l3.physics.aero.rear_downforce).toBeCloseTo(0.252, 6);
    expect(l3.physics.tires[1].lateral_grip).toBeCloseTo(2.5, 6);
    expect(l3.rating).toBe(0);
    expect(l3.sum).toBeCloseTo(560.205994, 2);
    expect(l3.topSpeed).toBeCloseTo(96.5578766, 3);
    const unique = ride(nfsu350z(), all(3, true));
    expect(unique.physics.rigid_body.mass).toBeCloseTo(1.2107501, 5);
    expect(unique.physics.engine.torque_curve[4]).toBeCloseTo(0.53550005, 6);
    expect(unique.sum).toBeCloseTo(626.416748, 2);
    expect(unique.topSpeed).toBeCloseTo(95.2167969, 3);
  });

  it('re-tunes a drift race by the drive type table', () => {
    const r = ride(nfsu350z(), all(2, false, true));
    expect(r.physics.rigid_body.mass).toBeCloseTo(1.43542755, 5);
    expect(r.physics.tires[0].lateral_grip).toBeCloseTo(1.81607997, 5);
    expect(r.physics.tires[1].longitudinal_grip).toBeCloseTo(1.52753603, 5);
    expect(r.physics.drive_train.rear_torque_split).toBeCloseTo(0.825, 6);
    expect(r.sum).toBeCloseTo(402.762268, 2);
  });

  it('rates traffic cars 3', () => {
    const r = ride(nfsuCoupe(), stockLevels());
    expect(r.rating).toBe(3);
    expect(r.sum).toBe(0);
    expect(r.topSpeed).toBeCloseTo(68.3952026, 3);
    expect(ride(nfsuCoupe(), all(3, true)).physics.rigid_body.mass).toBeCloseTo(1.773, 5);
  });

  it("computes the garage's display stats", () => {
    const stock = displayStats(applyUpgrades(nfsu350z(), stockLevels()).physics);
    expect(stock.peakHpRpm).toBe(7450);
    expect(stock.peakHp).toBeCloseTo(0.2483333 * 7450 * 0.14044943, 0);
    expect(stock.zeroToSixty).toBeGreaterThan(5);
    expect(stock.zeroToSixty).toBeLessThan(8);
    expect(stock.quarterMile).toBeGreaterThan(12);
    const l3 = displayStats(applyUpgrades(nfsu350z(), all(3)).physics);
    expect(l3.peakHp).toBeGreaterThan(stock.peakHp);
    expect(l3.zeroToSixty).toBeLessThan(stock.zeroToSixty);
    expect(l3.quarterMile).toBeLessThan(stock.quarterMile);
  });

  it('turns the drag tachometer needle as 0x4a57d0', () => {
    expect(tachNeedle(0, 8000, -43, 43)).toBe(-43);
    expect(tachNeedle(4000, 8000, -43, 43)).toBe(0);
    expect(tachNeedle(9000, 8000, -43, 43)).toBe(43);
    // max <= min: the long way round, wrapped once into -360..360
    expect(tachNeedle(8000, 8000, 300, 60)).toBe(60);
  });

  it('places camera views and gear change sounds', () => {
    // an outside view looks at the centre line, an inside one a metre ahead
    expect(viewTarget({ type: 0, pitch: 0, distance: -5.8, height: 1.7 })).toEqual([0, 1.7]);
    const [x, z] = viewTarget({ type: 2, pitch: 0x2000, distance: 0.716, height: 0.79 });
    expect(x).toBeCloseTo(1.716, 6);
    expect(z).toBeCloseTo(0.79 - 1, 6);
    expect(shiftSoundVolume(23000, 0)).toBeCloseTo(23000 * Math.sin(0.1 * (Math.PI / 2)), 6);
    expect(shiftSoundVolume(23000, 8000)).toBeCloseTo(23000, 6);
  });

  it('ramps the sound rpm through a gear change as 0x529530', () => {
    const s = nfsu350z().engine_sounds[0];
    const upShift = shiftSoundSequence(s, 8000, 5000, true, 3);
    // a linear drop by 600 over 400 ms, then 5000 + 1500 settling to 5000 over 200 ms
    expect(upShift.find(p => p.t === 400)!.rpm).toBe(7400);
    expect(upShift.filter(p => p.t === 400).map(p => p.rpm)).toEqual([7400, 6500]);
    expect(upShift[upShift.length - 1]).toEqual({ t: 600, rpm: 5000 });
    // below sound rpm 3000 no sequence
    expect(shiftSoundSequence(s, 2500, 1500, true, 3)).toEqual([{ t: 0, rpm: 1500 }]);
    const downShift = shiftSoundSequence(s, 4000, 6000, false, 2);
    // drop 600 over 252 ms; blip to 6600 over 400 x 0.7 ms; fall by 500 over 370 x 0.7 ms; settle 100 x 0.85 ms
    const end = downShift[downShift.length - 1];
    expect(end.rpm).toBe(6000);
    expect(end.t).toBeCloseTo(252 + 280 + 259 + 85, 6);
  });

  it('steers as PlayerSteering', () => {
    expect(maxWheelAngle(0, 1, false)).toBe(45);
    expect(maxWheelAngle(160, 1, false)).toBe(7);
    expect(maxWheelAngle(160, 1, true)).toBeCloseTo(2.9 * 1.45, 6);
    expect(maxWheelAngle(160, 1.2, false)).toBeCloseTo(8.4, 6);
  });
});

describe('NfsuCarTypesBlockUiComponent', () => {
  let fixture: ComponentFixture<NfsuCarTypesBlockUiComponent>;
  let component: NfsuCarTypesBlockUiComponent;
  let appendChanges: jasmine.Spy;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    await TestBed.configureTestingModule({
      imports: [NfsuCarTypesBlockUiComponent],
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
    fixture = TestBed.createComponent(NfsuCarTypesBlockUiComponent);
    component = fixture.componentInstance;
    component.resourceId = ID;
    component.resourceSchema = {
      block_class_mro: 'NfsuCarTypeInfos__ChunkBlock__DeclarativeCompoundBlock__CompoundBlock__DataBlock',
      fields: [
        {
          name: 'car_types',
          schema: {
            block_class_mro: 'ArrayBlock__DataBlock',
            child_schema: {
              block_class_mro: 'NfsuCarTypeInfo__DeclarativeCompoundBlock__CompoundBlock__DataBlock',
              fields: [
                {
                  name: 'engine',
                  description: '',
                  schema: { fields: [{ name: 'torque_curve', description: 'Full throttle torque', schema: {} }] },
                },
                {
                  name: 'engine_upgrades',
                  description: '',
                  schema: {
                    child_schema: { fields: [{ name: 'torque_curve', description: 'Added torque', schema: {} }] },
                  },
                },
              ],
            },
          },
        },
      ],
    };
    component.resourceData = { chunk_id: 0x34600, car_types: [nfsu350z(), nfsuCoupe()] };
    fixture.detectChanges();
  });

  const tile = (label: string) => component.tiles.find(t => t.label === label)!;

  it("summarizes the stock car type with the garage's figures", () => {
    expect(tile('Mass').value).toBe('1,450 kg');
    expect(tile('Drivetrain').value).toBe('RWD');
    expect(tile('Performance rating').value).toBe('3');
    expect(tile('Top speed').value).toBe(`${Math.round(72.4184418 * 3.6)} km/h`);
    expect(tile('Nitrous').value).toBe('none');
    expect(tile('Peak power').edit).toBeDefined();
  });

  it('shows the picked tuning and edits the rows it takes', () => {
    component.setAllLevels(3, false);
    expect(tile('Performance rating').value).toBe('0');
    expect(tile('Peak power').edit).toBeUndefined();
    expect(tile('Nitrous').value).toBe('6 s');
    expect(component.driveTrainPath).toEqual(['transmission_upgrades', 2]);
    expect(component.tirePath(1)).toEqual(['tire_upgrades', 2, 'rear']);
    component.onGearRatio(3, '2.5');
    let change = appendChanges.calls.mostRecent().args[0];
    expect(change.id).toBe(`${ID}/car_types/0/transmission_upgrades/2/gear_ratios/3`);
    expect(change.newValue).toBe(2.5);
    component.setLevel(TRANSMISSION, 0);
    component.onGearRatio(3, '2.4');
    change = appendChanges.calls.mostRecent().args[0];
    expect(change.id).toBe(`${ID}/car_types/0/drive_train/gear_ratios/3`);
  });

  it('writes a grip bar into the tyres the tuning takes, the unique delta kept on top', () => {
    component.setLevel(TIRES, 2);
    component.setUnique(TIRES, true);
    const car = nfsu350z();
    const points = component.gripSeries[0].points.map(p => ({ ...p }));
    points[0] = { ...points[0], y: points[0].y + 0.1 };
    component.onGripChange({ seriesId: 'grip', points, changed: [0] });
    const change = appendChanges.calls.mostRecent().args[0];
    expect(change.id).toBe(`${ID}/car_types/0/tire_upgrades/1/front/lateral_grip`);
    expect(change.newValue).toBeCloseTo(car.tire_upgrades[1].front.lateral_grip + 0.1, 3);
  });

  it('writes a torque drag in kN·m', () => {
    const series = component.engineSeries.find(s => s.id === 'torque_curve')!;
    const points = series.points.map(p => ({ ...p }));
    points[4] = { ...points[4], y: 350 };
    component.onEngineChange({ seriesId: 'torque_curve', points, changed: [4] });
    const change = appendChanges.calls.mostRecent().args[0];
    expect(change.op).toBe('set');
    expect(change.id).toBe(`${ID}/car_types/0/engine/torque_curve`);
    expect(change.newValue[4]).toBe(0.35);
    expect(change.newValue[3]).toBe(0.285);
  });

  it("edits an upgrade row's torque deltas", () => {
    const series = component.deltaSeries['engine'][1];
    expect(series.id).toBe('engine_upgrades/1/torque_curve');
    const points = series.points.map(p => ({ ...p }));
    points[2] = { ...points[2], y: 40 };
    component.onDeltaChange({ seriesId: series.id, points, changed: [2] });
    const change = appendChanges.calls.mostRecent().args[0];
    expect(change.id).toBe(`${ID}/car_types/0/engine_upgrades/1/torque_curve`);
    expect(change.newValue[2]).toBe(0.04);
  });

  it('scales the torque and turbo curves to a typed peak power', () => {
    const old = component.stats!.peakHp;
    component.onTileChange({ id: 'peak_power', value: Math.round(old * 1.1) });
    // one change: the 350Z's turbo curve is all zeros, so it stays as it is
    const change = appendChanges.calls.mostRecent().args[0];
    expect(change.op).toBe('set');
    expect(change.id).toBe(`${ID}/car_types/0/engine/torque_curve`);
    expect(change.newValue[4]).toBeCloseTo((0.304 * Math.round(old * 1.1)) / old, 3);
  });

  it('moves wheels in one change', () => {
    const points = component.wheelSeries[0].points.map(p => ({ ...p }));
    points[0] = { x: 0.8, y: 1.5 };
    points[1] = { x: -0.8, y: 1.5 };
    component.onPlanChange({ seriesId: 'wheels', points, changed: [0, 1] });
    const change = appendChanges.calls.mostRecent().args[0];
    expect(change.op).toBe('bundle');
    expect(change.changes[0].id).toBe(`${ID}/car_types/0/wheels/0/position`);
    expect(change.changes[0].newValue[0]).toBe(1.5);
    expect(change.changes[0].newValue[1]).toBe(0.8);
  });

  it('finds descriptions in the nested schemas', () => {
    expect(component.describe('engine', 'torque_curve')).toBe('Full throttle torque');
    expect(component.describe('engine_upgrades', 'torque_curve')).toBe('Added torque');
  });

  it('edits the engine sounds, camera views and the price', () => {
    const points = component.volumeSeries[2].points.map(p => ({ ...p }));
    points[3] = { ...points[3], y: 30000.4 };
    component.onVolumeChange({ seriesId: 'engine_sounds/2', points, changed: [3] });
    let change = appendChanges.calls.mostRecent().args[0];
    expect(change.id).toBe(`${ID}/car_types/0/engine_sounds/2/shift_volume`);
    expect(change.newValue).toBe(30000);
    component.setLevel(2, 3);
    expect(component.soundBlock).toBe(3);
    component.onBalanceMarker({ markerId: 'layer_balance', value: 300.2 });
    change = appendChanges.calls.mostRecent().args[0];
    expect(change.id).toBe(`${ID}/car_types/0/engine_sounds/3/layer_balance`);
    expect(change.newValue).toBe(300);
    component.setPitch('views', 4, '45');
    change = appendChanges.calls.mostRecent().args[0];
    expect(change.id).toBe(`${ID}/car_types/0/camera/views/4/pitch`);
    expect(change.newValue).toBe(0x2000);
    expect(tile('Price').value).toBe('$35,000');
    component.onTileChange({ id: 'price', value: 40000 });
    expect(appendChanges.calls.mostRecent().args[0].id).toBe(`${ID}/car_types/0/price`);
  });

  it('rates a traffic car 3', () => {
    component.select(1);
    expect(component.isTraffic).toBeTrue();
    expect(tile('Performance rating').value).toBe('3');
  });
});
