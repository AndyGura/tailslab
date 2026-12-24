import {
  AfterViewInit,
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  ElementRef,
  inject,
  NgZone,
  OnChanges,
  OnDestroy,
  reflectComponentType,
  SimpleChanges,
  Type,
  ViewChild,
} from '@angular/core';
import { FileTabContext } from '../../../../services/file-tab-context';
import { GuiComponent } from '../../gui.component';
import {
  createInlineTickController,
  Entity3d,
  FreeCameraController,
  Gg3dWorld,
  MapGraph,
  MapGraphNodeType,
  Pnt3,
  Point2,
  Point3,
  Qtrn,
  Renderer3dEntity,
} from '@gg-web-engine/core';
import {
  BehaviorSubject,
  debounceTime,
  distinctUntilChanged,
  filter,
  skip,
  Subject,
  Subscription,
  takeUntil,
  tap,
} from 'rxjs';
import {
  AmbientLight,
  Camera,
  Color,
  CubeReflectionMapping,
  DoubleSide,
  Group,
  Material,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  PerspectiveCamera,
  Points,
  Quaternion,
  Raycaster,
  Texture,
  TextureLoader,
  Vector2,
  Vector3,
} from 'three';
import { ThreeGgWorld, ThreeSceneComponent, ThreeVisualTypeDocRepo } from '@gg-web-engine/three';
import { BlockData, Resource } from '../../types';
import {
  VIEW_MODE_IGNORE,
  ViewMode,
  ViewModeController,
} from '../../common/model-editor/view-mode-toolbar/view-mode.controller';
import { setViewerSky, VIEWER_AMBIENT_SHARE, ViewerSkyTime } from '../../common/model-editor/viewer-sky';
import {
  findTrackMapAdapter,
  TrackAreaProperties,
  TrackAreaShapes,
  TrackHandleProperties,
  TrackOverlay,
  TrackPolygonProperties,
  TrackRoad,
  TrackLayout,
  TrackMapAdapter,
  TrackRouteInfo,
  TrackSplinePoint,
} from './track-map-adapters';
import { TrackRoutePanelComponent } from './track-route-panel/track-route-panel.component';
import { LineSegments2 } from 'three/examples/jsm/lines/LineSegments2.js';
import { clearTrackLines, polylinePositions, setTrackLineResolution, trackLineSegments } from './track-lines';
import {
  raceObjectScenes,
  TrackEntity,
  TrackMapEntity,
  TrackRaceObjects,
} from '../../../../../nfs-three-lib/track-map-entity';
import { ObjTrackChunkSource, TrackChunkFiles } from '../../../../../nfs-three-lib/obj-track-chunk-source';
import { TrackMapEntityOptions } from '../../../../../nfs-three-lib/track-map-entity';
import { TrackSceneOption } from '../../../../../nfs-three-lib/track-controller';
import { TrackProp } from '../../../../../nfs-three-lib/track-props-controller';
import { SpatialEditController, SpatialEditHost, SpatialMove } from '../../common/spatial-edit/spatial-edit.controller';
import {
  dataPathResource,
  ensureDataPath,
  handleNoun,
  movedKind,
  SpatialEditKind,
  SpatialHandle,
  spatialEditKinds,
  AssetRef,
} from '../../common/spatial-edit/spatial-edit.types';
import { SelectionOrbit } from '../../common/spatial-edit/selection-orbit';
import { groundPivot, TrackCameraMode, TrackCameraModes } from './track-camera';
import { iconPoints, setPointPositions } from '../../common/spatial-edit/spatial-icons';
import { MeshVertexLookup, MeshVertexRef, moveMeshVertices } from '../../common/spatial-edit/mesh-vertex-lookup';
import { MinimapRoad, MinimapComponent } from '../../common/minimap/minimap.component';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { ViewModeToolbarComponent } from '../../common/model-editor/view-mode-toolbar/view-mode-toolbar.component';
import {
  Editor3dShellComponent,
  Editor3dView,
} from '../../common/model-editor/editor-3d-shell/editor-3d-shell.component';
import { SpatialEditToolbarComponent } from '../../common/spatial-edit/spatial-edit-toolbar/spatial-edit-toolbar.component';
import { SpatialSelectionPanelComponent } from '../../common/spatial-edit/spatial-selection-panel/spatial-selection-panel.component';
import { AssetLinksComponent } from '../../common/asset-links/asset-links.component';
import { EditWarningsComponent } from '../../common/edit-warnings/edit-warnings.component';
import { isFileId, isSameFile, pathToId, splitId } from '../../../../utils/join-id';
import { uniqueId } from '../../../../utils/unique-id';
import { LinkedFilesComponent } from '../../common/linked-files/linked-files.component';
import { BlockActionsComponent } from '../../common/block-actions/block-actions.component';
import { LinkedFile } from '../../../../services/api/api-types';
import { CompoundBlockUiComponent } from '../../library/compound.block-ui/compound.block-ui.component';
import { CompactFieldsComponent } from '../../common/compact-fields/compact-fields.component';
import { ChunkBundleBlockUiComponent } from '../../blackbox/chunk-bundle.block-ui/chunk-bundle.block-ui.component';
import { AsyncPipe, NgComponentOutlet } from '@angular/common';

// Focus brings the camera this close to the selection
const FOCUS_DISTANCE = 15;

// the camera's far plane (m) of a track without its own (`TrackMapAdapter.cameraFar`), gg-web-engine's default
const DEFAULT_CAMERA_FAR = 10000;

// Mesh vertices at a terrain handle's position (the OBJ splits the terrain by texture, so a vertex has copies) are
// within this distance of it
const VERTEX_MATCH_DISTANCE = 0.005;

// keys of the edit modes, in the order of the kinds (View: Tab)
const MODE_KEYS = ['1', '2', '3', '4', '5'];

// a left press of the orbit camera's view mode moving this far (px) turns the camera, a shorter one is a click picking
// the area
const ORBIT_DRAG_THRESHOLD = 4;

// a route point added by a double-click goes to the nearest road within this distance (m)
const ROUTE_SNAP_DISTANCE = 12;
// the selection a double-click's first click cleared, taken back within this time (ms)
const DOUBLE_CLICK_TIME = 600;

// the sidebar's sections of the area follow it after this pause (ms): stepping or dragging along the track stays fluid
const AREA_PANELS_DELAY = 150;

// the area drawn in the viewport: its outline, the road point's row, posts at the verges and barriers (m high)
const AREA_OUTLINE_COLOR = 0x4a90e2;
const AREA_SLICE_COLOR = 0xffcc80;
const AREA_POST_COLORS = { verge: 0xffeb3b, barrier: 0xff5252 };
const AREA_POST_HEIGHT = 1.5;
// the lines lie this far (m) over the terrain
const AREA_LINE_LIFT = 0.15;
// the overlays' lines (AI paths) lie this far (m) over the road
const OVERLAY_LINE_LIFT = 0.3;

// What a drag moves before the files are written again, per selected handle: copies of a terrain vertex in the loaded
// meshes, props, what the map's entity draws of it itself (`TrackMapEntity.previewMove`)
interface SpatialPreview {
  vertices: MeshVertexRef[];
  props: TrackProp[];
  move: ((position: Point3, rotation: Quaternion | null) => void) | null;
}

// A sidebar section with data of the block (of the selection)
interface DataPanel {
  title: string;
  resource: Resource;
  // the fields shown, all without
  fields?: string[];
}

// Game coordinates (Y up) -> viewer coordinates (Z up)
function toViewer(p: Point3): Point3 {
  return { x: p.x, y: p.z, z: p.y };
}

// The nearest point (game coordinates, Y up) of the roads to a point of the ground (viewer x, y) within `reach`, null
// for none
export function nearestRoadPoint(roads: TrackRoad[], x: number, y: number, reach: number): Point3 | null {
  let best: Point3 | null = null;
  let bestDistance = reach * reach;
  for (const road of roads) {
    const points = road.closed && road.points.length > 2 ? [...road.points, road.points[0]] : road.points;
    for (let i = 1; i < points.length; i++) {
      const a = points[i - 1];
      const b = points[i];
      const dx = b.x - a.x;
      const dz = b.z - a.z;
      const squared = dx * dx + dz * dz;
      const t = squared > 0 ? Math.min(Math.max(((x - a.x) * dx + (y - a.z) * dz) / squared, 0), 1) : 0;
      const p = { x: a.x + dx * t, y: a.y + (b.y - a.y) * t, z: a.z + dz * t };
      const distance = (p.x - x) ** 2 + (p.z - y) ** 2;
      if (distance < bestDistance) {
        best = p;
        bestDistance = distance;
      }
    }
  }
  return best;
}

// Where a new point (viewer x, y) goes into a route when no point is selected: after the point (an index, -1 before the
// first one) where it lengthens the route least; at the end of an empty route
export function routeInsertAfter(route: TrackRouteInfo | null, x: number, y: number): number | null {
  const points = route?.points || [];
  if (points.length < 2) {
    return null;
  }
  const distance = (a: Point3, b: { x: number; z: number }) => Math.hypot(a.x - b.x, a.z - b.z);
  const p = { x, z: y };
  const segments = route!.closed ? points.length : points.length - 1;
  let best = { after: points.length - 1, added: distance(points[points.length - 1], p) };
  if (!route!.closed && distance(points[0], p) < best.added) {
    best = { after: -1, added: distance(points[0], p) };
  }
  for (let i = 0; i < segments; i++) {
    const a = points[i];
    const b = points[(i + 1) % points.length];
    const added = distance(a, p) + distance(b, p) - Math.hypot(a.x - b.x, a.z - b.z);
    if (added < best.added) {
      best = { after: i, added };
    }
  }
  return best.after;
}

// The files of a chunk the partial export wrote (its OBJ, extra JSON, or other files: an NFSMW world's section), null
// when it wrote none
function chunkFilesOf(chunk: { fingerprint: string; files: string[] } | undefined): TrackChunkFiles | null {
  if (!chunk?.files.length) {
    return null;
  }
  return {
    obj: chunk.files.find(f => f.endsWith('.obj')) || null,
    extra: chunk.files.find(f => f.endsWith('_extra.json')) || null,
    version: chunk.fingerprint,
    files: chunk.files,
  };
}

/**
 * The 3D editor of a track, in an `Editor3dShellComponent` as the model editor: chunked terrain shared by TNFS (TRI),
 * NFS2 (TRK), NFS3 (FRD), NFS4 (FRD), NFS5 (CRP), NFS6 and NFSU tracks; per-game differences live in a
 * `TrackMapAdapter`, picked by the block class. The free camera flies along the track (a drag or the right button held
 * turns it, WASD with it flies), the minimap in the sidebar picks a road point and flies there. The selected road point
 * is the area: a click on the terrain in the view mode picks it, a selected handle of an edit mode takes it along; the
 * sidebar shows its data (the adapter's `areaComponent`: TNFS road point, terrain chunk, AI speeds; `areaHandles`: the
 * chunk's props), the viewport draws it (`areaShapes`). The "Data" tab shows the whole block
 */
@Component({
  selector: 'app-track-map-block-ui',
  templateUrl: './track-map.block-ui.component.html',
  styleUrls: ['./track-map.block-ui.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    Editor3dShellComponent,
    MatProgressSpinner,
    MatIcon,
    MatTooltip,
    ViewModeToolbarComponent,
    SpatialEditToolbarComponent,
    SpatialSelectionPanelComponent,
    AssetLinksComponent,
    EditWarningsComponent,
    MinimapComponent,
    CompoundBlockUiComponent,
    CompactFieldsComponent,
    ChunkBundleBlockUiComponent,
    AsyncPipe,
    NgComponentOutlet,
    LinkedFilesComponent,
    BlockActionsComponent,
    TrackRoutePanelComponent,
  ],
  host: { class: 'full-screen-editor' },
})
export class TrackMapBlockUiComponent extends GuiComponent implements AfterViewInit, OnChanges, OnDestroy {
  @ViewChild('previewCanvasContainer') previewCanvasContainer!: ElementRef<HTMLDivElement>;
  @ViewChild('previewCanvas') previewCanvas!: ElementRef<HTMLCanvasElement>;
  @ViewChild(Editor3dShellComponent) shell?: Editor3dShellComponent;

  previewLoading$: BehaviorSubject<boolean> = new BehaviorSubject<boolean>(true);
  view: Editor3dView = '3d';

  // a Black Box track bundle (NFSU TRACKB*.lzc, NFS HP2 PS2 TRACKB<track>.LZC): its chunks in the "Data" tab as the
  // chunk list of a bundle (`ChunkBundleBlockUiComponent`: the mesh packs' meshes in the model editor), not as fields
  get isChunkBundle(): boolean {
    return (this.resourceSchema?.block_class_mro || '').split('__').some((x: string) => x.endsWith('ChunkBundle'));
  }

