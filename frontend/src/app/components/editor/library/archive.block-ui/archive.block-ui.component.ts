import { ChangeDetectionStrategy, Component, inject, forwardRef, Input } from '@angular/core';
import { BlockData, BlockSchema } from '../../types';
import { isFileId, joinId } from '../../../../utils/join-id';
import { fileFormatIcon } from '../../../../utils/file-format-icon';
import { SubscribableGuiComponent } from '../../gui.component';
import { MatDialog } from '@angular/material/dialog';
import { ArchiveItemEditDialogComponent } from '../../common/archive-item-edit.dialog/archive-item-edit.dialog.component';
import { ArchiveDelegateItemTypeDialogComponent } from '../../common/archive-delegate-item-type.dialog/archive-delegate-item-type.dialog.component';
import { filter, firstValueFrom, Subject, takeUntil } from 'rxjs';
import { blockClassStr } from '../../../../utils/block_class_str';
import { MatSnackBar } from '@angular/material/snack-bar';
import { isLazyStub } from '../../../../utils/lazy';
import { MatTooltip } from '@angular/material/tooltip';
import { BlockActionsComponent } from '../../common/block-actions/block-actions.component';
import { MatIcon } from '@angular/material/icon';
import { MatButton } from '@angular/material/button';
import { CompoundBlockUiComponent } from '../compound.block-ui/compound.block-ui.component';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { EditorComponent } from '../../editor.component';
import {
  EntryListAction,
  EntryListActionEvent,
  EntryListComponent,
  EntryListItem,
} from '../../common/entry-list/entry-list.component';
import { ListHideButtonComponent, ListPanelComponent } from '../../common/list-panel/list-panel.component';
import { DetailPaneComponent } from '../../common/detail-pane/detail-pane.component';
import { LinkedFilesComponent } from '../../common/linked-files/linked-files.component';

// an unloaded entry (`isLazyStub`) has `alias` only, until it is selected
type ArchiveChildData = {
  alias: string | null;
  item: BlockData;
  post_offset_payload: number[];
};

// An entry of the list: its index in the block's list (`entriesField`) and its value (an archive's child)
export type ArchiveEntry = { index: number; value: any };

// The selection: an entry ([index, value]), the block's own fields, none
export type ArchiveSelection = [number, any] | '___headers___' | null;

// The selected entry as its editor gets it
export type EntryResource = { id: string; data: any; schema: any; name: string };

// the buttons of the entries' rows: move, remove, and edit when the entries can be edited
const ROW_ACTIONS: EntryListAction[] = [
  { id: 'up', icon: 'arrow_upward', tooltip: 'Move up', className: 'move-item-button' },
  { id: 'down', icon: 'arrow_downward', tooltip: 'Move down', className: 'move-item-button' },
  { id: 'remove', icon: 'delete', tooltip: 'Remove item', color: 'warn', className: 'remove-item-button' },
];
const ROW_ACTIONS_WITH_EDIT: EntryListAction[] = [{ id: 'edit', icon: 'edit', tooltip: 'Edit item' }, ...ROW_ACTIONS];

/**
 * An archive (`ArchiveBlock`: WWWW, SHPI, BIGF, C0FB...): its entries on the left (named by their alias; edited, moved,
 * removed, added) in `EntryListComponent` (in a `ListPanelComponent`), the selected one on the right in its own editor
 * (in a `DetailPaneComponent`), the archive's own fields with its linked files first. A subclass shows another list of entries the same way
 * (`entriesField` and the entry methods): `ChunkBundleBlockUiComponent`. The rows (`rows`: label, detail, icon... of
 * the entry methods) are made once per change of the entries, not per check: a file of thousands of entries stays fast
 */
