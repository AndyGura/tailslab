import {
  AfterViewInit,
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  ElementRef,
  EventEmitter,
  inject,
  Input,
  NgZone,
  OnChanges,
  OnDestroy,
  Output,
  SimpleChanges,
  ViewChild,
} from '@angular/core';
import { FileTabContext } from '../../../../services/file-tab-context';
import { BehaviorSubject, debounceTime, filter, Subject, takeUntil } from 'rxjs';
import {
  Entity3d,
  Gg3dWorld,
  Pnt3,
  Point2,
  ProceduralSky3dOpts,
  Qtrn,
  Renderer3dEntity,
  TypeDocOf,
} from '@gg-web-engine/core';
import {
  ThreeDisplayObjectComponent,
  ThreeGgWorld,
  ThreeSceneComponent,
  ThreeVisualTypeDocRepo,
} from '@gg-web-engine/three';
import {
  AmbientLight,
  Box3,
  Camera,
  ClampToEdgeWrapping,
  Material,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  Vector3,
} from 'three';
import { OBJLoader } from 'three/examples/jsm/loaders/OBJLoader.js';
import { MTLLoader } from 'three/examples/jsm/loaders/MTLLoader.js';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { ViewMode, ViewModeController } from './view-mode-toolbar/view-mode.controller';
import { ViewModeToolbarComponent } from './view-mode-toolbar/view-mode-toolbar.component';
import { setViewerSky, VIEWER_AMBIENT_SHARE, viewerSky, ViewerGroundedSky, ViewerSkyTime } from './viewer-sky';
import { setupNfs1Texture } from '../../../../../nfs-three-lib/nfs1-model-utils';
import { parseColorInputValue } from '../../../../utils/parse-color-input-value';
import { isSameFile } from '../../../../utils/join-id';
import { Editor3dShellComponent, Editor3dView } from './editor-3d-shell/editor-3d-shell.component';
import {
  EditorControl,
  EditorControlGroup,
  EditorControlTabs,
  HandlesPreview,
  MeshDrawRule,
  ViewFilterOpts,
} from './model-editor.types';
import { PreviewControlValues } from './preview-control-values';
import { ModelVisibility } from './model-visibility';
import { SelectionOrbit } from '../spatial-edit/selection-orbit';
import { SpatialEditController, SpatialEditHost } from '../spatial-edit/spatial-edit.controller';
import {
  handleNoun,
  ensureDataPath,
  handleResource,
  movedKind,
  SpatialEditKind,
  SpatialHandle,
  spatialEditKinds,
} from '../spatial-edit/spatial-edit.types';
import { MeshVertexLookup, MeshVertexRef, moveMeshVertices } from '../spatial-edit/mesh-vertex-lookup';
import { SpatialEditToolbarComponent } from '../spatial-edit/spatial-edit-toolbar/spatial-edit-toolbar.component';
import { SpatialSelectionPanelComponent } from '../spatial-edit/spatial-selection-panel/spatial-selection-panel.component';
import { AssetLinksComponent } from '../asset-links/asset-links.component';
import { CompoundBlockUiComponent } from '../../library/compound.block-ui/compound.block-ui.component';
import { CompactFieldsComponent } from '../compact-fields/compact-fields.component';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';
import { BlockData, BlockSchema, Resource } from '../../types';
import { LinkedFilesComponent } from '../linked-files/linked-files.component';
import { BlockActionsComponent } from '../block-actions/block-actions.component';
import { MeshNormalsPanelComponent } from './mesh-normals-panel/mesh-normals-panel.component';
import { LinkedFile } from '../../../../services/api/api-types';
import { uniqueId } from '../../../../utils/unique-id';

export type {
  EditorControl,
  EditorControlGroup,
  EditorControlTabs,
  HandlesPreview,
  MeshDrawRule,
  ViewFilterOpts,
} from './model-editor.types';

const ANIMATION_FPS = 15;
// the camera's vertical field of view (gg-web-engine's default)
const CAMERA_FOV = (75 * Math.PI) / 180;
// where the camera looks at a model from when it is first shown (gg-web-engine spherical coordinates, Z up)
const HOME_DIRECTION = Pnt3.fromSpherical({ phi: 1.22, theta: -1.32, radius: 1 });
// the camera comes no closer to the orbit's pivot
const MIN_CAMERA_DISTANCE = 0.05;
// a handle this far (a share of the model's size) behind the surface in front of it still counts as visible
const OCCLUSION_TOLERANCE_SHARE = 0.005;
// length of the normal lines, a share of the model's size
const NORMAL_LENGTH_SHARE = 0.06;
// a mesh vertex this close to a moved handle's position (a share of the model's size) is a copy of it
const VERTEX_MATCH_SHARE = 0.0005;
// keys of the edit modes, in the order of the kinds (View: Tab)
const MODE_KEYS = ['1', '2', '3', '4', '5'];

// The object and every one above it are visible
function isObjectShown(object: Object3D): boolean {
  for (let o: Object3D | null = object; o; o = o.parent) {
    if (!o.visible) return false;
  }
  return true;
}

/**
 * Alpha mode comes from "alpha_mode" statement of the material in MTL file. "blend" materials are translucent: they
 * go to three.js transparent pass, without writing depth. "cutout" ones stay opaque and use alpha test, so they are
 * depth-sorted correctly and don't disappear behind glass. "opaque" ones ignore the alpha (data for a shader, e.g. a
 * reflection mask). Without the statement, textured materials are blended with alpha test and untextured ones stay as
 * loaded (opaque, unless MTL sets opacity)
 */
const setupMaterialAlphaMode = (m: Material, alphaMode: string | undefined) => {
  m.alphaTest = alphaMode === 'opaque' ? 0 : 0.5;
  if (alphaMode === 'opaque') {
    m.transparent = false;
  } else if (alphaMode === 'blend') {
    m.transparent = true;
    m.depthWrite = false;
  } else if (alphaMode === 'cutout') {
    m.transparent = false;
  } else if ((m as any).map) {
    m.transparent = true;
  }
};

