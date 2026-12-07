import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  inject,
  Input,
  OnChanges,
  OnDestroy,
  SimpleChanges,
} from '@angular/core';
import { Subject, takeUntil } from 'rxjs';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { ChangesService, ChangeEntry } from '../../../../../services/changes.service';
import { joinId } from '../../../../../utils/join-id';
import { BlockSchema, Resource } from '../../../types';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';
import { CompoundBlockUiComponent } from '../../../library/compound.block-ui/compound.block-ui.component';
import { parseColorInputValue } from '../../../../../utils/parse-color-input-value';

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

type TextureImage = { url: string; width: number; height: number };

/**
 * Properties of the selected polygons of a TNFS model, the model editor's selection panel: material, the drawing bits
 * of `polygon_type`, the `mapping` flags, texture coordinates on the bitmap (corners dragged on it or typed), the fields
 * of their material. Several polygons are edited at once (one change), a value they do not share shows as mixed.
 * ORIP (PC cars and props): the bitmap and colour of the material. ORIX (PSX and Skyline Memorial cars and props): the
 * flags the PSX game reads, the polygon's own PSH image (`polygon_textures`) or its material's
 */
@Component({
  selector: 'app-orip-polygon-properties',
  templateUrl: './orip-polygon-properties.component.html',
  styleUrls: ['./orip-polygon-properties.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIcon, MatTooltip, CompoundBlockUiComponent],
})
export class OripPolygonPropertiesComponent implements OnChanges, OnDestroy {
  @Input() resourceId?: string;
  @Input() resourceSchema?: BlockSchema;
  @Input() data: any;
  // selected polygon handles (`MeshSpatialEditable` polygons: id = index in `polygons`)
  @Input() polygons: SpatialHandle[] = [];
  // folder of the bitmaps the serializer exported with the model, "<name>.png"
  @Input() texturesPath: string | null = null;
  // the bitmap names of the FSH next to the model
  @Input() textureNames: string[] = [];
  @Input() disabled?: boolean;

  texture: TextureImage | null = null;
  // the corner being dragged on the bitmap and where it is
  dragCorner: number | null = null;
  dragUv: [number, number] | null = null;

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly changes = inject(ChangesService);
  private readonly destroyed$ = new Subject<void>();
  // bitmap sizes by URL, of the textures folder they were loaded from
  private readonly textureSizes = new Map<string, [number, number] | 'loading'>();
  private loadedTexturesPath: string | null = null;

  constructor() {
    // values changed elsewhere (undo, the "Data" view)
    this.changes.change$.pipe(takeUntil(this.destroyed$)).subscribe(id => {
      if (this.resourceId && id.startsWith(this.resourceId)) {
        this.updateTexture();
        this.cdr.markForCheck();
      }
    });
  }

  ngOnChanges(changes: SimpleChanges): void {
    this.updateTexture();
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  // a PSX model (OrixGeometry), else an ORIP
  get orix(): boolean {
    return !!this.resourceSchema?.block_class_mro?.startsWith('OrixGeometry');
  }

  get typeBits(): typeof TYPE_BITS {
    return this.orix ? [] : TYPE_BITS;
  }

  get mappingFlags(): typeof MAPPING_FLAGS {
    return this.orix ? ORIX_MAPPING_FLAGS : MAPPING_FLAGS;
  }

  get indices(): number[] {
    return this.polygons.map(p => +p.id).filter(i => !!this.data?.polygons?.[i]);
  }

  get single(): number | null {
    const indices = this.indices;
    return indices.length === 1 ? indices[0] : null;
  }

  get title(): string {
    return this.single !== null ? 'Polygon' : `${this.indices.length} polygons`;
  }

  private polygon(i: number): any {
    return this.data.polygons[i];
  }

  // The value every selected polygon has, null when they differ
  private common<T>(value: (polygon: any, i: number) => T): T | null {
    const values = this.indices.map(i => value(this.polygon(i), i));
    return values.every(v => v === values[0]) ? values[0] : null;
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

  typeBitState(bit: number): boolean | null {
    return this.common(p => !!(p.polygon_type & bit));
  }

  flagState(flag: string): boolean | null {
    return this.common(p => !!p.mapping[flag]);
  }

  // the partitions of one polygon (its shape and labels are in the selection's label), the shapes of several
  get info(): string[] {
    const single = this.single;
    if (single === null) {
      return [[...new Set(this.indices.map(i => this.shape(this.polygon(i))))].join(', ')];
    }
    const partitions = (this.data.partitions || [])
      .filter((p: any) => this.data.vmap.slice(p.polygons_start, p.polygons_start + p.num_polygons).includes(single))
      .map((p: any) => p.name);
    return [partitions.length ? `Partition ${partitions.join(', ')}` : 'In no partition'];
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

  // texture coordinates of the one selected polygon, in texels of its bitmap: its own (`use_uv`) or where the game maps
  // its corners without them
  get uvs(): { u: number; v: number; uvIndex: number | null; shared: boolean }[] {
    const single = this.single;
    if (single === null || !this.texture) {
      return [];
    }
    const polygon = this.polygon(single);
    const corners = polygon.polygon_type & 7;
    if (!polygon.mapping.use_uv) {
      return CORNER_UVS.slice(0, corners).map(([u, v]) => ({
        u: u * this.texture!.width,
        v: v * this.texture!.height,
        uvIndex: null,
        shared: false,
      }));
    }
    return Array.from({ length: corners }, (_, k) => {
      const uvIndex = this.data.vmap[polygon.offset_2d + k];
      const uv = this.data.vertex_uvs[uvIndex] || { u: 0, v: 0 };
      const moved = this.dragCorner === k && this.dragUv;
      return {
        u: moved ? this.dragUv![0] : uv.u,
        v: moved ? this.dragUv![1] : uv.v,
        uvIndex,
        shared: this.uvUsers(uvIndex) > 1,
      };
    });
  }

  get uvPoints(): string {
    return this.uvs.map(uv => `${uv.u},${uv.v}`).join(' ');
  }

  get handleRadius(): number {
    return this.texture ? Math.max(this.texture.width, this.texture.height) * 0.035 : 1;
  }

  // the bitmap with room around it for the corner handles
  get uvViewBox(): string {
    const pad = this.handleRadius * 1.3;
    return `${-pad} ${-pad} ${this.texture!.width + 2 * pad} ${this.texture!.height + 2 * pad}`;
  }

  get polygonResource(): Resource | null {
    const single = this.single;
    const schema = (this.resourceSchema?.fields || []).find((f: any) => f.name === 'polygons')?.schema?.child_schema;
    return single !== null && this.resourceId && schema
      ? { id: joinId(this.resourceId, `polygons/${single}`), data: this.polygon(single), schema, name: '' }
      : null;
  }

  hex(color: number): string {
    return '#' + ((color || 0) & 0xffffff).toString(16).padStart(6, '0');
  }

  // editing: every selected polygon, one change

  setMaterial(index: number) {
    this.setPolygonValues('material_index', () => index);
  }

  setTypeBit(bit: number, on: boolean) {
    this.setPolygonValues('polygon_type', p => (on ? p.polygon_type | bit : p.polygon_type & ~bit));
  }

  setFlag(flag: string, on: boolean) {
    if (flag !== 'use_uv' || !on) {
      this.setPolygonValues(`mapping/${flag}`, () => on);
      return;
    }
    // UVs for the polygons without them: new texture coordinates and their vmap entries, at the end of both tables
    const changes: ChangeEntry[] = [];
    let uvCount = this.data.vertex_uvs.length;
    let vmapCount = this.data.vmap.length;
    const urls = this.textureUrls();
    for (const i of this.indices) {
      const polygon = this.polygon(i);
      if (polygon.mapping.use_uv) {
        continue;
      }
      const size = this.textureSize(urls[i]);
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
    const uv = this.uvs[corner];
    if (!uv || uv.uvIndex === null) {
      return;
    }
    const current = this.data.vertex_uvs[uv.uvIndex];
    this.apply(
      [
        this.set(`vertex_uvs/${uv.uvIndex}/u`, current.u, Math.round(u)),
        this.set(`vertex_uvs/${uv.uvIndex}/v`, current.v, Math.round(v)),
      ].filter(c => c.op === 'set' && c.oldValue !== c.newValue),
    );
  }

  setMaterialValue(field: string, value: any) {
    const material = this.material;
    if (material && material.data[field] !== value) {
      this.apply([this.set(`materials/${material.index}/${field}`, material.data[field], value)]);
    }
  }

  // ORIX: the polygons' own images, a polygon without one gets an item at the end of its material's `polygon_textures`
  setOwnImage(name: string) {
    const own = this.orixImages().own;
    const materials = this.data.materials;
    const firsts: number[] = materials.map((m: any) => m.textures.first_polygon_texture);
    const counts: number[] = materials.map((m: any) => m.textures.num_polygon_textures);
    const changes: ChangeEntry[] = [];
    for (const i of this.indices) {
      if (own.has(i)) {
        const k = own.get(i)!;
        changes.push(this.set(`polygon_textures/${k}/file_name`, this.data.polygon_textures[k].file_name, name));
        continue;
      }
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
    this.apply(changes.filter(c => c.op !== 'set' || c.oldValue !== c.newValue));
  }

  setMaterialColor(raw: string) {
    const color = parseColorInputValue(raw);
    if (color !== null && color !== undefined) {
      this.setMaterialValue('color', color >>> 8);
    }
  }

  // dragging a corner on the bitmap

  startDrag(corner: number, e: PointerEvent) {
    if (this.disabled || this.uvs[corner]?.uvIndex === null) {
      return;
    }
    e.preventDefault();
    (e.target as Element).setPointerCapture(e.pointerId);
    this.dragCorner = corner;
    this.dragUv = [this.uvs[corner].u, this.uvs[corner].v];
  }

  drag(e: PointerEvent, svg: Element) {
    if (this.dragCorner === null || !this.texture) {
      return;
    }
    // screen -> viewBox units (texels)
    const matrix = (svg as SVGGraphicsElement).getScreenCTM()?.inverse();
    if (!matrix) {
      return;
    }
    const point = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix);
    const [u, v] = [point.x, point.y];
    this.dragUv = [
      Math.round(Math.min(Math.max(u, 0), this.texture.width)),
      Math.round(Math.min(Math.max(v, 0), this.texture.height)),
    ];
  }

  endDrag() {
    if (this.dragCorner === null || !this.dragUv) {
      return;
    }
    const [corner, [u, v]] = [this.dragCorner, this.dragUv];
    this.dragCorner = null;
    this.dragUv = null;
    this.setUv(corner, u, v);
  }

  materialName(material: any): string {
    return bytesName(material?.name);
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

  // texels of a bitmap, 1 x 1 when unknown
  private textureSize(url: string | null): [number, number] {
    const size = url ? this.textureSizes.get(url) : undefined;
    return Array.isArray(size) ? size : [1, 1];
  }

  // The sizes of the selected polygons' bitmaps (loaded once), the bitmap of the one selected polygon
  private updateTexture() {
    if (this.texturesPath !== this.loadedTexturesPath) {
      this.textureSizes.clear();
      this.loadedTexturesPath = this.texturesPath;
    }
    const urls = this.data?.polygons ? this.textureUrls() : [];
    this.indices.forEach(i => {
      const url = urls[i];
      if (!url || this.textureSizes.has(url)) {
        return;
      }
      this.textureSizes.set(url, 'loading');
      const image = new Image();
      image.onload = () => {
        this.textureSizes.set(url, [image.naturalWidth, image.naturalHeight]);
        this.updateTexture();
        this.cdr.markForCheck();
      };
      image.onerror = () => this.textureSizes.set(url, [1, 1]);
      image.src = url;
    });
    const single = this.single;
    // an ORIP polygon without the textured bit is filled with its material's colour
    const textured = single !== null && (this.orix || this.polygon(single).polygon_type & 0x80);
    const url = textured ? urls[single] : null;
    const size = url ? this.textureSizes.get(url) : undefined;
    this.texture = url && Array.isArray(size) ? { url, width: size[0], height: size[1] } : null;
  }

  private setPolygonValues(path: string, value: (polygon: any) => any) {
    const changes = this.indices.map(i => {
      const polygon = this.polygon(i);
      const old = path.split('/').reduce((d, key) => d?.[key], polygon);
      return this.set(`polygons/${i}/${path}`, old, value(polygon));
    });
    this.apply(changes.filter(c => c.op === 'set' && c.oldValue !== c.newValue));
  }

  private set(path: string, oldValue: any, newValue: any): ChangeEntry {
    return { op: 'set', id: joinId(this.resourceId!, path), timestamp: Date.now(), oldValue, newValue };
  }

  private insert(path: string, index: number, value: any): ChangeEntry {
    return { op: 'array_insert', id: joinId(this.resourceId!, path), timestamp: Date.now(), index, value };
  }

  private apply(changes: ChangeEntry[]) {
    if (!changes.length || this.disabled || !this.resourceId) {
      return;
    }
    const change: ChangeEntry =
      changes.length === 1 ? changes[0] : { op: 'bundle', id: '', timestamp: Date.now(), changes };
    this.changes.appendChanges(change).then(() => this.cdr.markForCheck());
  }
}
