import { Point3 } from '@gg-web-engine/core';
import { BlockData } from '../../types';
import {
  BlackBoxSectionGraph,
  blackBoxSectionGraph,
  BlackBoxWorldLayout,
  BlackBoxWorldMapEntity,
  BlackBoxWorldRules,
  insidePolygon,
  NFSMW_WORLD_RULES,
  NFSU2_WORLD_RULES,
  NFSU_WORLD_RULES,
} from '../../../../../nfs-three-lib/blackbox-world-map-entity';
import { proceduralSkySun } from '../../../../../nfs-three-lib/scene-sky';
import { VIEWER_SKY } from '../../common/model-editor/viewer-sky';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { splitId } from '../../../../utils/join-id';
import {
  TrackAreaShapes,
  TrackHomeView,
  TrackLayout,
  TrackMapAdapter,
  TrackOverlay,
  TrackRoad,
  TrackRouteInfo,
  TrackRouteTexts,
  TrackSplinePoint,
} from './track-map-adapters';
import { BlackBoxWorldAreaComponent } from './blackbox-world-area/blackbox-world-area.component';
import { BlackBoxWorldObjectComponent } from './blackbox-world-object/blackbox-world-object.component';
import { fetchExportJson, layoutExtra } from './track-export-files';

// A world's race route as the serializer writes it ("world_route.json", an NFSU race bundle's): its points and the
// game's spline through them ([x, y, z], world axes), the start grids and timing lines, the points off the race's
// ground, the race's number
export interface BlackBoxRouteFile {
  race: number | null;
  closed: boolean;
  length: number;
  points: number[][];
  spline: number[][];
  markers: { name: string; index: number; position: number[]; heading: number }[];
  off_ground: number[];
}

// What `blackBoxLoadLayout` read besides the layout: the world's layout file, the objects of each chunk ([id, name]),
// the race route of a world with one (null for none) and the edges of its race's ground
export interface BlackBoxLayoutExtra {
  world: BlackBoxWorldLayout;
  objects: [string, string][][];
  route: BlackBoxRouteFile | null;
  ground: TrackRoad[];
}

// The files written once (they do not change by an edit of the world), fetched once per version (the layout's
// `files_version`: another stream or roads file picked); a failed fetch is tried again, the last few kept
const onceFetched = new Map<string, Promise<any>>();
const ONCE_FETCHED_KEPT = 16;

function fetchOnce(path: string, version = ''): Promise<any> {
  const url = version ? `${path}?v=${version}` : path;
  if (!onceFetched.has(url)) {
    const fetched = fetch(url).then(r => (r.ok ? r.json() : Promise.reject(new Error(`Could not load ${path}`))));
    fetched.catch(() => {
      if (onceFetched.get(url) === fetched) {
        onceFetched.delete(url);
      }
    });
    onceFetched.set(url, fetched);
    while (onceFetched.size > ONCE_FETCHED_KEPT) {
      onceFetched.delete(onceFetched.keys().next().value!);
    }
  }
  return onceFetched.get(url)!;
}

// A world point (z up) in the track viewer's game coordinates (y up)
export const yUp = (p: number[]): Point3 => ({ x: p[0], y: p[2], z: p[1] });