  // the block, for its export / import and custom actions in the header
  blockResource: Resource | null = null;
  // The loaded texture archive (the adapter's `textureArchive` linked file), null when the terrain uses placeholder
  // textures
  textureArchivePath$: BehaviorSubject<string | null> = new BehaviorSubject<string | null>(null);
  private terrainChunksObjLocation: string | undefined;
  // Files written by the track serializer for the chunked preview
  private serializedFiles: string[] = [];

  // the camera, where it looks (a unit vector), for the minimap
  pointer$: BehaviorSubject<Point3 | null> = new BehaviorSubject<Point3 | null>(null);
  cameraDirection$: BehaviorSubject<Point3 | null> = new BehaviorSubject<Point3 | null>(null);
  // Terrain level of detail shown (0 = highest) and the levels the track has (found in the loaded chunks)
  lod$: BehaviorSubject<number> = new BehaviorSubject<number>(0);
  lodLevels$: BehaviorSubject<number[]> = new BehaviorSubject<number[]>([]);
  // The objects drawn in races of one direction only ("race_objects.json" of the track serializer) and the direction
  // shown
  raceObjects: TrackRaceObjects[] = [];
  // the drawing choices of the track's entity (a Black Box world's sky time), shown in "Scene"; the values picked, given
  // again to the entity made after a reload
  sceneOptions: TrackSceneOption[] = [];
  private readonly sceneOptionValues = new Map<string, string>();
  // every chunk drawn wherever the camera is (the adapter's `allChunksSwitch`)
  allChunks = false;
  // the race time of the track's animations (`TrackController.raceTime`, shown in tenths of a second), whether they run;
  // a track loaded again (a new chunk graph) goes on at the time the last one was at
  readonly raceTime$ = new BehaviorSubject<number>(0);
  animationsPaused = false;
  // the text of the "race_objects.json" loaded, and the times the race objects were loaded again
  private raceObjectsJson: string | null = null;
  private raceObjectsVersion = 0;
  raceDirection$: BehaviorSubject<string> = new BehaviorSubject<string>('forward');

  // The area: the selected road point (an index of `splinePoints`), the inputs of the sections of its data (the
  // adapter's `areaComponent`), the handles in it
  area$: BehaviorSubject<number> = new BehaviorSubject<number>(0);
  areaInputs: TrackAreaProperties & Record<string, unknown> = { splineIndex: 0 };
  // the track's linked files as picked (the area's sections read some of them)
  private linkedFiles: LinkedFile[] = [];
  areaHandleList: { title: string; items: { id: string; label: string }[] } | null = null;
  minimapHighlight: Point3[] = [];
  minimapMarker: Point3 | null = null;
  private areaPanelsTimer: any = null;
  private readonly areaOverlay = new Group();

  // The adapter's overlays (AI paths...): their lines, shown unless switched off in "Scene" (kept by key)
  overlays: { key: string; title: string; description: string; color: number; visible: boolean }[] = [];
  private readonly overlayGroup = new Group();
  // the canvas size (px) the area lines and the overlays are drawn for (`trackLineSegments`)
  private readonly lineResolution = new Vector2(1, 1);
  private readonly hiddenOverlays = new Set<string>();
  // the overlays shown once (an overlay `hidden` at first is switched off the first time only)
  private readonly knownOverlays = new Set<string>();
  private overlayToken = 0;

  // The handles of the kinds with an icon (lights, sound sources) shown in every mode as their icons, by kind and
  // chunk (the active kind's are the edit controller's); switched off in "Scene" by kind
  iconKinds: SpatialEditKind[] = [];
  readonly hiddenIconKinds = new Set<string>();
  private readonly iconHandles = new Map<string, Map<number, SpatialHandle[]>>();
  private readonly iconLayers = new Map<string, Points>();

  world!: ThreeGgWorld;
  // resolves once the world is set up: destroyed before that, the viewer disposes it then
  private worldReady: Promise<void> | null = null;
  private destroyed = false;
  private resizeObserver: ResizeObserver | null = null;
  renderer: Renderer3dEntity<ThreeVisualTypeDocRepo> | null = null;
  map: TrackMapEntity | null = null;
  // the subscriptions to the map shown, ended when it is unloaded: a map let go of is freed with its textures
  private mapSubscriptions = new Subscription();
  adapter: TrackMapAdapter | null = null;
  controller!: FreeCameraController;
  // the camera while spatial edit handles are selected: it turns around them
  selectionOrbit: SelectionOrbit | null = null;
  // the free camera (the view mode's) or the orbit camera (every edit mode's)
  readonly cameraModes = new TrackCameraModes();
  chunkPositions: Point3[] | null = null;
  splinePoints: TrackSplinePoint[] = [];
  // the layout applied last (the adapter's area functions get it)
  private layout: TrackLayout | null = null;
  minimapSpline: Point3[] = [];
  minimapRoads: MinimapRoad[] = [];
  // the minimap shows the spline points as dots: they are not a road
  minimapPointsOnly: boolean = false;
  isClosed: boolean = true;
  trackLength = 0;
  ambientLight: AmbientLight = new AmbientLight(0xffffff, 2);
  // the time of day of the sky and the lighting (the toolbar's toggle; the adapter's `defaultSky` for each track)
  skyTime: ViewerSkyTime = 'day';
  viewModeController?: ViewModeController;
  skySphere!: TrackEntity;
  // the road point of the area
  selectionSphere!: TrackEntity;

  // The race route of an edit kind with `route` (the adapter's `route`), whether a point added by a double-click is
  // snapped to the roads, the selection before the last change (a double-click's first click clears it) and the route
  // points to select once their handles are loaded again
  routeInfo: TrackRouteInfo | null = null;
  snapToRoads = true;
  private previousSelection: { ids: string[]; at: number } = { ids: [], at: 0 };
  private pendingRouteSelection: string[] | null = null;

  // Spatial edits (library/spatial_edit.py): the kinds the block declares, the active one (null = view only)
  spatialKinds: SpatialEditKind[] = [];
  editKind$: BehaviorSubject<SpatialEditKind | null> = new BehaviorSubject<SpatialEditKind | null>(null);
  spatialEdit: SpatialEditController | null = null;
  selection: SpatialHandle[] = [];
  // the selected polygons of a kind of polygons (`selection`: their vertices)
  polygonSelection: SpatialHandle[] = [];
  // the data of the selected handle
  selectionPanels: DataPanel[] = [];
  private selectionPanelsToken = 0;
  // the adapter's section of the selected handle (`handleComponent`)
  handleSection: { component: Type<TrackHandleProperties>; inputs: Record<string, unknown> } | null = null;
  // the adapter's properties of the selected polygons (`polygonComponent`)
  polygonSection: { component: Type<TrackPolygonProperties>; inputs: Record<string, unknown> } | null = null;
  readonly modeKeys = ['Tab', ...MODE_KEYS];
  // chunks being written again / reloaded after a change
  rebuilding$: BehaviorSubject<number> = new BehaviorSubject<number>(0);
  // the last edit mode, for Tab
  private lastEditKind: SpatialEditKind | null = null;
  // a handle to select once the handles of its kind are loaded (picked in the area's list)
  private pendingSelection: { kind: string; id: string } | null = null;
  // Terrain chunk nodes of the map graph, by chunk index
  private chunkNodes: MapGraphNodeType[] = [];
  private readonly chunkIndices = new Map<MapGraphNodeType, number>();
  // Chunk files asked for by the map, written in one call
  private readonly chunkRequests = new Map<
    number,
    { resolve: (f: TrackChunkFiles) => void; reject: (e: any) => void }[]
  >();
  private chunkRequestTimer: any = null;
  // Handles of the active edit kind in the loaded chunks (the vertices of a kind of polygons), by chunk, and the
  // polygons of the active kind of polygons; chunks whose handles must be asked for again
  private readonly handlesByChunk = new Map<number, SpatialHandle[]>();
  private readonly polygonsByChunk = new Map<number, SpatialHandle[]>();
  private readonly staleHandleChunks = new Set<number>();
  private handleSyncTimer: any = null;
  private handleSync: Promise<void> = Promise.resolve();
  private chunkRefresh: Promise<void> = Promise.resolve();
  // the resources of the textures and models shown for editing from the selection ("Edit texture" / "Edit model",
  // `AssetRef.watch_id`): a change of one of them (in its file's tab) draws the track's textures and models again
  private readonly watchedTextures = new Set<string>();
  private readonly watchedModels = new Set<string>();
  // the resources holding the textures and models the track's export draws (`asset_sources`: a Black Box world's
  // texture and geometry packs, a PlayStation TNFS track's files): a change of one of them, in any tab, draws them
  // again too
  private assetSources: string[] = [];
  // the resources changed since the assets were drawn again
  private readonly changedAssets = new Set<string>();
  private assetsRefresh: Promise<void> = Promise.resolve();
  // textures and models written again since the track was opened: their URLs get a query, the browser keeps what it
  // loaded by URL
  private assetsVersion = 0;
  // the loads of the track's export, textures and map (a track opened, a linked file picked, its assets changed): one
  // started after another makes that one stale, which stops at its next step, dropping what it read
  private loadToken = 0;
  // the texture archive of the track opened not loaded yet: a load overtaken before it did leaves it to the next one
  private textureArchivePending = false;
  // the prefix of this viewer's radio group names
  readonly radioGroup = uniqueId('track_viewer');
  // by handle id
  private readonly spatialPreview = new Map<string, SpatialPreview>();
  private pointerOver = false;

  private readonly destroyed$: Subject<void> = new Subject<void>();
  // of the tab the editor is in: hidden while another tab shows
  private readonly tabContext = inject(FileTabContext, { optional: true });
  // Resolves once the 3D world is set up; inputs can arrive before that
  private markViewReady!: () => void;
  private readonly viewReady: Promise<void> = new Promise(resolve => (this.markViewReady = resolve));

  get viewMode(): ViewMode {
    return this.viewModeController?.viewMode || 'material';
  }

  readonly cdr = inject(ChangeDetectorRef);
  private readonly ngZone = inject(NgZone);
  private readonly elementRef = inject(ElementRef<HTMLElement>);

  setSkyTime(time: ViewerSkyTime) {
    this.skyTime = time;
    if (this.world) {
      setViewerSky(this.world, time);
    }
    if (this.viewModeController) {
      this.viewModeController.ambientShare = VIEWER_AMBIENT_SHARE[time];
    }
    this.cdr.markForCheck();
  }

  setView(view: Editor3dView) {
    this.view = view;
    this.cdr.markForCheck();
  }

