import { Group, Mesh, ShaderMaterial, Texture } from 'three';
import {
  Nfs5Flare,
  nfs5FlareDepth,
  nfs5FlareDraw,
  nfs5FlareLit,
  spawnNfs5Flares,
} from '../../../../../nfs-three-lib/nfs5-track-flares';

const arrow: Nfs5Flare = {
  flags: 4,
  phase: 40,
  on_ticks: 21,
  off_ticks: 50,
  layers: [
    { image: 'GLAR', color: [1, 0.5, 0.3, 0.8], size: 1.2 },
    { image: 'GLAR', color: [1, 0.4, 0, 0.7], size: 4 },
  ],
};
const lamp: Nfs5Flare = {
  flags: 4,
  phase: 0,
  on_ticks: 0,
  off_ticks: 0,
  layers: [
    { image: 'SPIK', color: [1, 0.5, 0.3, 0.5], size: 1.5 },
    { image: 'BLUR', color: [1, 0.8, 0.2, 1], size: 0.8 },
  ],
};

describe('NFS5 track flares', () => {
  it('blinks, turns and pulls the squares towards the camera as Porsche.exe 0x451940', () => {
    // (phase + tick) % (on + off) <= on: lit for 22 of every 71 ticks
    expect([0, 31, 32, 70, 71].map(t => nfs5FlareLit(arrow, t))).toEqual([false, true, true, false, false]);
    expect(nfs5FlareLit(lamp, 12345)).toBeTrue();
    // flags 4: turned 120 x facing + 3.6 x distance degrees, always drawn
    expect(nfs5FlareDraw(4, 0.5, 10, 1.2)).toEqual({ alpha: 1, size: 1.2, turn: 96 });
    expect(nfs5FlareDraw(4, -1, 0, 1.2)!.turn).toBe(-120);
    // flags 1 / 2: by the facing, none facing away
    expect(nfs5FlareDraw(1, 0.05, 10, 1.2)).toBeNull();
    expect(nfs5FlareDraw(1, 0.5, 10, 1.2)!.alpha).toBe(0.5);
    expect(nfs5FlareDraw(2, 0.96, 10, 1.2)!.alpha).toBeCloseTo(0.2);
    expect(nfs5FlareDraw(2, 0.9, 10, 1.2)).toBeNull();
    // flags 0x20: the size by the facing, none under 1 m
    expect(nfs5FlareDraw(0x20, 0.5, 10, 4)!.size).toBe(2);
    expect(nfs5FlareDraw(0x20, 0.5, 10, 1.2)).toBeNull();
    // the depth bias: 1 / z' = 1 / z + 7.63 / d^2
    expect(nfs5FlareDepth(20, 400)).toBeCloseTo(1 / (1 / 20 + 250000 / 32768 / 400));
    expect(nfs5FlareDepth(100, 10000)).toBeLessThan(100);
  });

  it("spawns a chunk's lights as their flares' squares, by image, additive, z tested, no z writes", () => {
    const light = (name: string, flare: string) =>
      ({ name, type: 'light', flare, direction: [0, 0, 1], position: { x: 1, y: 2, z: 3 } }) as any;
    const asked: string[] = [];
    const entity = spawnNfs5Flares(
      [light('a', 'arwb'), light('b', 'lamp'), light('c', 'gone'), { name: 'sound', type: 'sound' } as any],
      { x: 0, y: 0, z: 0 },
      { arwb: arrow, lamp },
      image => {
        asked.push(image);
        return Promise.resolve(new Texture());
      },
      () => 0,
    )!;
    expect(asked.sort()).toEqual(['BLUR', 'GLAR', 'SPIK']);
    const meshes = (entity.object3D!.nativeMesh as Group).children as Mesh[];
    const squares = Object.fromEntries(meshes.map(m => [m.name.split('_').pop(), m.geometry.getIndex()!.count / 6]));
    expect(squares).toEqual({ GLAR: 2, SPIK: 1, BLUR: 1 });
    for (const mesh of meshes) {
      const material = mesh.material as ShaderMaterial;
      expect(material.depthTest).toBeTrue();
      expect(material.depthWrite).toBeFalse();
    }
    // the arrow is off at tick 0 (phase 40: 40 % 71 > 21), the lamp on
    const glar = meshes.find(m => m.name.endsWith('GLAR'))!;
    expect(glar.geometry.getAttribute('flareLit').getX(0)).toBe(0);
    const spik = meshes.find(m => m.name.endsWith('SPIK'))!;
    expect(spik.geometry.getAttribute('flareLit').getX(0)).toBe(1);
    expect(
      spawnNfs5Flares(
        [light('c', 'gone')],
        { x: 0, y: 0, z: 0 },
        {},
        () => Promise.resolve(null),
        () => 0,
      ),
    ).toBeNull();
  });
});