// The layout of an NFSU / NFSU2 / NFSMW world from the serializer's files ("world_layout.json" and "world_route.json"
// written again after each change, "world_objects.json", "world_roads.json" and "world_ground.json" once per
// `files_version`): a "road
// point" per chunk at its node (the minimap shows them as dots), the road network as the roads, an NFSU race's route
// and the edges of its ground
export async function blackBoxLoadLayout(serializedPaths: string[]): Promise<TrackLayout> {
  const find = (name: string) => serializedPaths.find(x => x.endsWith(name));
  if (!find('world_layout.json')) {
    return { chunkPositions: [], splinePoints: [], isClosed: false, pointsOnly: true };
  }
  const [world, route]: [BlackBoxWorldLayout, BlackBoxRouteFile | null] = await Promise.all([
    fetchExportJson(serializedPaths, 'world_layout.json'),
    fetchExportJson(serializedPaths, 'world_route.json'),
  ]);
  const [objects, roads, ground] = await Promise.all(
    ['world_objects.json', 'world_roads.json', 'world_ground.json'].map(name => {
      const path = find(name);
      return path ? fetchOnce(path, world.files_version).catch(() => null) : Promise.resolve(null);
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
    extra: {
      world,
      objects: objects?.chunks || [],
      route,
      ground: raceGroundEdges(ground),
    } as BlackBoxLayoutExtra,
  };
}

// A chunk's boundary on the ground at the height of its node, game coordinates (y up), closed
export function blackBoxBoundary(world: BlackBoxWorldLayout, chunk: number): Point3[] {
  const info = world.chunks[chunk];
  if (!info?.boundary?.length) {
    return [];
  }
  const points = info.boundary.map(([x, y]) => ({ x, y: info.position[2], z: y }));
  return [...points, points[0]];
}

// The area is a chunk (a section): its boundary
export function blackBoxAreaShapes(
  data: BlockData,
  n: number,
  splinePoints: TrackSplinePoint[],
  layout?: TrackLayout | null,
): TrackAreaShapes | null {
  const extra = layoutExtra<BlackBoxLayoutExtra>(layout);
  return extra ? { outline: blackBoxBoundary(extra.world, n), slice: [], posts: [] } : null;
}

// The chunk of a selected section or object
export function blackBoxHandleArea(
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

// how high over the road the camera starts (m), and how far ahead along it it looks
const HOME_HEIGHT = 2.5;
const HOME_LOOK_AHEAD = 40;

// The camera's start: on the road nearest the centre of the drivable sections (the medians of their nodes), looking
// along it from over a car's roof; its area the drivable section whose boundary holds it (else the nearest node's)
export function blackBoxHomeView(layout: TrackLayout | null): TrackHomeView | null {
  const extra = layoutExtra<BlackBoxLayoutExtra>(layout);
  const drivable = extra?.world.chunks.filter(c => c.drivable) || [];
  const roads = (layout?.roads || []).filter(r => r.points.length > 1);
  if (!extra || !drivable.length || !roads.length) {
    return null;
  }
  const median = (values: number[]) => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)];
  const cx = median(drivable.map(c => c.position[0]));
  const cy = median(drivable.map(c => c.position[1]));
  // game coordinates: x, z the world's x, y; y the height
  let best = { road: roads[0], i: 0, d: Infinity };
  for (const road of roads) {
    road.points.forEach((p, i) => {
      const d = (p.x - cx) ** 2 + (p.z - cy) ** 2;
      if (d < best.d) {
        best = { road, i, d };
      }
    });
  }
  const points = best.road.points;
  const p = points[best.i];
  const q = best.i + 1 < points.length ? points[best.i + 1] : points[best.i - 1];
  const sign = best.i + 1 < points.length ? 1 : -1;
  const length = Math.hypot(q.x - p.x, q.z - p.z) || 1;
  const dx = (sign * (q.x - p.x)) / length;
  const dz = (sign * (q.z - p.z)) / length;
  const chunks = extra.world.chunks;
  let area = chunks.findIndex(c => c.drivable && c.boundary && insidePolygon(p.x, p.z, c.boundary));
  if (area < 0) {
    area = chunks.reduce(
      (a, c, k) =>
        (c.position[0] - p.x) ** 2 + (c.position[1] - p.z) ** 2 <
        (chunks[a].position[0] - p.x) ** 2 + (chunks[a].position[1] - p.z) ** 2
          ? k
          : a,
      0,
    );
  }
  return {
    position: { x: p.x, y: p.y + HOME_HEIGHT, z: p.z },
    target: { x: p.x + dx * HOME_LOOK_AHEAD, y: p.y + HOME_HEIGHT - 1, z: p.z + dz * HOME_LOOK_AHEAD },
    area,
  };
}

// What the roads of a game's world are
const ROADS_DESCRIPTIONS: { [game: string]: string } = {
  nfsu: "The race's roads (its bundle's roads chunk 0x34121): the AI, the traffic and the race drive them",
  nfsu2: 'The roads of the location (ROUTES<location>/RoutesAll.bin), on the ground of the terrain',
  nfsmw: 'The road network (L2RA.BUN chunk 0x3b800): the AI, the traffic and the races drive it',
};

// how long the lines of the route's markers are drawn (m): a timing line across the road, a grid place along its car
const MARKER_LINE_LENGTH = 12;
const GRID_PLACE_LENGTH = 4;
// the size of the cross at a route point off the race's ground (m)
const OFF_GROUND_CROSS = 3;

// A segment of `length` through a point (world axes) along a heading (radians from +x, counter-clockwise), game
// coordinates (y up)
function headingSegment(position: number[], heading: number, length: number): TrackRoad {
  const dx = (Math.cos(heading) * length) / 2;
  const dy = (Math.sin(heading) * length) / 2;
  const [x, y, z] = position;
  return { points: [yUp([x - dx, y - dy, z]), yUp([x + dx, y + dy, z])], closed: false };
}

// The lines of the race's start grids and timing lines of one race direction: a timing line across the road (its
// heading), a grid place along its car (a split's height is 0 as stored: drawn at the route's)
export function blackBoxRouteMarkerLines(route: BlackBoxRouteFile, backward: boolean): TrackRoad[] {
  const height = (p: number[]) => {
    if (p[2] !== 0 || !route.spline.length) {
      return p;
    }
    const nearest = route.spline.reduce((a, q) =>
      (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 < (a[0] - p[0]) ** 2 + (a[1] - p[1]) ** 2 ? q : a,
    );
    return [p[0], p[1], nearest[2]];
  };
  return route.markers
    .filter(m => m.name.startsWith(backward ? 'Backward' : 'Forward') || (!backward && m.name.startsWith('Split')))
    .map(m =>
      m.name.endsWith('StartingPosition')
        ? headingSegment(m.position, m.heading, GRID_PLACE_LENGTH)
        : headingSegment(height(m.position), m.heading, MARKER_LINE_LENGTH),
    );
}

// What a game's race overlays tell (`raceRouteOverlays`)
export interface RaceOverlayTexts {
  // the race route's, the forward grid and lines', the points off the ground's descriptions
  route: string;
  markers: string;
  offGround: string;
  // the ground's title and description
  groundTitle: string;
  ground: string;
}

const NFSU_RACE_OVERLAY_TEXTS: RaceOverlayTexts = {
  route:
    "The race's route (path 0 of the track paths chunk 0x80034147): the game's spline through its points, which the " +
    'race progress, the laps and the timing lines follow (it may cut between streets)',
  markers:
    'The position markers (0x34146) of the forward race: the grid places of the 8 cars, the start line, a ' +
    "sprint's finish line, the two split lines",
  offGround: "Route points over none of the race's ground polygons (0x34132): no car of this race can get there",
  groundTitle: "Race's ground",
  ground:
    "The edges of the race's ground and walls for the physics (0x34130..0x34133): its cars drive on it only, the " +
    'ground around its own streets',
};

// The race's route (the game's spline through its points), start grids and timing lines of both directions, its
// points off the race's ground and the edges of that ground (`ground`), over the world
export function raceRouteOverlays(
  route: BlackBoxRouteFile,
  ground: TrackRoad[],
  texts: RaceOverlayTexts,
): TrackOverlay[] {
  return [
    {
      key: 'route',
      title: 'Race route',
      description: texts.route,
      color: 0xffee58,
      lines: [{ points: route.spline.map(yUp), closed: false }],
    },
    {
      key: 'route_markers',
      title: 'Start grid and timing lines',
      description: texts.markers,
      color: 0xffffff,
      lines: blackBoxRouteMarkerLines(route, false),
    },
    {
      key: 'route_markers_backward',
      title: 'Backward race grid and lines',
      description: 'The position markers of the race run backward: its grid, its start and finish lines',
      color: 0xb39ddb,
      lines: blackBoxRouteMarkerLines(route, true),
      hidden: true,
    },
    {
      key: 'off_ground',
      title: 'Route points off the ground',
      description: texts.offGround,
      color: 0xff5252,
      lines: route.off_ground
        .map(i => route.points[i])
        .filter(p => !!p)
        .flatMap(p => [
          headingSegment(p, Math.PI / 4, OFF_GROUND_CROSS * 2),
          headingSegment(p, -Math.PI / 4, OFF_GROUND_CROSS * 2),
        ]),
    },
    {
      key: 'ground',
      title: texts.groundTitle,
      description: texts.ground,
      color: 0x81c784,
      lines: ground,
      hidden: true,
    },
  ];
}

// The edges of a race's ground (`edges` of its JSON file: [x0, y0, z0, x1, y1, z1], world axes) as roads
export function raceGroundEdges(file: { edges?: number[][] } | null): TrackRoad[] {
  return (file?.edges || []).map(e => ({ points: [yUp(e.slice(0, 3)), yUp(e.slice(3, 6))], closed: false }));
}

// The roads (NFSU: of the race, NFSU2: of ROUTES<location>/RoutesAll.bin, NFSMW: of the road network), an NFSU race's
// route, grids, timing lines and ground (`raceRouteOverlays`) and the boundaries of the sections, over the world
export function blackBoxOverlays(layout: TrackLayout | null): TrackOverlay[] {
  const extra = layoutExtra<BlackBoxLayoutExtra>(layout);
  if (!extra) {
    return [];
  }
  const boundaries: TrackRoad[] = extra.world.chunks
    .map((_, k) => blackBoxBoundary(extra.world, k))
    .filter(points => points.length)
    .map(points => ({ points, closed: false }));
  return [
    {
      key: 'roads',
      title: 'Roads',
      description: ROADS_DESCRIPTIONS[extra.world.game] || '',
      color: 0x4dd0e1,
      lines: layout?.roads || [],
    },
    ...(extra.route ? raceRouteOverlays(extra.route, extra.ground, NFSU_RACE_OVERLAY_TEXTS) : []),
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

// A race route for the track viewer's route panel (`TrackMapAdapter.route`), null without one; `texts`: the game's
// words (NFSU's without)
export function raceRouteInfo(
  route: BlackBoxRouteFile | null | undefined,
  texts?: TrackRouteTexts,
): TrackRouteInfo | null {
  if (!route) {
    return null;
  }
  return {
    race: route.race,
    points: route.points.map(yUp),
    closed: route.closed,
    length: route.length,
    offGround: route.off_ground,
    texts,
  };
}

// The race route of the world for the track viewer's route panel (`TrackMapAdapter.route`), null without one
export function blackBoxRouteInfo(layout: TrackLayout | null): TrackRouteInfo | null {
  return raceRouteInfo(layoutExtra<BlackBoxLayoutExtra>(layout)?.route);
}

// The key of the world export's mesh ("<pack>_<index>") of an object's model (`spatial_models`: the mesh chunk of the
// stream file, `<stream>__chunks/<pack>/data/chunks/<index>/data`), null for another resource
export function blackBoxMeshKey(modelId: string): string | null {
  const match = /^chunks\/(\d+)\/data\/chunks\/(\d+)\/data$/.exec(splitId(modelId)[1]);
  return match ? `${match[1]}_${match[2]}` : null;
}

// The world of a Black Box game (`rules`: an NFS Underground race's TRACKS/TRACKB<race>.lzc, `NfsuTrackBundle`; NFS
// Underground 2's TRACKS/L4RA.BUN..., `Nfsu2LocationBundle`; NFS Most Wanted's TRACKS/L2RA.BUN, `NfsmwLocationBundle`):
// an open world of streamed sections. The chunks are the sections
// holding sceneries, loaded as the game does (`blackBoxSectionGraph`: the camera's drivable section's visible list),
// their objects drawn by `BlackBoxWorldMapEntity` (the game's levels of detail and effects, the meshes exported one by
// one as the objects first draw them). The area is a section; edit modes Sections and Objects
function blackBoxWorldAdapter(
  rules: BlackBoxWorldRules,
  slotNames: { [slot: number]: string },
  sky: 'day' | 'night',
  cameraFar: number,
): TrackMapAdapter {
  return {
    loadLayout: blackBoxLoadLayout,
    bundledTextures: true,
    hasSkybox: false,
    defaultSky: () => sky,
    cameraFar,
    homeView: blackBoxHomeView,
    chunkGraph: (nodes, layout) => {
      const extra = layoutExtra<BlackBoxLayoutExtra>(layout);
      return extra ? blackBoxSectionGraph(nodes, extra.world) : new BlackBoxSectionGraph(nodes[0]);
    },
    // NFSMW: the sun of the viewer's day sky lights the world
    mapEntity: (mapGraph, options) =>
      new BlackBoxWorldMapEntity(mapGraph, options, rules, proceduralSkySun(VIEWER_SKY).direction),
    reloadModels: (map, modelIds) => {
      const keys = modelIds.map(blackBoxMeshKey);
      return keys.every(key => key !== null) && (map as BlackBoxWorldMapEntity).reloadMeshes(keys as string[]);
    },
    defaultLod: -1,
    lodLabel: lod => (lod < 0 ? 'As the game (by distance)' : `Slot ${lod} (${slotNames[lod] || 'level of detail'})`),
    areaNoun: 'Section',
    minimapAreaOutline: true,
    areaComponent: BlackBoxWorldAreaComponent,
    areaShapes: blackBoxAreaShapes,
    handleArea: blackBoxHandleArea,
    areaHandles: {
      kind: 'object',
      title: (n, layout) =>
        `Objects of ${layoutExtra<BlackBoxLayoutExtra>(layout)?.world.chunks[n]?.name || `section ${n}`}`,
      list: (data, n, layout) =>
        (layoutExtra<BlackBoxLayoutExtra>(layout)?.objects[n] || []).map(([id, label]) => ({ id, label })),
    },
    overlays: (data, files, layout) => blackBoxOverlays(layout || null),
    route: layout => blackBoxRouteInfo(layout),
    handleComponent: kind => (kind === 'object' ? BlackBoxWorldObjectComponent : null),
  };
}

// NFS Underground's world of a race bundle: at night as its races (the sky dome is the game's sky code's)
export const NFSU_WORLD_ADAPTER = blackBoxWorldAdapter(
  NFSU_WORLD_RULES,
  { 0: 'full detail', 1: 'detail 1', 2: 'detail 2', 3: 'detail 3', 4: 'road reflection', 5: 'mirror' },
  'night',
  30000,
);

// NFS Underground 2's worlds: at night as its races (the sky dome is the game's sky code's, not the scenery's); the
// panoramas PAN_* lie up to 10 km from the city
export const NFSU2_WORLD_ADAPTER = blackBoxWorldAdapter(
  NFSU2_WORLD_RULES,
  { 0: 'full detail', 1: 'lower detail', 2: 'reflections' },
  'night',
  30000,
);

// NFS Most Wanted's world by day; the sky dome SKYDOME_XENON reaches 15 km from the city's centre
export const NFSMW_WORLD_ADAPTER = blackBoxWorldAdapter(
  NFSMW_WORLD_RULES,
  { 0: 'full detail', 2: 'low detail', 3: 'reflections' },
  'day',
  50000,
);
