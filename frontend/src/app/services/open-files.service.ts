import { Injectable } from '@angular/core';
import { BehaviorSubject, distinctUntilChanged, map, Observable } from 'rxjs';
import { Resource, ResourceError } from '../components/editor/types';
import { pathToId, splitId } from '../utils/join-id';

// A file open in a tab of the window
export interface FileTab {
  // the file's id (`pathToId` of its path), the id of its resources' prefix
  id: string;
  path: string;
  // the file's data, null while it loads
  resource: Resource | null;
  // why it could not be read
  error: ResourceError | null;
}

/**
 * The files open in the window's tabs, in tab order, and the active one. Its state only: `MainService` opens, saves
 * and closes them, `ChangesService` applies changes to their data
 */
@Injectable({
  providedIn: 'root',
})
export class OpenFilesService {
  readonly tabs$ = new BehaviorSubject<FileTab[]>([]);
  readonly activeId$ = new BehaviorSubject<string | null>(null);
  // the ids of the files whose data in memory differs from the disk (`ChangesService` keeps it)
  readonly unsaved$ = new BehaviorSubject<Set<string>>(new Set<string>());

  readonly activeTab$: Observable<FileTab | null> = this.tabs$.pipe(
    map(() => this.activeTab),
    distinctUntilChanged(),
  );

  get tabs(): FileTab[] {
    return this.tabs$.value;
  }

  get activeTab(): FileTab | null {
    return this.tab(this.activeId$.value);
  }

  isUnsaved(id: string): boolean {
    return this.unsaved$.value.has(id);
  }

  tab(id: string | null | undefined): FileTab | null {
    return this.tabs.find(t => t.id === id) || null;
  }

  tabOfPath(path: string): FileTab | null {
    return this.tab(pathToId(path));
  }

  // the tab of the file holding a resource
  tabOfResource(resourceId: string): FileTab | null {
    return this.tab(splitId(resourceId)[0]);
  }

  add(tab: FileTab, activate: boolean) {
    this.tabs$.next([...this.tabs, tab]);
    if (activate || !this.activeId$.value) {
      this.activate(tab.id);
    }
  }

  // the tab's data or error replaced
  update(id: string, patch: Partial<FileTab>) {
    this.tabs$.next(this.tabs.map(t => (t.id === id ? { ...t, ...patch } : t)));
  }

  remove(id: string) {
    const index = this.tabs.findIndex(t => t.id === id);
    if (index < 0) return;
    const tabs = this.tabs.filter(t => t.id !== id);
    if (this.activeId$.value === id) {
      const next = tabs[Math.min(index, tabs.length - 1)];
      this.activeId$.next(next ? next.id : null);
    }
    this.tabs$.next(tabs);
  }

  activate(id: string) {
    if (this.activeId$.value !== id && this.tab(id)) {
      this.activeId$.next(id);
      this.tabs$.next([...this.tabs]);
    }
  }
}
