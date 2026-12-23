import { Point3 } from '@gg-web-engine/core';
import { RepeatWrapping, Texture } from 'three';
import {
  Nfs6ChainFloors,
  nfs6ChainGraph,
  Nfs6TrackMapEntity,
} from '../../../../../nfs-three-lib/nfs6-track-map-entity';
import {
  BlackBoxRouteFile,
  RaceOverlayTexts,
  raceGroundEdges,
  raceRouteInfo,
  raceRouteOverlays,
  yUp,
} from './blackbox-world';
import {
  proximityChunkGraph,
  TrackLayout,
  TrackMapAdapter,
  TrackOverlay,
  TrackRoad,
  TrackRouteTexts,
  TrackSplinePoint,
} from './track-map-adapters';
import { fetchExportJson, layoutExtra } from './track-export-files';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { BlockData } from '../../types';
import { Nfs6AimPointComponent } from './nfs6-aim-point/nfs6-aim-point.component';
import { Nfs6PolygonPropertiesComponent } from './nfs6-polygon-properties/nfs6-polygon-properties.component';

// The race route of an NFS Hot Pursuit 2 PC level as the serializer writes it ("race_route.json", `Nfs6Race.route_json`
// of resources/eac/maps/nfs6_race.py): NFSU's route file with the other road paths (`roads`) and the compartment chain
// of drvpath.ini (`compartments`); [x, y, z] world axes (z up)
export interface Nfs6RouteFile extends BlackBoxRouteFile {
  roads: number[][][];
  compartments: number[];
}

// Every path of aipaths.dat as the serializer writes it ("ai_paths.json", `ai_paths_json` of
// resources/eac/maps/nfs6_paths.py): the road paths (`type` the shortcut difficulty, `edges` the left and right edge of
// the drivable area, `aim` the racing line, `speeds` the wanted speed of each point, m/s) and the helicopter's flight
// paths; [x, y, z] world axes (z up)
export interface Nfs6AiPathsFile {
  roads: { name: string; type: number; points: number[][]; edges: number[][][]; aim: number[][]; speeds: number[] }[];
  helicopter: { name: string; points: number[][] }[];
}

// What `nfs6LoadLayout` read besides the layout: the race route (null for none), the edges of the floors of the race's
// compartments, the road paths, their drivable areas' edges and the helicopter's flight paths, the chain's floors by
// chunk (null without a chain)
export interface Nfs6LayoutExtra {
  route: Nfs6RouteFile | null;
  ground: TrackRoad[];
  aiPaths: TrackRoad[];
  aiPathEdges: TrackRoad[];
  // the racing line of each road path, and the wanted speed of each point of the road paths
  aimLines: TrackRoad[];
  speeds: number[][];
  helicopter: TrackRoad[];
  chain: Nfs6ChainFloors | null;
}

export const NFS6_ROUTE_TEXTS: TrackRouteTexts = {
  noun: 'track',
  loopKind: 'circuit',
  openKind: 'point to point race',
  hint:
    'Double-click the ground to add a point after the selected one (none selected: where it lengthens the route ' +
    'least), snapped to the nearest road path. The route becomes the main road paths, split where the other paths ' +
    'join it; the line, the grid and the compartments streamed along it (drvpath.ini) follow it. "Start here" puts ' +
    "a circuit's start / finish line, a point to point race's grid at the point. Where compartments overlap (variants " +
    "of a place) the level's own are shown and streamed.",
  saveHint:
    "The edited race replaces a {kind} of its location: its level folder gets this race's aipaths.dat, level.dat " +
    "and drvpath.ini, and copies of this level's other files (props, their textures, lighting). The race keeps the " +
    "track's name and settings (tracks/Tracks.ini); levels 3..5 are the reversed races of 0..2. Back up the game's " +
    'files first.',
  noSlots:
    'No level to save as: a circuit (a loop) is saved as a circuit of its location, a point to point race as one ' +
    '(Tracks.ini `loop`).',
};

