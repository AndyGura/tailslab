import { BehaviorSubject } from 'rxjs';
import {
  BufferAttribute,
  BufferGeometry,
  Camera,
  CanvasTexture,
  Color,
  DoubleSide,
  Intersection,
  LineBasicMaterial,
  LineSegments,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  PerspectiveCamera,
  Points,
  PointsMaterial,
  Quaternion,
  Raycaster,
  Scene,
  Vector2,
  Vector3,
} from 'three';
import { TransformControls } from 'three/examples/jsm/controls/TransformControls.js';
import { handleNormals, SpatialEditKind, SpatialHandle } from './spatial-edit.types';
import { ICON_SIZE, iconTexture } from './spatial-icons';
import { OVERLAY_HANDLES_RENDER_ORDER, OVERLAY_OUTLINES_RENDER_ORDER } from './overlay-render-order';
import { VIEW_MODE_IGNORE } from '../model-editor/view-mode-toolbar/view-mode.controller';

export type GizmoMode = 'translate' | 'rotate';

// How far the stored transforms are from the ones asked for (the largest of the selection): the file holds positions
// and angles with less precision (fixed point, 8-bit angles), clamps them to its ranges, a block may re-anchor a thing
// elsewhere
export interface SpatialSnap {
  // meters (export space units)
  distance: number;
  // radians
  angle: number;
}

// A handle's new transform
export interface SpatialMove {
  handle: SpatialHandle;
  position: Vector3;
  // null for a handle without rotation
  rotation: Quaternion | null;
}

// What the viewer hosting the editor provides
export interface SpatialEditHost {
  // objects drawing a handle (kinds with `pick_entities`): clicking them selects the handle
  handleObjects?(handle: SpatialHandle): Object3D[];
  // the id of the handle drawn where a ray hit the occluders (kinds with `pick_entities` whose objects are no objects
  // of their own: instances of an instanced mesh), null for none
  handleAt?(hit: Intersection): string | null;
  // objects hiding handles behind them (terrain, the model): a handle behind them is not picked. A polygon is picked
  // only where they draw it
  occluders?(): Object3D[];
  // whether a handle (a polygon) is shown: one in a hidden mesh has no marker (outline), is not picked nor selected.
  // All are shown without it; `refreshVisibility` after the answer changed
  isShown?(item: SpatialHandle, polygon: boolean): boolean;
  // a drag of the selected handles starts / moves them (a preview: the data does not have it yet) / ends
  previewStart?(handles: SpatialHandle[]): void;
  preview?(moves: SpatialMove[]): void;
  previewEnd?(): void;
  // writes the moves to the data as one change, resolves with the handles as stored (in the order of `moves`), null
  // when it failed
  commit(moves: SpatialMove[]): Promise<SpatialHandle[] | null>;
}

const MARKER_COLOR = 0x4fc3f7;
const HOVER_COLOR = 0xffeb3b;
const SELECTED_COLOR = 0xff9800;
// light: the textures of the games are mostly dark
const POLYGON_EDGE_COLOR = 0xc8ecff;
const NORMAL_COLOR = 0xb388ff;
// polygon outlines are drawn this share of their distance closer to the camera
const LINE_DEPTH_BIAS = 0.002;
// pick radius around a handle marker, in CSS pixels
const PICK_RADIUS = 10;
// a handle this far behind the first occluder hit still counts as visible (it lies on the occluder's surface)
const OCCLUSION_TOLERANCE = 0.75;
// a press moving less than this (CSS pixels) before it is released is a click
const CLICK_DISTANCE = 4;

function markerTexture(): CanvasTexture {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 32;
  const ctx = canvas.getContext('2d')!;
  ctx.beginPath();
  ctx.arc(16, 16, 12, 0, Math.PI * 2);
  ctx.fillStyle = '#ffffff';
  ctx.fill();
  ctx.lineWidth = 4;
  ctx.strokeStyle = '#000000';
  ctx.stroke();
  return new CanvasTexture(canvas);
}

function isShown(object: Object3D): boolean {
  for (let o: Object3D | null = object; o; o = o.parent) {
    if (!o.visible) return false;
  }
  return true;
}

function handlePosition(handle: SpatialHandle): Vector3 {
  return new Vector3().fromArray(handle.position);
}

function handleRotation(handle: SpatialHandle): Quaternion {
  return new Quaternion().fromArray(handle.rotation || [0, 0, 0, 1]);
}

// The edges of a polygon (its corners) as line segments, written in `positions` from `start`
function writeOutline(positions: Float32Array, start: number, corners: Vector3[]) {
  corners.forEach((corner, k) => {
    corner.toArray(positions, start + k * 6);
    corners[(k + 1) % corners.length].toArray(positions, start + k * 6 + 3);
  });
}

// The edges of polygons (corner lists, null: not drawn) as line segments; `starts` gets where each polygon's edges
// start in the positions, -1 for one not drawn
function outlineGeometry(polygons: (Vector3[] | null)[], starts?: Int32Array): BufferGeometry {
  let length = 0;
  for (const corners of polygons) {
    length += corners ? corners.length * 6 : 0;
  }
  const positions = new Float32Array(length);
  let at = 0;
  polygons.forEach((corners, i) => {
    if (starts) {
      starts[i] = corners ? at : -1;
    }
    if (corners) {
      writeOutline(positions, at, corners);
      at += corners.length * 6;
    }
  });
  return new BufferGeometry().setAttribute('position', new BufferAttribute(positions, 3));
}

// Lines from the handles at `positionOf` along their normals, `length` long; `starts` gets where each handle's lines
// start in the positions
function normalLinesGeometry(
  handles: SpatialHandle[],
  positionOf: (handle: SpatialHandle) => Vector3,
  length: number,
  starts?: Map<string, number>,
): BufferGeometry {
  const positions: number[] = [];
  for (const handle of handles) {
    starts?.set(handle.id, positions.length);
    const start = positionOf(handle);
    for (const normal of handleNormals(handle)) {
      const end = new Vector3().fromArray(normal).multiplyScalar(length).add(start);
      positions.push(...start.toArray(), ...end.toArray());
    }
  }
  return new BufferGeometry().setAttribute('position', new BufferAttribute(new Float32Array(positions), 3));
}

function sameFlags(a: boolean[] | null, b: boolean[]): boolean {
  return !!a && a.length === b.length && a.every((x, i) => x === b[i]);
}

