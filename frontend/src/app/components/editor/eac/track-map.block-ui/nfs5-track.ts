import { Pnt3, Point3 } from '@gg-web-engine/core';
import { BlockData } from '../../types';
import type {
  TrackAreaShapes,
  TrackLayout,
  TrackMapAdapter,
  TrackOverlay,
  TrackRoad,
  TrackSplinePoint,
} from './track-map-adapters';
import { Nfs5TrackMapEntity } from '../../../../../nfs-three-lib/nfs5-track-map-entity';
import { Nfs5TrackAreaComponent } from './nfs5-track-area/nfs5-track-area.component';
import { Nfs5TrackSoundComponent } from './nfs5-track-sound/nfs5-track-sound.component';
import { Nfs5TrackSceneElementComponent } from './nfs5-track-scene-element/nfs5-track-scene-element.component';

// What the NFS5 adapter reads of `track_layout.json` besides the chunks and the route (`TrackLayout.extra`)
export interface Nfs5LayoutExtra {
  // the sections of the road spline, [first slice, last slice] (`nfs5_spline_sections`)
  sections: [number, number][];
  // the chunk of every article, null for a template (`nfs5_track_chunks`)
  articleChunks: (number | null)[];
}

// The layout the serializer writes with the chunks (`track_layout.json`, `_write_track_layout`: CRP coordinates, Y up):
// the chunks' positions, the race route's slices with the slice and the chunk of each, the other roads, the sections
// and the chunk of every article
export async function nfs5LoadLayout(serializedPaths: string[]): Promise<TrackLayout> {
  const path = serializedPaths.find(x => x.endsWith('track_layout.json'));
  // written again after every change
  const layout = path ? await (await fetch(path, { cache: 'no-store' })).json() : { chunks: [], closed: false };
  const extra: Nfs5LayoutExtra = { sections: layout.sections || [], articleChunks: layout.article_chunks || [] };
  return {
    chunkPositions: layout.chunks.map((c: any) => c.position),
    splinePoints: layout.route?.length
      ? layout.route
      : layout.chunks.map((c: any, chunk: number) => ({ position: c.position, orientation: c.orientation, chunk })),
    isClosed: layout.closed,
    roads: layout.roads || [],
    extra,
  };
}

function layoutExtra(layout?: TrackLayout | null): Nfs5LayoutExtra {
  return layout?.extra || { sections: [], articleChunks: [] };
}

// The parts of a CRP article of an identifier ("esaB", "rt", "fe"...), with their index in the article's parts
export function nfs5Parts(article: BlockData, identifier: string): { index: number; part: BlockData }[] {
  return (article?.['parts'] || [])
    .map((x: any, index: number) => ({ index, part: x?.data }))
    .filter((x: any) => x.part?.identifier === identifier);
}

// The name of an article (its "emaN" part)
export function nfs5ArticleName(article: BlockData, index: number): string {
  return (nfs5Parts(article, 'emaN')[0]?.part?.data ?? `article_${index}`).trim();
}

// A Base `tag` as text: 4 characters in memory order, the zeros dropped
export function nfs5TagText(tag: any): string {
  const bytes: number[] = tag?.['$bytes'] || (Array.isArray(tag) ? tag : []);
  return String.fromCharCode(...bytes.filter(b => b !== 0));
}

// The article's placing `rt` (level of detail, frame and damage 0, else its first one), null without one
// (`nfs5_article_transform`)
export function nfs5ArticleTransform(article: BlockData): number[] | null {
  const transforms = nfs5Parts(article, 'rt');
  const placing = transforms.find(t => !Object.values(t.part.part_info || {}).some(v => v)) || transforms[0];
  return placing ? placing.part.data : null;
}

// A point of an article moved by its `rt` (row vectors: x' = m0 x + m4 y + m8 z + m12)
export function nfs5TransformPoint(m: number[] | null, p: Point3): Point3 {
  if (!m) {
    return p;
  }
  return {
    x: m[0] * p.x + m[4] * p.y + m[8] * p.z + m[12],
    y: m[1] * p.x + m[5] * p.y + m[9] * p.z + m[13],
    z: m[2] * p.x + m[6] * p.y + m[10] * p.z + m[14],
  };
}

// The slices of the road spline ("DmiS") and the index of their common part
export function nfs5Slices(data: BlockData): { part: number; slices: any[] } {
  const parts: any[] = data?.['common_parts'] || [];
  const part = parts.findIndex(x => x?.data?.identifier === 'DmiS');
  return { part, slices: part >= 0 ? parts[part].data.data || [] : [] };
}

