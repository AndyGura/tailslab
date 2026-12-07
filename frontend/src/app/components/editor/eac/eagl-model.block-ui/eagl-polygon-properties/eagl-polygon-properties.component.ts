import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import {
  float32Bytes,
  PolygonPropertiesBase,
  PolygonUv,
  TextureImage,
} from '../../../common/model-editor/polygon-properties/polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';
import { SpatialUv } from '../../../common/spatial-edit/spatial-edit.types';

// decimals of the texture coordinates in texels: EAGL holds 32-bit floats
const UV_DECIMALS = 2;

const roundUv = (texels: number): number => Math.round(texels * 10 ** UV_DECIMALS) / 10 ** UV_DECIMALS;

// A triangle's `properties` (`EaglMeshSpatialEditable.mesh_polygon_properties`): its mesh (render method), the mesh's
// geometry name, shader, main texture and the name of the texture's exported PNG
type EaglTriangle = {
  mesh: number;
  render_method: string;
  geometry: string | null;
  shader: string;
  texture: string | null;
  texture_file: string | null;
};

// the different values of the selection, sorted
const values = <T>(items: T[]): T[] => [...new Set(items)].sort();

/**
 * Properties of the selected triangles of an NFS6 EAGL model, the model editor's selection panel: their meshes (a render
 * method: one shader and texture for all of its triangles), the texture coordinates of one triangle (of the main
 * texture's UV set in its corners' vertex records, which the triangles next to it in the strip use too; shares of the
 * texture size, V from the top; shown and edited in texels). The triangles have no data of their own: their handles
 * carry them (`properties`, `uvs`), a UV edit is a change of the model's bytes
 */
@Component({
  selector: 'app-eagl-polygon-properties',
  templateUrl: './eagl-polygon-properties.component.html',
  styleUrls: ['./eagl-polygon-properties.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PolygonPropertiesPanelComponent],
})
export class EaglPolygonPropertiesComponent extends PolygonPropertiesBase {
  // the textures the export wrote (the MTL's material names): a triangle's texture is shown when it is one of them
  @Input() exportedTextures: string[] = [];

  readonly uvDecimals = UV_DECIMALS;

  texture: TextureImage | null = null;
  info: string[] = [];
  uvs: PolygonUv[] = [];

  // corner `corner` of the one selected triangle at texel (u, v): its vertex record's two floats, one change
  setUv(corner: number, u: number, v: number) {
    const shown = this.uvs[corner];
    const item = this.cornerUvs?.[corner];
    if (!shown || !item?.bytes_path || item.offset === undefined || !this.texture) {
      return;
    }
    const newU = u !== shown.u ? u / this.texture.width : item.u!;
    const newV = v !== shown.v ? v / this.texture.height : item.v!;
    this.apply([
      this.replaceBytes(item.bytes_path, item.offset, float32Bytes([item.u!, item.v!]), float32Bytes([newU, newV])),
    ]);
  }

  protected override refresh() {
    const triangles: EaglTriangle[] = this.selected.map(p => p.data);
    const meshes = values(triangles.map(t => t.mesh));
    const name = (t: EaglTriangle) => (t.geometry || '').split('~')[0] || t.render_method;
    const mesh = meshes.length === 1 ? triangles[0] : null;
    this.info = [
      mesh
        ? `Mesh ${mesh.mesh}: ${name(mesh)}`
        : `Meshes ${meshes.slice(0, 4).join(', ')}${meshes.length > 4 ? '...' : ''}`,
      `Shader ${values(triangles.map(t => t.shader)).join(', ')}`,
      `Texture ${values(triangles.map(t => t.texture ?? 'none')).join(', ')}`,
    ];
    const file = this.single ? (this.single.data as EaglTriangle).texture_file : null;
    this.texture =
      file && this.texturesPath && this.exportedTextures.includes(file)
        ? this.textureImage(`${this.texturesPath}/${file}.png`)
        : null;
    const corners = this.cornerUvs;
    this.uvs =
      this.texture && corners
        ? corners.map(item => ({
            u: roundUv((item?.u ?? 0) * this.texture!.width),
            v: roundUv((item?.v ?? 0) * this.texture!.height),
            editable: !!item?.bytes_path,
            shared: !!item?.shared,
          }))
        : [];
  }

  // the corners' texture coordinates of the one selected triangle
  private get cornerUvs(): (SpatialUv | null)[] | null {
    const single = this.single;
    return single ? (this.polygons.find(h => +h.id === single.id)?.uvs ?? null) : null;
  }
}
