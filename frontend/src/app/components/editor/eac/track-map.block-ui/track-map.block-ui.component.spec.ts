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
});
