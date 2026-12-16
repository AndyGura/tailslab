import { ComponentFixture } from '@angular/core/testing';
import { GeoGeometryBlockUiComponent } from './geo-geometry.block-ui.component';
import { Nfs2CarMeshController } from '../../../../../nfs-three-lib/nfs2-car-mesh-controller';
import { modelComponentFixture } from '../../common/model-editor/model-editor.component.spec';
import { EditorControl } from '../../common/model-editor/model-editor.types';
import { carMesh } from './nfs2-car-mesh-controller.spec';
import { Mesh } from 'three';

describe('GeoGeometryBlockUiComponent', () => {
  let fixture: ComponentFixture<GeoGeometryBlockUiComponent>;
  let component: GeoGeometryBlockUiComponent;

  // a preview control set as the user does
  const change = (label: string, value: unknown) => {
    const control: EditorControl = component.customControls.flatMap(g => g.controls).find(c => c.label === label)!;
    (control as { change: (value: unknown) => void }).change(value);
  };

  beforeEach(() => {
    fixture = modelComponentFixture(GeoGeometryBlockUiComponent);
    component = fixture.componentInstance;
    // a car: polygons in a high poly part
    component.resourceData = { parts: [{ polygons: [{ texture_name: 'b000', mapping: { num_frames: 1 } }] }] } as any;
    component.preview.texturesPath = 'assets';
  });

  it('should dispose the car controller of the model shown before and of the model shown when destroyed', async () => {
    const dispose = spyOn(Nfs2CarMeshController.prototype, 'dispose').and.callThrough();
    await component.onObjectLoaded(carMesh());
    await component.onObjectLoaded(carMesh());
    expect(dispose).toHaveBeenCalledTimes(1);

    fixture.destroy();
    expect(dispose).toHaveBeenCalledTimes(2);
  });

  it("should update only the shown car's controller and drop the paint picked once its model is loaded again", async () => {
    const updated: unknown[] = [];
    spyOn(Nfs2CarMeshController.prototype, 'update').and.callFake(function (this: unknown) {
      updated.push(this);
    });
    const painted = spyOnProperty(Nfs2CarMeshController.prototype, 'color', 'set').and.callThrough();
    await component.onObjectLoaded(carMesh());
    const first = (component as any).meshController;
    // the wheels turning: the controller's update every frame
    await new Promise(resolve => setTimeout(resolve, 50));
    expect(updated).toContain(first);
    change('Wheel speed', 0.5);
    change('Car color', 0xff0000);
    await component.onObjectLoaded(carMesh());
    const shown = (component as any).meshController;

    updated.length = 0;
    await new Promise(resolve => setTimeout(resolve, 100));
    expect(updated.length).toBeGreaterThan(0);
    expect(updated.every(controller => controller === shown)).toBeTrue();
    expect(painted).not.toHaveBeenCalled();

    fixture.destroy();
    updated.length = 0;
    await new Promise(resolve => setTimeout(resolve, 50));
    expect(updated).toEqual([]);
  });

  it("should tell the part of an exported mesh as the handles' parts name it: its index in the parts", () => {
    const named = (name: string) => Object.assign(new Mesh(), { name });
    expect(
      ['part_hp_3_b000', 'part_mp_1_b000', 'part_lp_0_b000', 'part_res_2_b000', 'glass'].map(name =>
        component.meshPartFunc(named(name)),
      ),
    ).toEqual(['3', '21', '23', '28', null]);
  });
});
