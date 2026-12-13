import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { BehaviorSubject, Subject } from 'rxjs';
import { CompactFieldsComponent } from './compact-fields.component';
import { compactFields, compactResourceFields } from './compact-fields';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';
import { BlockSchema } from '../../types';

const number = (cls = 'IntegerBlock', extra: BlockSchema = {}): BlockSchema => ({
  block_class_mro: `${cls}__DataBlock`,
  value_interval: 1,
  ...extra,
});
const point: BlockSchema = {
  block_class_mro: 'Point3D__CompoundBlock',
  fields: ['x', 'y', 'z'].map(name => ({
    name,
    schema: number('FixedPointBlock__IntegerBlock', { value_interval: 1 / 256 }),
  })),
};

// a TNFS prop and its description, as `TriMap` declares them
const prop: BlockSchema = {
  block_class_mro: 'MapProp__CompoundBlock',
  fields: [
    { name: 'road_point_idx', schema: number(), description: 'Index of the road point' },
    { name: 'rotation', schema: number('Nfs1Angle8__AngleBlock__IntegerBlock') },
    { name: 'flags', schema: number(), is_unknown: true },
    { name: 'position', schema: point },
  ],
};
const description: BlockSchema = {
  block_class_mro: 'PropDescr__CompoundBlock',
  fields: [
    {
      name: 'flags',
      schema: {
        block_class_mro: 'BitFlagsBlock__SubByteCompoundBlock',
        sub_byte_schema: [
          { alias: 'is_animated', type: 'boolean', description: 'animated' },
          { alias: '1', type: 'boolean' },
        ],
      },
    },
    {
      name: 'type',
      schema: {
        block_class_mro: 'EnumByteBlock__IntegerBlock',
        enum_names: [
          [1, 'model'],
          [4, 'bitmap'],
        ],
      },
    },
    {
      name: 'data',
      schema: {
        block_class_mro: 'EnumLookupDelegateBlock__DelegateBlock',
        possible_resource_schemas: [
          { block_class_mro: 'ModelPropDescrData__CompoundBlock', fields: [{ name: 'resource_id', schema: number() }] },
          {
            block_class_mro: 'BitmapPropDescrData__CompoundBlock',
            fields: [{ name: 'width', schema: number('FixedPointBlock__IntegerBlock', { value_interval: 0.5 }) }],
          },
        ],
      },
    },
    { name: 'texture_ids', schema: { block_class_mro: 'ArrayBlock__DataBlock', child_schema: number() } },
  ],
};

describe('compact fields', () => {
  it('shows numbers, angles, points, and hides the hidden fields when told so', () => {
    const fields = compactFields(prop, {}, [], true);
    expect(fields.map(f => [f.key, f.kind, f.label])).toEqual([
      ['road_point_idx', 'number', 'Road point idx'],
      ['rotation', 'angle', 'Rotation'],
      ['position', 'point', 'Position'],
    ]);
    expect(fields[0].description).toBe('Index of the road point');
    expect(fields[2].children!.map(c => c.path)).toEqual([
      ['position', 'x'],
      ['position', 'y'],
      ['position', 'z'],
    ]);
    expect(compactFields(prop, {}, [], false).length).toBe(4);
  });

  it("shows flags as checkboxes, enums as selects, a delegate's chosen block as a group, the rest as it is", () => {
    const fields = compactFields(description, { data: { choice_index: 1, data: { width: 2 } } }, [], true);
    expect(fields.map(f => f.kind)).toEqual(['flags', 'enum', 'group', 'other']);
    expect(fields[0].children!.map(c => [c.path.join('/'), c.kind])).toEqual([
      ['flags/is_animated', 'checkbox'],
      ['flags/1', 'checkbox'],
    ]);
    expect(fields[1].options).toEqual(['model', 'bitmap']);
    expect(fields[2].label).toBe('Data (BitmapPropDescrData)');
    expect(fields[2].children!.map(c => c.path)).toEqual([['data', 'data', 'width']]);
  });

  it("shows the field picking a delegate's block read-only: changed alone it would leave the data in another layout", () => {
    const lookup: BlockSchema = {
      ...description,
      fields: description.fields.map((f: any) =>
        f.name === 'data' ? { ...f, schema: { ...f.schema, enum_field: 'type' } } : f,
      ),
    };
    const fields = compactFields(lookup, { data: { choice_index: 0, data: { resource_id: 1 } } }, [], true);
    expect(fields.find(f => f.key === 'type')!.readonly).toBeTrue();
    expect(fields.find(f => f.key === 'type')!.description).toContain('picks the layout of data');
    expect(fields.find(f => f.key === 'flags')!.readonly).toBeFalse();
  });

  it('gives a number of a sub-byte block the range of its bits', () => {
    const packed: BlockSchema = {
      block_class_mro: 'Packed__CompoundBlock',
      fields: [
        {
          name: 'packed',
          schema: {
            block_class_mro: 'SubByteCompoundBlock__IntegerBlock',
            sub_byte_schema: [
              { size: 4, alias: 'low', type: 'number' },
              { size: 4, alias: 'high', type: 'number' },
            ],
          },
        },
      ],
    };
    const [field] = compactFields(packed, { packed: { low: 1, high: 2 } }, [], true);
    expect(field.children!.map(c => [c.kind, c.schema])).toEqual([
      ['number', { value_interval: 1, min_value: 0, max_value: 15 }],
      ['number', { value_interval: 1, min_value: 0, max_value: 15 }],
    ]);
  });

  it('shows a point resource as one row', () => {
    const fields = compactResourceFields(point, { x: 1, y: 2, z: 3 }, true);
    expect(fields.length).toBe(1);
    expect(fields[0].kind).toBe('point');
    expect(fields[0].children!.map(c => c.path)).toEqual([['x'], ['y'], ['z']]);
  });
});

