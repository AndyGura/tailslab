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
import { Nfs6PolygonPropertiesComponent } from './nfs6-polygon-properties/nfs6-polygon-properties.component';

// The race route of an NFS Hot Pursuit 2 PC level as the serializer writes it ("race_route.json", `Nfs6Race.route_json`
// of resources/eac/maps/nfs6_race.py): NFSU's route file with the other road paths (`roads`), the police helicopter's
// flight paths (`helicopter`) and the compartment chain of drvpath.ini (`compartments`); [x, y, z] world axes (z up)
export interface Nfs6RouteFile extends BlackBoxRouteFile {
  roads: number[][][];
  helicopter: number[][][];
  compartments: number[];
}

// What `nfs6LoadLayout` read besides the layout: the race route (null for none), the edges of the floors of the race's
// compartments, the helicopter's flight paths, the chain's floors by chunk (null without a chain)
export interface Nfs6LayoutExtra {
  route: Nfs6RouteFile | null;
  ground: TrackRoad[];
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

// The layout of an NFS Hot Pursuit 2 PC level from the serializer's files: chunk positions of `terrain_chunks.json`
// (game coordinates), the race route, the other road paths and the flight paths of `race_route.json` (written again
// after each change) and the race's compartments' floors (`race_ground.json`: their edges, the chain's chunks and
// each one's floor). Without a route, the chunk centers, shown as dots. A new route point snaps to the road paths
export async function nfs6LoadLayout(serializedPaths: string[]): Promise<TrackLayout> {
  const load = (name: string) => fetchExportJson(serializedPaths, name);
  const [chunks, route, ground]: [Point3[] | null, Nfs6RouteFile | null, any] = await Promise.all([
    load('terrain_chunks.json'),
    load('race_route.json'),
    load('race_ground.json'),
  ]);
  const positions = chunks || [];
  const otherRoads = roads(route?.roads);
  const extra: Nfs6LayoutExtra = {
    route,
    ground: raceGroundEdges(ground),
    helicopter: roads(route?.helicopter),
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

// The other road paths (shortcuts, other roads), the helicopter's flight paths, the race's route, grid, line and
// compartments (`raceRouteOverlays`)
export function nfs6Overlays(layout: TrackLayout | null): TrackOverlay[] {
  const extra = layoutExtra<Nfs6LayoutExtra>(layout);
  return [
    {
      key: 'roads',
      title: 'Other road paths',
      description:
        'The road paths (aipaths.dat) off the race route: shortcuts and other roads the AI drives, joined to the ' +
        'route where their ends meet its points (within 1 m)',
      color: 0x4dd0e1,
      lines: layout?.roads || [],
    },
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

// The road point (of the route, else a chunk's centre) nearest in plan to a selected terrain vertex or polygon (handle
// positions in export axes, z up); null for the other kinds
export function nfs6HandleArea(kind: string, splinePoints: TrackSplinePoint[], handle?: SpatialHandle): number | null {
  if ((kind !== 'terrain' && kind !== 'terrain_polygon') || !handle) {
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

// NFS Hot Pursuit 2 PC level (tracks/<location>/levelNN/aipaths.dat): one chunk per compartment of the location (the
// level's own where compartments overlap, `Nfs6AiPathsSerializer.serialize_chunks`), written when the map loads it
// (an edit of the race writes none), textures come with the chunks; drawn as NFSHP2.exe draws it
// (`Nfs6TrackMapEntity`: the microcodes, the fog of the camera's node, the sky and the persistent model of
// persist.viv); the level's props (level.dat's game objects) are dummies of the chunks with their levelG.o models in
// "props/". Its race route is edited in the mode "Route" and saved as another level of its location, the props in
// "Props", the compartments' vertices in "Terrain", their triangles in "Polygons" (`Nfs6PolygonPropertiesComponent`)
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
  polygonComponent: kind => (kind === 'terrain_polygon' ? Nfs6PolygonPropertiesComponent : null),
};
