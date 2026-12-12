import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, fakeAsync, flushMicrotasks, TestBed, tick } from '@angular/core/testing';
import { BehaviorSubject, Subject } from 'rxjs';
import { AssetLinksComponent } from './asset-links.component';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';
import { SpatialEditController } from '../spatial-edit/spatial-edit.controller';
import { AssetRef, SpatialEditKind, SpatialHandle } from '../spatial-edit/spatial-edit.types';

const handle = (id: string): SpatialHandle =>
  ({ id, chunk: 0, position: [0, 0, 0], rotation: null, label: '' }) as SpatialHandle;

const FOUND: AssetRef = {
  name: 'A001',
  resource_id: 'AL1.QFS__data/children/1/item/data',
  missing: null,
  watch_id: 'w',
};
const MODEL: AssetRef = {
  name: '_TRESTLE (Model 0)',
  resource_id: 'AL1_001.FAM__children/3/item/data/children/0/item/data/children/0/item/data',
  missing: null,
  watch_id: 'AL1_001.FAM__children/3/item/data/children/0/item/data/children/0/item/data',
};
const MISSING: AssetRef = {
  name: 'B001',
  resource_id: null,
  missing: "The track's QFS is not found",
  watch_id: null,
};

describe('AssetLinksComponent', () => {
  let fixture: ComponentFixture<AssetLinksComponent>;
  let component: AssetLinksComponent;
  let api: { spatialTextures: jasmine.Spy; spatialModels: jasmine.Spy; linkedFiles: jasmine.Spy };
  let change$: Subject<string>;
  let main: { api: typeof api; revealResource: jasmine.Spy };
  let controller: { selection$: BehaviorSubject<SpatialHandle[]>; polygonSelection$: BehaviorSubject<SpatialHandle[]> };

  beforeEach(async () => {
    api = {
      spatialTextures: jasmine.createSpy('spatialTextures').and.returnValue(Promise.resolve([FOUND, MISSING])),
      spatialModels: jasmine.createSpy('spatialModels').and.returnValue(Promise.resolve([MODEL])),
      linkedFiles: jasmine
        .createSpy('linkedFiles')
        .and.returnValue(Promise.resolve([{ path: '/g/TR02.COL' }, { path: null }])),
    };
    change$ = new Subject<string>();
    main = { api, revealResource: jasmine.createSpy('revealResource').and.returnValue(Promise.resolve()) };
    controller = {
      selection$: new BehaviorSubject<SpatialHandle[]>([]),
      polygonSelection$: new BehaviorSubject<SpatialHandle[]>([]),
    };
    await TestBed.configureTestingModule({
      imports: [AssetLinksComponent],
      providers: [
        { provide: MainService, useValue: main },
        { provide: ChangesService, useValue: { change$ } },
      ],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(AssetLinksComponent);
    component = fixture.componentInstance;
  });

  const show = (kind: Partial<SpatialEditKind>) => {
    fixture.componentRef.setInput('resourceId', 'TR02.TRK');
    fixture.componentRef.setInput('kind', {
      kind: 'prop',
      title: 'Props',
      translate_axes: 'xyz',
      rotate_axes: 'z',
      ...kind,
    });
    fixture.componentRef.setInput('controller', controller as unknown as SpatialEditController);
    fixture.detectChanges();
  };

  // the textures of the selection, as the section loads them (debounced) after a change of the selection
  const load = (): Promise<AssetRef[]> => (component as any).load();

  it('lists the textures of the selected handles, nothing without a selection', async () => {
    show({});
    expect(await load()).toEqual([]);
    expect(api.spatialTextures).not.toHaveBeenCalled();
    controller.selection$.next([handle('0/1/2'), handle('0/1/3')]);
    expect(await load()).toEqual([FOUND, MISSING]);
    expect(api.spatialTextures).toHaveBeenCalledWith('TR02.TRK', 'prop', ['0/1/2', '0/1/3']);
  });

  it('asks for the selected polygons of a kind of polygons, not their vertices', async () => {
    show({ kind: 'polygon', polygons_of: 'vertex' });
    controller.selection$.next([handle('7'), handle('8')]);
    controller.polygonSelection$.next([handle('3')]);
    await load();
    expect(api.spatialTextures).toHaveBeenCalledWith('TR02.TRK', 'polygon', ['3']);
  });

  it('shows the textures loaded after the selection changed', fakeAsync(() => {
    show({});
    controller.selection$.next([handle('1')]);
    tick(500);
    flushMicrotasks();
    expect(component.assets).toEqual([FOUND, MISSING]);
  }));

  it('lists the models of the selected props as "Models" with "Edit model"', async () => {
    fixture.componentRef.setInput('asset', 'model');
    show({});
    controller.selection$.next([handle('5')]);
    expect(await load()).toEqual([MODEL]);
    expect(api.spatialModels).toHaveBeenCalledWith('TR02.TRK', 'prop', ['5']);
    expect(api.spatialTextures).not.toHaveBeenCalled();
    component.assets = [MODEL];
    (component as any).cdr.detectChanges();
    expect(fixture.nativeElement.querySelector('.title').textContent).toBe('Models');
    expect(fixture.nativeElement.querySelector('button').textContent).toContain('Edit model');
  });

  it('opens a texture in the tab of its file, tells the host, and disables a texture not found', async () => {
    show({});
    component.assets = [FOUND, MISSING];
    // OnPush: drawn again by its own change detector
    (component as any).cdr.detectChanges();
    const buttons: HTMLButtonElement[] = Array.from(fixture.nativeElement.querySelectorAll('button'));
    expect(buttons.map(b => b.disabled)).toEqual([false, true]);
    const revealed: AssetRef[] = [];
    component.revealed.subscribe(t => revealed.push(t));
    await component.edit(FOUND);
    expect(main.revealResource).toHaveBeenCalledWith(FOUND.resource_id);
    expect(revealed).toEqual([FOUND]);
  });

  describe('after a change of a file', () => {
    beforeEach(fakeAsync(() => {
      show({});
      controller.selection$.next([handle('1')]);
      tick(500);
      flushMicrotasks();
      api.spatialTextures.calls.reset();
    }));

    it('asks again for a change of the files the selection reads: its own, a linked one, a texture shown', fakeAsync(() => {
      for (const id of ['TR02.TRK__props/1', '/g/TR02.COL__props/1', 'AL1.QFS__data/children/1']) {
        change$.next(id);
        tick(500);
        flushMicrotasks();
      }
      expect(api.spatialTextures).toHaveBeenCalledTimes(3);
    }));

    it('asks nothing again for a change of another file', fakeAsync(() => {
      change$.next('/g/OTHER.FSH__children/0');
      tick(500);
      flushMicrotasks();
      expect(api.spatialTextures).not.toHaveBeenCalled();
    }));

    it('asks nothing after it is destroyed, of a change made just before', fakeAsync(() => {
      change$.next('TR02.TRK__props/1');
      fixture.destroy();
      tick(500);
      flushMicrotasks();
      expect(api.spatialTextures).not.toHaveBeenCalled();
    }));
  });
});
