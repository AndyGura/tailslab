import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Point3 } from '@gg-web-engine/core';
import { MinimapComponent } from './minimap.component';

describe('MinimapComponent', () => {
  let fixture: ComponentFixture<MinimapComponent>;
  let component: MinimapComponent;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [MinimapComponent],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(MinimapComponent);
    component = fixture.componentInstance;
    fixture.nativeElement.style.display = 'block';
    fixture.nativeElement.style.width = '100px';
    fixture.nativeElement.style.height = '100px';
    fixture.detectChanges();
  });

  it('draws the other roads besides the spline, fitting all of them', () => {
    component.roadSpline = [
      { x: 0, y: 0, z: 0 },
      { x: 10, y: 0, z: 0 },
    ];
    component.splineClosed = false;
    component.roads = [
      {
        points: [
          { x: 0, y: 0, z: 0 },
          { x: 0, y: 10, z: 0 },
        ],
        closed: false,
      },
    ];
    expect(component.mapRoadPolylines$.value.length).toBe(1);
    expect(component.scalingSquare$.value).toEqual({ x: -1, y: -1, width: 12, height: 12 });
  });

  it('draws the spline as dots when told so after the spline came', () => {
    component.roadSpline = [
      { x: 0, y: 0, z: 0 },
      { x: 10, y: 0, z: 0 },
    ];
    component.roads = [
      {
        points: [
          { x: 0, y: 0, z: 0 },
          { x: 0, y: 10, z: 0 },
        ],
        closed: false,
      },
    ];
    component.pointsOnly = true;
    expect(component.mapPolyline$.value).toBe('');
    expect(component.mapPoints$.value.length).toBe(2);
    expect(component.mapRoadPolylines$.value.length).toBe(1);
  });

  it('closes a closed road', () => {
    component.roads = [
      {
        points: [
          { x: 0, y: 0, z: 0 },
          { x: 10, y: 0, z: 0 },
          { x: 10, y: 10, z: 0 },
        ],
        closed: true,
      },
    ];
    expect(component.mapRoadPolylines$.value[0].split(' ').length).toBe(4);
  });

  it('keeps the shape of the track: one scale for both axes, centred', () => {
    component.roadSpline = [
      { x: 0, y: 0, z: 0 },
      { x: 100, y: 0, z: 0 },
      { x: 100, y: 10, z: 0 },
    ];
    component.splineClosed = false;
    expect(component.mapPolyline$.value).toBe('8,54 92,54 92,46');
  });

  it('picks the spline point nearest to a click on the map', () => {
    component.roadSpline = [
      { x: 0, y: 0, z: 0 },
      { x: 100, y: 0, z: 0 },
      { x: 100, y: 10, z: 0 },
    ];
    const picked: number[] = [];
    component.splinePick.subscribe(i => picked.push(i));
    const svg = fixture.nativeElement.querySelector('svg') as SVGElement;
    const rect = svg.getBoundingClientRect();
    svg.dispatchEvent(new MouseEvent('mousedown', { clientX: rect.left + 90, clientY: rect.top + 47, button: 0 }));
    svg.dispatchEvent(new MouseEvent('mousemove', { clientX: rect.left + 10, clientY: rect.top + 54 }));
    svg.dispatchEvent(new MouseEvent('mouseup'));
    svg.dispatchEvent(new MouseEvent('mousemove', { clientX: rect.left + 50, clientY: rect.top + 54 }));
    expect(picked).toEqual([2, 0]);
  });

  it('drags the camera along the nearest road while the road toggle is on, the toggle kept for the next map', () => {
    component.roadSpline = [
      { x: 0, y: 0, z: 0 },
      { x: 100, y: 0, z: 0 },
    ];
    component.splineClosed = false;
    component.pointer = { x: 0, y: 0, z: 0 };
    fixture.detectChanges();
    const toggle = fixture.nativeElement.querySelector('button.snapToRoads') as HTMLButtonElement;
    expect(toggle).toBeTruthy();
    expect(toggle.classList).not.toContain('selected');
    const moved: Point3[] = [];
    component.pointerChange.subscribe(p => moved.push(p));
    // the map: x 0..100 at 8..92 px, y = 0 at 50 px (0.833 px a metre): (50, 25) px is (50, 30)
    const rect = (fixture.nativeElement.querySelector('svg') as SVGElement).getBoundingClientRect();
    const at = new MouseEvent('mousedown', { clientX: rect.left + 50, clientY: rect.top + 25 });
    component.startDrag(at);
    component.endDrag();
    toggle.click();
    fixture.detectChanges();
    expect(toggle.classList).toContain('selected');
    component.startDrag(at);
    component.endDrag();
    expect(moved[0].x).toBeCloseTo(50, 3);
    expect(moved[0].y).toBeCloseTo(30, 3);
    expect(moved[1].x).toBeCloseTo(50, 3);
    expect(moved[1].y).toBeCloseTo(0, 3);
    const next = TestBed.createComponent(MinimapComponent).componentInstance;
    expect(next.snapToRoads).toBeTrue();
    next.toggleSnapToRoads();
    expect(TestBed.createComponent(MinimapComponent).componentInstance.snapToRoads).toBeFalse();
  });
});