// Polygons (corner lists, counter-clockwise from their front) as triangle fans
function fillGeometry(polygons: Vector3[][]): BufferGeometry {
  const positions: number[] = [];
  for (const corners of polygons) {
    for (let k = 1; k < corners.length - 1; k++) {
      positions.push(...corners[0].toArray(), ...corners[k].toArray(), ...corners[k + 1].toArray());
    }
  }
  return new BufferGeometry().setAttribute('position', new BufferAttribute(new Float32Array(positions), 3));
}

// Lines over a model. Hidden by what is in front of them, they are drawn a bit closer to the camera than the faces
// they lie on (else they would stipple): by `depthBias` x the distance
function overlayLines(color: number, depthTest: boolean, opacity: number, camera: Camera): LineSegments {
  const material = new LineBasicMaterial({ color, depthTest, transparent: opacity < 1 || !depthTest, opacity });
  const near = (camera as PerspectiveCamera).near || 0.1;
  // a clip space z offset of 2 * near * share moves a point at any distance d by about share * d (perspective depth)
  const depthBias = 2 * near * LINE_DEPTH_BIAS;
  material.onBeforeCompile = shader => {
    shader.vertexShader = shader.vertexShader.replace(
      '#include <project_vertex>',
      `#include <project_vertex>\n\tgl_Position.z -= ${depthBias.toExponential()};`,
    );
  };
  const lines = new LineSegments(new BufferGeometry(), material);
  lines.frustumCulled = false;
  lines.renderOrder = depthTest ? 1 : OVERLAY_OUTLINES_RENDER_ORDER;
  return lines;
}

/**
 * Moves the handles of one spatial edit kind (library/spatial_edit.py) in a three.js scene: a marker per handle, a
 * click selects one (the nearest marker on screen that is not behind the occluders, or an object drawing a handle), a
 * drag on empty space selects the visible ones in a box; with Shift both add to the selection (a click on a selected
 * one removes it), with Ctrl / Cmd they remove from it. Alt + drag is left to the camera. A gizmo with the axes the kind
 * declares sits at the centre of the selection: moving it moves every selected handle by as much, rotating it turns
 * them around it, each one with it. A drag is previewed by the host; when it ends the host commits the moves of all
 * of them as one change and the selection jumps to the transforms the data holds. The viewer's camera must not take
 * left clicks while editing, and must hold still while `pointerCaptured$`.
 *
 * Polygons (handles of a kind with `polygons_of`, `setPolygons`) are drawn as outlines over the model while any kind is
 * active. While their kind is active, clicks and boxes pick polygons instead of markers (a polygon where the occluders
 * draw it, a box takes the polygons whose centre is in it): `polygonSelection$` holds them, `selection$` their
 * vertices (the handles, of the `polygons_of` kind), which are what moves.
 */
export class SpatialEditController {
  // the selected handles, the last selected one last
  readonly selection$ = new BehaviorSubject<SpatialHandle[]>([]);
  // the selected polygons while a kind of polygons is active (`selection$` holds their vertices)
  readonly polygonSelection$ = new BehaviorSubject<SpatialHandle[]>([]);
  // of the last move of the selection, null when it landed where it was asked to
  readonly snap$ = new BehaviorSubject<SpatialSnap | null>(null);
  readonly committing$ = new BehaviorSubject<boolean>(false);
  // the pointer is on a gizmo axis, drags it or draws a selection box: a camera dragged with the same button must
  // hold still
  readonly pointerCaptured$ = new BehaviorSubject<boolean>(false);
  readonly gizmoMode$ = new BehaviorSubject<GizmoMode>('translate');
  // a handle (or polygon) this far behind the first occluder hit still counts as visible, in export space units
  occlusionTolerance = OCCLUSION_TOLERANCE;
  // length of the normal lines (`showNormals`), export space units
  normalLength = 0.05;

  private kind: SpatialEditKind | null = null;
  private handles: SpatialHandle[] = [];
  private readonly handleIndex = new Map<string, number>();
  private polygons: SpatialHandle[] = [];
  private readonly polygonIndex = new Map<string, number>();
  // triangle of the pick mesh -> index in `polygons`
  private pickTriangles: number[] = [];
  // vertex positions of a move being previewed, by handle id: the polygon overlays follow them
  private previewPositions: Map<string, Vector3> | null = null;
  // whether the host shows each handle and each polygon (`isShown`), worked out again once they or what the host shows
  // change, null: not yet
  private handlesShown: boolean[] | null = null;
  private polygonsShown: boolean[] | null = null;
  // a drag's step writes the edges of the polygons of the moved vertices only, and their normal lines: where each
  // polygon's edges start in the outlines (-1: not drawn), the polygons of each vertex handle (null: not yet), where
  // each shown handle's normal lines start
  private outlineStarts = new Int32Array(0);
  private vertexPolygons: Map<string, number[]> | null = null;
  private readonly normalStarts = new Map<string, number>();
  // picks ignore the occluders and markers show through them: `selectThrough`, or a `see_through` kind
  private through = false;
  private throughSelected = false;
  // lines along the vertices' normals
  private normalsShown = false;
  // objects drawing handles -> handle
  private readonly pickObjects = new Map<Object3D, SpatialHandle>();
  private readonly texture = markerTexture();
  private readonly markers: Points;
  private readonly hoverMarker: Points;
  private readonly selectedMarkers: Points;
  // invisible faces of the polygons for picking them, their outlines, the hovered and the selected ones
  private readonly pickMesh: Mesh;
  private readonly outlines: LineSegments;
  private readonly hoverOutline: LineSegments;
  private readonly selectedOutlines: LineSegments;
  private readonly selectedFill: Mesh;
  // the normals of the shown vertices, of the selected ones
  private readonly normalLines: LineSegments;
  private readonly selectedNormalLines: LineSegments;
  // the gizmo's object: at the centre of the selection, turned like the handle when one is selected
  private readonly pivot = new Object3D();
  private readonly gizmo: TransformControls;
  private readonly raycaster = new Raycaster();
  private readonly box: HTMLDivElement;
  private pointerDownAt: Vector2 | null = null;
  // what a press on empty space does: a click picks, a drag draws a box
  private selectMode: 'replace' | 'add' | 'remove' = 'replace';
  private boxSelecting = false;
  private hoverFrame: number | null = null;
  private dragging = false;
  // the move being made: the pivot and handles it started from, the kind they are of
  private moveStart: {
    position: Vector3;
    rotation: Quaternion;
    handles: SpatialHandle[];
    kind: SpatialEditKind | null;
  } | null = null;
  private readonly listeners: [EventTarget, string, (e: any) => void][] = [];

