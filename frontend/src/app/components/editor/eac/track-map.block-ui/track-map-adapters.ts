import { MapGraph, MapGraphNodeType, Point3 } from '@gg-web-engine/core';
import { RepeatWrapping, Texture } from 'three';
import { nfs6Route } from './nfs6-route';
import { NFS2_TRACK_ADAPTER } from './nfs2-track';
import { NFS3_TRACK_ADAPTER } from './nfs3-track';
import { NFS4_TRACK_ADAPTER } from './nfs4-track';
import { NFS5_TRACK_ADAPTER } from './nfs5-track';
import { NFSMW_WORLD_ADAPTER, NFSU2_WORLD_ADAPTER, NFSU_WORLD_ADAPTER } from './blackbox-world';
import { TextureAnimation } from '../../../../../nfs-three-lib/texture-animation';
import { Type } from '@angular/core';
import { BlockData, BlockSchema } from '../../types';
import { LinkedFile } from '../../../../services/api/api-types';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { ViewerSkyTime } from '../../common/model-editor/viewer-sky';
import { TrackMapEntity, TrackMapEntityOptions } from '../../../../../nfs-three-lib/track-map-entity';
import { TnfsTrackMapEntity } from '../../../../../nfs-three-lib/tnfs-track-map-entity';
import {
  TNFS_POINTS_PER_CHUNK,
  tnfsAreaShapes,
  tnfsChunkProps,
  tnfsHandleArea,
  tnfsHandlePanels,
  tnfsLaneOverlays,
} from './tnfs-track';
import { TnfsTrackAreaComponent } from './tnfs-track-area/tnfs-track-area.component';

// A road spline point in game coordinates (Y up); orientation is the heading in radians
export interface TrackSplinePoint {
  position: Point3;
  orientation: number;
  // the record of the game the point is (NFS5: the road spline slice of a race route point)
  slice?: number;
  // the chunk the point belongs to, when the chunks are no fixed number of points (NFS5: the road piece nearest to it);
  // else the adapter's `pointsPerChunk`
  chunk?: number;
}

// The sidebar sections showing the data of the selected road point (the area), given the block and the road point: an
// area component gets the ones it declares as inputs
export interface TrackAreaProperties {
  resourceId?: string;
  resourceSchema?: BlockSchema;
  data?: BlockData;
  splineIndex: number;
  disabled?: boolean;
  // the track's linked files as picked in the GUI (given again after a pick): what the sections read of them
  linkedFiles?: LinkedFile[];
  // the layout applied last (`TrackMapAdapter.loadLayout`: its `extra`)
  layout?: TrackLayout | null;
}

// The inputs of the adapter's section of a selected handle (`handleComponent`): the block, the edit kind and the
// handle; a component gets the ones it declares
export interface TrackHandleProperties {
  resourceId?: string;
  resourceSchema?: BlockSchema;
  data?: BlockData;
  kind?: string;
  handleId?: string;
  disabled?: boolean;
  linkedFiles?: LinkedFile[];
  // the selected handle as loaded
  handle?: SpatialHandle;
}

// What the viewport draws for the selected area, in game coordinates (Y up): a closed line around it (a terrain
// chunk), a line across the road at the road point (its terrain row), posts at its verges and barriers
export interface TrackAreaShapes {
  outline: Point3[];
  slice: Point3[];
  posts: { position: Point3; kind: 'verge' | 'barrier' }[];
}

// Lines drawn over the track, in game coordinates (Y up): what the viewer shows but nothing draws (TNFS: the lanes the
// AI drives; an AI path whose points an edit kind moves). Each one is a "Scene" switch
export interface TrackOverlay {
  key: string;
  title: string;
  // tooltip of its switch
  description?: string;
  color: number;
  lines: TrackRoad[];
  // switched off at first
  hidden?: boolean;
}

// Handles of an edit kind in the selected area (the props of a TNFS chunk), listed in a sidebar section: a click
// selects one in that edit mode
export interface TrackAreaHandles {
  kind: string;
  title: (splineIndex: number, layout?: TrackLayout | null) => string;
  list(data: BlockData, splineIndex: number, layout?: TrackLayout | null): { id: string; label: string }[];
}

