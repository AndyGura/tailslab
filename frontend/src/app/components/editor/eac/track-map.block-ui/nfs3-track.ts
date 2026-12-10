import { Pnt3, Point3 } from '@gg-web-engine/core';
import type { TrackAreaShapes, TrackLayout, TrackMapAdapter, TrackOverlay, TrackRoad } from './track-map-adapters';
import { BlockData } from '../../types';
import { Nfs3TrackMapEntity } from '../../../../../nfs-three-lib/nfs3-track-map-entity';
import { Nfs3TrackAreaComponent } from './nfs3-track-area/nfs3-track-area.component';

// An NFS3 FRD block holds 8 slices (the last one of a track may have fewer): slice s is in block s >> 3, as nfs3.exe
// finds it
export const NFS3_SLICES_PER_BLOCK = 8;

// A slice of `track_route.json` (`nfs3_track_route`: the COL collision_data records), game axes: the road centre with
// its heading, its right vector, the distances to the borders, its lanes
export interface Nfs3RoutePoint {
  position: Point3;
  orientation: number;
  right?: Point3;
  left_border?: number;
  right_border?: number;
  lanes?: { left: number; right: number };
  left_lane_width?: number;
  right_lane_width?: number;
}

// The slices of the track the viewer loaded last (`nfs3LoadLayout`): the area's shapes and the handles' slices are
// found in them
let routePoints: Nfs3RoutePoint[] = [];

// The layout of `track_route.json`: chunks at the block positions, the slices as the road spline, the shortcuts as the
// other roads
export async function nfs3LoadLayout(serializedPaths: string[]): Promise<TrackLayout> {
  const path = serializedPaths.find(x => x.endsWith('track_route.json'));
  // written again after every change, at the same URL
  const route = path
    ? await (await fetch(path, { cache: 'no-store' })).json()
    : { chunks: [], points: [], closed: true };
  routePoints = route.points;
  return {
    chunkPositions: route.chunks,
    splinePoints: route.points,
    isClosed: route.closed,
    roads: route.roads || [],
  };
}

// The point `offset` m along the slice's right vector from its centre
export function nfs3Across(point: Nfs3RoutePoint, offset: number): Point3 {
  const right = point.right ? Pnt3.norm(point.right) : { x: 0, y: 0, z: 0 };
  return Pnt3.add(point.position, Pnt3.scalarMult(right, offset));
}

// The slices of block `block` and the next block's first one (the block's far end)
function blockSlices(points: Nfs3RoutePoint[], block: number): Nfs3RoutePoint[] {
  const first = block * NFS3_SLICES_PER_BLOCK;
  const own = points.slice(first, Math.min(first + NFS3_SLICES_PER_BLOCK, points.length));
  const next = first + NFS3_SLICES_PER_BLOCK < points.length ? points[first + NFS3_SLICES_PER_BLOCK] : points[0];
  return next ? [...own, next] : own;
}

// The area of slice `n`: its block's road between the borders (along the right borders of its slices, back along the
// left ones), the slice across the road from border to border, posts at the outer edges of its lanes (verge) and at
// the borders (barrier)
export function nfs3AreaShapes(points: Nfs3RoutePoint[], n: number): TrackAreaShapes | null {
  const point = points[n];
  if (!point?.right) {
    return null;
  }
  const slices = blockSlices(points, Math.floor(n / NFS3_SLICES_PER_BLOCK));
  const outline = [
    ...slices.map(s => nfs3Across(s, s.right_border ?? 0)),
    ...[...slices].reverse().map(s => nfs3Across(s, -(s.left_border ?? 0))),
  ];
  const lanes = point.lanes ?? { left: 0, right: 0 };
  return {
    outline: [...outline, outline[0]],
    slice: [nfs3Across(point, -(point.left_border ?? 0)), point.position, nfs3Across(point, point.right_border ?? 0)],
    posts: [
      { position: nfs3Across(point, -lanes.left * (point.left_lane_width ?? 0)), kind: 'verge' },
      { position: nfs3Across(point, lanes.right * (point.right_lane_width ?? 0)), kind: 'verge' },
      { position: nfs3Across(point, -(point.left_border ?? 0)), kind: 'barrier' },
      { position: nfs3Across(point, point.right_border ?? 0), kind: 'barrier' },
    ],
  };
}

