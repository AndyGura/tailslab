import { Point3 } from '@gg-web-engine/core';
import { BlockData } from '../../types';
import type {
  TrackAreaShapes,
  TrackLayout,
  TrackMapAdapter,
  TrackOverlay,
  TrackRoad,
  TrackSplinePoint,
} from './track-map-adapters';
import { Nfs2TrackMapEntity } from '../../../../../nfs-three-lib/nfs2-track-map-entity';
import { Nfs2TrackAreaComponent } from './nfs2-track-area/nfs2-track-area.component';
import { Nfs2PolygonPropertiesComponent } from './nfs2-polygon-properties/nfs2-polygon-properties.component';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { fetchExportJson, layoutExtra } from './track-export-files';
import { keyedSliceRuns, roadOutline, sliceAcross, sliceRuns } from './track-slices';

// NFS2 / NFS2 SE TRK (resources/eac/maps/nfs2.py `TrkMap`): blocks of 8 slices; the slices (the road the physics and
// the AI walk) are the COL file's collision_data, which `TrkMapSerializer.serialize_chunks` writes to
// "track_route.json" (`nfs2_track_route`) with what the editor draws of them
export const NFS2_SLICES_PER_BLOCK = 8;

// A slice of "track_route.json": its centre, heading, unit-ish vector to the right (127 / 128 long), its borders and
// lanes, its block
export interface Nfs2Slice extends TrackSplinePoint {
  right: Point3;
  left_border: number;
  right_border: number;
  left_count: number;
  right_count: number;
  left_lane_width: number;
  right_lane_width: number;
  block: number;
  // the lane the AI racers prefer (the AI lanes file, `Nfs2AiLanes`), 0 none
  ai_lane: number;
}

// What the NFS2 layout holds besides: the AI lanes file the slices' `ai_lane` come from
interface Nfs2LayoutExtra {
  aiLanesFile: string | null;
}

// The point `distance` m to the right of the slice's centre (left for a negative one)
function across(slice: Nfs2Slice, distance: number): Point3 {
  return sliceAcross(slice.position, slice.right, distance);
}

// The slices of the block of slice `n` and the first one after it (closing its outline)
function blockSlices(slices: Nfs2Slice[], n: number): Nfs2Slice[] {
  const block = slices[n].block;
  const own = slices.filter(s => s.block === block);
  const last = slices.indexOf(own[own.length - 1]);
  return [...own, slices[(last + 1) % slices.length]];
}

// The area of slice `n`: its block's road between the borders (outline), the slice from border to border, posts at the
// borders (where the walls are: 'barrier') and at the outer edges of the lanes ('verge')
export function nfs2AreaShapes(data: BlockData, n: number, points: TrackSplinePoint[]): TrackAreaShapes | null {
  const slices = points as Nfs2Slice[];
  const slice = slices[n];
  if (!slice?.right) {
    return null;
  }
  const ofBlock = blockSlices(slices, n);
  const posts: TrackAreaShapes['posts'] = [
    { position: across(slice, -slice.left_border), kind: 'barrier' },
    { position: across(slice, slice.right_border), kind: 'barrier' },
  ];
  if (slice.left_count) {
    posts.push({ position: across(slice, -slice.left_count * slice.left_lane_width), kind: 'verge' });
  }
  if (slice.right_count) {
    posts.push({ position: across(slice, slice.right_count * slice.right_lane_width), kind: 'verge' });
  }
  return {
    outline: roadOutline(
      ofBlock.map(s => across(s, -s.left_border)),
      ofBlock.map(s => across(s, s.right_border)),
    ),
    slice: [across(slice, -slice.left_border), slice.position, across(slice, slice.right_border)],
    posts,
  };
}