/**
 * The 3D editor of a model (OBJ + MTL the block's serializer writes), in an `Editor3dShellComponent`: the viewport
 * with an orbit camera (`SelectionOrbit`: around the model, or the selection), the outliner (which meshes are shown,
 * view filters, animations), the format's preview controls (`customControls`) and, for a block given with its
 * `spatial_edit` kinds (library/spatial_edit.py, a `MeshSpatialEditable` model: vertices and polygons), edit modes:
 * select, move and turn handles with `SpatialEditController`, each move one undoable change. The "Data" view shows the
 * block's fields. The selected polygons' properties are the host's (`customSelectionProperties`, projected as
 * `[editorSelection]`), else the fields of the selected handle. Loading the same model again (after an edit) keeps the
 * camera, what is shown and the values set in the preview controls (given to the controls the host builds again).
 */
@Component({
  selector: 'app-model-editor',
  templateUrl: './model-editor.component.html',
  styleUrls: ['./model-editor.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    Editor3dShellComponent,
    ViewModeToolbarComponent,
    SpatialEditToolbarComponent,
    SpatialSelectionPanelComponent,
    AssetLinksComponent,
    CompoundBlockUiComponent,
    CompactFieldsComponent,
    MatProgressSpinner,
    MatIcon,
    MatTooltip,
    LinkedFilesComponent,
    BlockActionsComponent,
    MeshNormalsPanelComponent,
  ],
  host: { '[class.fill]': 'fill' },
})
export class ModelEditorComponent implements AfterViewInit, OnChanges, OnDestroy {
  // the model, [OBJ path, MTL path]
  @Input()
  set paths(value: [string, string] | null) {
    this.paths$.next(value);
  }

  // switch between sets of meshes
  @Input()
  set viewFilters(value: ViewFilterOpts[]) {
    this.visibility.setFilters(value);
    this.cdr.markForCheck();
  }

  // show the meshes in the outliner
  @Input() visibilityControls: boolean = true;
  // the host's export of the model is running (`ModelPreviewExport.exporting$`): the spinner shows until a model does
  @Input() exporting = false;

  // group meshes in the outliner
  @Input()
  set visibilityGroupFunction(value: ((object: Object3D) => string) | null) {
    this.visibility.groupFunction = value;
    this.visibility.apply();
    this.cdr.markForCheck();
  }

  // meshes of the same group with different frame numbers are frames of an animation: the group shows one frame at a
  // time and can be played
  @Input()
  set animationFrameFunction(value: ((object: Object3D) => number | null) | null) {
    this.visibility.frameFunction = value;
    this.visibility.apply();
    this.cdr.markForCheck();
  }

  // set again by the host for each load: the values set in them before are given again for the same model
  @Input()
  set customControls(groups: EditorControlGroup[]) {
    this._customControls = groups;
    this.stopControls();
    if (this.clickedGroup !== null) {
      this.controlValues.forgetChanged(groups, this.clickedGroup);
      this.clickedGroup = null;
    }
    this.controlValues.restore(groups);
    this.controlsApplied();
  }

  // a host drawing the meshes by rules of its own (a car controller): the outliner lists what it draws and gives it
  // the meshes hidden there
  @Input()
  set meshDrawRule(value: MeshDrawRule | null) {
    this.visibility.rule = value;
    this.cdr.markForCheck();
  }

  get customControls(): EditorControlGroup[] {
    return this._customControls;
  }

  // tabs above `customControls`: a pick calls `change`, which gives the picked tab's controls
  @Input() customControlTabs: EditorControlTabs | null = null;

  controlTabPicked(tabs: EditorControlTabs, value: string) {
    if (value === tabs.value) {
      return;
    }
    tabs.value = value;
    tabs.change(value);
    this.controlsApplied();
  }

  // the time of day of the sky and the lighting (the toolbar's toggle): `defaultSky` of the host, day without
  skyTime: ViewerSkyTime = 'day';
  // the night sky projected onto a ground under the model, and the meshes drawn when its ground was placed
  private groundedSky: ViewerGroundedSky | null = null;
  private groundedMeshes: Object3D[] | null = null;
  // the sky whenever it changes (a host lighting its model by the sky's sun)
  @Output() skyChange = new EventEmitter<ProceduralSky3dOpts>();

  // the time of day of the sky the model is shown under first (NFSU and NFSU2 at night); the toolbar toggles it
  @Input()
  set defaultSky(value: ViewerSkyTime) {
    this.setSkyTime(value);
  }

  // the model is a car: its night is the city panorama, projected onto a ground under it (`ViewerGroundedSky`); a
  // prop's night is the procedural night sky
  @Input()
  set car(value: boolean) {
    if (value !== this.isCar) {
      this.isCar = value;
      this.setSkyTime(this.skyTime);
    }
  }
  isCar = false;

  setSkyTime(time: ViewerSkyTime) {
    this.skyTime = time;
    if (this.world) {
      setViewerSky(this.world, time, this.isCar);
    }
    if (this.viewModeController) {
      this.viewModeController.ambientShare = VIEWER_AMBIENT_SHARE[time];
    }
    this.updateGroundedSky(true);
    this.skyChange.emit(viewerSky(time));
    this.cdr.markForCheck();
  }

  // the chunks of the model whose handles the edit modes load (a model too large to send whole: an NFSU car's meshes
  // drawn), null or absent: all of them; asked again whenever what is shown changes, the handles loaded again when the
  // chunks differ
  @Input() handleChunks: (() => number[] | null) | null = null;
  // the chunks of the handles loaded last (`handleChunks`)
  private loadedChunks: string | null = null;

  // the part of the model an exported mesh belongs to, as the handles name theirs (`SpatialHandle.part`): a handle is
  // matched to the meshes of its part only, not to other parts' vertices at the same place (levels of detail)
  @Input() meshPartFunction: ((mesh: Object3D) => string | null) | null = null;

