import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { Nfs5PolygonPropertiesComponent, nfs5MaterialTexture } from './nfs5-polygon-properties.component';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';
import { TrackTexturePickerComponent } from '../track-texture-picker/track-texture-picker.component';

const ID = 'skidpad.crp';

// a material's `tex_page_index`: the texture's 4 characters, little-endian
const tag = (name: string): number => [...name].reduce((value, c, k) => value + c.charCodeAt(0) * 256 ** k, 0);

const material = (idx: number, texture: string, method: string) => ({
  choice_index: 1,
  data: { idx, identifier: 'tm', data: { desc: `${method}\0`, tex_page_index: tag(texture) } },
});

// a terrain article: its name, two triangle parts (materials 0 and 1), its UV part
const ARTICLE = {
  parts: [
    { choice_index: 0, data: { identifier: 'emaN', data: 'ROAD01' } },
    { choice_index: 5, data: { part_info: { lod: 0 }, num_data: 6, data: { primitive_type: 3, material_index: 0 } } },
    { choice_index: 5, data: { part_info: { lod: 0 }, num_data: 4, data: { primitive_type: 1, material_index: 1 } } },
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

// `CrpGeometry` terrain polygons: the data path of their part, the polygons of the part, their corners' UV items
const polygon = (id: number, part: number, partPolygons: number, twoSided = false): SpatialHandle =>
  ({
    id: `${id}`,
    chunk: 5,
    position: [0, 0, 0],
    rotation: null,
    label: `Triangle ${id} of ROAD01 #0 LOD0, part ${part}`,
    data_path: `articles/0/parts/${part}/data`,
    two_sided: twoSided,
    lods: [0],
    uvs: [0, 1, 2].map(k => ({ path: `articles/0/parts/3/data/data/${k}`, shared: k === 0 })),
    properties: { part_polygons: partPolygons },
  }) as any;

describe('Nfs5PolygonPropertiesComponent', () => {
  let fixture: ComponentFixture<Nfs5PolygonPropertiesComponent>;
  let component: Nfs5PolygonPropertiesComponent;
  let appendChanges: jasmine.Spy;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    // the images of the materials in the track's FSH: material 1's texture is not in it
    const areaTextures = jasmine.createSpy('areaTextures').and.resolveTo({ material: { 0: 'rda1', 2: 'gras' } });
    await TestBed.configureTestingModule({
      imports: [Nfs5PolygonPropertiesComponent],
      providers: [
        { provide: ChangesService, useValue: { change$: new Subject<string>(), appendChanges } },
        { provide: MainService, useValue: { api: { areaTextures } } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(Nfs5PolygonPropertiesComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('resourceId', ID);
    fixture.componentRef.setInput('data', {
      articles: [ARTICLE],
      common_parts: [material(2, 'gras', 'Normal'), material(0, 'rda1', 'Opaque'), material(1, 'xyz ', 'FakeSort')],
    });
    fixture.componentRef.setInput('textureUrl', (path: string) => `/static/textures/${path}.png`);
  });

  const select = async (...handles: SpatialHandle[]) => {
    fixture.componentRef.setInput('polygons', handles);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  };

  const lastChange = (): ChangeEntry => appendChanges.calls.mostRecent().args[0];

  it("reads a material's texture name", () => {
    expect(nfs5MaterialTexture(tag('rda1'))).toBe('rda1');
    expect(nfs5MaterialTexture(tag('ab  '))).toBe('ab');
  });

  it("shows the material of the polygon's part, offering the track's materials by their images", async () => {
    await select(polygon(0, 1, 2));
    expect(component.info).toEqual(['Triangle 0 of ROAD01 #0 LOD0, part 1']);
    expect(component.materialIndex).toBe(0);
    expect(component.choices).toEqual([
      { value: 0, url: '/static/textures/rda1.png', label: '0: rda1 (Opaque)' },
      { value: 1, url: null, label: '1: xyz (FakeSort)' },
      { value: 2, url: '/static/textures/gras.png', label: '2: gras (Normal)' },
    ]);
    const picker = fixture.debugElement.query(p => p.componentInstance instanceof TrackTexturePickerComponent);
    expect(picker.componentInstance.value).toBe(0);
    // drawn from both sides
    await select(polygon(4, 2, 2, true));
    expect(component.info).toEqual(['Triangle 4 of ROAD01 #0 LOD0, part 2', 'Two-sided: its material culls no side']);
  });

  it("sets the material of every selected polygon's part once, in one change", async () => {
    // two polygons of part 1, one of part 2
    await select(polygon(0, 1, 2), polygon(1, 1, 2), polygon(2, 2, 2));
    expect(component.info).toEqual(['3 polygons of 2 parts, 1 article']);
    expect(component.materialIndex).toBeNull();
    expect(component.materialDescription).toContain('(2 parts, 4 polygons)');
    component.setMaterial(1);
    // the part having it left out
    expect(lastChange()).toEqual(
      jasmine.objectContaining({
        op: 'set',
        id: `${ID}__articles/0/parts/1/data/data/material_index`,
        oldValue: 0,
        newValue: 1,
      }),
    );
    component.setMaterial(2);
    expect((lastChange() as any).changes.map((c: any) => [c.id, c.oldValue, c.newValue])).toEqual([
      [`${ID}__articles/0/parts/1/data/data/material_index`, 0, 2],
      [`${ID}__articles/0/parts/2/data/data/material_index`, 1, 2],
    ]);
  });

  it('edits the texture coordinates of one polygon in texels, V from the top', async () => {
    (component as any).textureImage = (url: string | null) => (url ? { url, width: 64, height: 128 } : null);
    await select(polygon(0, 1, 2));
    expect(component.texture?.url).toBe('/static/textures/rda1.png');
    expect(component.uvs.map(uv => [uv.u, uv.v, uv.editable, uv.shared])).toEqual([
      [32, 32, true, true],
      [64, 0, true, false],
      [0, 128, true, false],
    ]);
    component.setUv(0, 32, 64);
    expect(lastChange()).toEqual(
      jasmine.objectContaining({ id: `${ID}__articles/0/parts/3/data/data/0/v`, oldValue: 0.25, newValue: 0.5 }),
    );
    // several polygons: no texture coordinates
    await select(polygon(0, 1, 2), polygon(1, 1, 2));
    expect(component.texture).toBeNull();
    expect(component.uvs).toEqual([]);
  });
});
