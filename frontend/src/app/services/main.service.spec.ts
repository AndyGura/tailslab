import { Subject } from 'rxjs';
import { MainService } from './main.service';
import { OpenFilesService } from './open-files.service';
import { ApiDelegateService } from './api/api-delegate.service';
import { ArgFile } from './api/base-api-delegate';
import { ChangesService } from './changes.service';
import { Resource } from '../components/editor/types';

const schema = (mro: string, extra: any = {}): any => ({ block_class_mro: `${mro}__DataBlock`, ...extra });

describe('MainService.childResource', () => {
  it('walks to a record in lazy chunks, loading them on the way', async () => {
    const record = schema('Nfs6Ps2TextureInfo__DeclarativeCompoundBlock__CompoundBlock');
    const infos = schema('Nfs6Ps2TextureInfos__ChunkBlock__CompoundBlock', {
      fields: [{ name: 'textures', schema: schema('ArrayBlock', { child_schema: record }) }],
    });
    const chunk = schema('DelegateBlock', { possible_resource_schemas: [schema('ZeroChunk__CompoundBlock'), infos] });
    const pack: Resource = {
      id: 'TEX__chunks/0/data',
      name: 'TRACK',
      schema: schema('Nfs6Ps2TexturePack__CompoundBlock', {
        fields: [{ name: 'sub_chunks', schema: schema('ArrayBlock', { child_schema: chunk }) }],
      }),
      data: {
        sub_chunks: [
          { choice_index: 0, data: {} },
          { choice_index: 1, data: { chunk_id: 1, __lazy__: true } },
        ],
      },
    };
    const loadLazyPart = jasmine
      .createSpy('loadLazyPart')
      .and.returnValue(Promise.resolve({ chunk_id: 1, textures: [{ name: 'A' }, { name: 'B' }] }));
    const api = {
      getGeneralConfig: () => new Promise(() => {}),
      openArgFile$: new Subject(),
      setActiveFile: () => Promise.resolve(),
      loadLazyPart,
    } as unknown as ApiDelegateService;
    const service = new MainService(
      api,
      { filesToOpen$: new Subject() } as unknown as ChangesService,
      new OpenFilesService(),
    );
    const texture = await service.childResource(pack, 'sub_chunks/1/data/textures/1');
    expect(loadLazyPart).toHaveBeenCalledOnceWith('TEX__chunks/0/data/sub_chunks/1/data');
    expect(texture.id).toBe('TEX__chunks/0/data/sub_chunks/1/data/textures/1');
    expect(texture.data).toEqual({ name: 'B' });
    expect(texture.schema).toBe(record);
  });
});

