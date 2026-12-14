import { ChangeDetectionStrategy, Component } from '@angular/core';
import { MatTooltip } from '@angular/material/tooltip';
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

// `Nfs4Polygon.tex_flags` bits switched by the panel (nfs4.exe 0x434690, 0x434c20); rotation and tiling have selects
const NFS4_POLYGON_FLAGS: { key: string; label: string; description: string }[] = [
  { key: 'two_sided', label: 'Two-sided', description: 'Drawn from both sides: no back face test (nfs4.exe 0x434690)' },
  { key: 'mirror_u', label: 'Mirror U', description: 'Mirrors the texture horizontally (the UV table entry)' },
  { key: 'flip_v', label: 'Flip V', description: 'Flips the texture vertically (the UV table entry)' },
  {
    key: 'scrolling',
    label: 'Scrolling',
    description:
      'With anim_flags not 0: the texture scrolls along v with time (wrapped) instead of playing anim_flags frames',
  },
  { key: 'no_fog', label: 'No fog', description: 'Drawn without fog (render flag 8; set on no polygon of the tracks)' },
];

// `tex_flags.rotation`: UV table pair i is texture corner (i + rotation) % 4
export const NFS4_ROTATIONS = [
  { value: 0, label: 'None' },
  { value: 1, label: '1/4 turn' },
  { value: 2, label: '1/2 turn' },
  { value: 3, label: '3/4 turn' },
];

// `tex_flags.uv_tiling` and the u, v repeats of the texture (serializers/maps.py `NFS4_UV_TILING`)
export const NFS4_UV_TILINGS: { value: string; label: string; repeat: [number, number] }[] = [
  { value: 'none', label: 'None', repeat: [1, 1] },
  { value: 'u2', label: 'U x 2', repeat: [2, 1] },
  { value: 'v2', label: 'V x 2', repeat: [1, 2] },
  { value: 'u4', label: 'U x 4', repeat: [4, 1] },
  { value: 'v4', label: 'V x 4', repeat: [1, 4] },
  { value: 'clamped', label: 'Clamped (0..0.99)', repeat: [1, 1] },
  { value: 'u2_', label: 'U x 2 (6)', repeat: [2, 1] },
  { value: 'v2_', label: 'V x 2 (7)', repeat: [1, 2] },
];

// The texture coordinates of the 4 vertices of an NFS4 polygon (shares of the texture, V down) by its `tex_flags`, as
// nfs4.exe's UV table 0x5aef6c gives them without its insets (serializers/maps.py `nfs4_polygon_uvs`): pair i of the
// entry is texture corner (i + rotation) % 4 of (0, 0), (1, 0), (1, 1), (0, 1), mirrored, flipped, repeated; the pairs go
// to the vertices 1, 0, 3, 2
export function nfs4PolygonUvs(flags: any): [number, number][] {
  const corners = [
    [0, 0],
    [1, 0],
    [1, 1],
    [0, 1],
  ];
  const [repeatU, repeatV] = NFS4_UV_TILINGS.find(t => t.value === flags.uv_tiling)?.repeat ?? [1, 1];
  const entry = [0, 1, 2, 3].map((i): [number, number] => {
    const [u, v] = corners[(i + flags.rotation) % 4];
    return [(flags.mirror_u ? 1 - u : u) * repeatU, (flags.flip_v ? 1 - v : v) * repeatV];
  });
  return [entry[1], entry[0], entry[3], entry[2]];
}

/**
 * Properties of the selected terrain polygons of an NFS4 track (`Nfs4FrdMap` kind `terrain_polygon`: the quads of a
 * block's terrain and block objects, their handles' `data_path` their `Nfs4Polygon`), the track viewer's selection
 * panel: their texture slot (`texture`, picked by its image of the track's QFS: `area_textures` group 'texture'), the
 * `tex_flags` nfs4.exe draws by (the sides, the texture's turn, mirror, flip, tiling, scrolling, fog) and of one polygon
 * where the UV table puts the texture's corners (no texture coordinates are stored). One change for all the selected
 * polygons
 */
@Component({
  selector: 'app-nfs4-polygon-properties',
  templateUrl: './nfs4-polygon-properties.component.html',
  styleUrls: ['./nfs4-polygon-properties.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, PolygonPropertiesPanelComponent, TrackTexturePickerComponent],
})
export class Nfs4PolygonPropertiesComponent extends TrackPolygonPropertiesBase {
  readonly rotations = NFS4_ROTATIONS;
  readonly tilings = NFS4_UV_TILINGS;

  info: string[] = [];
  slot: number | null = null;
  choices: TrackTextureChoice[] = [];
  flags: PolygonFlag[] = [];
  rotation: number | null = null;
  tiling: string | null = null;
  texture: TextureImage | null = null;
  uvs: PolygonUv[] = [];

  setTexture(slot: number) {
    this.setPolygonValues('texture', () => slot);
  }

  setFlag(key: string, on: boolean) {
    this.setPolygonValues(`tex_flags/${key}`, () => on);
  }

  setRotation(rotation: number) {
    this.setPolygonValues('tex_flags/rotation', () => rotation);
  }

  setTiling(tiling: string) {
    this.setPolygonValues('tex_flags/uv_tiling', () => tiling);
  }

  protected override refresh() {
    this.slot = this.common(p => p.texture);
    this.choices = this.textureChoices('texture', slot => `Slot ${slot}: ${this.textures['texture']?.[slot]}`);
    this.flags = NFS4_POLYGON_FLAGS.map(f => ({
      key: f.key,
      label: f.label,
      description: f.description,
      state: this.common(p => !!p.tex_flags[f.key]),
    }));
    this.rotation = this.common(p => p.tex_flags.rotation);
    this.tiling = this.common(p => p.tex_flags.uv_tiling);
    const single = this.single;
    const blocks = new Set(this.selected.map(p => p.handle.chunk));
    this.info = single
      ? [single.handle.label, ...this.animationInfo(single.data)]
      : [blocks.size === 1 ? `Block ${[...blocks][0]}` : `${blocks.size} blocks`];
    this.texture = single ? this.textureImage(this.textureImageUrl('texture', single.data.texture)) : null;
    this.uvs = this.texture
      ? nfs4PolygonUvs(single!.data.tex_flags).map(([u, v]) => ({
          u: u * this.texture!.width,
          v: v * this.texture!.height,
          editable: false,
        }))
      : [];
  }

  // `anim_flags`: frames of ticks (64 a second) from the slot on, or the texture scrolling
  private animationInfo(polygon: any): string[] {
    const frames = polygon.anim_flags & 7;
    const ticks = polygon.anim_flags >> 3;
    if (!polygon.anim_flags) {
      return [];
    }
    return polygon.tex_flags.scrolling
      ? ['Scrolling along v']
      : [`Animated: ${frames} frames of ${ticks} ticks, slots ${polygon.texture}..${polygon.texture + frames - 1}`];
  }
}
