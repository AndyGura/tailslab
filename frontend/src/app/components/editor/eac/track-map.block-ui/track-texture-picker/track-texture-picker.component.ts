import { ChangeDetectionStrategy, Component, EventEmitter, Input, Output } from '@angular/core';
import { MatTooltip } from '@angular/material/tooltip';

// A texture a track's polygon panel offers: the value the data takes for it, its image (null: none in the textures
// read), its name
export interface TrackTextureChoice {
  value: number;
  url: string | null;
  label: string;
}

/**
 * A texture of the selected terrain polygons (`TrackPolygonPropertiesBase`), a row of the polygon panel: its key, the
 * thumbnail and name of the texture they have ("Mixed" when they differ) and, opened by a click on the thumbnail, the
 * images of the track's textures (`choices`): a click on one picks it (`picked`, its value) and closes them
 */
@Component({
  selector: 'app-track-texture-picker',
  templateUrl: './track-texture-picker.component.html',
  styleUrls: ['./track-texture-picker.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip],
})
export class TrackTexturePickerComponent {
  @Input() key = 'Texture';
  // the row's tooltip: what the texture is in the game's data
  @Input() description = '';
  @Input() choices: TrackTextureChoice[] = [];
  // the value the selection has, null when the polygons differ
  @Input() value: number | null = null;
  @Input() disabled?: boolean;

  @Output() picked = new EventEmitter<number>();

  open = false;

  get current(): TrackTextureChoice | null {
    return this.choices.find(c => c.value === this.value) ?? null;
  }

  get name(): string {
    return this.value === null ? 'Mixed' : (this.current?.label ?? `${this.value} (no image)`);
  }

  toggle() {
    this.open = !this.open && !this.disabled;
  }

  pick(value: number) {
    this.open = false;
    if (value !== this.value) {
      this.picked.emit(value);
    }
  }
}