  constructor(
    private readonly scene: Scene,
    private readonly camera: Camera,
    private readonly canvas: HTMLCanvasElement,
    private readonly host: SpatialEditHost,
  ) {
    this.markers = this.createPoints(7, MARKER_COLOR, true);
    this.hoverMarker = this.createPoints(12, HOVER_COLOR, false);
    this.selectedMarkers = this.createPoints(13, SELECTED_COLOR, false);
    this.pickMesh = new Mesh(new BufferGeometry(), new MeshBasicMaterial({ visible: false }));
    this.outlines = overlayLines(POLYGON_EDGE_COLOR, true, 0.6, camera);
    this.hoverOutline = overlayLines(HOVER_COLOR, false, 1, camera);
    this.selectedOutlines = overlayLines(SELECTED_COLOR, true, 1, camera);
    this.normalLines = overlayLines(NORMAL_COLOR, true, 0.8, camera);
    this.selectedNormalLines = overlayLines(SELECTED_COLOR, true, 1, camera);
    // over the faces it covers (pulled towards the camera), hidden by the ones in front of it; both sides: a polygon
    // drawn from both sides has corners in no particular order
    this.selectedFill = new Mesh(
      new BufferGeometry(),
      new MeshBasicMaterial({
        color: SELECTED_COLOR,
        transparent: true,
        opacity: 0.35,
        depthWrite: false,
        side: DoubleSide,
        polygonOffset: true,
        polygonOffsetFactor: -2,
        polygonOffsetUnits: -2,
      }),
    );
    this.selectedFill.renderOrder = 2;
    for (const mesh of [this.pickMesh, this.selectedFill]) {
      mesh.frustumCulled = false;
    }
    this.gizmo = new TransformControls(camera, canvas);
    this.gizmo.setSpace('world');
    this.gizmo.addEventListener('dragging-changed', (e: any) => (e.value ? this.onDragStart() : this.onDragEnd()));
    this.gizmo.addEventListener('objectChange', () => this.onDragMove());
    this.gizmo.addEventListener('axis-changed', () => this.updatePointerCaptured());
    this.gizmo.addEventListener('dragging-changed', () => this.updatePointerCaptured());
    // overlays: the view modes (wireframe, edges...) must not change them, an edge line on a picking mesh of the gizmo
    // would be what a ray hits, and an axis without a name moves nothing
    for (const overlay of this.overlays) {
      overlay.userData[VIEW_MODE_IGNORE] = true;
    }
    scene.add(...this.overlays);
    this.box = document.createElement('div');
    Object.assign(this.box.style, {
      position: 'absolute',
      display: 'none',
      border: '1px dashed #ff9800',
      background: 'rgba(255, 152, 0, 0.12)',
      pointerEvents: 'none',
    });
    canvas.parentElement?.appendChild(this.box);
    this.listen(canvas, 'pointerdown', (e: PointerEvent) => this.onPointerDown(e));
    this.listen(window, 'pointerup', (e: PointerEvent) => this.onPointerUp(e));
    this.listen(window, 'pointermove', (e: PointerEvent) => this.onPointerMove(e));
    this.listen(canvas, 'pointerleave', () => this.setHover(null));
    this.updateGizmo();
    this.updateOverlays();
  }

  get activeKind(): SpatialEditKind | null {
    return this.kind;
  }

  get isDragging(): boolean {
    return this.dragging;
  }

  // clicks and boxes pick polygons
  get polygonMode(): boolean {
    return !!this.kind?.polygons_of;
  }

  // the centre of the selection
  get pivotPosition(): Vector3 {
    return this.pivot.position.clone();
  }

  // Picks take handles and polygons behind the occluders too, markers show through them
  get selectThrough(): boolean {
    return this.throughSelected;
  }

  set selectThrough(value: boolean) {
    this.throughSelected = value;
    this.updateThrough();
  }

  // icons show through too: the points they mark are inside things (a lamp's bulb) or in the air (a sound source)
  private updateThrough() {
    const value = this.throughSelected || !!this.kind?.see_through || !!this.kind?.icon;
    this.through = value;
    const material = this.markers.material as PointsMaterial;
    material.depthTest = !value;
    material.transparent = value;
    this.markers.renderOrder = value ? OVERLAY_HANDLES_RENDER_ORDER : 0;
  }

  // Lines along the normals of the shown vertices (handles with `normal`, of a kind with `normals`), `normalLength`
  // long, the selected ones' in the selection colour
  get showNormals(): boolean {
    return this.normalsShown;
  }

  set showNormals(value: boolean) {
    this.normalsShown = value;
    this.updateNormals();
  }

  // null: editing off, nothing shown
  setKind(kind: SpatialEditKind | null) {
    if (this.dragging) {
      // the drag is dropped: its moves are of the handles of the kind it started with, never written as the new
      // kind's (the end of the gizmo's drag finds no move to commit); the host, still on that kind, draws them back
      // where the data has them
      const start = this.moveStart;
      this.gizmo.detach();
      this.dragging = false;
      this.moveStart = null;
      this.previewPositions = null;
      this.host.preview?.(
        (start?.handles || []).map(handle => ({
          handle,
          position: handlePosition(handle),
          rotation: handle.rotation ? handleRotation(handle) : null,
        })),
      );
      this.host.previewEnd?.();
    }
    this.kind = kind;
    this.handlesShown = this.polygonsShown = null;
    this.updateThrough();
    this.updateMarkerStyle();
    this.select([]);
    this.setHandles([]);
    if (kind && !kind.rotate_axes && this.gizmoMode$.value === 'rotate') {
      this.gizmoMode$.next('translate');
    }
    if (kind && !kind.translate_axes && kind.rotate_axes) {
      this.gizmoMode$.next('rotate');
    }
    this.updateGizmo();
    this.updateOverlays();
  }

