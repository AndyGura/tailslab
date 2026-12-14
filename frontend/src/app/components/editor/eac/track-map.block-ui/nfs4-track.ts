import { Pnt3, Point3 } from '@gg-web-engine/core';
import { BlockData } from '../../types';
import type { TrackAreaShapes, TrackMapAdapter, TrackOverlay, TrackRoad, TrackSplinePoint } from './track-map-adapters';
import { Nfs4TrackMapEntity } from '../../../../../nfs-three-lib/nfs4-track-map-entity';
import { Nfs4TrackAreaComponent } from './nfs4-track-area/nfs4-track-area.component';
import { Nfs4TrackSourceComponent } from './nfs4-track-source/nfs4-track-source.component';
import { Nfs4PolygonPropertiesComponent } from './nfs4-polygon-properties/nfs4-polygon-properties.component';
import { fetchExportJson } from './track-export-files';
import { sliceAreaShapes, sliceRuns } from './track-slices';

// NFS4 tracks are 1 / 1.3 of their real size in the files: the converter exports them in meters, every position
// times this (`NFS4_TRACK_SCALE` of serializers/maps.py)
export const NFS4_TRACK_SCALE = 1.3;

function scaled(p: Point3): Point3 {
  return { x: p.x * NFS4_TRACK_SCALE, y: p.y * NFS4_TRACK_SCALE, z: p.z * NFS4_TRACK_SCALE };
}

// The road centre line of an NFS4 FRD track: the slice centres of its virtual road (`vroad` records, 8 per block),
// headed along their forward vector
export function nfs4SplinePoints(data: BlockData): TrackSplinePoint[] {
  return (data['vroad'] || []).map((v: any) => ({
    position: scaled(v.ref_point),
    orientation: Math.atan2(v.forward.x, v.forward.z),
  }));
}

// Shortcuts and cut-throughs of an NFS4 FRD track: a vroad record's `left_link` / `right_link` is the slice across
// its open side, where the other end of the shortcut joins the road (or the other part of a hairpin running side by
// side). A run of consecutive slices links a run of consecutive ones and both ends link each other: one straight road
// from the middle slice of each run to its link, mirrored runs once
export function nfs4Roads(data: BlockData): TrackRoad[] {
  const vroad: any[] = data['vroad'] || [];
  const runs: [number, number][][] = [];
  for (const field of ['right_link', 'left_link']) {
    let run: [number, number][] | null = null;
    vroad.forEach((v, i) => {
      const link = v[field];
      if (link === undefined || link < 0 || link >= vroad.length) {
        run = null;
        return;
      }
      const last: [number, number] | undefined = run ? run[run.length - 1] : undefined;
      if (run && last && last[0] === i - 1 && Math.abs(last[1] - link) === 1) {
        run.push([i, link]);
      } else {
        run = [[i, link]];
        runs.push(run);
      }
    });
  }
  const seen = new Set<string>();
  const roads: TrackRoad[] = [];
  for (const run of runs) {
    if (run.some(([slice, link]) => seen.has(`${link},${slice}`))) {
      continue;
    }
    run.forEach(([slice, link]) => seen.add(`${slice},${link}`));
    const [slice, link] = run[Math.floor(run.length / 2)];
    roads.push({ points: [scaled(vroad[slice].ref_point), scaled(vroad[link].ref_point)], closed: false });
  }
  return roads;
}

// Slices per block: block b owns the slices b * 8 .. b * 8 + its `num_slices` - 1, 8 but in the last block (nfs4.exe
// 0x439d60)
export const NFS4_SLICES_PER_BLOCK = 8;

// a vroad vector made a unit one (the files' are 63 / 64 long)
function unit(v: Point3): Point3 {
  const length = Pnt3.len(v);
  return length > 1e-9 ? Pnt3.scalarMult(v, 1 / length) : v;
}

// A point across slice `v` (file units), `distance` file units to the right of its centre, in metres
function across(v: any, distance: number): Point3 {
  return scaled(Pnt3.add(v.ref_point, Pnt3.scalarMult(unit(v.right), distance)));
}

