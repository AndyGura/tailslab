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
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTooltip } from '@angular/material/tooltip';
import { Subject, takeUntil } from 'rxjs';
import { ChangesService } from '../../../../../services/changes.service';
import { MainService } from '../../../../../services/main.service';
import { BlockData } from '../../../types';
import { SpatialHandle } from '../../../common/spatial-edit/spatial-edit.types';

// One selected racing line point as the panel tells it: the path point's widths and offset
export interface Nfs6AimPointInfo {
  name: string;
  index: number;
  offset: number;
  left: number;
  right: number;
  speed: number;
}

// What the panel says of an offset: where it puts the AI's aim point across the road, and a warning when it is off the
// drivable area (the reader of the widths, 0x4c6fe0, keeps 0 for a wrong-signed one)
export function nfs6AimMeaning(point: Nfs6AimPointInfo): { text: string; warning: string | null } {
  const left = Math.max(point.left, 0);
  const right = Math.min(point.right, 0);
  const side =
    Math.abs(point.offset) < 0.05
      ? 'on the centre'
      : `${Math.abs(point.offset).toFixed(1)} m ${point.offset > 0 ? 'left' : 'right'} of the centre`;
  const toEdge =
    point.offset >= 0
      ? `${Math.max(left - point.offset, 0).toFixed(1)} m to the left edge`
      : `${Math.max(point.offset - right, 0).toFixed(1)} m to the right edge`;
  const outside = point.offset > left || point.offset < right;
  return {
    text: `${side}, ${toEdge}`,
    warning: outside
      ? `Aims ${(point.offset > left ? point.offset - left : right - point.offset).toFixed(1)} m off the road's edge`
      : null,
  };
}

/**
 * The "Racing line" section of the NFS Hot Pursuit 2 PC track viewer (`handleComponent` of `NFS6_TRACK_ADAPTER`, shown
 * for any selection of the kind `aim_point`): what the selected point's offset means across its road, a warning when
 * the AI would aim off the road, the falloff (the points next to a dragged one follow it, softly) and the actions on
 * the selected points: smooth, centre, mirror and bend to the inside of the corner (`spatialAction`, one change each)
 */
@Component({
  selector: 'app-nfs6-aim-point',
  templateUrl: './nfs6-aim-point.component.html',
  styleUrls: ['./nfs6-aim-point.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIcon, MatTooltip],
})
export class Nfs6AimPointComponent implements OnChanges, OnDestroy {
  @Input() resourceId?: string;
  @Input() data?: BlockData;
  @Input() kind?: string;
  @Input() disabled: boolean | undefined = false;
  @Input() selection: SpatialHandle[] = [];

  falloff = 0;
  busy = false;
  private falloffLoaded: string | null = null;

  private readonly main = inject(MainService);
  private readonly changes = inject(ChangesService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly destroyed$ = new Subject<void>();

  constructor() {
    this.changes.change$.pipe(takeUntil(this.destroyed$)).subscribe(() => this.cdr.markForCheck());
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['resourceId'] && this.resourceId && this.resourceId !== this.falloffLoaded) {
      this.falloffLoaded = this.resourceId;
      this.loadFalloff();
    }
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  // The path point of each selected racing line point (ids "<path>/<point>")
  get points(): Nfs6AimPointInfo[] {
    const paths: any[] = this.data?.['road_paths']?.paths || [];
    return this.selection
      .map(handle => {
        const [path, index] = handle.id.split('/').map(Number);
        const point = paths[path]?.points?.[index];
        return point
          ? {
              name: paths[path].name || `Path ${path}`,
              index,
              offset: point.aim_offset,
              left: point.left_width,
              right: point.right_width,
              speed: point.target_speed,
            }
          : null;
      })
      .filter((p): p is Nfs6AimPointInfo => !!p);
  }

  get one(): Nfs6AimPointInfo | null {
    const points = this.points;
    return points.length === 1 ? points[0] : null;
  }

  get meaning(): { text: string; warning: string | null } | null {
    const one = this.one;
    return one ? nfs6AimMeaning(one) : null;
  }

  // How many of the selected points aim off the road
  get outside(): number {
    return this.points.filter(p => nfs6AimMeaning(p).warning).length;
  }

  private async loadFalloff() {
    try {
      const result = await this.main.api.spatialAction(this.resourceId!, 'aim_point', 'falloff', {});
      this.falloff = result?.points ?? 0;
      this.cdr.markForCheck();
    } catch {
      // the falloff stays 0
    }
  }

  async setFalloff(value: string) {
    const points = Math.max(0, Math.min(30, Math.round(Number(value)) || 0));
    this.falloff = points;
    try {
      await this.main.api.spatialAction(this.resourceId!, 'aim_point', 'falloff', { points });
    } catch (err: any) {
      this.snackBar.open(`Could not set the falloff: ${err?.errorText || err?.message || err}`, 'OK', {
        duration: 5000,
      });
    }
    this.cdr.markForCheck();
  }

  async act(action: 'smooth' | 'centre' | 'mirror' | 'apex') {
    if (!this.resourceId || !this.selection.length || this.busy) {
      return;
    }
    this.busy = true;
    this.cdr.markForCheck();
    try {
      // the edits made just before it reach the backend first
      await this.main.changes.settled();
      await this.main.api.spatialAction(this.resourceId, 'aim_point', action, { ids: this.selection.map(h => h.id) });
    } catch (err: any) {
      this.snackBar.open(`Could not change the racing line: ${err?.errorText || err?.message || err}`, 'OK', {
        duration: 5000,
      });
    } finally {
      this.busy = false;
      this.cdr.markForCheck();
    }
  }
}
