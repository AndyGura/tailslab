import { Point3 } from '@gg-web-engine/core';
import { BlockData } from '../../types';
import {
  NfsmwSectionGraph,
  nfsmwSectionGraph,
  NfsmwWorldLayout,
  NfsmwWorldMapEntity,
} from '../../../../../nfs-three-lib/nfsmw-world-map-entity';
import { proceduralSkySun } from '../../../../../nfs-three-lib/scene-sky';
import { VIEWER_SKY } from '../../common/model-editor/viewer-sky';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import {
  TrackAreaShapes,
  TrackLayout,
  TrackMapAdapter,
  TrackOverlay,
  TrackRoad,
  TrackSplinePoint,
} from './track-map-adapters';
import { NfsmwWorldAreaComponent } from './nfsmw-world-area/nfsmw-world-area.component';
import { NfsmwWorldObjectComponent } from './nfsmw-world-object/nfsmw-world-object.component';

// What `nfsmwLoadLayout` read besides the layout: the world's layout file, the objects of each chunk ([id, name])
export interface NfsmwLayoutExtra {
  world: NfsmwWorldLayout;
  objects: [string, string][][];
}

// The files written once (they do not change by an edit of the world), fetched once
const onceFetched = new Map<string, Promise<any>>();

function fetchOnce(path: string): Promise<any> {
  if (!onceFetched.has(path)) {
    onceFetched.set(
      path,
      fetch(path).then(r => (r.ok ? r.json() : Promise.reject(new Error(`Could not load ${path}`)))),
    );
  }
  return onceFetched.get(path)!;
}

// A world point (z up) in the track viewer's game coordinates (y up)
const yUp = (p: number[]): Point3 => ({ x: p[0], y: p[2], z: p[1] });

// The layout of an NFSMW world from the serializer's files ("world_layout.json" written again after each change,
// "world_objects.json" and "world_roads.json" once): a "road point" per chunk at its node (the minimap shows them as
// dots), the road network as the roads
export async function nfsmwLoadLayout(serializedPaths: string[]): Promise<TrackLayout> {
  const find = (name: string) => serializedPaths.find(x => x.endsWith(name));
  const layoutPath = find('world_layout.json');
  if (!layoutPath) {
    return { chunkPositions: [], splinePoints: [], isClosed: false, pointsOnly: true };
  }
  const world: NfsmwWorldLayout = await (await fetch(layoutPath, { cache: 'no-store' })).json();
  const [objects, roads] = await Promise.all(
    ['world_objects.json', 'world_roads.json'].map(name => {
      const path = find(name);
      return path ? fetchOnce(path).catch(() => null) : Promise.resolve(null);
    }),
  );
  const positions = world.chunks.map(c => yUp(c.position));
  return {
    chunkPositions: positions,
    splinePoints: positions.map((position, chunk): TrackSplinePoint => ({ position, orientation: 0, chunk })),
    isClosed: false,
    pointsOnly: true,
    roads: ((roads?.roads || []) as { points: number[][]; closed: boolean }[]).map(road => ({
      points: road.points.map(yUp),
      closed: road.closed,
    })),
    extra: { world, objects: objects?.chunks || [] } as NfsmwLayoutExtra,
  };
}

function extraOf(layout: TrackLayout | null | undefined): NfsmwLayoutExtra | null {
  return (layout?.extra as NfsmwLayoutExtra) || null;
}

// A chunk's boundary on the ground at the height of its node, game coordinates (y up), closed
export function nfsmwBoundary(world: NfsmwWorldLayout, chunk: number): Point3[] {
  const info = world.chunks[chunk];
  if (!info?.boundary?.length) {
    return [];
  }
  const points = info.boundary.map(([x, y]) => ({ x, y: info.position[2], z: y }));
  return [...points, points[0]];
}

// The area is a chunk (a section): its boundary
export function nfsmwAreaShapes(
  data: BlockData,
  n: number,
  splinePoints: TrackSplinePoint[],
  layout?: TrackLayout | null,
): TrackAreaShapes | null {
  const extra = extraOf(layout);
  return extra ? { outline: nfsmwBoundary(extra.world, n), slice: [], posts: [] } : null;
}

// The chunk of a selected section or object
export function nfsmwHandleArea(
  data: BlockData,
  kind: string,
  id: string,
  layout?: TrackLayout | null,
  handle?: SpatialHandle,
): number | null {
  if (kind === 'section') {
    return +id;
  }
  return handle?.chunk ?? null;
}

// The roads of the road network and the boundaries of the sections, over the world
export function nfsmwOverlays(layout: TrackLayout | null): TrackOverlay[] {
  const extra = extraOf(layout);
  if (!extra) {
    return [];
  }
  const boundaries: TrackRoad[] = extra.world.chunks
    .map((_, k) => nfsmwBoundary(extra.world, k))
    .filter(points => points.length)
    .map(points => ({ points, closed: false }));
  return [
    {
      key: 'roads',
      title: 'Roads',
      description: 'The road network (L2RA.BUN chunk 0x3b800): the AI, the traffic and the races drive it',
      color: 0x4dd0e1,
      lines: layout?.roads || [],
    },
    {
      key: 'boundaries',
      title: 'Section boundaries',
      description:
        "The drivable sections' boundaries: the camera's section is the one it is in, its visible list is loaded",
      color: 0xffb74d,
      lines: boundaries,
      hidden: true,
    },
  ];
}

// NFS Most Wanted's world (TRACKS/L2RA.BUN, `NfsmwLocationBundle`): an open world of streamed sections. The chunks
// are the sections holding sceneries, loaded as the game does (`nfsmwSectionGraph`: the camera's drivable section's
// visible list), their objects drawn by `NfsmwWorldMapEntity` (the game's levels of detail and effects, the meshes
// exported one by one as the objects first draw them). The area is a section; edit modes Sections and Objects
export const NFSMW_WORLD_ADAPTER: TrackMapAdapter = {
  loadLayout: nfsmwLoadLayout,
  bundledTextures: true,
  hasSkybox: false,
  defaultSky: () => 'day',
  // the sky dome SKYDOME_XENON reaches 15 km from the city's centre
  cameraFar: 50000,
  chunkExport: true,
  chunkGraph: (nodes, layout) => {
    const extra = extraOf(layout);
    return extra ? nfsmwSectionGraph(nodes, extra.world) : new NfsmwSectionGraph(nodes[0]);
  },
  // the sun of the viewer's day sky lights the world
  mapEntity: (mapGraph, options) => new NfsmwWorldMapEntity(mapGraph, options, proceduralSkySun(VIEWER_SKY).direction),
  defaultLod: -1,
  lodLabel: lod =>
    lod < 0
      ? 'As the game (by distance)'
      : lod === 0
        ? 'Slot 0 (full detail)'
        : lod === 2
          ? 'Slot 2 (low detail)'
          : `Slot ${lod} (reflections)`,
  areaNoun: 'Section',
  minimapAreaOutline: true,
  areaComponent: NfsmwWorldAreaComponent,
  areaShapes: nfsmwAreaShapes,
  handleArea: nfsmwHandleArea,
  areaHandles: {
    kind: 'object',
    title: (n, layout) => `Objects of ${extraOf(layout)?.world.chunks[n]?.name || `section ${n}`}`,
    list: (data, n, layout) => (extraOf(layout)?.objects[n] || []).map(([id, label]) => ({ id, label })),
  },
  overlays: (data, files, layout) => nfsmwOverlays(layout || null),
  handleComponent: kind => (kind === 'object' ? NfsmwWorldObjectComponent : null),
};
