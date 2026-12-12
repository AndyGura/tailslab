import { ThreeLoader } from '@gg-web-engine/three';
import { NoColorSpace, Texture } from 'three';

// the image files `AssetTextureLoader.query` is added to (as `textureQueryManager`)
const IMAGE_URL = /\.(png|jpe?g|bmp|tga)$/i;

/**
 * The images of an export, decoded by the engine's `ThreeLoader.loadTexture` and given as three's `TextureLoader`
 * gives them: flipped (`flipY`), without a colour space (the caller sets the one it draws the texture with). `query`
 * is added to an image's URL (`TrackMapEntityOptions.assetQuery`: an image written again is loaded again).
 */
export class AssetTextureLoader {
  private readonly loader = new ThreeLoader();

  constructor(public query = '') {}

  async loadAsync(url: string): Promise<Texture> {
    const texture = await this.loader.loadTexture(IMAGE_URL.test(url) ? url + this.query : url);
    texture.colorSpace = NoColorSpace;
    return texture;
  }

  /** A texture at once, its image set when loaded (as `TextureLoader.load`): its settings can be made before */
  load(url: string, onLoad?: (texture: Texture) => void, onError?: (error: unknown) => void): Texture {
    const texture = new Texture();
    this.loadAsync(url).then(
      loaded => {
        texture.image = loaded.image;
        texture.needsUpdate = true;
        onLoad?.(texture);
      },
      error => onError?.(error),
    );
    return texture;
  }
}
