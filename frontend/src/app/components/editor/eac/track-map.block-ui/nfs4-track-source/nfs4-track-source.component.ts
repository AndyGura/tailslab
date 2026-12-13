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
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { debounceTime, filter, Subject, takeUntil } from 'rxjs';
import { LinkedFile } from '../../../../../services/api/api-types';
import { ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { isIdWithin, joinId } from '../../../../../utils/join-id';
import { BlockData } from '../../../types';
import { NFS4_INI_FILE, NFS4_SOUNDS_FILE, Nfs4Glow, parseNfs4Glows, setNfs4Glow } from '../nfs4-linked';
import { TrackLinkedData, trackLinkedData } from '../track-linked-data';

// A sound of the track sound bank: its patch index, length and loop
export interface Nfs4BankSound {
  index: number;
  seconds: number | null;
  loops: boolean;
}

// The sounds of an `EaSoundBank`'s data: the patches of its non-empty slots, by slot (the index the game plays)
export function nfs4BankSounds(bank: BlockData | null): Nfs4BankSound[] {
  const slots: number[] = bank?.['items_descr'] || [];
  const items: any[] = bank?.['items'] || [];
  const indices = slots.map((offset, i) => (offset ? i : -1)).filter(i => i >= 0);
  return indices.map((index, k) => {
    const tags: any[] = items[k]?.tags || [];
    const tag = (name: string) => tags.find(t => t.tag === name);
    const samples = tag('num_samples')?.value;
    const rate = tag('sampling_rate')?.value ?? 22050;
    return {
      index,
      seconds: samples ? samples / rate : null,
      loops: !!(tag('loop_start') || tag('loop_end')),
    };
  });
}

// The start light stages of a glow (`start_stage`, nfs4.exe 0x4e1db0 / 0x5aebf0)
const START_STAGES = [
  { value: 0, label: 'Always' },
  { value: 1, label: 'From the start' },
  { value: 2, label: '1 s before the start' },
  { value: 3, label: '2 s before the start' },
  { value: 4, label: '3 s before the start' },
];

// The blink periods: bit n of the sim tick (64 per second) is 1 half of 2^(n+1) ticks
const BLINK_BITS = Array.from({ length: 12 }, (_, bit) => ({ bit, seconds: 2 ** (bit + 1) / 64 }));

/**
 * What a selected light or sound source of an NFS4 track sets, by the names nfs4.exe gives it (the sections of the
 * track editor's selection, `handleComponent` of `NFS4_TRACK_ADAPTER`):
 * - a light: its glow, one of the 32 of `[track glows]` of the track's `.ini` (a select with their colours), and that
 *   glow's colour, size, blinking, on / off times and start light stage, edited in the ini (shared by the lights of
 *   the glow; saved with the track). nfs4.exe 0x4e1a40 reads them, 0x4e1db0 lights them, 0x4e1f10 draws them
 * - a sound source: its sound, a patch of the track sound bank (`tram<nn>.bnk`, the linked file: a select of the bank's
 *   sounds, played by the play button), and its mode (looped or played at random moments, nfs4.exe 0x437d00)
 */
@Component({
  selector: 'app-nfs4-track-source',
  templateUrl: './nfs4-track-source.component.html',
  styleUrls: ['../nfs4-track-area/nfs4-track-area.component.scss', './nfs4-track-source.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIcon, MatTooltip],
})
export class Nfs4TrackSourceComponent implements OnChanges, OnDestroy {
  @Input() resourceId?: string;
  @Input() data?: BlockData;
  @Input() kind?: string;
  @Input() handleId?: string;
  @Input() disabled?: boolean;
  @Input() linkedFiles?: LinkedFile[];

  readonly startStages = START_STAGES;
  readonly blinkBits = BLINK_BITS;
  readonly glowIndices = Array.from({ length: 32 }, (_, i) => i);
  // the track's ini (its glows) and sound bank, null while loading or without one
  ini: TrackLinkedData | null = null;
  glows: Nfs4Glow[] = parseNfs4Glows(null);
  bank: TrackLinkedData | null = null;
  sounds: Nfs4BankSound[] = [];
  playing: number | null = null;

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly changes = inject(ChangesService);
  private readonly main = inject(MainService);
  private readonly destroyed$ = new Subject<void>();
  private audio: HTMLAudioElement | null = null;
  // the WAV files of each bank's sounds, written once
  private readonly wavs = new Map<string, Promise<string[]>>();
  private loadToken = 0;

  constructor() {
    this.changes.change$.pipe(takeUntil(this.destroyed$)).subscribe(() => this.cdr.markForCheck());
    // undo / redo of a glow: the ini read again
    this.changes.change$
      .pipe(
        filter(id => !!this.ini && isIdWithin(id, this.ini.id)),
        debounceTime(50),
        takeUntil(this.destroyed$),
      )
      .subscribe(() => this.loadIni());
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['resourceId'] || changes['linkedFiles'] || changes['kind']) {
      this.stop();
      if (this.kind === 'light') {
        this.loadIni();
      } else if (this.kind === 'sound') {
        this.loadBank();
      }
    }
  }

  ngOnDestroy(): void {
    this.stop();
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  private async loadIni() {
    const token = ++this.loadToken;
    try {
      const ini = this.resourceId
        ? await trackLinkedData(this.main, this.resourceId, this.linkedFiles, NFS4_INI_FILE)
        : null;
      if (token === this.loadToken) {
        this.ini = ini;
        this.glows = parseNfs4Glows(ini?.data?.text);
        this.cdr.markForCheck();
      }
    } catch (err) {
      console.warn('Could not read the track ini', err);
    }
  }

  private async loadBank() {
    const token = ++this.loadToken;
    try {
      const bank = this.resourceId
        ? await trackLinkedData(this.main, this.resourceId, this.linkedFiles, NFS4_SOUNDS_FILE)
        : null;
      if (token === this.loadToken) {
        this.bank = bank;
        this.sounds = nfs4BankSounds(bank?.data ?? null);
        this.cdr.markForCheck();
      }
    } catch (err) {
      console.warn('Could not read the track sound bank', err);
    }
  }

  // the block and index of the selected source
  get place(): { block: number; index: number } | null {
    const [block, index] = (this.handleId || '').split('/').map(x => +x);
    return Number.isInteger(block) && Number.isInteger(index) ? { block, index } : null;
  }

  get source(): BlockData | null {
    const place = this.place;
    const field = this.kind === 'light' ? 'lightsrc' : 'soundsrc';
    return place ? (this.data?.['blocks']?.[place.block]?.[field]?.[place.index] ?? null) : null;
  }

  private sourcePath(field: string): string {
    const place = this.place!;
    return `blocks/${place.block}/${this.kind === 'light' ? 'lightsrc' : 'soundsrc'}/${place.index}/${field}`;
  }

  // A field of the source set, one undoable change
  setSource(field: string, value: number) {
    const source = this.source;
    if (!source || !this.resourceId || this.disabled || !Number.isInteger(value) || source[field] === value) {
      return;
    }
    this.changes
      .appendChanges({
        op: 'set',
        id: joinId(this.resourceId, this.sourcePath(field)),
        timestamp: Date.now(),
        oldValue: source[field],
        newValue: value,
      })
      .then(() => this.cdr.markForCheck());
  }

  // ---- lights

  get glowIndex(): number {
    return this.source?.['glow'] ?? 0;
  }

  get glow(): Nfs4Glow | null {
    return this.glowIndex < 32 ? this.glows[this.glowIndex] : null;
  }

  color(glow: Nfs4Glow): string {
    const hex = (v: number) => (v & 255).toString(16).padStart(2, '0');
    return `#${hex(glow.red)}${hex(glow.green)}${hex(glow.blue)}`;
  }

  glowLabel(i: number): string {
    const glow = this.glows[i];
    const timing = [
      glow.blinks ? `blinks ${BLINK_BITS[glow.blink_shift & 31]?.seconds ?? '?'} s` : '',
      glow.on_seconds > 0 && glow.off_seconds > 0 ? `on ${glow.on_seconds} s / off ${glow.off_seconds} s` : '',
      glow.start_stage > 0 ? START_STAGES[glow.start_stage]?.label.toLowerCase() || `T${glow.start_stage}` : '',
    ].filter(x => x);
    return `Glow ${i}: ${this.color(glow)}, size ${glow.size}${timing.length ? ', ' + timing.join(', ') : ''}`;
  }

  setGlowIndex(value: string) {
    this.setSource('glow', value === 'off' ? 100 : +value);
  }

  // A value of the light's glow set (`setGlowColor`: its colour), its line of the ini written again: one undoable
  // change of the ini's text
  setGlow(key: keyof Nfs4Glow, value: number) {
    const glow = this.glow;
    if (glow && Number.isFinite(value)) {
      this.writeGlow({ ...glow, [key]: value });
    }
    this.cdr.markForCheck();
  }

  setGlowColor(hex: string) {
    const glow = this.glow;
    const rgb = parseInt(hex.slice(1), 16);
    if (glow && Number.isFinite(rgb)) {
      this.writeGlow({ ...glow, red: (rgb >> 16) & 255, green: (rgb >> 8) & 255, blue: rgb & 255 });
    }
  }

  private writeGlow(glow: Nfs4Glow) {
    const ini = this.ini;
    if (!ini || this.disabled) {
      return;
    }
    const oldValue: string = ini.data?.text ?? '';
    const newValue = setNfs4Glow(oldValue, this.glowIndex, glow);
    if (newValue === oldValue) {
      return;
    }
    ini.data = { ...ini.data, text: newValue };
    this.glows = parseNfs4Glows(newValue);
    this.changes
      .appendChanges({ op: 'set', id: joinId(ini.id, 'text'), timestamp: Date.now(), oldValue, newValue })
      .then(() => this.cdr.markForCheck());
  }

  typed(input: HTMLInputElement, integer = true): number {
    const value = integer ? Math.round(parseFloat(input.value)) : parseFloat(input.value);
    return Number.isFinite(value) ? value : NaN;
  }

  // ---- sounds

  get soundIndex(): number {
    return this.source?.['sound'] ?? 0;
  }

  get inBank(): boolean {
    return this.sounds.some(s => s.index === this.soundIndex);
  }

  soundLabel(sound: Nfs4BankSound): string {
    const length = sound.seconds === null ? '' : `${sound.seconds.toFixed(2)} s`;
    return `Sound ${sound.index}${length ? ': ' + length : ''}${sound.loops ? ', loops' : ''}`;
  }

  // nfs4.exe 0x435180 plays the first sound source of a block only
  get isHeard(): boolean {
    return (this.place?.index ?? 0) === 0;
  }

  // Plays the sound of the bank (its WAV as the converter exports the bank: "0x<index>.wav")
  async play(index: number) {
    this.stop();
    const token = this.playToken;
    const bank = this.bank;
    if (!bank) {
      return;
    }
    if (!this.wavs.has(bank.id)) {
      this.wavs.set(bank.id, this.main.api.serializeResource(bank.id));
    }
    try {
      const paths = await this.wavs.get(bank.id)!;
      if (token !== this.playToken) {
        // stopped, or another sound played meanwhile
        return;
      }
      const path = paths.find(x => x.endsWith(`/0x${index.toString(16)}.wav`));
      if (!path) {
        return;
      }
      this.audio = new Audio(path);
      this.audio.loop = this.source?.['mode'] !== 1 && !!this.sounds.find(s => s.index === index)?.loops;
      this.audio.onended = () => this.stop();
      this.playing = index;
      this.cdr.markForCheck();
      await this.audio.play();
    } catch (err) {
      this.wavs.delete(bank.id);
      if (token === this.playToken) {
        this.stop();
      }
      console.warn('Could not play the sound', err);
    }
  }

  // the sound played last: a sound whose WAV comes after a stop or another play is not played
  private playToken = 0;

  stop() {
    this.playToken++;
    if (this.audio) {
      this.audio.pause();
      this.audio = null;
    }
    if (this.playing !== null) {
      this.playing = null;
      this.cdr.markForCheck();
    }
  }
}
