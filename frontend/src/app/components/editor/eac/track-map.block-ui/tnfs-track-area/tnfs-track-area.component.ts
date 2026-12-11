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
import { NgTemplateOutlet } from '@angular/common';
import { MatTooltip } from '@angular/material/tooltip';
import { ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { joinId } from '../../../../../utils/join-id';
import { BlockData, BlockSchema } from '../../../types';
import { TNFS_POINTS_PER_CHUNK } from '../tnfs-track';

const DEGREES = 180 / Math.PI;
const MPS_TO_KMH = 3.6;

// The shoulder surfaces with a meaning in the game's road surface table (`RoadSplinePoint.shoulder_surface_type`)
const SHOULDER_SURFACES: { [value: number]: string } = { 0: 'tarmac', 1: 'unpaved', 2: 'unpaved' };

// An angle the data keeps in radians, [0, 2pi): shown in degrees, signed (slope, slant) or not (heading)
function shownDegrees(radians: number, signed: boolean): number {
  let degrees = (radians ?? 0) * DEGREES;
  if (signed && degrees > 180) {
    degrees -= 360;
  }
  return Math.round(degrees * 100) / 100;
}

// A texture id's group in the track's area textures (`area_textures`): the strips' and the fence's ids
export type TnfsTextureGroup = 'terrain' | 'fence';

/**
 * The data of a TNFS track's area (the selected road point, `TriMap`) in the track editor's sidebar, compact: the road
 * point (position, heading, slope, slant, verges, barriers, shoulders and collision fences per side, lanes, item
 * mode, police spot, side normal), its terrain chunk (fence, the strips' textures across the road, each id with a
 * thumbnail of its image: a click picks another texture by its image) and the chunk's AI speeds. A value typed is one
 * change; the field descriptions of the block are the tooltips. Every field is also in the "Data" tab; the terrain
 * vertices are moved in the "Terrain" edit mode. PC, PlayStation and Skyline Memorial tracks alike (the images of
 * their own files, `area_textures`)
 */
@Component({
  selector: 'app-tnfs-track-area',
  templateUrl: './tnfs-track-area.component.html',
  styleUrls: ['./tnfs-track-area.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, NgTemplateOutlet],
})
export class TnfsTrackAreaComponent implements OnChanges, OnDestroy {
  @Input() resourceId?: string;
  @Input() resourceSchema?: BlockSchema;
  @Input() data?: BlockData;
  // the road point
  @Input() splineIndex = 0;
  @Input() disabled?: boolean;
  // the URL of an image of the track's textures (`area_textures` paths), null before they are exported
  @Input() textureUrl?: ((path: string) => string) | null;

  // the images of the texture ids by group (`area_textures`), the texture id whose picker is open
  textures: { [group: string]: { [textureId: string]: string } } = {};
  picker: { group: TnfsTextureGroup; path: string } | null = null;

  readonly shoulderValues = Array.from({ length: 16 }, (_, i) => i);
  itemModes: string[] = [];
  policeChances: string[] = [];

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly changes = inject(ChangesService);
  private readonly main = inject(MainService);
  private readonly destroyed$ = new Subject<void>();

  constructor() {
    // undo / redo, an edit in the viewport or the "Data" tab
    this.changes.change$.pipe(takeUntil(this.destroyed$)).subscribe(id => {
      if (this.resourceId && id.startsWith(this.resourceId)) {
        this.cdr.markForCheck();
      }
    });
  }

  ngOnChanges(changes: SimpleChanges): void {
    if ((changes['resourceId'] || changes['textureUrl']) && this.resourceId) {
      this.loadTextures(this.resourceId);
    }
    if (changes['resourceSchema']) {
      this.itemModes = (this.fieldSchema('road_spline', 'item_mode')?.enum_names || []).map(
        ([, name]: [number, string]) => name,
      );
      this.policeChances =
        this.fieldSchema('road_spline', 'police_spot')?.sub_byte_schema?.find((f: any) => f.alias === 'chance')
          ?.details || [];
    }
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  // The images of the track's texture ids, again when its textures are exported again (another texture set picked, an
  // image edited)
  private async loadTextures(resourceId: string) {
    try {
      const textures = await this.main.api.areaTextures(resourceId);
      if (resourceId === this.resourceId) {
        this.textures = textures || {};
      }
    } catch (err) {
      console.warn('Could not get the textures of the track', err);
      this.textures = {};
    }
    this.cdr.markForCheck();
  }

  // the thumbnail of a texture id, null without an image
  thumbnail(group: TnfsTextureGroup, textureId: number): string | null {
    const path = this.textures[group]?.[textureId];
    return path && this.textureUrl ? this.textureUrl(path) : null;
  }

  // the texture ids of a group with an image, the picker's choices
  textureChoices(group: TnfsTextureGroup): number[] {
    return Object.keys(this.textures[group] || {})
      .map(x => +x)
      .sort((a, b) => a - b);
  }

  togglePicker(group: TnfsTextureGroup, path: string) {
    this.picker = this.picker?.path === path ? null : { group, path };
  }

  // A texture picked by its image: the id set, the picker closed
  pick(textureId: number) {
    if (this.picker) {
      this.set(this.picker.path, textureId);
      this.picker = null;
    }
  }

  get chunk(): number {
    return Math.floor(this.splineIndex / TNFS_POINTS_PER_CHUNK);
  }

  get point(): BlockData | null {
    return this.data?.['road_spline']?.[this.splineIndex] ?? null;
  }

  get terrain(): BlockData | null {
    return this.data?.['terrain']?.[this.chunk] ?? null;
  }

  get ai(): BlockData | null {
    return this.data?.['ai_info']?.[this.chunk] ?? null;
  }

  // the paths of the area's data in the block
  get pointPath(): string {
    return `road_spline/${this.splineIndex}`;
  }

  get terrainPath(): string {
    return `terrain/${this.chunk}`;
  }

  get aiPath(): string {
    return `ai_info/${this.chunk}`;
  }

  // the item mode as stored, listed with the named ones when it has no name
  get itemModeOptions(): string[] {
    const mode = this.point?.['item_mode'];
    return mode != null && !this.itemModes.includes(mode) ? [...this.itemModes, mode] : this.itemModes;
  }

  // the schema of a field of an entry of the array `array` of the block
  private fieldSchema(array: string, field: string): any {
    return this.arrayEntryFields(array)?.find((f: any) => f.name === field)?.schema;
  }

  private arrayEntryFields(array: string): any[] | undefined {
    return this.resourceSchema?.fields?.find((f: any) => f.name === array)?.schema?.child_schema?.fields;
  }

  // The description of a field (`sub`: of a sub-byte field of it), the tooltip of its row
  description(array: string, field: string, sub?: string): string {
    const entry = this.arrayEntryFields(array)?.find((f: any) => f.name === field);
    if (sub) {
      return entry?.schema?.sub_byte_schema?.find((f: any) => f.alias === sub)?.description || '';
    }
    return entry?.description || '';
  }

  degrees(radians: number, signed: boolean): number {
    return shownDegrees(radians, signed);
  }

  // shown with `decimals` decimals at most (the input keeps them as typed until the next change)
  rounded(value: number, decimals: number): number {
    return Math.round((value ?? 0) * 10 ** decimals) / 10 ** decimals;
  }

  kmh(mps: number): string {
    return `${Math.round((mps ?? 0) * MPS_TO_KMH)} km/h`;
  }

  shoulderLabel(value: number): string {
    return SHOULDER_SURFACES[value] ? `${value}: ${SHOULDER_SURFACES[value]}` : `${value}`;
  }

  // The value at `path` (relative to the block) set, one undoable change
  set(path: string, newValue: any) {
    const oldValue = path.split('/').reduce((d: any, key) => d?.[key], this.data);
    if (oldValue === newValue || this.disabled || !this.resourceId) {
      return;
    }
    this.changes
      .appendChanges({ op: 'set', id: joinId(this.resourceId, path), timestamp: Date.now(), oldValue, newValue })
      .then(() => this.cdr.markForCheck());
  }

  // A number typed: set, or the stored one shown again when it is no number
  setNumber(path: string, input: HTMLInputElement, scale = 1) {
    const value = parseFloat(input.value);
    if (Number.isFinite(value)) {
      this.set(path, value * scale);
    }
    this.cdr.markForCheck();
  }

  setInteger(path: string, input: HTMLInputElement) {
    const value = Math.round(parseFloat(input.value));
    if (Number.isFinite(value)) {
      this.set(path, value);
    }
    this.cdr.markForCheck();
  }

  // An angle typed in degrees, kept in radians in [0, 2pi)
  setDegrees(path: string, input: HTMLInputElement) {
    const value = parseFloat(input.value);
    if (Number.isFinite(value)) {
      const radians = ((((value / DEGREES) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI)) as number;
      this.set(path, radians);
    }
    this.cdr.markForCheck();
  }
}
