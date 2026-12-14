import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { MatCard } from '@angular/material/card';

/**
 * The right side of a list editor (`ArchiveBlockUiComponent` and chunk bundles, texture packs, sound banks): the entry
 * picked in the list (`ListPanelComponent`), in a card. Its `depth` is the nesting depth of its list editor: 0 for a
 * file's, 1 for the list editor of an entry of it...
 */
@Component({
  selector: 'app-detail-pane',
  template: `<mat-card class="card"><ng-content></ng-content></mat-card>`,
  styleUrls: ['./detail-pane.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatCard],
})
export class DetailPaneComponent {
  private readonly parent = inject(DetailPaneComponent, { optional: true, skipSelf: true });
  readonly depth: number = this.parent ? this.parent.depth + 1 : 0;
}
