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
import { BlockData, BlockSchema, Resource } from '../../../types';
import { CompactFieldsComponent } from '../../../common/compact-fields/compact-fields.component';
import { dataPathResource } from '../../../common/spatial-edit/spatial-edit.types';
import { TrackLayout } from '../track-map-adapters';
import { TrackLinkedData, trackLinkedData } from '../track-linked-data';
import { TrackLaneStripComponent } from '../track-lane-strip/track-lane-strip.component';

// The racing lines of the track (serializers/geometries.py `NFS5_TRACK_RACING_LINE`, `_REVERSE`)
const RACING_LINE_FILES = ['nfs5_track_racing_line', 'nfs5_track_racing_line_reverse'];

// The AI's lanes 2..11 of a slice, left to right: 6 the first one left of the spline, 7 the first one right of it
// (`CrpSplineSlice.lane_bits`)
const LANES = Array.from({ length: 10 }, (_, i) => i + 2);

// A lane's bit in `lane_bits`: bit 22 - lane (Porsche.exe 0x40ea00)
function laneBit(lane: number): number {
  return 2 ** (22 - lane);
}

/**
 * The data of an NFS5 track's area (a road point of the race route, `CrpGeometry` "karT") in the track editor's
 * sidebar, compact: its slice of the road spline ("DmiS": centre, vectors, lanes, widths, the AI's lanes, its section)
 * and the racing lines' points at the slice (`racer/work/<track>0.lsp`, `<track>1.lsp`, the linked files). A value
 * typed is one change; the field descriptions are the tooltips. Every field of the CRP is also in the "Data" tab; the
 * slices, objects, lights, terrain, sound sources and racing lines move in their edit modes
 */
