import { ChangeDetectionStrategy, Component, forwardRef } from '@angular/core';
import { MatTooltip } from '@angular/material/tooltip';
import { MatIcon } from '@angular/material/icon';
import { MatButton } from '@angular/material/button';
import { ListHideButtonComponent, ListPanelComponent } from '../../common/list-panel/list-panel.component';
import { DetailPaneComponent } from '../../common/detail-pane/detail-pane.component';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import {
  ArchiveBlockUiComponent,
  ArchiveEntry,
  EntryResource,
} from '../../library/archive.block-ui/archive.block-ui.component';
import { BlockActionsComponent } from '../../common/block-actions/block-actions.component';
import { CompoundBlockUiComponent } from '../../library/compound.block-ui/compound.block-ui.component';
import { EditorComponent } from '../../editor.component';
import { EntryListComponent } from '../../common/entry-list/entry-list.component';
import { LinkedFilesComponent } from '../../common/linked-files/linked-files.component';
import { BlockSchema } from '../../types';
import { fileFormatIcon } from '../../../../utils/file-format-icon';
import { isLazyStub, lazyLabel } from '../../../../utils/lazy';
import { joinId } from '../../../../utils/join-id';

// whether a chunk's block is one the parser does not decode
const isUndecoded = (schema: BlockSchema | undefined): boolean =>
  !schema || schema.block_class_mro.split('__')[0] === 'UnknownChunk';

