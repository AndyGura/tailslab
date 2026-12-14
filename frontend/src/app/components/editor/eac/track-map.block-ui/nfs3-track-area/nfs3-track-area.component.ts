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
import { debounceTime, Subject, takeUntil } from 'rxjs';
import { MatTooltip } from '@angular/material/tooltip';
import { ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { joinId, pathToId } from '../../../../../utils/join-id';
import { BlockData, BlockSchema, Resource } from '../../../types';
import { LinkedFile } from '../../../../../services/api/api-types';
import { dataPathResource } from '../../../common/spatial-edit/spatial-edit.types';
import { CompactFieldsComponent } from '../../../common/compact-fields/compact-fields.component';
import { NFS3_SLICES_PER_BLOCK } from '../nfs3-track';
import { kmhText, roundedTo, setValueChange, typedNumber } from '../track-area-values';

// the linked files the area reads (library/linked_files.py keys of `FrdMapSerializer`)
const LINKED_KEYS = ['nfs3_track_col', 'nfs3_track_speeds', 'nfs3_track_sounds'];
// lanes of a slice, 0..6 left of the centre (6 the nearest), 7..13 right of it (7 the nearest)
const LANES = Array.from({ length: 14 }, (_, i) => i);

// The descriptions of the COL slice's values (resources/eac/maps/nfs_common.py `Nfs3CollisionExtraDataRecord`)
const SLICE_DESCRIPTIONS: { [field: string]: string } = {
  position: 'Global position of the slice centre in metres (16.16). Moved in the Road edit mode its vectors follow',
  borders:
    "Distances from the centre to the road's left and right borders in metres: the AI's road edges, the walls when " +
    '`walls` has a type for the side',
  walls:
    'Wall type of each border (0 none, else the crash type; 2: the slice is covered on that side, a tunnel: the ' +
    'ceiling height of SIMHTS.DAT, no weather)',
  lanes: 'Lane counts on the left and right sides',
  widths: 'Lane widths in metres, 0.5 m steps',
  open_lanes:
    "Open lanes (lane 0..13 across the slice: 6 / 7 the nearest left / right of the centre): a closed lane is the AI's " +
    'last choice (nfs3.exe 0x40d1f0) and no car is placed in it',
  vectors:
    'The road orientation: forward (to the next slice), right (normal x forward), normal; signed bytes, unit 1/128. ' +
    'The Road edit mode recomputes them',
  unk1: '0, or 3 in every record of TR04',
};

// A slice record of the COL file and where it is
interface ColSlice {
  path: string[];
  record: BlockData;
}

// A light source type of nfs3.exe's table (`FrdMap` schema `light_types`: resources/eac/maps/nfs3.py
// `NFS3_TRACK_LIGHT_TYPES`)
interface Nfs3LightType {
  name: string;
  color: string;
  alpha: number;
  size: number;
  blink_seconds: number | null;
}

// A sound of the track's sound bank: its slot (`FrdSoundSource.sound`), the exported WAV
interface Nfs3BankSound {
  slot: number;
  label: string;
  url: string | null;
}

const LIGHT_TOOLTIP =
  "The light's type (nfs3.exe's table 0x55e3dc, type & 15): the colour, the size of its glow and its blinking. The " +
  'game draws every light source of the blocks drawn, day and night (0x41c9f0), and adds the colour of the lights ' +
  "within 16 m to a car's ambient light (0x4b9550)";
const SOUND_TOOLTIP =
  "The sound: a slot of the track's sound bank TR3D<nn>.BNK (bank slot 3; TRAM<nn>.BNK without 3D sound, the N / W / " +
  'NW banks at night, in the rain); continuously (one at a time, voice 0x12) or at random moments (about once every ' +
  '64 frames, voice 0x13). nfs3.exe plays the first sound source of each block seen from the car (0x41bb50), at the ' +
  'volume min(127, 262144 / distance²)';

/**
 * The data of an NFS3 track's area (the selected slice, `FrdMap`): the slice of the COL file (position, borders, walls,
 * lanes, lane widths, open lanes, vectors; read from the backend: the GUI holds the FRD only), its record in the FRD
 * block (polygons, music event, shortcuts), the AI's lane and speed of SPEEDSF.BIN, and the block. A value typed is one
 * change, of the file holding it (saving writes them all)
 */
@Component({
  selector: 'app-nfs3-track-area',
  templateUrl: './nfs3-track-area.component.html',
  styleUrls: ['../tnfs-track-area/tnfs-track-area.component.scss', './nfs3-track-area.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, CompactFieldsComponent],
})
export class Nfs3TrackAreaComponent implements OnChanges, OnDestroy {
  @Input() resourceId?: string;
  @Input() resourceSchema?: BlockSchema;
  @Input() data?: BlockData;
  // the slice
  @Input() splineIndex = 0;
  @Input() disabled?: boolean;
  // the track's linked files as picked in the GUI: the COL, SPEEDSF.BIN and sound bank read
  @Input() linkedFiles?: LinkedFile[];

  readonly lanes = LANES;
  readonly descriptions = SLICE_DESCRIPTIONS;
  readonly lightTooltip = LIGHT_TOOLTIP;
  readonly soundTooltip = SOUND_TOOLTIP;
  // the linked files (ids), what is read of them; `linkedPaths`: their paths as resolved last
  private linkedPaths = '';
  private linkedToken = 0;
  private colId: string | null = null;
  private speedsId: string | null = null;
  private bankId: string | null = null;
  bankName: string | null = null;
  // the sounds of the bank by slot, once exported (asked for when a block with sound sources is shown)
  private bankSounds: Nfs3BankSound[] | null = null;
  // the bank being exported: another bank picked meanwhile is exported too
  private bankLoading: string | null = null;
  private colSlicesPath: string[] | null = null;
  slice: ColSlice | null = null;
  sliceCount = 0;
  aiLane: number | null = null;
  aiSpeed: number | null = null;
  private speeds: { speeds: number[]; lanes: { lane: number; unk: number }[] } | null = null;

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly changes = inject(ChangesService);
  private readonly main = inject(MainService);
  private readonly destroyed$ = new Subject<void>();
  private readonly reload$ = new Subject<void>();
  private loadToken = 0;

  constructor() {
    // an edit of any file: the slice and the AI values as they are now
    this.changes.change$.pipe(takeUntil(this.destroyed$)).subscribe(() => this.reload$.next());
    this.reload$.pipe(debounceTime(50), takeUntil(this.destroyed$)).subscribe(() => this.load());
  }

  async ngOnChanges(changes: SimpleChanges) {
    if (changes['resourceId'] || (changes['linkedFiles'] && this.pickedPaths() !== this.linkedPaths)) {
      await this.findLinkedFiles();
    }
    this.load();
  }

  // the paths of the files read as the input gives them, '' when it gives none
  private pickedPaths(files = this.linkedFiles): string {
    return files?.length ? LINKED_KEYS.map(key => files.find(x => x.key === key)?.path ?? '').join('|') : '';
  }

  // The COL, SPEEDSF.BIN and sound bank the track reads: as picked (the input), else as the backend reads them
  private async findLinkedFiles() {
    const token = ++this.linkedToken;
    this.colId = this.speedsId = this.colSlicesPath = this.bankId = this.bankName = null;
    this.speeds = this.bankSounds = null;
    const resourceId = this.resourceId;
    if (!resourceId) {
      return;
    }
    try {
      const files = this.linkedFiles?.length ? this.linkedFiles : await this.main.api.linkedFiles(resourceId);
      if (token !== this.linkedToken) {
        return;
      }
      this.linkedPaths = this.pickedPaths(files);
      const path = (key: string) => files.find(f => f.key === key)?.path || null;
      const id = (key: string) => {
        const found = path(key);
        return found ? pathToId(found) : null;
      };
      this.colId = id('nfs3_track_col');
      this.speedsId = id('nfs3_track_speeds');
      this.bankId = id('nfs3_track_sounds');
      this.bankName = path('nfs3_track_sounds')?.split(/[\\/]/).pop() ?? null;
    } catch (err) {
      console.warn('Could not get the linked files', err);
    }
  }

  get lightTypes(): Nfs3LightType[] {
    return this.resourceSchema?.['light_types'] ?? [];
  }

  // the light and sound sources of the area's block
  get lights(): BlockData[] {
    return this.data?.['blocks']?.[this.block]?.['lightsrc'] ?? [];
  }

  get sounds(): BlockData[] {
    const sounds = this.data?.['blocks']?.[this.block]?.['soundsrc'] ?? [];
    if (sounds.length && this.bankId && !this.bankSounds && this.bankLoading !== this.bankId) {
      this.loadBank();
    }
    return sounds;
  }

  lightType(name: string): Nfs3LightType | null {
    return this.lightTypes.find(t => t.name === name) ?? null;
  }

  lightInfo(name: string): string {
    const type = this.lightType(name);
    if (!type) {
      return '';
    }
    return `size ${+type.size.toFixed(2)}` + (type.blink_seconds ? `, ${type.blink_seconds} s blink` : '');
  }

  setLightType(k: number, name: string) {
    this.setIn(
      this.resourceId ?? null,
      ['blocks', `${this.block}`, 'lightsrc', `${k}`, 'type'],
      this.lights[k]?.['type'],
      name,
    );
  }

  setSound(k: number, field: 'sound' | 'mode', value: number) {
    if (Number.isInteger(value) && value >= 0 && value <= 0xffff) {
      const path = ['blocks', `${this.block}`, 'soundsrc', `${k}`, field];
      this.setIn(this.resourceId ?? null, path, this.sounds[k]?.[field], value);
    }
  }

  // The bank's sounds and the slot set (a slot the bank lacks too)
  soundOptions(current: number): Nfs3BankSound[] {
    const sounds = this.bankSounds ?? [];
    return sounds.some(s => s.slot === current)
      ? sounds
      : [...sounds, { slot: current, label: `Sound ${current} (not in the bank)`, url: null }].sort(
          (a, b) => a.slot - b.slot,
        );
  }

  soundUrl(slot: number): string | null {
    return this.bankSounds?.find(s => s.slot === slot)?.url ?? null;
  }

  play(slot: number) {
    const url = this.soundUrl(slot);
    if (url) {
      new Audio(url).play().catch(err => console.warn(`Could not play ${url}`, err));
    }
  }

  // The bank exported (`EaSoundBankSerializer`: "<slot in hex>.wav" + ".meta.json"), its sounds with their lengths
  private async loadBank() {
    const bankId = this.bankId;
    if (!bankId) {
      return;
    }
    this.bankLoading = bankId;
    try {
      const paths = await this.main.api.serializeResourceSilent(bankId);
      const sounds: Nfs3BankSound[] = [];
      for (const url of paths.filter(p => /\/0x[0-9a-f]+\.wav$/i.test(p))) {
        const slot = parseInt(url.split('/').pop()!.slice(2, -4), 16);
        let seconds: number | null = null;
        try {
          const meta = await (await fetch(url.replace(/\.wav$/i, '.meta.json'), { cache: 'no-store' })).json();
          seconds = meta['num_samples'] / (meta['sampling_rate'] || 22050);
        } catch {
          // the length stays unknown
        }
        const length = seconds !== null && Number.isFinite(seconds) ? ` (${seconds.toFixed(1)} s)` : '';
        sounds.push({ slot, label: `Sound ${slot}${length}`, url });
      }
      if (bankId === this.bankId) {
        this.bankSounds = sounds.sort((a, b) => a.slot - b.slot);
      }
    } catch (err) {
      if (bankId === this.bankId) {
        console.warn('Could not export the sound bank', err);
        this.bankSounds = [];
      }
    }
    if (this.bankLoading === bankId) {
      this.bankLoading = null;
    }
    this.cdr.markForCheck();
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  get block(): number {
    return Math.floor(this.splineIndex / NFS3_SLICES_PER_BLOCK);
  }

  // the FRD's record of the slice: `positions` of its block
  get positionResource(): Resource | null {
    const block = this.data?.['blocks']?.[this.block];
    const k = this.splineIndex - (block?.['num_start_pos'] ?? 0);
    return block && this.resourceId && this.resourceSchema && k >= 0 && k < block['positions'].length
      ? this.resourceAt(`blocks/${this.block}/positions/${k}`)
      : null;
  }

  get blockResource(): Resource | null {
    return this.data?.['blocks']?.[this.block] && this.resourceId && this.resourceSchema
      ? this.resourceAt(`blocks/${this.block}`)
      : null;
  }

  // the resources the getters gave, by id: the same object while its data and schema are, so that the fields shown
  // are not built again on every check
  private readonly resources = new Map<string, Resource>();

  private resourceAt(path: string): Resource {
    const fresh = dataPathResource(this.resourceId!, this.data!, this.resourceSchema!, path);
    const cached = this.resources.get(fresh.id);
    if (cached && cached.data === fresh.data && cached.schema === fresh.schema) {
      return cached;
    }
    if (this.resources.size > 64) {
      this.resources.clear();
    }
    this.resources.set(fresh.id, fresh);
    return fresh;
  }

  readonly blockFields = [
    'position',
    'bounds',
    'num_start_pos',
    'num_vertices_obj',
    'num_vertices_low',
    'num_vertices_med',
    'num_vertices_high',
  ];

  // The COL slice and the AI values of the slice, from the backend
  private async load() {
    const token = ++this.loadToken;
    const n = this.splineIndex;
    // the COL of this load: another one picked meanwhile is read by the next load
    const colId = this.colId;
    try {
      if (colId && !this.colSlicesPath) {
        const count: number = await this.main.api.retrieveValue(joinId(colId, 'num_extrablocks'));
        for (let x = 0; x < count; x++) {
          const type = await this.main.api.retrieveValue(joinId(colId, 'extrablocks', x, 'type'));
          if (token !== this.loadToken || colId !== this.colId) {
            return;
          }
          if (type === 'collision_data') {
            this.colSlicesPath = ['extrablocks', `${x}`, 'data_records', 'data'];
            break;
          }
        }
      }
      let slice: ColSlice | null = null;
      let sliceCount = this.sliceCount;
      const colSlicesPath = this.colSlicesPath;
      if (colId && colSlicesPath) {
        const path = [...colSlicesPath, `${n}`];
        const [record, count] = await Promise.all([
          this.main.api.retrieveValue(joinId(colId, ...path)),
          this.main.api.retrieveValue(
            joinId(colId, ...colSlicesPath.slice(0, 2), 'num_data_records'),
          ) as Promise<number>,
        ]);
        slice = record ? { path, record } : null;
        sliceCount = count;
      }
      const speeds = this.speedsId
        ? {
            speeds: await this.main.api.retrieveValue(joinId(this.speedsId, 'speeds')),
            lanes: await this.main.api.retrieveValue(joinId(this.speedsId, 'lanes')),
          }
        : null;
      if (token !== this.loadToken || colId !== this.colId) {
        return;
      }
      this.slice = slice;
      this.sliceCount = sliceCount;
      this.speeds = speeds;
      const lanePlace = this.lanePlace(n);
      this.aiLane = lanePlace ? lanePlace.value : null;
      this.aiSpeed = speeds?.speeds?.[Math.floor(n / 2)] ?? null;
    } catch (err) {
      console.warn('Could not read the slice', err);
    }
    this.cdr.markForCheck();
  }

  // Where SPEEDSF.BIN holds the AI lane of slice `s` (`Nfs3SpeedsFile.lanes`: nfs3.exe reads it at (n + 1) / 2 + s:
  // `lanes` byte s for an odd slice count, byte s - 1 for an even one, slice 0 the last `speeds` byte's high nibble)
  private lanePlace(s: number): { path: string[]; value: number; whole?: number } | null {
    const speeds = this.speeds;
    if (!speeds) {
      return null;
    }
    if (this.sliceCount % 2 === 1) {
      return s < speeds.lanes.length ? { path: ['lanes', `${s}`, 'lane'], value: speeds.lanes[s].lane } : null;
    }
    if (s === 0) {
      const last = speeds.speeds.length - 1;
      return { path: ['speeds', `${last}`], value: speeds.speeds[last] >> 4, whole: speeds.speeds[last] };
    }
    return s - 1 < speeds.lanes.length
      ? { path: ['lanes', `${s - 1}`, 'lane'], value: speeds.lanes[s - 1].lane }
      : null;
  }

  value(...keys: string[]): any {
    return keys.reduce((d: any, key) => d?.[key], this.slice?.record);
  }

  isLaneOpen(lane: number): boolean {
    return !!((this.value('open_lanes') ?? 0) & (1 << (14 - lane)));
  }

  // a road lane of the slice (7 - left lanes .. right lanes + 6)
  isRoadLane(lane: number): boolean {
    const lanes = this.value('lanes');
    return !!lanes && 7 - lanes.left <= lane && lane <= lanes.right + 6;
  }

  kmh(mps: number | null): string {
    return mps == null ? '' : kmhText(mps);
  }

  readonly rounded = roundedTo;

  // A value of another file than the open one, one undoable change (the backend applies it)
  private setIn(fileId: string | null, path: string[], oldValue: any, newValue: any) {
    if (!fileId || this.disabled || oldValue === newValue) {
      return;
    }
    setValueChange(this.changes, joinId(fileId, ...path), oldValue, newValue).then(() => this.load());
  }

  // A value of the COL slice
  setSlice(keys: string[], newValue: any) {
    if (this.slice) {
      this.setIn(this.colId, [...this.slice.path, ...keys], this.value(...keys), newValue);
    }
  }

  setSliceNumber(keys: string[], input: HTMLInputElement, integer = false) {
    const value = typedNumber(input, integer);
    if (value !== null) {
      this.setSlice(keys, value);
    }
    this.cdr.markForCheck();
  }

  toggleLane(lane: number) {
    const mask = this.value('open_lanes') ?? 0;
    this.setSlice(['open_lanes'], mask ^ (1 << (14 - lane)));
  }

  setAiLane(input: HTMLInputElement) {
    const lane = typedNumber(input, true);
    const place = this.lanePlace(this.splineIndex);
    if (place && lane !== null && lane >= 0 && lane <= 15) {
      const value = place.whole !== undefined ? (place.whole & 0xf) | (lane << 4) : lane;
      this.setIn(this.speedsId, place.path, place.whole ?? place.value, value);
    }
    this.cdr.markForCheck();
  }

  setAiSpeed(input: HTMLInputElement) {
    const speed = typedNumber(input, true);
    const k = Math.floor(this.splineIndex / 2);
    if (this.speeds && speed !== null && speed >= 0 && speed <= 255 && k < this.speeds.speeds.length) {
      this.setIn(this.speedsId, ['speeds', `${k}`], this.speeds.speeds[k], speed);
    }
    this.cdr.markForCheck();
  }
}
