import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { Nfs4PolygonPropertiesComponent, nfs4PolygonUvs } from './nfs4-polygon-properties.component';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';
import { TrackTexturePickerComponent } from '../track-texture-picker/track-texture-picker.component';

const ID = 'Tr.frd';

// `Nfs4FrdMap` terrain polygons: their block, their record (`Nfs4Polygon`)
const polygon = (id: string, dataPath: string): SpatialHandle =>
  ({
    id,
    chunk: +id.split('/')[0],
    position: [0, 0, 0],
    rotation: null,
    label: `Polygon ${id}`,
    data_path: dataPath,
  }) as any;

const ROAD = polygon('3/4/0', 'blocks/3/polygons_high_res_track/0');
const GRASS = polygon('3/5/0', 'blocks/3/polygons_high_res_misc/0');
const WALL = polygon('4/7/2', 'blocks/4/polygons_objects_0/2');

const flags = (values: any = {}) => ({
  two_sided: false,
  no_fog: false,
  scrolling: false,
  unk: 0,
  uv_tiling: 'none',
  flip_v: false,
  mirror_u: false,
  rotation: 0,
  unk2: 0,
  ...values,
});

describe('Nfs4PolygonPropertiesComponent', () => {
  let fixture: ComponentFixture<Nfs4PolygonPropertiesComponent>;
  let component: Nfs4PolygonPropertiesComponent;
  let appendChanges: jasmine.Spy;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    // the slots the game loads (from 7 on), by their image of the QFS
    const areaTextures = jasmine.createSpy('areaTextures').and.resolveTo({ texture: { 9: 'AD01', 12: 'RD01' } });
    await TestBed.configureTestingModule({
      imports: [Nfs4PolygonPropertiesComponent],
      providers: [
        { provide: ChangesService, useValue: { change$: new Subject<string>(), appendChanges } },
        { provide: MainService, useValue: { api: { areaTextures } } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(Nfs4PolygonPropertiesComponent);
    component = fixture.componentInstance;
    const block = (polygons: any) => ({ vertices: [], ...polygons });
    fixture.componentRef.setInput('resourceId', ID);
    fixture.componentRef.setInput('data', {
      blocks: [
        block({}),
        block({}),
        block({}),
        block({
          polygons_high_res_track: [
            { vertices: [0, 1, 2, 3], texture: 12, tex_flags: flags({ rotation: 1 }), anim_flags: 0 },
          ],
          polygons_high_res_misc: [
            { vertices: [0, 1, 2, 3], texture: 9, tex_flags: flags({ two_sided: true }), anim_flags: 2 | (12 << 3) },
          ],
        }),
        block({
          polygons_objects_0: [{}, {}, { vertices: [4, 5, 6, 7], texture: 12, tex_flags: flags(), anim_flags: 0 }],
        }),
      ],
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
  const changes = () => (lastChange() as any).changes.map((c: any) => [c.id, c.oldValue, c.newValue]);

  it('offers the texture slots by their images, shows the flags nfs4.exe draws by', async () => {
    await select(ROAD);
    expect(component.info).toEqual(['Polygon 3/4/0']);
    expect(component.slot).toBe(12);
    expect(component.choices).toEqual([
      { value: 9, url: '/static/textures/AD01.png', label: 'Slot 9: AD01' },
      { value: 12, url: '/static/textures/RD01.png', label: 'Slot 12: RD01' },
    ]);
    const picker = fixture.debugElement.query(p => p.componentInstance instanceof TrackTexturePickerComponent);
    expect(picker.componentInstance.value).toBe(12);
    expect(component.flags.map(f => [f.key, f.state])).toEqual([
      ['two_sided', false],
      ['mirror_u', false],
      ['flip_v', false],
      ['scrolling', false],
      ['no_fog', false],
    ]);
    expect([component.rotation, component.tiling]).toEqual([1, 'none']);
  });

  it('sets the texture, a flag, the rotation and the tiling of every selected polygon in one change', async () => {
    await select(ROAD, GRASS, WALL);
    expect(component.info).toEqual(['2 blocks']);
    expect([component.slot, component.rotation, component.tiling]).toEqual([null, null, 'none']);
    expect(component.flags[0].state).toBeNull();
    component.setTexture(9);
    expect(changes()).toEqual([
      [`${ID}__blocks/3/polygons_high_res_track/0/texture`, 12, 9],
      [`${ID}__blocks/4/polygons_objects_0/2/texture`, 12, 9],
    ]);
    component.setFlag('two_sided', true);
    expect(changes()).toEqual([
      [`${ID}__blocks/3/polygons_high_res_track/0/tex_flags/two_sided`, false, true],
      [`${ID}__blocks/4/polygons_objects_0/2/tex_flags/two_sided`, false, true],
    ]);
    component.setRotation(1);
    expect(changes()).toEqual([
      [`${ID}__blocks/3/polygons_high_res_misc/0/tex_flags/rotation`, 0, 1],
      [`${ID}__blocks/4/polygons_objects_0/2/tex_flags/rotation`, 0, 1],
    ]);
    component.setTiling('v2');
    expect(changes().map((c: any[]) => c[2])).toEqual(['v2', 'v2', 'v2']);
  });

  it("tells an animated polygon's frames", async () => {
    await select(GRASS);
    expect(component.info).toEqual(['Polygon 3/5/0', 'Animated: 2 frames of 12 ticks, slots 9..10']);
  });

  it("shows where the UV table puts the texture's corners on the one selected polygon", async () => {
    await select(ROAD);
    (component as any).textureImage = (url: string) => ({ url, width: 64, height: 32 });
    fixture.componentRef.setInput('textureUrl', (path: string) => `/textures/${path}.png`);
    fixture.detectChanges();
    expect(component.texture?.url).toBe('/textures/RD01.png');
    // turned by a corner: the pairs (1, 0), (1, 1), (0, 1), (0, 0) given to the vertices 1, 0, 3, 2
    expect(component.uvs.map(uv => [uv.u, uv.v, uv.editable])).toEqual([
      [64, 32, false],
      [64, 0, false],
      [0, 0, false],
      [0, 32, false],
    ]);
  });

  it("gives the vertices the UV table's pairs as the export does", () => {
    // serializers/maps.py `nfs4_polygon_uvs`
    expect(nfs4PolygonUvs(flags())).toEqual([
      [1, 0],
      [0, 0],
      [0, 1],
      [1, 1],
    ]);
    expect(nfs4PolygonUvs(flags({ mirror_u: true, flip_v: true, uv_tiling: 'u2' }))).toEqual([
      [0, 1],
      [2, 1],
      [2, 0],
      [0, 0],
    ]);
  });
});