  async ngAfterViewInit() {
    this.world = new Gg3dWorld({ visualScene: new ThreeSceneComponent() });
    this.worldReady = this.world.init();
    await this.worldReady;
    if (this.destroyed) {
      return;
    }
    setViewerSky(this.world, this.skyTime);
    this.viewModeController = new ViewModeController(this.world.visualScene.nativeScene!, this.ambientLight);
    this.viewModeController.ambientShare = VIEWER_AMBIENT_SHARE[this.skyTime];
    this.viewModeController.onFrameAll = () => this.placeRendererAtHome();
    this.world.visualScene.nativeScene!.add(this.ambientLight);
    this.skySphere = new Entity3d({
      object3D: this.world.visualScene.factory.createPrimitive(
        {
          shape: 'SPHERE',
          radius: 1000,
        },
        { color: 0xffffff },
      ),
    });
    ((this.skySphere.object3D!.nativeMesh as Mesh).material as Material).side = DoubleSide;
    // overlays: the shading view modes leave them as they are
    this.skySphere.object3D!.nativeMesh.userData[VIEW_MODE_IGNORE] = true;
    this.world.addEntity(this.skySphere);
    this.setSkyTexture(null);
    this.selectionSphere = new Entity3d({
      object3D: this.world.visualScene.factory.createPrimitive(
        { shape: 'SPHERE', radius: 0.5 },
        {
          color: AREA_SLICE_COLOR,
          shading: 'unlit',
        },
      ),
    });
    ((this.selectionSphere.object3D!.nativeMesh as Mesh).material as Material).opacity = 0.6;
    ((this.selectionSphere.object3D!.nativeMesh as Mesh).material as Material).transparent = true;
    this.selectionSphere.object3D!.nativeMesh.userData[VIEW_MODE_IGNORE] = true;
    this.world.addEntity(this.selectionSphere);
    this.areaOverlay.userData[VIEW_MODE_IGNORE] = true;
    this.world.visualScene.nativeScene!.add(this.areaOverlay);
    this.overlayGroup.userData[VIEW_MODE_IGNORE] = true;
    this.world.visualScene.nativeScene!.add(this.overlayGroup);

    let rendererSize$: BehaviorSubject<Point2> = new BehaviorSubject<Point2>({ x: 1, y: 1 });
    this.renderer = this.world.addRenderer(
      this.world.visualScene.factory.createPerspectiveCamera(),
      this.previewCanvas.nativeElement,
      {
        size: rendererSize$.asObservable(),
        background: 0xaaaaaa,
      },
    );
    this.placeRendererAtHome();
    this.applyCameraFar();
    const look = new Vector3();
    createInlineTickController(this.world)
      .pipe(takeUntil(this.destroyed$))
      .subscribe(() => {
        if (this.renderer) {
          this.skySphere.position = this.renderer.camera.position;
          this.pointer$.next(this.renderer.camera.position);
          const r = this.renderer.rotation;
          look.set(0, 0, -1).applyQuaternion(new Quaternion(r.x, r.y, r.z, r.w));
          const last = this.cameraDirection$.value;
          if (!last || Math.abs(last.x - look.x) + Math.abs(last.y - look.y) + Math.abs(last.z - look.z) > 1e-3) {
            this.cameraDirection$.next({ x: look.x, y: look.y, z: look.z });
          }
          if (this.map) {
            const raceTime = Math.floor(this.map.raceTime * 10) / 10;
            if (raceTime !== this.raceTime$.value) {
              this.raceTime$.next(raceTime);
            }
            this.map.loaderCursor$.next(this.renderer.position);
            this.map.updateView(
              (this.renderer.camera as any).nativeCamera as Camera,
              this.previewCanvasContainer.nativeElement.clientHeight || 1,
            );
          }
        }
      });

    this.controller = new FreeCameraController(this.world.keyboardInput, this.renderer, {
      mouseOptions: {
        canvas: this.previewCanvas.nativeElement,
        pointerLock: true,
      },
      keymap: 'wasd+arrows',
      cameraLinearSpeed: 40,
      cameraBoostMultiplier: 4,
      cameraMovementElasticity: 100,
      cameraRotationElasticity: 30,
      ignoreMouseUnlessPointerLocked: true,
      ignoreKeyboardUnlessPointerLocked: true,
      // the field of view stays as it is
      zoomOutInKeys: ['', ''],
    });
    this.world.addEntity(this.controller);
    this.setupSpatialEdit();
    this.setupInput();
    this.applyCameraMode();
    const updateSize = () => {
      const width = this.previewCanvasContainer.nativeElement.clientWidth;
      const height = this.previewCanvasContainer.nativeElement.clientHeight;
      rendererSize$.next({ x: width, y: height });
      this.lineResolution.set(Math.max(width, 1), Math.max(height, 1));
      setTrackLineResolution(this.areaOverlay, this.lineResolution);
      setTrackLineResolution(this.overlayGroup, this.lineResolution);
    };
    this.resizeObserver = new ResizeObserver(updateSize);
    this.resizeObserver.observe(this.previewCanvasContainer.nativeElement);
    updateSize();
    this.world.start();
    // the world stands still while another tab shows: this editor stays, hidden, for the user's return
    this.tabContext?.active$.pipe(takeUntil(this.destroyed$)).subscribe(active => {
      if (!active) {
        this.world.pauseWorld();
      } else if (this.world.isPaused) {
        this.world.resumeWorld();
      }
    });
    // a change of the track or of a linked file reloads the chunks it made outdated (both are in their fingerprints)
    this.changes.change$
      .pipe(
        filter(id => !!this.adapter && this.changesTrack(id)),
        debounceTime(100),
        takeUntil(this.destroyed$),
      )
      .subscribe(() => {
        this.chunkRefresh = this.chunkRefresh.then(() => this.refreshChangedChunks()).catch(err => console.error(err));
      });
    // a texture or model changed in another file's tab: the texture archive's, one of the export's sources, or one
    // shown for editing from the selection
    this.changes.change$
      .pipe(
        filter(id => this.changesAssets(id)),
        tap(id => this.changedAssets.add(id)),
        debounceTime(300),
        takeUntil(this.destroyed$),
      )
      .subscribe(() => {
        this.assetsRefresh = this.assetsRefresh.then(() => this.refreshAssets()).catch(err => console.error(err));
      });
    this.markViewReady();
    this.selectArea(this.area$.value, true);
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (['resourceId', 'resourceName', 'resourceSchema', 'resourceData'].some(x => changes.hasOwnProperty(x))) {
      this.blockResource =
        this.resourceId && this.resourceSchema
          ? { id: this.resourceId, name: this.resourceName || '', schema: this.resourceSchema, data: this.resourceData }
          : null;
    }
    if (changes.hasOwnProperty('resourceSchema')) {
      this.adapter = findTrackMapAdapter(this.resourceSchema?.block_class_mro);
      this.spatialKinds = spatialEditKinds(this.resourceSchema);
      this.iconKinds = this.spatialKinds.filter(k => !!k.icon);
      this.applyCameraFar();
    }
    if (changes.hasOwnProperty('resourceId')) {
      this.setSkyTime(this.adapter?.defaultSky?.(this.resourceData) ?? 'day');
      this.lastEditKind = null;
      this.setEditKind(null);
      this.linkedFiles = [];
    }
    const sameTrack = !['resourceId', 'resourceSchema'].some(x => changes.hasOwnProperty(x));
    if (sameTrack && changes.hasOwnProperty('resourceData') && this.map && this.adapter) {
      // the same track's data again (a save gives the tab the data read back): the map kept, the chunks it changed
      // reloaded
      this.chunkRefresh = this.chunkRefresh.then(() => this.refreshChangedChunks()).catch(err => console.error(err));
    } else if (changes.hasOwnProperty('resourceId') || changes.hasOwnProperty('resourceData')) {
      const data = this.resourceData;
      const adapter = this.adapter;
      if (!adapter?.loadLayout) {
        this.applyLayout(
          data && adapter
            ? {
                chunkPositions: adapter.chunkPositions ? adapter.chunkPositions(data) : null,
                splinePoints: adapter.splinePoints
                  ? adapter.splinePoints(data)
                  : (adapter.chunkPositions ? adapter.chunkPositions(data) : []).map(position => ({
                      position,
                      orientation: 0,
                    })),
                isClosed: !adapter.isClosed || adapter.isClosed(data),
                roads: adapter.roads ? adapter.roads(data) : [],
              }
            : null,
        );
      }
      const resourceIdChanged = changes.hasOwnProperty('resourceId');
      if (resourceIdChanged) {
        this.area$.next(0);
      }
      this.updateArea(resourceIdChanged);
      if (resourceIdChanged) {
        this.flyToArea();
      }
      this.updateSelectionPanels();
      this.previewLoading$.next(true);
      if (resourceIdChanged) {
        this.lodLevels$.next([]);
        this.lod$.next(adapter?.defaultLod ?? 0);
      }
      const load = ++this.loadToken;
      if (resourceIdChanged) {
        this.textureArchivePending = !!adapter?.textureArchive;
      }
      this.loadTerrainChunks(adapter ? this.resourceId : undefined, load).then(async () => {
        await this.viewReady;
        if (this.isStaleLoad(load)) {
          return;
        }
        if (this.textureArchivePending && this.resourceId && adapter?.textureArchive) {
          const archive = await this.linkedTextureArchive();
          if (this.isStaleLoad(load)) {
            return;
          }
          await this.loadTextureArchive(archive, load);
        } else {
          if (adapter?.bundledTextures && adapter.hasSkybox) {
            await this.loadBundledSky(load);
          }
          if (this.isStaleLoad(load)) {
            return;
          }
          await this.loadPreview();
        }
        if (this.isStaleLoad(load)) {
          return;
        }
        this.refreshOverlays();
        this.previewLoading$.next(false);
      });
    }
  }

  private applyLayout(layout: TrackLayout | null) {
    this.layout = layout;
    this.chunkPositions = layout?.chunkPositions ? layout.chunkPositions.map(toViewer) : null;
    this.splinePoints = layout ? layout.splinePoints : [];
    this.minimapSpline = this.splinePoints.map(p => toViewer(p.position));
    this.minimapRoads = (layout?.roads || []).map(road => ({ points: road.points.map(toViewer), closed: road.closed }));
    this.isClosed = !layout || layout.isClosed;
    this.minimapPointsOnly = !!this.adapter?.minimapPointsOnly || !!layout?.pointsOnly;
    const points = this.isClosed && this.minimapSpline.length ? [...this.minimapSpline, this.minimapSpline[0]] : [];
    this.trackLength = (points.length ? points : this.minimapSpline).reduce(
      (length, p, i, all) => (i ? length + Pnt3.dist(p, all[i - 1]) : 0),
      0,
    );
    this.routeInfo = this.adapter?.route ? this.adapter.route(layout) : null;
    this.cdr.markForCheck();
  }

  // The adapter's texture archive as the backend reads it (library/linked_files.py), null for none
  private async linkedTextureArchive(): Promise<string | null> {
    if (!this.resourceId || !this.adapter?.textureArchive) {
      return null;
    }
    try {
      const files = await this.mainService.api.linkedFiles(this.resourceId);
      return files.find(x => x.key === this.adapter!.textureArchive)?.path || null;
    } catch (err) {
      console.warn('Could not get the linked files', err);
      return null;
    }
  }

  // Another linked file was picked in the panel: the track is exported again with the files it reads now, its textures
  // loaded from its texture archive
  async onLinkedFilesChanged(files: LinkedFile[]) {
    const adapter = this.adapter;
    const load = ++this.loadToken;
    this.previewLoading$.next(true);
    // the area's sections read the files picked
    this.linkedFiles = files;
    this.updateAreaPanels();
    try {
      await this.loadTerrainChunks(adapter ? this.resourceId : undefined, load);
      await this.viewReady;
      if (this.isStaleLoad(load)) {
        return;
      }
      if (adapter?.textureArchive) {
        await this.loadTextureArchive(files.find(x => x.key === adapter.textureArchive)?.path || null, load);
      } else {
        if (adapter?.bundledTextures && adapter.hasSkybox) {
          await this.loadBundledSky(load);
        }
        if (this.isStaleLoad(load)) {
          return;
        }
        await this.loadPreview();
      }
      if (this.isStaleLoad(load)) {
        return;
      }
      // the overlays drawn from the files picked (an AI file)
      this.refreshOverlays();
    } finally {
      // a later load shows its own progress
      if (!this.isStaleLoad(load)) {
        this.previewLoading$.next(false);
      }
    }
  }

  // whether a load (`loadToken`) was overtaken by a later one
  private isStaleLoad(load: number): boolean {
    return load !== this.loadToken;
  }

  // The track's linked files as the panel loaded them, for the area's sections
  onLinkedFilesLoaded(files: LinkedFile[]) {
    this.linkedFiles = files;
    this.updateAreaPanels();
    this.updateSelectionPanels();
  }

  private setSkyTexture(texture: Texture | null) {
    if (this.destroyed) {
      // loaded after the viewer was closed
      texture?.dispose();
      texture = null;
    }
    const mesh = this.skySphere.object3D!.nativeMesh as Mesh;
    const material = mesh.material as MeshBasicMaterial;
    if (material.map !== texture) {
      material.map?.dispose();
    }
    material.map = texture;
    material.needsUpdate = true;
    // without the track's sky the viewer's background sky shows
    mesh.visible = !!texture;
  }

  // The sky of a track whose serializer writes `spherical.png` next to the chunks
  private areaTextureUrlOf: { key: string; url: (path: string) => string } | null = null;

  private get assetQuery(): string {
    return this.assetsVersion ? `?t=${this.assetsVersion}` : '';
  }

  // a texture or model of the selection shown for editing in its file's tab
  onAssetRevealed(asset: AssetRef, kind: 'texture' | 'model') {
    if (asset.watch_id) {
      (kind === 'model' ? this.watchedModels : this.watchedTextures).add(asset.watch_id);
    }
  }

  // the resource of `watched` whose change the change of the resource `id` is, null for none
  private static watchOf(id: string, watched: Iterable<string>): string | null {
    for (const w of watched) {
      if (
        id === w ||
        id.startsWith(w + '/') ||
        w.startsWith(id + '/') ||
        // a whole file (the PSH of a PlayStation TNFS track)
        (isFileId(w) && isSameFile(id, w))
      ) {
        return w;
      }
    }
    return null;
  }

  // whether the change of the resource `id` changes textures or models the track draws
  // whether a change of the resource `id` may change the track's chunks: one of the track's file or of a file it links
  // (a file in a folder it links too: a level's compartments)
  private changesTrack(id: string): boolean {
    if (!this.resourceId) {
      return false;
    }
    if (isSameFile(id, this.resourceId)) {
      return true;
    }
    const [fileId] = splitId(id);
    return this.linkedFiles.some(file => {
      const linked = file.path ? pathToId(file.path) : null;
      return !!linked && (file.folder ? fileId.startsWith(linked.replace(/\/$/, '') + '/') : fileId === linked);
    });
  }