// The slice counts of the sections of "TmiS" (one section without it)
function sectionRuns(data: BlockData, count: number): [number, number][] {
  const lengths: number[] = (data?.['common_parts'] || []).find((x: any) => x?.data?.identifier === 'TmiS')?.data
    ?.data || [count];
  const runs: [number, number][] = [];
  let at = 0;
  for (const length of lengths.length >= 2 ? lengths : [count]) {
    runs.push([at, Math.min(at + length, count) - 1]);
    at += length;
  }
  return runs.filter(([first, last]) => last >= first);
}

// The articles of the track's objects (`nfs5_track_props`): an object tag, not a template (Base flags 0x8000 with a
// `rt` part 0)
export function nfs5Props(data: BlockData): number[] {
  return (data?.['articles'] || [])
    .map((article: any, i: number) => ({ article, i }))
    .filter(({ article }: any) => {
      const base = nfs5Parts(article, 'esaB')[0]?.part?.data;
      const template =
        base &&
        base.flags & 0x8000 &&
        nfs5Parts(article, 'rt').some(t => !Object.values(t.part.part_info || {}).some(v => v));
      return base && !template && nfs5TagText(base.tag) !== '';
    })
    .map(({ i }: any) => i);
}

// Where an object is: its placing `rt`, else the centre of its sphere (`_prop_place` of nfs5_spatial.py)
export function nfs5PropPosition(article: BlockData): Point3 {
  const m = nfs5ArticleTransform(article);
  if (m) {
    return { x: m[12], y: m[13], z: m[14] };
  }
  return nfs5Parts(article, 'esaB')[0]?.part?.data?.centre ?? Pnt3.O;
}

// The road point (race route index) of slice `slice`, or the one nearest to `position` (CRP coordinates) for a slice
// off the route or no slice
export function nfs5RoutePoint(
  splinePoints: TrackSplinePoint[],
  slice: number | null,
  position: Point3 | null,
): number | null {
  if (slice !== null) {
    const index = splinePoints.findIndex(p => p.slice === slice);
    if (index >= 0) {
      return index;
    }
  }
  if (!position) {
    return null;
  }
  let best: number | null = null;
  let bestDistance = Infinity;
  splinePoints.forEach((p, i) => {
    const distance = (p.position.x - position.x) ** 2 + (p.position.z - position.z) ** 2;
    if (distance < bestDistance) {
      best = i;
      bestDistance = distance;
    }
  });
  return best;
}

// A point across slice `s`: `distance` metres right of its centre along its right vector (x / z)
function across(s: any, distance: number): Point3 {
  const length = Math.hypot(s.right.x, s.right.z) || 1;
  return {
    x: s.position.x + (s.right.x / length) * distance,
    y: s.position.y,
    z: s.position.z + (s.right.z / length) * distance,
  };
}

// The slice of road point `n` (the route's, else the point itself)
function areaSlice(data: BlockData, splinePoints: TrackSplinePoint[], n: number): any | null {
  const slice = splinePoints[n]?.slice;
  return slice !== undefined ? (nfs5Slices(data).slices[slice] ?? null) : null;
}

// The area of road point `n`: the road of its chunk between its edges (`left_half_width`, `right_half_width` of the
// chunk's slices), its slice across from edge to edge, posts at the outer edges of its lanes (verge) and at the road
// edges (barrier)
export function nfs5AreaShapes(data: BlockData, n: number, splinePoints: TrackSplinePoint[]): TrackAreaShapes | null {
  const slice = areaSlice(data, splinePoints, n);
  if (!slice) {
    return null;
  }
  const { slices } = nfs5Slices(data);
  const chunk = splinePoints[n].chunk;
  const run = splinePoints
    .filter(p => p.chunk === chunk && p.slice !== undefined && slices[p.slice!])
    .map(p => slices[p.slice!]);
  const left = run.map(s => across(s, -s.left_half_width));
  const right = run.map(s => across(s, s.right_half_width));
  return {
    outline: run.length > 1 ? [...right, ...[...left].reverse(), right[0]] : [],
    slice: [across(slice, -slice.left_half_width), slice.position, across(slice, slice.right_half_width)],
    posts: [
      { position: across(slice, -slice.left_lanes * slice.left_lane_width), kind: 'verge' },
      { position: across(slice, slice.right_lanes * slice.right_lane_width), kind: 'verge' },
      { position: across(slice, -slice.left_half_width), kind: 'barrier' },
      { position: across(slice, slice.right_half_width), kind: 'barrier' },
    ],
  };
}

