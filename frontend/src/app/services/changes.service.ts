import { Injectable, NgZone } from '@angular/core';
import { ApiDelegateService } from './api/api-delegate.service';
import { BehaviorSubject, combineLatest, Subject } from 'rxjs';
import { Resource } from '../components/editor/types';
import { SubscribableGuiComponent } from '../components/editor/gui.component';
import { idSuffix, isIdWithin, splitId, splitLastIdPart } from '../utils/join-id';
import { OpenFilesService } from './open-files.service';
import { isLazyStub } from '../utils/lazy';

// the backend's: the revision in memory and the ids of the files whose data in memory differs from the disk
export type ChangesState = {
  local_revision: number;
  unsaved_files: string[];
};

export type ChangesFeUpdate = {
  newLocalRevision: number;
  newChanges: ChangeEntry[];
  poppedChanges: number;
};

export type ChangeEntry = {
  id: string;
  timestamp: number;
  // a key of its own, given when the change is made (here or by the backend) and kept with it (`changeKey`)
  uid?: string;
} & ChangeEntryPayload;

export type ChangeEntryPayload =
  | {
      op: 'set';
      oldValue: any;
      newValue: any;
      // a key the change added (no old value) or removed (no new value): removed when the change is undone / done
      oldAbsent?: boolean;
      newAbsent?: boolean;
    }
  | {
      op: 'array_insert';
      index: number;
      value: any;
    }
  | {
      op: 'array_remove';
      index: number;
      oldValue: any;
    }
  | {
      op: 'array_swap';
      indexA: number;
      indexB: number;
    }
  | {
      op: 'binary_delta';
      index: number;
      oldPart: number[];
      newPart: number[];
    }
  | {
      op: 'bundle';
      changes: ChangeEntry[];
    };

let lastUid = 0;

