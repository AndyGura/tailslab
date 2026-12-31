import { MapGraph } from '@gg-web-engine/core';
import { MeshBasicMaterial, PerspectiveCamera, Texture } from 'three';
import { BehaviorSubject } from 'rxjs';
import { TrackController } from '../../../../../nfs-three-lib/track-controller';
import { TrackMapEntity, TrackMapEntityOptions } from '../../../../../nfs-three-lib/track-map-entity';
import { TnfsTrackMapEntity } from '../../../../../nfs-three-lib/tnfs-track-map-entity';
import { Nfs6TrackMapEntity } from '../../../../../nfs-three-lib/nfs6-track-map-entity';
import { Nfs2TrackMapEntity } from '../../../../../nfs-three-lib/nfs2-track-map-entity';
import { Nfs3TrackMapEntity } from '../../../../../nfs-three-lib/nfs3-track-map-entity';
import { Nfs4TrackMapEntity } from '../../../../../nfs-three-lib/nfs4-track-map-entity';
import { Nfs5TrackMapEntity } from '../../../../../nfs-three-lib/nfs5-track-map-entity';
import {
  BlackBoxWorldMapEntity,
  NFS6_PS2_WORLD_RULES,
  NFSMW_WORLD_RULES,
  NFSU2_WORLD_RULES,
  NFSU_WORLD_RULES,
} from '../../../../../nfs-three-lib/blackbox-world-map-entity';
import {
  TrackPropKeyframe,
  TrackPropsAssets,
  TrackPropsController,
  trackPropPose,
} from '../../../../../nfs-three-lib/track-props-controller';
import { Nfs3TrackPropsController } from '../../../../../nfs-three-lib/nfs3-track-map-entity';
import { Nfs4TrackPropsController } from '../../../../../nfs-three-lib/nfs4-track-map-entity';
import { Nfs5TrackPropsController } from '../../../../../nfs-three-lib/nfs5-track-map-entity';

const node = () => ({ path: 'terrain_chunk_0', position: { x: 0, y: 0, z: 0 }, loadOptions: {} }) as any;
// NFS3 reads its texture animations from the export unless given: none here
const options = (): TrackMapEntityOptions => ({ source: {} as any, texturesPath: null, textureAnimations: undefined });

// every game's track entity of an empty track
const ENTITIES: [string, () => TrackMapEntity][] = [
  ['generic', () => new TrackMapEntity(new MapGraph(node()), options())],
  ['TNFS', () => new TnfsTrackMapEntity(new MapGraph(node()), options())],
  ['NFS2', () => new Nfs2TrackMapEntity(new MapGraph(node()), options())],
  [
    'NFS3',
    () => new Nfs3TrackMapEntity(new MapGraph(node()), { ...options(), textureAnimations: Promise.resolve({}) }),
  ],
  ['NFS4', () => new Nfs4TrackMapEntity(new MapGraph(node()), options())],
  ['NFS5', () => new Nfs5TrackMapEntity(new MapGraph(node()), options())],
  ['NFS HP2 PC', () => new Nfs6TrackMapEntity(new MapGraph(node()), options())],
  ['NFSU world', () => new BlackBoxWorldMapEntity(new MapGraph(node()), options(), NFSU_WORLD_RULES)],
  ['NFSU2 world', () => new BlackBoxWorldMapEntity(new MapGraph(node()), options(), NFSU2_WORLD_RULES)],
  ['NFSMW world', () => new BlackBoxWorldMapEntity(new MapGraph(node()), options(), NFSMW_WORLD_RULES)],
  ['NFS HP2 PS2', () => new BlackBoxWorldMapEntity(new MapGraph(node()), options(), NFS6_PS2_WORLD_RULES)],
];

