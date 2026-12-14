import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  EventEmitter,
  inject,
  Input,
  OnChanges,
  OnDestroy,
  Output,
  SimpleChanges,
} from '@angular/core';
import { merge, Subject, takeUntil } from 'rxjs';
import { GizmoMode, SpatialEditController } from '../spatial-edit.controller';
import { SpatialEditKind } from '../spatial-edit.types';
import { MatTooltip } from '@angular/material/tooltip';
import { MatIcon } from '@angular/material/icon';
import { MatProgressSpinner } from '@angular/material/progress-spinner';

// Material icons of the known kinds, others get a generic one
const KIND_ICONS: { [kind: string]: string } = {
  prop: 'park',
  terrain_vertex: 'terrain',
  terrain: 'terrain',
  terrain_polygon: 'pentagon',
  road_point: 'timeline',
  vertex: 'scatter_plot',
  polygon: 'pentagon',
  dummy: 'adjust',
};

// The edit mode of a 3D editor (view only, or one of the spatial edit kinds the block declares), the gizmo mode, and
// whether a move is being written. `layout`: 'panel' puts the modes and the tools on rows of their own (a viewport
// overlay), 'bar' all in one row (an editor's header)
@Component({
  selector: 'app-spatial-edit-toolbar',
  templateUrl: './spatial-edit-toolbar.component.html',
  styleUrls: ['./spatial-edit-toolbar.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, MatIcon, MatProgressSpinner],
  host: { '[class.bar]': "layout === 'bar'" },
})
export class SpatialEditToolbarComponent implements OnChanges, OnDestroy {
  @Input() kinds: SpatialEditKind[] = [];
  @Input() activeKind: SpatialEditKind | null = null;
  @Input() controller: SpatialEditController | null = null;
  // chunks being written again / reloaded after an edit
  @Input() rebuilding: number = 0;
  @Input() layout: 'panel' | 'bar' = 'panel';
  // keyboard shortcuts shown in the tooltips: of the modes (in the order of View, then the kinds), of the gizmo modes
  @Input() modeKeys: string[] = [];
  @Output() activeKindChange = new EventEmitter<SpatialEditKind | null>();

  committing = false;
  gizmoMode: GizmoMode = 'translate';

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly controllerChanged$ = new Subject<void>();

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['controller']) {
      this.controllerChanged$.next();
      const c = this.controller;
      if (c) {
        merge(c.committing$, c.gizmoMode$)
          .pipe(takeUntil(this.controllerChanged$))
          .subscribe(() => {
            this.committing = c.committing$.value;
            this.gizmoMode = c.gizmoMode$.value;
            this.cdr.markForCheck();
          });
      }
    }
  }

  ngOnDestroy(): void {
    this.controllerChanged$.next();
    this.controllerChanged$.complete();
  }

  kindIcon(kind: SpatialEditKind): string {
    return kind.icon || KIND_ICONS[kind.kind] || 'control_camera';
  }

  modeTooltip(text: string, index: number): string {
    const key = this.modeKeys[index];
    return key ? `${text} (${key})` : text;
  }

  get canTranslate(): boolean {
    return !!this.activeKind?.translate_axes;
  }

  get canRotate(): boolean {
    return !!this.activeKind?.rotate_axes;
  }

  setKind(kind: SpatialEditKind | null) {
    if (kind !== this.activeKind) {
      this.activeKindChange.emit(kind);
    }
  }

  setGizmoMode(mode: GizmoMode) {
    this.controller?.setGizmoMode(mode);
  }
}
