import { ChangeDetectionStrategy, Component, inject, OnChanges, SimpleChanges } from '@angular/core';
import { GuiComponent } from '../../gui.component';
import { BehaviorSubject } from 'rxjs';
import { MatLabel } from '@angular/material/select';
import { MatTooltip } from '@angular/material/tooltip';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { BlockActionsComponent } from '../../common/block-actions/block-actions.component';
import { CompoundBlockUiComponent } from '../../library/compound.block-ui/compound.block-ui.component';
import { AsyncPipe } from '@angular/common';
import { LinkedFilesComponent } from '../../common/linked-files/linked-files.component';

@Component({
  selector: 'app-eacs-audio-block-ui',
  templateUrl: './eacs-audio.block-ui.component.html',
  styleUrls: ['./eacs-audio.block-ui.component.scss'],
  changeDetection: ChangeDetectionStrategy.Eager,
  imports: [
    MatLabel,
    MatTooltip,
    MatProgressSpinner,
    BlockActionsComponent,
    CompoundBlockUiComponent,
    AsyncPipe,
    LinkedFilesComponent,
  ],
})
export class EacsAudioBlockUiComponent extends GuiComponent implements OnChanges {
  audioUrl$: BehaviorSubject<string | null> = new BehaviorSubject<string | null>(null);

  ngOnChanges(changes: SimpleChanges): void {
    if (changes.hasOwnProperty('resourceId') || changes.hasOwnProperty('resourceData')) {
      this.loadAudio();
    }
  }

  // the WAV of the export (of interactive music the play-through, by its linked music map)
  loadAudio() {
    this.audioUrl$.next(null);
    const resourceId = this.resourceId;
    if (resourceId) {
      this.mainService.api.serializeResource(resourceId).then(paths => {
        if (resourceId === this.resourceId) {
          this.audioUrl$.next(paths.find(x => x.endsWith('.wav')) || null);
        }
      });
    }
  }
}