describe('TrackController', () => {
  for (const [game, create] of ENTITIES) {
    it(`${game}: is driven as every track, the features it lacks as no-ops`, () => {
      const track: TrackController = create();
      expect(track.raceTime).toBe(0);
      expect(track.timeScale).toBe(1);
      track.raceTime = 12.5;
      track.timeScale = 0;
      expect([track.raceTime, track.timeScale]).toEqual([12.5, 0]);
      track.raceDirection = 'backward';
      expect(track.raceDirection).toBe('backward');
      track.startStage = 2;
      expect(track.startStage).toBe(2);
      expect(() => {
        track.sceneLighting = { direction: [0, 0, 1], color: [1, 1, 1] };
        track.updateView(new PerspectiveCamera(), 600);
      }).not.toThrow();
      expect(track.sceneLighting?.direction).toEqual([0, 0, 1]);
      expect(track.lights()).toEqual([]);
      expect(track.sounds()).toEqual([]);
      // the drawing choices known before a world's layout is read (a Black Box world's sky, flares and scenery groups
      // come with it): NFSMW's fog, environment map, wind sway and detail settings, NFSU's and NFSU2's road reflection and
      // environment map, NFS HP2 PS2's road specular and environment map, the NFS2 sky and fog, the NFS3 and NFS4 sky,
      // fog and glows, the NFS5 sky, fog and flares, NFS HP2 PC's sky, fog and track detail, each environment effect
      // switchable off
      const keys: { [game: string]: string[] } = {
        NFS2: ['sky', 'fog'],
        'NFSMW world': ['fog', 'environment', 'wind', 'world_detail', 'shadow_detail'],
        'NFS HP2 PS2': ['ps2Specular', 'ps2Environment', 'view_mode'],
        'NFSU world': ['reflection', 'environment'],
        'NFSU2 world': ['reflection', 'environment'],
        NFS3: ['sky', 'fog', 'glows'],
        NFS4: ['sky', 'fog', 'glows'],
        NFS5: ['sky', 'fog', 'flares'],
        'NFS HP2 PC': ['sky', 'fog', 'detail'],
      };
      const options = track.sceneOptions();
      expect(options.map(o => o.key)).toEqual(keys[game] ?? []);
      // the environment effects: on as the game, off on a switch
      for (const option of options.filter(o => o.choices.some(c => c.value === 'off'))) {
        expect(option.value).toBe('on');
        track.setSceneOption(option.key, 'off');
        expect(track.sceneOptions().find(o => o.key === option.key)!.value).toBe('off');
      }
      expect(() => track.setSceneOption('sky', 'night')).not.toThrow();
      expect(() => track.dispose()).not.toThrow();
    });
  }

  it("drives the race direction and start stage the host gives the entity's options", () => {
    const raceDirection$ = new BehaviorSubject('forward');
    const startStage$ = new BehaviorSubject(0);
    const track = new Nfs4TrackMapEntity(new MapGraph(node()), { ...options(), raceDirection$, startStage$ });
    track.raceDirection = 'backward';
    track.startStage = 3;
    expect([raceDirection$.value, startStage$.value]).toEqual(['backward', 3]);
  });

  it('lists the light and sound dummies of the loaded chunks', () => {
    const chunk = node();
    const track = new Nfs3TrackMapEntity(new MapGraph(chunk), { ...options(), textureAnimations: Promise.resolve({}) });
    (track as any).dummies.set(chunk, [
      { name: 'light_7', position: { x: 1, y: 2, z: 3 }, type: 'light', color: '#ffffff' },
      { name: 'prop_0', position: { x: 0, y: 0, z: 0 }, type: 'model' },
    ]);
    expect(track.lights()).toEqual([{ position: { x: 1, y: 2, z: 3 }, ref: 'light_7' }]);
    expect(track.sounds()).toEqual([]);
  });
});

