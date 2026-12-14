import { NgZone } from '@angular/core';
import { BehaviorSubject, Subject } from 'rxjs';
import { ChangesService } from './changes.service';
import { OpenFilesService } from './open-files.service';

describe('ChangesService', () => {
  let service: ChangesService;
  let resolveFeUpdate: (() => void)[];
  let state: { local_revision: number; unsaved_files: string[] };
  let api: any;
  let files: OpenFilesService;

  const openTab = (id: string, data: any) =>
    files.add({ id, path: id, resource: { id, name: id, schema: {}, data }, error: null }, true);

  beforeEach(() => {
    resolveFeUpdate = [];
    state = { local_revision: 0, unsaved_files: [] };
    api = {
      onAppendChanges$: new Subject(),
      onFeUpdate: jasmine
        .createSpy('onFeUpdate')
        .and.callFake(() => new Promise<void>(resolve => resolveFeUpdate.push(resolve))),
      changesState: jasmine.createSpy('changesState').and.callFake(() => Promise.resolve(state)),
      getChanges: () => Promise.resolve([]),
    };
    files = new OpenFilesService();
    openTab('f', { b: { a: 1 } });
    service = new ChangesService(api, { run: (fn: () => void) => fn() } as NgZone, files);
  });

  it('settles once the backend has every change', async () => {
    let settled = false;
    service.appendChanges({ timestamp: 0, op: 'set', id: 'f__b/a', oldValue: 1, newValue: 2 }).then();
    service.settled().then(() => (settled = true));
    await Promise.resolve();
    expect(settled).toBeFalse();

    state = { local_revision: 1, unsaved_files: ['f'] };
    resolveFeUpdate.forEach(r => r());
    await service.settled();
    expect(settled).toBeTrue();
    expect(service.hasUnsavedChanges$.value).toBeTrue();
    expect(service.isUnsaved('f')).toBeTrue();
  });

  it('undoes and drops a change the backend refuses', async () => {
    const data = files.tab('f')!.resource!.data;
    const changed = jasmine.createSpy('change$');
    service.change$.subscribe(changed);
    api.onFeUpdate.and.callFake(() => Promise.reject(new Error('not found')));
    await expectAsync(
      service.appendChanges({ timestamp: 0, op: 'set', id: 'f__b/a', oldValue: 1, newValue: 2 }),
    ).toBeRejected();
    expect(data.b.a).toBe(1);
    expect(service.changes.length).toBe(0);
    // the panels told of the change, then to read the value again
    expect(changed.calls.allArgs()).toEqual([['f__b/a'], ['f__b/a']]);
  });

  it("takes the backend's history again when a change of the backend arrived while it was asked for", async () => {
    const change = { id: 'f__b/a', timestamp: 0, op: 'set', oldValue: 1, newValue: 2 } as any;
    let calls = 0;
    api.getChanges = () => {
      calls++;
      if (calls === 1) {
        // the change reaches the page before the answer, which lacks it
        api.onAppendChanges$.next([[change]]);
        return Promise.resolve([]);
      }
      return Promise.resolve([change]);
    };
    state = { local_revision: 1, unsaved_files: ['f'] };
    await service.syncState();
    expect(calls).toBe(2);
    expect(service.changes.length).toBe(1);
  });

  it('settles at once without pending calls', async () => {
    await service.settled();
    expect(service.hasUnsavedChanges$.value).toBeFalse();
  });

  it('applies backend changes, skipping the parts this window has not loaded', () => {
    const data = {
      children: [
        { alias: 'pal', __lazy__: true },
        { alias: 'horz', item: { data: { width: 1 } } },
      ],
    };
    files.remove('f');
    openTab('f', data);
    api.onAppendChanges$.next([
      [
        {
          id: '',
          timestamp: 0,
          op: 'bundle',
          changes: [
            { id: 'f__children/0/item/data/width', timestamp: 0, op: 'set', oldValue: 1, newValue: 2 },
            { id: 'f__children/0/item', timestamp: 0, op: 'set', oldValue: {}, newValue: { data: {} } },
            { id: 'f__children/0/alias', timestamp: 0, op: 'set', oldValue: 'pal', newValue: '!PAL' },
            { id: 'f__children/1/item/data/width', timestamp: 0, op: 'set', oldValue: 1, newValue: 3 },
            { id: 'f__children', timestamp: 0, op: 'array_insert', index: 2, value: { alias: 'sun' } },
          ],
        },
      ],
    ]);
    expect(data.children[0]).toEqual({ alias: '!PAL', __lazy__: true });
    expect(data.children[1].item!.data.width).toBe(3);
    expect(data.children.map(c => c.alias)).toEqual(['!PAL', 'horz', 'sun']);
  });

  it('applies a change to the data of the tab of its file and asks a tab for a file without one', async () => {
    const other = { text: 'x' };
    openTab('g', other);
    files.activate('f');
    const asked = jasmine.createSpy('filesToOpen');
    service.filesToOpen$.subscribe(asked);
    api.onAppendChanges$.next([
      [
        {
          id: '',
          timestamp: 0,
          op: 'bundle',
          changes: [
            { id: 'g__text', timestamp: 0, op: 'set', oldValue: 'x', newValue: 'y' },
            { id: 'h__text', timestamp: 0, op: 'set', oldValue: 'a', newValue: 'b' },
          ],
        },
      ],
    ]);
    expect(other.text).toBe('y');
    // once the backend has the change
    await Promise.resolve();
    expect(asked).toHaveBeenCalledOnceWith(['h']);
  });

  it('tells the unsaved state of the active tab', async () => {
    openTab('g', {});
    state = { local_revision: 0, unsaved_files: ['g'] };
    await service.syncState();
    expect(service.hasUnsavedChanges$.value).toBeTrue();
    files.activate('f');
    expect(service.hasUnsavedChanges$.value).toBeFalse();
  });

  it('undoes the last change whatever its file, telling its files and the tab it was made in', async () => {
    const other = { text: 'x' };
    openTab('g', other);
    files.activate('f');
    service.appendChanges({ id: 'g__text', timestamp: 0, op: 'set', oldValue: 'x', newValue: 'y' }).then();
    state = { local_revision: 1, unsaved_files: ['g'] };
    resolveFeUpdate.forEach(r => r());
    await service.settled();
    const undo = service.undo();
    await Promise.resolve();
    state = { local_revision: 0, unsaved_files: [] };
    resolveFeUpdate.forEach(r => r());
    expect(await undo).toEqual({ origin: 'f', files: ['g'] });
    expect(other.text).toBe('x');
  });

  it("knows the tab of a change the backend made after the history is taken again from the backend's copy", async () => {
    openTab('g', { text: 'x' });
    files.activate('f');
    // a world's object moved: a change of its stream file only, made by the backend
    const change = {
      id: '',
      timestamp: 7,
      op: 'bundle',
      changes: [{ id: 'g__text', timestamp: 7, op: 'set', oldValue: 'x', newValue: 'y' }],
    };
    api.onAppendChanges$.next([[change]]);
    // the stream file's tab opened (beside the active one): the history taken from the backend, copies of the changes
    api.getChanges = () => Promise.resolve([JSON.parse(JSON.stringify(change))]);
    state = { local_revision: 1, unsaved_files: ['g'] };
    await service.syncState();
    files.activate('g');
    const undo = service.undo();
    await Promise.resolve();
    state = { local_revision: 0, unsaved_files: [] };
    resolveFeUpdate.forEach(r => r());
    expect(await undo).toEqual({ origin: 'f', files: ['g'] });
  });
});
