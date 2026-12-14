import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { Nfs6Ps2PolygonPropertiesComponent, nfs6Ps2VuFlags } from './nfs6-ps2-polygon-properties.component';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';
import { float32Bytes } from '../../../common/model-editor/polygon-properties/polygon-properties';

const ID = 'INGAMEB.BUN__chunks/4/data/sub_chunks/10/data';
const VIF = 'sub_chunks/3/data/data';

// triangle handles of `Nfs6Ps2MeshSpatialEditable`: their draw group's properties, their corners' UV floats in the VIF
// data ("v, u" for an odd vertex of a packet)
const handle = (id: number, group: number, texture: number | null, material: number | null = null): SpatialHandle =>
  ({
    id: `${id}`,
    chunk: 0,
    position: [0, 0, 0],
    rotation: null,
    label: '',
    data_path: null,
    properties: { draw_group: group, texture_id: texture, vu_flags: group ? 0x4080 : 0, material_hash: material },
    uvs: [
      { bytes_path: VIF, offset: 400, order: 'uv', u: 0.5, v: 0.25, shared: true },
      { bytes_path: VIF, offset: 408, order: 'vu', u: 1, v: 0, shared: false },
      { bytes_path: VIF, offset: 416, order: 'uv', u: 0, v: 1, shared: false },
    ],
  }) as any;

describe('Nfs6Ps2PolygonPropertiesComponent', () => {
  let fixture: ComponentFixture<Nfs6Ps2PolygonPropertiesComponent>;
  let component: Nfs6Ps2PolygonPropertiesComponent;
  let appendChanges: jasmine.Spy;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    await TestBed.configureTestingModule({
      imports: [Nfs6Ps2PolygonPropertiesComponent],
      providers: [{ provide: ChangesService, useValue: { change$: new Subject<string>(), appendChanges } }],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(Nfs6Ps2PolygonPropertiesComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('resourceId', ID);
    fixture.componentRef.setInput('data', {});
    fixture.componentRef.setInput('exportedTextures', ['ROCKET']);
    fixture.componentRef.setInput('textureNames', { '2013813831': 'ROCKET' });
    fixture.componentRef.setInput('lightingNames', { '77': 'Driver' });
  });

  const select = (...handles: SpatialHandle[]) => {
    fixture.componentRef.setInput('polygons', handles);
    fixture.detectChanges();
  };

  it('shows the draw groups of the triangles with their names', () => {
    select(handle(0, 0, 2013813831));
    expect(component.info).toEqual(['Draw group 0', 'Texture ROCKET', 'Lighting Default', 'VU1 none']);
    select(handle(0, 0, 2013813831), handle(5, 2, 0x1234, 77));
    expect(component.info).toEqual([
      'Draw groups 0, 2',
      'Texture 0x1234, ROCKET',
      'Lighting Default, Driver',
      'VU1 0x4080: lit, normals; none',
    ]);
  });

  it('edits the texture coordinates of one triangle in texels, a "v, u" corner in its order', () => {
    select(handle(0, 0, 2013813831));
    (component as any).textureImage = (url: string) => ({ url, width: 64, height: 128 });
    fixture.componentRef.setInput('texturesPath', '/textures');
    fixture.detectChanges();
    expect(component.texture?.url).toBe('/textures/ROCKET.png');
    expect(component.uvs.map(uv => [uv.u, uv.v, uv.shared])).toEqual([
      [32, 32, true],
      [64, 0, false],
      [0, 128, false],
    ]);
    component.setUv(1, 64, 64);
    const change: ChangeEntry = appendChanges.calls.mostRecent().args[0];
    expect(change).toEqual(
      jasmine.objectContaining({
        op: 'binary_delta',
        id: `${ID}/${VIF}`,
        index: 408,
        oldPart: float32Bytes([0, 1]),
        newPart: float32Bytes([0.5, 1]),
      }),
    );
  });

  it('names the VU1 flags', () => {
    expect(nfs6Ps2VuFlags(0)).toBe('none');
    expect(nfs6Ps2VuFlags(0x4180)).toBe('0x4180: lit, environment map, normals');
    expect(nfs6Ps2VuFlags(0x8)).toBe('0x8');
  });
});
