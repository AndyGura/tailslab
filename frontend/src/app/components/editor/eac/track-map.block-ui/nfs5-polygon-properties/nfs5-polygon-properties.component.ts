import { ChangeDetectionStrategy, Component } from '@angular/core';
import { PolygonUv, TextureImage } from '../../../common/model-editor/polygon-properties/polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';
import { TrackPolygonPropertiesBase } from '../track-polygon-properties';
import {
  TrackTextureChoice,
  TrackTexturePickerComponent,
} from '../track-texture-picker/track-texture-picker.component';

// decimals of the texture coordinates in texels: CRP holds 0..1 floats (as the model editor's CRP polygons)
const UV_DECIMALS = 2;

// The texture a track material names: its `tex_page_index`, 4 characters little-endian, the zeros and spaces dropped
export function nfs5MaterialTexture(tag: number): string {
  return String.fromCharCode(...[0, 8, 16, 24].map(shift => (tag >>> shift) & 255).filter(c => c !== 0)).trim();
}

/**
 * Properties of the selected terrain polygons of an NFS5 track (`CrpGeometry` kind `terrain_polygon`: the primitives
 * of the terrain articles' triangle parts, a triangle or a quad; their handles' `data_path` their `pr` part,
 * `properties.part_polygons` the polygons of the part, `uvs` the items of the level's `uv` part at their corners), the
 * track viewer's selection panel: the material of their parts, picked by its image (`area_textures` group 'material':
 * the image of the track's FSH the chunks draw it with), one change for all of them; a part has one material, every
 * polygon of it takes a new one (as the model editor's `CrpPolygonPropertiesComponent`). The texture coordinates of
 * one polygon in texels, V from the top, dragged or typed (shared ones change the polygons using them too)
 */
@Component({
  selector: 'app-nfs5-polygon-properties',
  templateUrl: './nfs5-polygon-properties.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PolygonPropertiesPanelComponent, TrackTexturePickerComponent],
})
export class Nfs5PolygonPropertiesComponent extends TrackPolygonPropertiesBase {
  readonly uvDecimals = UV_DECIMALS;

  info: string[] = [];
  materialIndex: number | null = null;
  choices: TrackTextureChoice[] = [];
  // the triangle parts of the selection (paths) and their polygons
  parts: string[] = [];
  partPolygons = 0;
  texture: TextureImage | null = null;
  uvs: PolygonUv[] = [];

  get materialDescription(): string {
    const parts = `${this.parts.length} ${this.parts.length === 1 ? 'part' : 'parts'}`;
    return (
      "The material (tm) of the selected polygons' triangle parts (pr): a part has one, every polygon of it takes a " +
      `new one (${parts}, ${this.partPolygons} polygons). Its image is the texture of the track's FSH it names`
    );
  }

  // the material of every triangle part of the selection
  setMaterial(index: number) {
    this.setValues(
      this.parts.map(path => `${path}/data/material_index`),
      index,
    );
  }

  // corner `corner` of the one selected polygon at texel (u, v): the coordinate which changed
  setUv(corner: number, u: number, v: number) {
    this.setTexelUv(corner, this.uvs, u, v, this.texture);
  }

  protected override refresh() {
    this.parts = [...new Set(this.selected.map(p => p.path))];
    this.materialIndex = this.commonValue<number>(this.parts.map(path => `${path}/data/material_index`));
    const materials: any[] = (this.data?.common_parts || [])
      .map((p: any) => p.data)
      .filter((p: any) => p?.identifier === 'tm');
    this.choices = materials
      .map(m => ({
        value: m.idx,
        url: this.textureImageUrl('material', m.idx),
        label: `${m.idx}: ${nfs5MaterialTexture(m.data.tex_page_index) || 'no texture'} (${m.data.desc.split('\0')[0]})`,
      }))
      .sort((a, b) => a.value - b.value);
    // the polygons of each part, by one of its polygons' handle
    const partPolygons = new Map(this.selected.map(p => [p.path, p.handle.properties?.['part_polygons'] ?? 0]));
    this.partPolygons = [...partPolygons.values()].reduce((sum, n) => sum + n, 0);
    this.info = this.selectionInfo();
    const single = this.single;
    this.texture = this.textureImage(single ? this.textureImageUrl('material', single.data.data.material_index) : null);
    this.uvs = this.texelUvs(this.texture, UV_DECIMALS);
  }

  // the polygon (drawn from both sides: its material culls none), or the counts of the selection
  private selectionInfo(): string[] {
    const single = this.single;
    if (single) {
      return [single.handle.label, ...(single.handle.two_sided ? ['Two-sided: its material culls no side'] : [])];
    }
    const articles = new Set(this.selected.map(p => p.path.split('/')[1])).size;
    const parts = this.parts.length;
    return [
      `${this.selected.length} polygons of ${parts} ${parts === 1 ? 'part' : 'parts'}, ` +
        `${articles} ${articles === 1 ? 'article' : 'articles'}`,
    ];
  }
}
