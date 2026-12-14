import { Directive, Input } from '@angular/core';
import { PolygonPropertiesBase, PolygonUv, TextureImage } from './polygon-properties';

// The different values of the selected triangles, sorted (numbers by value, other values as text)
export const distinctValues = <T>(items: T[]): T[] =>
  [...new Set(items)].sort((a, b) =>
    typeof a === 'number' && typeof b === 'number' ? a - b : String(a) < String(b) ? -1 : String(a) > String(b) ? 1 : 0,
  );

/**
 * The base of the polygon properties of a model of vertex records (`VertexRecordSpatialEditable`: EAGL, NFSU meshes,
 * NFS HP2 PS2 meshes), laid out by `vertex-record-polygon-properties.component.html`: what the selected triangles'
 * groups share (`infoLines`: their meshes, materials or draw groups), the texture of one triangle (`textureFile`: the
 * PNG the export wrote for it) and the texture coordinates of its corners' vertex records (shares of the texture size,
 * V from the top; shown and edited in texels, `uvHint` telling where they are). The triangles have no data of their
 * own: their handles carry them (`properties`, `uvs`), a UV edit is a change of the model's bytes
 */
@Directive()
export abstract class VertexRecordPolygonProperties<T> extends PolygonPropertiesBase {
  // the textures the export wrote (the MTL's material names): a triangle's texture is shown when it is one of them
  @Input() exportedTextures: string[] = [];

  // decimals of the texture coordinates in texels: the vertex records hold 32-bit floats
  readonly uvDecimals = 2;
  abstract readonly uvHint: string;

  texture: TextureImage | null = null;
  info: string[] = [];
  uvs: PolygonUv[] = [];

  // corner `corner` of the one selected triangle at texel (u, v): its vertex record's u / v, one change
  setUv(corner: number, u: number, v: number) {
    this.setTexelUv(corner, this.uvs, u, v, this.texture);
  }

  // the lines shown of the selected triangles
  protected abstract infoLines(triangles: T[]): string[];

  // the name of the PNG the export wrote for a triangle's texture, null without
  protected abstract textureFile(triangle: T): string | null | undefined;

  protected override refresh() {
    this.info = this.infoLines(this.selected.map(p => p.data as T));
    const file = this.single ? this.textureFile(this.single.data as T) : null;
    this.texture =
      file && this.texturesPath && this.exportedTextures.includes(file)
        ? this.textureImage(`${this.texturesPath}/${file}.png`)
        : null;
    this.uvs = this.texelUvs(this.texture, this.uvDecimals);
  }
}
