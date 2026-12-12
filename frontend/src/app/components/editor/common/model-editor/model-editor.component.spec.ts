import { Type } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { GgWorld, IRenderer3dComponent, Point2 } from '@gg-web-engine/core';
import { ThreeSceneComponent } from '@gg-web-engine/three';
import { BehaviorSubject, Subject } from 'rxjs';
import { BufferAttribute, BufferGeometry, Group, Mesh, Object3D, Vector3 } from 'three';
import { ModelEditorComponent } from './model-editor.component';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';
import { SpatialHandle } from '../spatial-edit/spatial-edit.types';
import { SpatialEditHost } from '../spatial-edit/spatial-edit.controller';

// Resolves once `condition` holds (a world is set up asynchronously), failing after 2 s
export async function waitFor(condition: () => boolean): Promise<void> {
  for (let i = 0; i < 200 && !condition(); i++) {
    await new Promise(resolve => setTimeout(resolve, 10));
  }
  expect(condition()).withContext('waited for 2 s').toBeTrue();
}

// The services a 3D editor reads without a resource
export const EDITOR_3D_PROVIDERS = [
  {
    provide: MainService,
    useValue: { api: { linkedFiles: async () => [] }, hideHiddenFields$: new BehaviorSubject(true) },
  },
  { provide: ChangesService, useValue: { change$: new Subject<string>(), settled: () => Promise.resolve() } },
];

// A model component without its template (no model editor, no world): the controllers its `onObjectLoaded` makes
export function modelComponentFixture<T>(type: Type<T>): ComponentFixture<T> {
  TestBed.configureTestingModule({ providers: EDITOR_3D_PROVIDERS });
  TestBed.overrideComponent(type, { set: { template: '', imports: [] } });
  return TestBed.createComponent(type);
}

// `window.fetch` answered when the test says, as an export's files read slowly: `answer(n)` the n-th request made
export function heldFetches(): { answer(index: number, body?: unknown, status?: number): void } {
  const pending: ((response: Response) => void)[] = [];
  spyOn(window, 'fetch').and.callFake(() => new Promise<Response>(resolve => pending.push(resolve)));
  return {
    answer: (index, body = null, status = 200) => pending[index](new Response(JSON.stringify(body), { status })),
  };
}

// A renderer drawing nothing: the test browser may have no WebGL
export class OffscreenRenderer extends IRenderer3dComponent<any> {
  physicsDebugViewActive = false;
  disposed = false;

  constructor(
    scene: ThreeSceneComponent,
    public camera: any,
    canvas?: HTMLCanvasElement,
    options?: any,
  ) {
    super(scene as any, canvas, options);
  }

  render() {}

  addToWorld() {}

  removeFromWorld(_: unknown, dispose?: boolean) {
    if (dispose) {
      this.dispose();
    }
  }

  setResolution() {}

  resizeRenderer(_: Point2) {}

  dispose() {
    this.disposed = true;
  }
}

// The worlds the editors make in each test of the `describe` calling it, and the renderers of their views
export function trackEditor3dWorlds(): { worlds: GgWorld<any, any>[]; renderers: OffscreenRenderer[] } {
  const made = { worlds: [] as GgWorld<any, any>[], renderers: [] as OffscreenRenderer[] };
  let subscription = GgWorld.worldCreated$.subscribe();
  beforeEach(() => {
    made.worlds = [];
    made.renderers = [];
    subscription = GgWorld.worldCreated$.subscribe(world => made.worlds.push(world));
    spyOn(ThreeSceneComponent.prototype, 'createRenderer').and.callFake(function (
      this: ThreeSceneComponent,
      camera: any,
      canvas?: HTMLCanvasElement,
      options?: any,
    ) {
      const renderer = new OffscreenRenderer(this, camera, canvas, options);
      made.renderers.push(renderer);
      return renderer as any;
    });
  });
  afterEach(() => subscription.unsubscribe());
  return made;
}

