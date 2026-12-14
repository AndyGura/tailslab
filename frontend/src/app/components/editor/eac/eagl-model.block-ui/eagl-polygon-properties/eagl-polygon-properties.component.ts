import { ChangeDetectionStrategy, Component } from '@angular/core';
import {
  distinctValues,
  VertexRecordPolygonProperties,
} from '../../../common/model-editor/polygon-properties/vertex-record-polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';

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

/**
 * Properties of the selected triangles of an NFS6 EAGL model, the model editor's selection panel: their meshes (a render
 * method: one shader and texture for all of its triangles), the texture coordinates of one triangle (of the main
 * texture's UV set in its corners' vertex records, which the triangles next to it in the strip use too)
 */
// How EAGL models keep their texture coordinates, under a triangle's texture (the NFS HP2 PC track viewer's too)
export const EAGL_UV_HINT =
  "EAGL vertex records hold the texture coordinates (the main texture's UV set) as shares of the texture size, V from the top; a record is a corner of the triangles next to it in the strip too";

@Component({
  selector: 'app-eagl-polygon-properties',
  templateUrl: '../../../common/model-editor/polygon-properties/vertex-record-polygon-properties.component.html',
  styleUrls: ['../../../common/model-editor/polygon-properties/vertex-record-polygon-properties.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PolygonPropertiesPanelComponent],
})
export class EaglPolygonPropertiesComponent extends VertexRecordPolygonProperties<EaglTriangle> {
  readonly uvHint = EAGL_UV_HINT;

  protected infoLines(triangles: EaglTriangle[]): string[] {
    const meshes = distinctValues(triangles.map(t => t.mesh));
    const name = (t: EaglTriangle) => (t.geometry || '').split('~')[0] || t.render_method;
    const mesh = meshes.length === 1 ? triangles[0] : null;
    return [
      mesh
        ? `Mesh ${mesh.mesh}: ${name(mesh)}`
        : `Meshes ${meshes.slice(0, 4).join(', ')}${meshes.length > 4 ? '...' : ''}`,
      `Shader ${distinctValues(triangles.map(t => t.shader)).join(', ')}`,
      `Texture ${distinctValues(triangles.map(t => t.texture ?? 'none')).join(', ')}`,
    ];
  }

  protected textureFile(triangle: EaglTriangle): string | null {
    return triangle.texture_file;
  }
}