  private changesAssets(id: string): boolean {
    if (!this.resourceId || !this.adapter) {
      return false;
    }
    const archive = this.adapter.textureArchive ? this.textureArchivePath$.value : null;
    if (archive && isSameFile(id, pathToId(archive))) {
      return true;
    }
    const watch = TrackMapBlockUiComponent.watchOf;
    return !!(watch(id, this.watchedTextures) || watch(id, this.watchedModels) || watch(id, this.assetSources));
  }

  // the textures and models written again from the data in memory (their files' tabs) and the track drawn again with
  // them: models of the selection the map draws again itself (`TrackMapAdapter.reloadModels`), else the texture
  // archive exported again, or the chunk export written again (its textures and models are written once per export)
  private async refreshAssets() {
    const adapter = this.adapter;
    const changed = [...this.changedAssets];
    this.changedAssets.clear();
    if (!adapter || !this.resourceId) {
      return;
    }
    const models = changed.map(id => TrackMapBlockUiComponent.watchOf(id, this.watchedModels));
    if (
      adapter.reloadModels &&
      this.map &&
      models.every(x => x !== null) &&
      adapter.reloadModels(this.map, [...new Set(models as string[])])
    ) {
      return;
    }
    const load = ++this.loadToken;
    this.previewLoading$.next(true);
    this.assetsVersion++;
    try {
      if (adapter.textureArchive) {
        await this.loadTextureArchive(this.textureArchivePath$.value, load);
      } else if (adapter.bundledTextures) {
        await this.mainService.api.serializeChunks(this.resourceId, [], true);
        await this.loadTerrainChunks(this.resourceId, load);
        if (adapter.hasSkybox) {
          await this.loadBundledSky(load);
        }
        if (this.isStaleLoad(load)) {
          return;
        }
        await this.loadPreview();
      }
      if (this.isStaleLoad(load)) {
        return;
      }
      this.refreshOverlays();
    } finally {
      if (!this.isStaleLoad(load)) {
        this.previewLoading$.next(false);
      }
    }
  }

  private async loadBundledSky(load: number) {
    const skyPath = this.serializedFiles.find(x => x.endsWith('spherical.png'));
    if (!skyPath) {
      this.setSkyTexture(null);
      return;
    }
    try {
      // drawn again after its texture changed in another tab (`assetQuery`)
      const tex = await new TextureLoader().loadAsync(skyPath + this.assetQuery);
      if (this.isStaleLoad(load)) {
        tex.dispose();
        return;
      }
      tex.colorSpace = 'srgb';
      tex.mapping = CubeReflectionMapping;
      this.setSkyTexture(tex);
    } catch (err) {
      console.warn('Could not load the sky texture', err);
      if (!this.isStaleLoad(load)) {
        this.setSkyTexture(null);
      }
    }
  }

  // Exports the texture archive `path` for the terrain's textures (and the TNFS FAM's props, the sky), then the map;
  // nothing of it shown once the load is stale
  private async loadTextureArchive(path: string | null, load: number) {
    try {
      if (!path) {
        this.setSkyTexture(null);
        this.textureArchivePath$.next(null);
        return;
      }
      // Serializes the archive's textures (and, for FAM, props) to disk under `resources/<path>`,
      // where `TrackMapEntity` loads them from
      const files = await this.mainService.api.serializeResource(
        path,
        null,
        this.adapter?.textureArchiveSettings || {},
      );
      if (this.isStaleLoad(load)) {
        return;
      }
      if (this.adapter?.hasSkybox) {
        const skyPath = files.find(x => x.endsWith('spherical.png'));
        if (skyPath) {
          // drawn again after the archive's images changed in its tab (`assetQuery`)
          const tex = await new TextureLoader().loadAsync(skyPath + this.assetQuery);
          if (this.isStaleLoad(load)) {
            tex.dispose();
            return;
          }
          tex.colorSpace = 'srgb';
          tex.mapping = CubeReflectionMapping;
          this.setSkyTexture(tex);
        } else {
          this.setSkyTexture(null);
        }
      }
      this.textureArchivePath$.next(path);
    } catch (err) {
      if (this.isStaleLoad(load)) {
        return;
      }
      if (this.adapter?.hasSkybox) {
        this.setSkyTexture(null);
      }
      this.textureArchivePath$.next(null);
    } finally {
      if (!this.isStaleLoad(load)) {
        this.textureArchivePending = false;
        await this.loadPreview();
      }
    }
  }

  // The track's export (`load`: the load it is part of, nothing of it kept once stale)
  private async loadTerrainChunks(blockId: string | undefined, load: number) {
    const assetSources = blockId && this.adapter?.bundledTextures ? await this.loadAssetSources(blockId) : [];
    if (this.isStaleLoad(load)) {
      return;
    }
    this.assetSources = assetSources;
    if (blockId && this.adapter) {
      // the track serializer writes the files of single chunks when the map loads them, and again only when their data
      // changed (`serialize_chunks`, serializers/common/chunk_export.py): the whole track's files (a layout) now, written
      // again after every change (a road kept in a linked file)
      const result = await this.mainService.api.serializeChunks(blockId, []);
      if (this.isStaleLoad(load)) {
        return;
      }
      this.serializedFiles = result.files || [];
      this.terrainChunksObjLocation = result.path;
      const raceObjects = await this.loadRaceObjects(this.serializedFiles.find(x => x.endsWith('race_objects.json')));
      if (this.isStaleLoad(load)) {
        return;
      }
      this.raceObjects = raceObjects;
      if (this.adapter.loadLayout) {
        const hadSpline = this.splinePoints.length > 0;
        const layout = await this.adapter.loadLayout(this.serializedFiles);
        if (this.isStaleLoad(load)) {
          return;
        }
        this.applyLayout(layout);
        this.updateArea(true);
        if (!hadSpline) {
          this.goHomeOrToArea();
        }
      }
    } else {
      this.terrainChunksObjLocation = undefined;
      this.serializedFiles = [];
      this.raceObjects = [];
      if (this.adapter?.loadLayout) {
        this.applyLayout(null);
      }
    }
  }

  private async loadAssetSources(blockId: string): Promise<string[]> {
    try {
      return await this.mainService.api.assetSources(blockId);
    } catch (err) {
      console.warn('Could not get the asset sources', err);
      return [];
    }
  }

  private async loadRaceObjects(path: string | undefined): Promise<TrackRaceObjects[]> {
    this.raceObjectsJson = null;
    if (!path || !this.terrainChunksObjLocation) {
      return [];
    }
    try {
      const json = await (await fetch(path, { cache: 'no-store' })).text();
      this.raceObjectsJson = json;
      const scenes = raceObjectScenes(JSON.parse(json), this.terrainChunksObjLocation);
      if (scenes.length && !scenes.some(x => x.direction === this.raceDirection$.value)) {
        this.raceDirection$.next(scenes[0].direction);
      }
      return scenes;
    } catch (err) {
      console.warn('Could not load the race objects', err);
      return [];
    }
  }

  // The race objects loaded again when the export wrote them again (a reversed race: its barriers and start lines drawn
  // in the other direction), with a new version in their URLs
  private async refreshRaceObjects(map: TrackMapEntity) {
    const path = this.serializedFiles.find(x => x.endsWith('race_objects.json'));
    const before = this.raceObjectsJson;
    let json: string | null = null;
    try {
      json = path ? await (await fetch(path, { cache: 'no-store' })).text() : null;
    } catch (err) {
      console.warn('Could not load the race objects', err);
      return;
    }
    if (json === before || map !== this.map) {
      return;
    }
    const version = `${++this.raceObjectsVersion}`;
    this.raceObjects = (await this.loadRaceObjects(path)).map(scene => ({ ...scene, version }));
    map.reloadRaceObjects(this.raceObjects);
  }

  // the adapter's `allChunksSwitch`: the chunks loaded by another graph
  async toggleAllChunks() {
    this.allChunks = !this.allChunks;
    await this.loadPreview();
  }

  // Stops or runs the track's animations (`TrackController.timeScale`)
  toggleAnimations() {
    this.animationsPaused = !this.animationsPaused;
    if (this.map) {
      this.map.timeScale = this.animationsPaused ? 0 : 1;
    }
  }

  // The animations as at the race start: the props at their first keyframe, a moving ship or plane where it starts
  restartAnimations() {
    if (this.map) {
      this.map.raceTime = 0;
    }
  }

  setSceneOption(key: string, value: string) {
    this.sceneOptionValues.set(key, value);
    this.map?.setSceneOption(key, value);
    this.sceneOptions = this.map?.sceneOptions() || [];
  }

  raceDirectionLabel(direction: string): string {
    return direction.charAt(0).toUpperCase() + direction.slice(1);
  }

  // Folder with terrain textures (`<name>.png`), null for placeholder textures
  private get terrainTexturesPath(): string | null {
    if (this.adapter?.bundledTextures) {
      return this.terrainChunksObjLocation ? `${this.terrainChunksObjLocation}textures` : null;
    }
    const textureArchivePath = this.textureArchivePath$.value;
    return (
      textureArchivePath &&
      'resources/' +
        textureArchivePath
          .split('/')
          .filter(x => !!x)
          .join('/')
    );
  }

  lodLabel(lod: number): string {
    if (this.adapter?.lodLabel) {
      return this.adapter.lodLabel(lod);
    }
    return lod === 0 ? 'LOD 0 (highest)' : `LOD ${lod}`;
  }

  // what a road point of the area is called (an NFSMW world's points are its sections)
  get areaNoun(): string {
    return this.adapter?.areaNoun || 'Road point';
  }

  // The minimap's camera dragged
  onPointerChange(pos: Point3) {
    if (!this.renderer) {
      return;
    }
    this.spatialEdit?.select([]);
    this.renderer.position = pos;
  }

  // the area

  // the road points belong to chunks: the adapter's `pointsPerChunk`, or the `chunk` of each point (NFS5)
  get hasChunks(): boolean {
    return !!this.adapter?.pointsPerChunk || this.splinePoints[0]?.chunk !== undefined;
  }

  // the chunk of road point `n`
  private pointChunk(n: number): number {
    return this.splinePoints[n]?.chunk ?? Math.floor(n / (this.adapter?.pointsPerChunk || 1));
  }

  // the chunk of the area and how many the track has
  get areaChunk(): number {
    return this.pointChunk(this.area$.value);
  }

  get chunkCount(): number {
    return this.splinePoints[0]?.chunk !== undefined
      ? this.chunkPositions?.length || 0
      : Math.ceil(this.splinePoints.length / (this.adapter?.pointsPerChunk || 1));
  }

  get areaSummary(): string {
    if (!this.splinePoints.length) {
      return '';
    }
    const point = `${this.areaNoun} ${this.area$.value}`;
    return this.hasChunks && !this.adapter?.areaNoun ? `${point}, chunk ${this.areaChunk}` : point;
  }

  // The first road point of the previous / next chunk (`delta` < 0 / > 0) along the road, around the end of a circuit
  stepChunk(delta: number) {
    const perChunk = this.adapter?.pointsPerChunk;
    const count = this.splinePoints.length;
    if (perChunk) {
      // from the first point of the area's chunk
      const area = this.area$.value;
      this.stepArea(Math.floor(area / perChunk) * perChunk + delta * perChunk - area);
      return;
    }
    if (!count) {
      return;
    }
    const step = (i: number, d: number) => (this.isClosed ? (((i + d) % count) + count) % count : i + d);
    const inRange = (i: number) => i >= 0 && i < count;
    // the start of the area's run of its chunk, then the start of the run before or after it
    const startOf = (i: number) => {
      let at = i;
      for (let k = 0; k < count && inRange(step(at, -1)) && this.pointChunk(step(at, -1)) === this.pointChunk(i); k++) {
        at = step(at, -1);
      }
      return at;
    };
    let at = startOf(this.area$.value);
    if (delta > 0) {
      for (let k = 0; k < count && inRange(at) && this.pointChunk(at) === this.areaChunk; k++) {
        at = step(at, 1);
      }
    } else {
      at = step(at, -1);
      at = inRange(at) ? startOf(at) : at;
    }
    this.selectArea(at, true);
  }

  // Selects road point `index` as the area; `fly`: the camera flies to it (picked on the map or by its number)
  selectArea(index: number, fly: boolean) {
    const count = this.splinePoints.length;
    if (!count || !Number.isFinite(index)) {
      return;
    }
    const i = Math.max(0, Math.min(count - 1, Math.round(index)));
    if (i !== this.area$.value) {
      this.area$.next(i);
      this.updateArea(false);
    }
    if (fly) {
      this.flyToArea();
    }
    this.cdr.markForCheck();
  }

