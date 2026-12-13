import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import { MatTooltip } from '@angular/material/tooltip';
import { ChangeEntry } from '../../../../../services/changes.service';
import { parseColorInputValue } from '../../../../../utils/parse-color-input-value';
import {
  PolygonFlag,
  PolygonPropertiesBase,
  PolygonUv,
  TextureImage,
} from '../../../common/model-editor/polygon-properties/polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';

// `polygon_type` bits the panel switches (OripPolygon in resources/eac/geometries/tnfs.py)
const TYPE_BITS: { bit: number; label: string; description: string }[] = [
  {
    bit: 0x80,
    label: 'Textured',
    description: "Drawn with the material's bitmap, else filled with its flat colour",
  },
  {
    bit: 0x08,
    label: 'Colour key',
    description: 'Texel 0xFF of the bitmap is transparent, else the polygon is opaque',
  },
];

// `mapping` flags (OripPolygon.mapping)
const MAPPING_FLAGS: { flag: string; label: string; description: string }[] = [
  { flag: 'two_sided', label: 'Two-sided', description: 'No backface culling: drawn from both sides' },
  { flag: 'flip_normal', label: 'Flipped', description: 'Reversed winding: the other side is the front' },
  {
    flag: 'use_uv',
    label: 'Texture coordinates',
    description:
      'The polygon has UVs; without them the bitmap is mapped to its corners (0 top left, 1 top right, 2 bottom ' +
      'right, 3 bottom left). Switching them on adds UVs for its corners, mapped like that',
  },
  {
    flag: 'not_in_draw_list',
    label: 'Not in the draw list',
    description: 'Not culled and left out of the default draw list: drawn only through a chain',
  },
  {
    flag: 'chain',
    label: 'Chain',
    description: 'After this polygon the game draws the polygon whose index follows its vertex indices in vmap',
  },
  { flag: 'alt_rasterizer', label: 'Alternative rasterizer', description: 'Another rasterizer (AL1 trestle only)' },
];

// `mapping` flags the PSX game reads (OrixPolygon.mapping); it reads no `polygon_type` bit the panel switches: the GPU
// primitive (`draw_type`) decides about the texture, texels of colour 0x0000 are always transparent
const ORIX_MAPPING_FLAGS: { flag: string; label: string; description: string }[] = [
  MAPPING_FLAGS[0],
  MAPPING_FLAGS[1],
  {
    flag: 'use_uv',
    label: 'Texture coordinates',
    description:
      'The polygon has UVs, in texels of its image as shown; without them the image covers the quad (0 top left, ' +
      '1 top right, 2 bottom right, 3 bottom left). Switching them on adds UVs for its corners, mapped like that',
  },
  {
    flag: 'not_in_draw_list',
    label: 'Not in the draw list',
    description: 'The PSX game draws it without backface culling, as a two-sided one',
  },
];

// the material whose image the tyre materials without one get at run time (`orix_polygon_textures`)
const ORIX_TYRE_MATERIALS = ['frntires', 'rertires'];
const ORIX_TYRE_TEXTURE_MATERIAL = 'tire4';
const ORIX_TYRE_TEXTURE = 'tyr4';
const TNFS_TYRE_TEXTURE_NAME = /^t[iy]r([1-4])$/i;

// Exported PNG name of a PSH image: the tyre images `Tir1`.. are `tyr1`.. (`tnfs_tyre_texture_file_name`)
export function tnfsTyreTextureFileName(name: string): string {
  const match = TNFS_TYRE_TEXTURE_NAME.exec(name);
  return match ? `tyr${match[1]}` : name;
}

function bytesName(value: any): string {
  const bytes: number[] = value?.$bytes || [];
  const end = bytes.indexOf(0);
  return String.fromCharCode(...(end >= 0 ? bytes.slice(0, end) : bytes));
}

/**
 * The PSH image of each polygon of an ORIX model (TNFS PSX), as `orix_polygon_textures` (serializers/geometries.py)
 * assigns them: a material with `per_polygon_textures` gives its `polygon_textures` items to the polygons they name,
 * another one its `file_name` to all of its polygons, the tyre materials without an image get the one of material
 * `tire4`. `images`: the exported image names (null: every name is found). Also the index in `polygon_textures` of
 * each polygon with an image of its own
 */
