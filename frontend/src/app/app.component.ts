import { ChangeDetectionStrategy, ChangeDetectorRef, Component, HostListener, OnInit } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MainService } from './services/main.service';
import { MatDialog } from '@angular/material/dialog';
import { ConfirmDialogComponent } from './components/confirm.dialog/confirm.dialog.component';
import { firstValueFrom } from 'rxjs';
import { ConverterComponent } from './components/converter/converter.component';
import { ConfigComponent } from './components/config/config.component';
import { NewFileDialogComponent } from './components/new-file.dialog/new-file.dialog.component';
import { environment } from '../environments/environment';
import { ChangeEntry, ChangesService, UndoneChange } from './services/changes.service';
import { ApiDelegateService } from './services/api/api-delegate.service';
import { GeneralConfig } from './services/api/api-types';
import { Title } from '@angular/platform-browser';
import { HotkeyAction, hotkeyAction, hotkeyLabels, isTextField } from './utils/hotkeys';
import { splitId } from './utils/join-id';
import { DOCS_SITE_URL, GITHUB_REPOSITORY_URL, newGithubIssueUrl } from './utils/github';
import { OpenFilesService } from './services/open-files.service';
import { backendOpensDroppedFiles, dragHasFiles, FileDragTracker } from './utils/file-drop';