describe('TrackMapEntity', () => {
  it('loads again only the failed chunks the camera loads, forgetting those it left behind', async () => {
    const chunks = [0, 1, 2, 3].map(i => ({
      path: `terrain_chunk_${i}`,
      position: { x: i * 100, y: 0, z: 0 },
      loadOptions: {},
    }));
    const graph = MapGraph.fromMapArray(chunks);
    const track = new TrackMapEntity(graph, { ...options(), loadDepth: 1 });
    const t = track as any;
    const build = spyOn(t, 'buildChunk').and.rejectWith(new Error('not written'));
    spyOn(console, 'warn');
    await t.loadChunk(chunks[0]);
    await t.loadChunk(chunks[3]);
    // the camera at the first chunk: the second one loaded with it, the last one far behind
    t._nearestDummy$.next(graph.nodes().find(n => n.data === chunks[0]));
    build.calls.reset();
    await track.retryFailedChunks();
    expect(build.calls.allArgs().map(([chunk]: any[]) => chunk.path)).toEqual(['terrain_chunk_0']);
    build.calls.reset();
    await track.retryFailedChunks();
    expect(build.calls.allArgs().map(([chunk]: any[]) => chunk.path)).toEqual(['terrain_chunk_0']);
    track.dispose();
  });

  it('disposes its terrain materials, their textures, the placeholders and the animation frames', async () => {
    const track = new TrackMapEntity(new MapGraph(node()), { ...options(), texturesPath: 't' });
    const t = track as any;
    const textures: { [path: string]: Texture } = {};
    spyOn(track.textureLoader, 'loadAsync').and.callFake((async (path: string) => {
      if (path.includes('MISSING')) {
        throw new Error('not exported');
      }
      return (textures[path] ||= new Texture());
    }) as any);
    spyOn(console, 'warn');
    const disposed = new Map<Texture, number>();
    const watch = (texture: Texture) =>
      texture.addEventListener('dispose', () => disposed.set(texture, (disposed.get(texture) || 0) + 1));
    const plain = track.getTerrainMaterial('ROAD') as MeshBasicMaterial;
    const shaded = track.getTerrainMaterial('ROAD', true) as MeshBasicMaterial;
    const missing = track.getTerrainMaterial('MISSING') as MeshBasicMaterial;
    const materials = [plain, shaded, missing];
    materials.forEach(m => spyOn(m, 'dispose'));
    await new Promise(resolve => setTimeout(resolve));
    // ROAD animated: its second frame a copy of ROAD2 with ROAD's settings
    t.textureAnimations = { ROAD: { fps: 1, frames: ['ROAD', 'ROAD2'] } };
    t.animateTextures(0);
    await new Promise(resolve => setTimeout(resolve));
    t.animateTextures(1);
    const frame = plain.map!;
    expect(frame).not.toBe(textures['t/ROAD.png']);
    // ROAD's texture, the placeholder, its terrain copy MISSING draws, the frame
    const owned = [textures['t/ROAD.png'], textures['assets/placeholder_texture.png'], missing.map!, frame];
    owned.forEach(watch);

    track.dispose();
    await new Promise(resolve => setTimeout(resolve));
    expect(materials.map(m => (m.dispose as jasmine.Spy).calls.count())).toEqual([1, 1, 1]);
    expect(owned.map(texture => disposed.get(texture) || 0)).toEqual([1, 1, 1, 1]);
  });
});

// keyframes turning about z by the given degrees
const turns = (...degrees: number[]): TrackPropKeyframe[] =>
  degrees.map(d => ({
    position: { x: d, y: 0, z: 0 },
    rotation: { x: 0, y: 0, z: Math.sin((d * Math.PI) / 360), w: Math.cos((d * Math.PI) / 360) },
  }));
const degreesOf = (pose: TrackPropKeyframe) => (2 * Math.atan2(pose.rotation.z, pose.rotation.w) * 180) / Math.PI;