// A road of the track besides the main road spline (alternative routes, shortcuts, branches, roads of junctions), in
// game coordinates (Y up)
export interface TrackRoad {
  points: Point3[];
  closed: boolean;
}

// Chunk positions, road spline, loop flag and other roads of a track
export interface TrackLayout {
  // null: positions come from `terrain_chunks.json`
  chunkPositions: Point3[] | null;
  splinePoints: TrackSplinePoint[];
  isClosed: boolean;
  // drawn on the minimap with the road spline. Defaults to none
  roads?: TrackRoad[];
  // The spline points are not a road (chunk centers of a track without route data): the minimap shows them as dots
  pointsOnly?: boolean;
  // what else the adapter's `loadLayout` read of the track (NFS5: the spline's sections, the chunk of each article),
  // for its area functions
  extra?: any;
}

// A race route the viewer edits (an edit kind with `route`): its points (game coordinates, Y up), whether it is a loop,
// its length (m), the points off the race's ground (indexes) and the race's number; the route panel shows it
export interface TrackRouteInfo {
  race: number | null;
  points: Point3[];
  closed: boolean;
  length: number;
  offGround: number[];
}

// Per-game differences of the chunked track viewer (`TrackMapBlockUiComponent`). Everything else
// (world, camera, sky, chunk streaming, fly-to, linked files panel) is shared.
// A camera place of the viewer (`TrackMapAdapter.homeView`): its position and the point it looks at (game
// coordinates, Y up), the area (road point index) selected
export interface TrackHomeView {
  position: Point3;
  target: Point3;
  area: number;
}

