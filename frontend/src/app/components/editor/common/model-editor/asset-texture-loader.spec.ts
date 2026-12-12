import { ThreeLoader } from '@gg-web-engine/three';
import { NoColorSpace, SRGBColorSpace, Texture } from 'three';
import { AssetTextureLoader } from '../../../../../nfs-three-lib/asset-texture-loader';

describe('AssetTextureLoader', () => {
  it('loads through the engine, the query added to images only, with no colour space', async () => {
    const decoded = new Texture({ width: 2, height: 2 } as any);
    decoded.colorSpace = SRGBColorSpace;
    const loadTexture = spyOn(ThreeLoader.prototype, 'loadTexture').and.resolveTo(decoded);
    const loader = new AssetTextureLoader('?t=3');

    const texture = await loader.loadAsync('out/textures/ROAD.png');
    await loader.loadAsync('out/car.json');

    expect(loadTexture.calls.allArgs().map(args => args[0])).toEqual(['out/textures/ROAD.png?t=3', 'out/car.json']);
    expect(texture).toBe(decoded);
    expect(texture.colorSpace).toBe(NoColorSpace);
    expect(texture.flipY).toBeTrue();
  });

  it('gives a texture at once, which keeps its settings and gets the image when loaded', async () => {
    const image = { width: 4, height: 4 };
    spyOn(ThreeLoader.prototype, 'loadTexture').and.resolveTo(new Texture(image as any));
    const onLoad = jasmine.createSpy('onLoad');

    const texture = new AssetTextureLoader().load('a.png', onLoad);
    texture.flipY = false;
    expect(texture.image).toBeNull();
    await new Promise(resolve => setTimeout(resolve));

    expect(texture.image).toBe(image);
    expect(texture.flipY).toBeFalse();
    expect(texture.version).toBeGreaterThan(0);
    expect(onLoad).toHaveBeenCalledOnceWith(texture);
  });

  it('tells a failed load to onError, not as an unhandled rejection', async () => {
    spyOn(ThreeLoader.prototype, 'loadTexture').and.rejectWith(new Error('404'));
    const onError = jasmine.createSpy('onError');

    const texture = new AssetTextureLoader().load('missing.png', undefined, onError);
    await new Promise(resolve => setTimeout(resolve));

    expect(onError).toHaveBeenCalledTimes(1);
    expect(texture.image).toBeNull();
  });
});
