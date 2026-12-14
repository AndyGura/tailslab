import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { Nfs3PolygonPropertiesComponent } from './nfs3-polygon-properties.component';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';
import { TrackTexturePickerComponent } from '../track-texture-picker/track-texture-picker.component';

const ID = 'TR00.FRD';

// `FrdMap` terrain polygons: their block, their record (`FrdPolygonRecord`)
const polygon = (id: string, dataPath: string): SpatialHandle =>
  ({
    id,
    chunk: +id.split('/')[0],
    position: [0, 0, 0],
    rotation: null,
    label: `Polygon ${id}`,
    data_path: dataPath,
  }) as any;

const ROAD = polygon('0/4/0', 'polygon_blocks/0/polygons/4/data/data/0');
const VERGE = polygon('0/4/1', 'polygon_blocks/0/polygons/4/data/data/1');
const SIGN = polygon('0/p0/0/0', 'polygon_blocks/0/polyobj/0/data/data/0/data/data/0');

const record = (texId: number, flags: number, animation = 0xf9) => ({
  vertices: [0, 1, 2, 3],
  tex_id: texId,
  tex_flags: flags & 4 ? texId : 0,
  flags,
  animation,
});

describe('Nfs3PolygonPropertiesComponent', () => {
  let fixture: ComponentFixture<Nfs3PolygonPropertiesComponent>;
  let component: Nfs3PolygonPropertiesComponent;
  let appendChanges: jasmine.Spy;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    // the entries of an image of the QFS, a lane marking's left out
    const areaTextures = jasmine
      .createSpy('areaTextures')
      .and.resolveTo({ texture_blocks: { 0: 'ROAD', 1: 'ROAD', 2: 'SIGN' } });
    await TestBed.configureTestingModule({
      imports: [Nfs3PolygonPropertiesComponent],
      providers: [
        { provide: ChangesService, useValue: { change$: new Subject<string>(), appendChanges } },
        { provide: MainService, useValue: { api: { areaTextures } } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(Nfs3PolygonPropertiesComponent);
    component = fixture.componentInstance;
    const empty = { sz: 0, data: { data: '' } };
    fixture.componentRef.setInput('resourceId', ID);
    fixture.componentRef.setInput('data', {
      texture_blocks: [
        { texture_id: 0, is_lane: 'default', corners: [0, 0, 1, 0, 1, 1, 0, 1] },
        { texture_id: 0, is_lane: 'default', corners: [0, 0, 0.5, 0, 0.5, 0.25, 0, 0.25] },
        { texture_id: 3, is_lane: 'default', corners: [1, 0, 0, 0, 0, 1, 1, 1] },
        { texture_id: 0, is_lane: 'lane', corners: [0, 0, 1, 0, 1, 1, 0, 1] },
      ],
      polygon_blocks: [
        {
          polygons: [
            empty,
            empty,
            empty,
            empty,
            { sz: 2, data: { data: [record(0, 0x30), record(1, 0)] } },
            empty,
            empty,
          ],
          polyobj: [{ sz: 1, data: { data: [{ type: 1, data: { data: [record(2, 0x04, 2 | (10 << 3))] } }] } }],
        },
      ],
      // an extra object's polygon of the road's entry
      extraobject_blocks: [[{ polygons: [record(0, 0)] }], [], [], [], []],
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

  it('offers the texture_blocks entries by their images and the part of them their corners take', async () => {
    await select(ROAD);
    expect(component.info).toEqual(['Polygon 0/4/0']);
    expect(component.textureId).toBe(0);
    expect(component.choices).toEqual([
      { value: 0, url: '/static/textures/ROAD.png', label: 'Entry 0: ROAD (u 0..1, v 0..1)' },
      { value: 1, url: '/static/textures/ROAD.png', label: 'Entry 1: ROAD (u 0..0.5, v 0..0.25)' },
      { value: 2, url: '/static/textures/SIGN.png', label: 'Entry 2: SIGN (u 0..1, v 0..1)' },
    ]);
    const picker = fixture.debugElement.query(p => p.componentInstance instanceof TrackTexturePickerComponent);
    expect(picker.componentInstance.value).toBe(0);
    expect(component.flags.map(f => [f.key, f.state])).toEqual([
      ['two_sided', true],
      ['animated', false],
      ['no_fog', false],
    ]);
  });

  it('sets the entry of every selected polygon in one change, the first frame of an animated one too', async () => {
    await select(ROAD, VERGE, SIGN);
    expect(component.title).toBe('3 polygons');
    expect(component.info).toEqual(['Block 0']);
    expect(component.textureId).toBeNull();
    component.setTexture(1);
    expect(changes()).toEqual([
      [`${ID}__polygon_blocks/0/polygons/4/data/data/0/tex_id`, 0, 1],
      [`${ID}__polygon_blocks/0/polyobj/0/data/data/0/data/data/0/tex_id`, 2, 1],
      [`${ID}__polygon_blocks/0/polyobj/0/data/data/0/data/data/0/tex_flags`, 2, 1],
    ]);
  });

  it("switches the flags nfs3.exe draws by, an animation's frames from the polygon's own entry", async () => {
    await select(ROAD, VERGE, SIGN);
    expect(component.flags.map(f => [f.key, f.state])).toEqual([
      ['two_sided', null],
      ['animated', null],
      ['no_fog', false],
    ]);
    component.setFlag('two_sided', true);
    expect(changes()).toEqual([
      [`${ID}__polygon_blocks/0/polygons/4/data/data/1/flags`, 0, 0x10],
      [`${ID}__polygon_blocks/0/polyobj/0/data/data/0/data/data/0/flags`, 0x04, 0x14],
    ]);
    // the road's first frame is its entry 0 already, the sign is animated already
    component.setFlag('animated', true);
    expect(changes()).toEqual([
      [`${ID}__polygon_blocks/0/polygons/4/data/data/0/flags`, 0x30, 0x34],
      [`${ID}__polygon_blocks/0/polygons/4/data/data/1/flags`, 0, 0x04],
      [`${ID}__polygon_blocks/0/polygons/4/data/data/1/tex_flags`, 0, 1],
    ]);
  });

  it("tells an animated polygon's frames", async () => {
    await select(SIGN);
    expect(component.info).toEqual(['Polygon 0/p0/0/0', 'Animated: 2 frames of 10 ticks, entries 2..3']);
  });

  it("edits the corners of the one selected polygon's entry in texels, shared by the polygons of the entry", async () => {
    await select(VERGE);
    // the texture's size is loaded on demand
    (component as any).textureImage = (url: string) => ({ url, width: 64, height: 128 });
    fixture.componentRef.setInput('textureUrl', (path: string) => `/textures/${path}.png`);
    fixture.detectChanges();
    expect(component.texture?.url).toBe('/textures/ROAD.png');
    expect(component.uvs.map(uv => [uv.u, uv.v, uv.shared])).toEqual([
      [0, 0, false],
      [32, 0, false],
      [32, 32, false],
      [0, 32, false],
    ]);
    // only the coordinate which changed
    component.setUv(2, 16, 32);
    expect([lastChange()].map((c: any) => [c.id, c.oldValue, c.newValue])).toEqual([
      [`${ID}__texture_blocks/1/corners/4`, 0.5, 0.25],
    ]);
    // the road's entry is the extra object's too
    await select(ROAD);
    expect(component.uvs.every(uv => uv.editable && uv.shared)).toBeTrue();
    expect(component.uvHint).toContain('2 polygons draw it');
  });
});
