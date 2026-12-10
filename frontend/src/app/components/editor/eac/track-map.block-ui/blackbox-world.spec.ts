import { MapGraphNodeType } from '@gg-web-engine/core';
import { Vector3 } from 'three';
import {
  BlackBoxSectionGraph,
  blackBoxSectionGraph,
  BlackBoxWorldLayout,
  nfsmwObjectSlot,
  nfsmwSlotMesh,
  nfsu2ObjectSlot,
  nfsu2SlotMesh,
  nfsuObjectSlot,
} from '../../../../../nfs-three-lib/blackbox-world-map-entity';
import {
  blackBoxAreaShapes,
  blackBoxBoundary,
  blackBoxHandleArea,
  BlackBoxLayoutExtra,
  blackBoxOverlays,
} from './blackbox-world';
import { TrackLayout } from './track-map-adapters';

const square = (cx: number, cy: number, half: number): [number, number][] => [
  [cx - half, cy - half],
  [cx + half, cy - half],
  [cx + half, cy + half],
  [cx - half, cy + half],
];

// three drivable sections side by side along x (A41 sees A42, A42 sees both, A43 sees A42), a props section and Z0
const LAYOUT: BlackBoxWorldLayout = {
  format_version: 4,
  game: 'nfsmw',
  always: [4],
  chunks: [
    {
      name: 'A41',
      number: 141,
      section: 1,
      position: [0, 0, 10],
      drivable: true,
      objects: 5,
      visible: [1],
      boundary: square(0, 0, 50),
    },
    {
      name: 'A42',
      number: 142,
      section: 2,
      position: [100, 0, 10],
      drivable: true,
      objects: 5,
      visible: [0, 2, 3],
      boundary: square(100, 0, 50),
    },
    {
      name: 'A43',
      number: 143,
      section: 3,
      position: [200, 0, 10],
      drivable: true,
      objects: 5,
      visible: [1],
      boundary: square(200, 0, 50),
    },
    {
      name: 'B10',
      number: 210,
      section: 4,
      position: [100, 50, 10],
      drivable: false,
      objects: 2,
      visible: [],
      boundary: null,
    },
    {
      name: 'Z0',
      number: 2600,
      section: 0,
      position: [0, 0, 2000],
      drivable: false,
      objects: 3,
      visible: [],
      boundary: null,
    },
  ],
};

const nodes = (): MapGraphNodeType[] =>
  LAYOUT.chunks.map((c, i) => ({
    path: `terrain_chunk_${i}`,
    position: { x: c.position[0], y: c.position[1], z: c.position[2] },
    loadOptions: {},
  }));