// a key no other change of the window has
function newUid(): string {
  return `fe-${Date.now().toString(36)}-${(++lastUid).toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

// A change's key, the same in the backend's copy of the history (`syncState`): its `uid`, kept when the backend drops a
// closed file's part of a bundle
function changeKey(change: ChangeEntry): string {
  if (change.uid) {
    return change.uid;
  }
  return change.op === 'bundle'
    ? `bundle|${change.timestamp}|${change.changes[0]?.id ?? ''}`
    : `${change.op}|${change.id}|${change.timestamp}`;
}

// What an undo or redo changed: the tab the change was made in (null: not known, a page loaded again since) and the
// files it changed
export type UndoneChange = { origin: string | null; files: string[] };

// the ids of the files a change changes (of every change of a bundle)
export function changeFiles(change: ChangeEntry): string[] {
  if (change.op === 'bundle') {
    return Array.from(new Set(change.changes.flatMap(c => changeFiles(c))));
  }
  return [splitId(change.id)[0]];
}

class ChangeExecutor {
  // null when the id lies in a lazy part this window has not loaded: the backend has the change, and the part comes
  // from it, with the change, when it is shown (changes the backend makes, e.g. a folder import, reach such parts).
  // With `stubEnd`, an unloaded part itself is returned (its known values, like an archive entry's alias, can change)
  // A change is applied to the data of its file's tab; a file without a tab gets one with its data in memory, the
  // change in it (`ChangesService.filesToOpen$`)
  private static isOfResource(resource: Resource, id: string): boolean {
    return !!resource && id !== resource.id && isIdWithin(id, resource.id);
  }

  private static locateId(resource: Resource, id: string, stubEnd: boolean = false): any {
    if (!resource) return null;
    if (resource.id === id) {
      throw new Error('Cannot apply change to the top-level resource');
    }
    if (!ChangeExecutor.isOfResource(resource, id)) return null;
    let dataPath = idSuffix(resource.id, id)
      .split('/')
      .filter(x => x);
    let data: any = resource.data;
    for (const key of dataPath) {
      if (isLazyStub(data)) return null;
      data = data[key] || data[+key];
    }
    return isLazyStub(data) && !stubEnd ? null : data;
  }

  private static setResourceValue(resource: Resource, id: string, value: any, absent = false) {
    if (!ChangeExecutor.isOfResource(resource, id)) return;
    const [superId, lastKey] = splitLastIdPart(id);
    const data = superId === resource.id ? resource.data : ChangeExecutor.locateId(resource, superId, true);
    if (data === null || (isLazyStub(data) && !(lastKey in data))) return;
    if (absent && !Array.isArray(data)) {
      delete data[lastKey];
    } else if (data[lastKey] === undefined && data[+lastKey] !== undefined) {
      data[+lastKey] = value;
    } else {
      data[lastKey] = value;
    }
  }

  public static applyChange(files: OpenFilesService, change: ChangeEntry): string[] {
    let res = files.tabOfResource(change.id)?.resource as Resource;
    if (change.op === 'set') {
      ChangeExecutor.setResourceValue(res, change.id, change.newValue, change.newAbsent);
      return [change.id];
    } else if (change.op == 'array_insert') {
      let array = ChangeExecutor.locateId(res, change.id);
      array?.splice(change.index, 0, change.value);
      return [change.id];
    } else if (change.op == 'array_remove') {
      let array = ChangeExecutor.locateId(res, change.id);
      array?.splice(change.index, 1);
      return [change.id];
    } else if (change.op == 'array_swap') {
      let array = ChangeExecutor.locateId(res, change.id);
      if (array) {
        [array[change.indexA], array[change.indexB]] = [array[change.indexB], array[change.indexA]];
      }
      return [change.id];
    } else if (change.op == 'binary_delta') {
      let array = ChangeExecutor.locateId(res, change.id)?.$bytes;
      array?.splice(change.index, change.oldPart.length, ...change.newPart);
      return [change.id];
    } else if (change.op == 'bundle') {
      let ids = new Set<string>();
      for (const c of change.changes) {
        for (const id of ChangeExecutor.applyChange(files, c)) {
          ids.add(id);
        }
      }
      return Array.from(ids);
    } else {
      throw new Error('Unknown change operation: ' + (change as any).op);
    }
  }

  public static revertChange(files: OpenFilesService, change: ChangeEntry): string[] {
    let res = files.tabOfResource(change.id)?.resource as Resource;
    if (change.op === 'set') {
      ChangeExecutor.setResourceValue(res, change.id, change.oldValue, change.oldAbsent);
      return [change.id];
    } else if (change.op == 'array_insert') {
      let array = ChangeExecutor.locateId(res, change.id);
      array?.splice(change.index, 1);
      return [change.id];
    } else if (change.op == 'array_remove') {
      let array = ChangeExecutor.locateId(res, change.id);
      array?.splice(change.index, 0, change.oldValue);
      return [change.id];
    } else if (change.op == 'array_swap') {
      let array = ChangeExecutor.locateId(res, change.id);
      if (array) {
        [array[change.indexA], array[change.indexB]] = [array[change.indexB], array[change.indexA]];
      }
      return [change.id];
    } else if (change.op == 'binary_delta') {
      let array = ChangeExecutor.locateId(res, change.id)?.$bytes;
      array?.splice(change.index, change.newPart.length, ...change.oldPart);
      return [change.id];
    } else if (change.op == 'bundle') {
      let ids = new Set<string>();
      for (let i = change.changes.length - 1; i >= 0; i--) {
        const c = change.changes[i];
        for (const id of ChangeExecutor.revertChange(files, c)) {
          ids.add(id);
        }
      }
      return Array.from(ids);
    } else {
      throw new Error('Unknown change operation: ' + (change as any).op);
    }
  }
}

/**
 * The window's one history of changes, of every file open in a tab: Undo / Redo take the last change whatever its file
 * (a change of a world's section and its stream file is one change, undone in both). Each file's unsaved state is the
 * backend's (`ChangesState`: a change of it between its saved point and the revision in memory). A change of a file
 * without a tab (a track editor's linked file: the props of a COL file) asks for a tab of it (`filesToOpen$`): files are
 * saved from their own tab only
 */
@Injectable({
  providedIn: 'root',
})
export class ChangesService {
  private _changes: ChangeEntry[] = [];
  private _localRevision: number = 0;
  private _cdrSubscribers: { [id: string]: SubscribableGuiComponent[] } = {};
  // backend calls of edits / undo / redo not finished yet: saving waits for them
  private _pendingCalls: Set<Promise<unknown>> = new Set();
  public change$: Subject<string> = new Subject();

  // of the active tab's file
  public hasUnsavedChanges$: BehaviorSubject<boolean> = new BehaviorSubject(false);
  public isUndoAvailable$: BehaviorSubject<boolean> = new BehaviorSubject(false);
  public isRedoAvailable$: BehaviorSubject<boolean> = new BehaviorSubject(false);
  // the ids of files a change changed which have no tab: they get one
  public filesToOpen$: Subject<string[]> = new Subject();

  public get changes(): ChangeEntry[] {
    return this._changes;
  }

  public get localRevision(): number {
    return this._localRevision;
  }

  // the ids of the files whose data in memory differs from the disk
  public get unsavedFiles$(): BehaviorSubject<Set<string>> {
    return this.files.unsaved$;
  }

  constructor(
    private readonly api: ApiDelegateService,
    private readonly ngZone: NgZone,
    private readonly files: OpenFilesService,
  ) {
    this.api.onAppendChanges$.subscribe(([changes]) => {
      this.appended += 1;
      this.rememberOrigin(changes);
      if (this._localRevision < this._changes.length) {
        this._changes.splice(this._localRevision);
      }
      this._changes.push(...changes);
      this._localRevision = this._changes.length;
      this.applied(changes);
      this.track(this.refreshState()).then();
    });
    combineLatest([this.unsavedFiles$, this.files.activeId$]).subscribe(([unsaved, active]) =>
      this.hasUnsavedChanges$.next(!!active && unsaved.has(active)),
    );
  }

  // whether the data of a file (by id) in memory differs from the disk
  public isUnsaved(fileId: string): boolean {
    return this.files.isUnsaved(fileId);
  }

  // changes added to the history since the page loaded (the GUI's and the backend's): a copy of the backend's history
  // asked for before one of them was added lacks it
  private appended = 0;

  // the history as the backend has it, once the backend has every change made here, taken again while a change was
  // added during the call (the backend's own reach the page on their own, maybe before the answer)
  public async syncState() {
    for (let attempt = 0; ; attempt++) {
      await this.settled();
      const appended = this.appended;
      const changes = await this.api.getChanges();
      if (appended === this.appended || attempt >= 5) {
        this._changes = changes;
        break;
      }
    }
    await this.refreshState();
  }

  private async refreshState() {
    const state = await this.api.changesState();
    if (this._localRevision !== state.local_revision) {
      console.warn('Changes revisions out of sync');
    }
    this._localRevision = state.local_revision;
    this.unsavedFiles$.next(new Set(state.unsaved_files));
    this.isUndoAvailable$.next(this._localRevision > 0);
    this.isRedoAvailable$.next(this._localRevision < this._changes.length);
  }

  // new changes applied to the tabs' data; tabs asked for the files without one (their data from the backend holds
  // the changes)
  private applied(newChanges: ChangeEntry[], backendHasThem: Promise<unknown> = Promise.resolve()) {
    const affectedIds: Set<string> = new Set();
    const missing: Set<string> = new Set();
    for (const change of newChanges) {
      for (const file of changeFiles(change)) {
        if (!this.files.tab(file)) missing.add(file);
      }
      for (const id of ChangeExecutor.applyChange(this.files, change)) {
        affectedIds.add(id);
      }
    }
    this.notifyUi(Array.from(affectedIds));
    if (missing.size) {
      // opened once the backend has the changes: each backend call runs on a thread of its own, the file's data
      // read before them would lack them
      backendHasThem.then(
        () => this.filesToOpen$.next(Array.from(missing)),
        () => {},
      );
    }
  }

  public async appendChanges(...newChanges: ChangeEntry[]): Promise<void> {
    newChanges = newChanges.map(change => (change.uid ? change : { ...change, uid: newUid() }));
    this.rememberOrigin(newChanges);
    let poppedChanges = this.changes.length - this._localRevision;
    if (poppedChanges > 0) {
      this._changes.splice(this._localRevision);
    }
    this._changes.push(...newChanges);
    this._localRevision = this.changes.length;
    this.appended += 1;
    const update = this.track(
      this.api.onFeUpdate({
        newLocalRevision: this._localRevision,
        newChanges: newChanges,
        poppedChanges: poppedChanges,
      }),
    );
    // a tab asked for a file of the changes opens after the backend has them
    this.applied(newChanges, update);
    try {
      await update;
    } catch (err) {
      this.refused(newChanges);
      throw err;
    }
    this.track(this.refreshState()).then();
  }

  // Changes the backend refused (the data they change not found there; it drops them from its history): undone here
  // too and dropped, the panels showing the values stored again. With changes made since, the history is taken again
  private refused(changes: ChangeEntry[]) {
    const start = this._changes.length - changes.length;
    if (start < 0 || changes.some((c, i) => this._changes[start + i] !== c)) {
      this.syncState().catch(err => console.error(err));
      return;
    }
    const affectedIds = new Set<string>();
    for (let i = this._localRevision - 1; i >= start; i--) {
      for (const id of ChangeExecutor.revertChange(this.files, this._changes[i])) {
        affectedIds.add(id);
      }
    }
    this._changes.splice(start);
    this._localRevision = Math.min(this._localRevision, start);
    this.notifyUi(Array.from(affectedIds));
    this.track(this.refreshState()).then();
  }

  private track<T>(call: Promise<T>): Promise<T> {
    this._pendingCalls.add(call);
    call.finally(() => this._pendingCalls.delete(call)).catch(() => {});
    return call;
  }

  // resolves when the backend has every change made so far
  public async settled(): Promise<void> {
    while (this._pendingCalls.size > 0) {
      await Promise.allSettled(Array.from(this._pendingCalls));
    }
  }

  // the tab each change was made in (by `changeKey`): its undo and redo show that tab, though the change may be of other
  // files only (a world's object moved in its stream file)
  private readonly origins = new Map<string, string>();

  private rememberOrigin(changes: ChangeEntry[]) {
    const tab = this.files.activeId$.value;
    for (const change of tab ? changes : []) {
      if (!this.origins.has(changeKey(change))) this.origins.set(changeKey(change), tab!);
    }
  }

  private undone(change: ChangeEntry): UndoneChange {
    return { origin: this.origins.get(changeKey(change)) ?? null, files: changeFiles(change) };
  }

  // the change undone
  public async undo(): Promise<UndoneChange | null> {
    if (this._localRevision === 0) return null;
    const change = this.changes[this._localRevision - 1];
    let affectedIds = ChangeExecutor.revertChange(this.files, change);
    this._localRevision -= 1;
    await this.track(
      this.api.onFeUpdate({
        newLocalRevision: this._localRevision,
        newChanges: [],
        poppedChanges: 0,
      }),
    );
    await this.track(this.refreshState());
    this.notifyUi(affectedIds);
    return this.undone(change);
  }

  // the change redone
  public async redo(): Promise<UndoneChange | null> {
    if (this._localRevision === this._changes.length) return null;
    const change = this.changes[this._localRevision];
    let affectedIds = ChangeExecutor.applyChange(this.files, change);
    this._localRevision += 1;
    await this.track(
      this.api.onFeUpdate({
        newLocalRevision: this._localRevision,
        newChanges: [],
        poppedChanges: 0,
      }),
    );
    await this.track(this.refreshState());
    this.notifyUi(affectedIds);
    return this.undone(change);
  }

  // how many times the data of each file (by id) was changed here: applied, undone, redone
  private readonly fileChanges = new Map<string, number>();

  public changeCount(fileId: string): number {
    return this.fileChanges.get(fileId) ?? 0;
  }

  private notifyUi(blockIds: string[]) {
    for (const file of new Set(blockIds.map(id => splitId(id)[0]))) {
      this.fileChanges.set(file, this.changeCount(file) + 1);
    }
    const comps: Set<SubscribableGuiComponent> = new Set();
    for (const blockId of blockIds) {
      let subscriptionId = Object.keys(this._cdrSubscribers)
        .filter(id => blockId.startsWith(id))
        .reduce<string | null>((prev, cur) => {
          if (!blockId.startsWith(cur) || (prev && prev.length > cur.length)) return prev;
          return cur;
        }, null);
      if (subscriptionId !== null) {
        for (const comp of this._cdrSubscribers[subscriptionId!]) {
          comps.add(comp);
        }
      }
    }
    this.ngZone.run(() => {
      for (const comp of comps) {
        comp.onExternalChanges();
      }
    });
    for (const blockId of blockIds) {
      this.change$.next(blockId);
    }
  }

  public subscribeComponent(resourceId: string, component: SubscribableGuiComponent) {
    if (!this._cdrSubscribers[resourceId]) {
      this._cdrSubscribers[resourceId] = [component];
    } else {
      this._cdrSubscribers[resourceId].push(component);
    }
  }

  public unsubscribeComponent(resourceId: string, component: SubscribableGuiComponent) {
    if (this._cdrSubscribers[resourceId]) {
      this._cdrSubscribers[resourceId] = this._cdrSubscribers[resourceId].filter(c => c !== component);
      if (this._cdrSubscribers[resourceId].length === 0) {
        delete this._cdrSubscribers[resourceId];
      }
    }
  }
}