export interface TrackMapAdapter {
  // Terrain chunk positions, in game coordinates (Y up). One serialized `terrain_chunk_<i>.obj` per item. When not
  // set, positions are read from `terrain_chunks.json`, written by the serializer next to the chunks
  chunkPositions?(data: BlockData): Point3[];
  // For tracks whose block data doesn't carry the road spline: reads chunk positions, spline and loop flag from the
  // files serialized for the viewer. When set, `chunkPositions`, `splinePoints` and `isClosed` are not used
  loadLayout?(serializedPaths: string[]): Promise<TrackLayout>;
  // Road spline for the minimap and the "Spline item" fly-to. Defaults to the chunk positions
  splinePoints?(data: BlockData): TrackSplinePoint[];
  // Whether the last chunk connects to the first one. Defaults to true
  isClosed?(data: BlockData): boolean;
  // The other roads of the track, drawn on the minimap with the road spline. Defaults to none
  roads?(data: BlockData): TrackRoad[];
  // Key of the track serializer's linked file (library/linked_files.py) the terrain textures come from: the archive the
  // backend reads (picked in the linked files panel) is exported and its images loaded as `<name>.png`
  textureArchive?: string;
  // Terrain textures are written by the track serializer to `textures/<name>.png` next to the chunks, so there
  // is no texture archive
  bundledTextures?: boolean;
  // Alpha test of terrain materials, for textures with alpha masks (foliage, fences)
  terrainAlphaTest?: number;
  // Meshes of the chunks and props with vertex colours (OBJ `v` colours: NFS3 / NFS4 FRD vertex shading, as written
  // by the serializer) draw texel x colour as the game (`vertexShadingMaterial`). Defaults to false: the colours are
  // not drawn
  terrainVertexShading?: boolean;
  // Serializer settings patch used when exporting the texture archive
  textureArchiveSettings?: { [key: string]: any };
  // Whether the texture archive provides a spherical skybox texture (with `bundledTextures`: the track serializer
  // writes it next to the chunks)
  hasSkybox: boolean;
  // The time of day of the viewer's sky and lighting the track is shown under first (the toolbar toggles it). Defaults
  // to day
  defaultSky?(data: BlockData): ViewerSkyTime;
  // Wrapping/orientation of terrain textures. Defaults to repeat in both directions
  setupTerrainTexture?(texture: Texture): void;
  // Animated terrain textures by texture name, read from the files the track serializer wrote (the frames' textures
  // are next to the others): the world shows their frames by the time. Defaults to none
  textureAnimations?(serializedPaths: string[]): Promise<{ [texture: string]: TextureAnimation }>;
  // The game's track entity (nfs-three-lib, shared with nfs-web: what the game draws, its props from the chunks'
  // dummies); the viewer gives it the OBJ chunks of the converter. Defaults to `TrackMapEntity` (no props)
  mapEntity?(mapGraph: MapGraph, options: TrackMapEntityOptions): TrackMapEntity;
  // Graph of terrain chunks (viewer coordinates), loaded around the camera up to `loadDepth` hops; `layout`: the one
  // applied last. Defaults to a chain in chunk order, as a road goes
  chunkGraph?(nodes: MapGraphNodeType[], layout?: TrackLayout | null): MapGraph;
  // How many graph hops around the camera are loaded. Defaults to 40
  loadDepth?: number;
  // The camera's far plane, metres (default 10 km): a world drawing a sky dome farther away (NFSMW's)
  cameraFar?: number;
  // Where the camera starts once the layout is loaded and where Home takes it (game coordinates, Y up), and the area
  // picked there (an open world: a street near its centre); default: flying to the area's road point
  homeView?(layout: TrackLayout | null): TrackHomeView | null;
  // Minimap shows spline points as dots instead of a road line
  minimapPointsOnly?: boolean;
  // The minimap highlights the area by the outline of its `areaShapes` (an NFSMW section's boundary), not by the road
  // points of its chunk
  minimapAreaOutline?: boolean;
  // The level of detail shown first (default 0) and the names of the levels in "Scene" (default "LOD <n>")
  defaultLod?: number;
  lodLabel?(lod: number): string;
  // What a road point of the area is called in the sidebar and the status bar (default "Road point"; an NFSMW world's
  // points are its sections)
  areaNoun?: string;
  // The track serializer writes the files of single chunks when the viewer loads them, and again only when their
  // data changed (`serialize_chunks`, serializers/common/chunk_export.py): edits reload only the chunks they changed.
  // Chunk positions come from `chunkPositions`, or with `loadLayout` from the whole-track `files` `serialize_chunks`
  // returns (written again after every change: a road kept in a linked file). Any change reloads the chunks it changed
  // (a change of a linked file too: its data is in their fingerprints)
  chunkExport?: boolean;
  // Road spline points per terrain chunk: the area's chunk, stepped by in the sidebar. Without it the track has no
  // chunks of road points
  pointsPerChunk?: number;
  // The sidebar sections with the data of the selected road point (the area), a component with the inputs of
  // `TrackAreaProperties`; `commonFields`: the fields of the "Track" section (the whole block is in the "Data" tab)
  areaComponent?: Type<TrackAreaProperties>;
  commonFields?: string[];
  // The selected area drawn in the viewport. Defaults to a marker at the road point only. `layout`: the one applied
  // last
  areaShapes?(
    data: BlockData,
    splineIndex: number,
    splinePoints: TrackSplinePoint[],
    layout?: TrackLayout | null,
  ): TrackAreaShapes | null;
  // The road point of a selected spatial edit handle (`handle`: as loaded): the area follows the selection
  handleArea?(
    data: BlockData,
    kind: string,
    id: string,
    layout?: TrackLayout | null,
    handle?: SpatialHandle,
  ): number | null;
  // The handles of an edit kind in the area, listed in the sidebar
  areaHandles?: TrackAreaHandles;
  // Lines drawn over the track, from the data or the files the serializer wrote (`serializedPaths`: of the whole
  // export, or the whole-track `files` of a chunked one; `layout`: the one applied last); asked again after every
  // change
  overlays?(
    data: BlockData,
    serializedPaths: string[],
    layout?: TrackLayout | null,
  ): TrackOverlay[] | Promise<TrackOverlay[]>;
  // The data shown for a selected handle (paths relative to the block; `fields`: those shown of it, all without).
  // Defaults to the handle's `data_path`
  handlePanels?(data: BlockData, kind: string, id: string): { title: string; path: string; fields?: string[] }[];
  // The race route of the track (from the layout applied last) for the route panel of an edit kind with `route`
  // (`SpatialEditKind.route`: its points added by a double-click, deleted, the route closed, reversed, saved as another
  // race); null for none
  route?(layout: TrackLayout | null): TrackRouteInfo | null;
  // A section after those of a selected handle with more of it (NFS4: a light's glow, a sound source's sound), a
  // component with the inputs of `TrackHandleProperties`; null for a kind without one
  handleComponent?(kind: string): Type<TrackHandleProperties> | null;
}