// forwardRef: EditorComponent imports this component back
@Component({
  selector: 'app-archive-block-ui',
  templateUrl: './archive.block-ui.component.html',
  styleUrls: ['./archive.block-ui.component.scss'],
  host: { class: 'full-screen-editor' },
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    EntryListComponent,
    MatTooltip,
    BlockActionsComponent,
    MatIcon,
    MatButton,
    ListPanelComponent,
    ListHideButtonComponent,
    DetailPaneComponent,
    CompoundBlockUiComponent,
    MatProgressSpinner,
    LinkedFilesComponent,
    forwardRef(() => EditorComponent),
  ],
})
export class ArchiveBlockUiComponent extends SubscribableGuiComponent<{ [key: string]: any }> {
  // the block's linked files (`app-linked-files`: a track texture archive's sky files) shown with its own fields; false
  // in a host showing them itself (the track viewer's data view)
  @Input() linkedFilesPanel = true;
  // the field of the block with the entries, their title (a subclass may set them from the block: `setupSchema`)
  entriesField: string = 'children';
  entriesLabel: string = 'Children';
  // entries the list shows on demand only (`isCollapsedEntry`: a chunk bundle's undecoded chunks), what they are
  readonly collapsedEntriesLabel: string = '';
  showCollapsedEntries = false;
  // the entries can be edited in a dialog (an archive's alias) and added
  readonly canEditEntries: boolean = true;
  readonly canAddEntries: boolean = true;
  childSchema: BlockSchema | undefined;
  supportsAliases: boolean = false;
  // the entries can be images (SHPI): image files can be added from disk
  canImportImages: boolean = false;
  isImporting: boolean = false;

  override get resourceSchema(): BlockSchema | undefined {
    return super.resourceSchema;
  }

  override set resourceSchema(value: BlockSchema | undefined) {
    super.resourceSchema = value;
    this.setupSchema(value);
  }

  // the schema of the entries, read from the block's
  protected setupSchema(value: BlockSchema | undefined) {
    this.childSchema = undefined;
    this.supportsAliases = false;
    this.canImportImages = false;
    if (value) {
      const childrenField = value.fields.find((x: { name: string; schema: BlockSchema }) => x.name === 'children');
      if (childrenField) {
        const childSchema = childrenField.schema.child_schema;
        this.supportsAliases = childSchema.fields.some((x: { name: string }) => x.name === 'alias');
        this.childSchema = childSchema.fields.find(
          (x: { name: string; schema: BlockSchema }) => x.name === 'item',
        )?.schema;
        this.canImportImages = (this.childSchema?.possible_resource_schemas || []).some((s: BlockSchema) =>
          s.block_class_mro.split('__').includes('EacImage'),
        );
      }
    }
  }

  override get resourceId(): string | undefined {
    return super.resourceId;
  }

  override set resourceId(value: string | undefined) {
    super.resourceId = value;
    this.reveal();
  }

  override get resourceData(): { [key: string]: any } | undefined {
    return super.resourceData;
  }

  override set resourceData(value: { [key: string]: any } | undefined) {
    super.resourceData = value;
    this.invalidateEntries();
    this.updateSelectionOnDataChange();
    this.reveal();
  }

  // every entry of the block's list
  get allEntries(): any[] {
    return this.resourceData?.[this.entriesField] || [];
  }

  // the shown entries, their rows, the position of each in them and the number of collapsed ones, made again after a
  // change of the data (the list's entries are moved in place)
  private entriesCache: ArchiveEntry[] | null = null;
  private rowsCache: EntryListItem[] | null = null;
  private positionsCache: Map<number, number> | null = null;
  private collapsedCountCache: number | null = null;

  private invalidateEntries() {
    this.entriesCache = this.rowsCache = this.positionsCache = this.collapsedCountCache = null;
    // an entry inserted or removed changes the list in place: the names are counted again
    this.duplicateAliasesKey = null;
  }

  // the entries the list shows (`isShownEntry`, the collapsed ones on demand), by their index in the block's list
  get entries(): ArchiveEntry[] {
    return (this.entriesCache ??= this.allEntries
      .map((value, index) => ({ index, value }))
      .filter(e => this.isShownEntry(e.value) && (this.showCollapsedEntries || !this.isCollapsedEntry(e.value))));
  }

  // the rows of the shown entries (`entryRow`)
  get rows(): EntryListItem[] {
    if (!this.rowsCache) {
      const entries = this.entries;
      this.rowsCache = entries.map((entry, position) => this.entryRow(entry, position, entries.length));
    }
    return this.rowsCache;
  }

