import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { Nfs6PolygonPropertiesComponent, nfs6TextureName, nfs6TextureValue } from './nfs6-polygon-properties.component';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';
import { float32Bytes } from '../../../common/model-editor/polygon-properties/polygon-properties';
import { TrackTexturePickerComponent } from '../track-texture-picker/track-texture-picker.component';

const ID = '/games/nfs6/tracks/Parkland/level00/aipaths.dat';
const COMP = (n: number) => `/games/nfs6/tracks/Parkland/comp0${n}.o`;

// "0000" / "0014" as the big-endian numbers of their 4 bytes
const T0000 = 0x30303030;
const T0014 = 0x30303134;

// `Nfs6AiPaths` terrain polygons: triangles of a compartment (its resource), their mesh's properties with where the
// name of its texture reference is, their corners' UV floats in the compartment's bytes
const triangle = (compartment: number, id: number, mesh: number, texture: string | null, offset = 5000 + mesh) =>
  ({
    id: `${compartment - 1}/${id}`,
    chunk: compartment - 1,
    position: [0, 0, 0],
    rotation: null,
    label: `comp0${compartment}.o: Triangle ${id} of mesh ${mesh} (texture ${texture})`,
    data_path: null,
    corners: [],
    vertices: [],
    two_sided: true,
    resource_id: COMP(compartment),
    properties: {
      mesh,
      render_method: `__GPRenderMethod_trackft_${mesh}`,
      geometry: null,
      shader: texture ? 'NamedTexture' : 'NamedGouraud',
      texture,
      texture_file: texture,
      texture_name_offset: texture ? offset : null,
    },
    uvs: [
      { bytes_path: 'sections_data', offset: 100, u: 0.5, v: 0.25, shared: true },
      { bytes_path: 'sections_data', offset: 140, u: 1, v: 0, shared: false },
      { bytes_path: 'sections_data', offset: 180, u: 0, v: 1, shared: false },
    ],
  }) as unknown as SpatialHandle;

describe('Nfs6PolygonPropertiesComponent', () => {
  let fixture: ComponentFixture<Nfs6PolygonPropertiesComponent>;
  let component: Nfs6PolygonPropertiesComponent;
  let appendChanges: jasmine.Spy;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    const areaTextures = jasmine
      .createSpy('areaTextures')
      .and.resolveTo({ track: { [T0000]: 't0000', [T0014]: 't0014' } });
    await TestBed.configureTestingModule({
      imports: [Nfs6PolygonPropertiesComponent],
      providers: [
        { provide: ChangesService, useValue: { change$: new Subject<string>(), appendChanges } },
        { provide: MainService, useValue: { api: { areaTextures } } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(Nfs6PolygonPropertiesComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('resourceId', ID);
    fixture.componentRef.setInput('data', {});
    fixture.componentRef.setInput('textureUrl', (path: string) => `/static/export/textures/${path}.png`);
  });

  const select = async (...handles: SpatialHandle[]) => {
    fixture.componentRef.setInput('polygons', handles);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  };

  const lastChange = (): ChangeEntry => appendChanges.calls.mostRecent().args[0];

  it('gives the name of a texture reference as a number of its 4 bytes and back', () => {
    expect(nfs6TextureValue('0000')).toBe(T0000);
    expect(nfs6TextureName(T0014)).toBe('0014');
    expect(nfs6TextureName(nfs6TextureValue('ab'))).toBe('ab');
  });

  it("shows the texture of the triangle's mesh, offering the images of track.fsh", async () => {
    await select(triangle(1, 28, 1, '0014'));
    expect(component.info).toEqual([
      'comp01.o: Triangle 28 of mesh 1 (texture 0014)',
      'Mesh 1: __GPRenderMethod_trackft_1',
      'Shader NamedTexture',
    ]);
    expect(component.textureValue).toBe(T0014);
    expect(component.choices).toEqual([
      { value: T0000, url: '/static/export/textures/t0000.png', label: 'Texture 0000' },
      { value: T0014, url: '/static/export/textures/t0014.png', label: 'Texture 0014' },
    ]);
    const picker = fixture.debugElement.query(p => p.componentInstance instanceof TrackTexturePickerComponent);
    expect(picker.componentInstance.value).toBe(T0014);
  });

  it("names the image in each mesh's texture reference once, of every compartment, in one change", async () => {
    // two triangles of one mesh, a triangle of another compartment, one of a mesh without textures
    await select(
      triangle(1, 0, 1, '0014'),
      triangle(1, 5, 1, '0014'),
      triangle(2, 3, 4, '0000', 7000),
      triangle(2, 9, 6, null),
    );
    expect(component.info).toEqual(['3 meshes of 2 compartments', 'Shader NamedGouraud, NamedTexture']);
    expect(component.textureValue).toBeNull();
    component.setTexture(T0000);
    // the reference naming it already left out: the change of comp01.o's
    expect(lastChange()).toEqual(
      jasmine.objectContaining({
        op: 'binary_delta',
        id: `${COMP(1)}__sections_data`,
        index: 5001,
        oldPart: [0x30, 0x30, 0x31, 0x34],
        newPart: [0x30, 0x30, 0x30, 0x30],
      }),
    );
    component.setTexture(nfs6TextureValue('0002'));
    expect((lastChange() as any).changes.map((c: any) => [c.id, c.index, c.oldPart, c.newPart])).toEqual([
      [`${COMP(1)}__sections_data`, 5001, [0x30, 0x30, 0x31, 0x34], [0x30, 0x30, 0x30, 0x32]],
      [`${COMP(2)}__sections_data`, 7000, [0x30, 0x30, 0x30, 0x30], [0x30, 0x30, 0x30, 0x32]],
    ]);
  });

  it("edits the texture coordinates of one triangle in texels: the floats in its compartment's bytes", async () => {
    (component as any).textureImage = (url: string) => (url ? { url, width: 64, height: 128 } : null);
    await select(triangle(2, 3, 4, '0000'));
    expect(component.texture?.url).toBe('/static/export/textures/t0000.png');
    expect(component.uvs.map(uv => [uv.u, uv.v, uv.editable, uv.shared])).toEqual([
      [32, 32, true, true],
      [64, 0, true, false],
      [0, 128, true, false],
    ]);
    component.setUv(0, 32, 64);
    expect(lastChange()).toEqual(
      jasmine.objectContaining({
        op: 'binary_delta',
        id: `${COMP(2)}__sections_data`,
        index: 100,
        oldPart: float32Bytes([0.5, 0.25]),
        newPart: float32Bytes([0.5, 0.5]),
      }),
    );
  });

  it('offers no texture for triangles of meshes without one', async () => {
    await select(triangle(2, 9, 6, null));
    expect(component.references).toEqual([]);
    expect(component.texture).toBeNull();
    expect(fixture.debugElement.query(p => p.componentInstance instanceof TrackTexturePickerComponent)).toBeNull();
  });
});
