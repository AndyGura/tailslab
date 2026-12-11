import { ComponentFixture } from '@angular/core/testing';
import { Group } from 'three';
import { CrpGeometryBlockUiComponent } from './crp-geometry.block-ui.component';
import { Nfs5CarMeshController } from '../../../../../nfs-three-lib/nfs5-car-mesh-controller';
import { heldFetches, modelComponentFixture } from '../../common/model-editor/model-editor.component.spec';

describe('CrpGeometryBlockUiComponent', () => {
  let fixture: ComponentFixture<CrpGeometryBlockUiComponent>;
  let component: CrpGeometryBlockUiComponent;

  beforeEach(() => {
    fixture = modelComponentFixture(CrpGeometryBlockUiComponent);
    component = fixture.componentInstance;
    component.preview.extraPath = '/out/356b/356b_extra.json';
  });

  it('should dispose every controller it made when destroyed, loads of its model overlapping', async () => {
    const fetches = heldFetches();
    const dispose = spyOn(Nfs5CarMeshController.prototype, 'dispose').and.callThrough();
    // the controllers shown on the way
    const shown = new Set<Nfs5CarMeshController>();
    const note = () => {
      const controller = (component as any).meshController as Nfs5CarMeshController | null;
      if (controller) {
        shown.add(controller);
      }
    };
    const first = component.onObjectLoaded(new Group());
    const second = component.onObjectLoaded(new Group());
    fetches.answer(0, {});
    await new Promise(resolve => setTimeout(resolve, 20));
    note();
    fetches.answer(1, {});
    await Promise.all([first, second]);
    note();
    expect(shown.size).toBeGreaterThan(0);

    fixture.destroy();
    const disposed: unknown[] = dispose.calls.all().map(call => call.object);
    expect([...shown].filter(controller => !disposed.includes(controller))).toEqual([]);
  });
});