// The road point of a selected handle: a slice's (the road, the AI lines), else the one nearest to the handle (an
// object, a light, a sound source, a vertex)
export function nfs5HandleArea(
  kind: string,
  id: string,
  splinePoints: TrackSplinePoint[],
  position: Point3 | null,
): number | null {
  const slice = kind === 'road_point' || kind === 'ai_line' || kind === 'ai_line_reverse' ? +id : null;
  return nfs5RoutePoint(splinePoints, slice, position);
}

// The objects of the chunk of road point `n`
export function nfs5ChunkProps(
  data: BlockData,
  n: number,
  layout?: TrackLayout | null,
): { id: string; label: string }[] {
  const chunk = layout?.splinePoints[n]?.chunk;
  const chunks = layoutExtra(layout).articleChunks;
  const articles: any[] = data?.['articles'] || [];
  return nfs5Props(data)
    .filter(i => chunks[i] === chunk)
    .map(i => ({
      id: `${i}`,
      label: `#${i} ${nfs5ArticleName(articles[i], i)} (${nfs5TagText(nfs5Parts(articles[i], 'esaB')[0].part.data.tag)})`,
    }));
}

// The data of a selected handle: an object's Base (its tag in the title, flags, sphere centre, box), a light's
// effect part, a vertex; a slice's is in the area's sections, the AI lines' and the sounds' in other files (the sound's
// section: `Nfs5TrackSoundComponent`)
export function nfs5HandlePanels(
  data: BlockData,
  kind: string,
  id: string,
): { title: string; path: string; fields?: string[] }[] {
  const articles: any[] = data?.['articles'] || [];
  if (kind === 'prop') {
    const i = +id;
    const article = articles[i];
    const base = nfs5Parts(article, 'esaB')[0];
    if (!base) {
      return [];
    }
    return [
      {
        title: `Object #${i} ${nfs5ArticleName(article, i)} (${nfs5TagText(base.part.data.tag)})`,
        path: `articles/${i}/parts/${base.index}/data/data`,
        fields: ['flags', 'centre', 'box_min', 'box_max'],
      },
    ];
  }
  if (kind === 'light') {
    const [i, n] = id.split('/').map(x => +x);
    const effect = nfs5Parts(articles[i], 'fe').filter(e => e.part.data.unk0 === 2)[n];
    return effect
      ? [
          {
            title: `Light ${n} of #${i} ${nfs5ArticleName(articles[i], i)}`,
            path: `articles/${i}/parts/${effect.index}/data/data`,
            fields: ['unk0', 'position', 'width'],
          },
        ]
      : [];
  }
  return [];
}

// Runs of consecutive slices of each section having a point (`at` null: none there) as lines
function sectionLines(sections: [number, number][], closed: boolean, at: (s: number) => Point3 | null): TrackRoad[] {
  const lines: TrackRoad[] = [];
  for (const [first, last] of sections) {
    let run: Point3[] = [];
    for (let s = first; s <= last + 1; s++) {
      const p = s <= last ? at(s) : null;
      if (p) {
        run.push(p);
        continue;
      }
      if (run.length > 1) {
        lines.push({ points: run, closed: closed && sections.length === 1 && run.length === last - first + 1 });
      }
      run = [];
    }
  }
  return lines;
}

// A racing line as the serializer writes it with the chunks ("ai_line.json" of `<track>0.lsp`, "ai_line_reverse.json"
// of `<track>1.lsp`: lines along the sections, CRP coordinates), none without the file
async function loadAiLines(serializedPaths: string[], name: string): Promise<TrackRoad[]> {
  const path = serializedPaths.find(x => x.endsWith(`/${name}`) || x === name);
  try {
    // written again after every change
    const loaded = path ? await (await fetch(path, { cache: 'no-store' })).json() : null;
    return loaded?.lines || [];
  } catch (err) {
    console.warn(`Could not load ${name}`, err);
    return [];
  }
}

