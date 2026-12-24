import { Injectable } from '@angular/core';
import { BehaviorSubject, distinctUntilChanged, map, Observable, Subject } from 'rxjs';
import { ApiDelegateService } from './api/api-delegate.service';
import { CustomAction, Resource, ResourceError } from '../components/editor/types';
import { ChangesService } from './changes.service';
import { isLazyStub, keepLazyLabel, LAZY_MARKER } from '../utils/lazy';
import { getChildResource } from '../utils/get-child-resource';
import { FileTab, OpenFilesService } from './open-files.service';
import { idToPath, pathToId, splitId } from '../utils/join-id';
import { moreDecimals$ } from '../utils/decimals';

export type OpenFileOptions = {
  // read it from the disk again: its changes are dropped
  forceReload?: boolean;
  // made the active tab (a file a change of another tab changed opens beside it)
  activate?: boolean;
  // listed in the recent files
  recent?: boolean;
};

@Injectable({
  providedIn: 'root',
})
export class MainService {
  // the active tab's file: its data, or why it could not be read
  resource$: BehaviorSubject<Resource | null> = new BehaviorSubject<Resource | null>(null);
  error$: BehaviorSubject<ResourceError | null> = new BehaviorSubject<ResourceError | null>(null);
  // the active tab's file path
  activePath$: Observable<string | null>;

  customActionRunning$: BehaviorSubject<boolean> = new BehaviorSubject<boolean>(false);
  isSaving$: BehaviorSubject<boolean> = new BehaviorSubject<boolean>(false);

  public hideHiddenFields$: BehaviorSubject<boolean> = new BehaviorSubject<boolean>(true);
  // View → More Decimals (utils/decimals.ts)
  public readonly moreDecimals$: BehaviorSubject<boolean> = moreDecimals$;
  public focusedResourceId$: BehaviorSubject<string | null> = new BehaviorSubject<string | null>(null);
  // a resource to show (`revealResource`): the editors on its way select it (an archive its entry)
  public reveal$: BehaviorSubject<string | null> = new BehaviorSubject<string | null>(null);
  // files opened in a tab because a change of another tab changed them (the user is told)
  public openedForChange$: Subject<FileTab[]> = new Subject();

  // lazy parts being loaded, by id: one backend call per part however many components show it
  private readonly lazyLoads: Map<string, Promise<void>> = new Map();
  // tabs being opened, by file id
  private readonly opening: Map<string, Promise<FileTab>> = new Map();

  constructor(
    public readonly api: ApiDelegateService,
    public readonly changes: ChangesService,
    public readonly files: OpenFilesService,
  ) {
    this.api.getGeneralConfig().then(config => {
      this.hideHiddenFields$.next(!config.show_hidden_fields);
      this.hideHiddenFields$.subscribe(async hide => {
        const currentConfig = await this.api.getGeneralConfig();
        if (currentConfig.show_hidden_fields !== !hide) {
          await this.api.patchGeneralConfig({ show_hidden_fields: !hide });
        }
      });
      this.moreDecimals$.next(!!config.more_decimals);
      this.moreDecimals$.subscribe(async more => {
        const currentConfig = await this.api.getGeneralConfig();
        if (!!currentConfig.more_decimals !== more) {
          await this.api.patchGeneralConfig({ more_decimals: more });
        }
      });
    });
    this.activePath$ = this.files.activeTab$.pipe(map(tab => tab?.path || null));
    this.activePath$.pipe(distinctUntilChanged()).subscribe(path => this.api.setActiveFile(path).then());
    this.files.activeTab$.subscribe(tab => {
      if (this.resource$.value !== (tab?.resource || null)) this.resource$.next(tab?.resource || null);
      if (this.error$.value !== (tab?.error || null)) this.error$.next(tab?.error || null);
    });
    // the OS or another launch opens a file: a new tab. The backend also opens the files of the tabs again when the page
    // loads again (the dev server's reload after a rebuild), not listed in the recent files again: their changes are
    // its history, taken again
    this.api.openArgFile$.subscribe(({ path, restored }) =>
      this.openFile(path, { recent: !restored }).then(
        () => this.changes.syncState(),
        err => console.warn('Could not open', path, err),
      ),
    );
    this.changes.filesToOpen$.subscribe(ids => this.openForChange(ids).then());
  }

  get activeTab(): FileTab | null {
    return this.files.activeTab;
  }

  // the tab of the file holding a resource (its file's data)
  public fileResource(resourceId: string): Resource | null {
    return this.files.tabOfResource(resourceId)?.resource || null;
  }

