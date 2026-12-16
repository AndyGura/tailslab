import { ComponentFixture } from '@angular/core/testing';
import { Object3D } from 'three';
import { OripGeometryBlockUiComponent } from './orip-geometry.block-ui.component';
import { TnfsCarMeshController } from '../../../../../nfs-three-lib/tnfs-car-mesh-controller';
import { heldFetches, modelComponentFixture } from '../../common/model-editor/model-editor.component.spec';

describe('OripGeometryBlockUiComponent', () => {
  let fixture: ComponentFixture<OripGeometryBlockUiComponent>;
  let component: OripGeometryBlockUiComponent;

  // the controller of the model shown
  const shownController = () => (component as any).meshController as TnfsCarMeshController | null;

  beforeEach(() => {
    fixture = modelComponentFixture(OripGeometryBlockUiComponent);
    component = fixture.componentInstance;
    // a car (an ORIP of a CFM), its export with no car_colors.json
    component.resourceId = 'LDIABL.CFM__children/0';
    component.preview.paths$.next(['/out/LDIABL.CFM/children/0.obj', '/out/LDIABL.CFM/children/0.mtl']);
  });

  it('should keep the controller of the model loaded last when an earlier load ends after it', async () => {
    const fetches = heldFetches();
    const dispose = spyOn(TnfsCarMeshController.prototype, 'dispose').and.callThrough();
    const first = component.onObjectLoaded(new Object3D());
    const second = component.onObjectLoaded(new Object3D());
    fetches.answer(1, null, 404);
    await second;
    const shown = shownController();
    expect(shown).toBeTruthy();

    fetches.answer(0, null, 404);
    await first;
    expect(dispose).not.toHaveBeenCalled();
    expect(shownController()).toBe(shown);

    fixture.destroy();
    expect(dispose.calls.all().map(call => call.object as unknown)).toEqual([shown]);
  });

  it('should make no controller for a model whose load ends after it is destroyed', async () => {
    const fetches = heldFetches();
    const update = spyOn(TnfsCarMeshController.prototype, 'update');
    const loading = component.onObjectLoaded(new Object3D());
    fixture.destroy();
    fetches.answer(0, null, 404);
    await loading;
    expect(shownController()).toBeNull();

    // the tyres' frames, updated 60 times a second while a controller is shown
    await new Promise(resolve => setTimeout(resolve, 100));
    expect(update).not.toHaveBeenCalled();
  });
});
