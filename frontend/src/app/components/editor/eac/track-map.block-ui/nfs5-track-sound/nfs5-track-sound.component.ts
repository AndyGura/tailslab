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
import { TrackLinkedData, trackLinkedData } from '../track-linked-data';

// The track's audio scene (serializers/geometries.py `NFS5_TRACK_AUDIO_SCENE`)
const AUDIO_SCENE_FILE = 'nfs5_track_audio_scene';

// The values of an `AUDIO_ELEMENT` (`Nfs5AudioElement` of resources/eac/maps/nfs5.py, Porsche.exe 0x4ab6f0 / 0x4aeac0)
// shown, with their tooltips
const FIELDS: { key: string; label: string; description: string; integer: boolean }[] = [
  { key: 'sound', label: 'Sound', description: "The sound: an index of the track's sound table", integer: true },
  {
    key: 'distance',
    label: 'Reach',
    description: 'Metres: the sound plays while the listener is nearer than this',
    integer: false,
  },
  {
    key: 'inner_distance',
    label: 'Inner reach',
    description: 'Metres, half of the reach in most elements: the volume changes by it (not traced further)',
    integer: false,
  },
  { key: 'interval', label: 'Interval', description: 'Ticks from one play to the next', integer: true },
  {
    key: 'interval_random',
    label: 'Random interval',
    description: 'A random number of ticks below it is added to the interval when it is 2 or more',
    integer: true,
  },
  {
    key: 'repeats',
    label: 'Repeats',
    description: 'Times the sound is played again each time it plays',
    integer: true,
  },
  {
    key: 'repeats_random',
    label: 'Random repeats',
    description: 'A random number of repeats up to it is added',
    integer: true,
  },
];

// The `mode` values (0x4aeac0); any other: panned by its direction from the listener
const MODES: { value: number; label: string }[] = [
  { value: 0, label: 'Panned by its direction' },
  { value: 1, label: 'Loop while in reach' },
  { value: 2, label: 'Not panned' },
  { value: 3, label: 'Panned left' },
  { value: 4, label: 'Panned right' },
];

/**
 * The section of a selected sound source of an NFS5 track (the edit kind "sound"): its `AUDIO_ELEMENT` of the track's
 * audio scene (`<track>_audio.scn`, the linked file), its mode, sound, reach, intervals and repeats; a value typed is
 * one change of that file, saved with the track
 */
@Component({
  selector: 'app-nfs5-track-sound',
  templateUrl: './nfs5-track-sound.component.html',
  styleUrls: ['../nfs5-track-area/nfs5-track-area.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip],
})
export class Nfs5TrackSoundComponent implements OnChanges, OnDestroy {
  @Input() resourceId?: string;
  @Input() handleId?: string;
  @Input() disabled?: boolean;
  @Input() linkedFiles?: LinkedFile[];

  readonly fields = FIELDS;
  readonly modes = MODES;
  scene: TrackLinkedData | null = null;

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly changes = inject(ChangesService);
  private readonly main = inject(MainService);
  private readonly destroyed$ = new Subject<void>();
  private token = 0;

  constructor() {
    // the scene changed (a move, undo / redo): read again
    this.changes.change$
      .pipe(
        takeUntil(this.destroyed$),
        filter(id => !!this.scene && id.startsWith(this.scene.id)),
        debounceTime(50),
      )
      .subscribe(() => this.load());
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['resourceId'] || changes['linkedFiles']) {
      this.load();
    }
    this.cdr.markForCheck();
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  private async load() {
    const token = ++this.token;
    try {
      const scene = this.resourceId
        ? await trackLinkedData(this.main, this.resourceId, this.linkedFiles, AUDIO_SCENE_FILE)
        : null;
      if (token === this.token) {
        this.scene = scene;
        this.cdr.markForCheck();
      }
    } catch (err) {
      console.warn('Could not read the audio scene', err);
    }
  }

  get element(): any | null {
    return this.handleId !== undefined ? (this.scene?.data?.audio_elements?.[+this.handleId] ?? null) : null;
  }

  isMode(value: number): boolean {
    const mode = this.element?.mode;
    return value === 0 ? !MODES.some(m => m.value && m.value === mode) : mode === value;
  }

  set(key: string, input: HTMLInputElement | HTMLSelectElement, integer = true) {
    const scene = this.scene;
    const element = this.element;
    const value = integer ? Math.round(parseFloat(input.value)) : parseFloat(input.value);
    const oldValue = element?.[key];
    if (scene && element && Number.isFinite(value) && value !== oldValue && !this.disabled) {
      element[key] = value;
      this.changes
        .appendChanges({
          op: 'set',
          id: joinId(scene.id, 'audio_elements', +this.handleId!, key),
          timestamp: Date.now(),
          oldValue,
          newValue: value,
        })
        .then(() => this.cdr.markForCheck());
    }
    this.cdr.markForCheck();
  }
}