// The road is a circuit: its last slice is near its first one (the files have no flag; as the editor's backend,
// resources/eac/maps/nfs4_spatial.py `nfs4_is_closed`)
export function nfs4IsClosed(data: BlockData): boolean {
  const vroad: any[] = data['vroad'] || [];
  return (
    vroad.length > 2 && Pnt3.dist(vroad[vroad.length - 1].ref_point, vroad[0].ref_point) < (4 * 6.0) / NFS4_TRACK_SCALE
  );
}

// The block of slice `n`
export function nfs4SliceBlock(n: number): number {
  return Math.floor(n / NFS4_SLICES_PER_BLOCK);
}

// The slices of block `b`
function blockSlices(data: BlockData, b: number): number[] {
  const count = (data['vroad'] || []).length;
  const first = b * NFS4_SLICES_PER_BLOCK;
  const n = data['blocks_headers']?.[b]?.num_slices ?? NFS4_SLICES_PER_BLOCK;
  return Array.from({ length: n }, (_, i) => first + i).filter(i => i < count);
}

// The slice of `slices` nearest to `p` (file units)
function nearestSlice(data: BlockData, p: Point3, slices: number[]): number | null {
  let best: number | null = null;
  let bestDistance = Infinity;
  for (const s of slices) {
    const distance = Pnt3.dist(data['vroad'][s].ref_point, p);
    if (distance < bestDistance) {
      best = s;
      bestDistance = distance;
    }
  }
  return best;
}

interface ExtraObjectEntry {
  // handle id of the "prop" kind
  id: string;
  block: number | null;
  // its chunk's path in the block
  path: string;
  index: number;
  header: any;
  object: any;
}

// The extra objects of the track, of the block chunks then the global ones
function extraObjects(data: BlockData): ExtraObjectEntry[] {
  const objects: ExtraObjectEntry[] = [];
  const add = (chunk: any, id: string, block: number | null, path: string) =>
    (chunk?.object_headers || []).forEach((header: any, index: number) =>
      objects.push({ id: `${id}/${index}`, block, path, index, header, object: chunk.objects[index] }),
    );
  (data['blocks'] || []).forEach((block: any, b: number) => {
    for (let c = 0; c < 4; c++) {
      add(block[`extra_objects_${c}`], `${b}/${c}`, b, `blocks/${b}/extra_objects_${c}`);
    }
  });
  for (let c = 0; c < 2; c++) {
    add(data[`global_objects_${c}`], `g${c}`, null, `global_objects_${c}`);
  }
  return objects;
}

// Where an extra object is (file units): its first keyframe if animated, the mean of the vertices of a static one
// (type 1, `pt` 0), else `pt` (resources/eac/maps/nfs4_spatial.py `nfs4_object_position`)
function objectPosition(header: any, object: any): Point3 {
  const keyframes = object?.anim_data?.keyframes || [];
  if (header.type === 3 && keyframes.length) {
    return keyframes[0].pt;
  }
  const vertices: Point3[] = object?.vertices || [];
  if (header.type === 1 && vertices.length) {
    return Pnt3.scalarMult(
      vertices.reduce((sum, v) => Pnt3.add(sum, v), Pnt3.O),
      1 / vertices.length,
    );
  }
  return header.pt;
}

// The block of an extra object: its own, the nearest block for a global one
function objectBlock(data: BlockData, entry: ExtraObjectEntry): number {
  if (entry.block !== null) {
    return entry.block;
  }
  const p = objectPosition(entry.header, entry.object);
  const headers: any[] = data['blocks_headers'] || [];
  let best = 0;
  headers.forEach((h, b) => {
    if (Pnt3.dist(h.position, p) < Pnt3.dist(headers[best].position, p)) {
      best = b;
    }
  });
  return best;
}

// `Nfs4XObjHeader.type`, as nfs4.exe draws the objects (0x436a20)
const OBJECT_TYPES: { [type: number]: string } = {
  1: 'static',
  2: 'billboard',
  3: 'animated',
  4: 'knockable',
  6: 'physics',
};

