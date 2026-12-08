import { nfsuGameRules, nfsuScrollOffset } from '../../../../../nfs-three-lib/nfsu-mesh-controller';
import { textureAnimationFrame } from '../../../../../nfs-three-lib/texture-animation';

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
    expect(nfsuScrollOffset(scroll(2, [0.25, 0], 2), 5)).toEqual([0.5, 0]);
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
});
