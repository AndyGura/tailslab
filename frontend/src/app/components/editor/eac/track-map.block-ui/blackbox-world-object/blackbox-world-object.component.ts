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

/**
 * The section of a selected object of an NFSU2 or NFSMW world (the edit kind "object"): its definition, the meshes of
 * its slots, its flags, and its scenery instance of the stream file (`Nfsu2SceneryInstance`, `NfsmwSceneryInstance`:
 * the location's `world_object_schema`) as compact fields: a value typed is one change of the stream file, saved with
 * the location
 */
@Component({
  selector: 'app-blackbox-world-object',
  templateUrl: './blackbox-world-object.component.html',
  styleUrls: ['../blackbox-world-area/blackbox-world-area.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [CompactFieldsComponent],
})
export class BlackBoxWorldObjectComponent implements OnChanges, OnDestroy {
  @Input() resourceSchema?: BlockSchema;
  @Input() handle?: SpatialHandle;
  @Input() disabled?: boolean;

  // the instance's fields shown (its rotation: the selection's RX / RY / RZ; NFSU2's and NFSMW's names)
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
