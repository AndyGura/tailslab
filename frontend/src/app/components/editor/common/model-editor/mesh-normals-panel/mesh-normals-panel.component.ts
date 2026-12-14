import { ChangeDetectionStrategy, ChangeDetectorRef, Component, inject, Input } from '@angular/core';
import { UpperCasePipe } from '@angular/common';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { MainService } from '../../../../../services/main.service';
import { handleNormals, MeshNormalRequest, SpatialHandle } from '../../spatial-edit/spatial-edit.types';

// decimals of the normal components shown
const DECIMALS = 4;

const rounded = (value: number): number => Math.round(value * 10 ** DECIMALS) / 10 ** DECIMALS;

/**
 * The model editor's section of vertex normals (an edit kind with `normals`, `MeshSpatialEditable.mesh_has_normals`):
 * the normal of the selected vertices typed (made a unit vector by the backend; a vertex with split normals has the
 * component changed in each of them), the normals recalculated from the polygons (`mesh_auto_normals`) of the selected
 * vertices (of the selected polygons' vertices), of all without a selection. Each is one undoable change; the handles
 * and the model are loaded again after it
 */
@Component({
  selector: 'app-mesh-normals-panel',
  templateUrl: './mesh-normals-panel.component.html',
  styleUrls: ['./mesh-normals-panel.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIcon, MatTooltip, UpperCasePipe],
})
export class MeshNormalsPanelComponent {
  @Input() resourceId?: string;
  // the selected vertices (handles with `normal`)
  @Input() selection: SpatialHandle[] = [];
  // the normals of the selection are typed (vertex mode), else only recalculated (polygon mode)
  @Input() editable = true;
  @Input() disabled?: boolean;

  busy = false;

  private readonly mainService = inject(MainService);
  private readonly cdr = inject(ChangeDetectorRef);

  // each component the selected vertices' normals share, null where they differ
  get normal(): (number | null)[] {
    const normals = this.selection.flatMap(handleNormals);
    return [0, 1, 2].map(i => {
      const values = normals.map(n => rounded(n[i]));
      return values.length && values.every(v => v === values[0]) ? values[0] : null;
    });
  }

  // component `axis` of every selected vertex's normal; the value shown changes nothing (an input left after the
  // normal it set was scaled to length 1 reports the shown, rounded value again)
  async setComponent(axis: number, value: number) {
    if (!this.resourceId || this.disabled || Number.isNaN(value) || rounded(value) === this.normal[axis]) {
      return;
    }
    const set = (normal: [number, number, number]): [number, number, number] => {
      const changed = [...normal] as [number, number, number];
      changed[axis] = value;
      return changed;
    };
    const normals: MeshNormalRequest[] = this.selection
      .filter(h => handleNormals(h).length)
      .map(h => (h.normals ? { id: h.id, normals: h.normals.map(set) } : { id: h.id, normal: set(h.normal!) }));
    await this.run(() => this.mainService.api.meshNormals(this.resourceId!, normals));
  }

  async autoNormals() {
    if (!this.resourceId || this.disabled) {
      return;
    }
    const vertices = this.selection.length ? this.selection.map(h => h.id) : null;
    await this.run(() => this.mainService.api.meshAutoNormals(this.resourceId!, vertices));
  }

  private async run(call: () => Promise<unknown>) {
    this.busy = true;
    this.cdr.markForCheck();
    try {
      await call();
    } catch (err) {
      console.error('Could not change the normals', err);
    } finally {
      this.busy = false;
      this.cdr.markForCheck();
    }
  }
}