// TNFS TRI: 4 road spline points per terrain chunk; props and textures come from a FAM file in
// SIMDATA/{E,G,N}TRACKFM next to SIMDATA/MISC where the TRI lives
export const TNFS_TRACK_ADAPTER: TrackMapAdapter = {
  chunkPositions: data =>
    (data['road_spline'] || [])
      .filter((_: any, i: number) => i % TNFS_POINTS_PER_CHUNK === 0)
      .slice(0, data['num_chunks'])
      .map((p: any) => p.position),
  splinePoints: data =>
    (data['road_spline'] || [])
      .slice(0, (data['num_chunks'] || 0) * TNFS_POINTS_PER_CHUNK)
      .map((p: any) => ({ position: p.position, orientation: p.orientation })),
  isClosed: data => data['loop_chunk'] !== 0,
  textureArchive: 'tnfs_track_fam',
  textureArchiveSettings: {
    geometry__save_obj: true,
    geometry__save_blend: false,
    geometry__export_to_gg_web_engine: false,
  },
  hasSkybox: true,
  chunkExport: true,
  mapEntity: (mapGraph, options) => new TnfsTrackMapEntity(mapGraph, options),
  pointsPerChunk: TNFS_POINTS_PER_CHUNK,
  areaComponent: TnfsTrackAreaComponent,
  // the props are reached by the area and the selection
  commonFields: [
    'loop_chunk',
    'num_chunks',
    'unk0',
    'unk1',
    'position',
    'unknowns0',
    'chunks_size',
    'fence_texture_id',
    'num_prop_descr',
    'num_props',
    'unk2',
    'prop_descr',
  ],
  areaShapes: tnfsAreaShapes,
  overlays: data => tnfsLaneOverlays(data),
  handleArea: tnfsHandleArea,
  areaHandles: {
    kind: 'prop',
    title: n => `Props of chunk ${Math.floor(n / TNFS_POINTS_PER_CHUNK)}`,
    list: tnfsChunkProps,
  },
  handlePanels: tnfsHandlePanels,
};

// NFS6 race route (levelNN/aipaths.dat): one chunk per compartment ("compNN.o" listed in drvpath.ini), textures
// come with the chunks. The road paths the route doesn't use are the other roads
export const NFS6_TRACK_ADAPTER: TrackMapAdapter = {
  splinePoints: data => nfs6Route(data).points,
  isClosed: data => nfs6Route(data).closed,
  roads: data => nfs6Route(data).roads,
  bundledTextures: true,
  terrainAlphaTest: 0.5,
  hasSkybox: false,
  setupTerrainTexture: (texture: Texture) => {
    texture.wrapS = RepeatWrapping;
    texture.wrapT = RepeatWrapping;
    texture.colorSpace = 'srgb';
    texture.anisotropy = 8;
  },
};

// Every node is connected to `k` nearest ones, so the camera loads chunks around it in every direction (a city).
// Separate clusters are joined by their closest nodes, so that every node is reachable from the returned root
export function proximityChunkGraph(nodes: MapGraphNodeType[], k: number = 8): MapGraph {
  const graphs = nodes.map(n => new MapGraph(n));
  const distSq = (i: number, j: number) =>
    (nodes[i].position.x - nodes[j].position.x) ** 2 +
    (nodes[i].position.y - nodes[j].position.y) ** 2 +
    (nodes[i].position.z - nodes[j].position.z) ** 2;
  for (let i = 0; i < nodes.length; i++) {
    nodes
      .map((_, j) => ({ j, d: distSq(i, j) }))
      .filter(x => x.j !== i)
      .sort((a, b) => a.d - b.d)
      .slice(0, k)
      .forEach(({ j }) => graphs[i].addAdjacent(graphs[j]));
  }
  if (!graphs.length) {
    return new MapGraph({ path: '', position: { x: 0, y: 0, z: 0 }, loadOptions: {} });
  }
  const connected = new Set(graphs[0].nodes());
  while (connected.size < graphs.length) {
    let best: [number, number, number] = [-1, -1, Infinity];
    for (let i = 0; i < graphs.length; i++) {
      if (!connected.has(graphs[i])) {
        continue;
      }
      for (let j = 0; j < graphs.length; j++) {
        if (!connected.has(graphs[j]) && distSq(i, j) < best[2]) {
          best = [i, j, distSq(i, j)];
        }
      }
    }
    graphs[best[0]].addAdjacent(graphs[best[1]]);
    graphs[best[1]].nodes().forEach(n => connected.add(n));
  }
  return graphs[0];
}