  // Handles of the current kind (of the loaded chunks; of the `polygons_of` kind while a kind of polygons is active).
  // Selected handles stay selected, with the handle of the same id
  setHandles(handles: SpatialHandle[]) {
    this.handles = handles;
    this.handlesShown = null;
    this.handleIndex.clear();
    handles.forEach((h, i) => this.handleIndex.set(h.id, i));
    this.refreshPickObjects();
    this.updateMarkers();
    this.setHover(null);
    if (!this.dragging) {
      const selection = this.selection$.value;
      const fresh = selection.map(h => this.handleById(h.id) || h);
      if (fresh.some((h, i) => h !== selection[i])) {
        // moved by something else (undo, a value typed in a panel): the snap of the last move is gone
        if (fresh.some((h, i) => h.position.some((v, j) => v !== selection[i].position[j]))) {
          this.snap$.next(null);
        }
        this.applySelection(fresh);
      }
    }
    this.updateOverlays();
  }

  // Polygons drawn over the model (handles of a kind with `polygons_of`, whose `vertices` are ids of the handles), [] for
  // none. Selected polygons stay selected, with the polygon of the same id
  setPolygons(polygons: SpatialHandle[]) {
    this.polygons = polygons;
    this.polygonsShown = null;
    this.vertexPolygons = null;
    this.polygonIndex.clear();
    polygons.forEach((p, i) => this.polygonIndex.set(p.id, i));
    this.setHover(null);
    const selection = this.polygonSelection$.value;
    if (selection.length && !this.dragging) {
      const fresh = selection.map(p => this.polygonById(p.id)).filter((p): p is SpatialHandle => !!p);
      if (fresh.length !== selection.length || fresh.some((p, i) => p !== selection[i])) {
        this.applySelection(this.polygonMode ? this.verticesOf(fresh) : this.selection$.value, fresh);
      }
    }
    this.updateOverlays();
  }

  // The objects drawing handles changed (chunks reloaded) while the handles did not
  refreshPickObjects() {
    this.pickObjects.clear();
    if (!this.kind?.pick_entities || !this.host.handleObjects) {
      return;
    }
    for (const handle of this.handles) {
      if (handle.match) {
        for (const object of this.host.handleObjects(handle)) {
          this.pickObjects.set(object, handle);
        }
      }
    }
  }

  // Replaces the selection: handles, or polygons while a kind of polygons is active
  select(items: SpatialHandle[]) {
    if (this.dragging) {
      return;
    }
    const handles = this.polygonMode ? this.verticesOf(items) : items;
    const ids = (hs: SpatialHandle[]) => hs.map(h => h.id).join('|');
    if (ids(handles) !== ids(this.selection$.value)) {
      this.snap$.next(null);
    }
    this.applySelection(handles, this.polygonMode ? items : []);
  }

  // Adds the handle (polygon) to the selection, or removes it if it is selected
  toggle(item: SpatialHandle) {
    const selection = this.itemSelection;
    this.select(selection.some(h => h.id === item.id) ? selection.filter(h => h.id !== item.id) : [...selection, item]);
  }

  selectById(...ids: string[]) {
    this.select(ids.map(id => this.itemById(id)).filter((h): h is SpatialHandle => !!h));
  }

  // Every shown handle (polygon) of the active kind
  selectAll() {
    this.select(this.items.filter(item => this.isShown(item)));
  }

  // The host's `isShown` changed (meshes hidden or shown): markers and outlines of the shown ones only, the hidden ones
  // leave the selection
  refreshVisibility() {
    const [handlesBefore, polygonsBefore] = [this.handlesShown, this.polygonsShown];
    this.handlesShown = this.polygonsShown = null;
    if (sameFlags(handlesBefore, this.handleFlags()) && sameFlags(polygonsBefore, this.polygonFlags())) {
      // nothing else shown or hidden (an animation's frame of the same meshes)
      return;
    }
    const selection = this.itemSelection;
    const shown = selection.filter(item => this.isShown(item));
    if (shown.length !== selection.length) {
      this.select(shown);
    }
    this.updateMarkers();
    this.setHover(null);
    this.updateOverlays();
  }

  // a marker for each shown handle
  private updateMarkers() {
    this.setMarkers(
      this.markers,
      this.shownHandles().map(h => h.position),
    );
  }

  private handleFlags(): boolean[] {
    return (this.handlesShown ??= this.handles.map(h => this.isShown(h, false)));
  }

  private polygonFlags(): boolean[] {
    return (this.polygonsShown ??= this.polygons.map(p => this.isShown(p, true)));
  }

  private shownHandles(): SpatialHandle[] {
    const flags = this.handleFlags();
    return this.handles.filter((_, i) => flags[i]);
  }

  // the polygons with a corner at each vertex handle
  private polygonsOfVertices(): Map<string, number[]> {
    if (!this.vertexPolygons) {
      const map = new Map<string, number[]>();
      this.polygons.forEach((polygon, i) => {
        for (const id of polygon.vertices ?? []) {
          const list = map.get(id);
          if (list) {
            list.push(i);
          } else {
            map.set(id, [i]);
          }
        }
      });
      this.vertexPolygons = map;
    }
    return this.vertexPolygons;
  }

  setGizmoMode(mode: GizmoMode) {
    const axes = mode === 'rotate' ? this.kind?.rotate_axes : this.kind?.translate_axes;
    if (!axes || this.dragging) {
      return;
    }
    this.gizmoMode$.next(mode);
    this.updateGizmo();
  }

  // A move typed in (or any move not made with the gizmo): the pivot to `position` (the selection moves with it) and,
  // for one selected handle, to `rotation`
  async moveSelection(position: Vector3, rotation: Quaternion | null) {
    if (!this.selection$.value.length || this.dragging || this.committing$.value) {
      return;
    }
    this.startMove();
    this.pivot.position.copy(position);
    if (rotation && this.selection$.value.length === 1) {
      this.pivot.quaternion.copy(rotation);
    }
    this.host.preview?.(this.selectionMoves());
    await this.commit();
  }

  // Moves every selected handle to the centre of the selection (on the axes the kind moves along), as one change. The
  // handles stay apart in the data: nothing is merged
  async moveSelectionToCentre() {
    const handles = this.selection$.value;
    const axes = this.kind?.translate_axes || '';
    if (handles.length < 2 || !axes || this.dragging || this.committing$.value) {
      return;
    }
    this.startMove();
    const centre = this.pivot.position;
    const moves = handles.map(handle => {
      const position = handlePosition(handle);
      for (const axis of ['x', 'y', 'z'] as const) {
        if (axes.includes(axis)) {
          position[axis] = centre[axis];
        }
      }
      return { handle, position, rotation: this.kind!.rotate_axes && handle.rotation ? handleRotation(handle) : null };
    });
    this.host.preview?.(moves);
    await this.commit(moves);
  }