// The lanes of a slice, as nfs2sen.exe places the traffic (AI_TrafficSpawn 0x42ae80, the COL record's `lanes`): right
// lane k (0 the nearest) `right_lane_width` x (k + 1) - `right_lane_width` / 2 right of the slice line, left lane k as
// far left. Key "l<k>" / "r<k>"
export function nfs2LanePositions(slice: Nfs2Slice): { lane: string; position: Point3 }[] {
  const lanes = [];
  for (let k = 0; k < slice.left_count; k++) {
    lanes.push({
      lane: `l${k}`,
      position: across(slice, -(slice.left_lane_width * (k + 1) - slice.left_lane_width / 2)),
    });
  }
  for (let k = 0; k < slice.right_count; k++) {
    lanes.push({
      lane: `r${k}`,
      position: across(slice, slice.right_lane_width * (k + 1) - slice.right_lane_width / 2),
    });
  }
  return lanes;
}

// Where the AI racers' preferred lane `lane` is at a slice (the AI lanes file's numbering: 0..6 left of the slice line,
// 6 the nearest; 7..13 right of it, 7 the nearest), null for no preference or a lane the slice does not have
export function nfs2AiLanePosition(slice: Nfs2Slice, lane: number): Point3 | null {
  const key = lane >= 1 && lane <= 6 ? `l${6 - lane}` : lane >= 7 && lane <= 13 ? `r${lane - 7}` : null;
  return nfs2LanePositions(slice).find(l => l.lane === key)?.position ?? null;
}

// The races an AI lanes file is read in: nfs2sen.exe AiSpeeds_Init 0x42f070 loads TR<nn>.QPL in the simulation style,
// TR<nn>.QAL in the others (arcade), TR<nn>B.* in a backward race (the raw .PLN / .ALN copies are not read)
export function nfs2AiLanesRaces(file: string | null | undefined): string {
  const match = /^(.*?)\.([^.]*)$/.exec(file || '');
  if (!match) {
    return 'no AI lanes file';
  }
  const extension = match[2].toUpperCase();
  const style = ['QPL', 'PLN'].includes(extension) ? 'simulation' : ['QAL', 'ALN'].includes(extension) ? 'arcade' : '';
  const direction = match[1].toUpperCase().endsWith('B') ? 'backward' : 'forward';
  const read = ['QPL', 'QAL'].includes(extension) ? '' : ', a raw copy the game does not read';
  return style ? `${file}: ${style} races, ${direction}${read}` : `${file}`;
}

// The lanes along the track: a line per run of slices having the lane, the left (oncoming) and right ones as two
// overlays; a lane all around the loop is closed
export function nfs2LaneOverlays(slices: Nfs2Slice[], aiLanesFile?: string | null): TrackOverlay[] {
  // the lanes of a side, the nearest first, as far out as a slice has them
  const sideLanes = (side: 'l' | 'r', count: (slice: Nfs2Slice) => number) =>
    Array.from({ length: Math.max(0, ...slices.map(count)) }, (_, k) => `${side}${k}`);
  const keys = [...sideLanes('l', s => s.left_count), ...sideLanes('r', s => s.right_count)];
  const positions = slices.map(slice => new Map(nfs2LanePositions(slice).map(l => [l.lane, l.position])));
  const roads: { [side: string]: TrackRoad[] } = { l: [], r: [] };
  for (const { key, road } of keyedSliceRuns(slices.length, keys, true, (s, lane) => positions[s].get(lane) ?? null)) {
    roads[key[0]].push(road);
  }
  const description =
    "The middles of the slices' lanes (the COL's `lanes`, `left_lane_width`, `right_lane_width`), where nfs2sen.exe " +
    'places the traffic and the AI racers pick their lane (AI_TrafficSpawn 0x42ae80, AI_LaneTarget 0x4284e0)';
  // the AI racers' lanes: a line per run of slices with a preference
  const racing = sliceRuns(slices.length, false, s => nfs2AiLanePosition(slices[s], slices[s].ai_lane));
  const races = nfs2AiLanesRaces(aiLanesFile);
  const none = slices.every(slice => !slice.ai_lane)
    ? ' It names none: in these races the racers vote for no lane.'
    : '';
  return [
    { key: 'nfs2_right_lanes', title: 'Lanes right', description, color: 0x66bb6a, lines: roads['r'] },
    { key: 'nfs2_left_lanes', title: 'Lanes left', description, color: 0xd4a05a, lines: roads['l'] },
    {
      key: 'nfs2_ai_lane',
      title: `AI racers lane (${races})`,
      description:
        `The lane the AI racers prefer at each slice, from the AI lanes file picked in "Linked files" (${races}), ` +
        'where it names one: they vote for it some slices ahead, 0 is no preference (AI_VoteFileLane 0x42a9d0).' +
        none,
      color: 0x4fc3f7,
      lines: racing,
    },
  ];
}

