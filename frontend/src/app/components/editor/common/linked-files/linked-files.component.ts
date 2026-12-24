import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  DestroyRef,
  EventEmitter,
  inject,
  Input,
  OnChanges,
  Output,
  SimpleChanges,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { merge } from 'rxjs';
import { NgTemplateOutlet } from '@angular/common';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { MainService } from '../../../../services/main.service';
import { LinkedFile } from '../../../../services/api/api-types';
import { idToPath, pathToId } from '../../../../utils/join-id';
import { OpenFilesService } from '../../../../services/open-files.service';

// where a linked file's data comes from: the disk, or the tab it is open in (its data in memory), with or without
// unsaved changes
export type LinkedFileSource = 'disk' | 'tab' | 'unsaved';

// select values of the panel's two choices that are no path
export const LINKED_FILE_AUTO = '__auto__';
export const LINKED_FILE_NONE = '__none__';

function dirOf(path: string): string {
  const p = path.replace(/\\/g, '/');
  const i = p.lastIndexOf('/');
  return i < 0 ? '' : p.substring(0, i);
}

// `path` relative to the folder `dir` (at most 3 folders up), else `path` as it is. Folder names are compared ignoring
// letter case, as the game files' folders are found
export function relativePath(path: string, dir: string): string {
  const parts = path.replace(/\\/g, '/').split('/');
  const dirParts = dir ? dir.replace(/\\/g, '/').split('/') : [];
  let common = 0;
  while (
    common < dirParts.length &&
    common < parts.length - 1 &&
    parts[common].toLowerCase() === dirParts[common].toLowerCase()
  ) {
    common++;
  }
  const up = dirParts.length - common;
  if ((common === 0 && dirParts.length > 0) || up > 3) {
    return path;
  }
  return '../'.repeat(up) + parts.slice(common).join('/');
}

/**
 * The linked files of a resource (library/linked_files.py): the files besides its own one its export and editor read,
 * such as the textures of a model kept in another file. Each row shows the file read (found automatically, or picked)
 * and lets the user pick another one of those found, one from a file dialog, or none; the backend then reads it for
 * every resource of the same file, preview and GUI export alike. Shown only when the resource has linked files. A
 * file opens in a tab of its own (Open): the backend then reads its data there, with its unsaved changes (the mark
 * of each row: disk, tab, unsaved).
 * `variant`: `sidebar` = a section of a 3D editor's sidebar, `panel` = a box over another editor. After a pick it emits
 * `changed`: the host exports its resource again
 */