  /**
   * Opens a file in a tab, or makes its tab the active one when it is open already (with `forceReload` its data is
   * read from the disk again, its changes dropped)
   */
  public async openFile(path: string, options: OpenFileOptions = {}): Promise<FileTab> {
    const { forceReload = false, activate = true, recent = true } = options;
    const id = pathToId(path);
    const existing = this.files.tab(id);
    if (existing && !forceReload) {
      if (activate) this.files.activate(id);
      return existing;
    }
    const pending = this.opening.get(id);
    if (pending) {
      const tab = await pending;
      if (activate) this.files.activate(id);
      return tab;
    }
    const open = (async () => {
      if (!existing) {
        this.files.add({ id, path, resource: null, error: null }, activate);
      } else if (activate) {
        this.files.activate(id);
      }
      // read once the backend has every change of the file made so far; read again (with them) when one was made while
      // it was read: the tab, without data yet, could not take it, the backend's call may have come after the read
      let res: Resource | ResourceError;
      let reload = forceReload;
      for (let attempt = 0; ; attempt++) {
        await this.changes.settled();
        const changed = this.changes.changeCount(id);
        res = await this.api.openFile(path, reload, recent && attempt === 0);
        reload = false;
        if (this.changes.changeCount(id) === changed || attempt >= 5 || !this.files.tab(id)) {
          break;
        }
      }
      if (!this.files.tab(id)) {
        // the tab was closed while the file was read: the backend lets the file go again (its close may have come
        // before the open)
        await this.api.closeFile(path).catch(() => {});
        throw new Error(`${path} was closed while it opened`);
      }
      const patch = res.schema
        ? { resource: res as Resource, error: null }
        : { resource: null, error: res as ResourceError };
      this.files.update(id, patch);
      if (forceReload) {
        await this.changes.syncState();
      }
      return this.files.tab(id)!;
    })();
    this.opening.set(id, open);
    try {
      return await open;
    } catch (err) {
      this.files.remove(id);
      throw err;
    } finally {
      this.opening.delete(id);
    }
  }

  // files a change changed (a track editor's linked files) open in tabs beside the active one, their data with it
  private async openForChange(ids: string[]) {
    const opened: FileTab[] = [];
    for (const id of ids) {
      if (!this.files.tab(id)) {
        try {
          opened.push(await this.openFile(idToPath(id), { activate: false, recent: false }));
        } catch (err) {
          console.warn('Could not open the file a change changed', id, err);
        }
      }
    }
    if (opened.length) {
      await this.changes.syncState();
      this.openedForChange$.next(opened);
    }
  }

  /**
   * Shows a resource of any file: its file opened in a tab (or its tab made active), and the editors on its way select
   * it (`reveal$`: an archive its entry)
   */
  public async revealResource(resourceId: string): Promise<FileTab> {
    const tab = await this.openFile(idToPath(splitId(resourceId)[0]), { recent: false });
    // shown again even when it was the last one revealed
    this.reveal$.next(null);
    this.reveal$.next(resourceId);
    return tab;
  }

  // the tab of a file closed: its changes dropped (the caller asked the user about unsaved ones)
  public async closeTab(id: string) {
    const tab = this.files.tab(id);
    if (!tab) return;
    await this.changes.settled();
    await this.api.closeFile(tab.path);
    this.files.remove(id);
    // a resource of the file revealed once is not selected again when the file is opened later
    const revealed = this.reveal$.value;
    if (revealed && splitId(revealed)[0] === tab.id) {
      this.reveal$.next(null);
    }
    await this.changes.syncState();
  }

  /**
   * Makes sure a lazy part of the opened resource is loaded. The backend parses it and the stub object is filled in
   * place, so every reference to it in the data tree sees the loaded data. Resolves at once for anything else
   */
  public async ensureLoaded(id: string, stub: any): Promise<void> {
    if (!isLazyStub(stub)) return;
    let load = this.lazyLoads.get(id);
    if (!load) {
      load = this.api.loadLazyPart(id).then(loaded => {
        if (!isLazyStub(stub)) return;
        keepLazyLabel(stub);
        for (const key of Object.keys(stub)) {
          delete stub[key];
        }
        Object.assign(stub, loaded);
        delete stub[LAZY_MARKER];
      });
      this.lazyLoads.set(id, load);
      load.finally(() => this.lazyLoads.delete(id)).catch(() => {});
    }
    return load;
  }

  // The resource at `path` (keys joined by "/") in `resource`, the lazy parts on the way loaded
  public async childResource(resource: Resource, path: string): Promise<Resource> {
    let child = resource;
    for (const key of path.split('/').filter(x => x)) {
      child = getChildResource(child, key);
      await this.ensureLoaded(child.id, child.data);
    }
    return child;
  }

  public async runCustomAction(id: string, action: CustomAction, args: { [key: string]: any }) {
    this.customActionRunning$.next(true);
    try {
      await this.api.runCustomAction(id, action, args);
    } finally {
      this.customActionRunning$.next(false);
    }
  }

  // returns what the import did, for the user, when the importer tells it (folder import into a SHPI)
  public async deserializeResource(id: string, filePaths: string[], extraOpts: any = {}): Promise<string | null> {
    const result = await this.api.deserializeResource(id, filePaths, extraOpts);
    return result?.report ?? null;
  }

  // the active tab's file read from the disk again, its changes dropped
  public async reloadResource() {
    const tab = this.activeTab;
    if (tab) {
      await this.changes.settled();
      await this.openFile(tab.path, { forceReload: true });
    }
  }

  // the size of the saved file in bytes: the active tab's file, or another tab's
  public async saveResource(id: string | null = null): Promise<number | null> {
    const tab = id ? this.files.tab(id) : this.activeTab;
    if (!tab?.resource) return null;
    this.isSaving$.next(true);
    try {
      await this.changes.settled();
      const { data, size } = await this.api.saveFile(tab.path);
      this.files.update(tab.id, { resource: { ...tab.resource, data } });
      await this.changes.syncState();
      return size;
    } finally {
      this.isSaving$.next(false);
    }
  }

  public async getNewItemData(id: string, patch: any = {}): Promise<any> {
    return this.api.getNewItemData(id, patch);
  }

  public async getTrailingOptionalFieldData(id: string): Promise<any> {
    return this.api.getTrailingOptionalFieldData(id);
  }
}
