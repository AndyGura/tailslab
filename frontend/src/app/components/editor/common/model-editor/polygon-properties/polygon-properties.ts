import { ChangeDetectorRef, Directive, inject, Input, OnChanges, OnDestroy, SimpleChanges } from '@angular/core';
import { debounceTime, filter, Subject, takeUntil } from 'rxjs';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { isIdWithin, joinId } from '../../../../../utils/join-id';
import { BlockSchema, Resource } from '../../../types';
import { handleResource, SpatialHandle, SpatialUv } from '../../spatial-edit/spatial-edit.types';

// A checkbox of the selected polygons (a flag or bit of their data): its state is null when they differ
export type PolygonFlag = { key: string; label: string; description: string; state: boolean | null };

// A corner of a polygon on its texture, in texels; `editable`: a texture coordinate of the data, `shared`: other
// polygons use it too
export type PolygonUv = { u: number; v: number; editable: boolean; shared?: boolean };

export type TextureImage = { url: string; width: number; height: number };

// A selected polygon: the id of its handle, where its data is in the block (the handle's `data_path`, '' for a polygon
// without data of its own), its data (the handle's `properties` for one without)
export type SelectedPolygon = { id: number; path: string; data: any };

// The little-endian 32-bit floats of `values`, as bytes (a 'binary_delta' change of a model keeping its vertices in raw
// bytes)
export function float32Bytes(values: number[]): number[] {
  const view = new DataView(new ArrayBuffer(4 * values.length));
  values.forEach((value, i) => view.setFloat32(4 * i, value, true));
  return Array.from(new Uint8Array(view.buffer));
}

/**
 * The base of a format's polygon properties, the model editor's selection panel (`[editorSelection]` content, laid out
 * by `PolygonPropertiesPanelComponent`): the selected polygons (`MeshSpatialEditable` handles) and their data (a
 * polygon without data of its own: its handle's `properties`), the
 * value they share, changes of all of them at once (one undoable change), the fields of one, the texel sizes of
 * their textures. `refresh` runs after a change of the selection or of the data (undo, the "Data" view)
 */
@Directive()
export abstract class PolygonPropertiesBase implements OnChanges, OnDestroy {
  @Input() resourceId?: string;
  @Input() resourceSchema?: BlockSchema;
  @Input() data: any;
  @Input() polygons: SpatialHandle[] = [];
  // folder of the textures the serializer exported with the model, "<name>.png"
  @Input() texturesPath: string | null = null;
  @Input() disabled?: boolean;

  selected: SelectedPolygon[] = [];

  protected readonly cdr = inject(ChangeDetectorRef);
  private readonly changes = inject(ChangesService);
  private readonly destroyed$ = new Subject<void>();
  // texture sizes by URL, of the textures folder they were loaded from
  private readonly textureSizes = new Map<string, [number, number] | 'loading' | 'failed'>();
  private loadedTexturesPath: string | null = null;

  constructor() {
    // once after the changes of the resource made together (a bundle: a texture set on many polygons)
    this.changes.change$
      .pipe(
        filter(id => !!this.resourceId && isIdWithin(id, this.resourceId)),
        debounceTime(0),
        takeUntil(this.destroyed$),
      )
      .subscribe(() => {
        this.update();
        this.cdr.markForCheck();
      });
  }

