import { ChangeDetectionStrategy, Component } from '@angular/core';
import { ChangeEntry } from '../../../../../services/changes.service';
import { joinId } from '../../../../../utils/join-id';
import { distinctValues } from '../../../common/model-editor/polygon-properties/vertex-record-polygon-properties';
import { PolygonUv, TextureImage } from '../../../common/model-editor/polygon-properties/polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';
import { TrackPolygonPropertiesBase } from '../track-polygon-properties';
import { EAGL_UV_HINT } from '../../eagl-model.block-ui/eagl-polygon-properties/eagl-polygon-properties.component';
import {
  TrackTextureChoice,
  TrackTexturePickerComponent,
} from '../track-texture-picker/track-texture-picker.component';

// A compartment triangle's `properties` (`EaglMeshSpatialEditable.mesh_polygon_properties` of its compNN.o): its mesh
// (render method), shader, main texture (an image alias of the location's track.fsh) and where the 4-byte name of
// that texture's reference is in the compartment's `sections_data` (null for a mesh without textures)
type Nfs6TerrainTriangle = {
  mesh: number;
  render_method: string;
  shader: string;
  texture: string | null;
  texture_name_offset: number | null;
};

// A texture reference of the selected triangles' meshes: its compartment, where its name is, the name
type Nfs6TextureReference = { resourceId: string; offset: number; name: string };

// the 4 bytes of a texture reference's name, the characters of its image's alias
const nameBytes = (name: string): number[] => [...name.padEnd(4, '\0').slice(0, 4)].map(c => c.charCodeAt(0) & 0xff);

const valueBytes = (value: number): number[] => [24, 16, 8, 0].map(shift => (value >>> shift) & 0xff);

// The value of a texture reference naming the image `name`: its 4 bytes as a big-endian number (`area_textures` group
// 'track', `texture_reference_value` of resources/eac/maps/nfs6_level.py)
export const nfs6TextureValue = (name: string): number =>
  nameBytes(name).reduce((value, byte) => value * 256 + byte, 0);

// The alias of the image a texture reference value names
export const nfs6TextureName = (value: number): string => String.fromCharCode(...valueBytes(value)).replace(/\0+$/, '');

/**
 * Properties of the selected terrain polygons of an NFS Hot Pursuit 2 PC level (`Nfs6AiPaths` kind `terrain_polygon`:
 * the triangles of the compartments compNN.o, EAGL models; their handles' `resource_id` the compartment, `properties`
 * their mesh's, `uvs` their corners' texture coordinates in the vertex records), the track viewer's selection panel:
 * the texture of their meshes, picked by its image (`area_textures` group 'track': every image of track.fsh), the name
 * of each mesh's texture reference changed, one change for all of them (the compartments' tabs opened); the texture
 * coordinates of one triangle, as the EAGL model editor's (`EaglPolygonPropertiesComponent`). Every change is of the
 * compartments' bytes, none of the level's
 */
@Component({
  selector: 'app-nfs6-polygon-properties',
  templateUrl: './nfs6-polygon-properties.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PolygonPropertiesPanelComponent, TrackTexturePickerComponent],
})
export class Nfs6PolygonPropertiesComponent extends TrackPolygonPropertiesBase {
  // decimals of the texture coordinates in texels: the vertex records hold 32-bit floats
  readonly uvDecimals = 2;
  readonly uvHint = EAGL_UV_HINT;

  info: string[] = [];
  references: Nfs6TextureReference[] = [];
  textureValue: number | null = null;
  choices: TrackTextureChoice[] = [];
  texture: TextureImage | null = null;
  uvs: PolygonUv[] = [];

  // every texture reference of the selection names the image of `value`, one change
  setTexture(value: number) {
    this.apply(
      this.references.map(r =>
        this.compartmentBytes(r.resourceId, 'sections_data', r.offset, nameBytes(r.name), valueBytes(value)),
      ),
    );
  }

  // corner `corner` of the one selected triangle at texel (u, v): its vertex record's u / v, one change
  setUv(corner: number, u: number, v: number) {
    this.setTexelUv(corner, this.uvs, u, v, this.texture);
  }

  // the bytes a UV change (`setTexelUv`) changes are those of the one selected triangle's compartment
  protected override replaceBytes(path: string, index: number, oldPart: number[], newPart: number[]): ChangeEntry {
    return this.compartmentBytes(this.single?.handle.resource_id ?? this.resourceId!, path, index, oldPart, newPart);
  }

  protected override refresh() {
    const triangles = this.selected.map(p => p.data as Nfs6TerrainTriangle);
    const references = new Map<string, Nfs6TextureReference>();
    this.selected.forEach((p, i) => {
      const { texture, texture_name_offset: offset } = triangles[i];
      const resourceId = p.handle.resource_id;
      if (resourceId && texture != null && offset != null) {
        references.set(`${resourceId}|${offset}`, { resourceId, offset, name: texture });
      }
    });
    this.references = [...references.values()];
    const values = distinctValues(this.references.map(r => nfs6TextureValue(r.name)));
    this.textureValue = values.length === 1 ? values[0] : null;
    this.choices = this.textureChoices('track', value => `Texture ${nfs6TextureName(value)}`);
    this.info = this.infoLines(triangles);
    const name = this.single ? triangles[0].texture : null;
    this.texture = name ? this.textureImage(this.textureImageUrl('track', nfs6TextureValue(name))) : null;
    this.uvs = this.texelUvs(this.texture, this.uvDecimals);
  }

  private infoLines(triangles: Nfs6TerrainTriangle[]): string[] {
    const shaders = `Shader ${distinctValues(triangles.map(t => t.shader)).join(', ')}`;
    if (this.single) {
      return [this.single.handle.label, `Mesh ${triangles[0].mesh}: ${triangles[0].render_method}`, shaders];
    }
    const meshes = new Set(this.selected.map((p, i) => `${p.handle.resource_id}|${triangles[i].mesh}`)).size;
    const compartments = new Set(this.selected.map(p => p.handle.resource_id)).size;
    return [
      `${meshes} ${meshes === 1 ? 'mesh' : 'meshes'} of ${compartments} ` +
        `${compartments === 1 ? 'compartment' : 'compartments'}`,
      shaders,
    ];
  }

  // a change of the bytes at `index` of the bytes field at `path` of a compartment
  private compartmentBytes(
    resourceId: string,
    path: string,
    index: number,
    oldPart: number[],
    newPart: number[],
  ): ChangeEntry {
    return { op: 'binary_delta', id: joinId(resourceId, path), timestamp: Date.now(), index, oldPart, newPart };
  }
}