// The block of an extra object (XOBJ) of chunk `chunk` (4 per block, then one of the whole track: the block nearest to
// it), as the serializer places it
export function nfs3XobjBlock(data: BlockData, chunk: number, position: Point3 | null): number {
  const blocks = data['blocks'] || [];
  if (Math.floor(chunk / 4) < blocks.length || !position) {
    return Math.min(Math.floor(chunk / 4), Math.max(blocks.length - 1, 0));
  }
  let nearest = 0;
  blocks.forEach((b: BlockData, i: number) => {
    if (Pnt3.dist(b['position'], position) < Pnt3.dist(blocks[nearest]['position'], position)) {
      nearest = i;
    }
  });
  return nearest;
}

function xobjPosition(xobj: BlockData): Point3 | null {
  const data = xobj?.['data']?.['data'];
  return xobj?.['cross_type'] === 4 ? data?.['pt_ref'] : (data?.['animdata']?.[0]?.['pt'] ?? null);
}

// The slice of block `block` nearest to `position` (game axes), the block's first without the route
function nearestSliceOfBlock(
  points: Nfs3RoutePoint[],
  data: BlockData,
  block: number,
  position: Point3 | null,
): number {
  const first = data['blocks']?.[block]?.['num_start_pos'] ?? block * NFS3_SLICES_PER_BLOCK;
  const count = data['blocks']?.[block]?.['positions']?.length ?? NFS3_SLICES_PER_BLOCK;
  let nearest = first;
  for (let s = first; position && s < first + count && s < points.length; s++) {
    if (Pnt3.dist(points[s].position, position) < Pnt3.dist(points[nearest]?.position ?? position, position)) {
      nearest = s;
    }
  }
  return nearest;
}

// The slice a spatial edit handle belongs to: a slice's own (a road point, an AI line point); the nearest slice of the
// block of a terrain vertex, an extra object, a light or sound source
export function nfs3HandleArea(points: Nfs3RoutePoint[], data: BlockData, kind: string, id: string): number | null {
  const [a, b] = id.split('/').map(x => +x);
  if (kind === 'road_point' || kind === 'ai_line') {
    return a;
  }
  if (kind === 'terrain_vertex') {
    return nearestSliceOfBlock(points, data, a, data['blocks']?.[a]?.['vertices']?.[b] ?? null);
  }
  if (kind === 'light' || kind === 'sound') {
    const field = kind === 'light' ? 'lightsrc' : 'soundsrc';
    return nearestSliceOfBlock(points, data, a, data['blocks']?.[a]?.[field]?.[b]?.['position'] ?? null);
  }
  if (kind === 'prop') {
    const position = xobjPosition(data['extraobject_blocks']?.[a]?.[b]);
    return nearestSliceOfBlock(points, data, nfs3XobjBlock(data, a, position), position);
  }
  return null;
}

// The extra objects of the block of slice `n` (its 4 chunks), handle ids of the kind "prop"
export function nfs3BlockProps(data: BlockData, n: number): { id: string; label: string }[] {
  const block = Math.floor(n / NFS3_SLICES_PER_BLOCK);
  const items: { id: string; label: string }[] = [];
  for (let chunk = block * 4; chunk < block * 4 + 4; chunk++) {
    (data['extraobject_blocks']?.[chunk] || []).forEach((xobj: BlockData, i: number) => {
      if (xobjPosition(xobj)) {
        const kind = xobj['cross_type'] === 4 ? 'static' : 'animated';
        items.push({ id: `${chunk}/${i}`, label: `Object ${i} of chunk ${chunk}, ${kind}` });
      }
    });
  }
  return items;
}

