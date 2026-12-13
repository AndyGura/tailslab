import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  EventEmitter,
  inject,
  Input,
  Output,
} from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatIcon } from '@angular/material/icon';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTooltip } from '@angular/material/tooltip';
import { firstValueFrom } from 'rxjs';
import { MainService } from '../../../../../services/main.service';
import { SpatialEditKind } from '../../../common/spatial-edit/spatial-edit.types';
import { NFSU_ROUTE_TEXTS, TrackRouteInfo, TrackRouteTexts } from '../track-map-adapters';
import { SaveTrackDialogComponent } from './save-track.dialog.component';

/**
 * The "Route" section of the track viewer in an edit mode with `route` (a world's race route, `TrackRouteInfo`): its
 * points and length, a loop or not, reversed, started at the selected point, the selected points deleted (each one
 * change: `spatialAction`), whether a double-click snaps the new point to the roads, and the race saved as another race
 * of the game (`trackSlots`, `saveTrack`; the opened race itself is saved with Save)
 */
@Component({
  selector: 'app-track-route-panel',
  templateUrl: './track-route-panel.component.html',
  styleUrls: ['./track-route-panel.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIcon, MatTooltip],
})
export class TrackRoutePanelComponent {
  @Input() resourceId?: string;
  @Input() kind?: SpatialEditKind;
  @Input() info: TrackRouteInfo | null = null;
  // the ids of the selected route points
  @Input() selectedIds: string[] = [];
  @Input() disabled: boolean | undefined = false;
  @Input() snap = true;
  @Output() snapChange = new EventEmitter<boolean>();
  // the points to select after an action
  @Output() selectIds = new EventEmitter<string[]>();

  busy = false;

  private readonly mainService = inject(MainService);
  private readonly dialog = inject(MatDialog);
  private readonly snackBar = inject(MatSnackBar);
  private readonly cdr = inject(ChangeDetectorRef);

  get texts(): TrackRouteTexts {
    return this.info?.texts || NFSU_ROUTE_TEXTS;
  }

  get lengthText(): string {
    const length = this.info?.length || 0;
    return length >= 1000 ? `${(length / 1000).toFixed(2)} km` : `${length.toFixed(0)} m`;
  }

  async setClosed(closed: boolean) {
    await this.run('close', { closed });
  }

  async reverse() {
    await this.run('reverse', {});
  }

  async startAtSelected() {
    if (this.selectedIds.length === 1) {
      await this.run('start', { id: this.selectedIds[0] });
    }
  }

  async deleteSelected() {
    if (this.selectedIds.length) {
      await this.run('delete', { ids: this.selectedIds });
    }
  }

  // an action of the route kind, one change; its error shown
  private async run(action: string, args: { [key: string]: any }) {
    if (!this.resourceId || !this.kind || this.busy) {
      return;
    }
    this.busy = true;
    this.cdr.markForCheck();
    try {
      // the edits made just before it reach the backend first
      await this.mainService.changes.settled();
      const result = await this.mainService.api.spatialAction(this.resourceId, this.kind.kind, action, args);
      this.selectIds.emit(result.ids || []);
    } catch (err: any) {
      this.snackBar.open(`Could not change the route: ${err?.errorText || err?.message || err}`, 'OK', {
        duration: 5000,
      });
    } finally {
      this.busy = false;
      this.cdr.markForCheck();
    }
  }

  // the race as another race of the game: picked in a dialog listing the races of its kind
  async saveAsRace() {
    if (!this.resourceId) {
      return;
    }
    const noun = this.texts.noun;
    let slots;
    try {
      // the edits made just before it reach the backend first: the race saved has them
      await this.mainService.changes.settled();
      slots = await this.mainService.api.trackSlots(this.resourceId);
    } catch (err: any) {
      this.snackBar.open(`Could not list the ${noun}s to save as: ${err?.errorText || err?.message || err}`, 'OK', {
        duration: 8000,
      });
      return;
    }
    const race: number | undefined = await firstValueFrom(
      this.dialog
        .open(SaveTrackDialogComponent, {
          data: { slots, closed: !!this.info?.closed, texts: this.texts },
          width: '560px',
          maxWidth: '95vw',
        })
        .afterClosed(),
    );
    if (race == null) {
      return;
    }
    try {
      await this.mainService.changes.settled();
      const result = await this.mainService.api.saveTrack(this.resourceId, race);
      this.snackBar.open(`Saved ${noun} ${race}: ${result.files.map(f => f.split(/[\\/]/).pop()).join(', ')}`, 'OK', {
        duration: 5000,
      });
    } catch (err: any) {
      this.snackBar.open(`Could not save ${noun} ${race}: ${err?.errorText || err?.message || err}`, 'OK', {
        duration: 8000,
      });
    }
  }
}