  // The corners of a polygon as they are now (moved by a previewed move, by its vertex handles), export space
  polygonCorners(polygon: SpatialHandle): Vector3[] {
    return (polygon.corners || []).map((corner, k) => {
      const id = polygon.vertices?.[k];
      const moved = id !== undefined ? this.previewPositions?.get(id) : undefined;
      if (moved) {
        return moved.clone();
      }
      const handle = id !== undefined ? this.handleById(id) : undefined;
      return new Vector3().fromArray(handle ? handle.position : corner);
    });
  }

  dispose() {
    for (const [target, type, listener] of this.listeners) {
      target.removeEventListener(type, listener);
    }
    if (this.hoverFrame !== null) {
      cancelAnimationFrame(this.hoverFrame);
    }
    this.box.remove();
    this.gizmo.detach();
    this.gizmo.dispose();
    this.scene.remove(...this.overlays);
    for (const object of [
      this.markers,
      this.hoverMarker,
      this.selectedMarkers,
      this.pickMesh,
      this.outlines,
      this.hoverOutline,
      this.selectedOutlines,
      this.selectedFill,
      this.normalLines,
      this.selectedNormalLines,
    ]) {
      object.geometry.dispose();
      (object.material as PointsMaterial).dispose();
    }
    this.texture.dispose();
  }

  private get overlays(): Object3D[] {
    return [
      this.pivot,
      this.gizmo.getHelper(),
      this.markers,
      this.hoverMarker,
      this.selectedMarkers,
      this.pickMesh,
      this.outlines,
      this.hoverOutline,
      this.selectedOutlines,
      this.selectedFill,
      this.normalLines,
      this.selectedNormalLines,
    ];
  }

  // What clicks and boxes pick: polygons while a kind of polygons is active, else handles
  private get items(): SpatialHandle[] {
    return this.polygonMode ? this.polygons : this.handles;
  }

  private get itemSelection(): SpatialHandle[] {
    return this.polygonMode ? this.polygonSelection$.value : this.selection$.value;
  }

  private itemById(id: string): SpatialHandle | undefined {
    return this.polygonMode ? this.polygonById(id) : this.handleById(id);
  }

  // A handle, or a polygon (by default: in a kind of polygons), the host shows
  private isShown(item: SpatialHandle, polygon: boolean = this.polygonMode): boolean {
    return !this.host.isShown || this.host.isShown(item, polygon);
  }

  private itemPosition(item: SpatialHandle): Vector3 {
    if (!this.polygonMode) {
      return handlePosition(item);
    }
    const corners = this.polygonCorners(item);
    return corners.reduce((sum, c) => sum.add(c), new Vector3()).divideScalar(Math.max(1, corners.length));
  }

  private handleById(id: string): SpatialHandle | undefined {
    const i = this.handleIndex.get(id);
    return i === undefined ? undefined : this.handles[i];
  }

  private polygonById(id: string): SpatialHandle | undefined {
    const i = this.polygonIndex.get(id);
    return i === undefined ? undefined : this.polygons[i];
  }

  // The vertex handles of polygons, each once. A vertex whose handle is not loaded (the track viewer's polygon at a
  // vertex of a chunk not loaded) stands in as the polygon's corner, moved by its id
  private verticesOf(polygons: SpatialHandle[]): SpatialHandle[] {
    const vertices = new Map<string, SpatialHandle>();
    for (const polygon of polygons) {
      (polygon.vertices || []).forEach((id, k) => {
        const corner = polygon.corners?.[k];
        if (vertices.has(id)) {
          return;
        }
        const handle =
          this.handleById(id) ??
          (corner ? { id, chunk: polygon.chunk, position: corner, rotation: null, label: id } : undefined);
        if (handle) {
          vertices.set(id, handle);
        }
      });
    }
    return [...vertices.values()];
  }

  private listen(target: EventTarget, type: string, listener: (e: any) => void) {
    target.addEventListener(type, listener);
    this.listeners.push([target, type, listener]);
  }

  // The markers of a kind with an `icon` (lights, sound sources...) are that icon, a bit larger when hovered and
  // selected, over everything (points nothing else draws); else dots
  private updateMarkerStyle() {
    const icon = this.kind?.icon;
    const styles: [Points, number, number][] = [
      [this.markers, 7, ICON_SIZE],
      [this.hoverMarker, 12, ICON_SIZE + 4],
      [this.selectedMarkers, 13, ICON_SIZE + 4],
    ];
    for (const [points, dotSize, iconSize] of styles) {
      const material = points.material as PointsMaterial;
      material.map = icon ? iconTexture(icon) : this.texture;
      material.size = icon ? iconSize : dotSize;
      material.alphaTest = icon ? 0.1 : 0.5;
      material.needsUpdate = true;
    }
  }

  private createPoints(size: number, color: number, depthTest: boolean): Points {
    const points = new Points(
      new BufferGeometry(),
      new PointsMaterial({
        size,
        sizeAttenuation: false,
        color: new Color(color),
        map: this.texture,
        alphaTest: 0.5,
        depthTest,
        transparent: !depthTest,
      }),
    );
    points.frustumCulled = false;
    // hover and selection markers are drawn over everything
    points.renderOrder = depthTest ? 0 : OVERLAY_HANDLES_RENDER_ORDER;
    return points;
  }

  private positionsOf(handles: { position: [number, number, number] }[]): Float32Array {
    const positions = new Float32Array(handles.length * 3);
    handles.forEach((h, i) => positions.set(h.position, i * 3));
    return positions;
  }

  private setMarkers(points: Points, positions: [number, number, number][]) {
    points.geometry.dispose();
    points.geometry = new BufferGeometry();
    points.geometry.setAttribute(
      'position',
      new BufferAttribute(this.positionsOf(positions.map(position => ({ position }))), 3),
    );
  }

  private setGeometry(object: Mesh | LineSegments, geometry: BufferGeometry) {
    object.geometry.dispose();
    object.geometry = geometry;
  }

