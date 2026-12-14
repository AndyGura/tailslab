import { Directive, inject, Input, SimpleChanges } from '@angular/core';
import { MainService } from '../../../../services/main.service';
import { PolygonPropertiesBase } from '../../common/model-editor/polygon-properties/polygon-properties';
import { TrackTextureChoice } from './track-texture-picker/track-texture-picker.component';

/**
 * The base of a track's terrain polygon properties (the adapter's `polygonComponent`, inputs of
 * `TrackPolygonProperties`), laid out by `PolygonPropertiesPanelComponent` as a model's polygons: the selected
 * polygons' data (`PolygonPropertiesBase`: their handles' `data_path`, a change of all of them as one) and the images
 * of the track's texture ids (`textures`: `area_textures` of the track's serializer, {group: {texture id: image path in
 * the track's textures folder}}, loaded again when the textures are exported again, `textureUrl`), the choices of a
 * `TrackTexturePickerComponent`
 */
@Directive()
export abstract class TrackPolygonPropertiesBase extends PolygonPropertiesBase {
  // the URL of an image of the track's textures, by its path in the textures folder without ".png" (`area_textures`
  // paths), null before they are exported
  @Input() textureUrl?: ((path: string) => string) | null;

  textures: { [group: string]: { [textureId: string]: string } } = {};

  private readonly main = inject(MainService);
  // the latest load of the textures: an older one finishing later (failed too) changes nothing
  private texturesToken = 0;

  override ngOnChanges(changes: SimpleChanges): void {
    if ((changes['resourceId'] || changes['textureUrl']) && this.resourceId) {
      this.loadTextures(this.resourceId);
    }
    super.ngOnChanges(changes);
  }

  // The image of texture id `id` of a group, null without one (or before the textures are exported)
  textureImageUrl(group: string, id: number): string | null {
    const path = this.textures[group]?.[id];
    return path && this.textureUrl ? this.textureUrl(path) : null;
  }

  // The texture ids of a group with an image, as choices of a texture picker
  textureChoices(group: string, label: (id: number) => string = id => `Texture ${id}`): TrackTextureChoice[] {
    return Object.keys(this.textures[group] || {})
      .map(x => +x)
      .sort((a, b) => a - b)
      .map(id => ({ value: id, url: this.textureImageUrl(group, id), label: label(id) }));
  }

  // The value at `path` in the block's data
  protected valueAt(path: string): any {
    return path.split('/').reduce((d, key) => d?.[key], this.data);
  }

  // The value at each of `paths` (each once) set to `value`, one change
  protected setValues(paths: string[], value: any) {
    this.apply([...new Set(paths)].map(path => this.set(path, this.valueAt(path), value)));
  }

  // The value at every one of `paths`, null when they differ (or without any)
  protected commonValue<T>(paths: string[]): T | null {
    const values = paths.map(path => this.valueAt(path));
    return values.length && values.every(v => v === values[0]) ? values[0] : null;
  }

  private async loadTextures(resourceId: string) {
    const token = ++this.texturesToken;
    try {
      const textures = await this.main.api.areaTextures(resourceId);
      if (token === this.texturesToken && resourceId === this.resourceId) {
        this.textures = textures || {};
      }
    } catch (err) {
      if (token !== this.texturesToken) {
        return;
      }
      console.warn('Could not get the textures of the track', err);
      this.textures = {};
    }
    this.refresh();
    this.cdr.markForCheck();
  }
}