  // The block: its fields in the "Data" view, its spatial edit kinds as edit modes. Without a schema the editor shows
  // the model only
  @Input() resourceId?: string;
  @Input() resourceName?: string;
  @Input() resourceSchema?: BlockSchema;
  @Input() resourceData?: BlockData;
  @Input() resourceDescription?: string;
  @Input() hideName?: boolean;
  @Input() hideBlockActions?: boolean;
  @Input() disabled?: boolean;
  // fills the host's height (a `full-screen-editor` host), else a fixed height with the page scrolling under it
  @Input() fill = false;
  // the selected polygons' properties are the host's `[editorSelection]` content
  @Input() customSelectionProperties = false;

  @Output() onObjectLoaded: EventEmitter<Object3D> = new EventEmitter<Object3D>();
  // the selected polygons of a polygon edit mode
  @Output() polygonSelectionChange = new EventEmitter<SpatialHandle[]>();
  // another linked file was picked in the sidebar (`LinkedFilesComponent`): the host exports the model again
  @Output() linkedFilesChange = new EventEmitter<LinkedFile[]>();
  // a drag of handles of `kind` shows them at `position`s (the data has them after the move, the model is loaded
  // again): a host draws what the model has at them (the lights of a car's dummies)
  @Output() handlesPreview = new EventEmitter<HandlesPreview>();

  @ViewChild('previewCanvasContainer') previewCanvasContainer!: ElementRef<HTMLDivElement>;
  @ViewChild('previewCanvas') previewCanvas!: ElementRef<HTMLCanvasElement>;
  @ViewChild(Editor3dShellComponent) shell?: Editor3dShellComponent;
  // the block, for its export / import and custom actions in the header
  blockResource: Resource | null = null;

  view: Editor3dView = '3d';
  readonly visibility = new ModelVisibility();
  entity: Entity3d<TypeDocOf<ThreeGgWorld>> | null = null;
  loading = false;
  viewModeController?: ViewModeController;

  // edit modes: the block's kinds, the active one (null: view only)
  spatialKinds: SpatialEditKind[] = [];
  editKind: SpatialEditKind | null = null;
  spatialEdit: SpatialEditController | null = null;
  selection: SpatialHandle[] = [];
  polygonSelection: SpatialHandle[] = [];
  // the vertices of the active kind have normals (a kind with `normals` whose model has any: NFS6's track compartments
  // have a vertex format without)
  hasNormals = false;
  // the data of the selected handle, without custom selection properties
  selectionDetail: Resource | null = null;
  readonly modeKeys = ['Tab', ...MODE_KEYS];

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly ngZone = inject(NgZone);
  private readonly mainService = inject(MainService);
  private readonly changes = inject(ChangesService);
  private readonly elementRef = inject(ElementRef<HTMLElement>);
  private readonly destroyed$ = new Subject<void>();
  // of the tab the editor is in: hidden while another tab shows
  private readonly tabContext = inject(FileTabContext, { optional: true });
  private readonly paths$ = new BehaviorSubject<[string, string] | null>(null);
  private world!: ThreeGgWorld;
  // resolves once the world is set up: destroyed before that, the editor disposes it then
  private worldReady: Promise<void> | null = null;
  private destroyed = false;
  private resizeObserver: ResizeObserver | null = null;
  private renderer!: Renderer3dEntity<ThreeVisualTypeDocRepo>;
  private orbit!: SelectionOrbit;
  private readonly ambientLight = new AmbientLight(0xffffff, 2);
  private animationTimer: any = null;
  // the OBJ shown: the same one loaded again keeps the camera and the visibility
  private loadedObjPath: string | null = null;
  private _customControls: EditorControlGroup[] = [];
  // the prefix of this editor's radio group names
  readonly radioGroup = uniqueId('model_editor');
  // the section of the button clicked (`controlClicked`)
  private clickedGroup: string | null = null;
  // the values set in the preview controls of the model shown
  private readonly controlValues = new PreviewControlValues();
  private loadToken = 0;
  // the centre and size of the model (its shown meshes), where the camera turns around without a selection
  private modelCentre = new Vector3();
  private modelSize = 1;
  // the last edit mode, for Tab
  private lastEditKind: SpatialEditKind | null = null;
  private handleSync = Promise.resolve();
  // copies of the moved handles' vertices in the loaded meshes, while a move is previewed
  private previewVertices = new Map<string, MeshVertexRef[]>();
  // a move previewed (a drag, a value typed): a model loaded meanwhile is shown once it ends (`pendingModel`), the
  // preview moving the vertices of the model it started on
  private previewing = false;
  private pendingModel: (() => void) | null = null;
  // the vertices of the loaded meshes (where the previews left them), for the previews of moves, and the meshes
  // holding each vertex handle (by id, until the model is loaded again: a handle moved since is where the model had
  // it), for hiding the handles of hidden meshes
  private meshVertices: MeshVertexLookup | null = null;
  private readonly vertexMeshes = new Map<string, Set<Object3D>>();
  // `shownParts`, null after a change of what is shown
  private shownPartsCache: Set<string> | null = null;
  private pointerOver = false;

  get viewMode(): ViewMode {
    return this.viewModeController?.viewMode || 'material';
  }

  // the "Data" view: an editor filling its host (without it the block's fields are under the editor)
  get hasData(): boolean {
    return this.fill && !!this.resourceSchema && !!this.resourceId;
  }

  get polygonMode(): boolean {
    return !!this.editKind?.polygons_of;
  }