// The blocks of the TRK in block order (chunk index), with their path in the data
export function nfs2Blocks(data: BlockData): { path: string; block: BlockData }[] {
  return (data['superblocks'] || []).flatMap((sb: BlockData, s: number) =>
    (sb['blocks'] || []).map((block: BlockData, k: number) => ({ path: `superblocks/${s}/blocks/${k}`, block })),
  );
}

// the prop lists the game draws (resources/eac/maps/nfs2_spatial.py PROP_LISTS)
const NFS2_PROP_LISTS = ['props_7', 'props_18', 'props_19'];

// the key of the position data of each prop type (the block `PropExtraDataRecord.position` picks by `type`)
const NFS2_PROP_POSITION_KEYS: { [type: string]: string } = {
  static_prop: 'x',
  animated_prop: 'frames',
  special_prop: 'position',
};

// The placed props of a block (handle ids of the "prop" kind "<block>/<extrablock>/<record>"), as
// resources/eac/maps/nfs2_spatial.py `prop_records`: not a record whose position is of another type's block (its
// `type` changed alone in the Data view)
function blockPropRecords(block: BlockData): { e: number; r: number; record: BlockData }[] {
  return (block['extrablocks'] || []).flatMap((eb: BlockData, e: number) =>
    NFS2_PROP_LISTS.includes(eb['type'])
      ? (eb['data_records']['data'] || [])
          .map((record: BlockData, r: number) => ({ e, r, record }))
          .filter(({ record }: { record: BlockData }) => {
            const position = record['position']?.['data'];
            const key = NFS2_PROP_POSITION_KEYS[record['type']];
            return !!key && position?.[key] !== undefined && (key !== 'frames' || position['frames'].length > 0);
          })
      : [],
  );
}

// the kinds of the TRK blocks' point records (sound sources, type 10 points): handle ids "<block>/<extrablock>/<record>"
const NFS2_POINT_KINDS: { [kind: string]: string } = { sound: 'Sound source', point_10: 'Point (type 10)' };

// The road point a handle belongs to: a slice's own, a block's first slice for its vertices, props and points, the
// slice of its block nearest to a terrain polygon (handle id "<block>/<set>/<polygon>", its position the centre of its
// corners: export axes [x, z, y]) of the layout's slices (the COL's props: none, their block is not in the TRK)
export function nfs2HandleArea(
  data: BlockData,
  kind: string,
  id: string,
  layout?: TrackLayout | null,
  handle?: SpatialHandle,
): number | null {
  if (kind === 'road_point') {
    return +id;
  }
  const b = +id.split('/')[0];
  if (kind === 'terrain_polygon' && handle) {
    const [x, z, y] = handle.position;
    const slices = (layout?.splinePoints || []) as Nfs2Slice[];
    let nearest = -1;
    let distance = Infinity;
    for (let n = 0; n < slices.length; n++) {
      const p = slices[n].position;
      const d = (p.x - x) ** 2 + (p.y - y) ** 2 + (p.z - z) ** 2;
      if (slices[n].block === b && d < distance) {
        [nearest, distance] = [n, d];
      }
    }
    if (nearest >= 0) {
      return nearest;
    }
  }
  if (kind === 'terrain_vertex' || kind === 'terrain_polygon' || kind === 'prop' || kind in NFS2_POINT_KINDS) {
    return nfs2Blocks(data)[b]?.block['first_slice'] ?? b * NFS2_SLICES_PER_BLOCK;
  }
  return null;
}

