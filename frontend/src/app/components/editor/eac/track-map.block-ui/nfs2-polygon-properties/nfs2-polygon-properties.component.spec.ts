import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import {
  Nfs2PolygonPropertiesComponent,
  nfs2TextureCornerOrder,
  nfs2TextureUvs,
} from './nfs2-polygon-properties.component';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';
import { TrackTexturePickerComponent } from '../track-texture-picker/track-texture-picker.component';

const ID = 'GAMEDATA/TRACKS/SE/TR02.TRK';
const COL_ID = 'GAMEDATA/TRACKS/SE/TR02.COL';

// `TrkMap` terrain polygons: their record in a block's polygon set
const polygon = (block: number, set: string, p: number): SpatialHandle =>
  ({
    id: `${block}/${set === 'high' ? 4 : 0}/${p}`,
    chunk: block,
    position: [0, 0, 0],
    rotation: null,
    label: `Block ${block}, ${set} polygon ${p} (LOD ${set === 'high' ? 0 : 2})`,
    data_path: `superblocks/0/blocks/${block}/${set}_polygons/${p}`,
    lods: [set === 'high' ? 0 : 2],
  }) as any;

const bits = (on: string[], names: string[]) => Object.fromEntries(names.map(name => [name, on.includes(name)]));
const FLAGS = ['unk_80', 'cull_mode_0', 'color_keyed', 'double_sided', 'unk_08', 'animated', 'unk_02', 'unk_01'];
const ALIGNMENT = ['unk_80', 'mirror_v', 'unk_20', 'mirror_u', 'rotate_270', 'rotate_180', 'rotate_90', 'unk_01'];
// a record of the COL's textures_map
const entry = (number: number, flags: string[] = [], alignment: string[] = []) => ({
  texture_number: number,
  flags: bits(flags, FLAGS),
  alignment: bits(alignment, ALIGNMENT),
  luminosity: { r: 178, g: 178, b: 178 },
  animation_frames: 0,
  animation_delay: 0,
  unk: 0,
});

