import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { GeoPolygonPropertiesComponent } from './geo-polygon-properties.component';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';

const ID = 'LOG.GEO';

const polygon = (texture: string, mapping: any) => ({
  mapping: {
    num_frames: 0,
    double_sided: false,
    color_keyed: false,
    flip_normal: false,
    uv_flip: true,
    is_triangle: false,
    ...mapping,
  },
  unk0: 0,
  vertex_indices: [0, 1, 2, 3],
  texture_name: texture,
});

// polygon handles of `MeshSpatialEditable` (GeoGeometry): ids numbered on from part to part, the data in the part
const handle = (id: number, path: string): SpatialHandle =>
  ({ id: `${id}`, chunk: 0, position: [0, 0, 0], rotation: null, label: '', data_path: path }) as SpatialHandle;

describe('GeoPolygonPropertiesComponent', () => {
  let fixture: ComponentFixture<GeoPolygonPropertiesComponent>;
  let component: GeoPolygonPropertiesComponent;
  let appendChanges: jasmine.Spy;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    await TestBed.configureTestingModule({
      imports: [GeoPolygonPropertiesComponent],
      providers: [{ provide: ChangesService, useValue: { change$: new Subject<string>(), appendChanges } }],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(GeoPolygonPropertiesComponent);
    component = fixture.componentInstance;
    const parts = Array.from({ length: 32 }, () => ({ polygons: [] as any[] }));
    parts[21].polygons = [polygon('v000', { double_sided: true }), polygon('v001', {})];
    parts[22].polygons = [polygon('v000', { num_frames: 4, is_triangle: true })];
    fixture.componentRef.setInput('resourceId', ID);
    fixture.componentRef.setInput('data', { parts });
    fixture.componentRef.setInput('textureNames', ['v000', 'v001']);
  });

  const select = (...handles: SpatialHandle[]) => {
    fixture.componentRef.setInput('polygons', handles);
    fixture.detectChanges();
  };

  const lastChange = (): ChangeEntry => appendChanges.calls.mostRecent().args[0];

  it('shows what the selected polygons share, of several parts', () => {
    select(handle(0, 'parts/21/polygons/0'), handle(2, 'parts/22/polygons/0'));
    expect(component.title).toBe('2 polygons');
    expect(component.info).toEqual(['Parts 21 (medium poly), 22 (medium poly)', 'Quad, Triangle']);
    expect(component.textureName).toBe('v000');
    expect(component.frames).toBeNull();
    expect(component.flags.map(f => [f.key, f.state])).toEqual([
      ['double_sided', null],
      ['flip_normal', false],
      ['color_keyed', false],
    ]);
  });

  it('names the frame textures of one polygon', () => {
    select(handle(2, 'parts/22/polygons/0'));
    expect(component.info).toEqual(['Part 22, medium poly', 'Frames v000, v100, v200, v300']);
  });

  it('changes every selected polygon at once, leaving the ones which have the value', () => {
    select(handle(0, 'parts/21/polygons/0'), handle(1, 'parts/21/polygons/1'), handle(2, 'parts/22/polygons/0'));
    component.setFlag('double_sided', true);
    const bundle = lastChange() as any;
    expect(bundle.op).toBe('bundle');
    expect(bundle.changes.map((c: any) => [c.id, c.oldValue, c.newValue])).toEqual([
      [`${ID}__parts/21/polygons/1/mapping/double_sided`, false, true],
      [`${ID}__parts/22/polygons/0/mapping/double_sided`, false, true],
    ]);
  });

  it('keeps 0 for one frame', () => {
    select(handle(0, 'parts/21/polygons/0'), handle(2, 'parts/22/polygons/0'));
    component.setFrames(1);
    expect([lastChange()].map((c: any) => [c.id, c.oldValue, c.newValue])).toEqual([
      [`${ID}__parts/22/polygons/0/mapping/num_frames`, 4, 0],
    ]);
    component.setTexture('v001');
    expect((lastChange() as any).changes.map((c: any) => c.newValue)).toEqual(['v001', 'v001']);
  });
});