const NFS6_OVERLAY_TEXTS: RaceOverlayTexts = {
  route:
    "The race's route: the road paths the race distances follow from the start / finish line back (NFSHP2.exe " +
    "0x4bb7c0: the path of the lowest difficulty ending at each node), which a circuit's laps and a point to point " +
    "race's finish follow",
  markers: "The start grid of every race and the start / finish line (level.dat): a point to point race's finish",
  offGround: "Route points over no compartment's floor (compNN.viv): no car can get there",
  groundTitle: "Race's compartments",
  ground:
    "The edges of the floors of the compartments the race streams (drvpath.ini): a car out of the current one's " +
    'neighbours is lost',
};

const roads = (lines: number[][][] | undefined): TrackRoad[] =>
  (lines || []).filter(points => points.length > 1).map(points => ({ points: points.map(yUp), closed: false }));

// The layout of an NFS Hot Pursuit 2 PC level from the serializer's files (written again after each change): chunk
// positions of `terrain_chunks.json` (the export's axes with Y up: the game's x, y, -z), the race route and the other
// road paths of
// `race_route.json`, every road path and flight path of `ai_paths.json` and the race's compartments' floors
// (`race_ground.json`: their edges, the chain's chunks and each one's floor). Without a route, the chunk centers, shown
// as dots. A new route point snaps to the road paths
export async function nfs6LoadLayout(serializedPaths: string[]): Promise<TrackLayout> {
  const load = (name: string) => fetchExportJson(serializedPaths, name);
  const [chunks, route, ground, aiPaths]: [Point3[] | null, Nfs6RouteFile | null, any, Nfs6AiPathsFile | null] =
    await Promise.all([
      load('terrain_chunks.json'),
      load('race_route.json'),
      load('race_ground.json'),
      load('ai_paths.json'),
    ]);
  const positions = chunks || [];
  const otherRoads = roads(route?.roads);
  const extra: Nfs6LayoutExtra = {
    route,
    ground: raceGroundEdges(ground),
    aiPaths: roads(aiPaths?.roads.map(road => road.points)),
    aiPathEdges: roads(aiPaths?.roads.flatMap(road => road.edges)),
    aimLines: roads(aiPaths?.roads.map(road => road.aim)),
    speeds: (aiPaths?.roads || []).filter(road => road.points.length > 1).map(road => road.speeds),
    helicopter: roads(aiPaths?.helicopter.map(path => path.points)),
    chain: ground?.chain?.length && ground.floors ? { chain: ground.chain, floors: ground.floors } : null,
  };
  const points = route?.points || [];
  return {
    chunkPositions: positions,
    splinePoints: points.length
      ? points.map((p, i) => {
          // the last point of an open route faces along the segment before it, not back to the start
          const last = i === points.length - 1 && !route?.closed && points.length > 1;
          const [from, to] = last ? [points[i - 1], p] : [p, points[(i + 1) % points.length]];
          return { position: yUp(p), orientation: Math.atan2(to[0] - from[0], to[1] - from[1]) };
        })
      : positions.map((position: Point3) => ({ position, orientation: 0 })),
    isClosed: !!route?.closed,
    roads: otherRoads,
    snapRoads: [...(points.length ? [{ points: points.map(yUp), closed: !!route?.closed }] : []), ...otherRoads],
    pointsOnly: !points.length,
    extra,
  };
}

