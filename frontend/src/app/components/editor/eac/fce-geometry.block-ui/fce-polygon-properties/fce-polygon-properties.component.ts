import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import { MatTooltip } from '@angular/material/tooltip';
import { ChangeEntry } from '../../../../../services/changes.service';
import {
  PolygonFlag,
  PolygonPropertiesBase,
  PolygonUv,
  TextureImage,
} from '../../../common/model-editor/polygon-properties/polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';

// triangle `flags` the panel switches (Fce3Triangle in resources/eac/geometries/nfs3.py); the unnamed bits stay in the
// fields
const TRIANGLE_FLAGS: { flag: string; label: string; description: string }[] = [
  { flag: 'no_cull', label: 'Two-sided', description: 'Drawn from both sides' },
  {
    flag: 'semi_transparent',
    label: 'Translucent',
    description: 'Semi-transparent: the race draws it white with alpha 0x4f (car windows)',
  },
  {
    flag: 'matte',
    label: 'Matte',
    description: "No chrome: nfs3.exe adds the sky's reflection to the car body (part 0) but its matte triangles",
  },
  { flag: 'high_chrome', label: 'High chrome', description: 'The chrome at full strength (car windows)' },
];

// decimals of the texture coordinates in texels: FCE holds 0..1 floats
const UV_DECIMALS = 2;

const roundUv = (texels: number): number => Math.round(texels * 10 ** UV_DECIMALS) / 10 ** UV_DECIMALS;

// the part whose triangles include `triangles` item `index` (FCE3 header tables)
function fcePart(data: any, index: number): number | null {
  for (let part = 0; part < Math.min(data.num_parts, 64); part++) {
    const k = index - data.part_first_triangle[part];
    if (k >= 0 && k < data.part_num_triangles[part]) {
      return part;
    }
  }
  return null;
}

/**
 * Properties of the selected triangles of an FCE3 model (NFS3 props and cars), the model editor's selection panel: the
 * texture page, the flags the game draws by, the texture coordinates of one triangle (shares of the texture size, V
 * from the bottom of a TGA, from the top of an .art page; shown and edited in texels). Several triangles are edited
 * at once (one change), of any parts
 */
@Component({
  selector: 'app-fce-polygon-properties',
  templateUrl: './fce-polygon-properties.component.html',
  styleUrls: ['./fce-polygon-properties.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, PolygonPropertiesPanelComponent],
})
export class FcePolygonPropertiesComponent extends PolygonPropertiesBase {
  // the image of each texture page, exported to the textures folder (`fceTexturePages` of the export's extra JSON),
  // null for a page without a texture
  @Input() texturePages: (string | null)[] = [];
  // V goes from the bottom of the pages (car TGAs), else from their top (.art pages): `fceTextureVFromBottom`
  @Input() vFromBottom = true;

  readonly uvDecimals = UV_DECIMALS;

  texture: TextureImage | null = null;
  info: string[] = [];
  flags: PolygonFlag[] = [];
  uvs: PolygonUv[] = [];
  texturePage: number | null = null;
  texturePageOptions: { page: number; label: string }[] = [];

  setTexturePage(page: number) {
    this.setPolygonValues('tex_page', () => page);
  }

  setFlag(flag: string, on: boolean) {
    this.setPolygonValues(`flags/${flag}`, () => on);
  }

  // corner `corner` of the one selected triangle at texel (u, v): the coordinate which changed
  setUv(corner: number, u: number, v: number) {
    const polygon = this.single;
    const shown = this.uvs[corner];
    if (!polygon || !shown || !this.texture) {
      return;
    }
    const changes: ChangeEntry[] = [];
    if (u !== shown.u) {
      changes.push(this.set(`${polygon.path}/u/${corner}`, polygon.data.u[corner], u / this.texture.width));
    }
    if (v !== shown.v) {
      const share = v / this.texture.height;
      changes.push(
        this.set(`${polygon.path}/v/${corner}`, polygon.data.v[corner], this.vFromBottom ? 1 - share : share),
      );
    }
    this.apply(changes);
  }

  protected override refresh() {
    this.texturePage = this.common(p => p.tex_page);
    const pages = Math.max(this.data?.num_arts ?? 0, this.texturePages.length, (this.texturePage ?? -1) + 1);
    this.texturePageOptions = Array.from({ length: pages }, (_, page) => ({
      page,
      label: `${page}: ${this.texturePages[page] ?? 'no texture'}`,
    }));
    this.flags = TRIANGLE_FLAGS.map(f => ({
      key: f.flag,
      label: f.label,
      description: f.description,
      state: this.common(p => !!p.flags[f.flag]),
    }));
    this.info = this.polygonInfo();
    const single = this.single?.data;
    const name = single ? this.texturePages[single.tex_page] : undefined;
    this.texture = name && this.texturesPath ? this.textureImage(`${this.texturesPath}/${name}.png`) : null;
    this.uvs = this.texture
      ? [0, 1, 2].map(k => ({
          u: roundUv(single.u[k] * this.texture!.width),
          v: roundUv((this.vFromBottom ? 1 - single.v[k] : single.v[k]) * this.texture!.height),
          editable: true,
        }))
      : [];
  }

  // the parts of the triangles, by index and name
  private polygonInfo(): string[] {
    const parts = [...new Set(this.selected.map(p => fcePart(this.data, +p.path.split('/')[1])))]
      .filter((p): p is number => p !== null)
      .sort((a, b) => a - b);
    const partName = (part: number) => `${part} (${this.data.part_names[part].split('\0')[0]})`;
    return [parts.length === 1 ? `Part ${partName(parts[0])}` : `Parts ${parts.map(partName).join(', ')}`];
  }
}
