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
import { Subject, takeUntil } from 'rxjs';
import { SpatialEditController } from '../spatial-edit.controller';
import { SpatialEditKind } from '../spatial-edit.types';
import { SpatialEditToolbarComponent } from '../spatial-edit-toolbar/spatial-edit-toolbar.component';
import { SpatialSelectionPanelComponent } from '../spatial-selection-panel/spatial-selection-panel.component';

// The editor panel of a 3D viewport, as an overlay: edit mode and gizmo mode (`SpatialEditToolbarComponent`), the
// selection's transform (`SpatialSelectionPanelComponent`) and hints
@Component({
  selector: 'app-spatial-edit-panel',
  templateUrl: './spatial-edit-panel.component.html',
  styleUrls: ['./spatial-edit-panel.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [SpatialEditToolbarComponent, SpatialSelectionPanelComponent],
})
export class SpatialEditPanelComponent implements OnChanges, OnDestroy {
  @Input() kinds: SpatialEditKind[] = [];
  @Input() activeKind: SpatialEditKind | null = null;
  @Input() controller: SpatialEditController | null = null;
  // chunks being written again / reloaded after an edit
  @Input() rebuilding: number = 0;
  @Output() activeKindChange = new EventEmitter<SpatialEditKind | null>();
  @Output() focusSelected = new EventEmitter<void>();

  selected = false;

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly controllerChanged$ = new Subject<void>();

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['controller']) {
      this.controllerChanged$.next();
      this.controller?.selection$.pipe(takeUntil(this.controllerChanged$)).subscribe(selection => {
        this.selected = selection.length > 0;
        this.cdr.markForCheck();
      });
    }
  }

  ngOnDestroy(): void {
    this.controllerChanged$.next();
    this.controllerChanged$.complete();
  }
}
