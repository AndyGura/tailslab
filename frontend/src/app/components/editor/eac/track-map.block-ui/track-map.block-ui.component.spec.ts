import { SimpleChange } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { GgWorld } from '@gg-web-engine/core';
import { MeshBasicMaterial, Texture } from 'three';
import { TrackMapBlockUiComponent } from './track-map.block-ui.component';
import {
  EDITOR_3D_PROVIDERS,
  trackEditor3dWorlds,
  waitFor,
} from '../../common/model-editor/model-editor.component.spec';

describe('TrackMapBlockUiComponent', () => {
  let fixture: ComponentFixture<TrackMapBlockUiComponent>;
  const made = trackEditor3dWorlds();

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [TrackMapBlockUiComponent],
      providers: EDITOR_3D_PROVIDERS,
    }).compileComponents();
    fixture = TestBed.createComponent(TrackMapBlockUiComponent);
    fixture.detectChanges();
  });

  it('should dispose its world, the renderer of its view and the sky texture when destroyed', async () => {
    const [world] = made.worlds;
    await waitFor(() => made.renderers.length === 1);
    expect(GgWorld.documentWorlds).toContain(world);
    const sky = new Texture();
    const disposed = spyOn(sky, 'dispose');
    (fixture.componentInstance as any).setSkyTexture(sky);

    fixture.destroy();
    await waitFor(() => !GgWorld.documentWorlds.includes(world));
    expect(made.renderers[0].disposed).toBeTrue();
    expect(disposed).toHaveBeenCalled();
  });

  it('should dispose its world when destroyed while setting it up', async () => {
    const [world] = made.worlds;
    fixture.destroy();
    await waitFor(() => world.isInitialized);
    await waitFor(() => !GgWorld.documentWorlds.includes(world));
    expect(made.renderers.every(r => r.disposed)).toBeTrue();
  });

  it('should give back the sky texture it replaces', async () => {
    await waitFor(() => made.renderers.length === 1);
    const component = fixture.componentInstance as any;
    const first = new Texture();
    const second = new Texture();
    const disposed = spyOn(first, 'dispose');
    component.setSkyTexture(first);
    component.setSkyTexture(first);
    expect(disposed).not.toHaveBeenCalled();
    component.setSkyTexture(second);
    expect(disposed).toHaveBeenCalledTimes(1);
    expect((component.skySphere.object3D.nativeMesh.material as MeshBasicMaterial).map).toBe(second);
  });

  it("should keep its map when the same track's data comes again, reloading the chunks it changed", async () => {
    await waitFor(() => made.renderers.length === 1);
    const component = fixture.componentInstance as any;
    const loadPreview = spyOn(component, 'loadPreview').and.resolveTo();
    const loadTerrainChunks = spyOn(component, 'loadTerrainChunks').and.resolveTo();
    spyOn(component, 'linkedTextureArchive').and.resolveTo(null);
    const loadTextureArchive = spyOn(component, 'loadTextureArchive').and.resolveTo();
    const refreshChangedChunks = spyOn(component, 'refreshChangedChunks').and.resolveTo();
    const schema = { block_class_mro: 'FrdMap__DeclarativeCompoundBlock' };
    const opened = { blocks: [] };
    Object.assign(component, { resourceId: 'TR00.FRD', resourceSchema: schema, resourceData: opened });
    component.ngOnChanges({
      resourceId: new SimpleChange(undefined, 'TR00.FRD', true),
      resourceSchema: new SimpleChange(undefined, schema, true),
      resourceData: new SimpleChange(undefined, opened, true),
    });
    await waitFor(() => loadTextureArchive.calls.count() === 1);
    expect(loadTerrainChunks).toHaveBeenCalledTimes(1);
    // the map shown (a stand-in, the world paused: nothing is drawn here)
    component.world.pauseWorld();
    component.map = {};

    // saved: the tab's data is what the backend read back
    const saved = { blocks: [] };
    component.resourceData = saved;
    component.ngOnChanges({ resourceData: new SimpleChange(opened, saved, false) });
    await waitFor(() => refreshChangedChunks.calls.count() === 1);
    expect(loadTerrainChunks).toHaveBeenCalledTimes(1);
    expect(loadPreview).not.toHaveBeenCalled();
    component.map = null;
  });
});
