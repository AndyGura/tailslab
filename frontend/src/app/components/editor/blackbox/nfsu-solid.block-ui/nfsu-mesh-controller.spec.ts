import { BufferGeometry, Mesh, MeshBasicMaterial, Scene, Texture } from 'three';
import { NfsuMeshController, nfsuGameRules, nfsuScrollOffset } from '../../../../../nfs-three-lib/nfsu-mesh-controller';
import { TextureAnimationFrames, textureAnimationFrame } from '../../../../../nfs-three-lib/texture-animation';

// textures watched for their disposal
const disposals = (textures: Texture[]) => {
  const counts = new Map<Texture, number>();
  textures.forEach(t => t.addEventListener('dispose', () => counts.set(t, (counts.get(t) || 0) + 1)));
  return () => textures.map(t => counts.get(t) || 0);
};
const settled = () => new Promise(resolve => setTimeout(resolve));

describe('NfsuMeshController', () => {
  const scroll = (type: number, speed: [number, number], step = 1, offset: [number, number] = [0, 0]) => ({
    type,
    speed,
    step,
    offset,
  });

  it('scrolls by the fraction of time x speed, in steps for type 2, fixed for type 3', () => {
    // speed 8960 / 32768 texture lengths per second
    expect(nfsuScrollOffset(scroll(1, [0.2734375, 0]), 10)).toEqual([0.734375, 0]);
    // negative speeds keep a negative fraction (truncated toward zero)
    expect(nfsuScrollOffset(scroll(1, [-0.375, 0]), 3)[0]).toBeCloseTo(-0.125, 10);
    // in steps of 2 s: at 4 s until 6 s
    expect(nfsuScrollOffset(scroll(2, [0.125, 0], 2), 5)).toEqual([0.5, 0]);
    expect(nfsuScrollOffset(scroll(2, [0.125, 0], 2), 5.9)).toEqual([0.5, 0]);
    expect(nfsuScrollOffset(scroll(3, [1, 1], 1, [-0.5, 0.25]), 7)).toEqual([-0.5, 0.25]);
  });

  it("doubles the alpha and tests it against 0xAA in NFSU's effects, keeps it and tests against 0x5f in the others", () => {
    expect(nfsuGameRules(undefined)).toEqual({ alphaFactor: 2, alphaReference: 0xaa });
    expect(nfsuGameRules('nfsu')).toEqual({ alphaFactor: 2, alphaReference: 0xaa });
    expect(nfsuGameRules('nfsu2')).toEqual({ alphaFactor: 1, alphaReference: 0x5f });
    expect(nfsuGameRules('nfsmw')).toEqual({ alphaFactor: 1, alphaReference: 0x5f });
  });

  it('shows the frame of fps x time, wrapping', () => {
    expect(textureAnimationFrame(3, 4, 0)).toBe(0);
    expect(textureAnimationFrame(3, 4, 1)).toBe(3);
    expect(textureAnimationFrame(3, 4, 1.4)).toBe(0);
    expect(textureAnimationFrame(10, 14, 2.05)).toBe(6);
  });

  it("loads an animation's frames through the world's textures, disposing the copies it made with the controller", async () => {
    const original = new Texture();
    const loaded = new Texture();
    const mesh = new Mesh(new BufferGeometry(), new MeshBasicMaterial({ map: original }));
    mesh.name = 'SIGN';
    const frameTexture = jasmine.createSpy('frameTexture').and.resolveTo(loaded);
    const controller = new NfsuMeshController(
      mesh,
      {
        format_version: 1,
        game: 'nfsu',
        objects: {
          SIGN: { effect: 'world', alpha_test: false, blend: 'none', animation: { fps: 1, frames: ['A', 'B'] } },
        },
      },
      'w/',
      { frameTexture, clock: () => 1 },
    );
    await settled();
    expect(frameTexture.calls.allArgs()).toEqual([['B']]);
    mesh.onBeforeRender({} as any, new Scene(), {} as any, mesh.geometry, mesh.material as any, null as any);
    const frame = (mesh.material as MeshBasicMaterial).map!;
    expect(frame).not.toBe(original);
    const counts = disposals([frame, original, loaded]);
    controller.dispose();
    // the copy disposed; the animated texture and the loaded frame are the world's
    expect(counts()).toEqual([1, 0, 0]);
  });
});

describe('TextureAnimationFrames', () => {
  it('disposes the copies of the frames it made, never the animated texture; a frame failing to load stays out', async () => {
    const original = new Texture();
    const loaded = new Texture();
    const frames = new TextureAnimationFrames(original, { fps: 1, frames: ['A', 'B', 'C', null] }, async name => {
      if (name === 'C') {
        throw new Error('not in the texture packs read');
      }
      return loaded;
    });
    await settled();
    expect(frames.at(0)).toBe(original);
    const copy = frames.at(1)!;
    expect(copy).not.toBe(loaded);
    expect(frames.at(2)).toBeNull();
    const counts = disposals([copy, original, loaded]);
    frames.dispose();
    expect(counts()).toEqual([1, 0, 0]);
  });

  it('makes no copy of a frame loaded after its animation was disposed', async () => {
    let resolve!: (texture: Texture) => void;
    const frames = new TextureAnimationFrames(
      new Texture(),
      { fps: 1, frames: ['A', 'B'] },
      () => new Promise<Texture>(r => (resolve = r)),
    );
    frames.dispose();
    const loaded = new Texture();
    const copied = spyOn(loaded, 'clone').and.callThrough();
    resolve(loaded);
    await settled();
    expect(copied).not.toHaveBeenCalled();
    expect(frames.at(1)).toBeNull();
  });
});
