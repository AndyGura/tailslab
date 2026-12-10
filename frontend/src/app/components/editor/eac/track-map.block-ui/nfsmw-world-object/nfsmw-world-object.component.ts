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
import { BlockSchema, Resource } from '../../../types';
import { ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { CompactFieldsComponent } from '../../../common/compact-fields/compact-fields.component';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';

// what an object handle of an NFSMW world tells about it (resources/blackbox/maps/nfsmw_world_spatial.py)
interface ObjectDetails {
  section: string;
  scenery: number | null;
  instance: number;
  definition: string | null;
  meshes: (string | null)[];
  radius: number | null;
  flags: string[];
}

// the slots of a definition's meshes (`NfsmwSceneryInfo.mesh_ids`)
const SLOT_NAMES = ['Full detail', 'Fallback', 'Low detail', 'Reflections'];

/**
 * The section of a selected object of an NFSMW world (the edit kind "object"): its definition, the meshes of its slots,
 * its flags, and its scenery instance of the stream file (`NfsmwSceneryInstance`, the location's `world_object_schema`)
 * as compact fields: a value typed is one change of the stream file, saved with the location
 */
@Component({
  selector: 'app-nfsmw-world-object',
  templateUrl: './nfsmw-world-object.component.html',
  styleUrls: ['../nfsmw-world-area/nfsmw-world-area.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [CompactFieldsComponent],
})
export class NfsmwWorldObjectComponent implements OnChanges, OnDestroy {
  @Input() resourceSchema?: BlockSchema;
  @Input() handle?: SpatialHandle;
  @Input() disabled?: boolean;

  readonly slotNames = SLOT_NAMES;
  // the instance's fields shown (its rotation: the selection's RX / RY / RZ)
  readonly instanceFields = [
    'position',
    'bounding_box_min',
    'bounding_box_max',
    'exclude_flags',
    'info_index',
    'preculler_info_index',
    'lighting_context_number',
  ];
  instance: Resource | null = null;

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly changes = inject(ChangesService);
  private readonly main = inject(MainService);
  private readonly destroyed$ = new Subject<void>();
  private token = 0;

  constructor() {
    // the instance changed (a move, undo / redo, a value typed): read again
    this.changes.change$
      .pipe(
        takeUntil(this.destroyed$),
        filter(id => !!this.resourceIdOfHandle && id.startsWith(this.resourceIdOfHandle)),
        debounceTime(50),
      )
      .subscribe(() => this.load());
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
      this.cdr.markForCheck();
    }
  }
}
