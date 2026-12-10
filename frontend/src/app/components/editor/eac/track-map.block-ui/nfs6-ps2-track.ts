import { MapGraph } from '@gg-web-engine/core';
import {
  BlackBoxWorldLayout,
  BlackBoxWorldMapEntity,
  blackBoxZoneGraph,
  NFS6_PS2_WORLD_RULES,
} from '../../../../../nfs-three-lib/blackbox-world-map-entity';
import {
  BlackBoxRouteFile,
  RaceOverlayTexts,
  raceGroundEdges,
  raceRouteInfo,
  raceRouteOverlays,
  yUp,
} from './blackbox-world';
import { TrackLayout, TrackMapAdapter, TrackOverlay, TrackRoad, TrackRouteTexts } from './track-map-adapters';

// The race route of an NFS Hot Pursuit 2 PS2 track bundle as the serializer writes it ("race_route.json",
// `nfs6_ps2_route_json`): NFSU's route file and the routes of chunk 0x34121 (`lanes`: the AI racers' racing lines,
// the traffic's lanes; [x, y, z], world axes)
export interface Nfs6Ps2RouteFile extends BlackBoxRouteFile {
  lanes: { number: number; traffic: boolean; points: number[][] }[];
}

// What `nfs6Ps2LoadLayout` read besides the layout: the world's chunks and visible zones ("world_layout.json"), the race
// route (null for none), the edges of the track's ground, the AI racers' routes and the traffic's lanes
export interface Nfs6Ps2LayoutExtra {
  world: BlackBoxWorldLayout | null;
  route: Nfs6Ps2RouteFile | null;
  ground: TrackRoad[];
  racingLines: TrackRoad[];
  trafficLanes: TrackRoad[];
}

export const NFS6_PS2_ROUTE_TEXTS: TrackRouteTexts = {
  noun: 'track',
  loopKind: 'circuit',
  openKind: 'point to point race',
  hint:
    'Double-click the ground to add a point after the selected one (none selected: where it lengthens the route ' +
    'least), snapped to the nearest AI or traffic route. The track keeps its ground, walls, barriers and the routes ' +
    'of its AI and traffic: a route leaving them has no ground for the cars and no AI there (see "Track\'s ground" ' +
    'and "AI racing lines" in Scene). Reverse makes the backward race the forward one.',
  saveHint:
    "The edited track replaces a {kind} of its location: its TRACKB file is written with this track's route, grids " +
    "and timing lines, ground, AI routes and barriers, and this track's textures as its TEX<track>TRACK.BIN and " +
    'TEX<track>LOCATION.BIN. The track keeps its name and settings (GLOBALB), its bundle a copy of them. Back up the ' +
    "game's files first (the disc's ZZDATA.BIN is built from them).",
  noSlots:
    'No track to save as: a circuit (a loop) is saved as a circuit of its location, a point to point race as one ' +
    '(the variants 3 and 6 of every location).',
};

const NFS6_PS2_OVERLAY_TEXTS: RaceOverlayTexts = {
  route:
    "The race's route (path 0 of the track paths chunk 0x80034147): the game's spline through its points, which the " +
    'race progress, the laps, the timing lines and the grid follow',
  markers:
    'The position markers (0x34146) of the forward race: the grid places of the 8 cars, the start line, a point to ' +
    "point race's finish line, the split lines",
  offGround: "Route points over none of the track's ground polygons (0x34132): no car of this track can get there",
  groundTitle: "Track's ground",
  ground:
    "The edges of the track's ground and walls for the physics (0x34130..0x34133): its cars drive on it only, the " +
    'ground around its own roads',
};

function extraOf(layout: TrackLayout | null | undefined): Nfs6Ps2LayoutExtra | null {
  return (layout?.extra as Nfs6Ps2LayoutExtra) || null;
}

