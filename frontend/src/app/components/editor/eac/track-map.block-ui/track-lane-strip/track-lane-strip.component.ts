import { Component, EventEmitter, Input, Output } from '@angular/core';
import { MatTooltip } from '@angular/material/tooltip';

/**
 * The lanes of a road slice across the road, left to right, as numbered toggles in a track area panel: an open lane
 * lit, a gap before the first lane right of the slice line (`centre`), lanes just outside the road dimmed (`outside`).
 * A click toggles a lane (`toggle`); the panel writes the game's bits (NFS2 `open_lanes`, NFS4 `lane_open_bits`, NFS5
 * `lane_bits`)
 */
@Component({
  selector: 'app-track-lane-strip',
  template: `
    @for (lane of lanes; track lane) {
      <button
        class="lane"
        type="button"
        [class.open]="isOpen(lane)"
        [class.centre]="lane === centre"
        [class.outside]="outside(lane)"
        [disabled]="disabled"
        [matTooltip]="title(lane) + ': ' + (isOpen(lane) ? 'open' : 'closed')"
        (click)="toggle.emit(lane)">
        {{ lane }}
      </button>
    }
  `,
  styleUrls: ['./track-lane-strip.component.scss'],
  // checked with its panel (not OnPush): the lanes' state comes from functions whose results change with the slice,
  // an undo / redo or a click, none of its inputs changing
  imports: [MatTooltip],
})
export class TrackLaneStripComponent {
  // the lane numbers, left to right
  @Input() lanes: number[] = [];
  // the first lane right of the slice line
  @Input() centre: number | null = null;
  @Input() isOpen: (lane: number) => boolean = () => false;
  @Input() title: (lane: number) => string = lane => `Lane ${lane}`;
  @Input() outside: (lane: number) => boolean = () => false;
  @Input() disabled?: boolean;
  @Output() toggle = new EventEmitter<number>();
}