// The props of the block of slice `n`
export function nfs2BlockProps(data: BlockData, n: number): { id: string; label: string }[] {
  const b = Math.floor(n / NFS2_SLICES_PER_BLOCK);
  const block = nfs2Blocks(data)[b]?.block;
  return block
    ? blockPropRecords(block).map(({ e, r, record }) => ({
        id: `${b}/${e}/${r}`,
        label: `#${r} ${record['type'].replace(/_/g, ' ')}, model ${record['prop_descr_idx']}`,
      }))
    : [];
}

// The data of a selected handle: a prop (a special prop's track object too), a terrain vertex, a sound source or type
// 10 point; nothing for the COL's kinds (the area's sections show a slice)
export function nfs2HandlePanels(data: BlockData, kind: string, id: string): { title: string; path: string }[] {
  const parts = id.split('/').map(x => +x);
  const entry = nfs2Blocks(data)[parts[0]];
  if (!entry) {
    return [];
  }
  if (kind === 'terrain_vertex') {
    return [{ title: `Vertex ${parts[1]} of block ${parts[0]}`, path: `${entry.path}/vertices/${parts[1]}` }];
  }
  if (kind === 'prop') {
    const [b, e, r] = parts;
    const record = entry.block['extrablocks']?.[e]?.['data_records']?.['data']?.[r];
    if (!record) {
      return [];
    }
    const panels = [
      { title: `Prop ${r} of block ${b}`, path: `${entry.path}/extrablocks/${e}/data_records/data/${r}` },
    ];
    if (record['type'] === 'special_prop') {
      const special = record['position']['data']['special_idx'] & 0xff;
      const objects = (entry.block['extrablocks'] || []).findIndex((eb: BlockData) => eb['type'] === 'track_objects');
      if (objects >= 0 && entry.block['extrablocks'][objects]['data_records']['data'][special]) {
        panels.push({
          title: `Track object ${special}`,
          path: `${entry.path}/extrablocks/${objects}/data_records/data/${special}`,
        });
      }
    }
    return panels;
  }
  if (kind in NFS2_POINT_KINDS) {
    const [b, e, r] = parts;
    return [
      {
        title: `${NFS2_POINT_KINDS[kind]} ${r} of block ${b}`,
        path: `${entry.path}/extrablocks/${e}/data_records/data/${r}`,
      },
    ];
  }
  return [];
}

// NFS2 TRK and NFS2 SE TRK: one chunk per block, written as the editor loads them (`serialize_chunks`); the layout
// (block positions, the COL's slices) from "track_route.json"; textures of the QFS, props of the TRK and the COL
export const NFS2_TRACK_ADAPTER: TrackMapAdapter = {
  loadLayout: async (serializedPaths: string[]): Promise<TrackLayout> => {
    // written again after an edit or a linked file pick, at the same path
    const route = (await fetchExportJson(serializedPaths, 'track_route.json')) || {
      chunks: [],
      points: [],
      closed: true,
      roads: [],
    };
    const extra: Nfs2LayoutExtra = { aiLanesFile: route.ai_lanes_file ?? null };
    return {
      chunkPositions: route.chunks,
      splinePoints: route.points,
      isClosed: route.closed,
      roads: route.roads || [],
      extra,
    };
  },
  textureArchive: 'nfs2_track_textures',
  hasSkybox: true,
  mapEntity: (mapGraph, options) => new Nfs2TrackMapEntity(mapGraph, options),
  pointsPerChunk: NFS2_SLICES_PER_BLOCK,
  areaComponent: Nfs2TrackAreaComponent,
  areaShapes: nfs2AreaShapes,
  handleArea: nfs2HandleArea,
  areaHandles: {
    kind: 'prop',
    title: n => `Props of block ${Math.floor(n / NFS2_SLICES_PER_BLOCK)}`,
    list: nfs2BlockProps,
  },
  handlePanels: nfs2HandlePanels,
  polygonComponent: kind => (kind === 'terrain_polygon' ? Nfs2PolygonPropertiesComponent : null),
  // of the layout's slices (`loadLayout` read them just before)
  overlays: async (_data, _serializedPaths, layout) =>
    nfs2LaneOverlays((layout?.splinePoints || []) as Nfs2Slice[], layoutExtra<Nfs2LayoutExtra>(layout)?.aiLanesFile),
};