// The fields of an object header its panel shows: not `type`, the pointer slots and counts
const OBJECT_HEADER_FIELDS = ['index', 'facing', 'pt', 'size'];

function objectType(header: any): string {
  return OBJECT_TYPES[header.type] || `type ${header.type}`;
}

// The area of slice `n`: its block's road between its walls (the left and the right wall of its slices and of the
// next block's first one), the slice across from wall to wall, posts at its lanes' outer edges (verge) and walls
export function nfs4AreaShapes(data: BlockData, n: number): TrackAreaShapes | null {
  const vroad: any[] = data['vroad'] || [];
  if (n < 0 || n >= vroad.length) {
    return null;
  }
  const slices = blockSlices(data, nfs4SliceBlock(n));
  const next = slices[slices.length - 1] + 1;
  if (next < vroad.length) {
    slices.push(next);
  } else if (nfs4IsClosed(data)) {
    slices.push(0);
  }
  const v = vroad[n];
  return sliceAreaShapes(
    slices.map(s => vroad[s]),
    v,
    scaled(v.ref_point),
    across,
    s => ({
      left: s.left_wall,
      right: s.right_wall,
      leftLanes: s.left_lanes * s.left_lane_width,
      rightLanes: s.right_lanes * s.right_lane_width,
    }),
  );
}

// The polygon chunks of a block (`Nfs4TrkBlock`) in the order of the header's `polygon_chunk_sizes`: chunk c of a
// "terrain_polygon" handle "<block>/<c>/<k>" (resources/eac/maps/nfs4_spatial.py `NFS4_POLYGON_CHUNKS`)
export const NFS4_POLYGON_CHUNKS = [
  'polygons_low_res_track',
  'polygons_low_res_misc',
  'polygons_med_res_track',
  'polygons_med_res_misc',
  'polygons_high_res_track',
  'polygons_high_res_misc',
  'lanes',
  'polygons_objects_0',
  'polygons_objects_1',
  'polygons_objects_2',
  'polygons_objects_3',
];

// The slice a spatial edit handle belongs to: a slice's own, the AI lines', the slice of its block nearest to a
// vertex, the centre of a polygon, an object, a light or sound source
export function nfs4HandleArea(data: BlockData, kind: string, id: string): number | null {
  if (kind === 'road_point' || kind === 'ai_line' || kind === 'ai_line_reverse') {
    return +id;
  }
  if (kind === 'terrain_vertex') {
    const [b, i] = id.split('/').map(x => +x);
    const vertex = data['blocks']?.[b]?.vertices?.[i];
    return vertex ? nearestSlice(data, vertex, blockSlices(data, b)) : null;
  }
  if (kind === 'terrain_polygon') {
    const [b, c, k] = id.split('/').map(x => +x);
    const block = data['blocks']?.[b];
    const corners: Point3[] = (block?.[NFS4_POLYGON_CHUNKS[c]]?.[k]?.vertices || [])
      .map((v: number) => block.vertices?.[v])
      .filter((v: Point3 | undefined) => v);
    return corners.length
      ? nearestSlice(
          data,
          Pnt3.scalarMult(
            corners.reduce((sum, v) => Pnt3.add(sum, v), Pnt3.O),
            1 / corners.length,
          ),
          blockSlices(data, b),
        )
      : null;
  }
  if (kind === 'light' || kind === 'sound') {
    const [b, k] = id.split('/').map(x => +x);
    const source = data['blocks']?.[b]?.[kind === 'light' ? 'lightsrc' : 'soundsrc']?.[k];
    return source ? nearestSlice(data, source.position, blockSlices(data, b)) : null;
  }
  if (kind === 'prop') {
    const entry = extraObjects(data).find(o => o.id === id);
    return entry
      ? nearestSlice(data, objectPosition(entry.header, entry.object), blockSlices(data, objectBlock(data, entry)))
      : null;
  }
  return null;
}