  ngOnChanges(changes: SimpleChanges): void {
    this.update();
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  // after a change of the selection or of the data
  protected refresh(): void {}

  get single(): SelectedPolygon | null {
    return this.selected.length === 1 ? this.selected[0] : null;
  }

  get title(): string {
    return this.single ? 'Polygon' : `${this.selected.length} polygons`;
  }

  // the fields of the one selected polygon
  get fieldsResource(): Resource | null {
    const single = this.single;
    return single?.path && this.resourceId && this.resourceSchema
      ? handleResource(
          this.resourceId,
          this.data,
          this.resourceSchema,
          this.polygons.find(h => +h.id === single.id)!,
        )
      : null;
  }

  // The value every selected polygon has, null when they differ
  common<T>(value: (polygon: any, id: number) => T): T | null {
    const values = this.selected.map(p => value(p.data, p.id));
    return values.every(v => v === values[0]) ? values[0] : null;
  }

  // The value at `field` (a path in the polygon's data) of every selected polygon, one change
  setPolygonValues(field: string, value: (polygon: any) => any) {
    this.apply(
      this.selected.map(p =>
        this.set(
          `${p.path}/${field}`,
          field.split('/').reduce((d, key) => d?.[key], p.data),
          value(p.data),
        ),
      ),
    );
  }

  // a change of the value at `path` in the block
  protected set(path: string, oldValue: any, newValue: any): ChangeEntry {
    return { op: 'set', id: joinId(this.resourceId!, path), timestamp: Date.now(), oldValue, newValue };
  }

  protected insert(path: string, index: number, value: any): ChangeEntry {
    return { op: 'array_insert', id: joinId(this.resourceId!, path), timestamp: Date.now(), index, value };
  }

  // a change of the bytes at `index` of the bytes field at `path`
  protected replaceBytes(path: string, index: number, oldPart: number[], newPart: number[]): ChangeEntry {
    return { op: 'binary_delta', id: joinId(this.resourceId!, path), timestamp: Date.now(), index, oldPart, newPart };
  }

  // the changes as one, without the values set to what they are
  protected apply(changes: ChangeEntry[]) {
    changes = changes.filter(
      c =>
        (c.op !== 'set' || c.oldValue !== c.newValue) &&
        (c.op !== 'binary_delta' || c.oldPart.some((b, i) => b !== c.newPart[i])),
    );
    if (!changes.length || this.disabled || !this.resourceId) {
      return;
    }
    const change: ChangeEntry =
      changes.length === 1 ? changes[0] : { op: 'bundle', id: '', timestamp: Date.now(), changes };
    this.changes
      .appendChanges(change)
      .catch(err => {
        // refused: the panel shows the values stored again
        console.warn('Could not change the polygons', err);
        this.update();
      })
      .then(() => this.cdr.markForCheck());
  }

  // The texture at `url` with its size, null until its size is loaded
  protected textureImage(url: string | null): TextureImage | null {
    if (this.texturesPath !== this.loadedTexturesPath) {
      this.textureSizes.clear();
      this.loadedTexturesPath = this.texturesPath;
    }
    if (!url) {
      return null;
    }
    const size = this.textureSizes.get(url);
    if (size === undefined) {
      this.textureSizes.set(url, 'loading');
      const image = new Image();
      image.onload = () => {
        this.textureSizes.set(url, [image.naturalWidth, image.naturalHeight]);
        this.update();
        this.cdr.markForCheck();
      };
      image.onerror = () => {
        // no texture shown (not a broken one): the panel shows the polygon without it
        this.textureSizes.set(url, 'failed');
        this.update();
        this.cdr.markForCheck();
      };
      image.src = url;
    }
    return Array.isArray(size) ? { url, width: size[0], height: size[1] } : null;
  }

  // The texture coordinates of the corners of the one selected polygon (its handle's `uvs`), null without
  protected get cornerUvs(): (SpatialUv | null)[] | null {
    const single = this.single;
    return single ? (this.polygons.find(h => +h.id === single.id)?.uvs ?? null) : null;
  }

  // The texture coordinate of a corner: of its data item (`SpatialUv.path`, as the data holds it now), else (raw bytes,
  // an item of a part not loaded in the GUI) the handle's
  protected cornerUv(item: SpatialUv | null): { u: number; v: number } {
    const value = item?.path ? item.path.split('/').reduce((d, key) => d?.[key], this.data) : undefined;
    return { u: value?.u ?? item?.u ?? 0, v: value?.v ?? item?.v ?? 0 };
  }

  // The corners of the one selected polygon in texels of `texture` (texture coordinates are shares of its size),
  // `decimals` shown; editable: a corner with a data item (`SpatialUv.path`) or raw bytes (`bytes_path`)
  protected texelUvs(texture: TextureImage | null, decimals: number): PolygonUv[] {
    const corners = this.cornerUvs;
    const round = (texels: number) => Math.round(texels * 10 ** decimals) / 10 ** decimals;
    return texture && corners
      ? corners.map(item => {
          const value = this.cornerUv(item);
          return {
            u: round(value.u * texture.width),
            v: round(value.v * texture.height),
            editable: !!(item?.path || item?.bytes_path),
            shared: !!item?.shared,
          };
        })
      : [];
  }

  // Corner `corner` (shown as `shown`: `texelUvs`) of the one selected polygon at texel (u, v) of `texture`, one
  // change: the u / v of its data item, or its two floats in the raw bytes in their order; a coordinate left as shown
  // keeps its stored value
  protected setTexelUv(corner: number, shown: PolygonUv[], u: number, v: number, texture: TextureImage | null) {
    const before = shown[corner];
    const item = this.cornerUvs?.[corner];
    if (!before || !item || !texture) {
      return;
    }
    const value = this.cornerUv(item);
    const newU = u !== before.u ? u / texture.width : value.u;
    const newV = v !== before.v ? v / texture.height : value.v;
    if (item.path) {
      this.apply([this.set(`${item.path}/u`, value.u, newU), this.set(`${item.path}/v`, value.v, newV)]);
    } else if (item.bytes_path && item.offset !== undefined) {
      const stored = (a: number, b: number) => float32Bytes(item.order === 'vu' ? [b, a] : [a, b]);
      this.apply([this.replaceBytes(item.bytes_path, item.offset, stored(value.u, value.v), stored(newU, newV))]);
    }
  }

  // texels of a texture (1 x 1 without one), null while its image loads or when it failed
  protected textureSize(url: string | null): [number, number] | null {
    if (!url) {
      return [1, 1];
    }
    const texture = this.textureImage(url);
    return texture ? [texture.width, texture.height] : null;
  }

  // texels of a texture once its image is loaded (1 x 1 without one), null when it failed
  protected loadedTextureSize(url: string | null): Promise<[number, number] | null> {
    const size = this.textureSize(url);
    if (size || this.textureSizes.get(url!) === 'failed') {
      return Promise.resolve(size);
    }
    return new Promise(resolve => {
      const image = new Image();
      image.onload = () => resolve([image.naturalWidth, image.naturalHeight]);
      image.onerror = () => resolve(null);
      image.src = url!;
    });
  }

  private update() {
    this.selected = this.polygons
      .map(h => ({
        id: +h.id,
        path: h.data_path ?? '',
        data: h.data_path ? h.data_path.split('/').reduce((d, key) => d?.[key], this.data) : h.properties,
      }))
      .filter(p => !!p.data);
    this.refresh();
  }
}
