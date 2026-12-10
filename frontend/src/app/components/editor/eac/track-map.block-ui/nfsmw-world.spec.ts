import { MapGraphNodeType } from '@gg-web-engine/core';
import { Vector3 } from 'three';
import {
  NfsmwSectionGraph,
  nfsmwObjectSlot,
  nfsmwSectionGraph,
  nfsmwSlotMesh,
  NfsmwWorldLayout,
} from '../../../../../nfs-three-lib/nfsmw-world-map-entity';
import { nfsmwAreaShapes, nfsmwBoundary, nfsmwHandleArea, NfsmwLayoutExtra, nfsmwOverlays } from './nfsmw-world';
import { TrackLayout } from './track-map-adapters';

const square = (cx: number, cy: number, half: number): [number, number][] => [
  [cx - half, cy - half],
  [cx + half, cy - half],
  [cx + half, cy + half],
  [cx - half, cy + half],
];

// three drivable sections side by side along x (A41 sees A42, A42 sees both, A43 sees A42), a props section and Z0
const LAYOUT: NfsmwWorldLayout = {
  format_version: 1,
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

describe('NFSMW world', () => {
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

  describe('nfsmwSectionGraph', () => {
    it('loads the visible list and the Z sections of the drivable section the camera is in', () => {
      const root = nfsmwSectionGraph(nodes(), LAYOUT) as NfsmwSectionGraph;
      const all = root.nodes();
      expect(all.length).toBe(5);
      const current = root.getNearestDummy(all, { x: 205, y: 10, z: 0 }) as NfsmwSectionGraph;
      expect(current.data.path).toBe('terrain_chunk_2');
      const loaded = [...current.walkRead(1)].map(n => n.data.path).sort();
      expect(loaded).toEqual(['terrain_chunk_1', 'terrain_chunk_2', 'terrain_chunk_4']);
      expect([...current.walkReadPreserveDepth(3)].length).toBe(2);
    });

    it('takes the nearest boundary outside every boundary', () => {
      const root = nfsmwSectionGraph(nodes(), LAYOUT) as NfsmwSectionGraph;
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
      extra: { world: LAYOUT, objects: [] } as NfsmwLayoutExtra,
    };

    it("draws a section's boundary at its height as its area", () => {
      const outline = nfsmwBoundary(LAYOUT, 1);
      expect(outline.length).toBe(5);
      expect(outline[0]).toEqual({ x: 50, y: 10, z: -50 });
      expect(nfsmwAreaShapes({}, 1, [], layout)?.outline).toEqual(outline);
      expect(nfsmwBoundary(LAYOUT, 3)).toEqual([]);
    });

    it('selects the chunk of a section or an object', () => {
      expect(nfsmwHandleArea({}, 'section', '2', layout)).toBe(2);
      expect(
        nfsmwHandleArea({}, 'object', '488/3', layout, {
          id: '488/3',
          chunk: 1,
          position: [0, 0, 0],
          rotation: null,
          label: '',
        }),
      ).toBe(1);
    });

    it('overlays the roads and the boundaries, these switched off at first', () => {
      const overlays = nfsmwOverlays(layout);
      expect(overlays.map(o => [o.key, !!o.hidden])).toEqual([
        ['roads', false],
        ['boundaries', true],
      ]);
      expect(overlays[1].lines.length).toBe(3);
    });
  });
});
