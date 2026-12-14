import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import { MatTooltip } from '@angular/material/tooltip';
import {
  PolygonFlag,
  PolygonPropertiesBase,
  PolygonUv,
  TextureImage,
} from '../../../common/model-editor/polygon-properties/polygon-properties';
import { PolygonPropertiesPanelComponent } from '../../../common/model-editor/polygon-properties/polygon-properties-panel.component';
import { frameTextureName } from '../../../../../../nfs-three-lib/nfs2-car-mesh-controller';

// `mapping` flags the panel switches (GeoPolygon in resources/eac/geometries/nfs2.py); `uv_flip` and `is_triangle` stay
// in the fields: the renderer does not read the first, the second is the polygon's shape
const MAPPING_FLAGS: { flag: string; label: string; description: string }[] = [
  { flag: 'double_sided', label: 'Two-sided', description: 'Drawn from both sides' },
  {
    flag: 'flip_normal',
    label: 'Flipped',
    description: 'Vertices taken in reverse order: the other side is the front',
  },
  {
    flag: 'color_keyed',
    label: 'Colour key',
    description: 'Drawn with transparent texels: set on the polygons whose textures have transparent pixels',
  },
];

// animation frames of a texture (`num_frames`, 3 bits, 0 means 1)
const MAX_FRAMES = 7;

// where the export maps the corners of a polygon on its texture (`GeoGeometrySerializer`), shares of its size from the
// top left; GEO files have no texture coordinates
function geoCornerUvs(mapping: any): [number, number][] {
  if (mapping.is_triangle) {
    return mapping.uv_flip
      ? [
          [0, 0],
          [1, 0],
          [1, 1],
        ]
      : [
          [0, 1],
          [1, 1],
          [1, 0],
        ];
  }
  return mapping.uv_flip
    ? [
        [0, 1],
        [1, 1],
        [1, 0],
        [0, 0],
      ]
    : [
        [0, 0],
        [1, 0],
        [1, 1],
        [0, 1],
      ];
}

function geoPartLod(part: number): string {
  return part < 20 ? 'high poly' : part < 23 ? 'medium poly' : part < 26 ? 'low poly' : 'reserved';
}

/**
 * Properties of the selected polygons of an NFS2 GEO model (cars, props), the model editor's selection panel: the
 * texture of the QFS next to the model, its animation frames, the `mapping` flags the game draws by, the texture
 * with the corners where the export maps them. Several polygons are edited at once (one change), of any parts
 */
@Component({
  selector: 'app-geo-polygon-properties',
  templateUrl: './geo-polygon-properties.component.html',
  styleUrls: ['./geo-polygon-properties.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, PolygonPropertiesPanelComponent],
})
export class GeoPolygonPropertiesComponent extends PolygonPropertiesBase {
  // the image names of the QFS next to the model
  @Input() textureNames: string[] = [];

  readonly frameOptions = Array.from({ length: MAX_FRAMES }, (_, k) => k + 1);

  texture: TextureImage | null = null;
  info: string[] = [];
  flags: PolygonFlag[] = [];
  uvs: PolygonUv[] = [];
  textureName: string | null = null;
  frames: number | null = null;

  // the texture names of the select: the exported ones and a current one the export lacks
  get textureOptions(): string[] {
    const current = this.textureName;
    return current && !this.textureNames.includes(current) ? [current, ...this.textureNames] : this.textureNames;
  }

  setTexture(name: string) {
    this.setPolygonValues('texture_name', () => name);
  }

  setFrames(frames: number) {
    // 0 and 1 both mean one frame: a polygon keeps the one it has
    this.setPolygonValues('mapping/num_frames', p =>
      (p.mapping.num_frames || 1) === frames ? p.mapping.num_frames : frames === 1 ? 0 : frames,
    );
  }

  setFlag(flag: string, on: boolean) {
    this.setPolygonValues(`mapping/${flag}`, () => on);
  }

  protected override refresh() {
    this.textureName = this.common(p => p.texture_name);
    this.frames = this.common(p => p.mapping.num_frames || 1);
    this.flags = MAPPING_FLAGS.map(f => ({
      key: f.flag,
      label: f.label,
      description: f.description,
      state: this.common(p => !!p.mapping[f.flag]),
    }));
    this.info = this.polygonInfo();
    const single = this.single?.data;
    const name = single?.texture_name;
    this.texture =
      name && this.texturesPath && this.textureNames.includes(name)
        ? this.textureImage(`${this.texturesPath}/${name}.png`)
        : null;
    this.uvs = this.texture
      ? geoCornerUvs(single.mapping).map(([u, v]) => ({
          u: u * this.texture!.width,
          v: v * this.texture!.height,
          editable: false,
        }))
      : [];
  }

  // the parts of the polygons, the shapes of several, the textures of one polygon's animation frames
  private polygonInfo(): string[] {
    const parts = [...new Set(this.selected.map(p => +p.path.split('/')[1]))].sort((a, b) => a - b);
    const info = [
      parts.length === 1
        ? `Part ${parts[0]}, ${geoPartLod(parts[0])}`
        : `Parts ${parts.map(p => `${p} (${geoPartLod(p)})`).join(', ')}`,
    ];
    const single = this.single?.data;
    if (!single) {
      info.push([...new Set(this.selected.map(p => (p.data.mapping.is_triangle ? 'Triangle' : 'Quad')))].join(', '));
    } else if ((single.mapping.num_frames || 1) > 1) {
      const names = Array.from({ length: single.mapping.num_frames }, (_, k) =>
        frameTextureName(single.texture_name, k),
      );
      info.push(`Frames ${names.join(', ')}`);
    }
    return info;
  }
}