describe('Nfs2PolygonPropertiesComponent', () => {
  let fixture: ComponentFixture<Nfs2PolygonPropertiesComponent>;
  let component: Nfs2PolygonPropertiesComponent;
  let appendChanges: jasmine.Spy;
  let change$: Subject<string>;
  let entries: any[];
  let data: any;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    change$ = new Subject<string>();
    entries = [entry(40, ['cull_mode_0']), entry(8, ['double_sided']), entry(8, ['double_sided'], ['rotate_90'])];
    // the COL: its texture map is extrablock 0, its slices extrablock 1
    const col: { [path: string]: any } = {
      num_extrablocks: 2,
      'extrablocks/0/type': 'textures_map',
      'extrablocks/1/type': 'collision_data',
    };
    const retrieveValue = jasmine.createSpy('retrieveValue').and.callFake(async (id: string) => {
      const path = id.slice(`${COL_ID}__`.length);
      // a fresh read of the records, as the backend sends them
      return path === 'extrablocks/0/data_records/data' ? JSON.parse(JSON.stringify(entries)) : col[path];
    });
    // the first entries have images of the track's QFS
    const areaTextures = jasmine.createSpy('areaTextures').and.resolveTo({ texture_map: { 0: 'ASPH', 1: 'CLIF' } });
    const linkedFiles = jasmine
      .createSpy('linkedFiles')
      .and.resolveTo([{ key: 'nfs2_track_col', path: 'GAMEDATA/TRACKS/SE/TR02.COL' }]);
    await TestBed.configureTestingModule({
      imports: [Nfs2PolygonPropertiesComponent],
      providers: [
        { provide: ChangesService, useValue: { change$, appendChanges } },
        { provide: MainService, useValue: { api: { areaTextures, retrieveValue, linkedFiles } } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(Nfs2PolygonPropertiesComponent);
    component = fixture.componentInstance;
    data = {
      superblocks: [
        {
          blocks: [
            { high_polygons: [{ texture: 0, texture2: -1, vertices: [3, 2, 0, 1] }], low_polygons: [] },
            {
              high_polygons: [{ texture: 1, texture2: -1, vertices: [3, 2, 0, 1] }],
              low_polygons: [{ texture: 2, texture2: -1, vertices: [1, 2, 3, 3] }],
            },
          ],
        },
      ],
    };
    fixture.componentRef.setInput('resourceId', ID);
    fixture.componentRef.setInput('data', data);
    fixture.componentRef.setInput('textureUrl', (path: string) => `/static/textures/${path}.png`);
  });

  const select = async (...handles: SpatialHandle[]) => {
    fixture.componentRef.setInput('polygons', handles);
    fixture.detectChanges();
    await fixture.whenStable();
    // the COL's lookups (the spies' promises are not the zone's)
    await new Promise(resolve => setTimeout(resolve));
    fixture.detectChanges();
  };

  const lastChange = (): ChangeEntry => appendChanges.calls.mostRecent().args[0];

  it('orients the texture by the entry as the export maps it: mirrored, then turned', () => {
    expect(nfs2TextureCornerOrder({})).toEqual([0, 1, 2, 3]);
    expect(nfs2TextureCornerOrder({ mirror_u: true, mirror_v: true })).toEqual([1, 0, 3, 2]);
    expect(nfs2TextureCornerOrder({ rotate_90: true, rotate_180: true })).toEqual([1, 2, 3, 0]);
    expect(nfs2TextureCornerOrder({ mirror_u: true, rotate_270: true })).toEqual([0, 3, 2, 1]);
    // vertex j is slot j ^ 1
    expect(nfs2TextureUvs({})).toEqual([
      [1, 0],
      [0, 0],
      [0, 1],
      [1, 1],
    ]);
  });

  it("shows the polygon's texture map entry, offering the entries by their images", async () => {
    await select(polygon(1, 'high', 0));
    expect(component.info).toEqual(['Block 1, high polygon 0 (LOD 0)', 'Texture map entry 1']);
    expect(component.textureValue).toBe(1);
    expect(component.choices).toEqual([
      { value: 0, url: '/static/textures/ASPH.png', label: 'Entry 0: ASPH' },
      { value: 1, url: '/static/textures/CLIF.png', label: 'Entry 1: CLIF' },
    ]);
    const picker = fixture.debugElement.query(p => p.componentInstance instanceof TrackTexturePickerComponent);
    expect(picker.componentInstance.value).toBe(1);
    expect(component.flags.map(f => [f.key, f.state])).toEqual([
      ['flags/double_sided', true],
      ['flags/cull_mode_0', false],
      ['flags/color_keyed', false],
      ['alignment/mirror_u', false],
      ['alignment/mirror_v', false],
      ['alignment/rotate_90', false],
      ['alignment/rotate_180', false],
      ['alignment/rotate_270', false],
    ]);
    expect(component.flags[0].description).toContain('every polygon and prop drawn with the entry');
  });

  it('sets the texture of every selected polygon, in one change of the TRK', async () => {
    await select(polygon(0, 'high', 0), polygon(1, 'high', 0), polygon(1, 'low', 0));
    expect(component.info).toEqual(['3 polygons of 2 blocks', 'Texture map entries 0, 1, 2']);
    expect(component.textureValue).toBeNull();
    // the entries' bits they share, the others mixed
    expect(component.flags.find(f => f.key === 'alignment/rotate_90')!.state).toBeNull();
    expect(component.flags.find(f => f.key === 'flags/color_keyed')!.state).toBe(false);
    component.setTexture(0);
    expect((lastChange() as any).changes.map((c: any) => [c.id, c.oldValue, c.newValue])).toEqual([
      [`${ID}__superblocks/0/blocks/1/high_polygons/0/texture`, 1, 0],
      [`${ID}__superblocks/0/blocks/1/low_polygons/0/texture`, 2, 0],
    ]);
  });

  it("switches a bit of the polygons' texture map entries, in one change of the COL", async () => {
    await select(polygon(0, 'high', 0), polygon(1, 'high', 0));
    component.setFlag('flags/double_sided', true);
    expect(lastChange()).toEqual(
      jasmine.objectContaining({
        op: 'set',
        id: `${COL_ID}__extrablocks/0/data_records/data/0/flags/double_sided`,
        oldValue: false,
        newValue: true,
      }),
    );
    // the COL changed (undo, its tab): its entries read again
    entries[1] = entry(8, ['double_sided'], ['mirror_u']);
    change$.next(`${COL_ID}__extrablocks/0/data_records/data/1/alignment/mirror_u`);
    await new Promise(resolve => setTimeout(resolve, 80));
    expect(component.flags.find(f => f.key === 'alignment/mirror_u')!.state).toBeNull();
  });

  it('shows the texture of one polygon with its corners where the entry puts them', async () => {
    // a texture of 4 x 2 texels
    const png =
      'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAQAAAACCAIAAADwyuo0AAAAFElEQVR4nGM8kWLEAANMcBYDAwMAIbQBYsejYxUAAAAASUVORK5CYII=';
    fixture.componentRef.setInput('textureUrl', () => png);
    await select(polygon(1, 'high', 0));
    await new Promise(resolve => setTimeout(resolve, 100));
    expect(component.texture).toEqual({ url: png, width: 4, height: 2 });
    expect(component.uvs.map(uv => [uv.u, uv.v, uv.editable])).toEqual([
      [4, 0, false],
      [0, 0, false],
      [0, 2, false],
      [4, 2, false],
    ]);
    // entry 2 turns it, and has no image: no texture shown
    await select(polygon(1, 'low', 0));
    expect(component.info[1]).toBe('Texture map entry 2: turned 90°');
    expect(component.texture).toBeNull();
    expect(component.uvs).toEqual([]);
  });
});
