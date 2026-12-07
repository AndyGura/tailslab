import { Object3D } from 'three';
import { EaglModelBlockUiComponent } from './eagl-model.block-ui.component';

describe('EaglModelBlockUiComponent', () => {
  it('names the part of a mesh by its mesh index, as the handles of the model', () => {
    const part = (name: string) =>
      EaglModelBlockUiComponent.prototype.meshPartFunc(Object.assign(new Object3D(), { name }));
    expect(part('mesh_12_0001')).toBe('12');
    expect(part('mesh_3_untextured')).toBe('3');
    // a car's "<lod>_<index>_<geometry>"
    expect(part('mp_7_ALPHA_OPAQUE_LOD_WHEEL_FRShape')).toBe('7');
    expect(part('skybox')).toBeNull();
  });
});
