import { SimpleChange } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { GgWorld } from '@gg-web-engine/core';
import { Subject } from 'rxjs';
import { MeshBasicMaterial, Texture, TextureLoader } from 'three';
import { TrackMapBlockUiComponent } from './track-map.block-ui.component';
import { ChangesService } from '../../../../services/changes.service';
import { MainService } from '../../../../services/main.service';
import {
  EDITOR_3D_PROVIDERS,
  trackEditor3dWorlds,
  waitFor,
} from '../../common/model-editor/model-editor.component.spec';

describe('TrackMapBlockUiComponent', () => {
  let fixture: ComponentFixture<TrackMapBlockUiComponent>;
  const made = trackEditor3dWorlds();

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [TrackMapBlockUiComponent],
      providers: EDITOR_3D_PROVIDERS,
    }).compileComponents();
    fixture = TestBed.createComponent(TrackMapBlockUiComponent);
    fixture.detectChanges();
  });

  it('should dispose its world, the renderer of its view and the sky texture when destroyed', async () => {
    const [world] = made.worlds;
    await waitFor(() => made.renderers.length === 1);
    expect(GgWorld.documentWorlds).toContain(world);
    const sky = new Texture();
    const disposed = spyOn(sky, 'dispose');
    (fixture.componentInstance as any).setSkyTexture(sky);

    fixture.destroy();
    await waitFor(() => !GgWorld.documentWorlds.includes(world));
    expect(made.renderers[0].disposed).toBeTrue();
    expect(disposed).toHaveBeenCalled();
  });

  it('should dispose its world when destroyed while setting it up', async () => {
    const [world] = made.worlds;
    fixture.destroy();
    await waitFor(() => world.isInitialized);
    await waitFor(() => !GgWorld.documentWorlds.includes(world));
    expect(made.renderers.every(r => r.disposed)).toBeTrue();
  });

  it('should give back the sky texture it replaces', async () => {
    await waitFor(() => made.renderers.length === 1);
    const component = fixture.componentInstance as any;
    const first = new Texture();
    const second = new Texture();
    const disposed = spyOn(first, 'dispose');
    component.setSkyTexture(first);
    component.setSkyTexture(first);
    expect(disposed).not.toHaveBeenCalled();
    component.setSkyTexture(second);
    expect(disposed).toHaveBeenCalledTimes(1);
    expect((component.skySphere.object3D.nativeMesh.material as MeshBasicMaterial).map).toBe(second);
  });

  it("should keep its map when the same track's data comes again, reloading the chunks it changed", async () => {
    await waitFor(() => made.renderers.length === 1);
    const component = fixture.componentInstance as any;
    const loadPreview = spyOn(component, 'loadPreview').and.resolveTo();
    const loadTerrainChunks = spyOn(component, 'loadTerrainChunks').and.resolveTo();
    spyOn(component, 'linkedTextureArchive').and.resolveTo(null);
    const loadTextureArchive = spyOn(component, 'loadTextureArchive').and.resolveTo();
    const refreshChangedChunks = spyOn(component, 'refreshChangedChunks').and.resolveTo();
    const schema = { block_class_mro: 'FrdMap__DeclarativeCompoundBlock' };
    const opened = { blocks: [] };
    Object.assign(component, { resourceId: 'TR00.FRD', resourceSchema: schema, resourceData: opened });
    component.ngOnChanges({
      resourceId: new SimpleChange(undefined, 'TR00.FRD', true),
      resourceSchema: new SimpleChange(undefined, schema, true),
      resourceData: new SimpleChange(undefined, opened, true),
    });
    await waitFor(() => loadTextureArchive.calls.count() === 1);
    expect(loadTerrainChunks).toHaveBeenCalledTimes(1);
    // the map shown (a stand-in, the world paused: nothing is drawn here)
    component.world.pauseWorld();
    component.map = {};

    // saved: the tab's data is what the backend read back
    const saved = { blocks: [] };
    component.resourceData = saved;
    component.ngOnChanges({ resourceData: new SimpleChange(opened, saved, false) });
    await waitFor(() => refreshChangedChunks.calls.count() === 1);
    expect(loadTerrainChunks).toHaveBeenCalledTimes(1);
    expect(loadPreview).not.toHaveBeenCalled();
    component.map = null;
  });

  it('should reload its chunks after a change of its file or of a file it links only', async () => {
    await waitFor(() => made.renderers.length === 1);
    const component = fixture.componentInstance as any;
    component.world.pauseWorld();
    const refreshChangedChunks = spyOn(component, 'refreshChangedChunks').and.resolveTo();
    // the linked files panel's own load (of no resource here) keeps the files set below
    spyOn(component, 'onLinkedFilesLoaded');
    Object.assign(component, {
      resourceId: 'g/TR00.FRD',
      adapter: {},
      linkedFiles: [
        { key: 'col', path: 'g/TR00.COL', folder: false },
        { key: 'speeds', path: null, folder: false },
        { key: 'level', path: 'g/level01', folder: true },
      ],
    });
    const change$ = TestBed.inject(ChangesService).change$;
    const after = async (id: string) => {
      const count = refreshChangedChunks.calls.count();
      change$.next(id);
      await new Promise(resolve => setTimeout(resolve, 250));
      return refreshChangedChunks.calls.count() - count;
    };
    // an image or a car in another tab
    expect(await after('g/SKY.FSH__children/0')).toBe(0);
    expect(await after('g/TR00.COL.bak')).toBe(0);
    expect(await after('g/level010/comp01.viv')).toBe(0);
    // the track, its COL, a compartment of its level folder
    expect(await after('g/TR00.FRD__blocks/3/vertices/2')).toBe(1);
    expect(await after('g/TR00.COL__extrablocks/2')).toBe(1);
    expect(await after('g/level01/comp01.viv__children/0')).toBe(1);
  });

  it('should let go of a map it unloads', async () => {
    await waitFor(() => made.renderers.length === 1);
    const component = fixture.componentInstance as any;
    component.world.pauseWorld();
    // stand-ins of the maps, nothing drawn
    spyOn(component.world, 'addEntity');
    spyOn(component.world, 'removeEntity');
    const standIn = () => ({
      sceneOptionsChanged$: new Subject<void>(),
      chunksChanged$: new Subject<unknown>(),
      sceneOptions: () => [],
      dispose: jasmine.createSpy('dispose'),
    });
    const maps = [standIn(), standIn()];
    Object.assign(component, {
      resourceData: {},
      adapter: { mapEntity: () => maps.shift() },
      terrainChunksObjLocation: 'g/T/',
      chunkPositions: [{ x: 0, y: 0, z: 0 }],
    });
    await component.loadPreview();
    const first = component.map;
    expect(first.sceneOptionsChanged$.observed).toBeTrue();
    expect(first.chunksChanged$.observed).toBeTrue();

    // another map (a linked file picked, the assets refreshed, every section toggled)
    await component.loadPreview();
    expect(first.dispose).toHaveBeenCalled();
    expect(first.sceneOptionsChanged$.observed).toBeFalse();
    expect(first.chunksChanged$.observed).toBeFalse();
    expect(component.map.chunksChanged$.observed).toBeTrue();
    component.map = null;
  });

  it('should go home to the start, the first road point, without a home view of its adapter', async () => {
    await waitFor(() => made.renderers.length === 1 && !!(fixture.componentInstance as any).controller);
    const component = fixture.componentInstance as any;
    component.world.pauseWorld();
    // a track far from the origin (NFS4 Atlantic: its nearest slice 254 m away)
    component.splinePoints = [0, 1, 2, 3, 4, 5].map(i => ({
      position: { x: 300 + 10 * i, y: 0, z: 200 },
      orientation: 0,
    }));
    component.area$.next(4);

    component.placeRendererAtHome();
    expect(component.area$.value).toBe(0);
    const at = component.renderer.position;
    expect(Math.hypot(at.x, at.y)).toBeGreaterThan(300);
  });

  it('should show the icons of the chunks loaded while their kind was switched off once it is switched on', async () => {
    await waitFor(() => made.renderers.length === 1);
    const component = fixture.componentInstance as any;
    component.world.pauseWorld();
    const api = TestBed.inject(MainService).api as any;
    api.spatialHandles = jasmine.createSpy('spatialHandles').and.resolveTo([{ id: 'l0', chunk: 0, position: {} }]);
    try {
      const node = {};
      Object.assign(component, {
        resourceId: 'g/TR00.FRD',
        iconKinds: [{ kind: 'lights', icon: 'lightbulb' }],
        // a stand-in of the map with one chunk loaded
        map: { loadedChunks: new Map([[node, 'fingerprint']]) },
      });
      component.chunkIndices.set(node, 0);
      // the lights switched off while the chunk loads
      component.toggleIconKind('lights');
      await component.syncHandles();
      expect(api.spatialHandles).not.toHaveBeenCalled();

      component.toggleIconKind('lights');
      await waitFor(() => api.spatialHandles.calls.count() === 1);
      expect(api.spatialHandles).toHaveBeenCalledWith('g/TR00.FRD', 'lights', [0]);
      await waitFor(() => component.iconHandles.get('lights').get(0)?.length === 1);
    } finally {
      delete api.spatialHandles;
      component.map = null;
    }
  });

  it("should edit a kind of polygons: their vertices moved, the adapter's properties of the selected ones", async () => {
    await waitFor(() => made.renderers.length === 1);
    const component = fixture.componentInstance as any;
    component.world.pauseWorld();
    await waitFor(() => !!component.spatialEdit);
    const api = TestBed.inject(MainService).api as any;
    const vertex = (id: string, position: number[]) => ({ id, chunk: 0, position, rotation: null, label: id });
    const vertices = [vertex('a', [0, 0, 0]), vertex('b', [1, 0, 0]), vertex('c', [0, 1, 0])];
    const polygon = {
      id: 'p',
      chunk: 0,
      position: [0, 0, 0],
      rotation: null,
      label: 'Polygon p',
      corners: vertices.map(v => v.position),
      vertices: ['a', 'b', 'c'],
    };
    api.spatialHandles = jasmine
      .createSpy('spatialHandles')
      .and.callFake((_: string, kind: string) => Promise.resolve(kind === 'terrain_vertex' ? vertices : [polygon]));
    api.spatialMove = jasmine.createSpy('spatialMove').and.resolveTo({ handles: vertices, changed: true });
    const vertexKind = { kind: 'terrain_vertex', title: 'Terrain', translate_axes: 'xyz', rotate_axes: 'xyz' };
    const polygonKind = { ...vertexKind, kind: 'terrain_polygon', title: 'Polygons', polygons_of: 'terrain_vertex' };
    class PolygonPanel {}
    const polygonComponent = jasmine.createSpy('polygonComponent').and.returnValue(PolygonPanel);
    try {
      const node = {};
      Object.assign(component, {
        resourceId: 'g/AL1.TRI',
        resourceData: {},
        spatialKinds: [vertexKind, polygonKind],
        adapter: { hasSkybox: false, polygonComponent },
        map: { loadedChunks: new Map([[node, 'fingerprint']]) },
      });
      component.chunkIndices.set(node, 0);
      // the vertex mode loads no polygons
      component.setEditKind(vertexKind);
      await component.syncHandles();
      expect(api.spatialHandles.calls.allArgs()).toEqual([['g/AL1.TRI', 'terrain_vertex', [0]]]);
      expect(component.spatialEdit.polygons).toEqual([]);

      component.setEditKind(polygonKind);
      await component.syncHandles();
      expect(api.spatialHandles.calls.allArgs().slice(1)).toEqual([
        ['g/AL1.TRI', 'terrain_vertex', [0]],
        ['g/AL1.TRI', 'terrain_polygon', [0]],
      ]);
      expect(component.spatialEdit.polygons.map((p: any) => p.id)).toEqual(['p']);
      component.spatialEdit.selectById('p');
      expect(component.selection.map((h: any) => h.id)).toEqual(['a', 'b', 'c']);
      expect(component.polygonSelection.map((h: any) => h.id)).toEqual(['p']);
      expect(component.selectionSummary).toBe('1 terrain polygon');
      await waitFor(() => !!component.polygonSection);
      expect(polygonComponent).toHaveBeenCalledWith('terrain_polygon');
      expect(component.polygonSection.component).toBe(PolygonPanel);
      expect(component.selectionPanels).toEqual([]);

      // the vertices are what moves
      await component.spatialEdit.moveSelection(component.spatialEdit.pivotPosition.setZ(1), null);
      expect(api.spatialMove).toHaveBeenCalledWith('g/AL1.TRI', 'terrain_vertex', jasmine.any(Array));
    } finally {
      delete api.spatialHandles;
      delete api.spatialMove;
      component.map = null;
    }
  });

  it('should read the handles of every chunk again after a change of a kind moving other handles', async () => {
    await waitFor(() => made.renderers.length === 1);
    const component = fixture.componentInstance as any;
    component.world.pauseWorld();
    await waitFor(() => !!component.spatialEdit);
    const api = TestBed.inject(MainService).api as any;
    const point = (id: string, chunk: number, x: number) => ({
      id,
      chunk,
      position: [x, 0, 0],
      rotation: null,
      label: id,
    });
    // a path's end in chunk 0 and the end of another path joined to it in chunk 1
    let points = [point('0/16', 0, 99.5), point('1/0', 1, 100)];
    api.spatialHandles = jasmine
      .createSpy('spatialHandles')
      .and.callFake((_: string, __: string, chunks: number[]) =>
        Promise.resolve(points.filter(p => chunks.includes(p.chunk))),
      );
    const kind = { kind: 'path_point', title: 'AI paths', translate_axes: 'xyz', rotate_axes: '', moves_others: true };
    try {
      const nodes = [{}, {}];
      Object.assign(component, {
        resourceId: 'g/aipaths.dat',
        resourceData: {},
        spatialKinds: [kind],
        adapter: { hasSkybox: false },
        map: { loadedChunks: new Map(nodes.map(node => [node, 'fingerprint'])) },
      });
      nodes.forEach((node, i) => component.chunkIndices.set(node, i));
      component.setEditKind(kind);
      await component.syncHandles();
      expect(api.spatialHandles.calls.allArgs()).toEqual([['g/aipaths.dat', 'path_point', [0, 1]]]);

      // both ends moved into chunk 1 by a change that reloads no chunk, nothing selected
      points = [point('0/16', 1, 110), point('1/0', 1, 110)];
      component.markChangedHandleChunks();
      await component.syncHandles();
      expect(api.spatialHandles.calls.allArgs()).toEqual([
        ['g/aipaths.dat', 'path_point', [0, 1]],
        ['g/aipaths.dat', 'path_point', [0, 1]],
      ]);
      expect(component.spatialEdit.handles.map((h: any) => [h.id, h.position[0]])).toEqual([
        ['0/16', 110],
        ['1/0', 110],
      ]);
    } finally {
      delete api.spatialHandles;
      component.map = null;
    }
  });

  it("should load its texture archive's sky again after the archive's images changed", async () => {
    await waitFor(() => made.renderers.length === 1);
    const component = fixture.componentInstance as any;
    component.world.pauseWorld();
    spyOn(component, 'loadPreview').and.resolveTo();
    const api = TestBed.inject(MainService).api as any;
    api.serializeResource = jasmine.createSpy('serializeResource').and.resolveTo(['res/AL1.FAM/spherical.png']);
    const loaded = spyOn(TextureLoader.prototype, 'loadAsync').and.resolveTo(new Texture());
    try {
      // exported again after its horizon image changed in the FAM's tab (`refreshAssets`)
      Object.assign(component, { adapter: { hasSkybox: true, textureArchive: 'fam' }, assetsVersion: 2 });
      await component.loadTextureArchive('g/AL1.FAM', ++component.loadToken);
      expect(loaded).toHaveBeenCalledOnceWith('res/AL1.FAM/spherical.png?t=2');
    } finally {
      delete api.serializeResource;
    }
  });

  it('should show the texture archive picked last, whichever export finishes last', async () => {
    await waitFor(() => made.renderers.length === 1 && !!(fixture.componentInstance as any).controller);
    const component = fixture.componentInstance as any;
    component.world.pauseWorld();
    const loadPreview = spyOn(component, 'loadPreview').and.resolveTo();
    spyOn(component, 'onLinkedFilesLoaded');
    const api = TestBed.inject(MainService).api as any;
    api.serializeChunks = jasmine.createSpy('serializeChunks').and.resolveTo({ files: [], path: 'res/TR00.TRI/' });
    // the archives' exports answered when the test says
    const exports: ((files: string[]) => void)[] = [];
    api.serializeResource = jasmine
      .createSpy('serializeResource')
      .and.callFake(() => new Promise<string[]>(resolve => exports.push(resolve)));
    try {
      Object.assign(component, { resourceId: 'g/TR00.TRI', adapter: { textureArchive: 'fam' } });
      const picked = (path: string) => [{ key: 'fam', path, folder: false }];
      const first = component.onLinkedFilesChanged(picked('g/A.FAM'));
      await waitFor(() => exports.length === 1);
      // B picked while A's archive is exported
      const second = component.onLinkedFilesChanged(picked('g/B.FAM'));
      await waitFor(() => exports.length === 2);
      // B's export comes back first, A's after it
      exports[1]([]);
      await second;
      exports[0]([]);
      await first;
      expect(component.textureArchivePath$.value).toBe('g/B.FAM');
      expect(loadPreview).toHaveBeenCalledTimes(1);
      expect(component.previewLoading$.value).toBeFalse();
    } finally {
      delete api.serializeChunks;
      delete api.serializeResource;
    }
  });

  it('should load the texture archive of a track opened when its data comes again during the first load', async () => {
    await waitFor(() => made.renderers.length === 1 && !!(fixture.componentInstance as any).controller);
    const component = fixture.componentInstance as any;
    component.world.pauseWorld();
    spyOn(component, 'loadPreview').and.resolveTo();
    spyOn(component, 'linkedTextureArchive').and.resolveTo('g/TR00.QFS');
    const loadTextureArchive = spyOn(component, 'loadTextureArchive').and.callThrough();
    spyOn(component, 'onLinkedFilesLoaded');
    const api = TestBed.inject(MainService).api as any;
    api.serializeResource = jasmine.createSpy('serializeResource').and.resolveTo([]);
    // the first export answered when the test says
    let firstExport: (result: { files: string[]; path: string }) => void = () => {};
    api.serializeChunks = jasmine
      .createSpy('serializeChunks')
      .and.returnValues(new Promise(resolve => (firstExport = resolve)), Promise.resolve({ files: [], path: 'r/' }));
    try {
      const schema = { block_class_mro: 'FrdMap__DeclarativeCompoundBlock' };
      const opened = { blocks: [] };
      Object.assign(component, { resourceId: 'g/TR00.FRD', resourceSchema: schema, resourceData: opened });
      component.ngOnChanges({
        resourceId: new SimpleChange(undefined, 'g/TR00.FRD', true),
        resourceSchema: new SimpleChange(undefined, schema, true),
        resourceData: new SimpleChange(undefined, opened, true),
      });
      // the data again before the first export came back (no map yet)
      const again = { blocks: [] };
      component.resourceData = again;
      component.ngOnChanges({ resourceData: new SimpleChange(opened, again, false) });
      await waitFor(() => loadTextureArchive.calls.count() === 1);
      firstExport({ files: [], path: 'r/' });
      await waitFor(() => component.textureArchivePath$.value === 'g/TR00.QFS');
      expect(loadTextureArchive).toHaveBeenCalledTimes(1);
    } finally {
      delete api.serializeChunks;
      delete api.serializeResource;
    }
  });
});
