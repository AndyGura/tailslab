import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  inject,
  OnChanges,
  OnDestroy,
  SimpleChanges,
  ViewChild,
} from '@angular/core';
import { ListHideButtonComponent, ListPanelComponent } from '../../common/list-panel/list-panel.component';
import { DetailPaneComponent } from '../../common/detail-pane/detail-pane.component';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { debounceTime, filter, Subject, takeUntil } from 'rxjs';
import { GuiComponent } from '../../gui.component';
import { BlockActionsComponent } from '../../common/block-actions/block-actions.component';
import { ImageViewerComponent } from '../../common/image-viewer/image-viewer.component';
import { chunkTitle } from '../chunk-bundle.block-ui/chunk-bundle.block-ui.component';
import { Resource } from '../../types';
import { PackTextureEntry } from '../../../../services/api/api-types';
import { EntryListComponent, EntryListItem } from '../../common/entry-list/entry-list.component';
import { idSuffix, isIdWithin } from '../../../../utils/join-id';

// The row of a texture in the list: its name and size
export function packTextureRow(entry: PackTextureEntry): EntryListItem {
  return {
    key: entry.path,
    label: entry.name,
    detail: entry.width ? `${entry.width}x${entry.height}` : null,
    icon: entry.error ? 'broken_image' : 'image',
  };
}

// The stats the image viewer shows for a texture: its stored format and mipmaps
export function packTextureStats(entry: PackTextureEntry): { label: string; value: string }[] {
  return [
    ...(entry.format ? [{ label: 'Format', value: entry.format }] : []),
    ...(entry.mipmaps ? [{ label: 'Mipmaps', value: `${entry.mipmaps}` }] : []),
  ];
}

/**
 * A Black Box texture pack (TPK: NFS HP2 PS2 `Nfs6Ps2TexturePack`, NFSU / NFSU2 / NFSMW `NfsuTexturePack`) as an image
 * archive, like SHPI: its textures on the left (`texture_pack_textures`: name, stored format, size; in the archives'
 * `EntryListComponent` and `ListPanelComponent`), the selected one on the right (`DetailPaneComponent`) in the image
 * viewer as a resource of its own (its record: `PackTextureSerializer`): the image and its mipmaps (M0..Mn), its
 * format, PNG export and import into its stored format
 */
@Component({
  selector: 'app-texture-pack-block-ui',
  templateUrl: './texture-pack.block-ui.component.html',
  styleUrls: [
    '../../library/archive.block-ui/archive.block-ui.component.scss',
    './texture-pack.block-ui.component.scss',
  ],
  host: { class: 'full-screen-editor' },
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    EntryListComponent,
    ListPanelComponent,
    ListHideButtonComponent,
    DetailPaneComponent,
    MatProgressSpinner,
    BlockActionsComponent,
    ImageViewerComponent,
  ],
})
export class TexturePackBlockUiComponent extends GuiComponent implements OnChanges, OnDestroy {
  readonly cdr = inject(ChangeDetectorRef);

  @ViewChild(ImageViewerComponent) private viewer?: ImageViewerComponent;

  textures: PackTextureEntry[] = [];
  // the textures' rows in the list
  rows: EntryListItem[] = [];
  selected: PackTextureEntry | null = null;
  // the selected texture's record, its resource
  texture: Resource | null = null;
  textureStats: { label: string; value: string }[] = [];
  loading = false;
  error: string | null = null;

  private readonly destroyed$ = new Subject<void>();
  private loadToken = 0;

  constructor() {
    super();
    // an import changes the pack's data chunk, not the record the viewer shows
    this.changes.change$
      .pipe(
        filter(id => !!this.resourceId && isIdWithin(id, this.resourceId)),
        debounceTime(150),
        takeUntil(this.destroyed$),
      )
      .subscribe(() => {
        this.viewer?.reload();
        this.load().then();
      });
    // a texture shown from another editor (`MainService.revealResource`: "Edit texture" of a 3D editor) selected
    this.mainService.reveal$.pipe(takeUntil(this.destroyed$)).subscribe(() => this.reveal());
  }

  // the texture revealed already: once per reveal (a list loaded again keeps the user's selection)
  private revealed: string | null = null;

  // selects the texture of the revealed resource when it is one of this pack's
  private reveal() {
    const id = this.mainService.reveal$.value;
    if (!id) {
      this.revealed = null;
      return;
    }
    // the pack may be the file's root block: its resources' ids follow it after `__`, not `/`
    if (id === this.revealed || !this.resourceId || id === this.resourceId || !isIdWithin(id, this.resourceId)) {
      return;
    }
    const path = idSuffix(this.resourceId, id);
    const entry = this.textures.find(t => path === t.path || path.startsWith(t.path + '/'));
    if (entry) {
      this.revealed = id;
      this.select(entry).then();
    }
  }

  get title(): string {
    return chunkTitle(this.resourceSchema, this.resourceData);
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes.hasOwnProperty('resourceId') || changes.hasOwnProperty('resourceData')) {
      this.load().then();
    }
  }

  async load() {
    const token = ++this.loadToken;
    const id = this.resourceId;
    if (!id) {
      return;
    }
    this.loading = true;
    this.cdr.markForCheck();
    try {
      const textures = await this.mainService.api.texturePackTextures(id);
      if (token !== this.loadToken) {
        return;
      }
      this.textures = textures;
      this.rows = textures.map(packTextureRow);
      await this.select(textures.find(t => t.path === this.selected?.path) ?? textures[0] ?? null);
      this.reveal();
    } catch (err) {
      if (token !== this.loadToken) {
        return;
      }
      console.error('Could not list the textures', err);
      this.textures = [];
      this.rows = [];
      await this.select(null);
    } finally {
      if (token === this.loadToken) {
        this.loading = false;
        this.cdr.markForCheck();
      }
    }
  }

  selectPath(path: string) {
    this.select(this.textures.find(t => t.path === path) ?? null).then();
  }

  async select(entry: PackTextureEntry | null) {
    this.selected = entry;
    this.textureStats = entry ? packTextureStats(entry) : [];
    this.error = entry?.error ?? null;
    this.cdr.markForCheck();
    if (!entry || entry.error || !this.resourceId || !this.resourceSchema) {
      this.texture = null;
      return;
    }
    const pack: Resource = {
      id: this.resourceId,
      name: this.resourceName || '',
      data: this.resourceData,
      schema: this.resourceSchema,
    };
    try {
      const texture = await this.mainService.childResource(pack, entry.path);
      if (this.selected === entry) {
        this.texture = { ...texture, name: entry.name };
      }
    } catch (err) {
      if (this.selected !== entry) {
        return;
      }
      console.error('Could not open the texture', err);
      this.texture = null;
      this.error = `${err}`;
    }
    this.cdr.markForCheck();
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }
}
