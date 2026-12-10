import { Injectable, NgZone } from '@angular/core';
import { ApiDelegateService } from './api/api-delegate.service';
import { BehaviorSubject, Subject } from 'rxjs';
import { Resource } from '../components/editor/types';
import { SubscribableGuiComponent } from '../components/editor/gui.component';
import { splitLastIdPart } from '../utils/join-id';
import { isLazyStub } from '../utils/lazy';

export type ChangesFeUpdate = {
  newLocalRevision: number;
  newChanges: ChangeEntry[];
  poppedChanges: number;
};

export type ChangeEntry = {
  id: string;
  timestamp: number;
} & ChangeEntryPayload;

export type ChangeEntryPayload =
  | {
      op: 'set';
      oldValue: any;
      newValue: any;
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

class ChangeExecutor {
  // null when the id lies in a lazy part this window has not loaded: the backend has the change, and the part comes
  // from it, with the change, when it is shown (changes the backend makes, e.g. a folder import, reach such parts).
  // With `stubEnd`, an unloaded part itself is returned (its known values, like an archive entry's alias, can change)
  // Changes of another file (a linked file a track editor changes: the props of a COL file) are the backend's only:
  // this window holds the opened file's data
  private static isOfResource(resource: Resource, id: string): boolean {
    return !!resource && id.startsWith(resource.id + '__');
  }

  private static locateId(resource: Resource, id: string, stubEnd: boolean = false): any {
    if (!resource) throw new Error('No resource opened');
    if (resource.id === id) {
      throw new Error('Cannot apply change to the top-level resource');
    }
    if (!ChangeExecutor.isOfResource(resource, id)) return null;
    let dataPath = id
      .substring(resource.id.length)
      .replace('__', '/')
      .split('/')
      .filter(x => x);
    let data: any = resource.data;
    for (const key of dataPath) {
      if (isLazyStub(data)) return null;
      data = data[key] || data[+key];
    }
    return isLazyStub(data) && !stubEnd ? null : data;
  }

  private static setResourceValue(resource: Resource, id: string, value: any) {
    if (!ChangeExecutor.isOfResource(resource, id)) return;
    const [superId, lastKey] = splitLastIdPart(id);
    const data = superId === resource.id ? resource.data : ChangeExecutor.locateId(resource, superId, true);
    if (data === null || (isLazyStub(data) && !(lastKey in data))) return;
    if (data[lastKey] === undefined && data[+lastKey] !== undefined) {
      data[+lastKey] = value;
    } else {
      data[lastKey] = value;
    }
  }

  public static applyChange(api: ApiDelegateService, change: ChangeEntry): string[] {
    let res = api.openedResource$.getValue() as Resource;
    if (change.op === 'set') {
      ChangeExecutor.setResourceValue(res, change.id, change.newValue);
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
        for (const id of ChangeExecutor.applyChange(api, c)) {
          ids.add(id);
        }
      }
      return Array.from(ids);
    } else {
      throw new Error('Unknown change operation: ' + (change as any).op);
    }
  }

  public static revertChange(api: ApiDelegateService, change: ChangeEntry): string[] {
    let res = api.openedResource$.getValue() as Resource;
    if (change.op === 'set') {
      ChangeExecutor.setResourceValue(res, change.id, change.oldValue);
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
        for (const id of ChangeExecutor.revertChange(api, c)) {
          ids.add(id);
        }
      }
      return Array.from(ids);
    } else {
      throw new Error('Unknown change operation: ' + (change as any).op);
    }
  }
}

@Injectable({
  providedIn: 'root',
})
export class ChangesService {
  private _changes: ChangeEntry[] = [];
  private _localRevision: number = 0;
  private _fileRevision: number = 0;
  private _cdrSubscribers: { [id: string]: SubscribableGuiComponent[] } = {};
  // backend calls of edits / undo / redo not finished yet: saving waits for them
  private _pendingCalls: Set<Promise<unknown>> = new Set();
  public change$: Subject<string> = new Subject();

