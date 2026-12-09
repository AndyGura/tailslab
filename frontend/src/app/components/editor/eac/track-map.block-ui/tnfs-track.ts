import { Pnt3, Point3 } from '@gg-web-engine/core';
import { BlockData } from '../../types';
import type { TrackAreaShapes } from './track-map-adapters';

// TNFS TRI (resources/eac/maps/tnfs.py `TriMap`): 4 road points per terrain chunk, each with a terrain row of 11
// vertices A0..A10, stored as offsets: A0 from the road point, A1 and A6 from A0, A2..A5 and A7..A10 from the previous
// one. A1..A5 are on the right side of the road, A6..A10 on the left one
export const TNFS_POINTS_PER_CHUNK = 4;

const ROW_VERTICES = 11;
// the vertices of a terrain row from the left edge to the right one
const LEFT_TO_RIGHT = [10, 9, 8, 7, 6, 0, 1, 2, 3, 4, 5];

function roadLength(data: BlockData): number {
  return (data['terrain'] || []).length * TNFS_POINTS_PER_CHUNK;
}

// Absolute positions (game axes, Y up) of the 11 vertices of a terrain row, in stored order A0, A1..A5, A6..A10, as
// `TriMap._terrain_row_vertices`
export function tnfsTerrainRow(data: BlockData, chunk: number, row: number): Point3[] {
  const offsets: Point3[] = data['terrain'][chunk]['rows'][row];
  const base: Point3 = data['road_spline'][chunk * TNFS_POINTS_PER_CHUNK + row]['position'];
  const vertices: Point3[] = [];
  for (let column = 0; column < ROW_VERTICES; column++) {
    const previous = column === 0 ? null : column === 1 || column === 6 ? 0 : column - 1;
    vertices.push(Pnt3.add(previous === null ? base : vertices[previous], offsets[column]));
  }
  return vertices;
}

// The area of road point `n`: the outline of its terrain chunk (to the next chunk's first row, a closed loop along
// the terrain's edges), its terrain row across the road and posts at its verges and barriers (the side normal is half
// the unit vector to the right)
export function tnfsAreaShapes(data: BlockData, n: number): TrackAreaShapes | null {
  const length = roadLength(data);
  if (n < 0 || n >= length) {
    return null;
  }
  const chunk = Math.floor(n / TNFS_POINTS_PER_CHUNK);
  const chunkCount = length / TNFS_POINTS_PER_CHUNK;
  const rows = [0, 1, 2, 3].map(row => tnfsTerrainRow(data, chunk, row));
  const next = chunk + 1 < chunkCount ? chunk + 1 : data['loop_chunk'] !== 0 ? 0 : null;
  if (next !== null) {
    rows.push(tnfsTerrainRow(data, next, 0));
  }
  // along the terrain's edges: across the first row, the right edge, back across the last row, the left edge
  const across = (row: Point3[]) => LEFT_TO_RIGHT.map(i => row[i]);
  const inner = rows.slice(1, -1);
  const outline = [
    ...across(rows[0]),
    ...inner.map(row => row[5]),
    ...across(rows[rows.length - 1]).reverse(),
    ...[...inner].reverse().map(row => row[10]),
    rows[0][10],
  ];
  const point = data['road_spline'][n];
  const right = Pnt3.scalarMult(point['side_normal'], 2);
  const at = (distance: number) => Pnt3.add(point['position'], Pnt3.scalarMult(right, distance));
  return {
    outline,
    slice: LEFT_TO_RIGHT.map(i => rows[n % TNFS_POINTS_PER_CHUNK][i]),
    posts: [
      { position: at(-point['left_verge']), kind: 'verge' },
      { position: at(point['right_verge']), kind: 'verge' },
      { position: at(-point['left_barrier']), kind: 'barrier' },
      { position: at(point['right_barrier']), kind: 'barrier' },
    ],
  };
}

// The road point a spatial edit handle belongs to: a road point's own, a terrain vertex's row (id "<chunk>/<row>/<A
// index>"), the one a prop is anchored to
export function tnfsHandleArea(data: BlockData, kind: string, id: string): number | null {
  if (kind === 'road_point') {
    return +id;
  }
  if (kind === 'terrain_vertex') {
    const [chunk, row] = id.split('/').map(x => +x);
    return chunk * TNFS_POINTS_PER_CHUNK + row;
  }
  if (kind === 'prop') {
    return data['props']?.[+id]?.['road_point_idx'] ?? null;
  }
  return null;
}

function propDescriptionIndex(data: BlockData, prop: BlockData): number {
  // the game takes it modulo the count (`TriMap.spatial_handle`)
  return prop['prop_descr_idx'] % Math.max((data['prop_descr'] || []).length, 1);
}

// The props anchored to the road points of the chunk of road point `n` (handle ids of the "prop" kind)
export function tnfsChunkProps(data: BlockData, n: number): { id: string; label: string }[] {
  const first = Math.floor(n / TNFS_POINTS_PER_CHUNK) * TNFS_POINTS_PER_CHUNK;
  return (data['props'] || [])
    .map((prop: BlockData, k: number) => ({ prop, k }))
    .filter(({ prop }: { prop: BlockData }) => {
      const point = prop['road_point_idx'];
      return point >= first && point < first + TNFS_POINTS_PER_CHUNK && point < roadLength(data);
    })
    .map(({ prop, k }: { prop: BlockData; k: number }) => {
      const type = (data['prop_descr']?.[propDescriptionIndex(data, prop)]?.['type'] || '').replace(/_/g, ' ');
      return { id: `${k}`, label: `#${k} ${type}, road point ${prop['road_point_idx']}` };
    });
}

// The data shown for a selected handle: a prop and its description; a terrain vertex; nothing for a road point (the
// area's sections show it)
export function tnfsHandlePanels(data: BlockData, kind: string, id: string): { title: string; path: string }[] {
  if (kind === 'prop') {
    const prop = data['props']?.[+id];
    if (!prop) {
      return [];
    }
    const description = propDescriptionIndex(data, prop);
    return [
      { title: `Prop #${id}`, path: `props/${id}` },
      { title: `Prop description ${description}`, path: `prop_descr/${description}` },
    ];
  }
  if (kind === 'terrain_vertex') {
    const [chunk, row, column] = id.split('/');
    return [{ title: `Terrain vertex A${column}`, path: `terrain/${chunk}/rows/${row}/${column}` }];
  }
  return [];
}
