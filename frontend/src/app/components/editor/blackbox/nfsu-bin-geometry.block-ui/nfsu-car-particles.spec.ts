import {
  BufferAttribute,
  Group,
  Mesh,
  MeshBasicMaterial,
  BoxGeometry,
  PerspectiveCamera,
  Texture,
  Vector3,
} from 'three';
import {
  NfsuCarEmitter,
  NfsuCarParticles,
  nfsuParticleLook,
  nfsuSpawnCount,
} from '../../../../../nfs-three-lib/nfsu-car-particles';
import { NfsuCarInfo, NfsuCarMeshController } from '../../../../../nfs-three-lib/nfsu-car-mesh-controller';

// XES_NOS_FlameA (Speed1.exe): backwards along the car's -X, 9 particles per exhaust and frame
const flame = (extra: Partial<NfsuCarEmitter> = {}): NfsuCarEmitter => ({
  name: 'XES_NOS_FlameA',
  texture: 'SFX_FIREB',
  blend: 'additive',
  atlas: [2, 2],
  fps: 0,
  random_frame: true,
  rate: 8,
  life: [0.04, 0.2],
  speed: [6, 6],
  owner_velocity: [1, 1],
  spread: 0,
  circle: false,
  carried: true,
  offset: [0, 0, 0],
  box: [0, 0, 0],
  gravity: 0,
  drag: 0,
  color: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 100, 200, 300, 60],
  size: [0, 0, 0, 0.35],
  axes: [0, 0, 1, 0, 1, 0, -1, 0, 0],
  position: 10,
  ...extra,
});

