import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import { MatTooltip } from '@angular/material/tooltip';
import {
  PolygonPropertiesBase,
  PolygonUv,
  TextureImage,
} from '../../../common/model-editor/polygon-properties/polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';

// decimals of the texture coordinates in texels: CRP holds 0..1 floats
const UV_DECIMALS = 2;

// `articles/<article>/parts/<part>/data` of a triangle handle's `data_path`
const articleOf = (path: string): number => +path.split('/')[1];

/**
 * Properties of the selected triangles of an NFS5 CRP car or front-end model, the model editor's selection panel: the
 * material of their triangle parts (`pr`: a part has one material, every triangle of it takes a new one), the texture
 * coordinates of one triangle (its corners' items of the level's `uv` part, which other triangles may use too; shares
 * of the texture size, V from the top; shown and edited in texels). Several triangles are edited at once (one change)
 */
@Component({
  selector: 'app-crp-polygon-properties',
  templateUrl: './crp-polygon-properties.component.html',
  styleUrls: ['./crp-polygon-properties.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, PolygonPropertiesPanelComponent],
})
export class CrpPolygonPropertiesComponent extends PolygonPropertiesBase {
  // the texture of each `tm` material the export's meshes use (`nfs5MaterialTextures` of its extra JSON), null for none
  @Input() materialTextures: { [material: string]: string | null } = {};

  readonly uvDecimals = UV_DECIMALS;

  texture: TextureImage | null = null;
  info: string[] = [];
  uvs: PolygonUv[] = [];
  materialIndex: number | null = null;
  materialOptions: { index: number; label: string }[] = [];
  // the triangle parts of the selection (paths) and their triangles
  parts: string[] = [];
  partTriangles = 0;

  // the material of every triangle part of the selection
  setMaterial(index: number) {
    this.apply(
      this.parts.map(path => {
        const part = path.split('/').reduce((d, key) => d?.[key], this.data);
        return this.set(`${path}/data/material_index`, part.data.material_index, index);
      }),
    );
  }

  // corner `corner` of the one selected triangle at texel (u, v): the coordinate which changed
  setUv(corner: number, u: number, v: number) {
    this.setTexelUv(corner, this.uvs, u, v, this.texture);
  }

  protected override refresh() {
    this.parts = [...new Set(this.selected.map(p => p.path))];
    this.materialIndex = this.common(p => p.data.material_index);
    const materials: any[] = (this.data?.common_parts || [])
      .map((p: any) => p.data)
      .filter((p: any) => p?.identifier === 'tm');
    this.materialOptions = materials
      .map(m => ({
        index: m.idx,
        label: `${m.idx}: ${this.materialTextures[m.idx] ?? 'texture not exported'} (${m.data.desc.split('\0')[0]})`,
      }))
      .sort((a, b) => a.index - b.index);
    this.partTriangles = this.parts
      .map(path => path.split('/').reduce((d, key) => d?.[key], this.data))
      .reduce((sum, part) => sum + this.trianglesOf(part), 0);
    this.info = this.selectionInfo();
    const single = this.single?.data;
    const name = single ? this.materialTextures[single.data.material_index] : undefined;
    this.texture = name && this.texturesPath ? this.textureImage(`${this.texturesPath}/${name}.png`) : null;
    this.uvs = this.texelUvs(this.texture, UV_DECIMALS);
  }

  // the triangles of a `pr` part: the parts of cars and front-end models are triangle lists (3 positions each)
  private trianglesOf(part: any): number {
    return Math.floor((part?.num_data ?? 0) / 3);
  }

  // the articles, levels and parts of the triangles
  private selectionInfo(): string[] {
    const name = (article: number) =>
      (this.data.articles[article].parts as any[]).find(p => p.data?.identifier === 'emaN')?.data.data ??
      `article_${article}`;
    const articles = [...new Set(this.selected.map(p => articleOf(p.path)))].sort((a, b) => a - b);
    const levels = [...new Set(this.selected.map(p => p.data.part_info.lod))].sort((a, b) => a - b);
    const shown = articles.slice(0, 3).map(a => `${name(a)} #${a}`);
    return [
      `${articles.length === 1 ? 'Article' : 'Articles'} ${shown.join(', ')}${articles.length > 3 ? '...' : ''}`,
      `LOD ${levels.join(', ')}`,
    ];
  }
}
