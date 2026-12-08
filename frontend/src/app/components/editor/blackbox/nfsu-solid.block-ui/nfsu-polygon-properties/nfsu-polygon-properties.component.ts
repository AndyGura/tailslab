import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import {
  PolygonPropertiesBase,
  PolygonUv,
  TextureImage,
} from '../../../common/model-editor/polygon-properties/polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';

// decimals of the texture coordinates in texels: NFSU vertices hold 32-bit floats
const UV_DECIMALS = 2;

// A triangle's `properties` (`NfsuSolidSpatialEditable.mesh_polygon_properties`): its material (a range of the
// triangle list), the name hashes of the material's texture and light material, the material's flags and the mesh's
// effect
type NfsuTriangle = {
  material: number;
  texture_hash: number | null;
  light_material_hash: number | null;
  flags: number;
  effect: string;
};

// the different values of the selection, sorted
const values = <T>(items: T[]): T[] => [...new Set(items)].sort();

const hex = (value: number): string => `0x${value.toString(16)}`;

/**
 * Properties of the selected triangles of an NFS Underground mesh (a prop or scenery object), the model editor's
 * selection panel: their materials (one texture, light material and flags for a range of the triangle list), the
 * mesh's effect, and the texture coordinates of one triangle (the u / v of its corners' vertex records, which other
 * triangles may use too; shares of the texture size, V from the top; shown and edited in texels). Texture names come
 * from the export's model.json (by name hash). The triangles have no data of their own: their handles carry them
 * (`properties`, `uvs`)
 */
@Component({
  selector: 'app-nfsu-polygon-properties',
  templateUrl: './nfsu-polygon-properties.component.html',
  styleUrls: ['./nfsu-polygon-properties.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PolygonPropertiesPanelComponent],
})
export class NfsuPolygonPropertiesComponent extends PolygonPropertiesBase {
  // the textures the export wrote (the MTL's material names): a triangle's texture is shown when it is one of them
  @Input() exportedTextures: string[] = [];
  // texture names by name hash (model.json "texture_names")
  @Input() textureNames: { [hash: string]: string } = {};

  readonly uvDecimals = UV_DECIMALS;

  texture: TextureImage | null = null;
  info: string[] = [];
  uvs: PolygonUv[] = [];

  // corner `corner` of the one selected triangle at texel (u, v): its vertex record's u / v, one change
  setUv(corner: number, u: number, v: number) {
    this.setTexelUv(corner, this.uvs, u, v, this.texture);
  }

  protected override refresh() {
    const triangles: NfsuTriangle[] = this.selected.map(p => p.data);
    const materials = values(triangles.map(t => t.material));
    const textureName = (t: NfsuTriangle) =>
      t.texture_hash === null ? 'none' : (this.textureNames[t.texture_hash] ?? hex(t.texture_hash));
    const lightName = (t: NfsuTriangle) => (t.light_material_hash === null ? 'none' : hex(t.light_material_hash));
    this.info = [
      `Material${materials.length > 1 ? 's' : ''} ${materials.slice(0, 4).join(', ')}${materials.length > 4 ? '...' : ''}`,
      `Texture ${values(triangles.map(textureName)).join(', ')}`,
      `Effect ${values(triangles.map(t => t.effect)).join(', ')}`,
      `Light material ${values(triangles.map(lightName)).join(', ')}`,
      `Flags ${values(triangles.map(t => hex(t.flags))).join(', ')}`,
    ];
    const single = this.single?.data as NfsuTriangle | undefined;
    const file = single && single.texture_hash !== null ? this.textureNames[single.texture_hash] : undefined;
    this.texture =
      file && this.texturesPath && this.exportedTextures.includes(file)
        ? this.textureImage(`${this.texturesPath}/${file}.png`)
        : null;
    this.uvs = this.texelUvs(this.texture, UV_DECIMALS);
  }
}
