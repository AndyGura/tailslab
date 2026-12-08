import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { NfsuPolygonPropertiesComponent } from './nfsu-polygon-properties.component';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';

const ID = 'STREAML1RA.BUN__chunks/3/data/chunks/5/data';
const VERTICES = 'sub_chunks/2/data/sub_chunks/1/data/vertices/data';

// triangle handles of `NfsuSolidSpatialEditable`: their material's properties, their corners' vertex records
const handle = (id: number, material: number, texture: number | null): SpatialHandle =>
  ({
    id: `${id}`,
    chunk: 0,
    position: [0, 0, 0],
    rotation: null,
    label: '',
    data_path: null,
    properties: { material, texture_hash: texture, light_material_hash: null, flags: 0, effect: 'world' },
    uvs: [
      { path: `${VERTICES}/4`, u: 0.5, v: 0.25, shared: true },
      { path: `${VERTICES}/5`, u: 1, v: 0, shared: false },
      { path: `${VERTICES}/6`, u: 0, v: 1, shared: false },
    ],
  }) as any;

describe('NfsuPolygonPropertiesComponent', () => {
  let fixture: ComponentFixture<NfsuPolygonPropertiesComponent>;
  let component: NfsuPolygonPropertiesComponent;
  let appendChanges: jasmine.Spy;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    await TestBed.configureTestingModule({
      imports: [NfsuPolygonPropertiesComponent],
      providers: [{ provide: ChangesService, useValue: { change$: new Subject<string>(), appendChanges } }],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(NfsuPolygonPropertiesComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('resourceId', ID);
    fixture.componentRef.setInput('exportedTextures', ['ARC_BUILD_135']);
    fixture.componentRef.setInput('textureNames', { '614205884': 'ARC_BUILD_135' });
  });

  const select = (data: any, ...handles: SpatialHandle[]) => {
    fixture.componentRef.setInput('data', data);
    fixture.componentRef.setInput('polygons', handles);
    fixture.detectChanges();
  };

  it('shows the materials of the triangles with their texture names', () => {
    select({}, handle(0, 0, 614205884));
    expect(component.info).toEqual([
      'Material 0',
      'Texture ARC_BUILD_135',
      'Effect world',
      'Light material none',
      'Flags 0x0',
    ]);
    select({}, handle(0, 0, 614205884), handle(9, 1, 0x1234));
    expect(component.info[0]).toBe('Materials 0, 1');
    expect(component.info[1]).toBe('Texture 0x1234, ARC_BUILD_135');
  });

  it('edits the u / v of a corner record in texels, taking the handle values while the records are not loaded', () => {
    select({}, handle(0, 0, 614205884));
    (component as any).textureImage = (url: string) => ({ url, width: 64, height: 128 });
    fixture.componentRef.setInput('texturesPath', '/textures');
    fixture.detectChanges();
    expect(component.texture?.url).toBe('/textures/ARC_BUILD_135.png');
    expect(component.uvs.map(uv => [uv.u, uv.v, uv.shared, uv.editable])).toEqual([
      [32, 32, true, true],
      [64, 0, false, true],
      [0, 128, false, true],
    ]);
    component.setUv(1, 32, 0);
    const change: ChangeEntry = appendChanges.calls.mostRecent().args[0];
    expect(change).toEqual(
      jasmine.objectContaining({ op: 'set', id: `${ID}/${VERTICES}/5/u`, oldValue: 1, newValue: 0.5 }),
    );
  });

  it('reads the u / v of loaded records from the data', () => {
    const data = { sub_chunks: [{}, {}, { data: { sub_chunks: [{}, { data: { vertices: { data: [] } } }] } }] };
    data.sub_chunks[2].data!.sub_chunks[1].data!.vertices.data[4] = { u: 0.25, v: 0.5 } as never;
    select(data, handle(0, 0, 614205884));
    (component as any).textureImage = (url: string) => ({ url, width: 64, height: 128 });
    fixture.componentRef.setInput('texturesPath', '/textures');
    fixture.detectChanges();
    expect([component.uvs[0].u, component.uvs[0].v]).toEqual([16, 64]);
  });
});
