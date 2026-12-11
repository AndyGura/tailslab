import { Group, Mesh, ShaderMaterial, Texture } from 'three';
import {
  NFS3_TRACK_GLOW_SPRITES,
  NFS4_TRACK_GLOW_SPRITES,
  spawnTrackLightGlows,
  trackGlowCorners,
} from '../../../../../nfs-three-lib/track-light-glows';

const light = {
  name: 'light_0_0',
  type: 'light',
  position: { x: 0, y: 0, z: 0 },
  rotation: { x: 0, y: 0, z: 0, w: 1 },
  color: '#ff8000',
  alpha: 1,
  size: 4,
} as any;

describe('track light glows', () => {
  it('makes the two squares of nfs3.exe 0x491190 / nfs4.exe 0x4e1f10 on the screen', () => {
    const [glw0, glw3] = NFS4_TRACK_GLOW_SPRITES;
    // straight ahead at 10: glw0 of half diagonal 0.025 x size focal lengths, glw3 0.2625 x size / z, not turned:
    // v0 below the centre (the screen's y is down), v1 right
    const near = trackGlowCorners(glw0, 0, 0, 10, 4)!;
    expect(near[0][0]).toBeCloseTo(0);
    expect(near[0][1]).toBeCloseTo(0.1);
    expect(near[1][0]).toBeCloseTo(0.1);
    expect(near[1][1]).toBeCloseTo(0);
    const far = trackGlowCorners(glw0, 0, 0, 200, 4)!;
    expect(far[0][1]).toBeCloseTo(0.1);
    expect(trackGlowCorners(glw3, 0, 0, 10, 4)![0][1]).toBeCloseTo((1.05 * 0.25 * 4) / 10);
    expect(trackGlowCorners(glw3, 0, 0, 200, 4)![0][1]).toBeCloseTo((1.05 * 0.25 * 4) / 200);
    // NFS4: glw0 turned -(x / z + y / z) / 8 turns, glw3 the other way; NFS3 both (x / z + 1) / 4 turns
    const turned = trackGlowCorners(glw0, 2, 0, 10, 4)!;
    expect(Math.atan2(-turned[0][0], turned[0][1]) / (2 * Math.PI)).toBeCloseTo(-0.025);
    const other = trackGlowCorners(glw3, 2, 0, 10, 4)!;
    expect(Math.atan2(-other[0][0], other[0][1]) / (2 * Math.PI)).toBeCloseTo(0.025);
    const nfs3 = trackGlowCorners(NFS3_TRACK_GLOW_SPRITES[0], 2, 0, 10, 4)!;
    expect(Math.atan2(-nfs3[0][0], nfs3[0][1]) / (2 * Math.PI)).toBeCloseTo(0.3);
    // drawn from 1 to 256 file units only
    expect(trackGlowCorners(glw0, 0, 0, 0.5, 4)).toBeNull();
    expect(trackGlowCorners(glw0, 0, 0, 300, 4)).toBeNull();
    expect(glw0.faded).toBeTrue();
    expect(glw3.faded).toBeFalse();
    expect(NFS3_TRACK_GLOW_SPRITES.map(s => s.image)).toEqual(['glw0', 'glw3']);
  });

  it('draws every glow with one round glow until its image is loaded', () => {
    const spawn = () =>
      spawnTrackLightGlows([light], { x: 0, y: 0, z: 0 }, () => new Promise<Texture | null>(() => {}), {
        ticksPerSecond: 64,
        unitScale: 1,
        sprites: NFS3_TRACK_GLOW_SPRITES,
      })!;
    const maps = [spawn(), spawn()].flatMap(entity =>
      (entity.object3D!.nativeMesh as Group).children.map(
        m => ((m as Mesh).material as ShaderMaterial).uniforms['map'].value,
      ),
    );
    expect(maps.length).toBe(4);
    expect(new Set(maps).size).toBe(1);
  });

  it("spawns a chunk's lights as the two squares, additive, z tested, without z writes", () => {
    const asked: string[] = [];
    const entity = spawnTrackLightGlows(
      [light, { name: 'prop', type: 'model', position: { x: 0, y: 0, z: 0 } } as any],
      { x: 1, y: 2, z: 3 },
      image => {
        asked.push(image);
        return Promise.resolve(new Texture());
      },
      { ticksPerSecond: 64, unitScale: 1.3, sprites: NFS4_TRACK_GLOW_SPRITES },
    )!;
    expect(asked).toEqual(['glw0', 'glw3']);
    const group = entity.object3D!.nativeMesh as Group;
    const meshes = group.children as Mesh[];
    expect(meshes.length).toBe(2);
    for (const mesh of meshes) {
      const material = mesh.material as ShaderMaterial;
      expect(material.depthTest).toBeTrue();
      expect(material.depthWrite).toBeFalse();
      expect(material.uniforms['unitScale'].value).toBe(1.3);
      // one square per light
      expect(mesh.geometry.getIndex()!.count).toBe(6);
    }
    expect((meshes[0].material as ShaderMaterial).uniforms['screenSize'].value).toBe(0.025);
    expect((meshes[1].material as ShaderMaterial).uniforms['worldSize'].value).toBeCloseTo(0.2625);
    expect(
      spawnTrackLightGlows([], { x: 0, y: 0, z: 0 }, () => Promise.resolve(null), {
        ticksPerSecond: 64,
        unitScale: 1,
        sprites: NFS3_TRACK_GLOW_SPRITES,
      }),
    ).toBeNull();
  });
});
