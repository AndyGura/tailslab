import { Object3D, Texture, TextureLoader } from 'three';
import { EaglModelBlockUiComponent } from './eagl-model.block-ui.component';
import { modelComponentFixture } from '../../common/model-editor/model-editor.component.spec';
import { NFS6_DEFAULT_LOCATION, Nfs6CarLighting } from '../../../../../nfs-three-lib/nfs6-car-mesh-controller';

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

  it("loads the export's environment map and glow images again with each export, the ones before disposed", async () => {
    const lighting: Nfs6CarLighting = {
      locations: [{ ...NFS6_DEFAULT_LOCATION, environment_map: 'textures/parkland.png' }],
      light_glows: [
        {
          shape: '0002',
          texture: 'textures/glows/0002.png',
          size: [1, 1],
          color: [0, 0, 255, 128],
          flash_frequency: 0,
        },
      ],
    };
    spyOn(window, 'fetch').and.callFake(
      async (url: any) => new Response(JSON.stringify(String(url).includes('/lighting.json') ? lighting : [])),
    );
    const loaded: { url: string; texture: Texture<HTMLImageElement> }[] = [];
    spyOn(TextureLoader.prototype, 'load').and.callFake((url: string) => {
      const texture = new Texture<HTMLImageElement>();
      loaded.push({ url, texture });
      return texture;
    });
    const fixture = modelComponentFixture(EaglModelBlockUiComponent);
    const component = fixture.componentInstance;
    // a car: the export of Cars/common.fsh's images written again under the same names
    component.preview.files = ['/out/car/skins.json', '/out/car/lighting.json'];

    await component.onObjectLoaded(new Object3D());
    const first = [...loaded];
    expect(first.map(x => x.url.replace(/\?.*/, ''))).toEqual([
      '/out/car/textures/parkland.png',
      '/out/car/textures/glows/0002.png',
    ]);
    const disposed = first.map(x => spyOn(x.texture, 'dispose').and.callThrough());

    await component.onObjectLoaded(new Object3D());
    expect(loaded.length).toBe(4);
    // fetched again past the browser's copy
    expect(loaded[2].url).not.toBe(first[0].url);
    disposed.forEach(dispose => expect(dispose).toHaveBeenCalled());
    fixture.destroy();
  });
});