describe('CompactFieldsComponent', () => {
  let fixture: ComponentFixture<CompactFieldsComponent>;
  let changes: any;

  beforeEach(async () => {
    changes = {
      change$: new Subject<string>(),
      appendChanges: jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve()),
    };
    await TestBed.configureTestingModule({
      imports: [CompactFieldsComponent],
      providers: [
        { provide: MainService, useValue: { hideHiddenFields$: new BehaviorSubject(true) } },
        { provide: ChangesService, useValue: changes },
      ],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(CompactFieldsComponent);
    fixture.componentRef.setInput('resource', {
      id: 'TRACK.TRI__props/3',
      name: '',
      schema: prop,
      data: { road_point_idx: 5, rotation: Math.PI / 2, flags: 0, position: { x: 1, y: 2, z: 3 } },
    });
    fixture.detectChanges();
  });

  const inputs = (): HTMLInputElement[] => Array.from(fixture.nativeElement.querySelectorAll('input'));

  it('shows the values, angles in degrees', () => {
    expect(inputs().map(i => i.value)).toEqual(['5', '90', '1', '2', '3']);
  });

  it('sets a value typed as one change of its path, an angle in radians', () => {
    const [index, rotation, , y] = inputs();
    index.value = '7';
    index.dispatchEvent(new Event('change'));
    expect(changes.appendChanges.calls.mostRecent().args[0]).toEqual(
      jasmine.objectContaining({ op: 'set', id: 'TRACK.TRI__props/3/road_point_idx', oldValue: 5, newValue: 7 }),
    );
    rotation.value = '-90';
    rotation.dispatchEvent(new Event('change'));
    expect(changes.appendChanges.calls.mostRecent().args[0].newValue).toBeCloseTo((3 * Math.PI) / 2);
    y.value = '2.5';
    y.dispatchEvent(new Event('change'));
    expect(changes.appendChanges.calls.mostRecent().args[0]).toEqual(
      jasmine.objectContaining({ id: 'TRACK.TRI__props/3/position/y', newValue: 2.5 }),
    );
  });

  it('sets values the field can store: in its range, on its steps, a signed angle around 0', () => {
    fixture.componentRef.setInput('resource', {
      id: 'CAMERA__cameras/0',
      name: '',
      schema: {
        block_class_mro: 'Camera__CompoundBlock',
        fields: [
          { name: 'count', schema: number('IntegerBlock', { min_value: 0, max_value: 255 }) },
          {
            name: 'pitch',
            schema: number('AngleBlock__IntegerBlock', {
              min_value: -32768,
              max_value: 32767,
              angle_full_turn: 65536,
            }),
          },
        ],
      },
      data: { count: 5, pitch: 0 },
    });
    fixture.detectChanges();
    const [count, pitch] = inputs();
    count.value = '300';
    count.dispatchEvent(new Event('change'));
    expect(changes.appendChanges.calls.mostRecent().args[0].newValue).toBe(255);
    expect(count.value).toBe('255');
    count.value = '7.6';
    count.dispatchEvent(new Event('change'));
    expect(changes.appendChanges.calls.mostRecent().args[0].newValue).toBe(8);
    pitch.value = '270';
    pitch.dispatchEvent(new Event('change'));
    expect(changes.appendChanges.calls.mostRecent().args[0].newValue).toBe(-16384);
  });
});