  // The previous / next road point (`delta` < 0 / > 0), around the end of a circuit
  stepArea(delta: number) {
    const count = this.splinePoints.length;
    if (!count) {
      return;
    }
    const i = this.area$.value + delta;
    this.selectArea(this.isClosed ? ((i % count) + count) % count : i, true);
  }

  // The camera behind the area's road point, looking along the road
  flyToArea() {
    const splinePoint = this.splinePoints[this.area$.value];
    if (!this.renderer || !splinePoint) {
      return;
    }
    const point = toViewer(splinePoint.position);
    // flying somewhere else: nothing stays selected
    this.spatialEdit?.select([]);
    this.renderer.position = Pnt3.add(
      point,
      Pnt3.rotAround({ x: 10, y: -12, z: 5 }, { x: 0, y: 0, z: 1 }, -splinePoint.orientation),
    );
    this.renderer.rotation = Qtrn.lookAt(this.renderer.position, point, { x: 0, y: 0, z: 1 });
    this.controller.reset();
  }

  // The area's marks (minimap, viewport) at once, the sections of its data after a pause (`now`: at once too)
  private updateArea(now: boolean) {
    const data = this.resourceData;
    const n = Math.min(this.area$.value, Math.max(this.splinePoints.length - 1, 0));
    const splinePoint = this.splinePoints[n];
    const perChunk = this.adapter?.pointsPerChunk || 0;
    const first = perChunk ? Math.floor(n / perChunk) * perChunk : n;
    let highlight = perChunk ? this.splinePoints.slice(first, first + perChunk + 1) : [];
    if (perChunk && first + perChunk >= this.splinePoints.length && this.isClosed && this.splinePoints.length) {
      highlight.push(this.splinePoints[0]);
    }
    if (!perChunk && splinePoint?.chunk !== undefined) {
      // the road points of the area's chunk
      highlight = this.splinePoints.filter(p => p.chunk === splinePoint.chunk);
    }
    const shapes =
      data && splinePoint && this.adapter?.areaShapes
        ? this.adapter.areaShapes(data, n, this.splinePoints, this.layout)
        : null;
    this.minimapHighlight = this.adapter?.minimapAreaOutline
      ? (shapes?.outline || []).map(toViewer)
      : highlight.map(p => toViewer(p.position));
    this.minimapMarker = splinePoint ? toViewer(splinePoint.position) : null;
    if (this.selectionSphere) {
      this.selectionSphere.position = this.minimapMarker || { x: 0, y: 0, z: -10000 };
    }
    this.drawAreaShapes(shapes);
    clearTimeout(this.areaPanelsTimer);
    if (now) {
      this.updateAreaPanels();
    } else {
      this.areaPanelsTimer = setTimeout(() => this.updateAreaPanels(), AREA_PANELS_DELAY);
    }
    this.cdr.markForCheck();
  }

  private updateAreaPanels() {
    const data = this.resourceData;
    const n = this.area$.value;
    const inputs: TrackAreaProperties & Record<string, unknown> = {
      resourceId: this.resourceId,
      resourceSchema: this.resourceSchema,
      data,
      splineIndex: n,
      disabled: this.disabled,
      linkedFiles: this.linkedFiles,
      layout: this.layout,
      textureUrl: this.areaTextureUrl(),
    };
    // the textures exported again: the polygon properties' images too
    if (this.polygonSection && this.polygonSection.inputs['textureUrl'] !== inputs.textureUrl) {
      this.updatePolygonSection();
    }
    // the ones the area component declares (setting another one is an error)
    const component = this.adapter?.areaComponent;
    const declared = component ? reflectComponentType(component)?.inputs.map(x => x.templateName) : undefined;
    this.areaInputs = declared
      ? { ...Object.fromEntries(Object.entries(inputs).filter(([key]) => declared.includes(key))), splineIndex: n }
      : inputs;
    if (!this.resourceId || !data || !this.splinePoints.length) {
      this.areaHandleList = null;
      this.cdr.markForCheck();
      return;
    }
    const handles = this.adapter?.areaHandles;
    this.areaHandleList =
      handles && this.spatialKinds.some(k => k.kind === handles.kind)
        ? { title: handles.title(n, this.layout), items: handles.list(data, n, this.layout) }
        : null;
    this.cdr.markForCheck();
  }

  // Lines of the area in the viewport, drawn over the terrain
  private drawAreaShapes(shapes: TrackAreaShapes | null) {
    clearTrackLines(this.areaOverlay);
    if (!shapes) {
      return;
    }
    const lifted = (points: Point3[]) =>
      polylinePositions(points.map(p => ({ x: p.x, y: p.z, z: p.y + AREA_LINE_LIFT })));
    const posts = shapes.posts.flatMap(({ position: p }) => [p.x, p.z, p.y, p.x, p.z, p.y + AREA_POST_HEIGHT]);
    const postColors = shapes.posts.flatMap(({ kind }) => {
      const c = new Color(AREA_POST_COLORS[kind]);
      return [c.r, c.g, c.b, c.r, c.g, c.b];
    });
    const objects = [
      trackLineSegments(lifted(shapes.outline), { color: AREA_OUTLINE_COLOR }, this.lineResolution),
      trackLineSegments(lifted(shapes.slice), { color: AREA_SLICE_COLOR }, this.lineResolution),
      trackLineSegments(posts, { colors: postColors }, this.lineResolution),
    ].filter((x): x is LineSegments2 => !!x);
    for (const object of objects) {
      object.userData[VIEW_MODE_IGNORE] = true;
      this.areaOverlay.add(object);
    }
  }

  // The area under a click on the terrain: the road point nearest to the point clicked
  private pickArea(clientX: number, clientY: number) {
    const map = this.map;
    const camera = (this.renderer?.camera as any)?.nativeCamera as Camera | undefined;
    if (!map || !camera || !this.splinePoints.length) {
      return;
    }
    const rect = this.previewCanvas.nativeElement.getBoundingClientRect();
    const raycaster = new Raycaster();
    raycaster.setFromCamera(
      new Vector2(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1),
      camera,
    );
    const hit = raycaster.intersectObjects(map.terrainObjects(), true)[0];
    if (!hit) {
      return;
    }
    let nearest = 0;
    let nearestDistance = Infinity;
    this.splinePoints.forEach((p, i) => {
      const v = toViewer(p.position);
      const distance = hit.point.distanceToSquared(new Vector3(v.x, v.y, v.z));
      if (distance < nearestDistance) {
        nearest = i;
        nearestDistance = distance;
      }
    });
    this.ngZone.run(() => this.selectArea(nearest, false));
  }

  // the race route of an edit kind with `route`

  // Adds a route point where the ground is double-clicked (snapped to the nearest road within `ROUTE_SNAP_DISTANCE`
  // while `snapToRoads`): after the selected point (or the one a double-click's first click unselected), else where
  // it lengthens the route least; then selects it
  private async addRoutePoint(clientX: number, clientY: number) {
    const kind = this.editKind$.value;
    const hit = this.terrainHit(clientX, clientY);
    if (!kind?.route || !hit || !this.resourceId || this.disabled) {
      return;
    }
    // viewer coordinates are the world's (export space)
    let position = [hit.x, hit.y, hit.z];
    if (this.snapToRoads) {
      const snapped = nearestRoadPoint(
        this.layout?.snapRoads || this.layout?.roads || [],
        hit.x,
        hit.y,
        ROUTE_SNAP_DISTANCE,
      );
      if (snapped) {
        position = [snapped.x, snapped.z, snapped.y];
      }
    }
    let selected = this.selection.map(h => h.id);
    if (!selected.length && performance.now() - this.previousSelection.at < DOUBLE_CLICK_TIME) {
      selected = this.previousSelection.ids;
    }
    const after = selected.length === 1 ? +selected[0] : routeInsertAfter(this.routeInfo, position[0], position[1]);
    try {
      const result = await this.mainService.api.spatialAction(this.resourceId, kind.kind, 'insert', {
        after,
        position,
      });
      this.selectRoutePoints(result.ids || []);
    } catch (err: any) {
      console.warn('Could not add the route point', err);
    }
  }

  private async deleteRoutePoints(ids: string[]) {
    const kind = this.editKind$.value;
    if (!kind?.route || !ids.length || !this.resourceId || this.disabled) {
      return;
    }
    try {
      await this.mainService.api.spatialAction(this.resourceId, kind.kind, 'delete', { ids });
      this.spatialEdit?.select([]);
    } catch (err: any) {
      console.warn('Could not delete the route points', err);
    }
  }

  // Selects route points once their handles are loaded again (after the change an action made)
  selectRoutePoints(ids: string[]) {
    this.pendingRouteSelection = ids.length ? ids : null;
    this.applyPendingRouteSelection();
  }

  private applyPendingRouteSelection() {
    const ids = this.pendingRouteSelection;
    if (!ids || !this.spatialEdit || !this.editKind$.value?.route) {
      return;
    }
    this.spatialEdit.selectById(...ids);
    if (ids.every(id => this.spatialEdit!.selection$.value.some(h => h.id === id))) {
      this.pendingRouteSelection = null;
    }
  }

  get routeSelectedIds(): string[] {
    return this.editKind$.value?.route ? this.selection.map(h => h.id) : [];
  }

  // The point of the terrain under a point of the canvas (viewer coordinates), null for none
  private terrainHit(clientX: number, clientY: number): Vector3 | null {
    const map = this.map;
    const camera = (this.renderer?.camera as any)?.nativeCamera as Camera | undefined;
    if (!map || !camera) {
      return null;
    }
    const rect = this.previewCanvas.nativeElement.getBoundingClientRect();
    const raycaster = new Raycaster();
    raycaster.setFromCamera(
      new Vector2(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1),
      camera,
    );
    return raycaster.intersectObjects(map.terrainObjects(), true)[0]?.point || null;
  }

  // the area's handles listed in the sidebar (TNFS: the chunk's props)

  isHandleSelected(id: string): boolean {
    return this.editKind$.value?.kind === this.adapter?.areaHandles?.kind && this.selection.some(h => h.id === id);
  }

  // Selects a handle of the list in its edit mode and frames it, once its kind's handles are loaded
  selectAreaHandle(id: string) {
    const kind = this.spatialKinds.find(k => k.kind === this.adapter?.areaHandles?.kind);
    if (!kind) {
      return;
    }
    this.pendingSelection = { kind: kind.kind, id };
    if (kind === this.editKind$.value) {
      this.applyPendingSelection();
    } else {
      this.setEditKind(kind);
    }
  }

  private applyPendingSelection() {
    const pending = this.pendingSelection;
    if (!pending || pending.kind !== this.editKind$.value?.kind || !this.spatialEdit) {
      return;
    }
    this.spatialEdit.selectById(pending.id);
    if (this.spatialEdit.selection$.value.some(h => h.id === pending.id)) {
      this.pendingSelection = null;
      this.focusSelection();
      // its data is at the top of the sidebar
      setTimeout(() =>
        (this.elementRef.nativeElement as HTMLElement)
          .querySelector('.selectionSection')
          ?.scrollIntoView({ block: 'start', behavior: 'smooth' }),
      );
    }
  }

  // The URL of an image of the track's textures for the area panels (`TrackAreaProperties.textureUrl`), the same
  // function while the textures folder and its version stay: a new one makes the panel read the images again
  private areaTextureUrl(): ((path: string) => string) | null {
    const folder = this.terrainTexturesPath;
    if (!folder) {
      return null;
    }
    const key = folder + this.assetQuery;
    if (this.areaTextureUrlOf?.key !== key) {
      const query = this.assetQuery;
      this.areaTextureUrlOf = { key, url: (path: string) => `${folder}/${path}.png${query}` };
    }
    return this.areaTextureUrlOf.url;
  }