  // The normal lines: from the vertices where they are now (a previewed move) along their normals
  private updateNormals(selection: SpatialHandle[] = this.selection$.value) {
    const shown = this.normalsShown && !!this.kind?.normals;
    const at = (handle: SpatialHandle) => this.previewPositions?.get(handle.id) ?? handlePosition(handle);
    this.normalStarts.clear();
    this.setGeometry(
      this.normalLines,
      normalLinesGeometry(shown ? this.shownHandles() : [], at, this.normalLength, this.normalStarts),
    );
    this.setGeometry(this.selectedNormalLines, normalLinesGeometry(shown ? selection : [], at, this.normalLength));
  }

  // A drag's step: the edges of the polygons of the moved vertices and the moved vertices' normal lines written where
  // they are, the selected polygons and normals drawn again
  private updateDraggedOverlays() {
    const moved = this.previewPositions;
    if (!moved) {
      return;
    }
    const outlines = this.outlines.geometry.getAttribute('position') as BufferAttribute;
    const vertexPolygons = this.polygonsOfVertices();
    const polygons = new Set<number>();
    for (const id of moved.keys()) {
      vertexPolygons.get(id)?.forEach(i => polygons.add(i));
    }
    for (const i of polygons) {
      const start = this.outlineStarts[i] ?? -1;
      if (start >= 0) {
        writeOutline(outlines.array as Float32Array, start, this.polygonCorners(this.polygons[i]));
      }
    }
    outlines.needsUpdate = polygons.size > 0;
    const selected = this.polygonMode ? this.polygonSelection$.value.map(p => this.polygonCorners(p)) : [];
    this.setGeometry(this.selectedOutlines, outlineGeometry(selected));
    this.setGeometry(this.selectedFill, fillGeometry(selected));
    if (!this.normalsShown || !this.kind?.normals) {
      return;
    }
    const normals = this.normalLines.geometry.getAttribute('position') as BufferAttribute;
    for (const [id, position] of moved) {
      const start = this.normalStarts.get(id);
      const handle = this.handleById(id);
      if (start === undefined || !handle) {
        continue;
      }
      handleNormals(handle).forEach((normal, k) => {
        position.toArray(normals.array as Float32Array, start + k * 6);
        new Vector3()
          .fromArray(normal)
          .multiplyScalar(this.normalLength)
          .add(position)
          .toArray(normals.array as Float32Array, start + k * 6 + 3);
      });
      normals.needsUpdate = true;
    }
    this.setGeometry(
      this.selectedNormalLines,
      normalLinesGeometry(
        this.selection$.value,
        handle => moved.get(handle.id) ?? handlePosition(handle),
        this.normalLength,
      ),
    );
  }

  // The hovered handle or polygon, null for none
  private setHover(item: SpatialHandle | null) {
    const selected = !!item && this.itemSelection.some(h => h.id === item.id);
    const shown = item && !selected ? item : null;
    this.setMarkers(this.hoverMarker, shown && !this.polygonMode ? [shown.position] : []);
    this.setGeometry(this.hoverOutline, outlineGeometry(shown && this.polygonMode ? [this.polygonCorners(shown)] : []));
  }

  // The polygon outlines (while a kind is active), the selected polygons and the faces picking them, from the corners
  // as they are now; markers of handles while handles are picked
  private updateOverlays() {
    const editing = !!this.kind;
    const polygonMode = this.polygonMode;
    this.markers.visible = !polygonMode;
    this.hoverMarker.visible = !polygonMode;
    this.selectedMarkers.visible = !polygonMode;
    this.outlines.visible = editing;
    this.selectedOutlines.visible = this.selectedFill.visible = polygonMode;
    // the corners of the shown polygons, null for a hidden one
    const shown = editing ? this.polygonFlags() : [];
    const corners = editing ? this.polygons.map((p, i) => (shown[i] ? this.polygonCorners(p) : null)) : [];
    this.outlineStarts = new Int32Array(corners.length);
    this.setGeometry(this.outlines, outlineGeometry(corners, this.outlineStarts));
    const selected = polygonMode ? this.polygonSelection$.value.map(p => this.polygonCorners(p)) : [];
    this.setGeometry(this.selectedOutlines, outlineGeometry(selected));
    this.setGeometry(this.selectedFill, fillGeometry(selected));
    this.updateNormals();
    if (this.dragging) {
      return;
    }
    // the front faces, and the back ones of the polygons drawn from both sides
    const faces: Vector3[][] = [];
    this.pickTriangles = [];
    if (polygonMode) {
      this.polygons.forEach((polygon, i) => {
        const front = corners[i];
        if (!front) {
          return;
        }
        for (const side of polygon.two_sided ? [front, [...front].reverse()] : [front]) {
          faces.push(side);
          for (let k = 1; k < side.length - 1; k++) {
            this.pickTriangles.push(i);
          }
        }
      });
    }
    this.setGeometry(this.pickMesh, fillGeometry(faces));
  }

  private updatePointerCaptured() {
    const captured = this.boxSelecting || this.gizmoTakesPointer();
    if (captured !== this.pointerCaptured$.value) {
      this.pointerCaptured$.next(captured);
    }
  }

  // The selection, the pivot at its centre (turned like the handle when there is one); the selected polygons with a
  // kind of polygons
  private applySelection(handles: SpatialHandle[], polygons: SpatialHandle[] = this.polygonSelection$.value) {
    if (handles.length) {
      const centre = new Vector3();
      handles.forEach(h => centre.add(handlePosition(h)));
      this.pivot.position.copy(centre.divideScalar(handles.length));
      this.pivot.quaternion.copy(handles.length === 1 ? handleRotation(handles[0]) : new Quaternion());
      this.pivot.updateMatrixWorld();
    }
    this.setMarkers(
      this.selectedMarkers,
      handles.map(h => h.position),
    );
    this.updateGizmo(handles);
    const current = this.polygonSelection$.value;
    if (polygons.length !== current.length || polygons.some((p, i) => p !== current[i])) {
      this.polygonSelection$.next(polygons);
    }
    this.updateOverlays();
    this.updateNormals(handles);
    // last: listeners read the pivot
    this.selection$.next(handles);
  }