// The layout of an NFS Hot Pursuit 2 PS2 track bundle from the serializer's files: the chunks and visible zones of
// `world_layout.json`, the race route and the other track paths of `track_route.json`, the race route as the editor
// draws it (`race_route.json`, written again after each change) and the track's ground (`race_ground.json`). Without
// a route, the chunk centers, shown as dots. A new route point snaps to the AI and traffic routes
export async function nfs6Ps2LoadLayout(serializedPaths: string[]): Promise<TrackLayout> {
  const load = async (name: string) => {
    const path = serializedPaths.find(x => x.endsWith(name));
    return path ? await (await fetch(path, { cache: 'no-store' })).json() : null;
  };
  const [world, trackRoute, route, ground]: [BlackBoxWorldLayout | null, any, Nfs6Ps2RouteFile | null, any] =
    await Promise.all([
      load('world_layout.json'),
      load('track_route.json'),
      load('race_route.json'),
      load('race_ground.json'),
    ]);
  const positions = (world?.chunks || []).map(c => yUp(c.position));
  const trackPath = trackRoute || { points: [], closed: false };
  const lanes = (traffic: boolean): TrackRoad[] =>
    (route?.lanes || [])
      .filter(lane => lane.traffic === traffic && lane.points.length > 1)
      .map(lane => ({ points: lane.points.map(yUp), closed: false }));
  const racingLines = lanes(false);
  const trafficLanes = lanes(true);
  const extra: Nfs6Ps2LayoutExtra = { world, route, ground: raceGroundEdges(ground), racingLines, trafficLanes };
  return {
    chunkPositions: positions,
    splinePoints: trackPath.points.length
      ? trackPath.points
      : positions.map(position => ({ position, orientation: 0 })),
    isClosed: trackPath.closed,
    roads: trackPath.roads || [],
    snapRoads: [...racingLines, ...trafficLanes],
    pointsOnly: !trackPath.points.length,
    extra,
  };
}

// The track path's branches, the AI racers' racing lines and the traffic's lanes (chunk 0x34121), the race's route,
// grids, timing lines and ground (`raceRouteOverlays`)
export function nfs6Ps2Overlays(layout: TrackLayout | null): TrackOverlay[] {
  const extra = extraOf(layout);
  return [
    {
      key: 'roads',
      title: 'Track path branches',
      description:
        "The other paths of the track paths chunk 0x80034147: the race's shortcuts, the route distances of their " +
        'points mapped onto the route',
      color: 0x4dd0e1,
      lines: layout?.roads || [],
    },
    {
      key: 'racing_lines',
      title: 'AI racing lines',
      description:
        "The AI racers' routes (chunk 0x34121, routes 1..49): the roads they drive, with their driving lines. A new " +
        'route point snaps to them',
      color: 0xff8a65,
      lines: extra?.racingLines || [],
      hidden: true,
    },
    {
      key: 'traffic_lanes',
      title: 'Traffic lanes',
      description: "The traffic's routes (chunk 0x34121, routes 50..69): its lanes in both directions",
      color: 0x90a4ae,
      lines: extra?.trafficLanes || [],
      hidden: true,
    },
    ...(extra?.route ? raceRouteOverlays(extra.route, extra.ground, NFS6_PS2_OVERLAY_TEXTS) : []),
  ];
}

// NFS Hot Pursuit 2 PS2 track bundle (TRACKS/TRACKB<track>.LZC) in the Black Box worlds' format
// (`serializers/misc/nfs6_ps2_world.py`): one chunk per scenery (`Nfs6Ps2TrackChunks`), written when the map loads it
// and again when it changed (an edit of the race writes none), loaded by the track's visible zones as the game draws
// them (`blackBoxZoneGraph`; a switch in "Scene" loads every one); its objects drawn by `BlackBoxWorldMapEntity` at the
// game's levels of detail, its facades (flowering trees, boats) turned towards the camera, the race objects of the race
// direction picked, each mesh part with its texture's GS settings (alpha test, blending, the textures drawn late after
// the others, clamping, animations); the sky dome on `spherical.png`. Its race route is edited in the mode "Route" and
// saved as another track of its location
export const NFS6_PS2_TRACK_ADAPTER: TrackMapAdapter = {
  loadLayout: nfs6Ps2LoadLayout,
  chunkExport: true,
  bundledTextures: true,
  hasSkybox: true,
  chunkGraph: (nodes, layout, allChunks) => {
    const world = extraOf(layout)?.world;
    return world ? blackBoxZoneGraph(nodes, world, allChunks) : new MapGraph(nodes[0]);
  },
  allChunksSwitch: {
    title: 'Every section',
    description:
      'Every section of the track wherever the camera is, not only those its visible zones (chunk 0x34106) draw ' +
      'there: in a zone its list and the sections 90..99, in none the sections below 100',
  },
  mapEntity: (mapGraph, options) => new BlackBoxWorldMapEntity(mapGraph, options, NFS6_PS2_WORLD_RULES),
  defaultLod: -1,
  lodLabel: lod =>
    lod < 0 ? 'As the game (by distance)' : `Slot ${lod} (${['full detail', 'detail 1', 'detail 2'][lod] || 'detail'})`,
  overlays: (data, files, layout) => nfs6Ps2Overlays(layout || null),
  route: layout => raceRouteInfo(extraOf(layout)?.route, NFS6_PS2_ROUTE_TEXTS),
};
