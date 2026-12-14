import { ChangeDetectionStrategy, Component } from '@angular/core';
import { ChangeEntry } from '../../../../../services/changes.service';
import {
  PolygonFlag,
  PolygonUv,
  TextureImage,
} from '../../../common/model-editor/polygon-properties/polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';
import { TrackPolygonPropertiesBase } from '../track-polygon-properties';
import {
  TrackTextureChoice,
  TrackTexturePickerComponent,
} from '../track-texture-picker/track-texture-picker.component';

// `FrdPolygonRecord.flags` bits nfs3.exe draws by (0x41b300, 0x41b640); 0x20 / 0x40 (not known) stay in the fields
const ANIMATED = 0x04;
const NFS3_POLYGON_FLAGS: { key: string; bit: number; label: string; description: string }[] = [
  {
    key: 'two_sided',
    bit: 0x10,
    label: 'Two-sided',
    description: 'Drawn from both sides: nfs3.exe skips the back face test (flags 0x10)',
  },
  {
    key: 'animated',
    bit: ANIMATED,
    label: 'Animated',
    description:
      'Draws the texture_blocks entries from tex_flags on in turn (flags 0x04), its animation: the low 3 bits the ' +
      'number of frames, the others the sim ticks per frame (64 a second). Switched on, tex_flags is set to the ' +
      "polygon's entry, as in every track",
  },
  { key: 'no_fog', bit: 0x01, label: 'No fog', description: 'Not fogged (flags 0x01; no track sets it)' },
];

// decimals of the texture coordinates in texels: `texture_blocks` holds 0..1 floats (more for a repeated texture)
const UV_DECIMALS = 2;

const roundUv = (texels: number): number => Math.round(texels * 10 ** UV_DECIMALS) / 10 ** UV_DECIMALS;

// The polygons of an NFS3 track (`FrdMap`) of every kind (terrain, lanes, block objects, extra objects)
function trackPolygons(data: any): any[] {
  const list = (polygons: any) => (Array.isArray(polygons) ? polygons : []);
  const polygons: any[] = [];
  for (const block of data?.polygon_blocks || []) {
    for (const chunk of block.polygons || []) {
      polygons.push(...list(chunk.data?.data));
    }
    for (const chunk of block.polyobj || []) {
      for (const object of list(chunk.data?.data)) {
        polygons.push(...list(object.data?.data));
      }
    }
  }
  for (const chunk of data?.extraobject_blocks || []) {
    for (const xobj of chunk || []) {
      polygons.push(...list(xobj.polygons));
    }
  }
  return polygons;
}

/**
 * Properties of the selected terrain polygons of an NFS3 track (`FrdMap` kind `terrain_polygon`: the quads of a block's
 * terrain and block objects, their handles' `data_path` their `FrdPolygonRecord`), the track viewer's selection panel:
 * the `texture_blocks` entry they draw (`tex_id`, picked by its image of the track's QFS: `area_textures` group
 * 'texture_blocks'; an animated polygon's first frame `tex_flags` with it), the flags nfs3.exe draws by, and of one
 * polygon the texture coordinates of its entry (`corners`: UV k on vertex k, shares of the texture size, V from the
 * top), which every polygon of the entry shares. One change for all the selected polygons
 */
@Component({
  selector: 'app-nfs3-polygon-properties',
  templateUrl: './nfs3-polygon-properties.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PolygonPropertiesPanelComponent, TrackTexturePickerComponent],
})
export class Nfs3PolygonPropertiesComponent extends TrackPolygonPropertiesBase {
  readonly uvDecimals = UV_DECIMALS;

  info: string[] = [];
  textureId: number | null = null;
  choices: TrackTextureChoice[] = [];
  flags: PolygonFlag[] = [];
  texture: TextureImage | null = null;
  uvs: PolygonUv[] = [];
  uvHint = '';

  // the entry of every selected polygon; an animated one draws the entries from `tex_flags` on: its first frame too
  setTexture(entry: number) {
    this.apply(
      this.selected.flatMap(p => [
        this.set(`${p.path}/tex_id`, p.data.tex_id, entry),
        ...(p.data.flags & ANIMATED ? [this.set(`${p.path}/tex_flags`, p.data.tex_flags, entry)] : []),
      ]),
    );
  }