  private updateGizmo(selection: SpatialHandle[] = this.selection$.value) {
    const mode = this.gizmoMode$.value;
    const axes = (mode === 'rotate' ? this.kind?.rotate_axes : this.kind?.translate_axes) || '';
    if (!selection.length || !this.kind || !axes) {
      this.gizmo.detach();
      return;
    }
    this.gizmo.setMode(mode);
    this.gizmo.showX = axes.includes('x');
    this.gizmo.showY = axes.includes('y');
    this.gizmo.showZ = axes.includes('z');
    // the plane handles and the free rotation need every axis
    const all = axes.includes('x') && axes.includes('y') && axes.includes('z');
    this.gizmo.showXY = this.gizmo.showYZ = this.gizmo.showXZ = all;
    this.gizmo.showE = this.gizmo.showXYZE = all;
    this.gizmo.attach(this.pivot);
  }

  private startMove() {
    const handles = this.selection$.value;
    this.moveStart = {
      position: this.pivot.position.clone(),
      rotation: this.pivot.quaternion.clone(),
      handles,
      kind: this.kind,
    };
    this.host.previewStart?.(handles);
  }

  // Each selected handle where the pivot takes it: moved by as much as the pivot, turned around it as much as it (a
  // handle with a rotation turns with it)
  private selectionMoves(): SpatialMove[] {
    const start = this.moveStart;
    if (!start) {
      return [];
    }
    const turn = this.pivot.quaternion.clone().multiply(start.rotation.clone().invert());
    const rotates = !!this.kind?.rotate_axes;
    return start.handles.map(handle => ({
      handle,
      position: handlePosition(handle).sub(start.position).applyQuaternion(turn).add(this.pivot.position),
      rotation: rotates && handle.rotation ? turn.clone().multiply(handleRotation(handle)) : null,
    }));
  }

  private pointerToNdc(e: { clientX: number; clientY: number }): Vector2 {
    const rect = this.canvas.getBoundingClientRect();
    return new Vector2(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1);
  }

  private firstOccluderDistance(): number {
    if (!this.host.occluders) {
      return Infinity;
    }
    const hit = this.raycaster
      .intersectObjects(this.host.occluders(), true)
      .find(h => isShown(h.object) && !(h.object as any).isPoints && !(h.object as any).isLine);
    return hit ? hit.distance : Infinity;
  }

  // The handle or polygon under the pointer
  private pick(e: { clientX: number; clientY: number }): SpatialHandle | null {
    return this.polygonMode ? this.pickPolygon(e) : this.pickHandle(e);
  }

  // The polygon under the pointer, where the occluders draw it (not hidden behind other faces, nor in a hidden mesh)
  private pickPolygon(e: { clientX: number; clientY: number }): SpatialHandle | null {
    if (!this.kind || !this.polygons.length) {
      return null;
    }
    this.raycaster.setFromCamera(this.pointerToNdc(e), this.camera);
    const hit = this.raycaster.intersectObject(this.pickMesh, false)[0];
    if (!hit || hit.faceIndex === undefined || hit.faceIndex === null) {
      return null;
    }
    if (!this.through && this.host.occluders) {
      if (Math.abs(this.firstOccluderDistance() - hit.distance) > this.occlusionTolerance) {
        return null;
      }
    }
    return this.polygons[this.pickTriangles[hit.faceIndex]] || null;
  }

  // The handle under the pointer: the nearest marker on screen within PICK_RADIUS which is not hidden by the
  // occluders, else the first object drawing a handle
  private pickHandle(e: { clientX: number; clientY: number }): SpatialHandle | null {
    if (!this.kind || !this.handles.length) {
      return null;
    }
    const rect = this.canvas.getBoundingClientRect();
    const ndc = this.pointerToNdc(e);
    this.raycaster.setFromCamera(ndc, this.camera);
    const eye = new Vector3();
    this.camera.getWorldPosition(eye);
    const occluderDistance = this.through ? Infinity : this.firstOccluderDistance();
    let best: SpatialHandle | null = null;
    let bestScreenDistance = PICK_RADIUS;
    const v = new Vector3();
    for (const handle of this.handles) {
      if (!this.isShown(handle, false)) continue;
      v.fromArray(handle.position).project(this.camera);
      if (v.z < -1 || v.z > 1) continue;
      const dx = ((v.x - ndc.x) * rect.width) / 2;
      const dy = ((v.y - ndc.y) * rect.height) / 2;
      const screenDistance = Math.hypot(dx, dy);
      if (screenDistance > bestScreenDistance) continue;
      if (eye.distanceTo(v.fromArray(handle.position)) > occluderDistance + this.occlusionTolerance) continue;
      best = handle;
      bestScreenDistance = screenDistance;
    }
    if (best) {
      return best;
    }
    for (const hit of this.raycaster.intersectObjects([...this.pickObjects.keys()], true)) {
      if (hit.distance > occluderDistance + this.occlusionTolerance || !isShown(hit.object)) continue;
      for (let o: Object3D | null = hit.object; o; o = o.parent) {
        const handle = this.pickObjects.get(o);
        if (handle) return handle;
      }
    }
    if (this.kind.pick_entities && this.host.handleAt && this.host.occluders) {
      const hit = this.raycaster
        .intersectObjects(this.host.occluders(), true)
        .find(h => isShown(h.object) && !(h.object as any).isPoints && !(h.object as any).isLine);
      const id = hit ? this.host.handleAt(hit) : null;
      const handle = id !== null ? this.handles.find(h => h.id === id) : undefined;
      if (handle && this.isShown(handle, false)) {
        return handle;
      }
    }
    return null;
  }

  // Handles (polygons: by their centre) in the box between two pointer positions and not hidden by the occluders
  private pickInBox(a: Vector2, b: Vector2): SpatialHandle[] {
    const ndcA = this.pointerToNdc({ clientX: a.x, clientY: a.y });
    const ndcB = this.pointerToNdc({ clientX: b.x, clientY: b.y });
    const [minX, maxX] = [Math.min(ndcA.x, ndcB.x), Math.max(ndcA.x, ndcB.x)];
    const [minY, maxY] = [Math.min(ndcA.y, ndcB.y), Math.max(ndcA.y, ndcB.y)];
    const eye = new Vector3();
    this.camera.getWorldPosition(eye);
    const v = new Vector3();
    const direction = new Vector3();
    return this.items.filter(item => {
      if (!this.isShown(item)) {
        return false;
      }
      const position = this.itemPosition(item);
      v.copy(position).project(this.camera);
      if (v.z < -1 || v.z > 1 || v.x < minX || v.x > maxX || v.y < minY || v.y > maxY) {
        return false;
      }
      if (this.through) {
        return true;
      }
      const distance = eye.distanceTo(position);
      this.raycaster.set(eye, direction.subVectors(position, eye).normalize());
      this.raycaster.far = distance;
      const visible = this.firstOccluderDistance() > distance - this.occlusionTolerance;
      this.raycaster.far = Infinity;
      return visible;
    });
  }