// The extra objects of the block of slice `n` (the global ones nearest to it too)
export function nfs4BlockProps(data: BlockData, n: number): { id: string; label: string }[] {
  const b = nfs4SliceBlock(n);
  return extraObjects(data)
    .filter(entry => objectBlock(data, entry) === b)
    .map(entry => ({
      id: entry.id,
      label: `${entry.block === null ? 'Global ' : ''}#${entry.id} ${objectType(entry.header)}`,
    }));
}

// The data of a selected handle: an object's header, its keyframes or physics, its collision reference; a vertex; a
// light or sound source's position and the fields its section (`Nfs4TrackSourceComponent`) does not show; nothing for
// a slice (the area's sections show it) or the AI lines (other files')
export function nfs4HandlePanels(
  data: BlockData,
  kind: string,
  id: string,
): { title: string; path: string; fields?: string[] }[] {
  if (kind === 'prop') {
    const entry = extraObjects(data).find(o => o.id === id);
    if (!entry) {
      return [];
    }
    // not its type: it picks the layout of the object's animation / physics data (the title names it)
    const panels: { title: string; path: string; fields?: string[] }[] = [
      {
        title: `Object ${id} (${objectType(entry.header)})`,
        path: `${entry.path}/object_headers/${entry.index}`,
        fields: OBJECT_HEADER_FIELDS,
      },
    ];
    if (entry.header.type === 3 && entry.object?.anim_data) {
      panels.push({ title: 'Animation', path: `${entry.path}/objects/${entry.index}/anim_data` });
    }
    if (entry.header.type === 6 && entry.object?.special_data) {
      panels.push({ title: 'Physics', path: `${entry.path}/objects/${entry.index}/special_data` });
    }
    // a global object's index names no collision reference of a block
    const refBlock = entry.block;
    if (entry.header.type === 4 && refBlock != null && data['blocks']?.[refBlock]?.xobj?.[entry.header.index]) {
      panels.push({ title: 'Collision reference', path: `blocks/${refBlock}/xobj/${entry.header.index}` });
    }
    return panels;
  }
  if (kind === 'terrain_vertex') {
    const [b, i] = id.split('/');
    return [{ title: `Vertex ${i} of block ${b}`, path: `blocks/${b}/vertices/${i}` }];
  }
  if (kind === 'light' || kind === 'sound') {
    const [b, k] = id.split('/');
    const field = kind === 'light' ? 'lightsrc' : 'soundsrc';
    const title = `${kind === 'light' ? 'Light' : 'Sound'} source ${k} of block ${b}`;
    return [
      { title, path: `blocks/${b}/${field}/${k}`, fields: kind === 'light' ? ['position', 'unk'] : ['position'] },
    ];
  }
  return [];
}

// An AI line as the serializer writes it with the chunks ("ai_line.json" of spdFA.bin, "ai_line_reverse.json" of
// spdRA.bin: game axes, metres), no line without the file
async function loadAiLine(serializedPaths: string[], name: string): Promise<TrackRoad[]> {
  try {
    // written again after every change
    const loaded = await fetchExportJson(serializedPaths, name);
    return loaded?.points?.length ? [{ points: loaded.points, closed: loaded.closed }] : [];
  } catch (err) {
    console.warn(`Could not load ${name}`, err);
    return [];
  }
}