@Component({
  selector: 'app-nfs5-track-area',
  templateUrl: './nfs5-track-area.component.html',
  styleUrls: ['./nfs5-track-area.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, CompactFieldsComponent, TrackLaneStripComponent],
})
export class Nfs5TrackAreaComponent implements OnChanges, OnDestroy {
  @Input() resourceId?: string;
  @Input() resourceSchema?: BlockSchema;
  @Input() data?: BlockData;
  // the road point of the race route
  @Input() splineIndex = 0;
  @Input() disabled?: boolean;
  // the track's linked files as picked (the racing lines), the backend's when not given
  @Input() linkedFiles?: LinkedFile[];
  @Input() layout?: TrackLayout | null;

  readonly lanes = LANES;
  // the racing lines, forward and reversed, null while loading or without the file
  racingLines: (TrackLinkedData | null)[] = [null, null];
  sliceResource: Resource | null = null;

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly changes = inject(ChangesService);
  private readonly main = inject(MainService);
  private readonly destroyed$ = new Subject<void>();
  private linesToken = 0;

  constructor() {
    // undo / redo, an edit in the viewport or the "Data" tab
    this.changes.change$.pipe(takeUntil(this.destroyed$)).subscribe(id => {
      if (this.resourceId && id.startsWith(this.resourceId)) {
        this.updateSlice();
      }
    });
    // a racing line changed (here, in the "AI line" edit modes, undo / redo): read again
    this.changes.change$
      .pipe(
        takeUntil(this.destroyed$),
        filter(id => this.racingLines.some(line => !!line && id.startsWith(line.id))),
        debounceTime(50),
      )
      .subscribe(() => this.loadRacingLines());
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['resourceId'] || changes['linkedFiles']) {
      this.loadRacingLines();
    }
    this.updateSlice();
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  private async loadRacingLines() {
    const token = ++this.linesToken;
    try {
      const lines = this.resourceId
        ? await Promise.all(
            RACING_LINE_FILES.map(key => trackLinkedData(this.main, this.resourceId!, this.linkedFiles, key)),
          )
        : [null, null];
      if (token === this.linesToken) {
        this.racingLines = lines;
        this.cdr.markForCheck();
      }
    } catch (err) {
      console.warn('Could not read the racing lines', err);
    }
  }

  // the index of the "DmiS" common part
  private get splinePart(): number {
    return (this.data?.['common_parts'] || []).findIndex((x: any) => x?.data?.identifier === 'DmiS');
  }

  // the slice of the area's road point
  get sliceIndex(): number | null {
    return this.layout?.splinePoints[this.splineIndex]?.slice ?? null;
  }

  get slice(): BlockData | null {
    const part = this.splinePart;
    const index = this.sliceIndex;
    return part >= 0 && index !== null ? (this.data!['common_parts'][part].data.data[index] ?? null) : null;
  }

  get slicePath(): string {
    return `common_parts/${this.splinePart}/data/data/${this.sliceIndex}`;
  }

  // the area's chunk and the section of the slice: [first, last] slice
  get chunk(): number | null {
    return this.layout?.splinePoints[this.splineIndex]?.chunk ?? null;
  }

  get section(): { index: number; first: number; last: number } | null {
    const s = this.sliceIndex;
    const sections: [number, number][] = this.layout?.extra?.sections || [];
    const index = s === null ? -1 : sections.findIndex(([first, last]) => first <= s && s <= last);
    return index >= 0 ? { index, first: sections[index][0], last: sections[index][1] } : null;
  }

  // where the slice is: its road point, section and chunk
  get areaInfo(): string {
    const section = this.section;
    return [
      `Road point ${this.splineIndex} of the race route`,
      section ? `section ${section.index} (slices ${section.first}..${section.last})` : null,
      this.chunk !== null ? `chunk ${this.chunk}` : null,
    ]
      .filter(x => x)
      .join(', ');
  }

  private updateSlice() {
    this.sliceResource =
      this.resourceId && this.data && this.resourceSchema && this.slice
        ? dataPathResource(this.resourceId, this.data, this.resourceSchema, this.slicePath)
        : null;
    this.cdr.markForCheck();
  }

  // The description of a field of a slice, the tooltip of its row
  description(field: string): string {
    return this.sliceResource?.schema?.fields?.find((f: any) => f.name === field)?.description || '';
  }

  rounded(value: number, decimals: number): number {
    return Math.round((value ?? 0) * 10 ** decimals) / 10 ** decimals;
  }

  readonly isLaneOpen = (lane: number): boolean => !!((this.slice?.['lane_bits'] ?? 0) & laneBit(lane));

  readonly laneTitle = (lane: number): string =>
    lane <= 6 ? `Lane ${lane}, left of the spline` : `Lane ${lane}, right of the spline`;

  toggleLane(lane: number) {
    const bits = this.slice?.['lane_bits'] ?? 0;
    this.set(this.resourceId, this.data, `${this.slicePath}/lane_bits`, (bits ^ laneBit(lane)) >>> 0);
  }

  // The racing line's point at the slice, null without the file
  linePoint(k: number): { x: number; z: number } | null {
    const s = this.sliceIndex;
    return s !== null ? (this.racingLines[k]?.data?.points?.[s] ?? null) : null;
  }

  lineDescription(k: number): string {
    return (
      (k === 0 ? 'racer/work/<track>0.lsp, a forward race' : 'racer/work/<track>1.lsp, a reversed race') +
      ': the AI racers\' line point at the slice (x, z), moved in the "' +
      (k === 0 ? 'AI line' : 'AI line (reversed)') +
      '" edit mode'
    );
  }

  // How far right of the slice centre the racing line's point is, along the slice's right vector (metres)
  lineOffset(k: number): number | null {
    const p = this.linePoint(k);
    const v = this.slice;
    if (!p || !v) {
      return null;
    }
    const length = Math.hypot(v['right'].x, v['right'].z) || 1;
    return ((p.x - v['position'].x) * v['right'].x + (p.z - v['position'].z) * v['right'].z) / length;
  }

  setLinePoint(k: number, axis: 'x' | 'z', input: HTMLInputElement) {
    const line = this.racingLines[k];
    const value = parseFloat(input.value);
    if (line && this.sliceIndex !== null && Number.isFinite(value)) {
      this.set(line.id, line.data, `points/${this.sliceIndex}/${axis}`, value);
    }
    this.cdr.markForCheck();
  }

  // The value at `path` (relative to the resource `resourceId` of `data`) set, one undoable change
  private set(resourceId: string | undefined, data: BlockData | undefined, path: string, newValue: any) {
    const keys = path.split('/');
    const parent = keys.slice(0, -1).reduce((d: any, key) => d?.[key], data);
    const oldValue = parent?.[keys[keys.length - 1]];
    if (oldValue === newValue || this.disabled || !resourceId || !parent) {
      return;
    }
    if (resourceId !== this.resourceId) {
      // a linked file's data, read here: the change shows at once
      parent[keys[keys.length - 1]] = newValue;
    }
    this.changes
      .appendChanges({ op: 'set', id: joinId(resourceId, path), timestamp: Date.now(), oldValue, newValue })
      .then(() => this.cdr.markForCheck());
  }

  // A number typed: set, or the stored one shown again when it is no number
  setNumber(field: string, input: HTMLInputElement, integer = false) {
    const value = integer ? Math.round(parseFloat(input.value)) : parseFloat(input.value);
    if (Number.isFinite(value)) {
      this.set(this.resourceId, this.data, `${this.slicePath}/${field}`, value);
    }
    this.cdr.markForCheck();
  }
}