  private gizmoTakesPointer(): boolean {
    return this.dragging || (this.gizmo.object !== undefined && this.gizmo.axis !== null);
  }

  private onPointerDown(e: PointerEvent) {
    const free =
      e.button === 0 && !e.altKey && !document.pointerLockElement && !this.gizmoTakesPointer() && !!this.kind;
    this.pointerDownAt = free ? new Vector2(e.clientX, e.clientY) : null;
    this.selectMode = e.shiftKey ? 'add' : e.ctrlKey || e.metaKey ? 'remove' : 'replace';
    // a drag from here draws a selection box, the camera holds still
    this.boxSelecting = free;
    this.updatePointerCaptured();
  }

  private onPointerUp(e: PointerEvent) {
    const downAt = this.pointerDownAt;
    const boxSelecting = this.boxSelecting;
    this.pointerDownAt = null;
    this.boxSelecting = false;
    this.box.style.display = 'none';
    this.updatePointerCaptured();
    if (!downAt || e.button !== 0 || !this.kind) {
      return;
    }
    const upAt = new Vector2(e.clientX, e.clientY);
    const selection = this.itemSelection;
    if (downAt.distanceTo(upAt) <= CLICK_DISTANCE) {
      const item = this.pick(e);
      if (this.selectMode === 'replace') {
        this.select(item ? [item] : []);
      } else if (item && (this.selectMode === 'add' || selection.some(h => h.id === item.id))) {
        this.toggle(item);
      }
    } else if (boxSelecting) {
      const inBox = this.pickInBox(downAt, upAt);
      if (this.selectMode === 'replace') {
        this.select(inBox);
      } else if (this.selectMode === 'add') {
        this.select([...selection, ...inBox.filter(h => !selection.some(s => s.id === h.id))]);
      } else {
        this.select(selection.filter(h => !inBox.some(b => b.id === h.id)));
      }
    }
  }

  private onPointerMove(e: PointerEvent) {
    if (this.boxSelecting && this.pointerDownAt) {
      if (this.pointerDownAt.distanceTo(new Vector2(e.clientX, e.clientY)) <= CLICK_DISTANCE) {
        return;
      }
      const canvasRect = this.canvas.getBoundingClientRect();
      const parentRect = this.canvas.parentElement!.getBoundingClientRect();
      const x = Math.max(Math.min(e.clientX, canvasRect.right), canvasRect.left);
      const y = Math.max(Math.min(e.clientY, canvasRect.bottom), canvasRect.top);
      Object.assign(this.box.style, {
        display: 'block',
        left: `${Math.min(x, this.pointerDownAt.x) - parentRect.left}px`,
        top: `${Math.min(y, this.pointerDownAt.y) - parentRect.top}px`,
        width: `${Math.abs(x - this.pointerDownAt.x)}px`,
        height: `${Math.abs(y - this.pointerDownAt.y)}px`,
      });
      return;
    }
    if (this.hoverFrame !== null || !this.kind || e.target !== this.canvas) {
      return;
    }
    const at = { clientX: e.clientX, clientY: e.clientY };
    this.hoverFrame = requestAnimationFrame(() => {
      this.hoverFrame = null;
      const hovered =
        this.dragging || this.pointerDownAt || document.pointerLockElement || this.gizmoTakesPointer()
          ? null
          : this.pick(at);
      this.setHover(hovered);
      this.canvas.style.cursor = hovered ? 'pointer' : '';
    });
  }

  private onDragStart() {
    if (!this.selection$.value.length) return;
    this.dragging = true;
    this.setHover(null);
    this.startMove();
  }

  private onDragMove() {
    if (!this.dragging) return;
    const moves = this.selectionMoves();
    this.setMarkers(
      this.selectedMarkers,
      moves.map(m => m.position.toArray() as [number, number, number]),
    );
    this.previewPositions = new Map(moves.map(m => [m.handle.id, m.position]));
    this.updateDraggedOverlays();
    this.host.preview?.(moves);
  }

  private async onDragEnd() {
    this.dragging = false;
    if (this.moveStart) {
      await this.commit();
    }
  }

  private async commit(moves: SpatialMove[] = this.selectionMoves()) {
    const start = this.moveStart!;
    this.moveStart = null;
    const moved = moves.some(
      m =>
        handlePosition(m.handle).distanceTo(m.position) > 1e-6 ||
        (m.rotation !== null && handleRotation(m.handle).angleTo(m.rotation) > 1e-6),
    );
    let stored: SpatialHandle[] = start.handles;
    if (moved) {
      this.committing$.next(true);
      try {
        stored = (await this.host.commit(moves)) || start.handles;
      } catch (err) {
        console.error('Could not move', start.handles, err);
      } finally {
        this.committing$.next(false);
      }
    }
    if (this.kind !== start.kind) {
      // another kind picked meanwhile: its handles are shown, the moved ones are no more (an id of them may be one of
      // the new kind's)
      this.host.previewEnd?.();
      this.previewPositions = null;
      return;
    }
    // the transforms the data holds
    this.host.preview?.(
      stored.map(handle => ({
        handle,
        position: handlePosition(handle),
        rotation: handle.rotation ? handleRotation(handle) : null,
      })),
    );
    this.host.previewEnd?.();
    this.previewPositions = null;
    if (moved) {
      let distance = 0;
      let angle = 0;
      stored.forEach((handle, i) => {
        distance = Math.max(distance, handlePosition(handle).distanceTo(moves[i].position));
        if (handle.rotation && moves[i].rotation) {
          angle = Math.max(angle, handleRotation(handle).angleTo(moves[i].rotation!));
        }
      });
      this.snap$.next(distance > 1e-4 || angle > 1e-4 ? { distance, angle } : null);
    }
    for (const handle of stored) {
      const i = this.handleIndex.get(handle.id);
      if (i !== undefined) {
        this.handles[i] = handle;
      }
    }
    this.updateMarkers();
    // a selection made while the move was saved stays
    const selected = this.selection$.value.map(h => h.id);
    if (selected.length === start.handles.length && start.handles.every((h, i) => h.id === selected[i])) {
      this.applySelection(stored);
    }
  }
}