export function orixPolygonImages(
  data: any,
  images: string[] | null,
): { names: (string | null)[]; own: Map<number, number> } {
  const strip = (name: string | null | undefined) => (name || '').replace(/\0+$/, '');
  const found = (name: string) => !!name && (images === null || images.includes(tnfsTyreTextureFileName(name)));
  const own = new Map<number, number>();
  let tyreTexture = ORIX_TYRE_TEXTURE;
  for (const material of data.materials) {
    const textures = material.textures;
    if (textures.per_polygon_textures) {
      for (
        let k = textures.first_polygon_texture;
        k < textures.first_polygon_texture + textures.num_polygon_textures;
        k++
      ) {
        const entry = data.polygon_textures[k];
        if (entry) {
          own.set(entry.polygon_index, k);
        }
      }
    } else if (bytesName(material.name) === ORIX_TYRE_TEXTURE_MATERIAL && strip(material.file_name)) {
      tyreTexture = strip(material.file_name);
    }
  }
  const names = data.polygons.map((polygon: any, i: number) => {
    const material = data.materials[polygon.material_index];
    let name = strip(
      own.has(i)
        ? data.polygon_textures[own.get(i)!].file_name
        : material.textures.per_polygon_textures
          ? null
          : material.file_name,
    );
    if (!found(name) && ORIX_TYRE_MATERIALS.includes(bytesName(material.name))) {
      name = tyreTexture;
    }
    return found(name) ? name : null;
  });
  return { names, own };
}

// where the game maps the corners of a polygon without UVs: the corners of the bitmap, as shares of its size
const CORNER_UVS: [number, number][] = [
  [0, 0],
  [1, 0],
  [1, 1],
  [0, 1],
];

// the checkbox key of a `polygon_type` bit (the other keys are `mapping` flags)
const TYPE_BIT_KEY = 'polygon_type:';

/**
 * Properties of the selected polygons of a TNFS model, the model editor's selection panel: material, the drawing bits
 * of `polygon_type`, the `mapping` flags, texture coordinates on the bitmap, the fields of their material.
 * ORIP (PC cars and props): the bitmap and colour of the material. ORIX (PSX and Skyline Memorial cars and props): the
 * flags the PSX game reads, the polygon's own PSH image (`polygon_textures`) or its material's
 */