// The AI line of spdFA.bin (its target lateral offsets, nfs4.exe 0x41c590), the lanes' centres (the car reset's free
// spots and the grid, nfs4.exe 0x448c20 / 0x444700: i x width + width / 2 right of the centre, -i x width - width / 2
// left of it) and the walls (the AI's road borders)
export async function nfs4Overlays(data: BlockData, serializedPaths: string[]): Promise<TrackOverlay[]> {
  const vroad: any[] = data['vroad'] || [];
  const closed = nfs4IsClosed(data);
  const lanes: TrackRoad[] = [];
  for (let i = 0; i < 4; i++) {
    lanes.push(
      ...sliceRuns(vroad.length, closed, s =>
        i < vroad[s].right_lanes ? across(vroad[s], (i + 0.5) * vroad[s].right_lane_width) : null,
      ),
      ...sliceRuns(vroad.length, closed, s =>
        i < vroad[s].left_lanes ? across(vroad[s], -(i + 0.5) * vroad[s].left_lane_width) : null,
      ),
    );
  }
  const [aiLine, reverseLine] = await Promise.all([
    loadAiLine(serializedPaths, 'ai_line.json'),
    loadAiLine(serializedPaths, 'ai_line_reverse.json'),
  ]);
  return [
    {
      key: 'ai_line',
      title: 'AI line',
      description:
        "The AI cars' line of spdFA.bin: a lateral offset from each slice centre along its right vector (nfs4.exe " +
        '0x41c590); moved in the "AI line" edit mode',
      color: 0xff7043,
      lines: aiLine,
    },
    {
      key: 'ai_line_reverse',
      title: 'AI line (reversed)',
      description:
        "The AI cars' line of the reversed race, spdRA.bin (nfs4.exe 0x41c4c0 loads it instead of spdFA.bin): the " +
        'same offsets along the slices\' right vectors; moved in the "AI line (reversed)" edit mode',
      color: 0xba68c8,
      lines: reverseLine,
    },
    {
      key: 'lanes',
      title: 'Lanes',
      description:
        "The centres of the slices' lanes, by their counts and widths: where the car reset looks for a free spot " +
        '(nfs4.exe 0x448c20) and the grid stands (0x444700)',
      color: 0x66bb6a,
      lines: lanes,
    },
    {
      key: 'walls',
      title: 'Road borders',
      description: "The slices' left and right walls: the AI's road borders (nfs4.exe 0x41ad10)",
      color: 0xe57373,
      lines: [
        ...sliceRuns(vroad.length, closed, s => across(vroad[s], -vroad[s].left_wall)),
        ...sliceRuns(vroad.length, closed, s => across(vroad[s], vroad[s].right_wall)),
      ],
    },
  ];
}

// NFS4's FRD track blocks store their position in `blocks_headers[i].position` (a separate array
// from the block bodies in `blocks`), unlike NFS3 where each block carries its own `position` inline.
// The road spline is the virtual road's slice centres, the other roads its shortcuts. The editor exports a chunk per
// block as the map shows it (`Nfs4FrdMapSerializer.serialize_chunks`, with the AI lines and the glow texture), drawn by
// the game's entity (billboards, light glows)
export const NFS4_TRACK_ADAPTER: TrackMapAdapter = {
  chunkPositions: data =>
    (data['blocks_headers'] || []).map((h: any) => ({
      x: h.position.x * NFS4_TRACK_SCALE,
      y: h.position.y * NFS4_TRACK_SCALE,
      z: h.position.z * NFS4_TRACK_SCALE,
    })),
  splinePoints: nfs4SplinePoints,
  roads: nfs4Roads,
  isClosed: nfs4IsClosed,
  // `Tr0.QFS`, the night track's own or the day one (Nfs4FrdMapSerializer)
  textureArchive: 'nfs4_track_textures',
  hasSkybox: false,
  mapEntity: (mapGraph, options) => new Nfs4TrackMapEntity(mapGraph, options),
  pointsPerChunk: NFS4_SLICES_PER_BLOCK,
  areaComponent: Nfs4TrackAreaComponent,
  commonFields: ['unk', 'num_blocks', 'num_vroad'],
  areaShapes: nfs4AreaShapes,
  handleArea: nfs4HandleArea,
  areaHandles: {
    kind: 'prop',
    title: n => `Props of block ${nfs4SliceBlock(n)}`,
    list: nfs4BlockProps,
  },
  handlePanels: nfs4HandlePanels,
  // a light's glow, a sound source's sound
  handleComponent: kind => (kind === 'light' || kind === 'sound' ? Nfs4TrackSourceComponent : null),
  overlays: nfs4Overlays,
  polygonComponent: kind => (kind === 'terrain_polygon' ? Nfs4PolygonPropertiesComponent : null),
};
