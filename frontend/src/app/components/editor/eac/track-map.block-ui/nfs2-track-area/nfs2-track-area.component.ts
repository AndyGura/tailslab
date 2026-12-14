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
import { ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { isIdWithin, joinId, pathToId } from '../../../../../utils/join-id';
import { BlockData, BlockSchema, Resource } from '../../../types';
import { LinkedFile } from '../../../../../services/api/api-types';
import { CompactFieldsComponent } from '../../../common/compact-fields/compact-fields.component';
import { NFS2_SLICES_PER_BLOCK, nfs2Blocks } from '../nfs2-track';
import { TrackLaneStripComponent } from '../track-lane-strip/track-lane-strip.component';
import { fieldDescription, kmhText, roundedTo, setValueChange, typedNumber, valueAt } from '../track-area-values';

// the linked file of the track serializer holding the slices (serializers/maps.py NFS2_TRACK_COL), the AI files of
// the block (resources/eac/maps/nfs2.py NFS2_AI_SPEEDS, NFS2_AI_LANES)
const COL_LINKED_FILE = 'nfs2_track_col';
const AI_SPEEDS_LINKED_FILE = 'nfs2_ai_speeds';
const AI_LANES_LINKED_FILE = 'nfs2_ai_lanes';

// An AI file of the track: its id, the path of its records (the data of a packed file: "data/<field>"), its records,
// its file name
interface AiFile {
  id: string;
  path: string[];
  records: any[];
  name: string;
}

// The wall types of a slice side (the COL record's `flags` nibbles, nfs2sen.exe 0x458650): A, B, C the crash
// handler's sound sets (0x43fde0, the field's description)
const WALL_TYPES: { [value: number]: string } = {
  0: 'none',
  1: 'wall, sounds A',
  2: 'wall, sounds A, ceiling',
  3: 'wall, sounds B',
  4: 'wall, sounds A',
  5: 'wall, sounds C',
  6: 'tumble',
  7: 'throw up, sounds B',
};

// The lanes of a slice in `open_lanes`: -1 and 14 (just outside) and 0..13, left to right across the road (0..6 left
// of the slice line, 6 the nearest; 7..13 right of it, 7 the nearest); lane l is bit 1 << (14 - l)
const OPEN_LANES = Array.from({ length: 16 }, (_, k) => k - 1);

/**
 * The data of an NFS2 track's area (the selected slice, `TrkMap`) in the track editor's sidebar, compact as TNFS's:
 * the slice (a record of the COL file's collision_data, another file: read with `retrieveValue`, changed by its id:
 * position, borders and walls per side, lanes, lane widths, open lanes, the other fields) and its block of the TRK
 * (position, first slice, what it holds). A value typed is one change; the descriptions of the blocks are the tooltips
 * (the COL record's come with the TRK schema, `linked_schemas`)
 */
@Component({
  selector: 'app-nfs2-track-area',
  templateUrl: './nfs2-track-area.component.html',
  styleUrls: ['../tnfs-track-area/tnfs-track-area.component.scss', './nfs2-track-area.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, CompactFieldsComponent, TrackLaneStripComponent],
})
export class Nfs2TrackAreaComponent implements OnChanges, OnDestroy {
  @Input() resourceId?: string;
  @Input() resourceSchema?: BlockSchema;
  @Input() data?: BlockData;
  // the slice
  @Input() splineIndex = 0;
  @Input() disabled?: boolean;
  // the track's linked files as picked (the COL and the AI files read), the backend's when not given
  @Input() linkedFiles?: LinkedFile[];

  readonly openLanes = OPEN_LANES;
  readonly wallValues = Array.from({ length: 16 }, (_, i) => i);
  // the COL file and its collision_data extrablock, the slice's record (null until read, or without a COL)
  colId: string | null = null;
  private collisionIndex: number | null = null;
  slice: BlockData | null = null;
  sliceResource: Resource | null = null;
  speeds: AiFile | null = null;
  lanes: AiFile | null = null;
  readonly laneValues = Array.from({ length: 14 }, (_, i) => i);

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly changes = inject(ChangesService);
  private readonly main = inject(MainService);
  private readonly destroyed$ = new Subject<void>();
  private loadToken = 0;
  // the latest COL and AI files lookups: an older one finishing last is dropped
  private colToken = 0;
  private aiToken = 0;
  // the paths of the linked files read, to read them again after another pick
  private linkedPaths = '';

  constructor() {
    // undo / redo, an edit in the viewport or the "Data" tab: the TRK's values are read as they are; the COL's again
    this.changes.change$.pipe(takeUntil(this.destroyed$)).subscribe(() => this.cdr.markForCheck());
    this.changes.change$
      .pipe(
        filter(id => !!this.colId && isIdWithin(id, this.colId)),
        debounceTime(50),
        takeUntil(this.destroyed$),
      )
      .subscribe(() => this.loadSlice());
    this.changes.change$
      .pipe(
        filter(id => [this.speeds, this.lanes].some(f => !!f && isIdWithin(id, f.id))),
        debounceTime(50),
        takeUntil(this.destroyed$),
      )
      .subscribe(() => this.loadAiFiles());
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['resourceId'] || (changes['linkedFiles'] && this.pickedPaths() !== this.linkedPaths)) {
      this.colId = null;
      this.collisionIndex = null;
      this.speeds = this.lanes = null;
      this.findCol().then(() => this.loadSlice());
      this.loadAiFiles();
    } else if (changes['splineIndex']) {
      this.loadSlice();
    }
  }

  // the paths of the files read as the input gives them, '' when it gives none
  private pickedPaths(files = this.linkedFiles): string {
    const keys = [COL_LINKED_FILE, AI_SPEEDS_LINKED_FILE, AI_LANES_LINKED_FILE];
    return files?.length ? keys.map(key => files.find(x => x.key === key)?.path ?? '').join('|') : '';
  }

  // The track's linked files: as picked (the input), else as the backend reads them
  private async linked(resourceId: string): Promise<LinkedFile[]> {
    const files = this.linkedFiles?.length ? this.linkedFiles : await this.main.api.linkedFiles(resourceId);
    this.linkedPaths = this.pickedPaths(files);
    return files;
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  // The COL file the track reads (its linked file) and its collision_data extrablock
  private async findCol() {
    const resourceId = this.resourceId;
    if (!resourceId) {
      return;
    }
    const token = ++this.colToken;
    const stale = () => token !== this.colToken || resourceId !== this.resourceId;
    try {
      const linked = (await this.linked(resourceId)).find(x => x.key === COL_LINKED_FILE);
      if (!linked?.path || stale()) {
        return;
      }
      const colId = pathToId(linked.path);
      const count: number = await this.main.api.retrieveValue(joinId(colId, 'num_extrablocks'));
      let collisionIndex: number | null = null;
      for (let e = 0; e < count; e++) {
        const type = await this.main.api.retrieveValue(joinId(colId, 'extrablocks', e, 'type'));
        if (stale()) {
          return;
        }
        if (type === 'collision_data') {
          collisionIndex = e;
          break;
        }
      }
      if (stale()) {
        return;
      }
      this.collisionIndex = collisionIndex;
      this.colId = colId;
    } catch (err) {
      console.warn('Could not read the COL file of the track', err);
    }
  }

  // The AI speeds and lanes files the track reads (its linked files), their records
  private async loadAiFiles() {
    const resourceId = this.resourceId;
    if (!resourceId) {
      return;
    }
    const token = ++this.aiToken;
    try {
      const linked = await this.linked(resourceId);
      const read = async (key: string, field: string): Promise<AiFile | null> => {
        const path = linked.find(x => x.key === key)?.path;
        if (!path) {
          return null;
        }
        const id = pathToId(path);
        const value = await this.main.api.retrieveValue(id);
        // a packed file (.QAS, .QAL): its data
        const base = value?.[field] ? [] : ['data'];
        const records = value?.[field] ?? value?.data?.[field];
        return Array.isArray(records) ? { id, path: [...base, field], records, name: path.split('/').pop()! } : null;
      };
      const [speeds, lanes] = await Promise.all([
        read(AI_SPEEDS_LINKED_FILE, 'speeds'),
        read(AI_LANES_LINKED_FILE, 'lanes'),
      ]);
      if (token === this.aiToken && resourceId === this.resourceId) {
        this.speeds = speeds;
        this.lanes = lanes;
        this.cdr.markForCheck();
      }
    } catch (err) {
      console.warn('Could not read the AI files of the track', err);
    }
  }

  // the AI speed record of the slice (one per two slices), the lane the AI racers prefer at it
  get speedRecord(): BlockData | null {
    return this.speeds?.records[Math.floor(this.splineIndex / 2)] ?? null;
  }

  get aiLane(): number | null {
    return this.lanes?.records[this.splineIndex] ?? null;
  }

  get laneOptions(): number[] {
    const lane = this.aiLane;
    return lane !== null && !this.laneValues.includes(lane) ? [...this.laneValues, lane] : this.laneValues;
  }

  laneLabel(lane: number): string {
    if (lane === 0) {
      return '0: none';
    }
    if (lane >= 1 && lane <= 6) {
      return `${lane}: left ${7 - lane}`;
    }
    if (lane >= 7 && lane <= 13) {
      return `${lane}: right ${lane - 6}`;
    }
    return `${lane}`;
  }

  readonly kmh = kmhText;

  aiDescription(schema: 'ai_speed' | 'ai_lanes', field: string): string {
    return fieldDescription(this.resourceSchema?.['linked_schemas']?.[schema]?.fields, field);
  }

  setSpeed(input: HTMLInputElement) {
    const value = this.typed(input, true);
    const record = this.speedRecord;
    if (value !== null && record && this.speeds) {
      const index = Math.floor(this.splineIndex / 2);
      this.apply(joinId(this.speeds.id, ...this.speeds.path, index, 'speed'), record['speed'], value);
    }
  }

  setAiLane(value: number) {
    if (this.lanes && this.aiLane !== null) {
      this.apply(joinId(this.lanes.id, ...this.lanes.path, this.splineIndex), this.aiLane, value);
    }
  }

  // The slice's record as the COL holds it now
  private async loadSlice() {
    const token = ++this.loadToken;
    if (!this.colId || this.collisionIndex === null) {
      this.slice = null;
      this.sliceResource = null;
      this.cdr.markForCheck();
      return;
    }
    const id = joinId(this.colId, 'extrablocks', this.collisionIndex, 'data_records', 'data', this.splineIndex);
    try {
      const slice = await this.main.api.retrieveValue(id);
      if (token !== this.loadToken) {
        return;
      }
      this.slice = slice;
      this.sliceResource = { id, name: '', schema: this.sliceSchema, data: slice };
    } catch (err) {
      this.slice = null;
      this.sliceResource = null;
    }
    this.cdr.markForCheck();
  }

  // the COL record's schema, which the TRK's schema carries for the editor
  get sliceSchema(): BlockSchema {
    return this.resourceSchema?.['linked_schemas']?.['col_slice'];
  }

  get blockIndex(): number {
    return Math.floor(this.splineIndex / NFS2_SLICES_PER_BLOCK);
  }

  get block(): { path: string; block: BlockData } | null {
    return this.data ? (nfs2Blocks(this.data)[this.blockIndex] ?? null) : null;
  }

  get blockPosition(): BlockData | null {
    return this.data?.['block_positions']?.[this.blockIndex] ?? null;
  }

  // the number of polygons of a level of detail (main and extra set)
  polygons(block: BlockData, level: string): string {
    return `${block[`num_${level}_polygons`]} + ${block[`num_${level}_extra_polygons`]}`;
  }

  trackObjects(block: BlockData): number {
    return (block['extrablocks'] || [])
      .filter((eb: BlockData) => eb['type'] === 'track_objects')
      .reduce((n: number, eb: BlockData) => n + eb['data_records']['data'].length, 0);
  }

  // The description of a field of the slice record (`sub`: of a sub-byte field of it) or of the TRK block
  sliceDescription(field: string, sub?: string): string {
    const entry = this.sliceSchema?.fields?.find((f: any) => f.name === field);
    if (sub) {
      return entry?.schema?.sub_byte_schema?.find((f: any) => f.alias === sub)?.description || '';
    }
    return entry?.description || '';
  }

  trkDescription(field: string): string {
    return this.resourceSchema?.fields?.find((f: any) => f.name === field)?.description || '';
  }

  blockDescription(field: string): string {
    const block = this.resourceSchema?.fields
      ?.find((f: any) => f.name === 'superblocks')
      ?.schema?.child_schema?.fields?.find((f: any) => f.name === 'blocks')?.schema?.child_schema;
    return block?.fields?.find((f: any) => f.name === field)?.description || '';
  }

  wallLabel(value: number): string {
    return WALL_TYPES[value] ? `${value}: ${WALL_TYPES[value]}` : `${value}: past the game's tables`;
  }

  // the wall nibble of a side: the high one the left, the low one the right
  wall(side: 'left' | 'right'): number {
    const flags = this.slice?.['flags'] ?? 0;
    return side === 'left' ? (flags >> 4) & 0xf : flags & 0xf;
  }

  readonly laneOpen = (lane: number): boolean => !!((this.slice?.['open_lanes'] ?? 0) & (1 << (14 - lane)));

  readonly laneOutside = (lane: number): boolean => lane < 0 || lane > 13;

  readonly laneTitle = (lane: number): string => {
    if (lane < 0 || lane > 13) {
      return `Lane ${lane}, just outside the road`;
    }
    return lane <= 6 ? `Lane ${lane}, left of the slice line` : `Lane ${lane}, right of the slice line`;
  };

  readonly rounded = roundedTo;

  // A value of the slice set (`path` relative to its record), one undoable change of the COL
  setSlice(path: string, newValue: any) {
    if (!this.sliceResource || !this.slice) {
      return;
    }
    this.apply(joinId(this.sliceResource.id, ...path.split('/')), valueAt(this.slice, path), newValue);
  }

  // A value of the TRK set (`path` relative to the block), one undoable change
  setTrk(path: string, newValue: any) {
    if (!this.resourceId) {
      return;
    }
    this.apply(joinId(this.resourceId, ...path.split('/')), valueAt(this.data, path), newValue);
  }

  private apply(id: string, oldValue: any, newValue: any) {
    if (oldValue === newValue || this.disabled) {
      return;
    }
    setValueChange(this.changes, id, oldValue, newValue).then(() => this.cdr.markForCheck());
  }

  // A number typed into a field of the slice / of the TRK (`integer`: rounded), the stored one shown again when it is
  // no number
  sliceNumber(path: string, input: HTMLInputElement, integer = false) {
    const value = this.typed(input, integer);
    if (value !== null) {
      this.setSlice(path, value);
    }
  }

  trkNumber(path: string, input: HTMLInputElement, integer = false) {
    const value = this.typed(input, integer);
    if (value !== null) {
      this.setTrk(path, value);
    }
  }

  private typed(input: HTMLInputElement, integer: boolean): number | null {
    this.cdr.markForCheck();
    return typedNumber(input, integer);
  }

  setWall(side: 'left' | 'right', value: number) {
    const flags = this.slice?.['flags'] ?? 0;
    this.setSlice('flags', side === 'left' ? ((value & 0xf) << 4) | (flags & 0xf) : (flags & 0xf0) | (value & 0xf));
  }

  toggleLane(lane: number) {
    this.setSlice('open_lanes', (this.slice?.['open_lanes'] ?? 0) ^ (1 << (14 - lane)));
  }
}