  private async loadPreview() {
    // a track exported after the viewer was closed gets no map
    if (this.destroyed) {
      return;
    }
    // the area panels' images follow the textures loaded
    this.updateAreaPanels();
    if (!this.resourceData || !this.adapter) return;
    if (!this.terrainChunksObjLocation || !this.chunkPositions) {
      return;
    }
    const chunkNodes = this.chunkPositions.map((position: Point3, i: number) => ({
      path: `${this.terrainChunksObjLocation}terrain_chunk_${i}`,
      position,
      loadOptions: {},
    }));
    const chunksGraph = this.adapter.chunkGraph
      ? this.adapter.chunkGraph(chunkNodes, this.layout, this.allChunks)
      : MapGraph.fromMapArray(chunkNodes, this.isClosed);
    const raceTime = this.map?.raceTime ?? 0;
    this.unloadPreview();
    this.chunkNodes = chunkNodes;
    chunkNodes.forEach((node, i) => this.chunkIndices.set(node, i));
    const adapter = this.adapter;
    const options: TrackMapEntityOptions = {
      source: new ObjTrackChunkSource(node => this.requestChunkFiles(node), this.serializedFiles, this.assetQuery),
      texturesPath: this.terrainTexturesPath,
      assetQuery: this.assetQuery,
      // textures the track serializer adds to the archive's (the NFS2 road lines' lin<n>) are next to the chunks
      extraTexturesPath: `${this.terrainChunksObjLocation}textures`,
      exportPath: this.terrainChunksObjLocation,
      loadDepth: adapter.loadDepth,
      setupTexture: adapter.setupTerrainTexture,
      lod$: this.lod$,
      lodLevels$: this.lodLevels$,
      raceObjects: this.raceObjects,
      raceDirection$: this.raceDirection$,
      hideUnknown$: this.mainService.hideHiddenFields$,
      chunkFiles: node => this.requestChunkFiles(node),
      exportAssets: (asset, assetOptions) =>
        this.mainService.api.serializePreviewAsset(this.resourceId!, asset, assetOptions),
    };
    const map = adapter.mapEntity ? adapter.mapEntity(chunksGraph, options) : new TrackMapEntity(chunksGraph, options);
    map.raceTime = raceTime;
    map.timeScale = this.animationsPaused ? 0 : 1;
    this.map = map;
    this.sceneOptions = [];
    this.mapSubscriptions = new Subscription();
    this.mapSubscriptions.add(
      map.sceneOptionsChanged$.subscribe(() => {
        if (this.map !== map) {
          return;
        }
        for (const option of map.sceneOptions()) {
          const value = this.sceneOptionValues.get(option.key);
          if (value !== undefined && value !== option.value && option.choices.some(c => c.value === value)) {
            map.setSceneOption(option.key, value);
          }
        }
        this.sceneOptions = map.sceneOptions();
        this.cdr.markForCheck();
      }),
    );
    this.mapSubscriptions.add(
      map.chunksChanged$.subscribe(node => {
        if (this.map !== map) {
          return;
        }
        const index = this.chunkIndices.get(node)!;
        this.staleHandleChunks.add(index);
        this.iconHandles.forEach(byChunk => byChunk.delete(index));
        this.scheduleHandleSync();
      }),
    );
    this.world.addEntity(map);
    this.cdr.markForCheck();
  }

  private unloadPreview() {
    this.mapSubscriptions.unsubscribe();
    this.chunkNodes = [];
    this.chunkIndices.clear();
    this.handlesByChunk.clear();
    this.polygonsByChunk.clear();
    this.iconHandles.clear();
    this.updateIconLayers();
    this.spatialEdit?.setHandles([]);
    this.spatialEdit?.setPolygons([]);
    if (this.map) {
      this.world.removeEntity(this.map);
      this.map.dispose();
      this.map = null;
      this.cdr.markForCheck();
    }
  }

  // Chunk files for the map, of every chunk it asks for within a few ms written in one call
  private requestChunkFiles(node: MapGraphNodeType): Promise<TrackChunkFiles> {
    const index = this.chunkIndices.get(node)!;
    return new Promise((resolve, reject) => {
      this.chunkRequests.set(index, [...(this.chunkRequests.get(index) || []), { resolve, reject }]);
      if (this.chunkRequestTimer === null) {
        this.chunkRequestTimer = setTimeout(() => this.flushChunkRequests(), 20);
      }
    });
  }

  private async flushChunkRequests() {
    this.chunkRequestTimer = null;
    const requests = new Map(this.chunkRequests);
    this.chunkRequests.clear();
    try {
      const result = await this.mainService.api.serializeChunks(this.resourceId!, [...requests.keys()]);
      for (const [i, waiting] of requests) {
        const files = chunkFilesOf(result.chunks[i]);
        for (const w of waiting) {
          if (files) {
            w.resolve(files);
          } else {
            w.reject(new Error(`Chunk ${i} was not exported`));
          }
        }
      }
    } catch (err) {
      if (requests.size === 1) {
        requests.forEach(waiting => waiting.forEach(w => w.reject(err)));
        return;
      }
      // one chunk whose data the export cannot write (a record left in another type's layout) must not keep the others
      // out: each one alone
      for (const [i, waiting] of requests) {
        this.serializeChunkAlone(i, waiting);
      }
    }
  }

  private async serializeChunkAlone(
    i: number,
    waiting: { resolve: (f: TrackChunkFiles) => void; reject: (e: any) => void }[],
  ) {
    try {
      const files = chunkFilesOf((await this.mainService.api.serializeChunks(this.resourceId!, [i])).chunks[i]);
      if (!files) {
        throw new Error(`Chunk ${i} was not exported`);
      }
      waiting.forEach(w => w.resolve(files));
    } catch (err) {
      waiting.forEach(w => w.reject(err));
    }
  }

  // After a change (an edit, undo / redo, a value typed in a panel, a change of a linked file): the loaded chunks' files
  // written again where out of date, the layout from the data (or from the whole-track files written with them), then
  // the chunks whose files changed are reloaded. Chunks not loaded are exported when the map loads them
  private async refreshChangedChunks() {
    const map = this.map;
    const adapter = this.adapter;
    const data = this.resourceData;
    if (!map || !adapter || !data || !this.resourceId) {
      return;
    }
    // a newer load (another linked file picked, the assets exported again) began during an await, which sets the files
    // and layout before it replaces the map: nothing of this refresh applied
    const load = this.loadToken;
    const stale = () => map !== this.map || this.isStaleLoad(load);
    const loaded = map.loadedChunks;
    const indices = [...loaded.keys()].map(node => this.chunkIndices.get(node)!);
    const result = await this.mainService.api.serializeChunks(this.resourceId, indices);
    if (stale()) {
      return;
    }
    const files = result.files || [];
    const layout = adapter.loadLayout ? await adapter.loadLayout(files) : this.dataLayout(data);
    if (stale()) {
      return;
    }
    this.serializedFiles = files;
    this.applyLayout(layout);
    await this.refreshRaceObjects(map);
    if (stale()) {
      return;
    }
    this.updateArea(true);
    this.updateSelectionPanels();
    this.refreshOverlays();
    this.iconHandles.clear();
    const positions = this.chunkPositions || [];
    if (positions.length !== this.chunkNodes.length) {
      // chunks added or removed: a new map graph
      await this.loadPreview();
      return;
    }
    // nodes are moved in place: a chunk is placed at its node when it loads
    this.chunkNodes.forEach((node, i) => (node.position = positions[i]));
    this.markChangedHandleChunks();
    this.scheduleHandleSync();
    // chunks the export could not write before may be written now
    map.retryFailedChunks();
    const outdated = indices.filter(
      i => result.chunks[i] && result.chunks[i].fingerprint !== loaded.get(this.chunkNodes[i]),
    );
    if (!outdated.length) {
      return;
    }
    this.rebuilding$.next(outdated.length);
    try {
      await Promise.all(outdated.map(i => map.reloadChunk(this.chunkNodes[i])));
    } finally {
      this.rebuilding$.next(0);
    }
  }

  // The layout from the block's data (adapters without `loadLayout`)
  private dataLayout(data: BlockData): TrackLayout {
    const adapter = this.adapter!;
    const chunkPositions = adapter.chunkPositions ? adapter.chunkPositions(data) : null;
    return {
      chunkPositions,
      splinePoints: adapter.splinePoints
        ? adapter.splinePoints(data)
        : (chunkPositions || []).map(position => ({ position, orientation: 0 })),
      isClosed: !adapter.isClosed || adapter.isClosed(data),
      roads: adapter.roads ? adapter.roads(data) : [],
    };
  }

  // overlays

  // The adapter's overlays again, from the data and the files written for the viewer
  private async refreshOverlays() {
    const token = ++this.overlayToken;
    const data = this.resourceData;
    let overlays: TrackOverlay[] = [];
    try {
      overlays =
        data && this.adapter?.overlays ? await this.adapter.overlays(data, this.serializedFiles, this.layout) : [];
    } catch (err) {
      console.warn('Could not load the overlays', err);
    }
    if (token !== this.overlayToken) {
      return;
    }
    clearTrackLines(this.overlayGroup);
    // an overlay without lines (its file missing) is not listed
    const drawn: TrackOverlay[] = [];
    for (const overlay of overlays) {
      if (overlay.hidden && !this.knownOverlays.has(overlay.key)) {
        this.hiddenOverlays.add(overlay.key);
      }
      this.knownOverlays.add(overlay.key);
      const positions: number[] = [];
      const colors: number[] = [];
      overlay.lines.forEach((line, lineIndex) => {
        const points = line.closed && line.points.length > 2 ? [...line.points, line.points[0]] : line.points;
        const pointColors = overlay.pointColors?.[lineIndex];
        for (let i = 1; i < points.length; i++) {
          for (const k of [i - 1, i]) {
            const p = points[k];
            positions.push(p.x, p.z, p.y + OVERLAY_LINE_LIFT);
            if (overlay.pointColors) {
              const color = pointColors?.[k % (pointColors.length || 1)] ?? overlay.color;
              colors.push(((color >> 16) & 255) / 255, ((color >> 8) & 255) / 255, (color & 255) / 255);
            }
          }
        }
      });
      const lines = trackLineSegments(
        positions,
        overlay.pointColors ? { colors } : { color: overlay.color },
        this.lineResolution,
      );
      if (!lines) {
        continue;
      }
      lines.name = overlay.key;
      lines.visible = !this.hiddenOverlays.has(overlay.key);
      lines.userData[VIEW_MODE_IGNORE] = true;
      this.overlayGroup.add(lines);
      drawn.push(overlay);
    }
    this.overlays = drawn.map(o => ({
      key: o.key,
      title: o.title,
      description: o.description || '',
      color: o.color,
      visible: !this.hiddenOverlays.has(o.key),
    }));
    this.cdr.markForCheck();
  }

  toggleOverlay(key: string) {
    if (this.hiddenOverlays.has(key)) {
      this.hiddenOverlays.delete(key);
    } else {
      this.hiddenOverlays.add(key);
    }
    for (const child of this.overlayGroup.children) {
      child.visible = !this.hiddenOverlays.has(child.name);
    }
    this.overlays = this.overlays.map(o => ({ ...o, visible: !this.hiddenOverlays.has(o.key) }));
  }

  colorHex(color: number): string {
    return '#' + color.toString(16).padStart(6, '0');
  }

  // the icons of the kinds with one

  toggleIconKind(kind: string) {
    if (this.hiddenIconKinds.has(kind)) {
      this.hiddenIconKinds.delete(kind);
      // the handles of the chunks loaded meanwhile
      this.scheduleHandleSync();
    } else {
      this.hiddenIconKinds.add(kind);
    }
    this.updateIconLayers();
  }

  // The icons of the loaded chunks' handles of every kind with an icon but the active one
  private async syncIconHandles(map: TrackMapEntity) {
    if (!this.resourceId || !this.iconKinds.length) {
      return;
    }
    const loaded = new Set([...map.loadedChunks.keys()].map(node => this.chunkIndices.get(node)!));
    for (const kind of this.iconKinds) {
      const byChunk = this.iconHandles.get(kind.kind) ?? new Map<number, SpatialHandle[]>();
      this.iconHandles.set(kind.kind, byChunk);
      for (const i of [...byChunk.keys()]) {
        if (!loaded.has(i)) {
          byChunk.delete(i);
        }
      }
      const missing = [...loaded].filter(i => !byChunk.has(i));
      if (missing.length && kind !== this.editKind$.value && !this.hiddenIconKinds.has(kind.kind)) {
        const handles = await this.mainService.api.spatialHandles(this.resourceId, kind.kind, missing);
        if (map !== this.map || this.iconHandles.get(kind.kind) !== byChunk) {
          return;
        }
        missing.forEach(i => byChunk.set(i, []));
        handles.forEach(h => byChunk.get(h.chunk)?.push(h));
      }
    }
    this.updateIconLayers();
  }

  private updateIconLayers() {
    const scene = this.world?.visualScene.nativeScene;
    if (!scene) {
      return;
    }
    for (const kind of this.iconKinds) {
      let layer = this.iconLayers.get(kind.kind);
      if (!layer) {
        layer = iconPoints(kind.icon!, 0xffffff);
        layer.userData[VIEW_MODE_IGNORE] = true;
        this.iconLayers.set(kind.kind, layer);
        scene.add(layer);
      }
      const shown = kind !== this.editKind$.value && !this.hiddenIconKinds.has(kind.kind);
      layer.visible = shown;
      const handles = shown ? [...(this.iconHandles.get(kind.kind)?.values() || [])].flat() : [];
      setPointPositions(
        layer,
        handles.map(h => h.position),
      );
    }
    this.cdr.markForCheck();
  }

  // editing

