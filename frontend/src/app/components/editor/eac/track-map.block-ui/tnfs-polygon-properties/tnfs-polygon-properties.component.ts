import { ChangeDetectionStrategy, Component } from '@angular/core';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';
import { TrackPolygonPropertiesBase } from '../track-polygon-properties';
import {
  TrackTextureChoice,
  TrackTexturePickerComponent,
} from '../track-texture-picker/track-texture-picker.component';

/**
 * Properties of the selected terrain polygons of a TNFS track (`TriMap` kind `terrain_polygon`: the quads of the
 * terrain grid, their handles' `data_path` their chunk, `properties.texture_index` their strip's place in its
 * `texture_ids`), the track viewer's selection panel: the texture of their strips, picked by its image (`area_textures`
 * group 'terrain'), one change for all of them. The chunk keeps one texture id per strip across the road: the 4 quads
 * of a strip along a chunk share it, as the area panel's "Textures" show it. Their UVs are the game's (half a texture
 * per road point), nothing to edit
 */
@Component({
  selector: 'app-tnfs-polygon-properties',
  templateUrl: './tnfs-polygon-properties.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PolygonPropertiesPanelComponent, TrackTexturePickerComponent],
})
export class TnfsPolygonPropertiesComponent extends TrackPolygonPropertiesBase {
  info: string[] = [];
  textureId: number | null = null;
  choices: TrackTextureChoice[] = [];
  // the texture ids of the selection's strips, each once
  stripPaths: string[] = [];

  setTexture(id: number) {
    this.setValues(this.stripPaths, id);
  }

  protected override refresh() {
    this.stripPaths = [
      ...new Set(this.selected.map(p => `${p.path}/texture_ids/${p.handle.properties?.['texture_index']}`)),
    ];
    this.textureId = this.commonValue<number>(this.stripPaths);
    this.choices = this.textureChoices('terrain');
    const chunks = new Set(this.selected.map(p => p.path));
    this.info = this.single
      ? [this.single.handle.label]
      : [
          `${this.stripPaths.length} ${this.stripPaths.length === 1 ? 'strip' : 'strips'} of ` +
            `${chunks.size} ${chunks.size === 1 ? 'chunk' : 'chunks'}`,
        ];
  }
}
