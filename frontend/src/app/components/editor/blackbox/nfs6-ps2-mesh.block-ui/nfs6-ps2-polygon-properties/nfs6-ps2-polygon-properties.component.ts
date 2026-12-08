import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import {
  PolygonPropertiesBase,
  PolygonUv,
  TextureImage,
} from '../../../common/model-editor/polygon-properties/polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';

// decimals of the texture coordinates in texels: the PS2 meshes hold 32-bit floats
const UV_DECIMALS = 2;

// A triangle's `properties` (`Nfs6Ps2MeshSpatialEditable.mesh_polygon_properties`): its draw group, the name hashes of
// the group's texture and lighting material (null: "Default") and its VU1 flags
type Nfs6Ps2Triangle = {
  draw_group: number;
  texture_id: number | null;
  vu_flags: number;
  material_hash: number | null;
};

// what the VU1 microprogram does for the bits of a draw group's `vu_flags` (`Nfs6Ps2MeshDrawGroup`)
const VU_FLAGS: [number, string][] = [
  [0x4, 'vertex-lit environment'],
  [0x40, 'third pass'],
  [0x80, 'lit'],
  [0x100, 'environment map'],
  [0x200, 'clipped'],
  [0x400, 'not drawn normally'],
  [0x4000, 'normals'],
];

// The meaning of VU1 flags: "0x4080: lit, normals", "none"
export function nfs6Ps2VuFlags(flags: number): string {
  if (!flags) {
    return 'none';
  }
  const names = VU_FLAGS.filter(([bit]) => flags & bit).map(([, name]) => name);
  return `0x${flags.toString(16)}${names.length ? `: ${names.join(', ')}` : ''}`;
}

// the different values of the selection, sorted
const values = <T>(items: T[]): T[] => [...new Set(items)].sort();

/**
 * Properties of the selected triangles of an NFS HP2 PS2 mesh, the model editor's selection panel: their draw groups
 * (one texture, lighting material and set of VU1 flags for all of its triangles) and the texture coordinates of one
 * triangle (the floats of its corners' vertex records in the VIF data, which the triangles next to it in the strip
 * use too; shares of the texture size, V from the top; shown and edited in texels). Texture and lighting material
 * names come from the export's model.json (by name hash). The triangles have no data of their own: their handles
 * carry them (`properties`, `uvs`), a UV edit is a change of the VIF bytes
 */
@Component({
  selector: 'app-nfs6-ps2-polygon-properties',
  templateUrl: './nfs6-ps2-polygon-properties.component.html',
  styleUrls: ['./nfs6-ps2-polygon-properties.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PolygonPropertiesPanelComponent],
})
export class Nfs6Ps2PolygonPropertiesComponent extends PolygonPropertiesBase {
  // the textures the export wrote (the MTL's material names): a triangle's texture is shown when it is one of them
  @Input() exportedTextures: string[] = [];
  // names by name hash (model.json "texture_names", "lighting_material_names")
  @Input() textureNames: { [hash: string]: string } = {};
  @Input() lightingNames: { [hash: string]: string } = {};

  readonly uvDecimals = UV_DECIMALS;

  texture: TextureImage | null = null;
  info: string[] = [];
  uvs: PolygonUv[] = [];

  // corner `corner` of the one selected triangle at texel (u, v): its vertex record's two floats, one change
  setUv(corner: number, u: number, v: number) {
    this.setTexelUv(corner, this.uvs, u, v, this.texture);
  }

  protected override refresh() {
    const triangles: Nfs6Ps2Triangle[] = this.selected.map(p => p.data);
    const groups = values(triangles.map(t => t.draw_group));
    const textureName = (t: Nfs6Ps2Triangle) =>
      t.texture_id === null ? 'none' : (this.textureNames[t.texture_id] ?? `0x${t.texture_id.toString(16)}`);
    const lightingName = (t: Nfs6Ps2Triangle) =>
      t.material_hash === null ? 'Default' : (this.lightingNames[t.material_hash] ?? 'Default');
    this.info = [
      `Draw group${groups.length > 1 ? 's' : ''} ${groups.slice(0, 4).join(', ')}${groups.length > 4 ? '...' : ''}`,
      `Texture ${values(triangles.map(textureName)).join(', ')}`,
      `Lighting ${values(triangles.map(lightingName)).join(', ')}`,
      `VU1 ${values(triangles.map(t => nfs6Ps2VuFlags(t.vu_flags))).join('; ')}`,
    ];
    const single = this.single?.data as Nfs6Ps2Triangle | undefined;
    const file = single && single.texture_id !== null ? this.textureNames[single.texture_id] : undefined;
    this.texture =
      file && this.texturesPath && this.exportedTextures.includes(file)
        ? this.textureImage(`${this.texturesPath}/${file}.png`)
        : null;
    this.uvs = this.texelUvs(this.texture, UV_DECIMALS);
  }
}