// A chunk's kind: the first phrase of its block's description ("Mesh pack", "Texture pack", "Collision volumes"),
// "Undecoded chunk" for one the parser does not decode
export function chunkKind(schema: BlockSchema | undefined): string {
  if (isUndecoded(schema)) {
    return 'Undecoded chunk';
  }
  const className = schema!.block_class_mro.split('__')[0];
  const phrase = (schema!.block_description || className).split(/:\s|\s\(|,\s|\.\s/)[0].trim();
  return phrase.charAt(0).toUpperCase() + phrase.substring(1);
}

// The block of the first sub-chunk of a chunk (`schema`: the chunk's block) when it is a header (its class ends with
// "Header": a pack's), else undefined
export function chunkHeaderSchema(schema: BlockSchema | undefined, data: any): BlockSchema | undefined {
  const subChunks = schema?.fields?.find((x: { name: string }) => x.name === 'sub_chunks')?.schema.child_schema;
  const header = subChunks?.possible_resource_schemas?.[data?.sub_chunks?.[0]?.choice_index];
  return header?.block_class_mro.split('__')[0].endsWith('Header') ? header : undefined;
}

// A chunk's name: the one the backend read from its header without parsing the chunk (`lazyLabel`), else the "name"
// or "file_path" of its loaded header (`chunkHeaderSchema`: a pack's "eLabInGame", "TRACK", a mesh's "ROCKET"),
// without the folders, extension and trailing zeros; null for none
export function chunkName(schema: BlockSchema | undefined, data: any): string | null {
  const label = lazyLabel(data);
  if (label !== null) {
    return label;
  }
  if (isLazyStub(data) || !chunkHeaderSchema(schema, data) || isLazyStub(data.sub_chunks[0].data)) {
    return null;
  }
  const header = data.sub_chunks[0].data;
  const value = [header?.name, header?.file_path].find(x => typeof x === 'string' && x.replace(/\0/g, '').trim());
  if (!value) {
    return null;
  }
  const base = value.replace(/\0+$/, '').trim().split(/[\\/]/).pop()!;
  return base.replace(/\.[^.]*$/, '') || base;
}

// A size in bytes, KB, MB
export function byteSize(bytes: number): string {
  return bytes < 1024
    ? `${bytes} B`
    : bytes < 1024 * 1024
      ? `${Math.round(bytes / 1024)} KB`
      : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

// A chunk's title: its kind and name ("Mesh pack · eLabInGame")
export function chunkTitle(schema: BlockSchema | undefined, data: any): string {
  return [chunkKind(schema), chunkName(schema, data)].filter(x => x).join(' · ');
}

/**
 * A Black Box chunk bundle (NFSU / NFSU2 / NFSMW `NfsuChunkBundle`, NFS HP2 PS2 `Nfs6Ps2ChunkBundle`: `*.BUN`, `*.BIN`,
 * `*.LZC`) or a pack of chunks in it (NFS HP2 PS2 mesh pack `Nfs6Ps2SolidPack`, NFSU geometry pack `NfsuSolidPack`:
 * their meshes) shown as an archive (`ArchiveBlockUiComponent`): its chunks (`chunks`, a pack's `sub_chunks` or
 * `chunks`) on the left, named by the name in their
 * header (`chunkName`, known before they are opened) with their kind and size, the padding chunks `ZeroChunk` not
 * listed, the undecoded ones (`UnknownChunk`) on demand only; the selected one on the right in its own editor (a mesh
 * in the 3D viewer, a texture pack's images, the car types table...), the first chunk with an editor of its own
 * selected first. Chunks are moved and removed, not renamed or added
 */
@Component({
  selector: 'app-chunk-bundle-block-ui',
  templateUrl: '../../library/archive.block-ui/archive.block-ui.component.html',
  styleUrls: ['../../library/archive.block-ui/archive.block-ui.component.scss'],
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
export class ChunkBundleBlockUiComponent extends ArchiveBlockUiComponent {
  override readonly canEditEntries = false;
  override readonly canAddEntries = false;
  override readonly collapsedEntriesLabel = 'undecoded';

  protected override setupSchema(value: BlockSchema | undefined) {
    this.supportsAliases = false;
    this.canImportImages = false;
    const fields = value?.fields || [];
    // a bundle's chunks, a pack's sub-chunks (an NFSU geometry pack's `chunks`)
    const isBundle = (value?.block_class_mro.split('__')[0] || '').endsWith('Bundle');
    this.entriesField = fields.some((x: { name: string }) => x.name === 'sub_chunks') ? 'sub_chunks' : 'chunks';
    this.entriesLabel = isBundle ? 'Chunks' : 'Contents';
    this.isPack = !isBundle;
    this.childSchema = fields.find((x: { name: string; schema: BlockSchema }) => x.name === this.entriesField)?.schema
      .child_schema;
  }

  // whether it is a pack of a bundle (a mesh pack, an NFSU geometry pack), not a bundle
  private isPack = false;

  // a pack's kind and name, a bundle's title
  override get archiveTitle(): string {
    return this.isPack ? chunkTitle(this.resourceSchema, this.resourceData) : super.archiveTitle;
  }

  // the block of a chunk (an entry: {choice_index, data})
  private chunkSchema(value: any): BlockSchema | undefined {
    return this.childSchema?.possible_resource_schemas?.[value?.choice_index];
  }

  protected override isShownEntry(value: any): boolean {
    return this.chunkSchema(value)?.block_class_mro.split('__')[0] !== 'ZeroChunk';
  }

  protected override isCollapsedEntry(value: any): boolean {
    return isUndecoded(this.chunkSchema(value));
  }

  // the chunk's name, else its kind
  override entryLabel(value: any, index: number): string {
    return chunkName(this.chunkSchema(value), value.data) ?? chunkKind(this.chunkSchema(value));
  }

  // the kind of a named chunk, the id of an undecoded one, the payload's size (known without loading it)
  override entryDetail(value: any): string | null {
    const schema = this.chunkSchema(value);
    // an NFSU geometry pack's id field is "header"
    const id = value.data?.chunk_id ?? value.data?.header;
    const length = value.data?.chunk_length;
    const parts = [
      chunkName(schema, value.data) !== null ? chunkKind(schema) : null,
      isUndecoded(schema) && typeof id === 'number' ? `0x${id.toString(16).padStart(8, '0')}` : null,
      typeof length === 'number' ? byteSize(length) : null,
    ];
    return parts.filter(x => x).join(' · ') || null;
  }

  override entryIcon(value: any): string {
    return fileFormatIcon(this.chunkSchema(value)?.block_class_mro || '');
  }

  override isEntryLoading(value: any): boolean {
    return isLazyStub(value?.data);
  }

  protected override lazyPart(index: number): [string, any] {
    return [`${this.entriesField}/${index}/data`, this.allEntries[index].data];
  }

  override entryUnnamed(value: any): boolean {
    return false;
  }

  override entryDuplicate(value: any): boolean {
    return false;
  }

  protected override makeEntryResource(index: number, value: any): EntryResource {
    return {
      id: joinId(this.resourceId || '', `${this.entriesField}/${index}`),
      data: value,
      schema: this.childSchema,
      name: chunkTitle(this.chunkSchema(value), value.data),
    };
  }

  // the first chunk with an editor of its own (a pack, a mesh, the car types table), else the first one
  protected override defaultEntry(entries: ArchiveEntry[]): ArchiveEntry {
    const hasEditor = (entry: ArchiveEntry) =>
      (this.chunkSchema(entry.value)?.block_class_mro.split('__') || []).some(
        (className: string) => !!EditorComponent.LAZY_DATA_BLOCK_COMPONENTS_MAP[className],
      );
    return entries.find(hasEditor) ?? entries[0];
  }

  protected override sameEntry(value: any, previous: any): boolean {
    return value === previous;
  }
}