describe('MainService tabs', () => {
  let api: any;
  let changes: any;
  let files: OpenFilesService;
  let service: MainService;
  const resource = (path: string, data: any = {}) => ({ id: path, name: path, schema: { block_class_mro: 'X' }, data });

  beforeEach(() => {
    api = {
      getGeneralConfig: () => new Promise(() => {}),
      openArgFile$: new Subject<ArgFile>(),
      setActiveFile: jasmine.createSpy('setActiveFile').and.returnValue(Promise.resolve()),
      openFile: jasmine.createSpy('openFile').and.callFake((path: string) => Promise.resolve(resource(path))),
      saveFile: jasmine.createSpy('saveFile').and.returnValue(Promise.resolve({ data: { saved: true }, size: 3 })),
      closeFile: jasmine.createSpy('closeFile').and.returnValue(Promise.resolve({ success: true })),
    };
    changes = {
      filesToOpen$: new Subject<string[]>(),
      settled: () => Promise.resolve(),
      syncState: jasmine.createSpy('syncState').and.returnValue(Promise.resolve()),
      changeCount: () => 0,
    };
    files = new OpenFilesService();
    service = new MainService(api, changes, files);
  });

  it('opens a file in a tab, an open one again in its tab', async () => {
    await service.openFile('/a/A.FSH');
    await service.openFile('/a/B.FSH');
    expect(files.tabs.map(t => t.id)).toEqual(['/a/A.FSH', '/a/B.FSH']);
    expect(files.activeId$.value).toBe('/a/B.FSH');
    await service.openFile('/a/A.FSH');
    expect(api.openFile).toHaveBeenCalledTimes(2);
    expect(files.activeId$.value).toBe('/a/A.FSH');
    expect(service.resource$.value?.id).toBe('/a/A.FSH');
  });

  it('opens the files the OS hands over in new tabs, their changes taken from the backend', async () => {
    api.openArgFile$.next({ path: '/a/C.FSH', restored: false });
    await new Promise(r => setTimeout(r));
    expect(files.tab('/a/C.FSH')).toBeTruthy();
    expect(api.openFile).toHaveBeenCalledWith('/a/C.FSH', false, true);
    expect(changes.syncState).toHaveBeenCalled();
  });

  it('opens the tabs of a page loaded again without listing them in the recent files', async () => {
    api.openArgFile$.next({ path: '/a/C.FSH', restored: true });
    await new Promise(r => setTimeout(r));
    expect(files.tab('/a/C.FSH')).toBeTruthy();
    expect(api.openFile).toHaveBeenCalledOnceWith('/a/C.FSH', false, false);
  });

  it('reads a file again when a change of it was made while it was read', async () => {
    let count = 0;
    changes.changeCount = () => count;
    api.openFile.and.callFake((path: string) => {
      // the first read: a change of the file made meanwhile, the tab without its data yet
      const data = { read: api.openFile.calls.count() };
      if (data.read === 1) count++;
      return Promise.resolve(resource(path, data));
    });
    await service.openFile('/a/A.COL');
    expect(api.openFile.calls.allArgs()).toEqual([
      ['/a/A.COL', false, true],
      ['/a/A.COL', false, false],
    ]);
    expect(files.tab('/a/A.COL')!.resource!.data).toEqual({ read: 2 });
  });

  it('lets the backend close a file whose tab was closed while it opened', async () => {
    let read!: () => void;
    api.openFile.and.callFake((path: string) => new Promise(resolve => (read = () => resolve(resource(path)))));
    const opening = service.openFile('/a/A.FSH');
    await new Promise(r => setTimeout(r));
    files.remove('/a/A.FSH');
    read();
    await expectAsync(opening).toBeRejected();
    expect(api.closeFile).toHaveBeenCalledOnceWith('/a/A.FSH');
    expect(files.tab('/a/A.FSH')).toBeNull();
  });

  it('tells the backend the active tab', async () => {
    await service.openFile('/a/A.FSH');
    await service.openFile('/a/B.FSH');
    expect(api.setActiveFile).toHaveBeenCalledWith('/a/B.FSH');
    files.activate('/a/A.FSH');
    expect(api.setActiveFile).toHaveBeenCalledWith('/a/A.FSH');
  });

  it('opens a file a change changed beside the active tab', async () => {
    await service.openFile('/a/A.TRK');
    const told = jasmine.createSpy('openedForChange');
    service.openedForChange$.subscribe(told);
    changes.filesToOpen$.next(['/a/A.COL']);
    await new Promise(r => setTimeout(r));
    expect(files.tab('/a/A.COL')).toBeTruthy();
    expect(files.activeId$.value).toBe('/a/A.TRK');
    expect(api.openFile).toHaveBeenCalledWith('/a/A.COL', false, false);
    expect(told).toHaveBeenCalledTimes(1);
  });

  it('saves and closes the file of one tab', async () => {
    await service.openFile('/a/A.FSH');
    await service.openFile('/a/B.FSH');
    expect(await service.saveResource('/a/A.FSH')).toBe(3);
    expect(api.saveFile).toHaveBeenCalledOnceWith('/a/A.FSH');
    expect(files.tab('/a/A.FSH')!.resource!.data).toEqual({ saved: true });
    await service.closeTab('/a/B.FSH');
    expect(api.closeFile).toHaveBeenCalledOnceWith('/a/B.FSH');
    expect(files.tabs.map(t => t.id)).toEqual(['/a/A.FSH']);
    expect(files.activeId$.value).toBe('/a/A.FSH');
  });

  it('reveals a resource of another file: its tab opened and the resource asked for', async () => {
    await service.revealResource('/a/TEX.BIN__chunks/3/data');
    expect(files.activeId$.value).toBe('/a/TEX.BIN');
    expect(service.reveal$.value).toBe('/a/TEX.BIN__chunks/3/data');
  });
});
