import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { FcePolygonPropertiesComponent } from './fce-polygon-properties.component';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';

const ID = 'CONE.FCE';

const triangle = (texPage: number, flags: any) => ({
  tex_page: texPage,
  vertex_indices: [0, 1, 2],
  unk0: [0, 0, 0],
  flags: { matte: true, high_chrome: false, no_cull: false, semi_transparent: false, ...flags },
  u: [0.5, 0.75, 0.5],
  v: [1, 0.5, 0],
});

// triangle handles of `MeshSpatialEditable` (Fce3Geometry): one table of triangles, parts by their header ranges
const handle = (id: number): SpatialHandle =>
  ({ id: `${id}`, chunk: 0, position: [0, 0, 0], rotation: null, label: '', data_path: `triangles/${id}` }) as any;

describe('FcePolygonPropertiesComponent', () => {
  let fixture: ComponentFixture<FcePolygonPropertiesComponent>;
  let component: FcePolygonPropertiesComponent;
  let appendChanges: jasmine.Spy;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    await TestBed.configureTestingModule({
      imports: [FcePolygonPropertiesComponent],
      providers: [{ provide: ChangesService, useValue: { change$: new Subject<string>(), appendChanges } }],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(FcePolygonPropertiesComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('resourceId', ID);
    fixture.componentRef.setInput('data', {
      num_arts: 2,
      num_parts: 2,
      part_names: ['ConeH', 'ConeM'],
      part_first_triangle: [0, 2],
      part_num_triangles: [2, 1],
      triangles: [triangle(0, { no_cull: true }), triangle(1, {}), triangle(0, {})],
    });
    fixture.componentRef.setInput('texturePages', ['CONE']);
  });

  const select = (...ids: number[]) => {
    fixture.componentRef.setInput('polygons', ids.map(handle));
    fixture.detectChanges();
  };

  const lastChange = (): ChangeEntry => appendChanges.calls.mostRecent().args[0];

  it('shows what the selected triangles share, of several parts', () => {
    select(0, 2);
    expect(component.title).toBe('2 polygons');
    expect(component.info).toEqual(['Parts 0 (ConeH), 1 (ConeM)']);
    expect(component.texturePage).toBe(0);
    expect(component.texturePageOptions.map(o => o.label)).toEqual(['0: CONE', '1: no texture']);
    expect(component.flags.map(f => [f.key, f.state])).toEqual([
      ['no_cull', null],
      ['semi_transparent', false],
      ['matte', true],
      ['high_chrome', false],
    ]);
    select(0, 1);
    expect(component.texturePage).toBeNull();
  });

  it('switches the window flags of an FCE4 triangle', () => {
    fixture.componentRef.setInput('resourceSchema', { block_class_mro: 'Fce4Geometry__FceMeshSpatialEditable' });
    fixture.componentRef.setInput('data', {
      ...fixture.componentInstance.data,
      triangles: [0, 1].map(() => triangle(0, { window: true, front_window: true, broken_window: false })),
    });
    select(0, 1);
    expect(component.flags.map(f => [f.key, f.state])).toEqual([
      ['no_cull', false],
      ['semi_transparent', false],
      ['matte', true],
      ['high_chrome', false],
      ['window', true],
      ['front_window', true],
      ['left_window', false],
      ['back_window', false],
      ['right_window', false],
      ['broken_window', false],
    ]);
    component.setFlag('broken_window', true);
    expect((lastChange() as any).changes.map((c: any) => [c.id, c.newValue])).toEqual([
      [`${ID}__triangles/0/flags/broken_window`, true],
      [`${ID}__triangles/1/flags/broken_window`, true],
    ]);
  });

  it('changes every selected triangle at once, leaving the ones which have the value', () => {
    select(0, 1, 2);
    component.setFlag('no_cull', true);
    expect((lastChange() as any).changes.map((c: any) => [c.id, c.oldValue, c.newValue])).toEqual([
      [`${ID}__triangles/1/flags/no_cull`, false, true],
      [`${ID}__triangles/2/flags/no_cull`, false, true],
    ]);
    component.setTexturePage(1);
    expect((lastChange() as any).changes.map((c: any) => c.id)).toEqual([
      `${ID}__triangles/0/tex_page`,
      `${ID}__triangles/2/tex_page`,
    ]);
  });

  it('edits the texture coordinates of one triangle in texels, V from the bottom', () => {
    select(2);
    // the texture's size is loaded on demand
    (component as any).textureImage = (url: string) => ({ url, width: 64, height: 128 });
    fixture.componentRef.setInput('texturesPath', '/assets');
    fixture.detectChanges();
    expect(component.texture?.url).toBe('/assets/CONE.png');
    expect(component.uvs.map(uv => [uv.u, uv.v])).toEqual([
      [32, 0],
      [48, 64],
      [32, 128],
    ]);
    // only the coordinate which changed
    component.setUv(1, 16, 64);
    expect([lastChange()].map((c: any) => [c.id, c.oldValue, c.newValue])).toEqual([
      [`${ID}__triangles/2/u/1`, 0.75, 0.25],
    ]);
    component.setUv(0, 32, 32);
    expect([lastChange()].map((c: any) => [c.id, c.oldValue, c.newValue])).toEqual([
      [`${ID}__triangles/2/v/0`, 1, 0.75],
    ]);
  });

  it('takes V from the top of an .art page', () => {
    select(2);
    (component as any).textureImage = (url: string) => ({ url, width: 64, height: 128 });
    fixture.componentRef.setInput('texturesPath', '/assets');
    fixture.componentRef.setInput('vFromBottom', false);
    fixture.detectChanges();
    expect(component.uvs.map(uv => uv.v)).toEqual([128, 64, 0]);
    component.setUv(0, 32, 32);
    expect([lastChange()].map((c: any) => [c.id, c.oldValue, c.newValue])).toEqual([
      [`${ID}__triangles/2/v/0`, 1, 0.25],
    ]);
  });
});
