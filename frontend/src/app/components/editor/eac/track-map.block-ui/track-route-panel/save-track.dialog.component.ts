import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButton } from '@angular/material/button';
import { TrackSlot } from '../../../common/spatial-edit/spatial-edit.types';
import { NFSU_ROUTE_TEXTS, TrackRouteTexts } from '../track-map-adapters';

/**
 * Picks the race a world's race is saved as (`TrackSlot`s of its kind: a loop the circuits, else the sprints; the
 * game's words `texts`); the opened race is left out (Save writes it). A race whose file exists is overwritten after a
 * second click. Closes with the race number
 */
@Component({
  selector: 'app-save-track-dialog',
  templateUrl: './save-track.dialog.component.html',
  styleUrls: ['./save-track.dialog.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatDialogModule, MatButton],
})
export class SaveTrackDialogComponent {
  readonly data: { slots: TrackSlot[]; closed: boolean; texts?: TrackRouteTexts } = inject(MAT_DIALOG_DATA);
  readonly texts: TrackRouteTexts = this.data.texts || NFSU_ROUTE_TEXTS;
  readonly saveHint = this.texts.saveHint.replace(
    '{kind}',
    this.data.closed ? this.texts.loopKind : this.texts.openKind,
  );
  readonly dialogRef = inject(MatDialogRef<SaveTrackDialogComponent>);
  readonly slots = this.data.slots.filter(s => !s.current);
  selected: TrackSlot | null = null;
  // the overwrite of an existing race's files confirmed
  confirmed = false;

  pick(slot: TrackSlot) {
    this.selected = slot;
    this.confirmed = false;
  }

  fileName(path: string): string {
    return path.split(/[\\/]/).pop() || path;
  }

  save() {
    if (!this.selected) {
      return;
    }
    if (this.selected.exists && !this.confirmed) {
      this.confirmed = true;
      return;
    }
    this.dialogRef.close(this.selected.race);
  }
}
