import { Texture } from 'three';

/**
 * A Black Box animated texture (`TextureAnimPack` of NFSU and NFS HP2 PS2), as TailsLab's exports write it (NFSU
 * model.json `objects`, NFS HP2 PS2 car.json / model.json / textures.json `textures`): frames per second and the
 * exported textures of its frames from the animated texture on (null: a frame no texture pack holds)
 */
export type TextureAnimation = { fps: number; frames: (string | null)[] };

/**
 * The frame of an animated texture the games show at `time` seconds: trunc(fps x time) % frames (NFS HP2 PS2
 * UpdateTextureAnimations SLUS_203.62 0x1abd80, NFSU Speed1.exe 0x545ea0)
 */
export const textureAnimationFrame = (fps: number, frames: number, time: number): number =>
  frames > 0 ? Math.trunc(fps * time) % frames : 0;

/**
 * The textures of an animation's frames: frame 0 the animated texture itself (`original`), the others copies of the
 * textures `load` gives (an exported texture's name) with its settings, disposed with the animation (`dispose`; the
 * animated texture and the loaded ones are the caller's). `at(time)`: the texture to draw at `time` seconds (null while
 * that frame is loading, failed to load or none holds it: keep the one drawn)
 */
export class TextureAnimationFrames {
  private readonly frames: (Texture | null)[];
  private disposed = false;

  constructor(
    original: Texture,
    readonly animation: TextureAnimation,
    load: (name: string) => Promise<Texture>,
  ) {
    this.frames = animation.frames.map((_, i) => (i === 0 ? original : null));
    animation.frames.forEach((name, i) => {
      if (i === 0 || !name) {
        return;
      }
      load(name)
        .then(loaded => {
          if (this.disposed) {
            return;
          }
          const texture = loaded.clone();
          texture.colorSpace = original.colorSpace;
          texture.wrapS = original.wrapS;
          texture.wrapT = original.wrapT;
          texture.flipY = original.flipY;
          texture.anisotropy = original.anisotropy;
          texture.magFilter = original.magFilter;
          texture.minFilter = original.minFilter;
          texture.needsUpdate = true;
          this.frames[i] = texture;
        })
        .catch(err => console.warn(`Could not load the animation frame ${name}`, err));
    });
  }

  dispose() {
    this.disposed = true;
    this.frames.forEach((texture, i) => i > 0 && texture?.dispose());
    this.frames.fill(null, 1);
  }

  at(time: number): Texture | null {
    return this.frames[textureAnimationFrame(this.animation.fps, this.frames.length, time)];
  }
}