  // the row of an entry, its `position` among the `count` shown ones: its label, detail, icon, whether it is loaded,
  // unnamed or named as another one, its first / last place (no moving up / down)
  protected entryRow(entry: ArchiveEntry, position: number, count: number): EntryListItem {
    const loading = this.isEntryLoading(entry.value);
    const duplicate = this.entryDuplicate(entry.value);
    return {
      key: entry.index,
      label: this.entryLabel(entry.value, entry.index),
      detail: this.entryDetail(entry.value),
      icon: this.entryIcon(entry.value),
      iconDimmed: loading,
      iconTooltip: loading ? 'Not loaded yet' : '',
      muted: this.entryUnnamed(entry.value),
      badge: duplicate ? `#${entry.index}` : null,
      badgeTooltip: duplicate ? 'Another item has the same name' : '',
      disabledActions: [...(position === 0 ? ['up'] : []), ...(position === count - 1 ? ['down'] : [])],
    };
  }

  // the row of the entry at `index` made again (after it is loaded: its icon, label)
  private refreshRow(index: number) {
    const position = this.entryPosition(index);
    if (this.rowsCache && position !== undefined) {
      const rows = [...this.rowsCache];
      rows[position] = this.entryRow(this.entries[position], position, rows.length);
      this.rowsCache = rows;
    }
  }

  // the position of the entry at `index` among the shown ones, undefined when it is not shown
  private entryPosition(index: number): number | undefined {
    return (this.positionsCache ??= new Map(this.entries.map((e, position) => [e.index, position]))).get(index);
  }

  // the index of the selected entry, null for the archive's own fields or none
  get selectedKey(): number | null {
    return Array.isArray(this.selectedValue) ? this.selectedValue[0] : null;
  }

  selectEntry(index: number) {
    this.selectedValue = [index, this.allEntries[index]];
  }

  // the buttons of the rows, none when the archive is read only
  get rowActions(): EntryListAction[] {
    return this.disabled ? [] : this.canEditEntries ? ROW_ACTIONS_WITH_EDIT : ROW_ACTIONS;
  }

  onRowAction(event: EntryListActionEvent) {
    const index = event.key as number;
    if (event.action === 'edit') {
      this.editItem(index).then();
    } else if (event.action === 'up') {
      this.moveItemUp(index);
    } else if (event.action === 'down') {
      this.moveItemDown(index);
    } else if (event.action === 'remove') {
      this.removeItem(index).then();
    }
  }

  // the number of entries the list shows on demand only
  get collapsedEntriesCount(): number {
    return (this.collapsedCountCache ??= this.allEntries.filter(
      value => this.isShownEntry(value) && this.isCollapsedEntry(value),
    ).length);
  }

  toggleCollapsedEntries() {
    this.showCollapsedEntries = !this.showCollapsedEntries;
    this.invalidateEntries();
    this.updateSelectionOnDataChange();
  }

  // the block has fields besides its entries (an archive's header), else its description is shown for them
  get hasHeaderFields(): boolean {
    return (this.resourceSchema?.fields || []).some((x: { name: string }) => x.name !== this.entriesField);
  }

  // whether the list shows an entry
  protected isShownEntry(value: any): boolean {
    return true;
  }

  // whether the list shows an entry on demand only
  protected isCollapsedEntry(value: any): boolean {
    return false;
  }

  private _selectedValue: ArchiveSelection = null;

  get selectedValue(): ArchiveSelection {
    return this._selectedValue;
  }

  set selectedValue(value: ArchiveSelection) {
    this._selectedValue = value;
    if (value && value !== '___headers___') {
      const loading = this.isEntryLoading(value[1]);
      (loading ? this.ensureEntryLoaded(value[0]) : Promise.resolve())
        .then(() => this.entryLoaded(value[0]))
        .then(() => {
          if (loading) {
            this.refreshRow(value[0]);
          }
          if (this._selectedValue === value || loading) {
            this.cdr.markForCheck();
          }
        });
    }
  }

  // after the selected entry is loaded
  protected entryLoaded(index: number): Promise<void> | void {}

  // the entry is parsed by the backend on first use, its object is filled in place
  private ensureEntryLoaded(index: number): Promise<void> {
    const [path, part] = this.lazyPart(index);
    return this.mainService.ensureLoaded(joinId(this.resourceId!, path), part);
  }

  // the path and object of the lazy part of an entry
  protected lazyPart(index: number): [string, any] {
    return [`children/${index}`, this.allEntries[index]];
  }

  isEntryLoading(value: any): boolean {
    return isLazyStub(value);
  }

  private shownResource: EntryResource | null = null;