describe('trackPropPose', () => {
  it('plays n - 1 intervals, the last keyframe ending the last one, then jumps to the first as the games', () => {
    // a windmill turning 0..180 degrees in 3 intervals of 1 s (NFS2's TR08: 4 keyframes, the last a half turn on)
    const frames = turns(0, 60, 120, 180);
    expect(degreesOf(trackPropPose(frames, 1, 0.5))).toBeCloseTo(30);
    expect(degreesOf(trackPropPose(frames, 1, 2.5))).toBeCloseTo(150);
    // never between the last keyframe and the first (the old playing turned the blades back there)
    expect(degreesOf(trackPropPose(frames, 1, 2.999))).toBeCloseTo(179.94, 1);
    expect(degreesOf(trackPropPose(frames, 1, 3))).toBeCloseTo(0);
    expect(trackPropPose(frames, 1, 3.5).position.x).toBeCloseTo(30);
  });

  it('blends the components of the positions and quaternions, as the games', () => {
    const frames = turns(0, 90, 0);
    const pose = trackPropPose(frames, 2, 1);
    expect(pose.position.x).toBeCloseTo(45);
    expect(degreesOf(pose)).toBeCloseTo(45);
    expect(Math.hypot(pose.rotation.x, pose.rotation.y, pose.rotation.z, pose.rotation.w)).toBeCloseTo(1);
  });

  it('holds a prop of one keyframe', () => {
    const [frame] = turns(30);
    expect(trackPropPose([frame], 1, 5)).toBe(frame);
  });
});

describe('track light glow textures', () => {
  // a chunk's light as NFS3 / NFS4 / NFS5 give it (NFS5: by its flare.dat record)
  const light = (n: number) =>
    ({
      name: `light_${n}`,
      type: 'light',
      position: { x: n, y: 0, z: 0 },
      rotation: { x: 0, y: 0, z: 0, w: 1 },
      color: '#ff8000',
      alpha: 1,
      size: 4,
      flare: 'F',
    }) as any;
  const FLARE = {
    flags: 0,
    phase: 0,
    on_ticks: 1,
    off_ticks: 0,
    layers: [{ image: 'glow', color: [1, 1, 1, 1], size: 1 }],
  };
  const CONTROLLERS: [string, (assets: TrackPropsAssets) => TrackPropsController, string[]][] = [
    ['NFS3', assets => new Nfs3TrackPropsController(assets, 'props', 'g/', () => 0), ['g/glw0.png', 'g/glw3.png']],
    [
      'NFS4',
      assets =>
        new Nfs4TrackPropsController(
          assets,
          'props',
          'g/',
          () => 0,
          () => 0,
        ),
      ['g/glw0.png', 'g/glw3.png'],
    ],
    [
      'NFS5',
      assets => {
        const controller = new Nfs5TrackPropsController(assets, 'e/', () => 0);
        (controller as any).flares = Promise.resolve({ F: FLARE });
        return controller;
      },
      ['e/flares/glow.png'],
    ],
  ];

  for (const [game, create, images] of CONTROLLERS) {
    it(`${game}: loads each image once for every chunk, disposed with the controller`, async () => {
      const textures: Texture[] = [];
      const assets = {
        loadModel: async () => null,
        loadTexture: jasmine.createSpy('loadTexture').and.callFake(async () => {
          const texture = new Texture();
          spyOn(texture, 'dispose');
          textures.push(texture);
          return texture;
        }),
        getTerrainMaterial: () => null,
      } as unknown as TrackPropsAssets;
      const controller = create(assets);
      await controller.spawnChunkProps([light(0)], { x: 0, y: 0, z: 0 });
      await controller.spawnChunkProps([light(1)], { x: 10, y: 0, z: 0 });
      expect((assets.loadTexture as jasmine.Spy).calls.allArgs().map(a => a[0])).toEqual(images);
      controller.dispose();
      // disposed once loaded
      await Promise.resolve();
      expect(textures.map(t => (t.dispose as jasmine.Spy).calls.count())).toEqual(images.map(() => 1));
    });
  }
});

describe('TrackPropsController', () => {
  class Probe extends TrackPropsController {
    time(elapsed: number) {
      return this.animationTime(elapsed);
    }
  }

  it("animates at the track's race time, else at the prop's time since it was spawned", () => {
    const assets = { loadModel: async () => null, loadTexture: async () => null } as unknown as TrackPropsAssets;
    expect(new Probe(assets, '').time(1500)).toBe(1.5);
    expect(new Probe({ ...assets, animationTime: () => 42 }, '').time(1500)).toBe(42);
  });
});