  setFlag(key: string, on: boolean) {
    const bit = NFS3_POLYGON_FLAGS.find(f => f.key === key)!.bit;
    this.apply(
      this.selected.flatMap(p => {
        const changes: ChangeEntry[] = [
          this.set(`${p.path}/flags`, p.data.flags, on ? p.data.flags | bit : p.data.flags & ~bit),
        ];
        if (bit === ANIMATED && on && !(p.data.flags & ANIMATED)) {
          // its frames from its own entry on
          changes.push(this.set(`${p.path}/tex_flags`, p.data.tex_flags, p.data.tex_id));
        }
        return changes;
      }),
    );
  }

  // corner `corner` of the one selected polygon's entry at texel (u, v): the coordinate which changed
  setUv(corner: number, u: number, v: number) {
    const entry = this.single?.data.tex_id;
    const corners = this.data?.texture_blocks?.[entry]?.corners;
    const shown = this.uvs[corner];
    if (!corners || !shown || !this.texture) {
      return;
    }
    const path = `texture_blocks/${entry}/corners`;
    const changes: ChangeEntry[] = [];
    if (u !== shown.u) {
      changes.push(this.set(`${path}/${2 * corner}`, corners[2 * corner], u / this.texture.width));
    }
    if (v !== shown.v) {
      changes.push(this.set(`${path}/${2 * corner + 1}`, corners[2 * corner + 1], v / this.texture.height));
    }
    this.apply(changes);
  }

  protected override refresh() {
    const entries: any[] = this.data?.texture_blocks || [];
    this.textureId = this.common(p => p.tex_id);
    this.choices = this.textureChoices('texture_blocks', id => this.entryLabel(entries, id));
    this.flags = NFS3_POLYGON_FLAGS.map(f => ({
      key: f.key,
      label: f.label,
      description: f.description,
      state: this.common(p => !!(p.flags & f.bit)),
    }));
    const single = this.single;
    const blocks = new Set(this.selected.map(p => p.handle.chunk));
    this.info = single
      ? [single.handle.label, ...this.animationInfo(single.data)]
      : [blocks.size === 1 ? `Block ${[...blocks][0]}` : `${blocks.size} blocks`];
    const entry = single?.data.tex_id;
    const corners: number[] | undefined = entries[entry]?.corners;
    this.texture = corners ? this.textureImage(this.textureImageUrl('texture_blocks', entry)) : null;
    if (!this.texture || !corners) {
      this.uvs = [];
      this.uvHint = '';
      return;
    }
    const users = trackPolygons(this.data).filter(p => p.tex_id === entry).length;
    this.uvs = [0, 1, 2, 3].map(k => ({
      u: roundUv(corners[2 * k] * this.texture!.width),
      v: roundUv(corners[2 * k + 1] * this.texture!.height),
      editable: true,
      shared: users > 1,
    }));
    this.uvHint =
      `Entry ${entry} of texture_blocks: UV k on the polygon's vertex k, shares of the texture size, V from the top. ` +
      (users > 1 ? `${users} polygons draw it: they change with it` : 'Only this polygon draws it');
  }

  // an entry by its image and the part of it its corners take
  private entryLabel(entries: any[], id: number): string {
    const corners: number[] = entries[id]?.corners || [];
    const range = (values: number[]) =>
      `${Math.round(Math.min(...values) * 100) / 100}..${Math.round(Math.max(...values) * 100) / 100}`;
    const image = this.textures['texture_blocks']?.[id]?.split('/').pop();
    return corners.length === 8
      ? `Entry ${id}: ${image} (u ${range(corners.filter((_, i) => i % 2 === 0))}, v ${range(corners.filter((_, i) => i % 2 === 1))})`
      : `Entry ${id}: ${image}`;
  }

  // the frames of an animated polygon (`animation`: frames, ticks per frame) and the entries they draw
  private animationInfo(polygon: any): string[] {
    if (!(polygon.flags & ANIMATED)) {
      return [];
    }
    const frames = polygon.animation & 7;
    const ticks = polygon.animation >> 3;
    return [
      `Animated: ${frames} frames of ${ticks} ticks, entries ${polygon.tex_flags}..${polygon.tex_flags + frames - 1}`,
    ];
  }
}
