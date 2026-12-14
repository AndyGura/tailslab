import {
  Mesh,
  MeshBasicMaterial,
  PerspectiveCamera,
  PlaneGeometry,
  PointsMaterial,
  Quaternion,
  Scene,
  Vector3,
} from 'three';
import { SpatialEditController, SpatialEditHost, SpatialMove } from './spatial-edit.controller';
import { SpatialEditKind, SpatialHandle } from './spatial-edit.types';

const PROP_KIND: SpatialEditKind = { kind: 'prop', title: 'Props', translate_axes: 'xyz', rotate_axes: 'z' };
const VERTEX_KIND: SpatialEditKind = {
  kind: 'terrain_vertex',
  title: 'Terrain',
  translate_axes: 'xyz',
  rotate_axes: '',
};

function handle(id: string, position: [number, number, number]): SpatialHandle {
  return { id, chunk: 0, position, rotation: [0, 0, 0, 1], label: `Handle ${id}` };
}

describe('SpatialEditController', () => {
  let canvas: HTMLCanvasElement;
  let commits: SpatialMove[][];
  let previewed: SpatialMove[][];
  let controller: SpatialEditController;

  beforeEach(() => {
    const container = document.createElement('div');
    canvas = document.createElement('canvas');
    container.appendChild(canvas);
    document.body.appendChild(container);
    commits = [];
    previewed = [];
    const host: SpatialEditHost = {
      preview: moves => previewed.push(moves),
      // the file keeps positions on a 1/8 grid
      commit: async moves => {
        commits.push(moves);
        return moves.map(m => ({
          ...m.handle,
          position: m.position.toArray().map(v => Math.round(v * 8) / 8) as [number, number, number],
          rotation: m.rotation ? (m.rotation.toArray() as [number, number, number, number]) : m.handle.rotation,
        }));
      },
    };
    controller = new SpatialEditController(new Scene(), new PerspectiveCamera(), canvas, host);
  });

  afterEach(() => {
    controller.dispose();
    canvas.parentElement!.remove();
  });

  it('should take the transform the data holds after a move', async () => {
    controller.setKind(PROP_KIND);
    controller.setHandles([handle('1', [0, 0, 0])]);
    controller.selectById('1');
    await controller.moveSelection(new Vector3(1.01, 2, 3), new Quaternion());
    expect(commits.length).toBe(1);
    expect(controller.selection$.value[0].position).toEqual([1, 2, 3]);
    expect(controller.snap$.value!.distance).toBeCloseTo(0.01, 5);
    // the preview ends where the data is
    expect(previewed[previewed.length - 1][0].position.toArray()).toEqual([1, 2, 3]);
  });

  it('should leave the handles of another kind picked while a move was committed alone', async () => {
    let answer!: (handles: SpatialHandle[]) => void;
    (controller as any).host.commit = (moves: SpatialMove[]) => {
      commits.push(moves);
      return new Promise<SpatialHandle[]>(resolve => (answer = resolve));
    };
    controller.setKind(VERTEX_KIND);
    controller.setHandles([handle('3', [0, 0, 0])]);
    controller.selectById('3');
    const committed = controller.moveSelection(new Vector3(1, 0, 0), null);
    // the dummies' mode picked before the backend answers: a dummy of the same id
    controller.setKind(PROP_KIND);
    controller.setHandles([handle('3', [9, 9, 9])]);
    previewed = [];
    answer([handle('3', [1, 0, 0])]);
    await committed;
    expect(previewed).toEqual([]);
    expect(controller.selection$.value).toEqual([]);
  });

  it('should not commit a move to the same place', async () => {
    controller.setKind(PROP_KIND);
    controller.setHandles([handle('1', [1, 2, 3])]);
    controller.selectById('1');
    await controller.moveSelection(new Vector3(1, 2, 3), new Quaternion());
    expect(commits.length).toBe(0);
    expect(controller.snap$.value).toBeNull();
  });

  it('should send no rotation for a kind without rotate axes and refuse the rotate gizmo', async () => {
    controller.setKind(VERTEX_KIND);
    controller.setGizmoMode('rotate');
    expect(controller.gizmoMode$.value).toBe('translate');
    controller.setHandles([handle('1', [0, 0, 0])]);
    controller.selectById('1');
    await controller.moveSelection(new Vector3(0.5, 0, 0), null);
    expect(commits[0][0].rotation).toBeNull();
  });

  it('should keep the selection across new handles of the same id', () => {
    controller.setKind(PROP_KIND);
    controller.setHandles([handle('1', [0, 0, 0]), handle('2', [5, 0, 0])]);
    controller.selectById('2');
    controller.setHandles([handle('2', [6, 0, 0])]);
    expect(controller.selection$.value[0].position).toEqual([6, 0, 0]);
    controller.setKind(VERTEX_KIND);
    expect(controller.selection$.value).toEqual([]);
  });

  it('should move every selected handle by as much as the centre, in one commit', async () => {
    controller.setKind(VERTEX_KIND);
    controller.setHandles([handle('1', [0, 0, 0]), handle('2', [4, 0, 2]), handle('3', [9, 9, 9])]);
    controller.selectById('1', '2');
    expect(controller.pivotPosition.toArray()).toEqual([2, 0, 1]);
    await controller.moveSelection(new Vector3(3, 1, 1), null);
    expect(commits.length).toBe(1);
    expect(commits[0].map(m => [m.handle.id, m.position.toArray()])).toEqual([
      ['1', [1, 1, 0]],
      ['2', [5, 1, 2]],
    ]);
    expect(controller.selection$.value.map(h => h.position)).toEqual([
      [1, 1, 0],
      [5, 1, 2],
    ]);
  });

  it('should turn a selection around its centre', async () => {
    controller.setKind(PROP_KIND);
    controller.setHandles([handle('1', [-1, 0, 0]), handle('2', [1, 0, 0])]);
    controller.selectById('1', '2');
    // the gizmo of several handles is not turned: a typed rotation is for one handle only
    await controller.moveSelection(new Vector3(0, 0, 0), new Quaternion(0, 0, 1, 0));
    expect(commits.length).toBe(0);
    (controller as any).startMove();
    (controller as any).pivot.quaternion.setFromAxisAngle(new Vector3(0, 0, 1), Math.PI / 2);
    const moves: SpatialMove[] = (controller as any).selectionMoves();
    expect(moves[0].position.x).toBeCloseTo(0, 6);
    expect(moves[0].position.y).toBeCloseTo(-1, 6);
    expect(moves[1].position.y).toBeCloseTo(1, 6);
    // each one turns with it
    expect(
      moves[0].rotation!.angleTo(new Quaternion().setFromAxisAngle(new Vector3(0, 0, 1), Math.PI / 2)),
    ).toBeCloseTo(0, 6);
  });

  it('should add and remove handles of the selection', () => {
    controller.setKind(VERTEX_KIND);
    const [a, b] = [handle('1', [0, 0, 0]), handle('2', [2, 0, 0])];
    controller.setHandles([a, b]);
    controller.toggle(a);
    controller.toggle(b);
    expect(controller.selection$.value.map(h => h.id)).toEqual(['1', '2']);
    controller.toggle(a);
    expect(controller.selection$.value.map(h => h.id)).toEqual(['2']);
    expect(controller.pivotPosition.toArray()).toEqual([2, 0, 0]);
  });

  // a pointer gesture on the canvas, in its pixels (the camera looks along -z from the origin)
  function gesture(from: [number, number], to: [number, number], keys: PointerEventInit = {}) {
    const rect = canvas.getBoundingClientRect();
    const at = ([x, y]: [number, number]) => ({ clientX: rect.left + x, clientY: rect.top + y });
    const event = (type: string, p: [number, number]) =>
      canvas.dispatchEvent(
        new PointerEvent(type, { button: 0, bubbles: true, pointerId: 1, pointerType: 'mouse', ...keys, ...at(p) }),
      );
    event('pointerdown', from);
    event('pointermove', to);
    event('pointerup', to);
  }

  function screenX(handleX: number): number {
    const v = new Vector3(handleX, 0, -10).project(camera);
    return ((v.x + 1) / 2) * canvas.getBoundingClientRect().width;
  }

  let camera: PerspectiveCamera;

  function boxSetup() {
    camera = (controller as any).camera;
    camera.updateMatrixWorld();
    controller.setKind(VERTEX_KIND);
    controller.setHandles([handle('a', [-1, 0, -10]), handle('b', [1, 0, -10]), handle('c', [3, 0, -10])]);
  }

  it('should select in a box with a plain drag, add with Shift and remove with Ctrl', () => {
    boxSetup();
    const height = canvas.getBoundingClientRect().height;
    const ids = () => controller.selection$.value.map(h => h.id);
    // a and b
    gesture([screenX(-1) - 5, 5], [screenX(1) + 5, height - 5]);
    expect(ids()).toEqual(['a', 'b']);
    // a plain box replaces: c only
    gesture([screenX(3) - 5, 5], [screenX(3) + 5, height - 5]);
    expect(ids()).toEqual(['c']);
    // Shift adds a and b
    gesture([screenX(-1) - 5, 5], [screenX(1) + 5, height - 5], { shiftKey: true });
    expect(ids()).toEqual(['c', 'a', 'b']);
    // Ctrl removes b and c
    gesture([screenX(1) - 5, 5], [screenX(3) + 5, height - 5], { ctrlKey: true });
    expect(ids()).toEqual(['a']);
    // Alt + drag is the camera's
    gesture([screenX(-1) - 5, 5], [screenX(3) + 5, height - 5], { altKey: true });
    expect(ids()).toEqual(['a']);
  });

  it('should add and remove with Shift / Ctrl clicks', () => {
    boxSetup();
    const y = canvas.getBoundingClientRect().height / 2;
    const ids = () => controller.selection$.value.map(h => h.id);
    gesture([screenX(-1), y], [screenX(-1), y]);
    gesture([screenX(1), y], [screenX(1), y], { shiftKey: true });
    expect(ids()).toEqual(['a', 'b']);
    gesture([screenX(-1), y], [screenX(-1), y], { ctrlKey: true });
    expect(ids()).toEqual(['b']);
    // a click on empty space deselects
    gesture([2, 2], [2, 2]);
    expect(ids()).toEqual([]);
  });

  describe('with polygons', () => {
    const POLYGON_KIND: SpatialEditKind = {
      kind: 'polygon',
      title: 'Polygons',
      translate_axes: 'xyz',
      rotate_axes: 'xyz',
      polygons_of: 'vertex',
    };
    const MESH_VERTEX_KIND: SpatialEditKind = {
      kind: 'vertex',
      title: 'Vertices',
      translate_axes: 'xyz',
      rotate_axes: 'xyz',
    };

    function vertex(id: string, position: [number, number, number]): SpatialHandle {
      return { id, chunk: 0, position, rotation: null, label: `Vertex ${id}` };
    }

    function polygon(id: string, vertices: SpatialHandle[], twoSided = false): SpatialHandle {
      return {
        id,
        chunk: 0,
        position: [0, 0, 0],
        rotation: null,
        label: `Polygon ${id}`,
        corners: vertices.map(v => v.position),
        vertices: vertices.map(v => v.id),
        two_sided: twoSided,
      };
    }

    // a quad facing the camera (it looks along -z from the origin) and a triangle facing away, 10 m in front of it
    const quad = [
      vertex('0', [-1, -1, -10]),
      vertex('1', [1, -1, -10]),
      vertex('2', [1, 1, -10]),
      vertex('3', [-1, 1, -10]),
    ];
    const back = [vertex('4', [3, -1, -10]), vertex('5', [3, 1, -10]), vertex('6', [5, 0, -10])];

    // the edges of polygons as line positions, at their corners
    function outlineOf(polygons: SpatialHandle[]): number[] {
      return polygons.flatMap(p =>
        p.corners!.flatMap((corner, k) => [...corner, ...p.corners![(k + 1) % p.corners!.length]]),
      );
    }

    function setup(twoSidedBack = false) {
      (controller as any).camera.updateMatrixWorld();
      controller.setKind(POLYGON_KIND);
      controller.setHandles([...quad, ...back]);
      controller.setPolygons([
        polygon('0', quad),
        polygon('1', back, twoSidedBack),
        polygon('2', [quad[1], back[0], back[1], quad[2]]),
      ]);
    }

    function clickAt(position: Vector3) {
      const v = position.clone().project((controller as any).camera);
      const rect = canvas.getBoundingClientRect();
      const p = {
        clientX: rect.left + ((v.x + 1) / 2) * rect.width,
        clientY: rect.top + ((1 - v.y) / 2) * rect.height,
      };
      for (const type of ['pointerdown', 'pointerup']) {
        canvas.dispatchEvent(new PointerEvent(type, { button: 0, bubbles: true, pointerId: 1, ...p }));
      }
    }

    it('should select the vertices of the selected polygons, each once, and move them in one commit', async () => {
      setup();
      controller.selectById('0', '2');
      expect(controller.polygonSelection$.value.map(p => p.id)).toEqual(['0', '2']);
      expect(controller.selection$.value.map(h => h.id)).toEqual(['0', '1', '2', '3', '4', '5']);
      const pivot = controller.pivotPosition;
      await controller.moveSelection(pivot.clone().add(new Vector3(0, 0, 1)), null);
      expect(commits.length).toBe(1);
      expect(commits[0].map(m => m.handle.id)).toEqual(['0', '1', '2', '3', '4', '5']);
      // vertices have no rotation of their own
      expect(commits[0].every(m => m.rotation === null)).toBeTrue();
      // the polygons stay selected, their corners where the vertices are now
      expect(controller.polygonSelection$.value.map(p => p.id)).toEqual(['0', '2']);
      expect(controller.polygonCorners(controller.polygonSelection$.value[0])[0].toArray()).toEqual([-1, -1, -9]);
    });

    it("should move a polygon's vertex whose handle is not loaded from the polygon's corner, by its id", async () => {
      setup();
      // the track viewer's polygon at a vertex of a chunk not loaded
      const far = polygon('3', [quad[0], quad[1], vertex('7', [0, -3, -10])]);
      far.chunk = 4;
      controller.setPolygons([...(controller as any).polygons, far]);
      controller.selectById('3');
      expect(controller.selection$.value.map(h => h.id)).toEqual(['0', '1', '7']);
      expect(controller.selection$.value[2]).toEqual(jasmine.objectContaining({ chunk: 4, position: [0, -3, -10] }));
      await controller.moveSelection(controller.pivotPosition.add(new Vector3(0, 0, 1)), null);
      expect(commits[0].map(m => [m.handle.id, m.position.toArray()])).toEqual([
        ['0', [-1, -1, -9]],
        ['1', [1, -1, -9]],
        ['7', [0, -3, -9]],
      ]);
    });

    it('should pick the polygon drawn under the pointer, from its front only unless it is two-sided', () => {
      setup();
      clickAt(new Vector3(0, 0, -10));
      expect(controller.polygonSelection$.value.map(p => p.id)).toEqual(['0']);
      // the triangle faces away: a click there picks nothing
      clickAt(new Vector3(3.5, 0, -10));
      expect(controller.polygonSelection$.value).toEqual([]);
      setup(true);
      clickAt(new Vector3(3.5, 0, -10));
      expect(controller.polygonSelection$.value.map(p => p.id)).toEqual(['1']);
    });

    it("should draw a drag's edges and normals where the moved vertices are, as drawing them all again does", () => {
      const normal = (v: SpatialHandle): SpatialHandle => ({ ...v, normal: [0, 0, 1] }) as SpatialHandle;
      controller.setKind({ ...MESH_VERTEX_KIND, normals: true } as SpatialEditKind);
      controller.setHandles([...quad, ...back].map(normal));
      controller.setPolygons([
        polygon('0', quad),
        polygon('1', back),
        polygon('2', [quad[1], back[0], back[1], quad[2]]),
      ]);
      controller.showNormals = true;
      controller.selectById('1');
      const ctl = controller as any;
      const positions = (lines: string) => Array.from(ctl[lines].geometry.getAttribute('position').array as number[]);
      ctl.dragging = true;
      ctl.startMove();
      ctl.pivot.position.add(new Vector3(0.5, 0.25, 1));
      ctl.onDragMove();
      const dragged = ['outlines', 'normalLines', 'selectedNormalLines'].map(positions);
      // vertex 1's edges in the quads 0 and 2 moved
      const before = outlineOf([
        polygon('0', quad),
        polygon('1', back),
        polygon('2', [quad[1], back[0], back[1], quad[2]]),
      ]);
      expect(dragged[0].length).toBe(before.length);
      expect(dragged[0]).not.toEqual(before);
      ctl.updateOverlays();
      expect(['outlines', 'normalLines', 'selectedNormalLines'].map(positions)).toEqual(dragged);
      // nothing else shown or hidden: the outlines are not drawn again
      const outlines = ctl.outlines.geometry;
      controller.refreshVisibility();
      expect(ctl.outlines.geometry).toBe(outlines);
    });

    it('should leave out the handles and polygons the host hides', () => {
      const hidden = new Set<string>();
      (controller as any).host.isShown = (item: SpatialHandle, isPolygon: boolean) =>
        !hidden.has(`${isPolygon ? 'p' : 'v'}${item.id}`);
      setup();
      controller.selectAll();
      expect(controller.polygonSelection$.value.map(p => p.id)).toEqual(['0', '1', '2']);
      // the triangle's mesh hidden: it leaves the selection, is not drawn, picked nor selected again
      hidden.add('p1');
      controller.refreshVisibility();
      expect(controller.polygonSelection$.value.map(p => p.id)).toEqual(['0', '2']);
      const outlines = (controller as any).outlines.geometry.getAttribute('position');
      // the edges of the two quads
      expect(outlines.count).toBe(16);
      controller.selectAll();
      expect(controller.polygonSelection$.value.map(p => p.id)).toEqual(['0', '2']);
      // vertices: no marker for a hidden one
      controller.setKind(MESH_VERTEX_KIND);
      controller.setHandles([...quad, ...back]);
      hidden.add('v6');
      controller.refreshVisibility();
      expect((controller as any).markers.geometry.getAttribute('position').count).toBe(6);
      controller.selectAll();
      expect(controller.selection$.value.map(h => h.id)).toEqual(['0', '1', '2', '3', '4', '5']);
    });

    it('should keep the selected polygons across new polygons of the same id, and select them all', () => {
      setup();
      controller.selectById('1');
      controller.setPolygons([polygon('1', back), polygon('0', quad)]);
      expect(controller.polygonSelection$.value.map(p => p.id)).toEqual(['1']);
      controller.selectAll();
      expect(controller.polygonSelection$.value.map(p => p.id)).toEqual(['1', '0']);
      // the vertices are picked again in a kind of vertices
      controller.setKind(MESH_VERTEX_KIND);
      expect(controller.polygonSelection$.value).toEqual([]);
      expect(controller.polygonMode).toBeFalse();
    });
  });

  it('should move the selection to its centre in one commit', async () => {
    controller.setKind({ ...VERTEX_KIND, translate_axes: 'xy' });
    controller.setHandles([handle('1', [0, 0, 5]), handle('2', [4, 2, 1]), handle('3', [8, 4, 0])]);
    controller.selectById('1', '2', '3');
    await controller.moveSelectionToCentre();
    expect(commits.length).toBe(1);
    // z is not an axis of the kind: it stays
    expect(commits[0].map(m => m.position.toArray())).toEqual([
      [4, 2, 5],
      [4, 2, 1],
      [4, 2, 0],
    ]);
  });

  it('should pick the handles of a see-through kind behind the occluders, their markers drawn through them', () => {
    const camera = (controller as any).camera as PerspectiveCamera;
    camera.updateMatrixWorld();
    // a wall 5 m in front of the camera, a handle 10 m
    const wall = new Mesh(new PlaneGeometry(10, 10), new MeshBasicMaterial());
    wall.position.set(0, 0, -5);
    wall.updateMatrixWorld();
    (controller as any).host.occluders = () => [wall];
    const click = () => {
      const v = new Vector3(0, 0, -10).project(camera);
      const rect = canvas.getBoundingClientRect();
      const p = {
        clientX: rect.left + ((v.x + 1) / 2) * rect.width,
        clientY: rect.top + ((1 - v.y) / 2) * rect.height,
      };
      for (const type of ['pointerdown', 'pointerup']) {
        canvas.dispatchEvent(new PointerEvent(type, { button: 0, bubbles: true, pointerId: 1, ...p }));
      }
    };
    const depthTest = () => ((controller as any).markers.material as PointsMaterial).depthTest;
    controller.setKind(PROP_KIND);
    controller.setHandles([handle('1', [0, 0, -10])]);
    click();
    expect(controller.selection$.value).toEqual([]);
    expect(depthTest()).toBeTrue();
    controller.setKind({ ...PROP_KIND, kind: 'dummy', see_through: true });
    controller.setHandles([handle('1', [0, 0, -10])]);
    click();
    expect(controller.selection$.value.map(h => h.id)).toEqual(['1']);
    expect(depthTest()).toBeFalse();
    // the user's choice stays as it was
    expect(controller.selectThrough).toBeFalse();
    controller.setKind(PROP_KIND);
    expect(depthTest()).toBeTrue();
  });
});