// The road paths (the AI's roads, the route's too) and their drivable areas, the helicopter's flight paths, the race's
// route, grid, line and compartments (`raceRouteOverlays`, drawn over the paths)
export function nfs6Overlays(layout: TrackLayout | null): TrackOverlay[] {
  const extra = layoutExtra<Nfs6LayoutExtra>(layout);
  return [
    {
      key: 'ai_paths',
      title: 'AI paths',
      description:
        'The road paths of aipaths.dat: the race route and the shortcuts and other roads the AI drives, joined where ' +
        'their ends meet (within 1 m). Their points are moved in the mode "AI paths"',
      color: 0x4dd0e1,
      lines: extra?.aiPaths || [],
    },
    {
      key: 'ai_path_edges',
      title: 'AI path widths',
      description:
        "The left and right edges of the road paths' drivable areas: each point's left_width and right_width across " +
        'the path (NFSHP2.exe 0x4bf880)',
      color: 0x80cbc4,
      lines: extra?.aiPathEdges || [],
      hidden: true,
    },
    {
      key: 'ai_racing_line',
      title: 'AI racing line',
      description:
        'The line the AI steers along: each road path point plus its aim_offset across the path (NFSHP2.exe 0x4be990, ' +
        '0x4bf100). Its points are dragged in the mode "Racing line"',
      color: 0xffb74d,
      lines: extra?.aimLines || [],
    },
    nfs6SpeedOverlay(extra),
    {
      key: 'helicopter',
      title: 'Helicopter paths',
      description: "The police helicopter's flight paths (aipaths.dat)",
      color: 0xce93d8,
      lines: extra?.helicopter || [],
      hidden: true,
    },
    ...(extra?.route ? raceRouteOverlays(extra.route, extra.ground, NFS6_OVERLAY_TEXTS) : []),
  ];
}

// The colour of a wanted speed (m/s) between the slowest `min` and fastest `max` of a level: blue, through green and
// yellow, to red
export function nfs6SpeedColor(speed: number, min: number, max: number): number {
  const t = max > min ? Math.min(1, Math.max(0, (speed - min) / (max - min))) : 0.5;
  const hue = (1 - t) * 240;
  // HSL (hue, full saturation, 55 % lightness) to RGB
  const k = (n: number) => (n + hue / 30) % 12;
  const a = Math.min(0.55, 1 - 0.55);
  const channel = (n: number) => 0.55 - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1));
  const byte = (v: number) => Math.round(v * 255);
  return (byte(channel(0)) << 16) | (byte(channel(8)) << 8) | byte(channel(4));
}

// The road paths coloured by the wanted speed of their points (`ai_paths.json` `speeds`), slow blue to fast red over
// the level's range
function nfs6SpeedOverlay(extra: Nfs6LayoutExtra | null | undefined): TrackOverlay {
  const speeds = extra?.speeds || [];
  const all = speeds.flat();
  const min = all.length ? Math.min(...all) : 0;
  const max = all.length ? Math.max(...all) : 0;
  const kmh = (v: number) => `${Math.round(v * 3.6)} km/h`;
  return {
    key: 'ai_speed',
    title: 'AI wanted speed',
    description:
      'The road paths coloured by the speed the AI wants at each point (target_speed): blue is the slowest of the ' +
      `level (${min.toFixed(1)} m/s, ${kmh(min)}), red the fastest (${max.toFixed(1)} m/s, ${kmh(max)}). The game ` +
      'never takes less than 10 m/s of it (0x4be990) and scales it by the racer (racetune.ini)',
    color: 0xffffff,
    lines: extra?.aiPaths || [],
    pointColors: speeds.map(path => path.map(speed => nfs6SpeedColor(speed, min, max))),
    hidden: true,
  };
}

// the kinds whose selected handle the area follows: the road point nearest to it
const NFS6_AREA_KINDS = new Set(['terrain', 'terrain_polygon', 'path_point', 'aim_point', 'flight_point']);

// The road point (of the route, else a chunk's centre) nearest in plan to a selected terrain vertex or polygon or path
// point (handle positions in export axes, z up); null for the other kinds
export function nfs6HandleArea(kind: string, splinePoints: TrackSplinePoint[], handle?: SpatialHandle): number | null {
  if (!NFS6_AREA_KINDS.has(kind) || !handle) {
    return null;
  }
  const [x, y] = handle.position;
  let best: number | null = null;
  let bestDistance = Infinity;
  splinePoints.forEach((p, i) => {
    const distance = (p.position.x - x) ** 2 + (p.position.z - y) ** 2;
    if (distance < bestDistance) {
      best = i;
      bestDistance = distance;
    }
  });
  return best;
}

