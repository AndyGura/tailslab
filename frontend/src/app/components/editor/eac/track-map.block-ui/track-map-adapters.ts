import { MapGraph, MapGraphNodeType, Point3 } from '@gg-web-engine/core';
import { RepeatWrapping, Texture } from 'three';
import { NFS2_TRACK_ADAPTER } from './nfs2-track';
import { NFS3_TRACK_ADAPTER } from './nfs3-track';
import { NFS4_TRACK_ADAPTER } from './nfs4-track';
import { NFS5_TRACK_ADAPTER } from './nfs5-track';
import { NFSMW_WORLD_ADAPTER, NFSU2_WORLD_ADAPTER, NFSU_WORLD_ADAPTER } from './blackbox-world';
import { NFS6_PS2_TRACK_ADAPTER } from './nfs6-ps2-track';
import { NFS6_TRACK_ADAPTER } from './nfs6-track';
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
import { TnfsPolygonPropertiesComponent } from './tnfs-polygon-properties/tnfs-polygon-properties.component';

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
  // the URL of an image of the track's textures, by its path in the textures folder without ".png"
  // (`area_textures` of the track's serializer: the area's texture thumbnails), null before they are exported
  textureUrl?: ((path: string) => string) | null;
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
  // every selected handle (a kind the adapter's `handleComponentSelection` names: the section acts on all of them)
  selection?: SpatialHandle[];
}

// The inputs of the adapter's properties of the selected terrain polygons (`polygonComponent`, a
// `TrackPolygonPropertiesBase`): the block, the selected polygons (handles of the kind of polygons, `corners` and
// `vertices`), the track's linked files and layout and the URL of an image of the track's textures (`textureUrl` of
// `TrackAreaProperties`); a component gets the ones it declares
export interface TrackPolygonProperties {
  resourceId?: string;
  resourceSchema?: BlockSchema;
  data?: BlockData;
  polygons?: SpatialHandle[];
  disabled?: boolean;
  linkedFiles?: LinkedFile[];
  layout?: TrackLayout | null;
  textureUrl?: ((path: string) => string) | null;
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
  // one colour (0xRRGGBB) per point of each line, drawn blended along its segments instead of `color`
  pointColors?: number[][];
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
  // the roads a race route's new point snaps to (an edit kind with `route`); defaults to `roads`
  snapRoads?: TrackRoad[];
  // The spline points are not a road (chunk centers of a track without route data): the minimap shows them as dots
  pointsOnly?: boolean;
  // what else the adapter's `loadLayout` read of the track (NFS5: the spline's sections, the chunk of each article),
  // for its area functions
  extra?: any;
}

// A race route the viewer edits (an edit kind with `route`): its points (game coordinates, Y up), whether it is a loop,
// its length (m), the points off the race's ground (indexes) and the race's number; the route panel shows it, with the
// game's words (`texts`, NFSU's without)
export interface TrackRouteInfo {
  race: number | null;
  points: Point3[];
  closed: boolean;
  length: number;
  offGround: number[];
  texts?: TrackRouteTexts;
}

// What the route panel and its "Save as" dialog call a game's races and tell about them
export interface TrackRouteTexts {
  // "race", "track": what is saved
  noun: string;
  // the kinds of a loop and of an open route ("circuit", "sprint")
  loopKind: string;
  openKind: string;
  // the panel's hint under the route's buttons
  hint: string;
  // the dialog's hint over the slots ("{kind}": the route's kind), and its text without one
  saveHint: string;
  noSlots: string;
}

