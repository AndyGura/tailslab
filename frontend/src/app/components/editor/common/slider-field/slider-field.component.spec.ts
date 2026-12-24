import { ChangeDetectorRef } from '@angular/core';
import { SliderFieldComponent } from './slider-field.component';

describe('SliderFieldComponent', () => {
  let component: SliderFieldComponent;

  beforeEach(() => {
    component = new SliderFieldComponent({ markForCheck: () => {} } as unknown as ChangeDetectorRef);
    component.spec = { min: 0.3, max: 0.7, step: 0.005, scale: 100, unit: '% front' };
  });

  it('shows the value as stored, not rounded to the step', () => {
    component.value = 0.5234;
    expect(component.displayValue).toBe('52.34');
    component.value = 0.57;
    expect(component.displayValue).toBe('57');
  });

  it("shows the slider's value while dragged", () => {
    component.value = 0.5234;
    component.onSlide('52.5');
    expect(component.displayValue).toBe('52.5');
    component.onSlideEnd('52.5');
    expect(component.displayValue).toBe('52.34');
  });
});