describe('ModelEditorComponent', () => {
  let fixture: ComponentFixture<ModelEditorComponent>;
  const made = trackEditor3dWorlds();

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ModelEditorComponent],
      providers: EDITOR_3D_PROVIDERS,
    }).compileComponents();
    fixture = TestBed.createComponent(ModelEditorComponent);
    fixture.detectChanges();
  });

  it('should dispose its world and the renderer of its view when destroyed', async () => {
    const [world] = made.worlds;
    await waitFor(() => made.renderers.length === 1);
    expect(GgWorld.documentWorlds).toContain(world);

    fixture.destroy();
    await waitFor(() => !GgWorld.documentWorlds.includes(world));
    expect(made.renderers[0].disposed).toBeTrue();
  });

  it('should dispose its world when destroyed while setting it up', async () => {
    const [world] = made.worlds;
    fixture.destroy();
    await waitFor(() => world.isInitialized);
    await waitFor(() => !GgWorld.documentWorlds.includes(world));
    expect(made.renderers.every(r => r.disposed)).toBeTrue();
  });

  describe('a drag of vertices', () => {
    // a model of one triangle with a corner at (1, 0, 0)
    const model = (): Group => {
      const root = new Group();
      root.add(
        new Mesh(
          new BufferGeometry().setAttribute(
            'position',
            new BufferAttribute(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]), 3),
          ),
        ),
      );
      return root;
    };
    const vertexX = (root: Object3D) =>
      ((root.children[0] as Mesh).geometry.getAttribute('position') as BufferAttribute).getX(1);
    const handle = (position: number[]) =>
      ({ id: '1', position, rotation: null, label: '' }) as unknown as SpatialHandle;
    let loads: ((object: Object3D) => void)[];
    let host: SpatialEditHost;
    let shown: () => Object3D | null;

    beforeEach(async () => {
      loads = [];
      const component = fixture.componentInstance as any;
      spyOn(component, 'loadObj').and.callFake(() => new Promise(resolve => loads.push(resolve)));
      await waitFor(() => made.renderers.length === 1);
      component.editKind = { kind: 'vertex', title: 'Vertices', deforms_mesh: true };
      host = component.spatialEditHost();
      shown = () => component.modelObject;
      fixture.componentRef.setInput('paths', ['m.obj', 'm.mtl']);
      await waitFor(() => loads.length === 1);
      loads[0](model());
      await waitFor(() => !!shown());
    });

    const drag = (from: number[], to: number[]) => {
      host.previewStart!([handle(from)]);
      host.preview!([{ handle: handle(from), position: new Vector3().fromArray(to), rotation: null }]);
    };

    it('should show the model loaded meanwhile once it ends, the drag deforming the model it started on', async () => {
      const first = shown()!;
      drag([1, 0, 0], [2, 0, 0]);
      fixture.componentRef.setInput('paths', ['m.obj', 'm.mtl']);
      await waitFor(() => loads.length === 2);
      const next = model();
      loads[1](next);
      await new Promise(resolve => setTimeout(resolve, 20));
      expect(shown() === first)
        .withContext('the model the drag started on shown')
        .toBeTrue();
      host.preview!([{ handle: handle([1, 0, 0]), position: new Vector3(4, 0, 0), rotation: null }]);
      expect(vertexX(first)).toBeCloseTo(4, 6);
      host.previewEnd!();
      expect(shown() === next)
        .withContext('the model loaded meanwhile shown')
        .toBeTrue();
    });

    it('should find the vertices a drag moved where it left them, the model not loaded again yet', () => {
      drag([1, 0, 0], [2, 0, 0]);
      host.previewEnd!();
      drag([2, 0, 0], [3, 0, 0]);
      host.previewEnd!();
      expect(vertexX(shown()!)).toBeCloseTo(3, 6);
    });
  });

  it("should name its radio groups apart from another editor's: an editor in a hidden tab keeps its pick", () => {
    const other = TestBed.createComponent(ModelEditorComponent);
    const radioNames = (f: ComponentFixture<ModelEditorComponent>): string[] =>
      Array.from(f.nativeElement.querySelectorAll('input[type=radio]') as NodeListOf<HTMLInputElement>).map(
        input => input.name,
      );
    for (const f of [fixture, other]) {
      f.componentRef.setInput('customControls', [
        {
          title: 'Paint',
          controls: [{ label: 'Colour', type: 'radio', options: ['Red', 'Blue'], value: 'Red', change: () => {} }],
        },
      ]);
      f.detectChanges();
    }
    expect(radioNames(fixture).length).toBe(2);
    expect(radioNames(other).filter(name => radioNames(fixture).includes(name))).toEqual([]);
    other.destroy();
  });
});
