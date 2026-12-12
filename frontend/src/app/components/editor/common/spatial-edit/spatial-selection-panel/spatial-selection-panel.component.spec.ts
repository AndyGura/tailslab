import { ComponentFixture, TestBed } from '@angular/core/testing';
import { BehaviorSubject } from 'rxjs';
import { Euler, MathUtils, Quaternion, Vector3 } from 'three';
import { SpatialSelectionPanelComponent } from './spatial-selection-panel.component';
import { SpatialEditController } from '../spatial-edit.controller';
import { SpatialEditKind, SpatialHandle } from '../spatial-edit.types';

describe('SpatialSelectionPanelComponent', () => {
  // a handle turned by an angle the inputs show rounded to 0.01°, at a place they show rounded to 4 decimals
  const rotation = new Quaternion().setFromEuler(new Euler(0.1234567, -0.2345678, 0.3456789, 'XYZ'));
  const handle = { id: 'h', label: 'Prop', position: [1.23456789, 2.00004999, 3.5], rotation: rotation.toArray() };
  let fixture: ComponentFixture<SpatialSelectionPanelComponent>;
  let moveSelection: jasmine.Spy;

  beforeEach(async () => {
    moveSelection = jasmine.createSpy('moveSelection').and.resolveTo();
    const controller = {
      selection$: new BehaviorSubject<SpatialHandle[]>([handle as unknown as SpatialHandle]),
      polygonSelection$: new BehaviorSubject<SpatialHandle[]>([]),
      snap$: new BehaviorSubject(null),
      committing$: new BehaviorSubject(false),
      get pivotPosition() {
        return new Vector3().fromArray(handle.position);
      },
      moveSelection,
    };
    fixture = TestBed.createComponent(SpatialSelectionPanelComponent);
    fixture.componentRef.setInput('activeKind', { translate_axes: 'xyz', rotate_axes: 'xyz' } as SpatialEditKind);
    fixture.componentRef.setInput('controller', controller as unknown as SpatialEditController);
    fixture.detectChanges();
    await fixture.whenStable();
  });

  // Types `value` into the n-th number input, as the user does
  async function type(n: number, value: string) {
    const input = fixture.nativeElement.querySelectorAll('input[type=number]')[n] as HTMLInputElement;
    input.value = value;
    input.dispatchEvent(new Event('input'));
    input.dispatchEvent(new Event('change'));
    await fixture.whenStable();
  }

  it('should move the selection along the axis typed only, its rotation kept', async () => {
    await type(0, '5');
    expect(moveSelection).toHaveBeenCalledTimes(1);
    const [position, turned] = moveSelection.calls.mostRecent().args as [Vector3, Quaternion | null];
    expect(position.toArray()).toEqual([5, handle.position[1], handle.position[2]]);
    expect(turned).toBeNull();
  });

  it('should turn the selection about the axis typed only, at its place', async () => {
    await type(5, '30');
    const [position, turned] = moveSelection.calls.mostRecent().args as [Vector3, Quaternion | null];
    expect(position.toArray()).toEqual(handle.position);
    const euler = new Euler().setFromQuaternion(turned!, 'XYZ');
    expect(euler.x).toBeCloseTo(0.1234567, 9);
    expect(euler.y).toBeCloseTo(-0.2345678, 9);
    expect(euler.z).toBeCloseTo(MathUtils.degToRad(30), 9);
  });
});