  get selectThrough(): boolean {
    return !!this.spatialEdit?.selectThrough;
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['resourceId'] || changes['resourceName'] || changes['resourceSchema'] || changes['resourceData']) {
      this.blockResource =
        this.resourceId && this.resourceSchema
          ? { id: this.resourceId, name: this.resourceName || '', schema: this.resourceSchema, data: this.resourceData }
          : null;
    }
    if (changes['resourceSchema'] || changes['resourceId'] || changes['disabled']) {
      const kinds = this.resourceId && !this.disabled ? spatialEditKinds(this.resourceSchema) : [];
      const kindsChanged = kinds.map(k => k.kind).join() !== this.spatialKinds.map(k => k.kind).join();
      this.spatialKinds = kinds;
      if (changes['resourceId'] || kindsChanged) {
        this.lastEditKind = null;
        this.setEditKind(null);
      }
    }
    if (changes['resourceData'] && !changes['resourceId']) {
      this.scheduleHandleSync();
    }
  }

  async ngAfterViewInit() {
    this.world = new Gg3dWorld({ visualScene: new ThreeSceneComponent() });
    this.worldReady = this.world.init();
    await this.worldReady;
    if (this.destroyed) {
      return;
    }
    setViewerSky(this.world, this.skyTime, this.isCar);
    const scene = this.world.visualScene.nativeScene!;
    this.groundedSky = new ViewerGroundedSky(this.world);
    this.viewModeController = new ViewModeController(scene, this.ambientLight);
    this.viewModeController.ambientShare = VIEWER_AMBIENT_SHARE[this.skyTime];
    this.viewModeController.onFrameAll = () => this.frameAll();
    scene.add(this.ambientLight);
    const rendererSize$ = new BehaviorSubject<Point2>({ x: 1, y: 1 });
    this.renderer = this.world.addRenderer(
      this.world.visualScene.factory.createPerspectiveCamera({ frustrum: { near: 0.01, far: 10000 } }),
      this.previewCanvas.nativeElement,
      { size: rendererSize$.asObservable(), background: 0xaaaaaa },
    );
    const container = this.previewCanvasContainer.nativeElement;
    this.resizeObserver = new ResizeObserver(() =>
      rendererSize$.next({ x: container.clientWidth, y: container.clientHeight }),
    );
    this.resizeObserver.observe(container);
    rendererSize$.next({ x: container.clientWidth, y: container.clientHeight });
    this.setupSpatialEdit();
    this.setupInput();
    this.world.start();
    // the world stands still while another tab shows: this editor stays, hidden, for the user's return
    this.tabContext?.active$.pipe(takeUntil(this.destroyed$)).subscribe(active => {
      if (!active) {
        this.world.pauseWorld();
      } else if (this.world.isPaused) {
        this.world.resumeWorld();
      }
    });

    this.paths$.pipe(takeUntil(this.destroyed$)).subscribe(paths => this.loadModel(paths));
    // the handles follow the data: an edit, undo / redo, a value typed in a panel; of the file (a kind's handles may
    // be another resource's of it: an NFS6 car's dummies are the bones of its skeleton.o)
    this.changes.change$
      .pipe(
        filter(id => !!this.resourceId && isSameFile(id, this.resourceId)),
        debounceTime(100),
        takeUntil(this.destroyed$),
      )
      .subscribe(() => this.scheduleHandleSync());
  }

  ngOnDestroy(): void {
    this.destroyed = true;
    // a model still loading is not shown
    this.loadToken++;
    this.pendingModel = null;
    clearInterval(this.animationTimer);
    this.resizeObserver?.disconnect();
    this.groundedSky?.dispose();
    this.stopControls();
    this.viewModeController?.dispose();
    this.spatialEdit?.dispose();
    this.orbit?.dispose();
    this.destroyed$.next();
    this.destroyed$.complete();
    // gg-web-engine ticks a world until it is disposed: the world goes with its entities and the view's WebGL context
    // (a page gets about 16), once it is set up
    this.worldReady
      ?.then(() => this.world.dispose())
      .catch(err => console.error('Could not dispose the 3D world', err));
  }

  // Shows a model, or none. The model loaded again (the same OBJ, after an edit) replaces the shown one once it is
  // loaded, keeping the camera and what is hidden
  private async loadModel(paths: [string, string] | null) {
    const token = ++this.loadToken;
    if (!paths) {
      this.replaceEntity(null);
      this.loadedObjPath = null;
      this.cdr.markForCheck();
      return;
    }
    const [objPath, mtlPath] = paths;
    const sameModel = objPath === this.loadedObjPath;
    if (!sameModel) {
      this.controlValues.clear();
    }
    this.loading = true;
    this.cdr.markForCheck();
    try {
      const object = await this.loadObj(objPath, mtlPath);
      if (token !== this.loadToken) {
        return;
      }
      const show = () => {
        if (token === this.loadToken) {
          this.showModel(object, objPath, sameModel);
        }
      };
      if (this.previewing) {
        this.pendingModel = show;
      } else {
        show();
      }
    } catch (err) {
      console.error('Could not load the model', paths, err);
    } finally {
      if (token === this.loadToken) {
        this.loading = false;
        this.cdr.markForCheck();
      }
    }
  }

  private showModel(object: Object3D, objPath: string, sameModel: boolean) {
    this.visibility.setMeshes(object.children, sameModel);
    this.updateAnimationTimer();
    this.onObjectLoaded.next(object);
    this.replaceEntity(object);
    this.loadedObjPath = objPath;
    this.updateModelBounds();
    this.updateGroundedSky(true);
    this.meshVertices = new MeshVertexLookup([object], this.modelSize * VERTEX_MATCH_SHARE);
    this.vertexMeshes.clear();
    this.shownPartsCache = null;
    this.spatialEdit?.refreshVisibility();
    if (!sameModel) {
      this.frameAll(true);
    }
    this.cdr.markForCheck();
  }

  // An OBJ file with its MTL, its textures set up as the model's
  private async loadObj(objPath: string, mtlPath: string): Promise<Object3D> {
    // written again after an edit: the browser must not take its cached copy
    const version = `?v=${Date.now()}`;
    const mtl = await new MTLLoader().loadAsync(mtlPath + version);
    mtl.preload();
    const object = await new OBJLoader().setMaterials(mtl).loadAsync(objPath + version);
    object.traverse((x: any) => {
      if (x instanceof Mesh) {
        for (const m of x.material instanceof Array ? x.material : [x.material]) {
          if (m instanceof MeshBasicMaterial && m.map) {
            m.map.wrapS = ClampToEdgeWrapping;
            m.map.wrapT = ClampToEdgeWrapping;
            setupNfs1Texture(m.map);
            m.map.needsUpdate = true;
          }
          setupMaterialAlphaMode(m, (mtl.materialsInfo as any)[m.name]?.alpha_mode);
        }
      }
    });
    return object;
  }

  /**
   * The meshes of another OBJ file (a car's shared part) loaded with the model's texture setup and added to the model
   * shown: `attach` puts them under its root (a car controller's `addSharedPart`), the outliner and view filters take
   * them as the model's own; not edited. Null when another model was loaded meanwhile
   */
  async addModelFile(
    objPath: string,
    mtlPath: string,
    attach: (meshes: Object3D[]) => void,
  ): Promise<Object3D[] | null> {
    const token = this.loadToken;
    const meshes = [...(await this.loadObj(objPath, mtlPath)).children];
    if (token !== this.loadToken || !this.entity) {
      return null;
    }
    attach(meshes);
    this.visibility.addMeshes(meshes);
    this.updateGroundedSky();
    this.cdr.markForCheck();
    return meshes;
  }

  private replaceEntity(object: Object3D | null) {
    if (this.entity) {
      this.world.removeEntity(this.entity);
      this.entity.dispose();
      this.entity = null;
    }
    if (object) {
      this.entity = new Entity3d<TypeDocOf<ThreeGgWorld>>({ object3D: new ThreeDisplayObjectComponent(object) });
      this.world.addEntity(this.entity);
    } else {
      this.visibility.setMeshes([], false);
      this.updateAnimationTimer();
      this.meshVertices = null;
      this.vertexMeshes.clear();
    }
  }

  // The meshes holding a vertex handle (at its position when the model was loaded, of its part)
  private meshesOf(vertexId: string, position: [number, number, number], part?: string | null): Set<Object3D> {
    let meshes = this.vertexMeshes.get(vertexId);
    if (!meshes) {
      const found = this.meshVertices?.find(new Vector3().fromArray(position)) || [];
      meshes = new Set(found.filter(v => this.isOfPart(v.mesh, part)).map(v => v.mesh));
      this.vertexMeshes.set(vertexId, meshes);
    }
    return meshes;
  }

  // whether a mesh is of a handle's part (any, without the handle's or the host's part)
  private isOfPart(mesh: Object3D, part?: string | null): boolean {
    return part == null || !this.meshPartFunction || this.meshPartFunction(mesh) === part;
  }

  // Whether a handle is in a shown mesh: a vertex in one of the meshes holding it, a polygon in one holding all of its
  // corners. One not found in the meshes (moved since the model was loaded) is shown
  private isHandleShown(item: SpatialHandle, polygon: boolean): boolean {
    if (this.editKind?.see_through) {
      // not of the mesh: of its part (a car part's dummies), shown with any mesh of the part
      return item.part == null || !this.meshPartFunction || this.shownParts().has(item.part);
    }
    const meshes = polygon
      ? (item.corners || [])
          .map((corner, k) => this.meshesOf(item.vertices?.[k] ?? `${item.id}/${k}`, corner, item.part))
          .reduce(
            (common, cornerMeshes) => (common ? new Set([...common].filter(m => cornerMeshes.has(m))) : cornerMeshes),
            null as Set<Object3D> | null,
          ) || new Set<Object3D>()
      : this.meshesOf(item.id, item.position, item.part);
    return !meshes.size || [...meshes].some(isObjectShown);
  }

  // The parts (`meshPartFunction`) of the shown meshes, worked out once per change of what is shown
  private shownParts(): Set<string> {
    if (!this.shownPartsCache) {
      this.shownPartsCache = new Set();
      for (const mesh of this.visibility.meshes) {
        const part = this.meshPartFunction?.(mesh);
        if (part != null && isObjectShown(mesh)) {
          this.shownPartsCache.add(part);
        }
      }
    }
    return this.shownPartsCache;
  }

  // What the outliner shows changed: the handles of hidden meshes go too
  private refreshEditVisibility() {
    this.shownPartsCache = null;
    this.updateGroundedSky();
    if (this.editKind && this.handleChunks) {
      const chunks = this.handleChunks();
      if ((chunks ? JSON.stringify(chunks) : null) !== this.loadedChunks) {
        this.scheduleHandleSync();
      }
    }
    if (this.editKind) {
      this.spatialEdit?.refreshVisibility();
    }
  }

  private get modelObject(): Object3D | null {
    return (this.entity?.object3D?.nativeMesh as Object3D) || null;
  }

  // The box of the shown meshes (all of them when none is shown)
  private modelBox(): Box3 {
    const box = new Box3();
    for (const mesh of this.visibility.displayMeshes) {
      if (mesh.visible) {
        box.expandByObject(mesh);
      }
    }
    if (box.isEmpty()) {
      for (const mesh of this.visibility.meshes) {
        box.expandByObject(mesh);
      }
    }
    return box;
  }

  // the night's ground under the meshes drawn: placed again when they change (another part or level of detail), not
  // while a host animates them (wheels spinning, steering: a wheel's box changes as it turns)
  private updateGroundedSky(force = false) {
    if (!this.groundedSky) {
      return;
    }
    const shown = this.skyTime === 'night' && this.isCar && !!this.entity;
    const drawn = shown ? this.visibility.meshes.filter(isObjectShown) : [];
    const same =
      !!this.groundedMeshes &&
      drawn.length === this.groundedMeshes.length &&
      drawn.every((mesh, i) => mesh === this.groundedMeshes![i]);
    if (same && !force) {
      return;
    }
    this.groundedMeshes = drawn;
    // the lowest vertex of the meshes drawn, exact (not their boxes' corners)
    const box = new Box3();
    for (const mesh of drawn) {
      box.expandByObject(mesh, true);
    }
    this.groundedSky.update(shown, box);
  }

  private updateModelBounds() {
    const box = this.modelBox();
    if (box.isEmpty()) {
      this.modelCentre.set(0, 0, 0);
      this.modelSize = 1;
    } else {
      box.getCenter(this.modelCentre);
      this.modelSize = Math.max(box.getSize(new Vector3()).length(), 0.1);
    }
    if (this.spatialEdit) {
      this.spatialEdit.occlusionTolerance = this.modelSize * OCCLUSION_TOLERANCE_SHARE;
      this.spatialEdit.normalLength = this.modelSize * NORMAL_LENGTH_SHARE;
    }
    if (!this.selection.length && this.orbit) {
      this.orbit.pivot = this.modelCentre.clone();
    }
  }

  // The camera looking at the shown meshes, from where it is (`home`: from the front right, as a model is first shown)
  frameAll(home = false) {
    this.updateModelBounds();
    this.frame(this.modelCentre, this.modelSize, home);
  }

  // The camera looking at the selection
  focusSelection() {
    if (!this.selection.length) {
      return;
    }
    const box = new Box3();
    this.selection.forEach(h => box.expandByPoint(new Vector3().fromArray(h.position)));
    this.frame(box.getCenter(new Vector3()), Math.max(box.getSize(new Vector3()).length(), this.modelSize * 0.15));
  }

  // Puts the camera where a sphere of `size` (diameter) around `centre` fills the view, the orbit's pivot there
  private frame(centre: Vector3, size: number, home = false) {
    if (!this.renderer) {
      return;
    }
    const eye = new Vector3(this.renderer.position.x, this.renderer.position.y, this.renderer.position.z);
    const direction = home ? new Vector3(HOME_DIRECTION.x, HOME_DIRECTION.y, HOME_DIRECTION.z) : eye.sub(centre);
    if (direction.lengthSq() < 1e-9) {
      direction.set(HOME_DIRECTION.x, HOME_DIRECTION.y, HOME_DIRECTION.z);
    }
    // the narrower of the vertical and the horizontal field of view
    const canvas = this.previewCanvas.nativeElement;
    const aspect = canvas.clientHeight ? canvas.clientWidth / canvas.clientHeight : 1;
    const fov = Math.min(CAMERA_FOV, 2 * Math.atan(Math.tan(CAMERA_FOV / 2) * aspect));
    const distance = Math.max((size / 2 / Math.sin(fov / 2)) * 1.05, MIN_CAMERA_DISTANCE * 2);
    const position = centre.clone().addScaledVector(direction.normalize(), distance);
    this.renderer.position = { x: position.x, y: position.y, z: position.z };
    this.renderer.rotation = Qtrn.lookAt(this.renderer.position, centre, Pnt3.Z);
    this.orbit.pivot = centre.clone();
  }

  setViewMode(mode: ViewMode): void {
    this.viewModeController?.setViewMode(mode);
    this.cdr.markForCheck();
  }

  setView(view: Editor3dView) {
    this.view = view;
    this.cdr.markForCheck();
  }

  // outliner

  toggleMesh(mesh: Object3D) {
    this.visibility.toggleMesh(mesh);
    this.refreshEditVisibility();
  }

  showMeshOnly(mesh: Object3D) {
    this.visibility.showMeshOnly(mesh);
    this.refreshEditVisibility();
  }

  toggleGroup(alias: string) {
    this.visibility.toggleGroup(alias);
    this.refreshEditVisibility();
  }

  showGroupOnly(alias: string) {
    this.visibility.showGroupOnly(alias);
    this.refreshEditVisibility();
  }

  toggleAllVisibility() {
    this.visibility.toggleAll();
    this.refreshEditVisibility();
    this.cdr.markForCheck();
  }

  toggleGroupAnimation(alias: string) {
    this.visibility.toggleGroupAnimation(alias);
    this.updateAnimationTimer();
    this.refreshEditVisibility();
    this.cdr.markForCheck();
  }

  pickFilterGroup(index: number, filterIndex: number) {
    this.visibility.filters[filterIndex].opts.checkedIndex = index;
    this.visibility.apply();
    this.updateAnimationTimer();
    this.refreshEditVisibility();
    this.cdr.markForCheck();
  }

  private updateAnimationTimer() {
    const playing = this.visibility.isPlaying;
    if (playing && !this.animationTimer) {
      // ticks only switch visibility of three.js objects (and of the handles drawn on them), no change detection needed
      this.ngZone.runOutsideAngular(() => {
        this.animationTimer = setInterval(() => {
          this.visibility.tick();
          this.refreshEditVisibility();
        }, 1000 / ANIMATION_FPS);
      });
    } else if (!playing && this.animationTimer) {
      clearInterval(this.animationTimer);
      this.animationTimer = null;
    }
  }

  // preview controls

  toHex(value: number): string {
    return '#' + (value & 0xffffff).toString(16).padStart(6, '0');
  }

  onColorChange(control: { value: number; change: (value: number) => void }, raw: string | null) {
    if (!raw) return;
    let color = parseColorInputValue(raw);
    if (!color) return;
    // remove alpha
    color = color >>> 8;
    this.controlChanged(control, color);
  }

  // Whether a drop-down control's value is one of its options (else the value is shown apart, above them)
  selectHasValue(control: { value: any; options?: string[] }): boolean {
    return !!control.options?.includes(control.value);
  }

  // A preview control set: it may show other meshes (a car controller's level of detail, parts, style), whose handles
  // the edit mode then shows
  controlChanged(control: { value: any; change: (value: any) => void }, value: any) {
    control.value = value;
    control.change(value);
    this.controlValues.set(this._customControls, control, value);
    this.controlsApplied();
  }

  // A button: it may change the other controls of its section (a car's repair, a hit); the host's controls built again
  // in its click (given before the next task) show them, not the values set before
  controlClicked(control: EditorControl & { click: () => void }) {
    this.clickedGroup = this._customControls.find(g => g.controls.includes(control))?.title ?? null;
    control.click();
    setTimeout(() => (this.clickedGroup = null));
    this.controlsApplied();
  }

  // The preview controls changed the model: the outliner lists what it draws now, the edit mode its handles
  private controlsApplied() {
    this.visibility.refreshListing();
    this.refreshEditVisibility();
  }

  // the sliders playing (`playStep`) and their timer
  playingControls = new Set<EditorControl>();
  private controlsTimer: any = null;

  togglePlayControl(control: EditorControl) {
    if (this.playingControls.has(control)) {
      this.playingControls.delete(control);
    } else {
      this.playingControls.add(control);
    }
    if (this.playingControls.size && !this.controlsTimer) {
      this.controlsTimer = setInterval(() => {
        for (const c of this.playingControls) {
          if (c.type === 'slider' && c.playStep) {
            const next = c.value + c.playStep;
            this.controlChanged(c, next > c.maxValue + 1e-9 ? c.minValue : next);
          }
        }
        this.cdr.markForCheck();
      }, 1000 / ANIMATION_FPS);
    } else if (!this.playingControls.size) {
      this.stopControls();
    }
  }

  private stopControls() {
    clearInterval(this.controlsTimer);
    this.controlsTimer = null;
    this.playingControls.clear();
  }

  // editing

  setEditKind(kind: SpatialEditKind | null) {
    if (kind === this.editKind) {
      return;
    }
    if (kind) {
      this.lastEditKind = kind;
    }
    // first: a drag it drops is drawn back by the preview of the kind it was of
    this.spatialEdit?.setKind(kind);
    this.editKind = kind;
    this.spatialEdit?.setPolygons([]);
    if (this.orbit) {
      // in the view mode the left button has nothing to select
      this.orbit.orbitWithLeftButton = !kind;
    }
    this.scheduleHandleSync();
    this.cdr.markForCheck();
  }

  toggleSelectThrough() {
    if (this.spatialEdit) {
      this.spatialEdit.selectThrough = !this.spatialEdit.selectThrough;
      this.cdr.markForCheck();
    }
  }

  get showNormals(): boolean {
    return !!this.spatialEdit?.showNormals;
  }

  toggleShowNormals() {
    if (this.spatialEdit) {
      this.spatialEdit.showNormals = !this.spatialEdit.showNormals;
      this.cdr.markForCheck();
    }
  }

  get statusHints(): string[] {
    const camera = this.editKind
      ? ['Right drag: orbit', 'Shift + right drag: pan', 'Wheel: zoom']
      : ['Drag: orbit', 'Shift + drag: pan', 'Wheel: zoom', 'Home: frame all'];
    if (!this.editKind) {
      return this.spatialKinds.length ? ['Tab: edit', ...camera] : camera;
    }
    if (!this.selection.length) {
      return [`Click: select a ${this.selectNoun}`, 'Drag: box (Shift adds, Ctrl removes)', 'A: all', ...camera];
    }
    return ['G: move', 'R: rotate', 'F: frame', 'Esc: deselect', ...camera];
  }

  // what a click in the active edit mode selects
  get selectNoun(): string {
    return this.editKind ? handleNoun(this.editKind, 1) : '';
  }

  get selectionSummary(): string {
    if (!this.editKind || !this.selection.length) {
      return '';
    }
    // the moved handles (the vertices of the polygons)
    const moved = this.spatialKinds.find(k => k.kind === movedKind(this.editKind!)) ?? this.editKind;
    const vertices = `${this.selection.length} ${handleNoun(moved, this.selection.length)}`;
    if (!this.polygonMode) {
      return vertices;
    }
    const count = this.polygonSelection.length;
    return `${count} ${count === 1 ? 'polygon' : 'polygons'}, ${vertices}`;
  }

  private scheduleHandleSync() {
    this.handleSync = this.handleSync.then(() => this.syncHandles()).catch(err => console.error(err));
  }

  // The handles of the active kind (the vertices of a kind of polygons) and the polygons drawn over the model
  private async syncHandles() {
    const kind = this.editKind;
    const resourceId = this.resourceId;
    if (!this.spatialEdit) {
      return;
    }
    if (!kind || !resourceId) {
      this.updateSelectionDetail();
      return;
    }
    const moved = movedKind(kind);
    const polygonKind = this.spatialKinds.find(k => k.polygons_of === moved);
    // the backend has the edits made so far
    await this.changes.settled();
    const chunks = this.handleChunks?.() ?? null;
    this.loadedChunks = chunks ? JSON.stringify(chunks) : null;
    const [handles, polygons] = await Promise.all([
      this.mainService.api.spatialHandles(resourceId, moved, chunks),
      polygonKind ? this.mainService.api.spatialHandles(resourceId, polygonKind.kind, chunks) : Promise.resolve([]),
    ]);
    if (kind !== this.editKind || resourceId !== this.resourceId || this.spatialEdit.isDragging) {
      return;
    }
    this.spatialEdit.setHandles(handles);
    this.spatialEdit.setPolygons(polygons);
    this.hasNormals = !!kind.normals && handles.some(h => !!h.normal);
    this.updateSelectionDetail();
    this.cdr.markForCheck();
  }

  // The fields of the selected handle (one polygon, or one vertex) for a host without its own selection properties
  private updateSelectionDetail() {
    const handle = this.polygonMode
      ? this.polygonSelection.length === 1
        ? this.polygonSelection[0]
        : null
      : this.selection.length === 1
        ? this.selection[0]
        : null;
    const resourceId = this.resourceId;
    const resourceData = this.resourceData;
    if (this.customSelectionProperties || !handle?.data_path || !resourceId || !resourceData) {
      this.selectionDetail = null;
      return;
    }
    // the lazy parts on its path loaded first (the position markers chunk of an NFS HP2 PS2 car); a handle selected
    // since then shows its own fields
    const current = () => handle === (this.polygonMode ? this.polygonSelection[0] : this.selection[0]);
    ensureDataPath(this.mainService, resourceId, resourceData, handle.data_path).then(
      () => {
        if (current()) {
          this.selectionDetail = handleResource(resourceId, resourceData, this.resourceSchema, handle);
          this.cdr.markForCheck();
        }
      },
      err => {
        console.warn('Could not load the fields of', handle.data_path, err);
        // its fields stay hidden: an empty section is not shown
        if (current()) {
          this.selectionDetail = null;
          this.cdr.markForCheck();
        }
      },
    );
  }

  private setupSpatialEdit() {
    const canvas = this.previewCanvas.nativeElement;
    const camera = (this.renderer.camera as any).nativeCamera as Camera;
    const spatialEdit = new SpatialEditController(
      this.world.visualScene.nativeScene!,
      camera,
      canvas,
      this.spatialEditHost(),
    );
    this.spatialEdit = spatialEdit;
    spatialEdit.setKind(this.editKind);
    this.orbit = new SelectionOrbit(this.renderer, canvas, () => spatialEdit.pointerCaptured$.value);
    this.orbit.enabled = true;
    this.orbit.minDistance = MIN_CAMERA_DISTANCE;
    this.orbit.orbitWithLeftButton = !this.editKind;
    this.orbit.pivot = this.modelCentre.clone();
    spatialEdit.selection$.pipe(takeUntil(this.destroyed$)).subscribe(selection => {
      this.selection = selection;
      // also after a move: the camera turns around where the selection is now
      this.orbit.pivot = selection.length ? spatialEdit.pivotPosition : this.modelCentre.clone();
      this.updateSelectionDetail();
      this.cdr.markForCheck();
    });
    spatialEdit.polygonSelection$.pipe(takeUntil(this.destroyed$)).subscribe(polygons => {
      this.polygonSelection = polygons;
      this.polygonSelectionChange.emit(polygons);
      this.updateSelectionDetail();
      this.cdr.markForCheck();
    });
  }

  private spatialEditHost(): SpatialEditHost {
    return {
      occluders: () => (this.modelObject ? [this.modelObject] : []),
      isShown: (item, polygon) => this.isHandleShown(item, polygon),
      previewStart: handles => {
        this.previewing = true;
        this.previewVertices.clear();
        const lookup = this.meshVertices;
        if (!lookup || !this.editKind?.deforms_mesh) {
          return;
        }
        for (const handle of handles) {
          this.previewVertices.set(
            handle.id,
            lookup.find(new Vector3().fromArray(handle.position)).filter(v => this.isOfPart(v.mesh, handle.part)),
          );
        }
      },
      preview: moves => {
        const meshes = new Set<Mesh>();
        for (const { handle, position } of moves) {
          moveMeshVertices(this.previewVertices.get(handle.id) || [], position, meshes);
        }
        meshes.forEach(mesh => mesh.geometry.computeBoundingSphere());
        if (this.editKind) {
          this.handlesPreview.emit({
            kind: movedKind(this.editKind),
            moves: moves.map(({ handle, position }) => ({ id: handle.id, position: position.toArray() })),
          });
        }
      },
      previewEnd: () => {
        // the moved vertices stay where the preview left them until the model is loaded again
        for (const refs of this.previewVertices.values()) {
          this.meshVertices?.update(refs);
        }
        this.previewVertices.clear();
        this.previewing = false;
        const pending = this.pendingModel;
        this.pendingModel = null;
        pending?.();
      },
      commit: async moves => {
        const kind = this.editKind;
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

  // Mouse and keyboard: the context menu stays off the canvas (the right button turns the camera), the keys act while
  // the pointer is over the editor and no input has the focus
  private setupInput() {
    const host = this.elementRef.nativeElement as HTMLElement;
    const canvas = this.previewCanvas.nativeElement;
    canvas.addEventListener('contextmenu', e => e.preventDefault());
    host.addEventListener('pointerenter', () => (this.pointerOver = true));
    host.addEventListener('pointerleave', () => (this.pointerOver = false));
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (
        // the editor of a hidden tab (the pointer still over its place after "Edit texture" opened another tab)
        (this.tabContext && !this.tabContext.active$.value) ||
        !this.pointerOver ||
        this.view !== '3d' ||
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
    window.addEventListener('keydown', onKeyDown);
    this.destroyed$.subscribe(() => window.removeEventListener('keydown', onKeyDown));
  }

  // Handles a key, false when it is not one of the editor's. Letters by their place on the keyboard (`code`): the same
  // keys with any layout, and with Alt (macOS types other characters with it)
  private onKey(e: KeyboardEvent): boolean {
    const key = e.code.startsWith('Key') ? e.code.substring(3).toLowerCase() : e.key.toLowerCase();
    const edit = this.spatialEdit;
    if (e.altKey) {
      if (key === 'a' && this.editKind) {
        edit?.select([]);
      } else if (key === 'z' && this.editKind) {
        this.toggleSelectThrough();
      } else {
        return false;
      }
      this.cdr.markForCheck();
      return true;
    }
    const modeIndex = MODE_KEYS.indexOf(e.key);
    if (e.key === 'Tab' && this.spatialKinds.length) {
      this.setEditKind(this.editKind ? null : this.lastEditKind || this.spatialKinds[0]);
    } else if (modeIndex >= 0 && modeIndex < this.spatialKinds.length) {
      this.setEditKind(this.spatialKinds[modeIndex]);
    } else if (e.key === 'Home') {
      this.frameAll();
    } else if (key === 'n') {
      this.shell?.toggleSidebar();
    } else if (key === 'f' && this.selection.length) {
      this.focusSelection();
    } else if (!this.editKind || !edit) {
      return false;
    } else if (key === 'g') {
      edit.setGizmoMode('translate');
    } else if (key === 'r') {
      edit.setGizmoMode('rotate');
    } else if (key === 'a') {
      edit.selectAll();
    } else if (key === 'm' && this.selection.length > 1 && !this.polygonMode) {
      // the selection panel's "To centre"
      edit.moveSelectionToCentre().then();
    } else if (e.key === 'Escape') {
      edit.select([]);
    } else {
      return false;
    }
    this.cdr.markForCheck();
    return true;
  }
}
