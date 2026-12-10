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
import { debounceTime, filter, Subject, takeUntil } from 'rxjs';
import { MatTooltip } from '@angular/material/tooltip';
import { LinkedFile } from '../../../../../services/api/api-types';
import { ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { joinId } from '../../../../../utils/join-id';
import { BlockData, BlockSchema } from '../../../types';
import { NFS4_HEIGHTS_FILE } from '../nfs4-linked';
import { TrackLinkedData, trackLinkedData } from '../track-linked-data';
import { TrackLaneStripComponent } from '../track-lane-strip/track-lane-strip.component';

// Slices per block (`NFS4_SLICES_PER_BLOCK` of nfs4-track.ts, which shows this component: not imported from there)
const SLICES_PER_BLOCK = 8;

// The lanes of a slice, left to right: 6 and 7 either side of the centre (`Nfs4VRoadBlock.left_lane_width`)
const LANES = Array.from({ length: 14 }, (_, i) => i);

// A lane's bit in `lane_open_bits`: bit 15 - clamp(lane + 1, 0, 15) (nfs4.exe 0x41cc00)
function laneBit(lane: number): number {
  return 1 << (15 - Math.min(Math.max(lane + 1, 0), 15));
}

/**
 * The data of an NFS4 track's area (the selected slice, `Nfs4FrdMap`) in the track editor's sidebar, compact: the
 * slice of the virtual road (centre, road frame vectors, walls, lane widths and counts, links, side types per side, the
 * open lanes, its ceiling height of `heights.sim`, the linked file) and its block's header (position, bounds, slices,
 * neighbours, counts). Values as stored (file units, x 1.3 = metres); a value typed is one change; the field
 * descriptions of the block are the tooltips. Every field is also in the "Data" tab; the vertices, objects, lights and
 * sounds move in their edit modes
 */
@Component({
  selector: 'app-nfs4-track-area',
  templateUrl: './nfs4-track-area.component.html',
  styleUrls: ['./nfs4-track-area.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, TrackLaneStripComponent],
})
export class Nfs4TrackAreaComponent implements OnChanges, OnDestroy {
  @Input() resourceId?: string;
  @Input() resourceSchema?: BlockSchema;
  @Input() data?: BlockData;
  // the slice
  @Input() splineIndex = 0;
  @Input() disabled?: boolean;
  // the track's linked files as picked (heights.sim), the backend's when not given
  @Input() linkedFiles?: LinkedFile[];

  readonly lanes = LANES;
  // heights.sim, null while loading or without one
  heights: TrackLinkedData | null = null;

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly changes = inject(ChangesService);
  private readonly main = inject(MainService);
  private readonly destroyed$ = new Subject<void>();
  private heightsToken = 0;

  constructor() {
    // undo / redo, an edit in the viewport or the "Data" tab
    this.changes.change$.pipe(takeUntil(this.destroyed$)).subscribe(id => {
      if (this.resourceId && id.startsWith(this.resourceId)) {
        this.cdr.markForCheck();
      }
    });
    // heights.sim changed (here, undo / redo): read again
    this.changes.change$
      .pipe(
        takeUntil(this.destroyed$),
        filter(id => !!this.heights && id.startsWith(this.heights.id)),
        debounceTime(50),
      )
      .subscribe(() => this.loadHeights());
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['resourceId'] || changes['linkedFiles']) {
      this.loadHeights();
    }
  }

  private async loadHeights() {
    const token = ++this.heightsToken;
    try {
      const heights = this.resourceId
        ? await trackLinkedData(this.main, this.resourceId, this.linkedFiles, NFS4_HEIGHTS_FILE)
        : null;
      if (token === this.heightsToken) {
        this.heights = heights;
        this.cdr.markForCheck();
      }
    } catch (err) {
      console.warn('Could not read heights.sim', err);
    }
  }

  // the slice's ceiling height (heights.sim), null without the file or a value for the slice
  get ceiling(): number | null {
    return this.heights?.data?.heights?.[this.splineIndex] ?? null;
  }

  get heightsDescription(): string {
    return (
      "The slice's ceiling height of heights.sim: where the car is covered (a covered polygon or side type 2), a car " +
      'higher than the slice centre + it hits the plane of the reversed road normal there (nfs4.exe 0x4f5fd0); 10 ' +
      'for every slice without the file (0x439c10)'
    );
  }

  setCeiling(input: HTMLInputElement) {
    const value = parseFloat(input.value);
    const heights = this.heights;
    const oldValue = this.ceiling;
    if (heights && oldValue !== null && Number.isFinite(value) && value !== oldValue && !this.disabled) {
      heights.data.heights[this.splineIndex] = value;
      this.changes
        .appendChanges({
          op: 'set',
          id: joinId(heights.id, 'heights', this.splineIndex),
          timestamp: Date.now(),
          oldValue,
          newValue: value,
        })
        .then(() => this.cdr.markForCheck());
    }
    this.cdr.markForCheck();
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  get block(): number {
    return Math.floor(this.splineIndex / SLICES_PER_BLOCK);
  }

  get slice(): BlockData | null {
    return this.data?.['vroad']?.[this.splineIndex] ?? null;
  }

  get header(): BlockData | null {
    return this.data?.['blocks_headers']?.[this.block] ?? null;
  }

  get trackBlock(): BlockData | null {
    return this.data?.['blocks']?.[this.block] ?? null;
  }

  get slicePath(): string {
    return `vroad/${this.splineIndex}`;
  }

  get headerPath(): string {
    return `blocks_headers/${this.block}`;
  }

  // the block's counts, an information line
  get counts(): string {
    const h = this.header;
    const b = this.trackBlock;
    if (!h || !b) {
      return '';
    }
    const objects = [0, 1, 2, 3].reduce((sum, c) => sum + (b[`extra_objects_${c}`]?.object_headers?.length || 0), 0);
    return (
      `${h['num_vertices_high']} vertices (${h['num_vertices_obj']} of objects), ` +
      `${h['polygon_chunk_sizes'][4] + h['polygon_chunk_sizes'][5]} polygons, ${objects} extra objects, ` +
      `${b['lightsrc'].length} lights, ${b['soundsrc'].length} sounds`
    );
  }

  // the schema of a field of an entry of the array `array` of the block
  private entryFields(array: string): any[] | undefined {
    return this.resourceSchema?.fields?.find((f: any) => f.name === array)?.schema?.child_schema?.fields;
  }

  // The description of a field of a vroad record or a block header, the tooltip of its row
  description(array: 'vroad' | 'blocks_headers', field: string): string {
    return this.entryFields(array)?.find((f: any) => f.name === field)?.description || '';
  }

  rounded(value: number, decimals: number): number {
    return Math.round((value ?? 0) * 10 ** decimals) / 10 ** decimals;
  }

  readonly isLaneOpen = (lane: number): boolean => !!((this.slice?.['lane_open_bits'] ?? 0) & laneBit(lane));

  readonly laneTitle = (lane: number): string =>
    `Lane ${lane}` + (lane === 6 || lane === 7 ? ' (next to the centre)' : '');

  toggleLane(lane: number) {
    const bits = this.slice?.['lane_open_bits'] ?? 0;
    this.set(`${this.slicePath}/lane_open_bits`, (bits ^ laneBit(lane)) >>> 0);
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
  setNumber(path: string, input: HTMLInputElement) {
    const value = parseFloat(input.value);
    if (Number.isFinite(value)) {
      this.set(path, value);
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
}