// Layout of an NFS Hot Pursuit 2 PS2 track bundle from the serializer's files: chunk positions of `terrain_chunks.json`,
// the race route and the other roads of `track_route.json`. Without a route, the chunk centers, shown as dots
async function loadTrackRouteLayout(serializedPaths: string[]): Promise<TrackLayout> {
  const load = async (name: string) => {
    const path = serializedPaths.find(x => x.endsWith(name));
    return path ? await (await fetch(path)).json() : null;
  };
  const chunks: Point3[] = (await load('terrain_chunks.json')) || [];
  const route = (await load('track_route.json')) || { points: [], closed: false };
  return {
    chunkPositions: chunks,
    splinePoints: route.points.length ? route.points : chunks.map((position: Point3) => ({ position, orientation: 0 })),
    isClosed: route.closed,
    roads: route.roads || [],
    pointsOnly: !route.points.length,
  };
}

// NFS Hot Pursuit 2 PS2 track bundle (TRACKS/TRACKB<track>.LZC): one chunk per scenery, textures come with the chunks,
// the sky dome on `spherical.png` next to them. The serializer writes the chunk positions to `terrain_chunks.json`, the
// race route and the other track paths (`roads`, with heights from the world) to `track_route.json` and the textures'
// GS settings to `textures.json` (the animated ones' `animation`: water, tunnel and traffic lights, helicopter rotors)
export const NFS6_PS2_TRACK_ADAPTER: TrackMapAdapter = {
  loadLayout: loadTrackRouteLayout,
  bundledTextures: true,
  terrainAlphaTest: 0.5,
  hasSkybox: true,
  setupTerrainTexture: (texture: Texture) => {
    texture.wrapS = RepeatWrapping;
    texture.wrapT = RepeatWrapping;
    texture.colorSpace = 'srgb';
    texture.anisotropy = 8;
  },
  chunkGraph: nodes => proximityChunkGraph(nodes),
  loadDepth: 3,
  textureAnimations: async (serializedPaths: string[]) => {
    const path = serializedPaths.find(x => x.endsWith('textures.json'));
    const settings: { [texture: string]: { animation?: TextureAnimation } } = path
      ? await (await fetch(path)).json()
      : {};
    return Object.fromEntries(
      Object.entries(settings)
        .filter(([, x]) => x.animation)
        .map(([name, x]) => [name, x.animation!]),
    );
  },
};

// Keyed by block class name, as found in `BlockSchema.block_class_mro`
export const TRACK_MAP_ADAPTERS: { [blockClass: string]: TrackMapAdapter } = {
  TriMap: TNFS_TRACK_ADAPTER,
  TrkMap: NFS2_TRACK_ADAPTER,
  FrdMap: NFS3_TRACK_ADAPTER,
  Nfs4FrdMap: NFS4_TRACK_ADAPTER,
  Nfs6AiPaths: NFS6_TRACK_ADAPTER,
  CrpGeometry: NFS5_TRACK_ADAPTER,
  Nfsu2LocationBundle: NFSU2_WORLD_ADAPTER,
  NfsmwLocationBundle: NFSMW_WORLD_ADAPTER,
  NfsuTrackBundle: NFSU_WORLD_ADAPTER,
  Nfs6Ps2TrackBundle: NFS6_PS2_TRACK_ADAPTER,
};

export function findTrackMapAdapter(blockClassMro: string | undefined): TrackMapAdapter | null {
  for (const className of (blockClassMro || '').split('__')) {
    if (TRACK_MAP_ADAPTERS[className]) {
      return TRACK_MAP_ADAPTERS[className];
    }
  }
  return null;
}