// The data of a selected path point: the point (its widths, racing line offset and wanted speed) and its path (name, difficulty);
// null for the other kinds (their handles' data_path)
export function nfs6HandlePanels(
  data: BlockData,
  kind: string,
  id: string,
): { title: string; path: string; fields?: string[] }[] | null {
  const road = kind === 'path_point' || kind === 'aim_point';
  const graph = road ? 'road_paths' : kind === 'flight_point' ? 'helicopter_paths' : null;
  if (!graph) {
    return null;
  }
  const [path, point] = id.split('/');
  const name = data?.[graph]?.paths?.[+path]?.name || `Path ${path}`;
  return [
    { title: `${name} point ${point}`, path: `${graph}/paths/${path}/points/${point}` },
    {
      title: name,
      path: `${graph}/paths/${path}`,
      fields: road ? ['name', 'path_type'] : ['name'],
    },
  ];
}

// NFS Hot Pursuit 2 PC level (tracks/<location>/levelNN/aipaths.dat): one chunk per compartment of the location (the
// level's own where compartments overlap, `Nfs6AiPathsSerializer.serialize_chunks`), written when the map loads it
// (an edit of the race writes none), textures come with the chunks; drawn as NFSHP2.exe draws it
// (`Nfs6TrackMapEntity`: the microcodes, the fog of the camera's node, the sky and the persistent model of
// persist.viv); the level's props (level.dat's game objects) are dummies of the chunks with their levelG.o models in
// "props/". Its race route is edited in the mode "Route" and saved as another level of its location, the points of the
// road paths in "AI paths" (their racing line in "Racing line", `Nfs6AimPointComponent`), of the flight paths in
// "Helicopter paths", the props in "Props", the compartments'
// vertices in "Terrain", their triangles in "Polygons" (`Nfs6PolygonPropertiesComponent`)
export const NFS6_TRACK_ADAPTER: TrackMapAdapter = {
  mapEntity: (mapGraph, options) => new Nfs6TrackMapEntity(mapGraph, options),
  loadLayout: nfs6LoadLayout,
  bundledTextures: true,
  hasSkybox: false,
  // the skies reach 11.3 km from the eye (Tropics)
  cameraFar: 12000,
  setupTerrainTexture: (texture: Texture) => {
    texture.wrapS = RepeatWrapping;
    texture.wrapT = RepeatWrapping;
    texture.colorSpace = 'srgb';
    texture.anisotropy = 8;
  },
  // what the game draws at the camera's node of the chain (`nfs6ChainGraph`), every compartment with the switch; the
  // compartments around the camera without a chain
  chunkGraph: (nodes, layout, allChunks) => {
    const chain = layoutExtra<Nfs6LayoutExtra>(layout)?.chain;
    return chain && !allChunks ? nfs6ChainGraph(nodes, chain) : proximityChunkGraph(nodes, 6);
  },
  allChunksSwitch: {
    title: 'Every compartment',
    description:
      'Every compartment of the location around the camera, not only those the game draws at the node of the ' +
      "level's chain (drvpath.ini) whose floor holds the camera: its compartment, the next and the previous one and " +
      'the next but one (Nfs6Track_Draw 0x439810)',
  },
  loadDepth: 2,
  overlays: (data, files, layout) => nfs6Overlays(layout || null),
  route: layout => raceRouteInfo(layoutExtra<Nfs6LayoutExtra>(layout)?.route, NFS6_ROUTE_TEXTS),
  handleArea: (data, kind, id, layout, handle) => nfs6HandleArea(kind, layout?.splinePoints || [], handle),
  handlePanels: nfs6HandlePanels,
  polygonComponent: kind => (kind === 'terrain_polygon' ? Nfs6PolygonPropertiesComponent : null),
  handleComponent: kind => (kind === 'aim_point' ? Nfs6AimPointComponent : null),
  handleComponentSelection: kind => kind === 'aim_point',
};