@Component({
  selector: 'app-root',
  templateUrl: './app.component.html',
  styleUrls: ['./app.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  standalone: false,
})
export class AppComponent implements OnInit {
  readonly isProduction = environment.production;
  readonly hotkeys = hotkeyLabels();

  public isUndoing = false;
  public isRedoing = false;
  // files dragged over the window: "Drop to open" shown over it
  readonly fileDrag = new FileDragTracker();

  constructor(
    readonly mainService: MainService,
    readonly api: ApiDelegateService,
    readonly changes: ChangesService,
    readonly files: OpenFilesService,
    readonly dialog: MatDialog,
    private readonly snackBar: MatSnackBar,
    private readonly cdr: ChangeDetectorRef,
    private readonly titleService: Title,
  ) {}

  ngOnInit() {
    this.mainService.activePath$.subscribe(path => {
      if (path) {
        this.titleService.setTitle(`${this.getFileName(path)} | TailsLab`);
      } else {
        this.titleService.setTitle('TailsLab');
      }
    });
    // the tab bar under the toolbar with several files open: the editors' height leaves room for it
    this.files.tabs$.subscribe(tabs => {
      document.documentElement.style.setProperty('--app-header-height', tabs.length > 1 ? '62px' : '30px');
    });
    this.mainService.openedForChange$.subscribe(tabs => {
      const names = tabs.map(t => this.getFileName(t.path)).join(', ');
      this.snackBar.open(`The edit changed ${names}: opened in a tab, saved from there`, 'OK', { duration: 6000 });
    });
    this.autoDetectExecutablesOnFirstRun().then();
  }

  // the Linux window asks before it unloads while a file has unsaved changes: its backend exits when the page closes,
  // a reload too (eel's `on_close`). The desktop windows (pywebview) ask before closing themselves, and a reload there
  // or of the dev server's page keeps the files (the backend opens the tabs again, their changes in memory)
  @HostListener('window:beforeunload', ['$event'])
  onBeforeUnload(e: BeforeUnloadEvent) {
    if (this.isProduction && !('pywebview' in window) && this.changes.unsavedFiles$.value.size > 0) {
      e.preventDefault();
      e.returnValue = '';
    }
  }

  // Files dragged from the file manager: dropped, the desktop window's backend opens them in tabs
  // (`backendOpensDroppedFiles`)
  @HostListener('window:dragenter', ['$event'])
  onDragEnter(e: DragEvent) {
    if (dragHasFiles(e)) {
      e.preventDefault();
      this.fileDrag.enter();
    }
  }

  @HostListener('window:dragover', ['$event'])
  onDragOver(e: DragEvent) {
    if (dragHasFiles(e)) {
      // a drop fires only where the drag over was let through
      e.preventDefault();
      e.dataTransfer!.dropEffect = 'copy';
    }
  }

  @HostListener('window:dragleave', ['$event'])
  onDragLeave(e: DragEvent) {
    if (dragHasFiles(e)) {
      this.fileDrag.leave();
    }
  }

  @HostListener('window:drop', ['$event'])
  onDrop(e: DragEvent) {
    if (!dragHasFiles(e)) {
      return;
    }
    // the web view would show the file in place of the app
    e.preventDefault();
    this.fileDrag.reset();
    if (!backendOpensDroppedFiles()) {
      this.snackBar.open('This window is not given the paths of dropped files: open them with File → Open', 'OK', {
        duration: 6000,
      });
    }
  }

  private async autoDetectExecutablesOnFirstRun() {
    try {
      if (!(await this.api.isFirstRun())) {
        return;
      }
      const detectingSnackBar = this.snackBar.open('First run: looking for Blender and FFmpeg…', undefined, {
        duration: 10000,
      });
      const [blenderResult, ffmpegResult] = await Promise.all([
        this.api.detectExecutablePath('blender'),
        this.api.detectExecutablePath('ffmpeg'),
      ]);
      detectingSnackBar.dismiss();

      const patch: Partial<GeneralConfig> = {};
      if (blenderResult.path) patch.blender_executable = blenderResult.path;
      if (ffmpegResult.path) patch.ffmpeg_executable = ffmpegResult.path;
      if (Object.keys(patch).length > 0) {
        await this.api.patchGeneralConfig(patch);
      }

      const summary = [
        blenderResult.path ? `Blender: ${blenderResult.path}` : `Blender not found`,
        ffmpegResult.path ? `FFmpeg: ${ffmpegResult.path}` : `FFmpeg not found`,
      ].join(' — ');
      this.snackBar
        .open(summary, 'Settings', { duration: 8000 })
        .onAction()
        .subscribe(() => this.openConfig());
    } catch {
      // best-effort only - the user can always configure the paths manually in Settings
    }
  }

  @HostListener('window:keydown', ['$event'])
  onKeyDown(e: KeyboardEvent) {
    const action = hotkeyAction(e);
    if (!action || e.defaultPrevented) return;
    if (this.dialog.openDialogs.length > 0) {
      // dialogs have their own forms: only keep the browser from saving the page
      if (action === 'save') e.preventDefault();
      return;
    }
    if ((action === 'undo' || action === 'redo') && isTextField(document.activeElement)) return;
    e.preventDefault();
    if (e.repeat && action !== 'undo' && action !== 'redo') return;
    this.runHotkey(action).then();
  }

  private async runHotkey(action: HotkeyAction) {
    const fileOpened = !!this.files.activeTab;
    if (action === 'undo') {
      if (fileOpened && this.changes.isUndoAvailable$.value && !this.isUndoing && !this.isRedoing) await this.undo();
    } else if (action === 'redo') {
      if (fileOpened && this.changes.isRedoAvailable$.value && !this.isUndoing && !this.isRedoing) await this.redo();
    } else if (action === 'save') {
      if (!this.mainService.resource$.value || this.mainService.isSaving$.value) return;
      // fields commit the typed value on blur
      const focused = document.activeElement as HTMLElement | null;
      if (isTextField(focused)) {
        focused!.blur();
        focused!.focus();
      }
      await this.changes.settled();
      if (this.changes.hasUnsavedChanges$.value) await this.saveResource();
    } else if (action === 'open') {
      await this.openFile();
    } else if (action === 'new') {
      await this.createNewFile();
    }
  }

  async openFile() {
    const fileNames = await this.mainService.api.openFileDialog();
    if (fileNames.length > 0) {
      await this.mainService.openFile(fileNames[0]);
    }
  }

  async createNewFile() {
    const path = await NewFileDialogComponent.createNewFile(this.dialog, this.mainService.api, async path => {
      // a file open in a tab is not written over
      const open = this.files.tabOfPath(path);
      if (open && !(await this.closeTab(open.id))) return false;
      return true;
    });
    if (path) {
      await this.mainService.openFile(path, { forceReload: true });
    }
  }

  async openRecentFile(path: string) {
    await this.mainService.openFile(path);
  }

  activeFileName(): string {
    return this.getFileName(this.files.activeTab?.path || '');
  }

  getFileName(path: string): string {
    if (!path) return '';
    const lastSlash = Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\'));
    if (lastSlash === -1) return path;
    return path.substring(lastSlash + 1);
  }

  closeFile() {
    const tab = this.files.activeTab;
    if (tab) this.closeTab(tab.id).then();
  }

  // closes a tab, asking first when its file has unsaved changes: false when the user kept it
  async closeTab(id: string): Promise<boolean> {
    const tab = this.files.tab(id);
    if (!tab) return true;
    await this.changes.settled();
    if (this.changes.isUnsaved(id)) {
      const dialogRef = this.dialog.open(ConfirmDialogComponent, {
        data: { text: `${this.getFileName(tab.path)} has unsaved changes, which will be lost. Close it anyway?` },
      });
      if (!(await firstValueFrom(dialogRef.afterClosed()))) {
        return false;
      }
    }
    await this.mainService.closeTab(id);
    this.cdr.markForCheck();
    return true;
  }

  async saveResource() {
    const tab = this.files.activeTab;
    if (!tab) return;
    try {
      const size = await this.mainService.saveResource(tab.id);
      const fileName = this.getFileName(tab.path);
      // the size the backend found on disk after writing: a save which did not reach the file fails instead
      this.snackBar.open(size !== null ? `Saved ${fileName} (${size.toLocaleString()} bytes)` : 'File Saved!', 'OK', {
        duration: 3000,
      });
    } catch (err: any) {
      this.snackBar.open('Error while saving file! ' + err.errorText, 'OK :(', { duration: 5000 });
    }
  }

  // the one history of the window: the tab of the change undone / redone shows (it may be another tab's file)
  async undo() {
    this.isUndoing = true;
    this.cdr.markForCheck();
    try {
      this.showTabOf(await this.changes.undo());
    } finally {
      this.isUndoing = false;
      this.cdr.markForCheck();
    }
  }

  async redo() {
    this.isRedoing = true;
    this.cdr.markForCheck();
    try {
      this.showTabOf(await this.changes.redo());
    } finally {
      this.isRedoing = false;
      this.cdr.markForCheck();
    }
  }

  // The tab an undone / redone change was made in, else (not known) the active one when the change is of its file, else
  // the tab of one of its files
  private showTabOf(change: UndoneChange | null) {
    if (!change) return;
    const active = this.files.activeId$.value;
    if (change.origin && this.files.tab(change.origin)) {
      if (change.origin !== active) this.files.activate(change.origin);
      return;
    }
    if (change.files.length && !change.files.includes(active || '')) {
      const tab = change.files.map(id => this.files.tab(id)).find(t => !!t);
      if (tab) this.files.activate(tab.id);
    }
  }

  toggleUnknownsVisibility() {
    this.mainService.hideHiddenFields$.next(!this.mainService.hideHiddenFields$.getValue());
  }

  toggleMoreDecimals() {
    this.mainService.moreDecimals$.next(!this.mainService.moreDecimals$.getValue());
  }

  async reloadResource() {
    if (this.changes.hasUnsavedChanges$.value) {
      let dialogRef = this.dialog.open(ConfirmDialogComponent, {
        data: {
          text: `${this.activeFileName()} has unsaved changes, which will be lost. Are you sure you want to reload it?`,
        },
      });
      if (!(await firstValueFrom(dialogRef.afterClosed()))) {
        return;
      }
    }
    await this.mainService.reloadResource();
    this.cdr.markForCheck();
  }

  openHomePage() {
    this.api.openUrl(GITHUB_REPOSITORY_URL).then();
  }

  openDocs() {
    this.api.openUrl(DOCS_SITE_URL).then();
  }

  openKofi() {
    this.api.openUrl('https://ko-fi.com/andygura').then();
  }

  reportBug() {
    this.api.openUrl(newGithubIssueUrl('bug', 'New bug report', 'Describe the problem here')).then();
  }

  requestFeature() {
    this.api
      .openUrl(
        newGithubIssueUrl(
          'enhancement',
          'Feature request',
          'Describe here the wanted feature or which new format support should be added or improved',
        ),
      )
      .then();
  }

  formatChange(change: ChangeEntry): string {
    const renderId = splitId(change.id)[1] || change.id;
    // a palette color (0xRRGGBBAA)
    const value = (v: any) =>
      /\/colors\/data\/\d+$/.test(change.id) && typeof v === 'number'
        ? '#' + (v >>> 0).toString(16).padStart(8, '0')
        : v !== null && typeof v === 'object'
          ? Array.isArray(v)
            ? `[${v.length} items]`
            : '{…}'
          : v;
    if (change.op === 'set') {
      return `${renderId} = ${value(change.newValue)}`;
    } else if (change.op === 'bundle') {
      const parts = change.changes.slice(0, 2).map(c => this.formatChange(c));
      const more = change.changes.length > 2 ? ` and ${change.changes.length - 2} more` : '';
      return change.changes.length === 0 ? 'no change' : `${parts.join('; ')}${more}`;
    } else if (change.op === 'array_insert') {
      return `${renderId}[${change.index}] = ${value(change.value)}`;
    } else if (change.op === 'array_remove') {
      return `delete ${renderId}[${change.index}]`;
    } else if (change.op === 'array_swap') {
      return `swap elements ${change.indexA} and ${change.indexB} at ${renderId}`;
    } else {
      return `${renderId} (unknown operation)`;
    }
  }

  openConverter() {
    this.dialog.open(ConverterComponent, {
      width: '800px',
      height: '600px',
      disableClose: true,
    });
  }

  openConfig() {
    this.dialog.open(ConfigComponent, {
      width: '600px',
      maxWidth: '90vw',
      maxHeight: '90vh',
      disableClose: true,
    });
  }
}