describe('NFSU car particles', () => {
  it('fires as many particles as the games (0x402d30, 0x509b30)', () => {
    expect(nfsuSpawnCount(8, 1)).toBe(9);
    expect(nfsuSpawnCount(3, 1)).toBe(4);
    expect(nfsuSpawnCount(5, 0.1)).toBe(1);
    const particles = new NfsuCarParticles(() => new Texture());
    const places = () => [{ position: new Vector3(-2, 0.5, 0.2) }];
    // one frame of 1/60 s: 9 per place; NFSMW's per second rate: 500 x 0.1 s
    particles.tick(1 / 60 + 1e-6, new Vector3(), [{ emitters: [flame()], places, intensity: 1 }]);
    expect(particles.count).toBe(9);
    const glow = flame({ name: 'emcar_nos_glow', per_second: true, rate: 500, life: [1, 1] });
    const other = new NfsuCarParticles(() => new Texture());
    other.tick(0.1, new Vector3(), [{ emitters: [glow], places, intensity: 1 }]);
    expect(other.count).toBe(50);
  });

  it('moves the particles along the emitter axes, the world by the car (0x403a60)', () => {
    const particles = new NfsuCarParticles(() => new Texture());
    const place = { position: new Vector3(-2, 0, 0) };
    particles.spawn(flame({ life: [1, 1] }), place, 1, new Vector3());
    // the car going at 10 m/s: a carried particle keeps its own velocity only, another one stays in the world
    particles.update(0.1, new Vector3(10, 0, 0));
    const left = new NfsuCarParticles(() => new Texture());
    left.spawn(flame({ life: [1, 1], carried: false, owner_velocity: [0, 0] }), place, 1, new Vector3());
    left.update(0.1, new Vector3(10, 0, 0));
    const x = (p: NfsuCarParticles) => (p as any).particles[0].position.x;
    expect(x(particles)).toBeCloseTo(-2.6, 5);
    expect(x(left)).toBeCloseTo(-3.6, 5);
  });

  it('uploads the quads drawn only, every particle of a texture in one mesh', () => {
    const particles = new NfsuCarParticles(() => new Texture());
    const place = { position: new Vector3(-2, 0, 0) };
    particles.spawn(flame({ life: [1, 1] }), place, 5, new Vector3());
    particles.spawn(flame({ life: [1, 1], name: 'other' }), place, 2, new Vector3());
    const camera = new PerspectiveCamera();
    camera.updateMatrixWorld();
    particles.draw(camera, new Group());
    const meshes = particles.object.children.filter(c => c.visible) as Mesh[];
    expect(meshes.length).toBe(1);
    const geometry = meshes[0].geometry;
    expect(geometry.drawRange.count).toBe(7 * 6);
    // 7 quads of 4 corners: positions, texture coordinates, colours
    expect((geometry.getAttribute('position') as BufferAttribute).updateRanges).toEqual([
      { start: 0, count: 7 * 4 * 3 },
    ]);
    expect((geometry.getAttribute('uv') as BufferAttribute).updateRanges).toEqual([{ start: 0, count: 7 * 4 * 2 }]);
    expect((geometry.getAttribute('color') as BufferAttribute).updateRanges).toEqual([{ start: 0, count: 7 * 4 * 4 }]);
  });

  it('takes the colour and size of the cubics of the age, NFSMW kills them at alpha 0', () => {
    const look = nfsuParticleLook(flame(), 0.5);
    expect(look.color).toEqual([100, 200, 255, 60]);
    expect(look.size).toBe(0.35);
    const particles = new NfsuCarParticles(() => new Texture());
    particles.spawn(
      flame({ life: [1, 1], kill_alpha: 0, color: new Array(16).fill(0) }),
      { position: new Vector3() },
      3,
      new Vector3(),
    );
    particles.update(0.01, new Vector3());
    expect(particles.count).toBe(0);
  });

  it('cracks the windows and takes off the mirrors by the damage (Speed1.exe 0x56ca60, 0x56dc30)', () => {
    const object = {
      effect: 'car',
      alpha_test: false,
      blend: 'none' as const,
      light_material: 'DEFAULT',
      envmap: 'both' as const,
    };
    const names = ['T_BASE_A__WINDOW_FRONT', 'T_KIT00_LEFT_SIDE_MIRROR_A__T_SKIN1'];
    const info: NfsuCarInfo = {
      format_version: 1,
      game: 'nfsu',
      car: 'T',
      composited_skin: false,
      objects: Object.fromEntries(names.map(name => [name, object])),
      light_materials: {},
      slots: [
        {
          slot: 'LEFT_SIDE_MIRROR',
          stock: 0,
          parts: [
            {
              name: 'STOCK',
              part: 'A',
              level: 0,
              index: 0,
              meshes: ['T_KIT00_LEFT_SIDE_MIRROR_A', null, null, null],
              hides: [],
            },
          ],
        },
      ],
      paints: [],
      default_paint: null,
      vinyls: [],
      wheels: [],
      markers: [
        { name: 'FRONT_WINDOW', mesh: 'T_BASE_A', matrix: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 1, 0, 1, 1] },
        { name: 'LEFT_SIDE_MIRROR', mesh: 'T_BASE_A', matrix: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 1, 1, 1] },
      ],
      light_textures: [],
      flares: {},
      effects: { CARFX_BREAK_WINDSHIELD: [flame({ position: 12, life: [1.5, 1.5], rate: 40 })] },
      damage_zones: [
        {
          name: 'FRONT_WINDOW',
          marker: 'FRONT_WINDOW',
          thresholds: [0.25, 0.5, 0.75],
          effect: 'CARFX_BREAK_WINDSHIELD',
          windows: { WINDOW_FRONT: ['WINDOW_FRONT', 'WINDOW_DAMAGE0', 'WINDOW_DAMAGE1', 'WINDOW_DAMAGE2'] },
        },
        {
          name: 'LEFT_SIDE_MIRROR',
          marker: 'LEFT_SIDE_MIRROR',
          thresholds: [0.25, 0.5, 0.75],
          hides: { LEFT_SIDE_MIRROR: 2 },
        },
        // no RADIATOR marker on the car: never damaged
        { name: 'RADIATOR', marker: 'RADIATOR', thresholds: [0.7, 0.85, 0.95], hides: { BODY: 1 } },
      ],
    };
    const root = new Group();
    const original = new Texture();
    const meshes = names.map(name => {
      const mesh = new Mesh(new BoxGeometry(), new MeshBasicMaterial({ map: original }));
      mesh.name = name;
      root.add(mesh);
      return mesh;
    });
    const controller = new NfsuCarMeshController(root, info);
    const map = () => (meshes[0].material as MeshBasicMaterial).map;
    controller.damage = 0.3;
    expect(map()).not.toBe(original);
    expect(meshes[1].visible).toBeTrue();
    // the windshield's burst: 1 + 40 x 0.1 shards at level 1
    expect((controller as any).particles.count).toBe(5);
    controller.damage = 0.6;
    expect(meshes[1].visible).toBeFalse();
    controller.damage = 0;
    expect(map()).toBe(original);
    expect(meshes[1].visible).toBeTrue();
    controller.dispose();
  });
});