  setEditKind(kind: SpatialEditKind | null) {
    if (kind === this.editKind$.value) {
      return;
    }
    if (kind) {
      this.lastEditKind = kind;
    }
    this.editKind$.next(kind);
    this.handlesByChunk.clear();
    this.polygonsByChunk.clear();
    this.spatialEdit?.setKind(kind);
    this.spatialEdit?.setPolygons([]);
    this.cameraModes.setEditing(!!kind);
    this.applyCameraMode();
    this.updateIconLayers();
    this.scheduleHandleSync();
    this.cdr.markForCheck();
  }

  // what a click in the active edit mode selects
  get selectNoun(): string {
    const kind = this.editKind$.value;
    return kind ? handleNoun(kind, 1) : '';
  }

  get selectionSummary(): string {
    const kind = this.editKind$.value;
    const count = kind?.polygons_of ? this.polygonSelection.length : this.selection.length;
    return kind && count ? `${count} ${handleNoun(kind, count)}` : '';
  }

  get cameraMode(): TrackCameraMode {
    return this.cameraModes.mode;
  }

  get statusHints(): string[] {
    if (!this.editKind$.value) {
      const area = `[ ]: ${this.areaNoun.toLowerCase()}`;
      const view =
        this.cameraMode === 'free'
          ? [
              'Click: look around (Esc / right click: stop)',
              'WASD: fly',
              'E / Q: up / down',
              'Shift: faster',
              area,
              'C: orbit camera',
            ]
          : ['Click: pick the area', 'Drag: orbit (Shift: pan)', 'Wheel: zoom', area, 'C: free camera'];
      return this.spatialKinds.length ? [...view, 'Tab: edit'] : view;
    }
    const route = this.editKind$.value?.route ? ['Double-click: add a point'] : [];
    const free = 'C: free camera';
    if (!this.selection.length) {
      const select = [`Click: select a ${this.selectNoun}`, ...route, 'Drag: box (Shift adds, Ctrl removes)', 'A: all'];
      return [...select, 'Right drag: orbit', free];
    }
    if (route.length) {
      return ['G: move', ...route, 'Delete: remove', 'F: frame', 'Esc: deselect', 'Right drag: orbit', free];
    }
    return [
      'G: move',
      'R: rotate',
      ...(this.editKind$.value?.polygons_of ? [] : ['M: to centre']),
      'F: frame',
      'Esc: deselect',
      'Right drag: orbit',
      'Wheel: zoom',
      free,
    ];
  }

  // The chunks whose handles a change makes out of date besides those it reloads: the selected handles' (they hold what
  // the last move stored, which an undo right after it changes back without changing the chunks loaded since); every
  // chunk for a route (its points are numbered along it) and for a kind with `moves_others` (the other handles it
  // moved, the moved one too, may be in other chunks)
  private markChangedHandleChunks() {
    for (const handle of [...(this.spatialEdit?.selection$.value || []), ...this.polygonSelection]) {
      this.staleHandleChunks.add(handle.chunk);
    }
    const kind = this.editKind$.value;
    if (kind?.route || kind?.moves_others) {
      this.handlesByChunk.forEach((_, chunk) => this.staleHandleChunks.add(chunk));
    }
  }

  private scheduleHandleSync() {
    if (this.handleSyncTimer !== null) {
      return;
    }
    this.handleSyncTimer = setTimeout(() => {
      this.handleSyncTimer = null;
      this.handleSync = this.handleSync.then(() => this.syncHandles()).catch(err => console.error(err));
    }, 50);
  }

  // Handles of the active kind in the loaded chunks: asked for the chunks loaded or reloaded since the last time; the
  // icons of the other kinds with one
  private async syncHandles() {
    const kind = this.editKind$.value;
    const map = this.map;
    if (map) {
      await this.syncIconHandles(map);
    }
    if (!kind || !map || !this.resourceId || !this.spatialEdit) {
      return;
    }
    const loaded = new Set([...map.loadedChunks.keys()].map(node => this.chunkIndices.get(node)!));
    for (const i of [...this.handlesByChunk.keys()]) {
      if (!loaded.has(i)) {
        this.handlesByChunk.delete(i);
      }
    }
    for (const i of [...this.polygonsByChunk.keys()]) {
      if (!loaded.has(i)) {
        this.polygonsByChunk.delete(i);
      }
    }
    const missing = [...loaded].filter(i => !this.handlesByChunk.has(i) || this.staleHandleChunks.has(i));
    missing.forEach(i => this.staleHandleChunks.delete(i));
    // the vertices of a kind of polygons are the handles moved. A kind of vertices draws no polygons: a track's are many
    // (an NFS HP2 PC level's compartments: tens of MB of handles)
    const polygonKind = kind.polygons_of ? kind : null;
    if (missing.length) {
      const [handles, polygons] = await Promise.all([
        this.mainService.api.spatialHandles(this.resourceId, movedKind(kind), missing),
        polygonKind
          ? this.mainService.api.spatialHandles(this.resourceId, polygonKind.kind, missing)
          : Promise.resolve([] as SpatialHandle[]),
      ]);
      if (kind !== this.editKind$.value || map !== this.map) {
        return;
      }
      missing.forEach(i => this.handlesByChunk.set(i, []));
      for (const handle of handles) {
        this.handlesByChunk.get(handle.chunk)?.push(handle);
      }
      if (polygonKind) {
        missing.forEach(i => this.polygonsByChunk.set(i, []));
        for (const polygon of polygons) {
          this.polygonsByChunk.get(polygon.chunk)?.push(polygon);
        }
      }
    }
    // a handle with levels of detail is shown while one of them is
    const lod = this.lod$.value;
    const shown = (h: SpatialHandle) => !h.lods || h.lods.includes(lod);
    this.spatialEdit.setHandles([...this.handlesByChunk.values()].flat().filter(shown));
    this.spatialEdit.setPolygons([...this.polygonsByChunk.values()].flat().filter(shown));
    this.ngZone.run(() => {
      this.applyPendingSelection();
      this.applyPendingRouteSelection();
    });
  }

  private setupSpatialEdit() {
    const canvas = this.previewCanvas.nativeElement;
    const camera = (this.renderer!.camera as any).nativeCamera as Camera;
    this.spatialEdit = new SpatialEditController(
      this.world.visualScene.nativeScene!,
      camera,
      canvas,
      this.spatialEditHost(),
    );
    // The orbit camera turns around the selected handles (right drag, the wheel for the distance), with nothing
    // selected around the ground in the middle of the view (`groundPivot`). The gizmo and the selection box are dragged
    // with the left button: the orbit then holds still
    const spatialEdit = this.spatialEdit;
    // the handles of the level of detail shown
    this.lod$
      .pipe(distinctUntilChanged(), skip(1), takeUntil(this.destroyed$))
      .subscribe(() => this.scheduleHandleSync());
    this.selectionOrbit = new SelectionOrbit(this.renderer!, canvas, () => spatialEdit.pointerCaptured$.value);
    spatialEdit.selection$.pipe(takeUntil(this.destroyed$)).subscribe(selection => {
      if (this.selection.length) {
        this.previousSelection = { ids: this.selection.map(h => h.id), at: performance.now() };
      }
      this.selection = selection;
      // set before the selection: the selected polygons of these vertices
      this.polygonSelection = spatialEdit.polygonSelection$.value;
      // also after a move: the orbit turns around where the selection is now
      this.selectionOrbit!.pivot = selection.length ? spatialEdit.pivotPosition : null;
      // the area follows a selected handle (polygon)
      const kind = this.editKind$.value;
      const one = kind?.polygons_of ? this.polygonSelection : selection;
      const area =
        one.length === 1 && kind && this.resourceData
          ? this.adapter?.handleArea?.(this.resourceData, kind.kind, one[0].id, this.layout, one[0])
          : null;
      if (area != null && area >= 0) {
        this.selectArea(area, false);
      }
      this.updateSelectionPanels();
    });
    this.cdr.markForCheck();
  }