  // the selected entry for its editor: the same object while its values are (as a template's object literal)
  entryResource(index: number, value: any): EntryResource {
    const resource = this.makeEntryResource(index, value);
    const shown = this.shownResource;
    if (
      !shown ||
      shown.id !== resource.id ||
      shown.data !== resource.data ||
      shown.schema !== resource.schema ||
      shown.name !== resource.name
    ) {
      this.shownResource = resource;
    }
    return this.shownResource!;
  }

  protected makeEntryResource(index: number, value: any): EntryResource {
    return {
      id: joinId(this.resourceId || '', `children/${index}/item`),
      data: value.item,
      schema: this.childSchema,
      name: value.alias || index.toString(),
    };
  }

  // a second, smaller label of an entry, none for an archive's
  entryDetail(value: any): string | null {
    return null;
  }

  // the entry has no name of its own (an archive's without alias)
  entryUnnamed(value: any): boolean {
    return this.supportsAliases && !value.alias;
  }

  // another entry has the same name
  entryDuplicate(value: any): boolean {
    return this.duplicateAliases.has(value.alias || '');
  }

  // the entry the list selects first
  protected defaultEntry(entries: ArchiveEntry[]): ArchiveEntry {
    return entries[0];
  }

  // the same entry after a change of the data (an archive's by its alias)
  protected sameEntry(value: any, previous: any): boolean {
    return (
      value === previous || (previous.alias !== null && previous.alias !== undefined && value.alias === previous.alias)
    );
  }

  private readonly dialog = inject(MatDialog);
  private readonly snackBar = inject(MatSnackBar);
  private readonly destroyed$ = new Subject<void>();

  constructor() {
    super();
    // a change in an entry (a rename in the edit dialog, an edit in the entry's editor) is notified to the most
    // specific component only: its row is made again, every row after a rename (the duplicate names)
    this.changes.change$
      .pipe(
        takeUntil(this.destroyed$),
        filter(id => !!this.resourceId && id.startsWith(joinId(this.resourceId, this.entriesField) + '/')),
      )
      .subscribe(id => {
        if (id.endsWith('/alias')) {
          this.rowsCache = null;
          this.duplicateAliasesKey = null;
        } else {
          this.refreshRow(parseInt(id.slice(joinId(this.resourceId!, this.entriesField).length + 1), 10));
        }
        this.cdr.markForCheck();
      });
    // a resource of an entry shown (`MainService.revealResource`: from another file's editor): the entry selected,
    // the entry's own editor then selects its part of it
    this.mainService.reveal$.pipe(takeUntil(this.destroyed$)).subscribe(id => {
      if (!id) this.revealed = null;
      this.reveal();
    });
  }

  // the resource revealed already: once per reveal (the data replaced after a save keeps the user's selection)
  private revealed: string | null = null;

  private reveal() {
    const id = this.mainService.reveal$.value;
    if (id && id !== this.revealed && this.revealEntry(id)) {
      this.revealed = id;
      this.cdr.markForCheck();
    }
  }

  // selects the entry holding the resource `id`: false when it is none of this list's
  revealEntry(id: string): boolean {
    if (!this.resourceId) return false;
    const prefix = joinId(this.resourceId, this.entriesField) + '/';
    if (!id.startsWith(prefix)) return false;
    const index = parseInt(id.slice(prefix.length), 10);
    if (!(index >= 0 && index < this.allEntries.length)) return false;
    if (this.selectedKey !== index) this.selectEntry(index);
    return true;
  }