describe('Black Box world', () => {
  describe('nfsmwObjectSlot (speed.exe Scenery_CullInstance)', () => {
    const camera = new Vector3(0, 0, 0);
    const forward = new Vector3(0, 1, 0);
    const focal = 500;
    const at = (y: number) => new Vector3(0, y, 0);

    it('draws a near object at full detail', () => {
      expect(nfsmwObjectSlot(0, 5, at(20), camera, forward, focal, { triangles: 100, density: 1 })).toBe(0);
    });

    it('hides the objects of the road reflection, the run time ones and those of world detail 2', () => {
      for (const flags of [0x2, 0x10, 0x40000]) {
        expect(nfsmwObjectSlot(flags, 5, at(20), camera, forward, focal, null)).toBeNull();
      }
      expect(nfsmwObjectSlot(0x80000, 5, at(20), camera, forward, focal, null)).toBe(0);
    });

    it('draws a far object of many triangles at low detail, none below 18 pixels', () => {
      // R = 11: size = trunc(500 x 11 / (d - 11)) pixels
      const mesh = { triangles: 100, density: 1 };
      // 29 pixels: 29 / 6 < 8.7
      expect(nfsmwObjectSlot(0, 5, at(200), camera, forward, focal, mesh)).toBe(2);
      // fewer than 40 triangles: full detail as far as it is drawn
      expect(nfsmwObjectSlot(0, 5, at(200), camera, forward, focal, { triangles: 30, density: 1 })).toBe(0);
      // 14 pixels
      expect(nfsmwObjectSlot(0, 5, at(400), camera, forward, focal, mesh)).toBeNull();
      // flag 0x2000000: 10 pixels more
      expect(nfsmwObjectSlot(0x2000000, 5, at(400), camera, forward, focal, mesh)).toBe(2);
    });

    it('draws nothing behind the camera plane', () => {
      expect(nfsmwObjectSlot(0, 5, at(-100), camera, forward, focal, null)).toBeNull();
    });

    it('takes the fallback slot 1 for slots 0 and 2 without a mesh', () => {
      expect(nfsmwSlotMesh([null, 'b', null, 'z'], 0)).toBe('b');
      expect(nfsmwSlotMesh([null, 'b', null, 'z'], 2)).toBe('b');
      expect(nfsmwSlotMesh(['a', 'b', 'c', null], 3)).toBeNull();
    });
  });

  describe('nfsu2ObjectSlot (speed2.exe Scenery_CullInstance)', () => {
    const camera = new Vector3(0, 0, 0);
    const forward = new Vector3(0, 1, 0);
    const focal = 500;
    const at = (y: number) => new Vector3(0, y, 0);
    // a mesh with a box volume and a low triangle density: full detail from size 24 (size / 6 >= 4)
    const mesh = { triangles: 100, density: 0.01, volume: 1000 };

    it('draws a near object at full detail, a farther one at lower detail, none below 17 pixels', () => {
      // R = 11: size = trunc(500 x 11 / (d - 11)) pixels
      expect(nfsu2ObjectSlot(0, 5, at(100), camera, forward, focal, mesh)).toBe(0);
      // 27 pixels
      expect(nfsu2ObjectSlot(0, 5, at(211), camera, forward, focal, mesh)).toBe(0);
      // 20 pixels
      expect(nfsu2ObjectSlot(0, 5, at(280), camera, forward, focal, mesh)).toBe(1);
      // 13 pixels
      expect(nfsu2ObjectSlot(0, 5, at(430), camera, forward, focal, mesh)).toBeNull();
    });

    it('draws a mesh of fewer than 40 triangles or without a volume as its full or lower detail one', () => {
      expect(nfsu2ObjectSlot(0, 5, at(280), camera, forward, focal, { ...mesh, triangles: 30 })).toBe(0);
      expect(nfsu2ObjectSlot(0, 5, at(100), camera, forward, focal, { ...mesh, volume: 0 })).toBe(1);
      expect(nfsu2ObjectSlot(0, 5, at(100), camera, forward, focal, null)).toBe(1);
    });

    it('hides the objects of the reflections, of reverse races only and of the overrides', () => {
      for (const flags of [0x2, 0x8, 0x10]) {
        expect(nfsu2ObjectSlot(flags, 5, at(20), camera, forward, focal, mesh)).toBeNull();
      }
      expect(nfsu2ObjectSlot(0x4 | 0x40 | 0x100, 5, at(20), camera, forward, focal, mesh)).toBe(0);
      expect(nfsu2ObjectSlot(0, 5, at(-100), camera, forward, focal, mesh)).toBeNull();
    });

    it('draws no mesh for a slot without one', () => {
      expect(nfsu2SlotMesh(['a', null, 'z'], 1)).toBeNull();
      expect(nfsu2SlotMesh(['a', null, 'z'], 2)).toBe('z');
    });
  });

  describe('nfsuObjectSlot (Speed1.exe 0x445ec0)', () => {
    const camera = new Vector3(0, 0, 0);
    const forward = new Vector3(0, 1, 0);
    const focal = 500;
    const at = (y: number) => new Vector3(0, y, 0);
    const meshes = ['a', 'b', null, 'd', 'r', 'm'];
    // the least sizes of slots 0..3 (slot 2 without a mesh)
    const pixels = [60, 20, 10, 2, 0, 0];

    it('draws the first slot whose least size the object reaches, none below 2 pixels', () => {
      // R = 9: size = trunc(500 x 9 / max(d - 9, 9)) pixels
      expect(nfsuObjectSlot(0, 5, at(50), camera, forward, focal, meshes, pixels)).toBe(0);
      // 78 pixels
      expect(nfsuObjectSlot(0, 5, at(66), camera, forward, focal, meshes, pixels)).toBe(0);
      // 40 pixels
      expect(nfsuObjectSlot(0, 5, at(121), camera, forward, focal, meshes, pixels)).toBe(1);
      // 15 pixels: slot 2 has no mesh
      expect(nfsuObjectSlot(0, 5, at(309), camera, forward, focal, meshes, pixels)).toBe(3);
      // 1 pixel
      expect(nfsuObjectSlot(0, 5, at(5000), camera, forward, focal, meshes, pixels)).toBeNull();
    });

    it('draws nothing smaller than the least size of its last slot', () => {
      expect(nfsuObjectSlot(0, 5, at(121), camera, forward, focal, ['a', null, null, null], [16, 0, 0, 0])).toBe(0);
      expect(nfsuObjectSlot(0, 5, at(309), camera, forward, focal, ['a', null, null, null], [16, 0, 0, 0])).toBeNull();
    });

    it('hides the objects of the road reflection, of reverse races and the smackables', () => {
      for (const flags of [0x2, 0x8, 0x10]) {
        expect(nfsuObjectSlot(flags, 5, at(50), camera, forward, focal, meshes, pixels)).toBeNull();
      }
      expect(nfsuObjectSlot(0x4 | 0x20 | 0x40 | 0x200, 5, at(50), camera, forward, focal, meshes, pixels)).toBe(0);
      expect(nfsuObjectSlot(0, 5, at(-100), camera, forward, focal, meshes, pixels)).toBeNull();
    });
  });

  describe('blackBoxSectionGraph', () => {
    it('loads the visible list and the Z sections of the drivable section the camera is in', () => {
      const root = blackBoxSectionGraph(nodes(), LAYOUT) as BlackBoxSectionGraph;
      const all = root.nodes();
      expect(all.length).toBe(5);
      const current = root.getNearestDummy(all, { x: 205, y: 10, z: 0 }) as BlackBoxSectionGraph;
      expect(current.data.path).toBe('terrain_chunk_2');
      // A41 (100 m away) is not in its list: near enough to load with the default margin, not without one
      const loaded = [...current.walkRead(1)].map(n => n.data.path).sort();
      expect(loaded).toEqual(['terrain_chunk_0', 'terrain_chunk_1', 'terrain_chunk_2', 'terrain_chunk_4']);
      expect([...current.walkReadPreserveDepth(3)].length).toBe(2);
      const listed = blackBoxSectionGraph(nodes(), LAYOUT, 0) as BlackBoxSectionGraph;
      const own = listed.getNearestDummy(listed.nodes(), { x: 205, y: 10, z: 0 }) as BlackBoxSectionGraph;
      expect([...own.walkRead(1)].map(n => n.data.path).sort()).toEqual([
        'terrain_chunk_1',
        'terrain_chunk_2',
        'terrain_chunk_4',
      ]);
    });

    it('takes the nearest boundary outside every boundary', () => {
      const root = blackBoxSectionGraph(nodes(), LAYOUT) as BlackBoxSectionGraph;
      const current = root.getNearestDummy(root.nodes(), { x: -300, y: 0, z: 0 });
      expect(current.data.path).toBe('terrain_chunk_0');
    });
  });

  describe('adapter', () => {
    const layout: TrackLayout = {
      chunkPositions: [],
      splinePoints: [],
      isClosed: false,
      roads: [
        {
          points: [
            { x: 0, y: 0, z: 0 },
            { x: 1, y: 0, z: 0 },
          ],
          closed: false,
        },
      ],
      extra: { world: LAYOUT, objects: [], route: null } as BlackBoxLayoutExtra,
    };

    it("draws a section's boundary at its height as its area", () => {
      const outline = blackBoxBoundary(LAYOUT, 1);
      expect(outline.length).toBe(5);
      expect(outline[0]).toEqual({ x: 50, y: 10, z: -50 });
      expect(blackBoxAreaShapes({}, 1, [], layout)?.outline).toEqual(outline);
      expect(blackBoxBoundary(LAYOUT, 3)).toEqual([]);
    });

    it('selects the chunk of a section or an object', () => {
      expect(blackBoxHandleArea({}, 'section', '2', layout)).toBe(2);
      expect(
        blackBoxHandleArea({}, 'object', '488/3', layout, {
          id: '488/3',
          chunk: 1,
          position: [0, 0, 0],
          rotation: null,
          label: '',
        }),
      ).toBe(1);
    });

    it('overlays the roads and the boundaries, these switched off at first', () => {
      const overlays = blackBoxOverlays(layout);
      expect(overlays.map(o => [o.key, !!o.hidden])).toEqual([
        ['roads', false],
        ['boundaries', true],
      ]);
      expect(overlays[1].lines.length).toBe(3);
    });

    it("overlays an NFSU race's route", () => {
      const route = { points: [{ x: 0, y: 0, z: 0 }], closed: true };
      const overlays = blackBoxOverlays({
        ...layout,
        extra: { world: { ...LAYOUT, game: 'nfsu' }, objects: [], route } as BlackBoxLayoutExtra,
      });
      expect(overlays.map(o => o.key)).toEqual(['roads', 'route', 'boundaries']);
      expect(overlays[1].lines).toEqual([route]);
    });
  });
});
