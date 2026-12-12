import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { EaglPolygonPropertiesComponent } from './eagl-polygon-properties.component';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';
import { float32Bytes } from '../../../common/model-editor/polygon-properties/polygon-properties';

const ID = 'model.o';

// triangle handles of `EaglMeshSpatialEditable`: no data of their own, their mesh's properties, their corners' UV
// floats in the model's bytes
const handle = (id: number, mesh: number, texture: string): SpatialHandle =>
  ({
    id: `${id}`,
    chunk: 0,
    position: [0, 0, 0],
    rotation: null,
    label: '',
    data_path: null,
    properties: {
      mesh,
      render_method: `__GPRenderMethod_temp3_${mesh}`,
      geometry: mesh === 0 ? 'CameraMeshShape~EASVehicleGlass' : null,
      shader: 'EASTexture_Skin',
      texture,
      texture_file: texture,
    },
    uvs: [
      { bytes_path: 'sections_data', offset: 100, u: 0.5, v: 0.25, shared: true },
      { bytes_path: 'sections_data', offset: 140, u: 1, v: 0, shared: false },
      { bytes_path: 'sections_data', offset: 180, u: 0, v: 1, shared: false },
    ],
  }) as any;

describe('EaglPolygonPropertiesComponent', () => {
  let fixture: ComponentFixture<EaglPolygonPropertiesComponent>;
  let component: EaglPolygonPropertiesComponent;
  let appendChanges: jasmine.Spy;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    await TestBed.configureTestingModule({
      imports: [EaglPolygonPropertiesComponent],
      providers: [{ provide: ChangesService, useValue: { change$: new Subject<string>(), appendChanges } }],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(EaglPolygonPropertiesComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('resourceId', ID);
    fixture.componentRef.setInput('data', {});
    fixture.componentRef.setInput('exportedTextures', ['0000']);
  });

  const select = (...handles: SpatialHandle[]) => {
    fixture.componentRef.setInput('polygons', handles);
    fixture.detectChanges();
  };

  it('shows the meshes of the triangles', () => {
    select(handle(0, 0, '0000'));
    expect(component.info).toEqual(['Mesh 0: CameraMeshShape', 'Shader EASTexture_Skin', 'Texture 0000']);
    select(handle(0, 0, '0000'), handle(7, 2, '0001'));
    expect(component.info).toEqual(['Meshes 0, 2', 'Shader EASTexture_Skin', 'Texture 0000, 0001']);
  });

  it('edits the texture coordinates of one triangle in texels, V from the top: the floats in the bytes', () => {
    select(handle(0, 0, '0000'));
    (component as any).textureImage = (url: string) => ({ url, width: 64, height: 128 });
    fixture.componentRef.setInput('texturesPath', '/textures');
    fixture.detectChanges();
    expect(component.texture?.url).toBe('/textures/0000.png');
    expect(component.uvs.map(uv => [uv.u, uv.v, uv.editable, uv.shared])).toEqual([
      [32, 32, true, true],
      [64, 0, true, false],
      [0, 128, true, false],
    ]);
    component.setUv(0, 32, 64);
    const change = appendChanges.calls.mostRecent().args[0] as ChangeEntry;
    expect(change).toEqual(
      jasmine.objectContaining({
        op: 'binary_delta',
        id: `${ID}__sections_data`,
        index: 100,
        oldPart: float32Bytes([0.5, 0.25]),
        newPart: float32Bytes([0.5, 0.5]),
      }),
    );
  });

  it('shows no texture the export has not written', () => {
    select(handle(0, 1, '0001'));
    fixture.componentRef.setInput('texturesPath', '/textures');
    fixture.detectChanges();
    expect(component.texture).toBeNull();
    expect(component.uvs).toEqual([]);
  });
});

describe('float32Bytes', () => {
  it('gives the little-endian bytes of 32-bit floats', () => {
    expect(float32Bytes([1, -2])).toEqual([0, 0, 0x80, 0x3f, 0, 0, 0, 0xc0]);
  });
});
