import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { TnfsPolygonPropertiesComponent } from './tnfs-polygon-properties.component';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';
import { TrackTexturePickerComponent } from '../track-texture-picker/track-texture-picker.component';

const ID = 'AL1.TRI';

// `TriMap` terrain polygons: their chunk, their strip's place in its texture ids
const polygon = (chunk: number, quad: number, strip: number, textureIndex: number): SpatialHandle =>
  ({
    id: `${chunk}/${quad}/${strip}`,
    chunk,
    position: [0, 0, 0],
    rotation: null,
    label: `Terrain chunk ${chunk}, road point ${chunk * 4 + quad}, strip ${textureIndex}`,
    data_path: `terrain/${chunk}`,
    properties: { texture_index: textureIndex },
  }) as any;

describe('TnfsPolygonPropertiesComponent', () => {
  let fixture: ComponentFixture<TnfsPolygonPropertiesComponent>;
  let component: TnfsPolygonPropertiesComponent;
  let appendChanges: jasmine.Spy;
  let data: any;

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    const areaTextures = jasmine
      .createSpy('areaTextures')
      .and.resolveTo({ terrain: { 3: 'background/0003', 12: 'background/ga12' }, fence: {} });
    await TestBed.configureTestingModule({
      imports: [TnfsPolygonPropertiesComponent],
      providers: [
        { provide: ChangesService, useValue: { change$: new Subject<string>(), appendChanges } },
        { provide: MainService, useValue: { api: { areaTextures } } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(TnfsPolygonPropertiesComponent);
    component = fixture.componentInstance;
    data = {
      terrain: [{ texture_ids: [3, 3, 3, 3, 3, 3, 3, 12, 3, 3] }, { texture_ids: [3, 3, 3, 3, 3, 3, 3, 3, 3, 3] }],
    };
    fixture.componentRef.setInput('resourceId', ID);
    fixture.componentRef.setInput('data', data);
    fixture.componentRef.setInput('textureUrl', (path: string) => `/static/textures/${path}.png`);
  });

  const select = async (...handles: SpatialHandle[]) => {
    fixture.componentRef.setInput('polygons', handles);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  };

  const lastChange = (): ChangeEntry => appendChanges.calls.mostRecent().args[0];

  it("shows the texture of the polygons' strips, offering the track's terrain textures by their images", async () => {
    await select(polygon(0, 1, 2, 7));
    expect(component.info).toEqual(['Terrain chunk 0, road point 1, strip 7']);
    expect(component.textureId).toBe(12);
    expect(component.choices).toEqual([
      { value: 3, url: '/static/textures/background/0003.png', label: 'Texture 3' },
      { value: 12, url: '/static/textures/background/ga12.png', label: 'Texture 12' },
    ]);
    const picker = fixture.debugElement.query(p => p.componentInstance instanceof TrackTexturePickerComponent);
    expect(picker.componentInstance.value).toBe(12);
  });

  it("sets the texture of every selected polygon's strip once, in one change", async () => {
    // two quads of one strip, a quad of another chunk
    await select(polygon(0, 0, 2, 7), polygon(0, 3, 2, 7), polygon(1, 0, 5, 0));
    expect(component.info).toEqual(['2 strips of 2 chunks']);
    expect(component.textureId).toBeNull();
    component.setTexture(3);
    // the strip already having it left out
    expect(lastChange()).toEqual(
      jasmine.objectContaining({ op: 'set', id: `${ID}__terrain/0/texture_ids/7`, oldValue: 12, newValue: 3 }),
    );
    component.setTexture(7);
    expect((lastChange() as any).changes.map((c: any) => [c.id, c.oldValue, c.newValue])).toEqual([
      [`${ID}__terrain/0/texture_ids/7`, 12, 7],
      [`${ID}__terrain/1/texture_ids/0`, 3, 7],
    ]);
  });
});