@Component({
  selector: 'app-linked-files',
  templateUrl: './linked-files.component.html',
  styleUrls: ['./linked-files.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIcon, MatTooltip, NgTemplateOutlet],
  host: {
    '[class.sidebar]': "variant === 'sidebar'",
    '[class.panel]': "variant === 'panel'",
    '[class.empty]': '!files.length',
  },
})
export class LinkedFilesComponent implements OnChanges {
  // whether the sidebar section is unfolded (folded at first), kept for the next editor
  private static sectionOpen = false;

  @Input() resourceId?: string | null;
  @Input() variant: 'sidebar' | 'panel' = 'panel';
  @Input() disabled: boolean | null | undefined = false;

  // the linked files after a pick: the host exports its resource again
  @Output() changed = new EventEmitter<LinkedFile[]>();
  // the linked files as loaded for the resource (and after each pick)
  @Output() loaded = new EventEmitter<LinkedFile[]>();

  files: LinkedFile[] = [];
  busy = false;

  readonly AUTO = LINKED_FILE_AUTO;
  readonly NONE = LINKED_FILE_NONE;

  private readonly mainService = inject(MainService);
  private readonly openFiles = inject(OpenFilesService);
  private readonly cdr = inject(ChangeDetectorRef);
  private loadToken = 0;

  constructor() {
    // the marks follow the tabs and their unsaved changes
    merge(this.openFiles.tabs$, this.openFiles.unsaved$)
      .pipe(takeUntilDestroyed(inject(DestroyRef)))
      .subscribe(() => this.cdr.markForCheck());
  }

  // where the data of the file read comes from, null: none read (or a folder)
  source(file: LinkedFile): LinkedFileSource | null {
    if (!file.path || file.folder) return null;
    const id = pathToId(file.path);
    if (!this.openFiles.tab(id)) return 'disk';
    return this.openFiles.isUnsaved(id) ? 'unsaved' : 'tab';
  }

  sourceTooltip(file: LinkedFile): string {
    const source = this.source(file);
    return source === 'unsaved'
      ? 'Open in a tab with unsaved changes: read with them. Save them in its tab'
      : source === 'tab'
        ? 'Open in a tab: read as it is there, the same as on disk'
        : 'Read from the disk: not open in a tab';
  }

  // the file read opened in a tab of its own (or its tab shown), to change it there
  async openInTab(file: LinkedFile) {
    if (file.path && !file.folder) {
      await this.mainService.openFile(file.path, { recent: false });
    }
  }

  get sectionOpen(): boolean {
    return LinkedFilesComponent.sectionOpen;
  }

  get missingCount(): number {
    return this.files.filter(f => this.isMissing(f)).length;
  }

  // read by the export but none found or picked (an optional file is read only when picked)
  isMissing(file: LinkedFile): boolean {
    return !file.path && !file.optional;
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['resourceId']) {
      this.load().then();
    }
  }

  async load() {
    const token = ++this.loadToken;
    const id = this.resourceId;
    let files: LinkedFile[] = [];
    if (id) {
      try {
        files = await this.mainService.api.linkedFiles(id);
      } catch (err) {
        console.warn('Could not get the linked files of', id, err);
      }
    }
    if (token !== this.loadToken) {
      return;
    }
    this.files = files;
    this.cdr.markForCheck();
    this.loaded.emit(files);
  }

  onToggle(event: Event) {
    LinkedFilesComponent.sectionOpen = (event.target as HTMLDetailsElement).open;
  }

  // the select's value: automatic, none or the picked path
  selectValue(file: LinkedFile): string {
    if (file.picked === null) {
      return LINKED_FILE_AUTO;
    }
    return file.picked === '' ? LINKED_FILE_NONE : file.picked;
  }

  // the files offered besides automatic: the other ones found, the picked one
  otherOptions(file: LinkedFile): string[] {
    const options = file.options.filter(x => x !== file.found);
    if (file.picked && !options.includes(file.picked)) {
      options.push(file.picked);
    }
    return options;
  }

  autoLabel(file: LinkedFile): string {
    return file.found ? `Auto: ${this.label(file.found)}` : file.optional ? 'Auto: none' : 'Auto: not found';
  }

  // a path relative to the folder of the resource's file
  label(path: string): string {
    return this.resourceId ? relativePath(path, dirOf(idToPath(this.resourceId))) : path;
  }

  tooltip(file: LinkedFile): string {
    const read = file.path ? `Reads ${file.path}` : 'Reads none';
    const how = file.picked === null ? (file.path ? 'found automatically' : 'none found') : 'picked';
    const rejected = this.rejectedHints(file).map(x => `\n${x}`);
    return `${file.description}\n\n${read} (${how})${rejected.join('')}`;
  }

  // the files found of another format, never read (another game's file of the same name)
  rejectedHints(file: LinkedFile): string[] {
    return (file.rejected || []).map(x => `Not ${this.label(x.path)}: ${x.format}`);
  }

  async onSelect(file: LinkedFile, select: HTMLSelectElement) {
    const value = select.value;
    if (!(await this.pick(file, value === LINKED_FILE_AUTO ? null : value === LINKED_FILE_NONE ? '' : value))) {
      // refused: the select shows the file read again
      select.value = this.selectValue(file);
    }
  }

  async browse(file: LinkedFile) {
    const start = file.path ? (file.folder ? file.path : dirOf(file.path)) : dirOf(idToPath(this.resourceId || ''));
    let path: string | null = null;
    if (file.folder) {
      path = (await this.mainService.api.selectDirectoryDialog(start || null)) || null;
    } else {
      [path] = await this.mainService.api.openFileDialog(false, [], start || null);
    }
    if (path) {
      await this.pick(file, path.replace(/\\/g, '/'));
    }
  }

  // false when the pick is refused (the files of a resource the panel moved on from are not shown)
  private async pick(file: LinkedFile, path: string | null): Promise<boolean> {
    if (!this.resourceId || path === file.picked) {
      return true;
    }
    const token = ++this.loadToken;
    this.busy = true;
    this.cdr.markForCheck();
    try {
      const files = await this.mainService.api.pickLinkedFile(this.resourceId, file.key, path);
      if (token === this.loadToken) {
        this.files = files;
        this.loaded.emit(files);
        this.changed.emit(files);
      }
      return true;
    } catch (err) {
      console.error('Could not pick the linked file', file.key, path, err);
      return false;
    } finally {
      this.busy = false;
      this.cdr.markForCheck();
    }
  }
}
