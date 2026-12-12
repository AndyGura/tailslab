import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import {
  distinctValues,
  VertexRecordPolygonProperties,
} from '../../../common/model-editor/polygon-properties/vertex-record-polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';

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

const hex = (value: number): string => `0x${value.toString(16)}`;

/**
 * Properties of the selected triangles of an NFS Underground mesh (a prop or scenery object), the model editor's
 * selection panel: their materials (one texture, light material and flags for a range of the triangle list), the
 * mesh's effect, and the texture coordinates of one triangle (the u / v of its corners' vertex records, which other
 * triangles may use too). Texture names come from the export's model.json (by name hash)
 */
@Component({
  selector: 'app-nfsu-polygon-properties',
  templateUrl: '../../../common/model-editor/polygon-properties/vertex-record-polygon-properties.component.html',
  styleUrls: ['../../../common/model-editor/polygon-properties/vertex-record-polygon-properties.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PolygonPropertiesPanelComponent],
})
export class NfsuPolygonPropertiesComponent extends VertexRecordPolygonProperties<NfsuTriangle> {
  // texture names by name hash (model.json "texture_names")
  @Input() textureNames: { [hash: string]: string } = {};

  readonly uvHint =
    'The vertex records of the mesh hold the texture coordinates as shares of the texture size, V from the top; a record is a corner of every triangle using it';

  protected infoLines(triangles: NfsuTriangle[]): string[] {
    const materials = distinctValues(triangles.map(t => t.material));
    const textureName = (t: NfsuTriangle) =>
      t.texture_hash === null ? 'none' : (this.textureNames[t.texture_hash] ?? hex(t.texture_hash));
    const lightName = (t: NfsuTriangle) => (t.light_material_hash === null ? 'none' : hex(t.light_material_hash));
    return [
      `Material${materials.length > 1 ? 's' : ''} ${materials.slice(0, 4).join(', ')}${materials.length > 4 ? '...' : ''}`,
      `Texture ${distinctValues(triangles.map(textureName)).join(', ')}`,
      `Effect ${distinctValues(triangles.map(t => t.effect)).join(', ')}`,
      `Light material ${distinctValues(triangles.map(lightName)).join(', ')}`,
      `Flags ${distinctValues(triangles.map(t => hex(t.flags))).join(', ')}`,
    ];
  }

  protected textureFile(triangle: NfsuTriangle): string | undefined {
    return triangle.texture_hash !== null ? this.textureNames[triangle.texture_hash] : undefined;
  }
}