export const NFSU_ROUTE_TEXTS: TrackRouteTexts = {
  noun: 'race',
  loopKind: 'circuit',
  openKind: 'sprint',
  hint:
    'Double-click the ground to add a point after the selected one (none selected: where it lengthens the route ' +
    "least). The race keeps this race's ground, roads and barriers: a route leaving them has no ground for the cars " +
    'and no AI roads there (see "Race\'s ground" and "Roads" in Scene).',
  saveHint:
    "The edited race replaces a {kind} of the game: its TRACKB file is written with this race's route, grid " +
    "and timing lines, ground, roads and barriers, and this race's textures as its TEX<race>TRACK.BIN. The race keeps " +
    "its name and settings (GLOBALB). Back up the game's files first.",
  noSlots:
    'No race to save as: a city circuit (a loop) is saved as a circuit 10xx, a sprint as a sprint 11xx; the drag and ' +
    'drift races and the test track have tracks of their own.',
};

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
  // The game's track entity (nfs-three-lib, shared with nfs-web: what the game draws, its props from the chunks'
  // dummies); the viewer gives it the OBJ chunks of the converter. Defaults to `TrackMapEntity` (no props)
  mapEntity?(mapGraph: MapGraph, options: TrackMapEntityOptions): TrackMapEntity;
  // Models shown for editing from the selection ("Edit model": their resources) changed in their files' tabs: drawn
  // again by the map itself, true when done (a Black Box world's meshes); else the track's assets are exported again
  reloadModels?(map: TrackMapEntity, modelIds: string[]): boolean;
  // Graph of terrain chunks (viewer coordinates), loaded around the camera up to `loadDepth` hops; `layout`: the one
  // applied last; `allChunks`: the switch of `allChunksSwitch` on. Defaults to a chain in chunk order, as a road goes
  chunkGraph?(nodes: MapGraphNodeType[], layout?: TrackLayout | null, allChunks?: boolean): MapGraph;
  // A switch in "Scene" drawing every chunk wherever the camera is instead of those the game draws there (`chunkGraph`'s
  // `allChunks`: NFS HP2 PS2's visible zones), off at first
  allChunksSwitch?: { title: string; description: string };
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
  // Defaults to the handle's `data_path`, also for null
  handlePanels?(data: BlockData, kind: string, id: string): { title: string; path: string; fields?: string[] }[] | null;
  // The race route of the track (from the layout applied last) for the route panel of an edit kind with `route`
  // (`SpatialEditKind.route`: its points added by a double-click, deleted, the route closed, reversed, saved as another
  // race); null for none
  route?(layout: TrackLayout | null): TrackRouteInfo | null;
  // A section after those of a selected handle with more of it (NFS4: a light's glow, a sound source's sound), a
  // component with the inputs of `TrackHandleProperties`; null for a kind without one
  handleComponent?(kind: string): Type<TrackHandleProperties> | null;
  // Whether the `handleComponent` of a kind is shown for any selection (a kind whose section acts on all the selected
  // handles: the NFS HP2 PC racing line), not for one handle only
  handleComponentSelection?(kind: string): boolean;
  // The properties of the selected polygons of a kind of polygons (`SpatialEditKind.polygons_of`: the terrain's, their
  // texture and flags), a component with the inputs of `TrackPolygonProperties`, shown instead of the selected
  // handle's data; null for a kind without one
  polygonComponent?(kind: string): Type<TrackPolygonProperties> | null;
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
  mapEntity: (mapGraph, options) => new TnfsTrackMapEntity(mapGraph, options),
  pointsPerChunk: TNFS_POINTS_PER_CHUNK,
  areaComponent: TnfsTrackAreaComponent,
  // the props are reached by the area and the selection
  commonFields: [
    'loop_chunk',
    'num_chunks',
    'unk0',
    'objs_size',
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
  polygonComponent: kind => (kind === 'terrain_polygon' ? TnfsPolygonPropertiesComponent : null),
};

// TNFS PlayStation and Over Drivin' Skyline Memorial TRI (`Z<track>.TRI`): the PC TRI's editor; the serializer writes its
// textures, prop models and horizon (of the PSH of the time of day and the rally one, `Z<track>_POR.FAM`, picked in the
// linked files) next to the chunks in the folders of a PC FAM's export
export const TNFS_PSX_TRACK_ADAPTER: TrackMapAdapter = {
  ...TNFS_TRACK_ADAPTER,
  textureArchive: undefined,
  textureArchiveSettings: undefined,
  bundledTextures: true,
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

// Keyed by block class name, as found in `BlockSchema.block_class_mro`
export const TRACK_MAP_ADAPTERS: { [blockClass: string]: TrackMapAdapter } = {
  TriMap: TNFS_TRACK_ADAPTER,
  TnfsPsxTriMap: TNFS_PSX_TRACK_ADAPTER,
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
