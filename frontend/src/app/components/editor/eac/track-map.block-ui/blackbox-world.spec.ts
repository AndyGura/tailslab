import {
  createInlineTickController,
  Entity3d,
  Gg3dWorld,
  MapGraph,
  MapGraphNodeType,
  TickOrder,
} from '@gg-web-engine/core';
import { ThreeDisplayObjectComponent, ThreeSceneComponent } from '@gg-web-engine/three';
import {
  BufferGeometry,
  Group,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  OrthographicCamera,
  PerspectiveCamera,
  PlaneGeometry,
  Scene,
  Vector3,
  WebGLRenderer,
} from 'three';
import {
  blackBoxPropGeometries,
  BlackBoxWorldSource,
  BlackBoxSectionGraph,
  blackBoxSectionGraph,
  BlackBoxWorldLayout,
  BlackBoxWorldMapEntity,
  BlackBoxWorldMeshInfo,
  BlackBoxWorldSection,
  nfsmwObjectSlot,
  nfsmwSlotMesh,
  nfsu2ObjectSlot,
  nfsu2SlotMesh,
  nfsuObjectSlot,
  nfsuReflectionSlot,
  nfsuEnvironmentRaise,
  nfsuEnvironmentSlot,
  parseBlackBoxPropObj,
  nfsu2ReflectionSlot,
  nfsu2EnvironmentSlot,
  NFSU2_ENVIRONMENT_FOCAL,
  nfsmwEnvironmentRaise,
  nfsmwEnvironmentSlot,
  nfsmwReflectionViewShown,
  NFSU2_REFLECTION_BLUR,
  reflectionMatrix,
  NFSU_WORLD_RULES,
  NFSU2_WORLD_RULES,
  NFSMW_WORLD_RULES,
  NFS6_PS2_WORLD_RULES,
  blackBoxDataMapRecord,
  nfsu2Fog,
} from '../../../../../nfs-three-lib/blackbox-world-map-entity';
import {
  blackBoxAreaShapes,
  blackBoxBoundary,
  blackBoxHandleArea,
  BlackBoxLayoutExtra,
  blackBoxLoadLayout,
  blackBoxMeshKey,
  blackBoxOverlays,
  BlackBoxRouteFile,
  blackBoxRouteInfo,
  blackBoxRouteMarkerLines,
} from './blackbox-world';
import { TrackLayout } from './track-map-adapters';
import { nearestRoadPoint, routeInsertAfter } from './track-map.block-ui.component';
import { ChangeDetectorRef } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { BehaviorSubject, Subject, take } from 'rxjs';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';
import { runTimeFieldNames } from './blackbox-world-area/blackbox-world-area.component';
import { BlackBoxWorldObjectComponent } from './blackbox-world-object/blackbox-world-object.component';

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
  describe('data maps and NFSU2 fog (speed2.exe 0x5f0930, 0x614300)', () => {
    // over (0, 0)..(100, 100): the root, the west half's leaf (record 1), the east half's (record 0)
    const map = {
      bounds: [0, 0, 100, 100] as [number, number, number, number],
      nodes: [
        [1, 1, 2, 2],
        [0, 1, 0, 0],
        [0, 0, 0, 0],
      ],
      records: [[0], [1]],
    };

    it('should find the record of a place by the quad tree, the first one without a tree', () => {
      expect(blackBoxDataMapRecord(map, 10, 10)).toEqual([1]);
      expect(blackBoxDataMapRecord(map, 10, 90)).toEqual([1]);
      expect(blackBoxDataMapRecord(map, 60, 10)).toEqual([0]);
      // outside the area: its edge's leaf
      expect(blackBoxDataMapRecord(map, -500, 0)).toEqual([1]);
      expect(blackBoxDataMapRecord({ ...map, nodes: [] }, 10, 10)).toEqual([0]);
    });

    it('should blend the fog by the night share into FogValue and FogColor', () => {
      const day = [0.5, 200, 128, 128, 128];
      const night = [0.2, 50, 0, 255, 51];
      const fog = nfsu2Fog(day, night, 0);
      expect(fog.value.toArray()).toEqual([250, 1 / 50, 0.5, 1]);
      expect(fog.color.toArray()).toEqual([128 / 255, 128 / 255, 128 / 255]);
      const dark = nfsu2Fog(day, night, 1);
      // the least factor at most 0.6
      expect(dark.value.toArray()).toEqual([250, 1 / 200, 0.6, 1]);
      expect(dark.color.toArray()).toEqual([0, 1, 0.2]);
    });
  });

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

  describe('the environment map views (Speed1.exe 0x445ec0, 0x53e290)', () => {
    const camera = new Vector3(0, 0, 0);
    const at = (y: number) => new Vector3(0, y, 0);

    it('draws only the objects of flag 0x20 (not 0x10 or 0x8) with their slot 5, in every direction', () => {
      const meshes = ['a', 'b', null, 'd', 'r', 'e'];
      const pixels = [60, 20, 10, 2, 5, 3];
      expect(nfsuEnvironmentSlot(0x20, 5, at(20), camera, 64, meshes, pixels)).toBe(5);
      expect(nfsuEnvironmentSlot(0x20, 5, at(-20), camera, 64, meshes, pixels)).toBe(5);
      for (const flags of [0, 0x40, 0x20 | 0x8, 0x20 | 0x10]) {
        expect(nfsuEnvironmentSlot(flags, 5, at(20), camera, 64, meshes, pixels)).toBeNull();
      }
      expect(nfsuEnvironmentSlot(0x20, 5, at(20), camera, 64, ['a', 'b', 'c', 'd', 'r', null], pixels)).toBeNull();
      // R = 9: trunc(64 x 9 / (d - 9)) = 3 pixels at 201 m, 2 at 297 m
      expect(nfsuEnvironmentSlot(0x20, 5, at(201), camera, 64, meshes, pixels)).toBe(5);
      expect(nfsuEnvironmentSlot(0x20, 5, at(250), camera, 64, meshes, pixels)).toBeNull();
    });

    it('raises the objects of flag 0x100 by 2 m, not one without a matrix', () => {
      expect([nfsuEnvironmentRaise(0x20), nfsuEnvironmentRaise(0x120), nfsuEnvironmentRaise(0x320)]).toEqual([0, 2, 0]);
    });
  });

  describe("NFSU2's environment map faces (speed2.exe 0x5d6570, 0x5c3450)", () => {
    const centre = new Vector3(0, 0, 0);
    const at = (y: number) => new Vector3(0, y, 0);

    it('draws the objects of flag 0x40 with slot 2, slot 1 with flag 0x400 (the terrain), from 32 pixels, in every direction', () => {
      const focal = NFSU2_ENVIRONMENT_FOCAL;
      expect(focal).toBe(256);
      expect(nfsu2EnvironmentSlot(0x60, 5, at(20), centre, focal, ['a', 'b', 'r'])).toBe(2);
      expect(nfsu2EnvironmentSlot(0x60, 5, at(-20), centre, focal, ['a', 'b', 'r'])).toBe(2);
      expect(nfsu2EnvironmentSlot(0x560, 3800, at(20), centre, focal, ['t', 't', null])).toBe(1);
      for (const flags of [0, 0x20, 0x40 | 0x8, 0x40 | 0x10]) {
        expect(nfsu2EnvironmentSlot(flags, 5, at(20), centre, focal, ['a', 'b', 'r'])).toBeNull();
      }
      // R = 11: trunc(256 x 11 / (d - 11)) = 32 pixels at 99 m, 31 at 101 m
      expect(nfsu2EnvironmentSlot(0x40, 5, at(99), centre, focal, ['a', 'b', 'r'])).toBe(2);
      expect(nfsu2EnvironmentSlot(0x40, 5, at(101), centre, focal, ['a', 'b', 'r'])).toBeNull();
      expect(nfsu2EnvironmentSlot(0x40, 5, at(20), centre, focal, ['a', 'b', null])).toBeNull();
    });

    it('renders a cube of 128 pixels 0.95 m above the car, no sky, after the road reflection', () => {
      const environment = NFSU2_WORLD_RULES.environment!;
      expect([environment.faceSize, environment.near, environment.far]).toEqual([128, 0.5, 64]);
      expect(environment.carRaise).toBeCloseTo(0.95);
      expect(environment.sky).toBeFalse();
      expect(environment.afterReflection).toBeTrue();
      expect(environment.raise(0x160)).toBe(0);
      expect(NFSU_WORLD_RULES.environment!.carRaise).toBeUndefined();
      expect(NFSU_WORLD_RULES.environment!.sky).toBeTrue();
    });

    it("blurs NFSU2's road reflection by the texels 1 and 3 away, 1/3 and 1/6 each", () => {
      expect(NFSU2_WORLD_RULES.reflection!.blur).toBeTrue();
      expect(NFSU_WORLD_RULES.reflection!.blur).toBeFalsy();
      expect(NFSU2_REFLECTION_BLUR.map(tap => tap.offset)).toEqual([1, 3, -1, -3]);
      expect(NFSU2_REFLECTION_BLUR.reduce((sum, tap) => sum + tap.weight, 0)).toBeCloseTo(1, 6);
    });
  });

  describe("NFSMW's environment map faces (speed.exe 0x729120, 0x6da350, 0x6de300)", () => {
    const centre = new Vector3(0, 0, 0);
    const at = (y: number) => new Vector3(0, y, 0);
    const focal = NFSMW_WORLD_RULES.environment!.focalPixels(1920);

    it('draws the objects of flag 0x40 (not 0x10 or 0x2) from 32 pixels: slot 2 for 0x80, slot 0 for 0x1000100, else 3', () => {
      // half the screen's width (eView +0xc, 0x6be9f0, FOV 90 degrees)
      expect(focal).toBe(960);
      expect(nfsmwEnvironmentSlot(0x40, 5, at(20), centre, focal, ['a', 'b', 'c', 'r'])).toBe(3);
      expect(nfsmwEnvironmentSlot(0x40, 5, at(-20), centre, focal, ['a', 'b', 'c', 'r'])).toBe(3);
      expect(nfsmwEnvironmentSlot(0xc0, 5, at(20), centre, focal, ['a', 'b', null, null])).toBe(2);
      expect(nfsmwEnvironmentSlot(0x1000040, 5, at(20), centre, focal, ['a', 'b', 'c', null])).toBe(0);
      // a slot 3 without a mesh draws nothing
      expect(nfsmwEnvironmentSlot(0x40, 5, at(20), centre, focal, ['a', 'b', 'c', null])).toBeNull();
      // 0x8000000 stands for 0x40
      expect(nfsmwEnvironmentSlot(0x8000000, 5, at(20), centre, focal, ['a', 'b', 'c', 'r'])).toBe(3);
      for (const flags of [0, 0x20, 0x40 | 0x10, 0x40 | 0x2]) {
        expect(nfsmwEnvironmentSlot(flags, 5, at(20), centre, focal, ['a', 'b', 'c', 'r'])).toBeNull();
      }
      // reflection only objects (0x2) are the road reflection's
      expect(nfsmwReflectionViewShown(0x42, false)).toBeTrue();
      // R = 11: trunc(960 x 11 / (d - 11)) = 32 pixels at 341 m, 30 at 352 m
      expect(nfsmwEnvironmentSlot(0x40, 5, at(341), centre, focal, ['a', 'b', 'c', 'r'])).toBe(3);
      expect(nfsmwEnvironmentSlot(0x40, 5, at(352), centre, focal, ['a', 'b', 'c', 'r'])).toBeNull();
      // + 10 pixels with flag 0x2000000
      expect(nfsmwEnvironmentSlot(0x2000040, 5, at(352), centre, focal, ['a', 'b', 'c', 'r'])).toBe(3);
    });

    it('draws the baked shadows below shadow detail 2, raised 2 m; the world detail alternates as the main views', () => {
      expect(nfsmwReflectionViewShown(0x1000140, true, 3, 0)).toBeTrue();
      expect(nfsmwReflectionViewShown(0x1000140, true, 3, 2)).toBeFalse();
      expect([nfsmwEnvironmentRaise(0x40), nfsmwEnvironmentRaise(0x140), nfsmwEnvironmentRaise(0x340)]).toEqual([
        0, 2, 0,
      ]);
      expect(nfsmwReflectionViewShown(0x80040, true, 3, 0)).toBeTrue();
      expect(nfsmwReflectionViewShown(0x80040, true, 2, 0)).toBeFalse();
      expect(nfsmwReflectionViewShown(0x40040, true, 3, 0)).toBeFalse();
      expect(nfsmwReflectionViewShown(0x40140, true, 3, 0)).toBeTrue();
    });

    it('renders a cube of 256 pixels 0.95 m above the car, far 100 m, the sky at 0.0065 of its size, with fog', () => {
      const environment = NFSMW_WORLD_RULES.environment!;
      expect([environment.faceSize, environment.near, environment.far]).toEqual([256, 0.5, 100]);
      expect(environment.carRaise).toBeCloseTo(0.95);
      expect(environment.sky).toBeTrue();
      expect(environment.skyScale).toBeCloseTo(0.0065);
      expect(environment.fog).toBeTrue();
      expect(NFSU2_WORLD_RULES.environment!.fog).toBeFalsy();
    });
  });

  describe('the road reflection view (Speed1.exe 0x445ec0, speed2.exe 0x5d6570)', () => {
    const camera = new Vector3(0, 0, 0);
    const forward = new Vector3(0, 1, 0);
    const focal = 500;
    const at = (y: number) => new Vector3(0, y, 0);

    it('draws only the objects of flag 0x40, never those of 0x10 or of forward races (0x8)', () => {
      const meshes = ['a', 'b', null, 'd', 'r', 'm'];
      const pixels = [60, 20, 10, 2, 5, 0];
      expect(nfsuReflectionSlot(0x40, 5, at(50), camera, forward, focal, meshes, pixels)).toBe(4);
      // reflection only objects (0x2) are drawn there
      expect(nfsuReflectionSlot(0x42, 5, at(50), camera, forward, focal, meshes, pixels)).toBe(4);
      for (const flags of [0, 0x20, 0x40 | 0x8, 0x40 | 0x10]) {
        expect(nfsuReflectionSlot(flags, 5, at(50), camera, forward, focal, meshes, pixels)).toBeNull();
      }
      expect(nfsu2ReflectionSlot(0x40, 5, at(50), camera, forward, focal, ['a', 'b', 'r'])).toBe(2);
      expect(nfsu2ReflectionSlot(0x20, 5, at(50), camera, forward, focal, ['a', 'b', 'r'])).toBeNull();
    });

    it("draws NFSU's slot 4 from its least size, none without its mesh", () => {
      // R = 9: 15 pixels at 309 m, 1 at 5000 m
      const meshes = ['a', 'b', null, 'd', 'r', 'm'];
      expect(nfsuReflectionSlot(0x40, 5, at(309), camera, forward, focal, meshes, [0, 0, 0, 0, 16, 0])).toBeNull();
      expect(nfsuReflectionSlot(0x40, 5, at(309), camera, forward, focal, meshes, [0, 0, 0, 0, 15, 0])).toBe(4);
      expect(nfsuReflectionSlot(0x40, 5, at(5000), camera, forward, focal, meshes, [0, 0, 0, 0, 0, 0])).toBeNull();
      expect(nfsuReflectionSlot(0x40, 5, at(50), camera, forward, focal, ['a', 'b', 'c', 'd', null], [])).toBeNull();
    });

    it("draws NFSU2's slot 2 from 32 pixels, never an object of flag 0x400 (culled, not drawn)", () => {
      // R = 11: trunc(500 x 11 / max(d - 11, 11)) = 32 pixels at 182 m, 31 at 188 m
      expect(nfsu2ReflectionSlot(0x40, 5, at(182), camera, forward, focal, ['a', 'b', 'r'])).toBe(2);
      expect(nfsu2ReflectionSlot(0x40, 5, at(188), camera, forward, focal, ['a', 'b', 'r'])).toBeNull();
      // the terrain (flags 0x560): slot 1 by the cull, skipped by Scenery_DrawView 0x5d6ad0 with 8
      expect(nfsu2ReflectionSlot(0x440, 5, at(50), camera, forward, focal, ['a', 'b', 'r'])).toBeNull();
      expect(nfsu2ReflectionSlot(0x560, 5, at(50), camera, forward, focal, ['a', 'a', null])).toBeNull();
      expect(nfsu2ReflectionSlot(0x40, 5, at(50), camera, forward, focal, ['a', 'b', null])).toBeNull();
      expect(nfsu2ReflectionSlot(0x40, 5, at(-100), camera, forward, focal, ['a', 'b', 'r'])).toBeNull();
    });

    it('flips an object about its origin by m[2][2], one without a matrix not', () => {
      const m = new Matrix4().makeRotationZ(0.5).setPosition(10, 20, 3);
      const flipped = reflectionMatrix(m, false);
      const p = new Vector3(1, 2, 4).applyMatrix4(flipped);
      const q = new Vector3(1, 2, 4).applyMatrix4(m);
      expect(p.x).toBeCloseTo(q.x);
      expect(p.y).toBeCloseTo(q.y);
      // 4 m above the origin drawn 4 m below it
      expect(p.z).toBeCloseTo(-1);
      expect(flipped.determinant()).toBeLessThan(0);
      expect(reflectionMatrix(m, true).equals(m)).toBeTrue();
      expect(NFSU_WORLD_RULES.reflection!.noMatrixFlag).toBe(0x200);
      expect(NFSU2_WORLD_RULES.reflection!.noMatrixFlag).toBe(0x100);
      // NFSMW draws its road reflection in the rain only (0x6bfdd0): none in the viewer's sunny weather
      expect(NFSMW_WORLD_RULES.reflection).toBeUndefined();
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

  describe('blackBoxLoadLayout', () => {
    it('fetches the files written once again when the layout names another version of them', async () => {
      let version = 'a';
      const fetched: string[] = [];
      spyOn(window, 'fetch').and.callFake(async (input: RequestInfo | URL) => {
        const url = String(input);
        fetched.push(url);
        const body = url.includes('world_layout.json')
          ? { ...LAYOUT, files_version: version }
          : url.includes('world_objects.json')
            ? { chunks: [[['0/0', version]]] }
            : { roads: [] };
        return new Response(JSON.stringify(body));
      });
      const files = ['/once/world_layout.json', '/once/world_objects.json', '/once/world_roads.json'];
      const objects = async () => ((await blackBoxLoadLayout(files)).extra as BlackBoxLayoutExtra).objects;
      expect(await objects()).toEqual([[['0/0', 'a']]]);
      expect(await objects()).toEqual([[['0/0', 'a']]]);
      // another stream file picked: the objects written again
      version = 'b';
      expect(await objects()).toEqual([[['0/0', 'b']]]);
      expect(fetched.filter(url => url.includes('world_objects.json'))).toEqual([
        '/once/world_objects.json?v=a',
        '/once/world_objects.json?v=b',
      ]);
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
      extra: { world: LAYOUT, objects: [], route: null, ground: [] } as BlackBoxLayoutExtra,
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

    // a loop of 4 points 100 m apart, its start line and grid places, a split, a point off the ground
    const route: BlackBoxRouteFile = {
      race: 1001,
      closed: true,
      length: 400,
      points: [
        [0, 0, 5],
        [100, 0, 5],
        [100, 100, 5],
        [0, 100, 5],
      ],
      spline: [
        [0, 0, 5],
        [50, -5, 5],
        [100, 0, 5],
      ],
      markers: [
        { name: 'ForwardStartLine', index: 0, position: [12, 0, 5], heading: -Math.PI / 2 },
        { name: 'ForwardStartingPosition', index: 0, position: [9, 1.75, 5], heading: 0 },
        { name: 'BackwardStartingPosition', index: 0, position: [30, -1.75, 5], heading: Math.PI },
        { name: 'SplitTimeBoundary1', index: 0, position: [52, -5, 0], heading: -Math.PI / 2 },
      ],
      off_ground: [2],
    };

    it("overlays an NFSU race's route, its markers, its points off the ground and its ground", () => {
      const ground = [
        {
          points: [
            { x: 0, y: 5, z: 0 },
            { x: 1, y: 5, z: 0 },
          ],
          closed: false,
        },
      ];
      const overlays = blackBoxOverlays({
        ...layout,
        extra: { world: { ...LAYOUT, game: 'nfsu' }, objects: [], route, ground } as BlackBoxLayoutExtra,
      });
      expect(overlays.map(o => [o.key, !!o.hidden])).toEqual([
        ['roads', false],
        ['route', false],
        ['route_markers', false],
        ['route_markers_backward', true],
        ['off_ground', false],
        ['ground', true],
        ['boundaries', true],
      ]);
      // the spline, y up
      expect(overlays[1].lines[0].points[1]).toEqual({ x: 50, y: 5, z: -5 });
      // a cross of two lines at the point off the ground
      expect(overlays[4].lines.length).toBe(2);
      expect(overlays[5].lines).toEqual(ground);
    });

    it("draws a race's start line across the road and its grid places along their cars", () => {
      const [line, place, split] = blackBoxRouteMarkerLines(route, false);
      // the line's heading is across the road (its cars' - 90 degrees): from y = 6 to y = -6 at x = 12
      expect(line.points[0].x).toBeCloseTo(12);
      expect(line.points[0].z).toBeCloseTo(6);
      expect(line.points[1].z).toBeCloseTo(-6);
      expect(place.points.map(p => p.x)).toEqual([7, 11]);
      // a split stored at height 0 is drawn at the route's height
      expect(split.points[0].y).toBe(5);
      expect(blackBoxRouteMarkerLines(route, true).length).toBe(1);
    });

    it('gives the route panel the route, y up', () => {
      const info = blackBoxRouteInfo({ ...layout, extra: { world: LAYOUT, objects: [], route, ground: [] } });
      expect(info?.points[1]).toEqual({ x: 100, y: 5, z: 0 });
      expect([info?.race, info?.closed, info?.length, info?.offGround]).toEqual([1001, true, 400, [2]]);
      expect(blackBoxRouteInfo(layout)).toBeNull();
    });

    it('snaps a new route point to the nearest road within reach', () => {
      const roads = [
        {
          points: [
            { x: 0, y: 3, z: 0 },
            { x: 10, y: 5, z: 0 },
          ],
          closed: false,
        },
      ];
      expect(nearestRoadPoint(roads, 5, 2, 12)).toEqual({ x: 5, y: 4, z: 0 });
      expect(nearestRoadPoint(roads, 5, 20, 12)).toBeNull();
    });

    it('inserts a new route point where it lengthens the route least', () => {
      const info = blackBoxRouteInfo({ ...layout, extra: { world: LAYOUT, objects: [], route, ground: [] } })!;
      // near the segment from point 1 to point 2
      expect(routeInsertAfter(info, 110, 50)).toBe(1);
      // near the closing segment
      expect(routeInsertAfter(info, -10, 50)).toBe(3);
      // an open route: before its first point
      expect(routeInsertAfter({ ...info, closed: false }, -20, -5)).toBe(-1);
      expect(routeInsertAfter(null, 0, 0)).toBeNull();
    });
  });

  describe('blackBoxMeshKey', () => {
    it('should name the export mesh of a mesh chunk of the stream file, nothing for another resource', () => {
      expect(blackBoxMeshKey('games/nfsu/Tracks/STREAML1RA.BUN__chunks/311/data/chunks/670/data')).toBe('311_670');
      expect(blackBoxMeshKey('games/nfsu/Tracks/STREAML1RA.BUN__chunks/311/data')).toBeNull();
      expect(blackBoxMeshKey('games/nfsu/Tracks/STREAML1RA.BUN__chunks/311/data/chunks/670/data/vertices')).toBeNull();
    });
  });
});

describe('Black Box world panels', () => {
  it('should take the fields described as run time slots apart', () => {
    const schema = {
      fields: [
        { name: 'number', description: 'Section number' },
        { name: 'unk0', description: 'Run time slot, 0 in the files: the state' },
        { name: 'unk2', description: 'Run time slots, 0 in the files: when it was last wanted' },
        { name: 'wanted', description: 'Run time slot (written by the game at load), 0 in the files: players' },
      ],
    };
    expect(runTimeFieldNames(schema)).toEqual(['unk0', 'unk2', 'wanted']);
    expect(runTimeFieldNames(undefined)).toEqual([]);
  });

  it("should show an object's stored matrix and write a typed value at its precision", async () => {
    const appended: any[] = [];
    TestBed.configureTestingModule({
      providers: [
        { provide: MainService, useValue: { api: { retrieveValue: async () => ({}) } } },
        {
          provide: ChangesService,
          useValue: { change$: new Subject<string>(), appendChanges: async (c: any) => appended.push(c) },
        },
        { provide: ChangeDetectorRef, useValue: { markForCheck: () => {} } },
      ],
    });
    const component = TestBed.runInInjectionContext(() => new BlackBoxWorldObjectComponent());
    component.handle = { id: '0/1', resource_id: 'S.BUN__chunks/3/data/instances/1' } as any;
    component.instance = {
      id: 'S.BUN__chunks/3/data/instances/1',
      name: '',
      schema: {},
      data: { rotation: [0, 1, 0, -1, 0, 0, 0, 0, 2] },
    };
    expect(component.matrixRow(1)).toEqual([-1, 0, 0]);
    expect(component.rowScale(2)).toBe('2.000');
    const input = { value: '0.70711' } as HTMLInputElement;
    component.setMatrixValue(0, input);
    expect(appended.length).toBe(1);
    expect(appended[0].id).toBe('S.BUN__chunks/3/data/instances/1/rotation/0');
    expect(appended[0].newValue).toBe(5793 / 8192);
    expect(input.value).toBe('0.7072');
    // out of the 2.13 range: clamped
    component.setMatrixValue(4, { value: '9' } as HTMLInputElement);
    expect(appended[1].newValue).toBe(4 - 1 / 8192);
  });
});

describe('NFSMW detail settings', () => {
  const rules = NFSMW_WORLD_RULES;
  it('should draw the baked shadow meshes below shadow detail 2 only', () => {
    expect(rules.shown(0x100, 'forward', { world: 3, shadow: 0 })).toBeTrue();
    expect(rules.shown(0x100, 'forward', { world: 3, shadow: 2 })).toBeFalse();
  });

  it('should swap the alternates of world detail 3', () => {
    expect(rules.shown(0x80000, 'forward', { world: 3, shadow: 0 })).toBeTrue();
    expect(rules.shown(0x80000, 'forward', { world: 2, shadow: 0 })).toBeFalse();
    expect(rules.shown(0x40000, 'forward', { world: 2, shadow: 0 })).toBeTrue();
    expect(rules.shown(0x40000, 'forward', { world: 3, shadow: 0 })).toBeFalse();
    expect(rules.detail?.world).toEqual([0, 1, 2, 3]);
  });

  it('should draw the baked shadow meshes of flag 0x40000 at world detail 3 too (Scenery_DrawView 0x723fa0)', () => {
    expect(rules.shown(0x40100, 'forward', { world: 3, shadow: 0 })).toBeTrue();
    expect(rules.shown(0x40100, 'forward', { world: 2, shadow: 0 })).toBeTrue();
    expect(rules.shown(0x40100, 'forward', { world: 3, shadow: 2 })).toBeFalse();
    expect(rules.shown(0x80100, 'forward', { world: 2, shadow: 0 })).toBeFalse();
  });

  it('should draw slot 2 everywhere below world detail 2', () => {
    const o = {
      flags: 0,
      radius: 5,
      center: new Vector3(0, 10, 0),
      meshes: ['a', null, 'b'],
      slot0: { triangles: 10, density: 1 },
    };
    const camera = new Vector3(0, 0, 0);
    const forward = new Vector3(0, 1, 0);
    expect(rules.slot(o, camera, forward, 800, 'forward', { world: 3, shadow: 0 })).toBe(0);
    expect(rules.slot(o, camera, forward, 800, 'forward', { world: 1, shadow: 0 })).toBe(2);
  });
});

describe('BlackBox world props', () => {
  // a prop's files as TailsLab writes them (`write_prop`): two parts sharing the vertices
  const obj = [
    'mtllib material.mtl',
    'v 0.0 0.0 0.0 1.0 0.5 0.0',
    'v 1.0 0.0 0.0 0.0 0.0 0.2',
    'v 1.0 1.0 0.0 0.502 0.502 0.502',
    'v 0.0 1.0 0.0 0.0 0.0 0.0',
    'vt 0.0 1.0',
    'vt 1.0 1.0',
    'vt 1.0 0.0',
    'vt 0.0 0.0',
    'vn 0.0 0.0 1.0',
    'vn 0.0 0.0 1.0',
    'vn 0.0 0.0 1.0',
    'vn 0.0 0.0 1.0',
    'o p0',
    'usemtl 0000abcd',
    'f 1/1/1 2/2/2 3/3/3',
    'o p2',
    'usemtl untextured',
    'f 1/1/1 3/3/3 4/4/4',
    '',
  ].join('\n');
  const info = (extra: Partial<BlackBoxWorldMeshInfo> = {}): BlackBoxWorldMeshInfo => ({
    format_version: 1,
    name: 'MESH',
    key: '3_4',
    mesh_id: 1,
    triangles: 2,
    density: 0,
    game: 'nfsmw',
    vertices: 4,
    parts: [
      { object: 'p0', texture: '0000abcd', effect: 'world', alpha_test: false, blend: 'none' },
      { object: 'p2', texture: null, effect: 'world', alpha_test: false, blend: 'none' },
    ],
    ...extra,
  });

  it("should read the vertices in file order and each object's triangles", () => {
    const parsed = parseBlackBoxPropObj(obj);
    expect(parsed.positions.length).toBe(12);
    expect(Array.from(parsed.uvs.slice(0, 4))).toEqual([0, 1, 1, 1]);
    expect(parsed.normals?.length).toBe(12);
    expect(Array.from(parsed.objects.get('p0')!)).toEqual([0, 1, 2]);
    expect(Array.from(parsed.objects.get('p2')!)).toEqual([0, 2, 3]);
  });

  it('should give the colours as stored, with the vertex alpha of model.json', () => {
    const parsed = parseBlackBoxPropObj(obj);
    const [first, second] = blackBoxPropGeometries(info({ vertex_alpha: [255, 0, 127, 64] }), parsed);
    expect(first.object).toBe('p0');
    expect(second.object).toBe('p2');
    const color = first.geometry.getAttribute('color');
    expect(color.normalized).toBeTrue();
    expect(Array.from(color.array as Uint8Array)).toEqual([
      255, 128, 0, 255, 0, 0, 51, 0, 128, 128, 128, 127, 0, 0, 0, 64,
    ]);
    expect(first.geometry.getAttribute('position')).toBe(second.geometry.getAttribute('position'));
    expect(Array.from(second.geometry.getIndex()!.array)).toEqual([0, 2, 3]);
    // one alpha for every vertex, none: opaque
    const uniform = blackBoxPropGeometries(info({ vertex_alpha: 128 }), parsed)[0].geometry.getAttribute('color');
    expect(Array.from(uniform.array as Uint8Array).filter((_, i) => i % 4 === 3)).toEqual([128, 128, 128, 128]);
    const opaque = blackBoxPropGeometries(info(), parsed)[0].geometry.getAttribute('color');
    expect(Array.from(opaque.array as Uint8Array).filter((_, i) => i % 4 === 3)).toEqual([255, 255, 255, 255]);
  });

  it("should find the props and textures by the layout: its own textures, the geometry's of world.json", async () => {
    spyOn(window, 'fetch').and.callFake(async (input: RequestInfo | URL) => {
      const url = String(input);
      const body = url.endsWith('world_layout.json')
        ? { format_version: 8, game: 'nfsu', geometry: '../STREAML1RB.BUN/', textures: ['race0001'], chunks: [] }
        : { format_version: 8, game: 'nfsu', sections: [], textures: ['0000abcd'] };
      return new Response(JSON.stringify(body));
    });
    const source = new BlackBoxWorldSource('/out/TRACKB1201.lzc/');
    await source.layout();
    expect(source.geometryUrl).toBe('/out/TRACKB1201.lzc/../STREAML1RB.BUN/');
    expect(source.textureUrl('race0001')).toBe('/out/TRACKB1201.lzc/textures/race0001.png');
    expect(source.textureUrl('0000abcd')).toBe('/out/TRACKB1201.lzc/../STREAML1RB.BUN/textures/0000abcd.png');
    // a race's own texture another race's export lacks: not fetched
    expect([source.hasTexture('race0001'), source.hasTexture('0000abcd'), source.hasTexture('race0002')]).toEqual([
      true,
      true,
      false,
    ]);
  });

  it('should give the second texture coordinates of model.json', () => {
    const parts = blackBoxPropGeometries(info({ uv1: [0, 0, 1, 0, 1, 1, 0, 1] }), parseBlackBoxPropObj(obj));
    expect(Array.from(parts[0].geometry.getAttribute('uv1').array)).toEqual([0, 0, 1, 0, 1, 1, 0, 1]);
  });
});

describe('BlackBoxWorldMapEntity meshes', () => {
  // a section whose objects draw these meshes by slot
  const section = (name: string, meshes: (string | null)[][]): BlackBoxWorldSection => ({
    format_version: 1,
    name,
    number: 0,
    position: [0, 0, 0],
    props: {},
    objects: meshes.map((m, i) => ({
      id: `${name}_${i}`,
      name: `${name}_${i}`,
      props: m,
      matrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
      position: [0, 0, 0],
      center: [0, 0, 0],
      box: [0, 0, 0, 1, 1, 1],
      radius: 1,
      flags: 0,
    })),
  });
  const built = (s: BlackBoxWorldSection) => ({
    entities: [new Entity3d({ object3D: new ThreeDisplayObjectComponent(new Group()) })],
    terrain: new Group(),
    lodMeshes: [],
    props: [],
    dummies: [],
    version: '',
    extra: { section: s },
  });
  // a loaded mesh: what releasing it disposes
  const mesh = () => ({ state: 'ready', parts: [], controller: jasmine.createSpyObj('controller', ['dispose']) });

  it('should release the meshes no loaded section draws once a section unloads, keeping those still drawn', () => {
    const [a, b] = nodes();
    const track = new BlackBoxWorldMapEntity(
      new MapGraph(a),
      { source: {} as any, texturesPath: null },
      NFSMW_WORLD_RULES,
    );
    const t = track as any;
    t.addChunk(
      a,
      built(
        section('A', [
          ['shared', null, null],
          [null, 'onlyA'],
        ]),
      ),
    );
    t.addChunk(b, built(section('B', [['shared'], ['onlyB']])));
    const meshes: { [key: string]: any } = { shared: mesh(), onlyA: mesh(), onlyB: mesh() };
    Object.entries(meshes).forEach(([key, entry]) => t.meshes.set(key, entry));
    track.updateView(new PerspectiveCamera(), 600);

    t.disposeChunk(a);
    t.drawObjects();
    expect(t.meshes.has('onlyA')).toBeFalse();
    expect(meshes['onlyA'].controller.dispose).toHaveBeenCalled();
    expect([t.meshes.has('shared'), t.meshes.has('onlyB')]).toEqual([true, true]);
    expect(meshes['shared'].controller.dispose).not.toHaveBeenCalled();

    // a section loaded again (an edit's reload: disposed and added in one go) keeps its meshes
    t.disposeChunk(b);
    t.addChunk(b, built(section('B', [['shared'], ['onlyB']])));
    t.drawObjects();
    expect([t.meshes.has('shared'), t.meshes.has('onlyB')]).toEqual([true, true]);
    expect(meshes['onlyB'].controller.dispose).not.toHaveBeenCalled();
    track.dispose();
  });

  it('should reload the props drawing the meshes edited in their file (their keys)', () => {
    const [a] = nodes();
    const track = new BlackBoxWorldMapEntity(
      new MapGraph(a),
      { source: {} as any, texturesPath: null },
      NFSMW_WORLD_RULES,
    );
    const t = track as any;
    const withProps = section('A', [['BUILDING', null]]);
    withProps.props = { BUILDING: { name: 'BUILDING', key: '3_4', triangles: 10, density: 0 } };
    t.addChunk(a, built(withProps));
    const entry = mesh();
    t.meshes.set('BUILDING', entry);
    // a mesh no loaded prop draws: nothing done
    expect(track.reloadMeshes(['9_9'])).toBeFalse();
    expect(t.meshes.has('BUILDING')).toBeTrue();
    expect(track.reloadMeshes(['3_4'])).toBeTrue();
    expect(t.meshes.has('BUILDING')).toBeFalse();
    expect(entry.controller.dispose).toHaveBeenCalled();
    track.dispose();
  });

  it('should test the objects against the view again after a resize, the camera still', () => {
    const [a] = nodes();
    const track = new BlackBoxWorldMapEntity(
      new MapGraph(a),
      { source: {} as any, texturesPath: null },
      NFSMW_WORLD_RULES,
    );
    const t = track as any;
    const camera = new PerspectiveCamera(60, 1);
    track.updateView(camera, 600);
    // what each drawing of the objects does first
    const drawn = spyOn(t, 'updateFog').and.callThrough();
    t.drawObjects();
    t.drawObjects();
    expect(drawn).toHaveBeenCalledTimes(1);
    // the sidebar toggled: another aspect
    camera.aspect = 2;
    camera.updateProjectionMatrix();
    t.drawObjects();
    expect(drawn).toHaveBeenCalledTimes(2);
    // the window resized: another height of the view (the levels of detail's pixels)
    track.updateView(camera, 800);
    t.drawObjects();
    expect(drawn).toHaveBeenCalledTimes(3);
    track.dispose();
  });

  it("should light the sky dome by the scene's sun as the world", () => {
    const [a] = nodes();
    const track = new BlackBoxWorldMapEntity(
      new MapGraph(a),
      { source: {} as any, texturesPath: null },
      NFSMW_WORLD_RULES,
    );
    const t = track as any;
    t.meshes.set('m', { ...mesh(), controller: { sunDirection: undefined } });
    t.skyController = { sunDirection: undefined, dispose: () => {} };
    track.sceneLighting = { direction: [0, 0.6, 0.8], color: [1, 1, 1] };
    expect(t.meshes.get('m').controller.sunDirection).toEqual([0, 0.6, 0.8]);
    expect(t.skyController.sunDirection).toEqual([0, 0.6, 0.8]);
  });

  it("should draw a light flare in the game's colours: its RGB x alpha as the screen shows them (sRGB)", () => {
    const [a] = nodes();
    const track = new BlackBoxWorldMapEntity(
      new MapGraph(a),
      { source: {} as any, texturesPath: null },
      NFSU2_WORLD_RULES,
    );
    const t = track as any;
    const s = { ...section('A', []), flares: [[0, 0, 0, 9, 2, 1, 0, 0]] };
    t.addChunk(a, built(s));
    t.flareLayers = {
      9: [{ texture: 'GLOW', size: [16, 16], color: [102, 102, 102, 255], exponent: 1, clamp: [0.01, 0.05] }],
    };
    const camera = new PerspectiveCamera();
    camera.position.set(30, 0, 10);
    camera.lookAt(0, 0, 10);
    camera.updateMatrixWorld();
    t.drawFlares(camera, camera.position);
    const sprites = t.flareBatches.get('9/0').entity.batch.sprites;
    expect(sprites.count).toBe(1);
    // 102 / 255 = 0.4 at full alpha: #666666 on the screen, the sprite opaque
    expect(Array.from(sprites.color.subarray(0, 4), (c: number) => Math.round(c * 255))).toEqual([102, 102, 102, 255]);
    track.dispose();
  });

  it('should draw a light flare moved to the camera by its offset as large on the screen as there', () => {
    const [a] = nodes();
    const draw = (offset: number) => {
      const track = new BlackBoxWorldMapEntity(
        new MapGraph(a),
        { source: {} as any, texturesPath: null },
        NFSU2_WORLD_RULES,
      );
      const t = track as any;
      t.addChunk(a, built({ ...section('A', []), flares: [[0, 0, 0, 9, 2, 1, 0, 0]] }));
      t.flareLayers = {
        9: [{ texture: 'GLOW', size: [16, 16], color: [102, 102, 102, 255], exponent: 1, clamp: [0.01, 0.05], offset }],
      };
      const camera = new PerspectiveCamera();
      camera.position.set(30, 0, 10);
      camera.lookAt(0, 0, 10);
      camera.updateMatrixWorld();
      t.drawFlares(camera, camera.position);
      const sprites = t.flareBatches.get('9/0').entity.batch.sprites;
      const drawn = { size: sprites.size[0], depthBias: sprites.depthBias[0] };
      track.dispose();
      return drawn;
    };
    const flat = draw(0);
    const moved = draw(0.8);
    // depth 30, distance sqrt(1000): moved 0.8 m along its ray, 30 x 0.8 / sqrt(1000) nearer
    expect(flat.depthBias).toBe(0);
    expect(moved.depthBias).toBeCloseTo((30 * 0.8) / Math.sqrt(1000), 5);
    // the game's size at the moved place, drawn there: the sprite's size at depth 30 shrunk to depth 30 - bias
    expect(moved.size * (1 - moved.depthBias / 30)).toBeCloseTo(flat.size, 5);
  });

  it("should fill the objects' instances for the frame's camera before the frame is rendered", async () => {
    const [a] = nodes();
    const world = new Gg3dWorld({ visualScene: new ThreeSceneComponent() });
    await world.init();
    const track = new BlackBoxWorldMapEntity(
      new MapGraph(a),
      { source: {} as any, texturesPath: null },
      NFSMW_WORLD_RULES,
    );
    const order: string[] = [];
    spyOn(track as any, 'drawObjects').and.callFake(() => order.push('objects'));
    world.addEntity(track);
    const rendered = new Promise<void>(resolve =>
      createInlineTickController(world, TickOrder.RENDERING)
        .pipe(take(1))
        .subscribe(() => {
          order.push('render');
          resolve();
        }),
    );
    world.start();
    await rendered;
    expect(order).toEqual(['objects', 'render']);
    world.dispose();
  });

  it('should render the PS2 environment cube only while an object drawn this frame has its pass', () => {
    const [a] = nodes();
    const track = new BlackBoxWorldMapEntity(
      new MapGraph(a),
      { source: {} as any, texturesPath: null, lod$: new BehaviorSubject(0) },
      NFS6_PS2_WORLD_RULES,
    );
    const t = track as any;
    // a fire truck's mesh (an environment map pass) loaded, drawn by no object; a building drawn
    t.meshes.set('truck', mesh());
    t.meshes.set('building', mesh());
    t.ps2EnvironmentMeshes.add('truck');
    t.addChunk(a, built(section('A', [['building']])));
    const camera = new PerspectiveCamera(60, 1);
    camera.position.set(0.5, 0.5, 10);
    camera.lookAt(0.5, 0.5, 0);
    track.updateView(camera, 600);
    const renderer = {
      coordinateSystem: 2000,
      autoClear: true,
      xr: { enabled: false },
      getRenderTarget: () => null,
      getActiveCubeFace: () => 0,
      getActiveMipmapLevel: () => 0,
      setRenderTarget: () => {},
      render: jasmine.createSpy('render'),
    };
    t.drawObjects();
    t.renderPs2Environment(renderer, new Scene(), camera);
    expect(renderer.render).not.toHaveBeenCalled();

    // the truck in view: the cube's face of this frame rendered (background, sky, world)
    t.addChunk(a, built(section('A', [['building'], ['truck']])));
    t.drawObjects();
    t.renderPs2Environment(renderer, new Scene(), camera);
    expect(renderer.render).toHaveBeenCalledTimes(3);
    track.dispose();
  });

  it('should dispose the material a mesh draws its mirrored objects with', () => {
    const [a] = nodes();
    const track = new BlackBoxWorldMapEntity(
      new MapGraph(a),
      { source: {} as any, texturesPath: null },
      NFSMW_WORLD_RULES,
    );
    const part = (material: MeshBasicMaterial, mirroredMaterial: MeshBasicMaterial) => ({
      geometry: new BufferGeometry(),
      material,
      mirroredMaterial,
      batches: [null, null],
      ids: [[], []],
      reflectionBatches: [null, null],
      environmentBatches: [null, null],
    });
    // the controller disposes the part's own material; a part drawn from both sides draws its mirrored objects with it
    const culled = part(new MeshBasicMaterial(), new MeshBasicMaterial());
    const twoSided = new MeshBasicMaterial();
    const both = part(twoSided, twoSided);
    [culled.mirroredMaterial, culled.material, twoSided].forEach(m => spyOn(m, 'dispose'));
    (track as any).disposeMesh('m', { ...mesh(), parts: [culled, both] });
    expect(culled.mirroredMaterial.dispose).toHaveBeenCalledTimes(1);
    expect(culled.material.dispose).not.toHaveBeenCalled();
    expect(twoSided.dispose).not.toHaveBeenCalled();
    track.dispose();
  });
});

describe('the road reflection target', () => {
  it('should be cleared each frame, also after a draw leaving the colour unwritable (NFSU: the env map trigger)', () => {
    let renderer: WebGLRenderer;
    try {
      renderer = new WebGLRenderer({ canvas: document.createElement('canvas') });
    } catch {
      pending('no WebGL');
      return;
    }
    const [a] = nodes();
    const track = new BlackBoxWorldMapEntity(
      new MapGraph(a),
      { source: {} as any, texturesPath: null },
      NFSU_WORLD_RULES,
    );
    const t = track as any;
    const camera = new OrthographicCamera(-1, 1, 1, -1, 0.1, 10);
    camera.position.set(0, 0, 5);
    camera.updateMatrixWorld();
    t.camera = camera;
    // a red quad over the left half of the 320 x 240 target
    const geometry = new PlaneGeometry(1, 2);
    const material = new MeshBasicMaterial({ color: 0xff0000 });
    const quad = new Mesh(geometry, material);
    quad.position.set(-0.5, 0, 0);
    track.addReflectedObject(quad);
    const pixel = (x: number) => {
      const out = new Uint8Array(4);
      renderer.readRenderTargetPixels(t.reflectionTarget, x, 120, 1, 1, out);
      return Array.from(out);
    };
    t.renderReflection(renderer, camera);
    expect(pixel(80)).toEqual([255, 0, 0, 255]);
    // moved to the right half, the colour left unwritable as NFSU's environment map trigger (colorWrite false, drawn
    // just before the reflection's) leaves it: the left half is black again
    quad.position.set(0.5, 0, 0);
    renderer.state.buffers.color.setMask(false);
    t.renderReflection(renderer, camera);
    expect(pixel(80)).toEqual([0, 0, 0, 255]);
    expect(pixel(240)).toEqual([255, 0, 0, 255]);
    track.dispose();
    geometry.dispose();
    material.dispose();
    renderer.dispose();
  });
});

describe('NFS HP2 PS2 view modes', () => {
  it('should hide the objects of flag 0x1 in the view modes 3 and 4 only', () => {
    const rules = NFS6_PS2_WORLD_RULES;
    expect(rules.shown(0x1, 'forward', { world: 0, shadow: 0, view: 0 })).toBeTrue();
    expect(rules.shown(0x1, 'forward', { world: 0, shadow: 0, view: 3 })).toBeFalse();
    expect(rules.shown(0x2 | 0x100, 'forward', { world: 0, shadow: 0, view: 3 })).toBeTrue();
    expect(rules.shown(0x10, 'forward')).toBeFalse();
  });
});