// The walls of the collision (the .edg file), the racing lines of the AI (the .lsp files), the lanes' centres of the
// slices (where the AI's lanes are: Porsche.exe 0x40eb20) and the road edges (the half widths: the traffic stays
// inside them, 0x402a40)
export async function nfs5Overlays(data: BlockData, serializedPaths: string[]): Promise<TrackOverlay[]> {
  const { slices } = nfs5Slices(data);
  const sections = sectionRuns(data, slices.length);
  const closed =
    sections.length === 1 &&
    slices.length > 2 &&
    Pnt3.dist(slices[0].position, slices[slices.length - 1].position) < 12;
  const lanes: TrackRoad[] = [];
  for (let i = 0; i < 3; i++) {
    lanes.push(
      ...sectionLines(sections, closed, s =>
        i < slices[s].right_lanes ? across(slices[s], (i + 0.5) * slices[s].right_lane_width) : null,
      ),
      ...sectionLines(sections, closed, s =>
        i < slices[s].left_lanes ? across(slices[s], -(i + 0.5) * slices[s].left_lane_width) : null,
      ),
    );
  }
  const [aiLine, reverseLine, wallEdges] = await Promise.all([
    loadAiLines(serializedPaths, 'ai_line.json'),
    loadAiLines(serializedPaths, 'ai_line_reverse.json'),
    loadAiLines(serializedPaths, 'wall_edges.json'),
  ]);
  return [
    {
      key: 'wall_edges',
      title: 'Wall edges',
      description:
        "The walls of the track's collision, <track>.edg: the edges between a drivable and a not drivable face, which " +
        'stop a car at any height (Porsche.exe 0x487e80); terrain and prop moves take the edges at their vertices along',
      color: 0xffca28,
      lines: wallEdges,
      hidden: true,
    },
    {
      key: 'ai_line',
      title: 'AI line',
      description:
        "The AI racers' line of racer/work/<track>0.lsp: a point per slice, the AI aims at the mean of 4 of them " +
        '(Porsche.exe 0x40bfe0); moved in the "AI line" edit mode',
      color: 0xff7043,
      lines: aiLine,
    },
    {
      key: 'ai_line_reverse',
      title: 'AI line (reversed)',
      description:
        'The AI racers\' line of a reversed race, racer/work/<track>1.lsp; moved in the "AI line (reversed)" edit mode',
      color: 0xba68c8,
      lines: reverseLine,
    },
    {
      key: 'lanes',
      title: 'Lanes',
      description:
        "The centres of the slices' lanes, by their counts and widths: the AI's lanes 7 - left lanes .. 6 + right " +
        'lanes (Porsche.exe 0x40eb20), the traffic drives on them',
      color: 0x66bb6a,
      lines: lanes,
    },
    {
      key: 'edges',
      title: 'Road edges',
      description:
        "The slices' road edges, `left_half_width` / `right_half_width` from the spline: the traffic keeps inside them " +
        '(Porsche.exe 0x402a40), an AI car 35 m beyond them is put back (0x408750)',
      color: 0xe57373,
      lines: [
        ...sectionLines(sections, closed, s => across(slices[s], -slices[s].left_half_width)),
        ...sectionLines(sections, closed, s => across(slices[s], slices[s].right_half_width)),
      ],
    },
  ];
}

// NFS5 CRP track ("karT"): the editor's chunked export (`CrpGeometrySerializer.serialize_chunks`) writes a chunk per
// road piece of the race route (a chain along it, closed on a circuit) and `track_layout.json`: the chunks' positions,
// the race route (its slices, the slice and chunk of each point), the other roads, the sections, the chunk of every
// article. The area is a route point, its data the slice's (`Nfs5TrackAreaComponent`). Textures come from the FSH file
// the CRP names
export const NFS5_TRACK_ADAPTER: TrackMapAdapter = {
  loadLayout: nfs5LoadLayout,
  textureArchive: 'nfs5_track_textures',
  hasSkybox: false,
  chunkExport: true,
  mapEntity: (mapGraph, options) => new Nfs5TrackMapEntity(mapGraph, options),
  areaComponent: Nfs5TrackAreaComponent,
  commonFields: ['resource_id', 'header_info', 'num_common_parts', 'articles_offset'],
  areaShapes: (data, n, splinePoints) => nfs5AreaShapes(data, n, splinePoints),
  handleArea: (data, kind, id, layout, handle) =>
    nfs5HandleArea(
      kind,
      id,
      layout?.splinePoints || [],
      handle ? { x: handle.position[0], y: handle.position[2], z: handle.position[1] } : null,
    ),
  areaHandles: {
    kind: 'prop',
    title: (n, layout) => `Props of chunk ${layout?.splinePoints[n]?.chunk ?? 0}`,
    list: nfs5ChunkProps,
  },
  handlePanels: nfs5HandlePanels,
  handleComponent: kind =>
    kind === 'sound'
      ? Nfs5TrackSoundComponent
      : kind === 'trigger' || kind === 'camera'
        ? Nfs5TrackSceneElementComponent
        : null,
  overlays: nfs5Overlays,
};
