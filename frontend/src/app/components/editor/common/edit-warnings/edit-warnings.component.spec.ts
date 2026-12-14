import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, fakeAsync, flushMicrotasks, TestBed, tick } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { EditWarning, EditWarningsComponent } from './edit-warnings.component';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';

const WALLS: EditWarning = {
  title: 'Wall edges off the terrain',
  detail: '2 ends of the wall edges of skidpad.edg lie on no vertex of the collision',
  file: '/games/skidpad.edg',
};

describe('EditWarningsComponent', () => {
  let fixture: ComponentFixture<EditWarningsComponent>;
  let component: EditWarningsComponent;
  let editWarnings: jasmine.Spy;
  let change$: Subject<string>;

  beforeEach(async () => {
    editWarnings = jasmine.createSpy('editWarnings').and.returnValue(Promise.resolve([]));
    change$ = new Subject<string>();
    await TestBed.configureTestingModule({
      imports: [EditWarningsComponent],
      providers: [
        { provide: MainService, useValue: { api: { editWarnings } } },
        { provide: ChangesService, useValue: { change$ } },
      ],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(EditWarningsComponent);
    component = fixture.componentInstance;
    component.resourceId = 'skidpad.crp';
  });

  it('shows nothing for a resource no checker knows', fakeAsync(() => {
    editWarnings.and.returnValue(Promise.resolve(null));
    fixture.detectChanges();
    flushMicrotasks();
    fixture.detectChanges();
    expect(component.warnings).toBeNull();
    expect(fixture.nativeElement.querySelector('details')).toBeNull();
  }));

  it('lists the warnings, checked again a moment after a change', fakeAsync(() => {
    fixture.detectChanges();
    flushMicrotasks();
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Nothing the game reads is out of date');
    editWarnings.and.returnValue(Promise.resolve([WALLS]));
    change$.next('skidpad.crp__articles/3');
    tick(500);
    expect(editWarnings).toHaveBeenCalledTimes(1);
    tick(500);
    flushMicrotasks();
    fixture.detectChanges();
    expect(editWarnings).toHaveBeenCalledTimes(2);
    expect(editWarnings).toHaveBeenCalledWith('skidpad.crp');
    expect(fixture.nativeElement.textContent).toContain('Wall edges off the terrain');
  }));
});