  // Mouse and keyboard. The free camera (the view mode only): a click locks the pointer (gg-web-engine's
  // `FreeCameraController`), the mouse looks around and WASD flies until Esc or a right click releases it; the area is
  // picked on the minimap. The orbit camera: the left button selects (the area in the view mode, where a left drag
  // orbits too, handles in an edit mode), the right or middle button drag and the wheel orbit (`SelectionOrbit`). The
  // editor's keys act while the pointer is over the editor and no input has the focus; C switches the camera, also
  // while flying
  private setupInput() {
    const canvas = this.previewCanvas.nativeElement;
    const container = this.previewCanvasContainer.nativeElement;
    const host = this.elementRef.nativeElement as HTMLElement;
    // only the free camera locks the pointer on a click
    container.addEventListener(
      'click',
      e => e.target === canvas && this.cameraMode !== 'free' && e.stopPropagation(),
      true,
    );
    // a route's point added where the ground is double-clicked
    container.addEventListener('dblclick', e => {
      if (e.target === canvas && this.editKind$.value?.route && e.button === 0) {
        this.ngZone.run(() => this.addRoutePoint(e.clientX, e.clientY));
      }
    });
    container.addEventListener('contextmenu', e => e.target === canvas && e.preventDefault());
    // a right click releases the free camera's pointer, as Esc does (the lock comes back on a left click only)
    canvas.addEventListener('mousedown', e => e.button === 2 && this.exitLook());
    host.addEventListener('pointerenter', () => (this.pointerOver = true));
    host.addEventListener('pointerleave', () => (this.pointerOver = false));
    // with nothing selected each orbit gesture turns around the ground in the middle of the view (before the orbit's
    // own listeners on the canvas)
    const groundOrbit = (e: Event) => {
      if (e.target === canvas && this.cameraMode === 'orbit' && this.selectionOrbit && !this.selection.length) {
        this.selectionOrbit.pivot = groundPivot(this.renderer!.position, this.renderer!.rotation);
      }
    };
    container.addEventListener('pointerdown', groundOrbit, true);
    container.addEventListener('wheel', groundOrbit, true);
    let pressAt: { x: number; y: number } | null = null;
    container.addEventListener(
      'pointerdown',
      e => {
        if (
          e.target === canvas &&
          e.button === 0 &&
          !e.altKey &&
          !this.editKind$.value &&
          this.cameraMode === 'orbit'
        ) {
          pressAt = { x: e.clientX, y: e.clientY };
        }
      },
      true,
    );
    const onPointerMove = (e: PointerEvent) => {
      if (pressAt && Math.hypot(e.clientX - pressAt.x, e.clientY - pressAt.y) > ORBIT_DRAG_THRESHOLD) {
        pressAt = null;
      }
    };
    const onPointerUp = (e: PointerEvent) => {
      if (e.button === 0 && pressAt) {
        this.pickArea(pressAt.x, pressAt.y);
      }
      if (e.button === 0) {
        pressAt = null;
      }
    };
    const onBlur = () => (pressAt = null);
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (
        // the editor of a hidden tab (the pointer still over its place after "Edit texture" opened another tab)
        (this.tabContext && !this.tabContext.active$.value) ||
        !this.pointerOver ||
        this.view !== '3d' ||
        (document.pointerLockElement && e.code !== 'KeyC') ||
        e.ctrlKey ||
        e.metaKey ||
        ['INPUT', 'TEXTAREA', 'SELECT'].includes(target?.tagName) ||
        target?.isContentEditable
      ) {
        return;
      }
      if (this.ngZone.run(() => this.onKey(e))) {
        e.preventDefault();
        e.stopPropagation();
      }
    };
    window.addEventListener('pointermove', onPointerMove);
    window.addEventListener('pointerup', onPointerUp);
    window.addEventListener('blur', onBlur);
    window.addEventListener('keydown', onKeyDown);
    this.destroyed$.subscribe(() => {
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerup', onPointerUp);
      window.removeEventListener('blur', onBlur);
      window.removeEventListener('keydown', onKeyDown);
    });
  }

  // Handles a key, false when it is not one of the editor's. Letters by their place on the keyboard (`code`): the same
  // keys with any layout, and with Alt (macOS types other characters with it)
  private onKey(e: KeyboardEvent): boolean {
    const key = e.code.startsWith('Key') ? e.code.substring(3).toLowerCase() : e.key.toLowerCase();
    const edit = this.spatialEdit;
    const kind = this.editKind$.value;
    const selected = !!this.selection.length;
    const modeIndex = MODE_KEYS.indexOf(e.key);
    if (e.altKey) {
      if (key === 'a' && kind) {
        edit?.select([]);
        return true;
      }
      return false;
    }
    if (e.key === 'Tab' && this.spatialKinds.length) {
      this.setEditKind(kind ? null : this.lastEditKind || this.spatialKinds[0]);
    } else if (modeIndex >= 0 && modeIndex < this.spatialKinds.length) {
      this.setEditKind(this.spatialKinds[modeIndex]);
    } else if (e.key === 'Home') {
      this.placeRendererAtHome();
    } else if (key === 'n') {
      this.shell?.toggleSidebar();
    } else if (key === 'c') {
      this.setCameraMode(this.cameraMode === 'free' ? 'orbit' : 'free');
    } else if (e.code === 'BracketLeft' || e.code === 'BracketRight') {
      const delta = e.code === 'BracketLeft' ? -1 : 1;
      if (e.shiftKey) {
        this.stepChunk(delta);
      } else {
        this.stepArea(delta);
      }
    } else if (key === 'f') {
      if (selected) {
        this.focusSelection();
      } else {
        this.flyToArea();
      }
    } else if (!kind || !edit) {
      return false;
    } else if (key === 'g') {
      edit.setGizmoMode('translate');
    } else if (key === 'r') {
      edit.setGizmoMode('rotate');
    } else if (key === 'a') {
      edit.selectAll();
    } else if (key === 'm' && selected && !kind.polygons_of) {
      edit.moveSelectionToCentre();
    } else if (kind.route && selected && (e.key === 'Delete' || e.key === 'Backspace' || key === 'x')) {
      this.deleteRoutePoints(this.selection.map(h => h.id));
    } else if (e.key === 'Escape') {
      edit.select([]);
    } else {
      return false;
    }
    this.cdr.markForCheck();
    return true;
  }

  // The free camera (leaving an edit mode: it selects nothing) or the orbit camera; the camera stays where it is
  setCameraMode(mode: TrackCameraMode) {
    if (mode === 'free' && this.editKind$.value) {
      this.setEditKind(null);
    }
    this.cameraModes.setMode(mode);
    this.applyCameraMode();
    this.cdr.markForCheck();
  }

  // the free camera stops turning (the pointer unlocked)
  private exitLook() {
    if (this.previewCanvas && document.pointerLockElement === this.previewCanvas.nativeElement) {
      document.exitPointerLock();
    }
  }

  private spatialEditHost(): SpatialEditHost {
    return {
      handleObjects: handle =>
        this.map && handle.match
          ? this.map.findProps(handle.match).map(p => p.entity.object3D!.nativeMesh as Object3D)
          : [],
      occluders: () => this.map?.terrainObjects() || [],
      handleAt: hit => {
        const kind = this.editKind$.value;
        return this.map && kind ? this.map.handleAt(hit, kind.kind) : null;
      },
      previewStart: handles => this.startSpatialPreview(handles),
      preview: moves => this.updateSpatialPreview(moves),
      previewEnd: () => this.spatialPreview.clear(),
      commit: async moves => {
        const kind = this.editKind$.value;
        if (!kind || !this.resourceId) {
          return null;
        }
        const result = await this.mainService.api.spatialMove(
          this.resourceId,
          movedKind(kind),
          moves.map(m => ({
            id: m.handle.id,
            position: m.position.toArray(),
            rotation: m.rotation ? m.rotation.toArray() : null,
          })),
        );
        return result.handles;
      },
    };
  }

  // What a drag of the selection moves until the chunks are reloaded: the copies of each terrain vertex in the meshes
  // of its chunk and the neighbour ones (they share edge vertices), the props drawing them
  private startSpatialPreview(handles: SpatialHandle[]) {
    this.spatialPreview.clear();
    const map = this.map;
    const deforms = !!this.editKind$.value?.deforms_mesh && this.chunkNodes.length > 0;
    const count = this.chunkNodes.length;
    // the chunks of the handles and their neighbours (they share edge vertices)
    const chunks = new Set(handles.flatMap(h => [h.chunk - 1, h.chunk, h.chunk + 1].map(j => (j + count) % count)));
    const terrain = map && deforms ? [...chunks].map(i => map.terrainObject(this.chunkNodes[i])) : [];
    const lookup = new MeshVertexLookup(
      terrain.filter((o): o is Object3D => !!o),
      VERTEX_MATCH_DISTANCE,
    );
    for (const handle of handles) {
      const preview: SpatialPreview = {
        vertices: deforms ? lookup.find(new Vector3().fromArray(handle.position)) : [],
        props: map && handle.match ? map.findProps(handle.match) : [],
        move: map && handle.match ? map.previewMove(handle) : null,
      };
      this.spatialPreview.set(handle.id, preview);
    }
  }

  private updateSpatialPreview(moves: SpatialMove[]) {
    const meshes = new Set<Mesh>();
    for (const { handle, position, rotation } of moves) {
      const preview = this.spatialPreview.get(handle.id);
      if (!preview) {
        continue;
      }
      moveMeshVertices(preview.vertices, position, meshes);
      preview.move?.(position, rotation);
      for (const prop of preview.props) {
        prop.entity.position = { x: position.x, y: position.y, z: position.z };
        if (rotation) {
          prop.entity.rotation = { x: rotation.x, y: rotation.y, z: rotation.z, w: rotation.w };
        }
      }
    }
    meshes.forEach(mesh => mesh.geometry.computeBoundingSphere());
  }

  // Brings the camera close to the selection, looking at it from the side it is on
  focusSelection() {
    if (this.spatialEdit?.selection$.value.length) {
      this.selectionOrbit?.frame(FOCUS_DISTANCE);
    }
  }

  // One camera controller at a time, the camera mode's: the orbit (a left drag turns it in the view mode, where the left
  // button selects nothing) or the free camera
  private applyCameraMode() {
    if (!this.selectionOrbit || !this.controller) {
      return;
    }
    const orbiting = this.cameraMode === 'orbit';
    this.selectionOrbit.orbitWithLeftButton = !this.editKind$.value;
    if (this.selectionOrbit.enabled === orbiting) {
      return;
    }
    if (orbiting) {
      this.exitLook();
    }
    this.selectionOrbit.enabled = orbiting;
    // activated, the free camera takes the look direction the camera has now
    this.controller.active = !orbiting;
  }

  // The data of the selected handle (the adapter's `handlePanels`, else its `data_path`), in the sidebar; the lazy
  // parts on the way loaded first (a chunk of a bundle the GUI has as a stub)
  private async updateSelectionPanels() {
    const token = ++this.selectionPanelsToken;
    const kind = this.editKind$.value;
    // a kind of polygons shows the selected polygons' properties instead of their vertices' data
    const handle = this.selection.length === 1 && !kind?.polygons_of ? this.selection[0] : null;
    const data = this.resourceData;
    let selectionPanels: DataPanel[] = [];
    if (kind && handle && this.resourceId && data) {
      const panels =
        this.adapter?.handlePanels?.(data, kind.kind, handle.id) ??
        (handle.data_path ? [{ title: handle.label, path: handle.data_path }] : []);
      const resourceId = this.resourceId;
      try {
        await Promise.all(panels.map(panel => ensureDataPath(this.mainService, resourceId, data, panel.path)));
      } catch (err) {
        console.warn('Could not load the data of the selection', err);
      }
      selectionPanels = panels.map((panel: { title: string; path: string; fields?: string[] }) => ({
        title: panel.title,
        resource: dataPathResource(resourceId, data, this.resourceSchema!, panel.path),
        fields: panel.fields,
      }));
    }
    if (token !== this.selectionPanelsToken) {
      return;
    }
    this.selectionPanels = selectionPanels;
    this.updateHandleSection(kind?.kind ?? null, handle);
    this.updatePolygonSection();
    this.cdr.markForCheck();
  }

  // The adapter's properties of the selected polygons (`polygonComponent`) while a kind of polygons is active, with the
  // inputs it declares; given again after a change of the textures exported (`textureUrl`)
  private updatePolygonSection() {
    const kind = this.editKind$.value;
    const component =
      kind?.polygons_of && this.polygonSelection.length && this.resourceId
        ? this.adapter?.polygonComponent?.(kind.kind)
        : null;
    if (!component) {
      this.polygonSection = null;
      return;
    }
    const inputs: TrackPolygonProperties & Record<string, unknown> = {
      resourceId: this.resourceId,
      resourceSchema: this.resourceSchema,
      data: this.resourceData,
      polygons: this.polygonSelection,
      disabled: this.disabled,
      linkedFiles: this.linkedFiles,
      layout: this.layout,
      textureUrl: this.areaTextureUrl(),
    };
    const declared = reflectComponentType(component)?.inputs.map(x => x.templateName) || [];
    this.polygonSection = {
      component,
      inputs: Object.fromEntries(Object.entries(inputs).filter(([key]) => declared.includes(key))),
    };
  }

  // The adapter's section of the selected handle (`handleComponent`), with the inputs it declares
  private updateHandleSection(kind: string | null, handle: SpatialHandle | null) {
    const forSelection = !!kind && !!this.adapter?.handleComponentSelection?.(kind);
    // a kind acting on the selection shows its section for any number of handles, the first one the "handle"
    handle = handle ?? (forSelection ? (this.selection[0] ?? null) : null);
    const handleId = handle?.id ?? null;
    const component = kind && handleId && this.resourceId ? this.adapter?.handleComponent?.(kind) : null;
    if (!component) {
      this.handleSection = null;
      return;
    }
    const inputs: TrackHandleProperties & Record<string, unknown> = {
      resourceId: this.resourceId,
      resourceSchema: this.resourceSchema,
      data: this.resourceData,
      kind: kind!,
      handleId: handleId!,
      disabled: this.disabled,
      linkedFiles: this.linkedFiles,
      handle: handle!,
      selection: this.selection,
    };
    const declared = reflectComponentType(component)?.inputs.map(x => x.templateName) || [];
    this.handleSection = {
      component,
      inputs: Object.fromEntries(Object.entries(inputs).filter(([key]) => declared.includes(key))),
    };
  }

  // The adapter's far plane of the camera
  private applyCameraFar() {
    const camera = (this.renderer?.camera as any)?.nativeCamera as PerspectiveCamera | undefined;
    if (camera) {
      camera.far = this.adapter?.cameraFar ?? DEFAULT_CAMERA_FAR;
      camera.updateProjectionMatrix();
    }
  }

  // The adapter's home view once the layout is known (its area selected), else a flight to the area
  private goHomeOrToArea() {
    if (this.adapter?.homeView?.(this.layout)) {
      this.placeRendererAtHome();
    } else {
      this.flyToArea();
    }
  }

  // Home and frame all: the adapter's home view, else the start (the first road point selected, flown to)
  public placeRendererAtHome(): void {
    this.spatialEdit?.select([]);
    const home = this.adapter?.homeView?.(this.layout);
    if (home && this.renderer) {
      if (home.area !== this.area$.value && home.area < this.splinePoints.length) {
        this.area$.next(home.area);
        this.updateArea(true);
      }
      this.renderer.position = toViewer(home.position);
      this.renderer.rotation = Qtrn.lookAt(this.renderer.position, toViewer(home.target), { x: 0, y: 0, z: 1 });
      this.controller?.reset();
      return;
    }
    if (this.renderer && this.controller && this.splinePoints.length) {
      // the start: the first road point
      this.selectArea(0, true);
      return;
    }
    // no road points yet (the view set up before the layout is known)
    if (this.renderer) {
      this.renderer.camera.position = { x: 0, y: 0, z: 2.5 };
      this.renderer.camera.rotation = Qtrn.lookAt(
        this.renderer.camera.position,
        Pnt3.add(this.renderer.camera.position, Pnt3.Y),
        Pnt3.Z,
      );
    }
    if (this.controller) {
      this.controller.reset();
    }
  }

  public setViewMode(mode: ViewMode): void {
    this.viewModeController?.setViewMode(mode);
    this.cdr.detectChanges();
  }

  ngOnDestroy(): void {
    this.destroyed = true;
    clearTimeout(this.areaPanelsTimer);
    clearTimeout(this.handleSyncTimer);
    clearTimeout(this.chunkRequestTimer);
    this.chunkRequests.clear();
    this.resizeObserver?.disconnect();
    this.drawAreaShapes(null);
    clearTrackLines(this.overlayGroup);
    for (const layer of this.iconLayers.values()) {
      // their icon textures are shared
      layer.geometry.dispose();
      (layer.material as Material).dispose();
    }
    this.iconLayers.clear();
    // the world disposes it: handles still asked for are dropped
    this.mapSubscriptions.unsubscribe();
    this.map = null;
    if (this.skySphere) {
      this.setSkyTexture(null);
    }
    this.viewModeController?.dispose();
    this.spatialEdit?.dispose();
    this.selectionOrbit?.dispose();
    this.exitLook();
    this.destroyed$.next();
    this.destroyed$.complete();
    // gg-web-engine ticks a world until it is disposed: the world goes with its entities (the map, its chunks and
    // their requests) and the view's WebGL context (a page gets about 16), once it is set up
    this.worldReady
      ?.then(() => this.world.dispose())
      .catch(err => console.error('Could not dispose the 3D world', err));
  }
}