  override ngOnDestroy(): void {
    super.ngOnDestroy();
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  // a free name for a new entry: new0, new1...
  private newAlias(): string {
    const taken = new Set((this.allEntries as ArchiveChildData[]).map(c => (c.alias || '').toLowerCase()));
    let n = 0;
    while (taken.has(`new${n}`)) n++;
    return `new${n}`;
  }

  override onExternalChanges() {
    super.onExternalChanges();
    this.invalidateEntries();
    this.updateSelectionOnDataChange();
  }

  private updateSelectionOnDataChange() {
    this.selectedValue = this.getSelectionAfterDataChange(this.selectedValue);
    this.cdr.markForCheck();
  }

  private getSelectionAfterDataChange(lastSelectedValue: ArchiveSelection): ArchiveSelection {
    if (!super.resourceData) return null;
    const entries = this.entries;
    if (!lastSelectedValue) {
      if (entries.length == 0) return '___headers___';
      const entry = this.defaultEntry(entries);
      return [entry.index, entry.value];
    }
    if (lastSelectedValue === '___headers___') {
      return lastSelectedValue;
    }
    if (entries.some(e => e.index === lastSelectedValue[0] && e.value === lastSelectedValue[1])) {
      return lastSelectedValue;
    }
    const same = entries.find(e => this.sameEntry(e.value, lastSelectedValue[1]));
    if (same) {
      return [same.index, same.value];
    }
    if (entries.length == 0) return '___headers___';
    const entry = [...entries].reverse().find(e => e.index <= lastSelectedValue[0]) ?? entries[0];
    return [entry.index, entry.value];
  }

  async addItem() {
    const id = joinId(this.resourceId!, this.entriesField);
    let newItemKwargs = {};
    if (this.childSchema?.block_class_mro.includes('DelegateBlock__')) {
      const dialogRef = this.dialog.open(ArchiveDelegateItemTypeDialogComponent, {
        data: { schemas: this.childSchema.possible_resource_schemas },
      });
      const selection = await firstValueFrom(dialogRef.afterClosed());
      if (selection === undefined) {
        return;
      }
      newItemKwargs = { item: { choice_index: selection } };
    }
    const newItem = await this.mainService.getNewItemData(id, newItemKwargs);
    if (newItem === null) return;
    if (this.supportsAliases && !newItem.alias) {
      newItem.alias = this.newAlias();
    }
    this.emitNewChange({
      op: 'array_insert',
      id: id,
      index: this.allEntries.length,
      value: newItem,
    });
  }

  // image files picked on disk become new 32-bit images at the end, as one undoable change
  async importImagesFromDisk() {
    const paths = await this.mainService.api.openFileDialog(true, [
      'Images (*.png;*.jpg;*.jpeg;*.bmp;*.gif;*.tga;*.webp;*.tif;*.tiff)',
      'All files (*.*)',
    ]);
    if (!paths || paths.length === 0) return;
    this.isImporting = true;
    this.cdr.markForCheck();
    try {
      const { items, skipped } = await this.mainService.api.newImagesFromFiles(this.resourceId!, paths);
      const id = joinId(this.resourceId!, this.entriesField);
      const start = this.allEntries.length;
      if (items.length > 0) {
        this.emitNewChange({
          op: 'bundle',
          changes: items.map((value, i) => ({
            op: 'array_insert',
            id,
            index: start + i,
            value,
            timestamp: Date.now(),
          })),
        });
        this.selectedValue = [start, this.allEntries[start]];
        this.updateSelectionOnDataChange();
      }
      const added = `${items.length} image${items.length === 1 ? '' : 's'} added`;
      const skippedText = skipped.map(([name, reason]) => `${name} (${reason})`).join(', ');
      this.snackBar.open(skippedText ? `${added}. Skipped: ${skippedText}` : added, 'OK', { duration: 6000 });
    } finally {
      this.isImporting = false;
      this.cdr.markForCheck();
    }
  }

  async removeItem(index: number) {
    // the change keeps the removed entry for undo: it has to be the parsed one
    await this.ensureEntryLoaded(index);
    this.emitNewChange({
      op: 'array_remove',
      id: joinId(this.resourceId!, this.entriesField),
      index,
      oldValue: this.allEntries[index],
    });
  }

  // the index of the shown entry before / after the one at `index` in the block's list, null for none
  neighbourIndex(index: number, step: -1 | 1): number | null {
    const position = this.entryPosition(index);
    return position === undefined ? null : (this.entries[position + step]?.index ?? null);
  }

  // the entry and the shown one before it change places (the hidden ones between them stay)
  moveItemUp(index: number) {
    this.swapItems(index, this.neighbourIndex(index, -1));
  }

  moveItemDown(index: number) {
    this.swapItems(index, this.neighbourIndex(index, 1));
  }

  private swapItems(index: number, other: number | null) {
    if (other === null) return;
    this.emitNewChange({
      op: 'array_swap',
      id: joinId(this.resourceId!, this.entriesField),
      indexA: index,
      indexB: other,
    });
  }

  async editItem(index: number) {
    await this.ensureEntryLoaded(index);
    this.dialog.open(ArchiveItemEditDialogComponent, {
      data: {
        id: joinId(this.resourceId || '', `children/${index}`),
        data: this.allEntries[index],
        schema: this.resourceSchema?.fields.find((x: { name: string; schema: BlockSchema }) => x.name === 'children')
          ?.schema.child_schema,
        name: this.allEntries[index].alias || index.toString(),
      },
    });
  }

  // titles of the archive kinds the GUI shows, by block class (a subclass without one takes its base class's)
  private static readonly ARCHIVE_TITLES: { [className: string]: string } = {
    ShpiBlock: 'SHPI images',
    WwwwBlock: 'WWWW archive',
    BigfBlock: 'BIGF archive',
    C0fbBlock: 'C0FB archive',
    NfsuChunkBundle: 'Chunk bundle',
    NfsuStreamBundle: 'Stream file',
    NfsuModelBundle: 'Bundle of models',
    Nfs6Ps2ChunkBundle: 'Chunk bundle',
    Nfs6Ps2ModelBundle: 'Bundle of models',
  };

  get archiveTitle(): string {
    const classes: string[] = (this.resourceSchema?.block_class_mro || '').split('__');
    const titled = classes.find((name: string) => ArchiveBlockUiComponent.ARCHIVE_TITLES[name]);
    return titled ? ArchiveBlockUiComponent.ARCHIVE_TITLES[titled] : blockClassStr(this.resourceSchema!) || 'Headers';
  }

  // the compression of a compressed file (QFS) whose content is this archive
  get compressionLabel(): string | null {
    if (!this.resourceId?.endsWith('__data')) return null;
    const opened: any = this.mainService.fileResource(this.resourceId);
    if (!opened?.schema?.block_class_mro?.includes('EacCompressedBlock')) return null;
    const flags = opened.data?.compression_flags;
    if (typeof flags !== 'number') return null;
    // NFS HP2 PS2's COMP, NFSU's JDLZ: the first letter of their magic
    if (flags === 0x43 || flags === 0x4a) return flags === 0x43 ? 'COMP' : 'JDLZ';
    const kind = flags & 0xfe;
    return kind === 0x10
      ? 'RefPack'
      : kind === 0x46
        ? 'QFS2'
        : [0x30, 0x32, 0x34].includes(kind)
          ? 'QFS3'
          : 'compressed';
  }

  // names the converter's export gives the entries of TNFS car (CFM) and track (FAM) files
  private static readonly WWWW_SLOT_NAMES: { [extension: string]: string[] } = {
    '.CFM': ['high-poly', 'high-poly textures', 'low-poly', 'low-poly textures'],
    '.FAM': ['background', 'foreground', 'skybox', 'props'],
  };

  entryLabel(child: ArchiveChildData, index: number): string {
    if (child.alias) return child.alias;
    const id = this.resourceId || '';
    const extension = isFileId(id) ? id.slice(id.lastIndexOf('.')).toUpperCase() : null;
    const names = extension ? ArchiveBlockUiComponent.WWWW_SLOT_NAMES[extension] : undefined;
    if (names && this.allEntries.length === names.length) {
      return `${index} · ${names[index]}`;
    }
    return index.toString();
  }

  private duplicateAliasesKey: any = null;
  private duplicateAliasesCache = new Set<string>();

  get duplicateAliases(): Set<string> {
    const children = this.resourceData?.['children'] as ArchiveChildData[] | undefined;
    if (children !== this.duplicateAliasesKey) {
      this.duplicateAliasesKey = children;
      const seen = new Set<string>();
      this.duplicateAliasesCache = new Set<string>();
      for (const c of children || []) {
        if (!c.alias) continue;
        if (seen.has(c.alias)) this.duplicateAliasesCache.add(c.alias);
        seen.add(c.alias);
      }
    }
    return this.duplicateAliasesCache;
  }

  entryIcon(child: ArchiveChildData): string {
    let block_class_mro = '';
    if (this.childSchema) {
      if (this.childSchema.block_class_mro.includes('DelegateBlock__')) {
        // an unloaded entry: the kind the backend guessed from its first bytes
        if (!child.item) return (child as any).__kind__ ? fileFormatIcon((child as any).__kind__) : 'hourglass_empty';
        block_class_mro = this.childSchema.possible_resource_schemas[child.item.choice_index].block_class_mro;
      } else {
        block_class_mro = this.childSchema.block_class_mro;
      }
    }
    return fileFormatIcon(block_class_mro);
  }

  protected readonly joinId = joinId;
  protected readonly blockClassStr = blockClassStr;
}
