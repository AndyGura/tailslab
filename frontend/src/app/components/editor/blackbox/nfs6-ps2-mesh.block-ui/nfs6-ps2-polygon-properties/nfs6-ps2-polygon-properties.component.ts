import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import {
  distinctValues,
  VertexRecordPolygonProperties,
} from '../../../common/model-editor/polygon-properties/vertex-record-polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';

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

/**
 * Properties of the selected triangles of an NFS HP2 PS2 mesh, the model editor's selection panel: their draw groups
 * (one texture, lighting material and set of VU1 flags for all of its triangles) and the texture coordinates of one
 * triangle (the floats of its corners' vertex records in the VIF data, which the triangles next to it in the strip
 * use too). Texture and lighting material names come from the export's model.json (by name hash)
 */
@Component({
  selector: 'app-nfs6-ps2-polygon-properties',
  templateUrl: '../../../common/model-editor/polygon-properties/vertex-record-polygon-properties.component.html',
  styleUrls: ['../../../common/model-editor/polygon-properties/vertex-record-polygon-properties.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PolygonPropertiesPanelComponent],
})
export class Nfs6Ps2PolygonPropertiesComponent extends VertexRecordPolygonProperties<Nfs6Ps2Triangle> {
  // names by name hash (model.json "texture_names", "lighting_material_names")
  @Input() textureNames: { [hash: string]: string } = {};
  @Input() lightingNames: { [hash: string]: string } = {};

  readonly uvHint =
    'The VIF data of the mesh holds the texture coordinates as shares of the texture size, V from the top, in its vertex records; a record is a corner of the triangles next to it in the strip too';

  protected infoLines(triangles: Nfs6Ps2Triangle[]): string[] {
    const groups = distinctValues(triangles.map(t => t.draw_group));
    const textureName = (t: Nfs6Ps2Triangle) =>
      t.texture_id === null ? 'none' : (this.textureNames[t.texture_id] ?? `0x${t.texture_id.toString(16)}`);
    const lightingName = (t: Nfs6Ps2Triangle) =>
      t.material_hash === null ? 'Default' : (this.lightingNames[t.material_hash] ?? 'Default');
    return [
      `Draw group${groups.length > 1 ? 's' : ''} ${groups.slice(0, 4).join(', ')}${groups.length > 4 ? '...' : ''}`,
      `Texture ${distinctValues(triangles.map(textureName)).join(', ')}`,
      `Lighting ${distinctValues(triangles.map(lightingName)).join(', ')}`,
      `VU1 ${distinctValues(triangles.map(t => nfs6Ps2VuFlags(t.vu_flags))).join('; ')}`,
    ];
  }

  protected textureFile(triangle: Nfs6Ps2Triangle): string | undefined {
    return triangle.texture_id !== null ? this.textureNames[triangle.texture_id] : undefined;
  }
}