@Component({
  selector: 'app-orip-polygon-properties',
  templateUrl: './orip-polygon-properties.component.html',
  styleUrls: ['./orip-polygon-properties.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, PolygonPropertiesPanelComponent],
})
export class OripPolygonPropertiesComponent extends PolygonPropertiesBase {
  // the bitmap names of the FSH next to the model
  @Input() textureNames: string[] = [];

  texture: TextureImage | null = null;
  info: string[] = [];
  flags: PolygonFlag[] = [];
  uvs: PolygonUv[] = [];
  // the texture coordinates (`vertex_uvs` indices) of the corners of `uvs`, null without them
  private uvIndices: (number | null)[] = [];

  // a PSX model (OrixGeometry), else an ORIP
  get orix(): boolean {
    return !!this.resourceSchema?.block_class_mro?.startsWith('OrixGeometry');
  }

  get indices(): number[] {
    return this.selected.map(p => p.id);
  }

  private polygon(i: number): any {
    return this.data.polygons[i];
  }

  get materialIndex(): number | null {
    return this.common(p => p.material_index);
  }

  get materials(): { index: number; label: string; color: string | null }[] {
    return (this.data?.materials || []).map((m: any, index: number) => ({
      index,
      label: [this.materialImageLabel(m), this.materialName(m)].filter(x => !!x).join(' · '),
      color: this.orix ? null : this.hex(m.color),
    }));
  }

  // the material of the selected polygons, when they share one
  get material(): { index: number; data: any; users: number } | null {
    const index = this.materialIndex;
    if (index === null || !this.data.materials[index]) {
      return null;
    }
    return {
      index,
      data: this.data.materials[index],
      users: this.data.polygons.filter((p: any) => p.material_index === index).length,
    };
  }

  // the image names of the selects: the exported ones and a current one the export lacks
  imageOptions(current: string | null | undefined): string[] {
    return current && !this.textureNames.includes(this.exportedName(current))
      ? [current, ...this.textureNames]
      : this.textureNames;
  }

  imageSelected(option: string, current: string | null | undefined): boolean {
    return !!current && this.exportedName(option) === this.exportedName(current);
  }

  // ORIX: the own images of the selected polygons, when all of their materials give each polygon its own (null: they
  // differ, '' none)
  get ownImage(): { value: string | null } | null {
    if (!this.orix || !this.indices.every(i => this.materialOf(i)?.textures?.per_polygon_textures)) {
      return null;
    }
    const own = this.orixImages().own;
    return { value: this.common((_, i) => (own.has(i) ? this.data.polygon_textures[own.get(i)!].file_name : '')) };
  }

  get uvHint(): string {
    return this.uvIndices[0] !== null && this.uvIndices.length
      ? 'Drag the corners on the bitmap, or type texels'
      : 'No texture coordinates: the game maps the bitmap to the corners. Tick "Texture coordinates" to give the ' +
          'polygon its own';
  }

  hex(color: number): string {
    return '#' + ((color || 0) & 0xffffff).toString(16).padStart(6, '0');
  }

  // editing: every selected polygon, one change

  setMaterial(index: number) {
    this.setPolygonValues('material_index', () => index);
  }

  async setFlag(key: string, on: boolean) {
    if (key.startsWith(TYPE_BIT_KEY)) {
      const bit = +key.substring(TYPE_BIT_KEY.length);
      this.setPolygonValues('polygon_type', p => (on ? p.polygon_type | bit : p.polygon_type & ~bit));
      return;
    }
    if (key !== 'use_uv' || !on) {
      this.setPolygonValues(`mapping/${key}`, () => on);
      return;
    }
    // UVs for the polygons without them: new texture coordinates and their vmap entries, at the end of both tables,
    // once their bitmaps' sizes are known (coordinates are shares of it)
    const indices = this.indices;
    const urls = this.textureUrls();
    const sizes = await Promise.all(indices.map(i => this.loadedTextureSize(urls[i])));
    const changes: ChangeEntry[] = [];
    let uvCount = this.data.vertex_uvs.length;
    let vmapCount = this.data.vmap.length;
    for (const [n, i] of indices.entries()) {
      const polygon = this.polygon(i);
      if (polygon.mapping.use_uv) {
        continue;
      }
      const size = sizes[n];
      if (!size) {
        console.warn(`The bitmap of polygon ${i} failed to load: no texture coordinates added`);
        continue;
      }
      const corners = CORNER_UVS.slice(0, polygon.polygon_type & 7);
      changes.push(this.set(`polygons/${i}/offset_2d`, polygon.offset_2d, vmapCount));
      corners.forEach(([u, v], k) => {
        changes.push(this.insert('vertex_uvs', uvCount + k, { u: u * size[0], v: v * size[1] }));
        changes.push(this.insert('vmap', vmapCount + k, uvCount + k));
      });
      changes.push(this.set(`polygons/${i}/mapping/use_uv`, false, true));
      uvCount += corners.length;
      vmapCount += corners.length;
    }
    this.apply(changes);
  }

  setUv(corner: number, u: number, v: number) {
    const uvIndex = this.uvIndices[corner];
    if (uvIndex === null || uvIndex === undefined) {
      return;
    }
    const current = this.data.vertex_uvs[uvIndex];
    this.apply([this.set(`vertex_uvs/${uvIndex}/u`, current.u, u), this.set(`vertex_uvs/${uvIndex}/v`, current.v, v)]);
  }

  setMaterialValue(field: string, value: any) {
    const material = this.material;
    if (material) {
      this.apply([this.set(`materials/${material.index}/${field}`, material.data[field], value)]);
    }
  }

  // ORIX: the polygons' own images, a polygon without one gets an item at the end of its material's `polygon_textures`.
  // The items there are set first, at their indices before the new items move them
  setOwnImage(name: string) {
    const own = this.orixImages().own;
    const materials = this.data.materials;
    const firsts: number[] = materials.map((m: any) => m.textures.first_polygon_texture);
    const counts: number[] = materials.map((m: any) => m.textures.num_polygon_textures);
    const changes: ChangeEntry[] = this.indices
      .filter(i => own.has(i))
      .map(i => own.get(i)!)
      .map(k => this.set(`polygon_textures/${k}/file_name`, this.data.polygon_textures[k].file_name, name));
    for (const i of this.indices.filter(i => !own.has(i))) {
      const m = this.polygon(i).material_index;
      const index = firsts[m] + counts[m];
      changes.push(this.insert('polygon_textures', index, { polygon_index: i, file_name: name }));
      counts[m]++;
      // the items of the materials after it move up
      firsts.forEach((first, other) => {
        if (other !== m && first >= index) {
          firsts[other]++;
        }
      });
    }
    materials.forEach((material: any, m: number) => {
      const textures = material.textures;
      changes.push(
        this.set(`materials/${m}/textures/first_polygon_texture`, textures.first_polygon_texture, firsts[m]),
        this.set(`materials/${m}/textures/num_polygon_textures`, textures.num_polygon_textures, counts[m]),
      );
    });
    this.apply(changes);
  }

  setMaterialColor(raw: string) {
    const color = parseColorInputValue(raw);
    if (color !== null && color !== undefined) {
      this.setMaterialValue('color', color >>> 8);
    }
  }

  materialName(material: any): string {
    return bytesName(material?.name);
  }

  protected override refresh() {
    if (!this.data?.polygons) {
      return;
    }
    const urls = this.textureUrls();
    // the sizes of the selected polygons' bitmaps, for the texture coordinates "Texture coordinates" adds
    this.indices.forEach(i => this.textureImage(urls[i]));
    const single = this.single?.id ?? null;
    // an ORIP polygon without the textured bit is filled with its material's colour
    const textured = single !== null && (this.orix || this.polygon(single).polygon_type & 0x80);
    this.texture = textured ? this.textureImage(urls[single]) : null;
    this.info = this.polygonInfo();
    this.flags = [
      ...(this.orix ? [] : TYPE_BITS).map(t => ({
        key: `${TYPE_BIT_KEY}${t.bit}`,
        label: t.label,
        description: t.description,
        state: this.common(p => !!(p.polygon_type & t.bit)),
      })),
      ...(this.orix ? ORIX_MAPPING_FLAGS : MAPPING_FLAGS).map(f => ({
        key: f.flag,
        label: f.label,
        description: f.description,
        state: this.common(p => !!p.mapping[f.flag]),
      })),
    ];
    this.updateUvs(single);
  }

  // the partitions of one polygon (its shape and labels are in the selection's label), the shapes of several
  private polygonInfo(): string[] {
    const single = this.single?.id ?? null;
    if (single === null) {
      return [[...new Set(this.indices.map(i => this.shape(this.polygon(i))))].join(', ')];
    }
    const partitions = (this.data.partitions || [])
      .filter((p: any) => this.data.vmap.slice(p.polygons_start, p.polygons_start + p.num_polygons).includes(single))
      .map((p: any) => p.name);
    return [partitions.length ? `Partition ${partitions.join(', ')}` : 'In no partition'];
  }

  // texture coordinates of the one selected polygon, in texels of its bitmap: its own (`use_uv`) or where the game maps
  // its corners without them
  private updateUvs(single: number | null) {
    if (single === null || !this.texture) {
      this.uvs = [];
      this.uvIndices = [];
      return;
    }
    const polygon = this.polygon(single);
    const corners = polygon.polygon_type & 7;
    if (!polygon.mapping.use_uv) {
      this.uvs = CORNER_UVS.slice(0, corners).map(([u, v]) => ({
        u: u * this.texture!.width,
        v: v * this.texture!.height,
        editable: false,
      }));
      this.uvIndices = this.uvs.map(() => null);
      return;
    }
    this.uvIndices = Array.from({ length: corners }, (_, k) => this.data.vmap[polygon.offset_2d + k]);
    this.uvs = this.uvIndices.map(uvIndex => {
      const uv = this.data.vertex_uvs[uvIndex!] || { u: 0, v: 0 };
      return { u: uv.u, v: uv.v, editable: true, shared: this.uvUsers(uvIndex!) > 1 };
    });
  }

  private materialImageLabel(material: any): string {
    if (this.orix && material.textures?.per_polygon_textures) {
      return 'own images';
    }
    return material.file_name || (this.orix ? 'no image' : 'no bitmap');
  }

  private materialOf(i: number): any {
    return this.data.materials[this.polygon(i).material_index];
  }

  private shape(polygon: any): string {
    return { 2: 'Line', 3: 'Triangle', 4: 'Quad' }[polygon.polygon_type & 7] || 'Polygon';
  }

  // polygons with UVs whose corners use texture coordinate `uvIndex`
  private uvUsers(uvIndex: number): number {
    return this.data.polygons.filter((p: any) => {
      if (!p.mapping.use_uv) return false;
      const corners = p.polygon_type & 7;
      return this.data.vmap.slice(p.offset_2d, p.offset_2d + corners).includes(uvIndex);
    }).length;
  }

  private exportedName(name: string): string {
    return this.orix ? tnfsTyreTextureFileName(name) : name;
  }

  private orixImages(): { names: (string | null)[]; own: Map<number, number> } {
    return orixPolygonImages(this.data, this.textureNames.length ? this.textureNames : null);
  }

  // The bitmap the texture coordinates of each polygon are texels of: its material's (ORIP), its own or its
  // material's image (ORIX)
  private textureUrls(): (string | null)[] {
    const names: (string | null)[] = this.orix
      ? this.orixImages().names
      : this.data.polygons.map((p: any) => this.data.materials[p.material_index]?.file_name || null);
    return names.map(name =>
      name && this.texturesPath ? `${this.texturesPath}/${this.exportedName(name)}.png` : null,
    );
  }
}
