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
import { isIdWithin, joinId } from '../../../../../utils/join-id';
import { TrackLinkedData, trackLinkedData } from '../track-linked-data';

// A value of a scene element shown (`Nfs5TriggerElement`, `Nfs5CameraElement` of resources/eac/maps/nfs5.py)
interface SceneField {
  key: string;
  label: string;
  description: string;
  integer: boolean;
}

// The scene file, the elements and the values of each kind (serializers/geometries.py `NFS5_TRACK_START_SCENE`,
// `NFS5_TRACK_CAMERAS_SCENE`)
const SCENE_KINDS: { [kind: string]: { file: string; key: string; title: string; fields: SceneField[] } } = {
  trigger: {
    file: 'nfs5_track_start_scene',
    key: 'trigger_elements',
    title: 'Trigger',
    fields: [
      {
        key: 'type',
        label: 'Type',
        description: 'Trigger type: 2 the start (the grid is put on the road nearest to it), 1 the finish',
        integer: true,
      },
      {
        key: 'width',
        label: 'Length',
        description: 'The length of the line between its two ends in the game files (not traced)',
        integer: false,
      },
    ],
  },
  camera: {
    file: 'nfs5_track_cameras_scene',
    key: 'camera_elements',
    title: 'Camera',
    fields: [
      {
        key: 'field_of_view',
        label: 'Field of view',
        description: 'Degrees in the game files (45 on most), not traced',
        integer: false,
      },
    ],
  },
};

const TRIGGER_TYPES: { [type: number]: string } = { 1: 'finish', 2: 'start', 6: 'camera switch' };

/**
 * The section of a selected trigger line or camera of an NFS5 track (the edit kinds "trigger" and "camera"): its
 * `TRIGGER_ELEMENT` of the start file (`<track>_fstart.scn`) or `CAMERA_ELEMENT` of the cameras file
 * (`<track>_cameras.scn`), the linked files; a value typed is one change of that file, in its own tab. Every value is in
 * that file's "Data" tab
 */
@Component({
  selector: 'app-nfs5-track-scene-element',
  templateUrl: './nfs5-track-scene-element.component.html',
  styleUrls: ['../nfs5-track-area/nfs5-track-area.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip],
})
export class Nfs5TrackSceneElementComponent implements OnChanges, OnDestroy {
  @Input() resourceId?: string;
  @Input() handleId?: string;
  @Input() kind?: string;
  @Input() disabled?: boolean;
  @Input() linkedFiles?: LinkedFile[];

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
        filter(id => !!this.scene && isIdWithin(id, this.scene.id)),
        debounceTime(50),
        takeUntil(this.destroyed$),
      )
      .subscribe(() => this.load());
  }

  get sceneKind() {
    return this.kind ? (SCENE_KINDS[this.kind] ?? null) : null;
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['resourceId'] || changes['linkedFiles'] || changes['kind']) {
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
    const kind = this.sceneKind;
    try {
      const scene =
        this.resourceId && kind ? await trackLinkedData(this.main, this.resourceId, this.linkedFiles, kind.file) : null;
      if (token === this.token) {
        this.scene = scene;
        this.cdr.markForCheck();
      }
    } catch (err) {
      console.warn('Could not read the scene', err);
    }
  }

  get element(): any | null {
    const kind = this.sceneKind;
    return kind && this.handleId !== undefined ? (this.scene?.data?.[kind.key]?.[+this.handleId] ?? null) : null;
  }

  typeName(type: number): string {
    return TRIGGER_TYPES[type] ?? 'other';
  }

  point(p: { x: number; y: number; z: number } | undefined): string {
    return p ? [p.x, p.y, p.z].map(v => v.toFixed(2)).join(', ') : '';
  }

  set(key: string, input: HTMLInputElement, integer: boolean) {
    const scene = this.scene;
    const element = this.element;
    const kind = this.sceneKind;
    const value = integer ? Math.round(parseFloat(input.value)) : parseFloat(input.value);
    const oldValue = element?.[key];
    if (scene && element && kind && Number.isFinite(value) && value !== oldValue && !this.disabled) {
      element[key] = value;
      this.changes
        .appendChanges({
          op: 'set',
          id: joinId(scene.id, kind.key, +this.handleId!, key),
          timestamp: Date.now(),
          oldValue,
          newValue: value,
        })
        .then(() => this.cdr.markForCheck());
    }
    this.cdr.markForCheck();
  }
}