// The data shown for a selected handle: an extra object's header, placement and block reference; a vertex; a light /
// sound source (the area's sections name their types and sounds); nothing for a slice, an AI line point (the area's
// sections show them) or a COL prop (another file)
export function nfs3HandlePanels(
  data: BlockData,
  kind: string,
  id: string,
): { title: string; path: string; fields?: string[] }[] {
  const [a, b] = id.split('/').map(x => +x);
  if (kind === 'prop') {
    const xobj = data['extraobject_blocks']?.[a]?.[b];
    if (!xobj) {
      return [];
    }
    const panels: { title: string; path: string; fields?: string[] }[] = [
      {
        title: `Extra object ${b} of chunk ${a}`,
        path: `extraobject_blocks/${a}/${b}`,
        fields: ['cross_type', 'cross_no', 'facing'],
      },
    ];
    if (xobj['cross_type'] === 4) {
      panels.push({ title: 'Placement', path: `extraobject_blocks/${a}/${b}/data/data`, fields: ['pt_ref'] });
      const blocks = data['blocks'] || [];
      const block = Math.floor(a / 4) < blocks.length ? Math.floor(a / 4) : 0;
      if (blocks[block]?.['xobj']?.[xobj['cross_no']]) {
        panels.push({ title: `Reference of block ${block}`, path: `blocks/${block}/xobj/${xobj['cross_no']}` });
      }
    } else {
      panels.push({
        title: 'Animation',
        path: `extraobject_blocks/${a}/${b}/data/data`,
        fields: ['objno', 'anim_delay', 'num_animdata'],
      });
    }
    return panels;
  }
  if (kind === 'terrain_vertex') {
    return [{ title: `Vertex ${b} of block ${a}`, path: `blocks/${a}/vertices/${b}` }];
  }
  if (kind === 'light') {
    return [
      { title: `Light source ${b} of block ${a}`, path: `blocks/${a}/lightsrc/${b}`, fields: ['position', 'type'] },
    ];
  }
  if (kind === 'sound') {
    return [
      {
        title: `Sound source ${b} of block ${a}`,
        path: `blocks/${a}/soundsrc/${b}`,
        fields: ['position', 'sound', 'mode'],
      },
    ];
  }
  return [];
}

// `track_ai.json` (`nfs3_track_ai`): the middles of the road's lanes and the lane SPEEDSF.BIN tells the AI to drive
export async function nfs3AiOverlays(serializedPaths: string[]): Promise<TrackOverlay[]> {
  const path = serializedPaths.find(x => x.endsWith('track_ai.json'));
  if (!path) {
    return [];
  }
  const ai = await (await fetch(path, { cache: 'no-store' })).json();
  const overlays: TrackOverlay[] = [
    {
      key: 'ai_lanes',
      title: 'AI lanes',
      description:
        "The middles of the slices' lanes (their lane counts and widths): where the AI's cars drive, " +
        "nfs3.exe's AiLanes_TargetOffset 0x40daf0",
      color: 0x66bb6a,
      lines: ai.lanes as TrackRoad[],
    },
  ];
  if (ai.line) {
    overlays.push({
      key: 'ai_line',
      title: 'AI line',
      description:
        'The lane SPEEDSF.BIN tells the AI to drive on each slice (its middle, an edge lane against the border); ' +
        'lane 7 without the file',
      color: 0xff8a65,
      lines: [ai.line as TrackRoad],
    });
  }
  return overlays;
}

// NFS3 FRD: chunks are the blocks, written as the viewer loads them (`FrdMapSerializer.serialize_chunks`); the road
// is the COL file's slices (`track_route.json` of the chunk export's files)
export const NFS3_TRACK_ADAPTER: TrackMapAdapter = {
  loadLayout: nfs3LoadLayout,
  textureArchive: 'nfs3_track_textures',
  hasSkybox: true,
  chunkExport: true,
  mapEntity: (mapGraph, options) => new Nfs3TrackMapEntity(mapGraph, options),
  pointsPerChunk: NFS3_SLICES_PER_BLOCK,
  areaComponent: Nfs3TrackAreaComponent,
  commonFields: ['unk', 'num_blocks', 'texture_blocks'],
  areaShapes: (_, n) => nfs3AreaShapes(routePoints, n),
  handleArea: (data, kind, id) => nfs3HandleArea(routePoints, data, kind, id),
  areaHandles: {
    kind: 'prop',
    title: n => `Props of block ${Math.floor(n / NFS3_SLICES_PER_BLOCK)}`,
    list: nfs3BlockProps,
  },
  handlePanels: nfs3HandlePanels,
  overlays: (_, serializedPaths) => nfs3AiOverlays(serializedPaths),
};
