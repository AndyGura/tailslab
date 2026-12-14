import { ChangeDetectionStrategy, Component, inject, Input, SimpleChanges } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { debounceTime, filter } from 'rxjs';
import { ChangeEntry, ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { LinkedFile } from '../../../../../services/api/api-types';
import { isIdWithin, joinId, pathToId } from '../../../../../utils/join-id';
import { BlockData } from '../../../types';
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

// the linked file of the track serializer holding the texture map (serializers/maps.py NFS2_TRACK_COL)
const COL_LINKED_FILE = 'nfs2_track_col';
// the group of `area_textures` (`TrkMapSerializer`): the image of each texture map entry
const TEXTURE_GROUP = 'texture_map';

// The bits of a texture map entry (TexturesMapExtraDataRecord, resources/eac/maps/nfs_common.py) the panel switches:
// of `flags` those nfs2sen.exe's BWorld_AddTrackPolys 0x436ba0 draws a polygon by, but `animated` (it takes the
// entry's frames and delay); the `alignment` bits BWorld_SetupTextureOrders 0x4356e0 orients the texture by
const ENTRY_BITS: { field: 'flags' | 'alignment'; bit: string; label: string }[] = [
  { field: 'flags', bit: 'double_sided', label: 'Two-sided' },
  { field: 'flags', bit: 'cull_mode_0', label: 'Cull mode 0' },
  { field: 'flags', bit: 'color_keyed', label: 'Colour keyed' },
  { field: 'alignment', bit: 'mirror_u', label: 'Mirror U' },
  { field: 'alignment', bit: 'mirror_v', label: 'Mirror V' },
  { field: 'alignment', bit: 'rotate_90', label: 'Turn 90°' },
  { field: 'alignment', bit: 'rotate_180', label: 'Turn 180°' },
  { field: 'alignment', bit: 'rotate_270', label: 'Turn 270°' },
];

// The corners k0..k3 of a texture in image space (u right, v down), as nfs2sen.exe's track renderer takes them
const TEXTURE_CORNER_UVS: [number, number][] = [
  [0, 0],
  [1, 0],
  [1, 1],
  [0, 1],
];

// The order of a texture's corners on the polygon slots by a texture map entry's `alignment` (serializers/maps.py
// `nfs2_texture_corner_order`, BWorld_SetupTextureOrders 0x4356e0): slot o[k] gets corner k; mirrored (`mirror_u`, else
// `mirror_v`), then turned (`rotate_90`, else `rotate_180`, else `rotate_270`)
export function nfs2TextureCornerOrder(alignment: BlockData): number[] {
  let o = [0, 1, 2, 3];
  if (alignment['mirror_u']) {
    o = [o[1], o[0], o[3], o[2]];
  } else if (alignment['mirror_v']) {
    o = [o[3], o[2], o[1], o[0]];
  }
  if (alignment['rotate_90']) {
    o = o[1] >= o[0] ? [o[1], o[2], o[3], o[0]] : [o[3], o[0], o[1], o[2]];
  } else if (alignment['rotate_180']) {
    o = [o[2], o[3], o[0], o[1]];
  } else if (alignment['rotate_270']) {
    o = o[0] <= o[1] ? [o[3], o[0], o[1], o[2]] : [o[1], o[2], o[3], o[0]];
  }
  return o;
}

// The texture coordinates (shares of the texture, v down) of a TRK polygon's vertices 0..3 by its texture map entry's
// `alignment`, as the export maps them (`nfs2_texture_uvs`): vertex j is slot j ^ 1 (BWorld_AddTrackPolys 0x436ba0)
export function nfs2TextureUvs(alignment: BlockData): [number, number][] {
  const order = nfs2TextureCornerOrder(alignment);
  return [0, 1, 2, 3].map(j => TEXTURE_CORNER_UVS[order.indexOf(j ^ 1)]);
}

// What a texture map entry draws its image with: the orientation, an animation
function entryTraits(entry: BlockData): string[] {
  const alignment = entry['alignment'];
  const traits = [];
  if (alignment['mirror_u'] || alignment['mirror_v']) {
    traits.push('mirrored');
  }
  const turn = alignment['rotate_90'] ? 90 : alignment['rotate_180'] ? 180 : alignment['rotate_270'] ? 270 : 0;
  if (turn) {
    traits.push(`turned ${turn}°`);
  }
  if (entry['flags']['animated']) {
    traits.push(`animated, ${entry['animation_frames']} frames`);
  }
  return traits;
}

/**
 * Properties of the selected terrain polygons of an NFS2 / NFS2 SE track (`TrkMap` kind `terrain_polygon`: the
 * polygons of the blocks' sets, their handles' `data_path` their record), the track viewer's selection panel: their
 * texture, an entry of the COL file's texture map (`texture`), picked by its image (`area_textures` group
 * 'texture_map'), one change of the TRK for all of them; the bits of their entries (drawing flags, orientation: the
 * COL's records, read with `retrieveValue`, changed by their ids), which every polygon and prop drawn with an entry
 * shares; the texture of one polygon with its corners where the entry's orientation puts them (the game has no
 * texture coordinates)
 */
@Component({
  selector: 'app-nfs2-polygon-properties',
  templateUrl: './nfs2-polygon-properties.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PolygonPropertiesPanelComponent, TrackTexturePickerComponent],
})
export class Nfs2PolygonPropertiesComponent extends TrackPolygonPropertiesBase {
  // the track's linked files as picked (the COL read), the backend's when not given
  @Input() linkedFiles?: LinkedFile[];

  info: string[] = [];
  flags: PolygonFlag[] = [];
  texture: TextureImage | null = null;
  uvs: PolygonUv[] = [];
  textureValue: number | null = null;
  choices: TrackTextureChoice[] = [];
  // the COL file, its textures_map extrablock and records (null until read, or without a COL)
  colId: string | null = null;
  private textureMapIndex: number | null = null;
  entries: BlockData[] | null = null;

  private readonly changeService = inject(ChangesService);
  private readonly mainService = inject(MainService);
  // the latest COL lookup: an older one finishing last is dropped
  private colToken = 0;
  // the COL's path read, to read it again after another pick
  private colPath: string | null | undefined = undefined;

  constructor() {
    super();
    // undo / redo, an edit of the COL in its tab: its records read again
    this.changeService.change$
      .pipe(
        filter(id => !!this.colId && isIdWithin(id, this.colId)),
        debounceTime(50),
        takeUntilDestroyed(),
      )
      .subscribe(() => this.loadEntries());
  }

  override ngOnChanges(changes: SimpleChanges): void {
    super.ngOnChanges(changes);
    const picked = this.linkedFiles?.find(x => x.key === COL_LINKED_FILE)?.path;
    if (changes['resourceId'] || (changes['linkedFiles'] && picked !== this.colPath)) {
      this.findCol();
    }
  }

  setTexture(tex: number) {
    this.setPolygonValues('texture', () => tex);
  }

  // The bit `key` ("<field>/<bit>") of the selected polygons' texture map entries, one change of the COL
  setFlag(key: string, on: boolean) {
    const [field, bit] = key.split('/');
    const colId = this.colId;
    if (!colId || this.textureMapIndex === null) {
      return;
    }
    this.apply(
      this.selectedEntries().map((tex): ChangeEntry => ({
        op: 'set',
        id: joinId(colId, 'extrablocks', this.textureMapIndex!, 'data_records', 'data', tex, field, bit),
        timestamp: Date.now(),
        oldValue: !!this.entries![tex][field][bit],
        newValue: on,
      })),
    );
  }

  protected override refresh() {
    this.textureValue = this.common(p => p.texture);
    this.choices = this.textureChoices(TEXTURE_GROUP, tex => this.entryLabel(tex));
    const entries = this.selectedEntries();
    this.flags = entries.length
      ? ENTRY_BITS.map(({ field, bit, label }) => {
          const values = entries.map(tex => !!this.entries![tex][field][bit]);
          return {
            key: `${field}/${bit}`,
            label,
            description:
              `${this.bitDescription(field, bit)}. A bit of the texture map entry: every polygon and prop drawn ` +
              'with the entry has it',
            state: values.every(v => v === values[0]) ? values[0] : null,
          };
        })
      : [];
    const single = this.single?.data;
    const entry = single ? this.entries?.[single.texture] : null;
    this.texture = single ? this.textureImage(this.textureImageUrl(TEXTURE_GROUP, single.texture)) : null;
    const texture = this.texture;
    this.uvs =
      texture && entry
        ? nfs2TextureUvs(entry['alignment']).map(([u, v]) => ({
            u: u * texture.width,
            v: v * texture.height,
            editable: false,
          }))
        : [];
    this.info = this.polygonInfo();
  }

  // The texture map entries of the selected polygons the COL has, each once
  private selectedEntries(): number[] {
    return [...new Set(this.selected.map(p => p.data.texture as number))].filter(tex => !!this.entries?.[tex]);
  }

  // A texture map entry as a choice of the picker: its number, its image's name, how it draws it
  private entryLabel(tex: number): string {
    const entry = this.entries?.[tex];
    const traits = entry ? entryTraits(entry) : [];
    return `Entry ${tex}: ${this.textures[TEXTURE_GROUP]?.[tex] ?? 'no image'}${traits.length ? ` (${traits.join(', ')})` : ''}`;
  }

  // The description of a bit of the entries' `flags` / `alignment` (the TRK schema's `linked_schemas`)
  private bitDescription(field: string, bit: string): string {
    const fields = this.resourceSchema?.['linked_schemas']?.['col_texture']?.fields || [];
    const schema = fields.find((f: any) => f.name === field)?.schema;
    const description: string = schema?.sub_byte_schema?.find((x: any) => x.alias === bit)?.description || bit;
    return description.replace(/\.$/, '');
  }

  // the polygon (its level of detail) and its entry; the counts of several
  private polygonInfo(): string[] {
    const single = this.single;
    if (single) {
      const tex: number = single.data.texture;
      const entry = this.entries?.[tex];
      const traits = entry ? entryTraits(entry) : [];
      return [
        single.handle.label,
        entry || !this.entries
          ? `Texture map entry ${tex}${traits.length ? `: ${traits.join(', ')}` : ''}`
          : `Texture map entry ${tex}: past the COL's ${this.entries.length} entries`,
      ];
    }
    const blocks = new Set(this.selected.map(p => p.handle.id.split('/')[0]));
    const textures = [...new Set(this.selected.map(p => p.data.texture as number))].sort((a, b) => a - b);
    return [
      `${this.selected.length} polygons of ${blocks.size} ${blocks.size === 1 ? 'block' : 'blocks'}`,
      textures.length <= 6
        ? `Texture map ${textures.length === 1 ? 'entry' : 'entries'} ${textures.join(', ')}`
        : `${textures.length} texture map entries`,
    ];
  }

  // The COL file the track reads (its linked file: as picked, else as the backend reads it) and its texture map
  private async findCol() {
    const resourceId = this.resourceId;
    if (!resourceId) {
      return;
    }
    const token = ++this.colToken;
    const stale = () => token !== this.colToken || resourceId !== this.resourceId;
    this.colId = null;
    this.textureMapIndex = null;
    this.entries = null;
    try {
      const files = this.linkedFiles?.length ? this.linkedFiles : await this.mainService.api.linkedFiles(resourceId);
      const path = files.find(x => x.key === COL_LINKED_FILE)?.path ?? null;
      if (stale()) {
        return;
      }
      this.colPath = this.linkedFiles?.length ? path : undefined;
      if (!path) {
        return;
      }
      const colId = pathToId(path);
      const count: number = await this.mainService.api.retrieveValue(joinId(colId, 'num_extrablocks'));
      for (let e = 0; e < count && !stale(); e++) {
        if ((await this.mainService.api.retrieveValue(joinId(colId, 'extrablocks', e, 'type'))) === 'textures_map') {
          if (!stale()) {
            this.colId = colId;
            this.textureMapIndex = e;
            await this.loadEntries();
          }
          return;
        }
      }
    } catch (err) {
      console.warn('Could not read the texture map of the track', err);
    }
  }

  // The records of the COL's texture map
  private async loadEntries() {
    const colId = this.colId;
    if (!colId || this.textureMapIndex === null) {
      return;
    }
    const token = this.colToken;
    try {
      const entries = await this.mainService.api.retrieveValue(
        joinId(colId, 'extrablocks', this.textureMapIndex, 'data_records', 'data'),
      );
      if (token !== this.colToken || colId !== this.colId) {
        return;
      }
      this.entries = entries || [];
    } catch (err) {
      console.warn('Could not read the texture map of the track', err);
      this.entries = null;
    }
    this.refresh();
    this.cdr.markForCheck();
  }
}
