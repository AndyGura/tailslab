import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { CrpPolygonPropertiesComponent } from './crp-polygon-properties.component';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';

const ID = 'dealer2a.crp__data';

const material = (idx: number, desc: string) => ({
  choice_index: 1,
  data: { idx, identifier: 'tm', data: { desc: `${desc}\0`, tex_page_index: idx } },
});

// an article: its name, two triangle parts of 2 and 1 triangles, a UV part
const ARTICLE = {
  parts: [
    { choice_index: 0, data: { identifier: 'emaN', data: 'Wall' } },
    { choice_index: 5, data: { part_info: { lod: 1 }, num_data: 6, data: { primitive_type: 3, material_index: 0 } } },
    { choice_index: 5, data: { part_info: { lod: 1 }, num_data: 3, data: { primitive_type: 3, material_index: 1 } } },
    {
      choice_index: 7,
      data: {
        data: [
          { u: 0.5, v: 0.25 },
          { u: 1, v: 0 },
          { u: 0, v: 1 },
        ],
      },
    },
  ],
};

// triangle handles of `CrpMeshSpatialEditable`: the data path of their part, their corners' UV items
const handle = (id: number, part: number): SpatialHandle =>
  ({
    id: `${id}`,
    chunk: 0,
    position: [0, 0, 0],
    rotation: null,
    label: '',
    data_path: `articles/0/parts/${part}/data`,
    uvs: [0, 1, 2].map(k => ({ path: `articles/0/parts/3/data/data/${k}`, shared: k === 0 })),
  }) as any;

describe('CrpPolygonPropertiesComponent', () => {
  let fixture: ComponentFixture<CrpPolygonPropertiesComponent>;
  let component: CrpPolygonPropertiesComponent;
  let appendChanges: jasmine.Spy;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    await TestBed.configureTestingModule({
      imports: [CrpPolygonPropertiesComponent],
      providers: [{ provide: ChangesService, useValue: { change$: new Subject<string>(), appendChanges } }],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(CrpPolygonPropertiesComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('resourceId', ID);
    fixture.componentRef.setInput('data', {
      articles: [ARTICLE],
      common_parts: [material(1, 'CarInt'), material(0, 'CarExt')],
    });
    fixture.componentRef.setInput('materialTextures', { 0: 'page_0', 1: 'page_1_alpha' });
  });

  const select = (...handles: SpatialHandle[]) => {
    fixture.componentRef.setInput('polygons', handles);
    fixture.detectChanges();
  };

  const lastChange = (): ChangeEntry => appendChanges.calls.mostRecent().args[0];

  it('sets the material of the triangle parts, once per part', () => {
    select(handle(0, 1), handle(1, 1), handle(2, 2));
    expect(component.info).toEqual(['Article Wall #0', 'LOD 1']);
    expect(component.materialIndex).toBeNull();
    expect(component.materialOptions.map(o => o.label)).toEqual(['0: page_0 (CarExt)', '1: page_1_alpha (CarInt)']);
    expect([component.parts.length, component.partTriangles]).toEqual([2, 3]);
    component.setMaterial(1);
    expect([lastChange()].map((c: any) => [c.id, c.oldValue, c.newValue])).toEqual([
      [`${ID}/articles/0/parts/1/data/data/material_index`, 0, 1],
    ]);
  });

  it('edits the texture coordinates of one triangle in texels, V from the top', () => {
    select(handle(0, 1));
    (component as any).textureImage = (url: string) => ({ url, width: 64, height: 128 });
    fixture.componentRef.setInput('texturesPath', '/textures');
    fixture.detectChanges();
    expect(component.texture?.url).toBe('/textures/page_0.png');
    expect(component.uvs.map(uv => [uv.u, uv.v, uv.shared])).toEqual([
      [32, 32, true],
      [64, 0, false],
      [0, 128, false],
    ]);
    component.setUv(0, 32, 64);
    expect([lastChange()].map((c: any) => [c.id, c.oldValue, c.newValue])).toEqual([
      [`${ID}/articles/0/parts/3/data/data/0/v`, 0.25, 0.5],
    ]);
  });
});