  public hasUnsavedChanges$: BehaviorSubject<boolean> = new BehaviorSubject(false);
  public isUndoAvailable$: BehaviorSubject<boolean> = new BehaviorSubject(false);
  public isRedoAvailable$: BehaviorSubject<boolean> = new BehaviorSubject(false);

  public get changes(): ChangeEntry[] {
    return this._changes;
  }

  public get localRevision(): number {
    return this._localRevision;
  }

  public get fileRevision(): number {
    return this._fileRevision;
  }

  constructor(
    private readonly api: ApiDelegateService,
    private readonly ngZone: NgZone,
  ) {
    this.api.onAppendChanges$.subscribe(([changes]) => {
      if (this._localRevision < this._changes.length) {
        this._changes.splice(this._localRevision);
      }
      this._changes.push(...changes);
      this._localRevision = this._changes.length;
      const affectedIds: Set<string> = new Set();
      for (const change of changes) {
        for (const id of ChangeExecutor.applyChange(this.api, change)) {
          affectedIds.add(id);
        }
      }
      this.notifyUi(Array.from(affectedIds));
      this.track(this.refreshRevisions()).then();
    });
    this.api.onFileOpened$.subscribe(() => {
      this.clear();
    });
  }

  public async syncState() {
    let changes = await this.api.getChanges();
    let [fr, lr] = await this.api.getRevisions();
    this._changes = changes;
    this._fileRevision = fr;
    this._localRevision = lr;
    this.hasUnsavedChanges$.next(this._fileRevision !== this._localRevision);
    this.isUndoAvailable$.next(this._localRevision > 0);
    this.isRedoAvailable$.next(this._localRevision < this._changes.length);
  }

  private async refreshRevisions() {
    let [fr, lr] = await this.api.getRevisions();
    if (this._fileRevision !== fr || this._localRevision !== lr) {
      console.warn('Changes revisions out of sync');
    }
    this._fileRevision = fr;
    this._localRevision = lr;
    this.hasUnsavedChanges$.next(this._fileRevision !== this._localRevision);
    this.isUndoAvailable$.next(this._localRevision > 0);
    this.isRedoAvailable$.next(this._localRevision < this._changes.length);
  }

  public async appendChanges(...newChanges: ChangeEntry[]): Promise<void> {
    let poppedChanges = this.changes.length - this._localRevision;
    if (poppedChanges > 0) {
      this._changes.splice(this._localRevision);
    }
    this._changes.push(...newChanges);
    this._localRevision = this.changes.length;
    let affectedIds: Set<string> = new Set();
    for (const change of newChanges) {
      for (const id of ChangeExecutor.applyChange(this.api, change)) {
        affectedIds.add(id);
      }
    }
    this.notifyUi(Array.from(affectedIds));
    await this.track(
      this.api.onFeUpdate({
        newLocalRevision: this._localRevision,
        newChanges: newChanges,
        poppedChanges: poppedChanges,
      }),
    );
    this.track(this.refreshRevisions()).then();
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

  public clear() {
    this._changes = [];
    this._localRevision = 0;
    this._fileRevision = 0;
    this.hasUnsavedChanges$.next(false);
    this.isUndoAvailable$.next(false);
    this.isRedoAvailable$.next(false);
  }

  public async undo(): Promise<void> {
    if (this._localRevision === 0) return;
    let affectedIds = ChangeExecutor.revertChange(this.api, this.changes[this._localRevision - 1]);
    this._localRevision -= 1;
    await this.track(
      this.api.onFeUpdate({
        newLocalRevision: this._localRevision,
        newChanges: [],
        poppedChanges: 0,
      }),
    );
    await this.track(this.refreshRevisions());
    this.notifyUi(affectedIds);
  }

  public async redo(): Promise<void> {
    if (this._localRevision === this._changes.length) return;
    let affectedIds = ChangeExecutor.applyChange(this.api, this.changes[this._localRevision]);
    this._localRevision += 1;
    await this.track(
      this.api.onFeUpdate({
        newLocalRevision: this._localRevision,
        newChanges: [],
        poppedChanges: 0,
      }),
    );
    await this.track(this.refreshRevisions());
    this.notifyUi(affectedIds);
  }

  private notifyUi(blockIds: string[]) {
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
