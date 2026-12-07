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
import { Euler, MathUtils, Quaternion, Vector3 } from 'three';
import { SpatialEditController, SpatialSnap } from '../spatial-edit.controller';
import { SpatialEditKind, SpatialHandle } from '../spatial-edit.types';
import { MatTooltip } from '@angular/material/tooltip';
import { MatIcon } from '@angular/material/icon';
import { FormsModule } from '@angular/forms';
import { UpperCasePipe } from '@angular/common';

// The selection of a 3D editor: its transform (typed values are moves too: the centre of several handles moves them
// all), how far the file's precision snapped the last move, focus / to centre / deselect
@Component({
  selector: 'app-spatial-selection-panel',
  templateUrl: './spatial-selection-panel.component.html',
  styleUrls: ['./spatial-selection-panel.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, MatIcon, FormsModule, UpperCasePipe],
})
export class SpatialSelectionPanelComponent implements OnChanges, OnDestroy {
  @Input() activeKind: SpatialEditKind | null = null;
  @Input() controller: SpatialEditController | null = null;
  @Output() focusSelected = new EventEmitter<void>();

  selection: SpatialHandle[] = [];
  polygons: SpatialHandle[] = [];
  snap: SpatialSnap | null = null;
  committing = false;
  // the selected transform shown in the inputs: position (the centre of several handles), rotation in degrees (one
  // handle with a rotation only; yaw only for a kind turning around z)
  position: [number, number, number] = [0, 0, 0];
  rotationDegrees: [number, number, number] = [0, 0, 0];

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly controllerChanged$ = new Subject<void>();

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['controller']) {
      this.controllerChanged$.next();
      const c = this.controller;
      if (c) {
        merge(c.selection$, c.polygonSelection$, c.snap$, c.committing$)
          .pipe(takeUntil(this.controllerChanged$))
          .subscribe(() => {
            this.selection = c.selection$.value;
            this.polygons = c.polygonSelection$.value;
            this.snap = c.snap$.value;
            this.committing = c.committing$.value;
            this.updateInputs();
            this.cdr.markForCheck();
          });
      }
    }
  }

  ngOnDestroy(): void {
    this.controllerChanged$.next();
    this.controllerChanged$.complete();
  }

  get yawOnly(): boolean {
    return this.activeKind?.rotate_axes === 'z';
  }

  get canTranslate(): boolean {
    return !!this.activeKind?.translate_axes;
  }

  // the rotation of several handles (and of handles without one) is turned with the gizmo only
  get showRotation(): boolean {
    return !!this.activeKind?.rotate_axes && this.selection.length === 1 && !!this.selection[0].rotation;
  }

  get polygonMode(): boolean {
    return !!this.activeKind?.polygons_of;
  }

  get selectionLabel(): string {
    if (this.polygonMode) {
      return this.polygons.length === 1
        ? this.polygons[0].label
        : `${this.polygons.length} polygons, ${this.selection.length} vertices (centre)`;
    }
    return this.selection.length === 1 ? this.selection[0].label : `${this.selection.length} selected (centre)`;
  }

  axisEditable(axis: string, rotation: boolean): boolean {
    return (
      !this.committing && !!(rotation ? this.activeKind?.rotate_axes : this.activeKind?.translate_axes)?.includes(axis)
    );
  }

  deselect() {
    this.controller?.select([]);
  }

  async moveToCentre() {
    await this.controller?.moveSelectionToCentre();
  }

  focus() {
    if (this.selection.length) {
      this.focusSelected.emit();
    }
  }

  // a value typed in: the new transform goes to the data like a gizmo move
  async applyInputs() {
    if (!this.controller || !this.selection.length) {
      return;
    }
    const position = new Vector3(...this.position.map(v => +v || 0));
    let rotation: Quaternion | null = null;
    if (this.showRotation) {
      const [x, y, z] = this.rotationDegrees.map(v => MathUtils.degToRad(+v || 0));
      rotation = new Quaternion().setFromEuler(new Euler(x, y, z, 'XYZ'));
    }
    await this.controller.moveSelection(position, rotation);
  }

  snapText(snap: SpatialSnap): string {
    const parts = [];
    if (snap.distance > 1e-4) {
      parts.push(snap.distance < 1 ? `${(snap.distance * 1000).toFixed(1)} mm` : `${snap.distance.toFixed(3)} m`);
    }
    if (snap.angle > 1e-4) {
      parts.push(`${MathUtils.radToDeg(snap.angle).toFixed(2)}°`);
    }
    return parts.join(', ');
  }

  private updateInputs() {
    const handle = this.selection[0];
    if (!handle || !this.controller) {
      return;
    }
    this.position = this.controller.pivotPosition.toArray().map(v => +v.toFixed(4)) as [number, number, number];
    const euler = new Euler().setFromQuaternion(new Quaternion().fromArray(handle.rotation || [0, 0, 0, 1]), 'XYZ');
    this.rotationDegrees = [euler.x, euler.y, euler.z].map(v => +MathUtils.radToDeg(v).toFixed(2)) as [
      number,
      number,
      number,
    ];
  }
}
