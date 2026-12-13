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
import { BlockSchema, Resource } from '../../../types';
import { isIdWithin, joinId } from '../../../../../utils/join-id';
import { runTimeFieldNames } from '../blackbox-world-area/blackbox-world-area.component';
import { ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { CompactFieldsComponent } from '../../../common/compact-fields/compact-fields.component';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';

// what an object handle of an NFSU2 or NFSMW world tells about it (resources/blackbox/maps/blackbox_world_spatial.py)
interface ObjectDetails {
  section: string;
  scenery: number | null;
  instance: number;
  definition: string | null;
  meshes: (string | null)[];
  // the names of the definition's slots (`Nfsu2SceneryInfo.mesh_ids`, `NfsmwSceneryInfo.mesh_ids`)
  slots: string[];
  radius: number | null;
  flags: string[];
}

// the stored rotation and scale matrix's precision: 2.13 fixed point (`rotation` of the scenery instances)
const ROTATION_STEP = 1 / 8192;

/**
 * The section of a selected object of an NFSU, NFSU2 or NFSMW world (the edit kind "object"): its definition, the
 * meshes of its slots, its flags, and its scenery instance of the stream file (`NfsuSceneryInstance`,
 * `Nfsu2SceneryInstance`, `NfsmwSceneryInstance`: the location's `world_object_schema`) as compact fields: a value
 * typed is one change of the stream file, saved with the location. Its rotation and scale matrix as stored (2.13 fixed
 * point, row by row, each row's length the scale along that axis), editable too; its run time slots read-only
 */
@Component({
  selector: 'app-blackbox-world-object',
  templateUrl: './blackbox-world-object.component.html',
  styleUrls: ['../blackbox-world-area/blackbox-world-area.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [CompactFieldsComponent, MatTooltip],
})
export class BlackBoxWorldObjectComponent implements OnChanges, OnDestroy {
  @Input() resourceSchema?: BlockSchema;
  @Input() handle?: SpatialHandle;
  @Input() disabled?: boolean;

  // the instance's fields shown (its rotation: the matrix below, the selection's RX / RY / RZ; NFSU's, NFSU2's and
  // NFSMW's names)
  readonly instanceFields = [
    'position',
    'bounding_box_min',
    'bounding_box_max',
    'flags',
    'exclude_flags',
    'info_index',
    'preculler_index',
    'preculler_info_index',
    'lighting_context_number',
  ];
  instance: Resource | null = null;
  runTimeFields: string[] = [];
  readonly axes = ['X', 'Y', 'Z'];

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly changes = inject(ChangesService);
  private readonly main = inject(MainService);
  private readonly destroyed$ = new Subject<void>();
  private token = 0;

  constructor() {
    // the instance changed (a move, undo / redo, a value typed): read again
    this.changes.change$
      .pipe(
        filter(id => !!this.resourceIdOfHandle && isIdWithin(id, this.resourceIdOfHandle)),
        debounceTime(50),
        takeUntil(this.destroyed$),
      )
      .subscribe(() => this.load());
  }

  // the rotation matrix's row `row` as stored, null without one
  matrixRow(row: number): number[] | null {
    const rotation = this.instance?.data?.['rotation'];
    return Array.isArray(rotation) && rotation.length === 9 ? rotation.slice(row * 3, row * 3 + 3) : null;
  }

  // the length of a row: the scale of the object along that axis
  rowScale(row: number): string {
    const values = this.matrixRow(row) || [];
    return Math.hypot(...values).toFixed(3);
  }

  // a stored value shown to the precision it has
  shown(value: number): string {
    return (+(value ?? 0).toFixed(4)).toString();
  }

  // A matrix value typed: rounded to the stored precision, one change of the stream file
  setMatrixValue(index: number, input: HTMLInputElement) {
    const id = this.resourceIdOfHandle;
    const rotation = this.instance?.data?.['rotation'];
    const typed = parseFloat(input.value);
    if (!id || !Array.isArray(rotation) || this.disabled || !Number.isFinite(typed)) {
      input.value = this.shown(rotation?.[index]);
      return;
    }
    const newValue = Math.max(-4, Math.min(4 - ROTATION_STEP, Math.round(typed / ROTATION_STEP) * ROTATION_STEP));
    const oldValue = rotation[index];
    input.value = this.shown(newValue);
    if (newValue === oldValue) {
      return;
    }
    // shown at once: a value typed before the instance is read again changes from this one
    const instance = this.instance!;
    this.instance = {
      ...instance,
      data: { ...instance.data, rotation: rotation.map((x, k) => (k === index ? newValue : x)) },
    };
    this.changes
      .appendChanges({ op: 'set', id: joinId(id, `rotation/${index}`), timestamp: Date.now(), oldValue, newValue })
      .catch(err => console.warn('Could not change the rotation', err))
      // read again: refused, the value stored is shown back
      .then(() => this.load());
  }

  get details(): ObjectDetails | null {
    return (this.handle?.details as ObjectDetails) || null;
  }

  private get resourceIdOfHandle(): string | null {
    return this.handle?.resource_id || null;
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['handle'] || changes['resourceSchema']) {
      this.load();
    }
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  private async load() {
    const token = ++this.token;
    const id = this.resourceIdOfHandle;
    const schema = this.resourceSchema?.['world_object_schema'];
    let instance: Resource | null = null;
    if (id && schema) {
      try {
        instance = { id, name: '', schema, data: await this.main.api.retrieveValue(id) };
      } catch (err) {
        console.warn('Could not read the object', err);
      }
    }
    if (token === this.token) {
      this.instance = instance;
      this.runTimeFields = runTimeFieldNames(instance?.schema);
      this.cdr.markForCheck();
    }
  }
}
