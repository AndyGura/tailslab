import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  computed,
  ElementRef,
  inject,
  Injectable,
  OnDestroy,
  signal,
} from '@angular/core';
import { MatIconButton } from '@angular/material/button';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { DetailPaneComponent } from '../detail-pane/detail-pane.component';

const MIN_WIDTH = 120;
// the room a dragged list leaves to the editor next to it, as the scss' max-width
const MIN_REST_WIDTH = 200;

/**
 * Which lists are hidden (`ListPanelComponent`): a list and every list outside it, by a stack of hides (each the
 * depth of the list it hid, deeper than the one before); a restore takes back the last hide only. Each file tab has its
 * own (`FileTabComponent`'s providers); the root's is of the editors outside a tab
 */
@Injectable({ providedIn: 'root' })
export class HiddenLists {
  private readonly hides = signal<number[]>([]);
  // the deepest list hidden, -1: none
  readonly depth = computed(() => this.hides().at(-1) ?? -1);

  hide(depth: number) {
    if (depth > this.depth()) {
      this.hides.update(hides => [...hides, depth]);
    }
  }

  restore() {
    this.hides.update(hides => hides.slice(0, -1));
  }

  // takes back the hides of the list at `depth` and of the lists in it
  restoreFrom(depth: number) {
    this.hides.update(hides => hides.filter(x => x < depth));
  }
}

/**
 * The left side of a list editor (`ArchiveBlockUiComponent` and chunk bundles, texture packs, sound banks; the
 * selected entry's editor is in a `DetailPaneComponent` next to it): as wide as its content (the entries' names,
 * measured by `EntryListComponent`; the title, the buttons), up to a third of the editor, or as dragged at its right
 * edge. A dragged width is kept for the session for the lists of the same depth (a file's list, the list of one of its
 * entries...); a double click on the edge fits the content again. Its hide button (`ListHideButtonComponent`, in the
 * list's title row) hides it and the lists outside it (`HiddenLists`); a tab over the left edge of the editor, laid
 * over it, shows again the lists of the last hide. A 3D editor's maximize button hides the list next to it the same way
 */
@Component({
  selector: 'app-list-panel',
  templateUrl: './list-panel.component.html',
  styleUrls: ['./list-panel.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIcon, MatTooltip],
  host: { '[class.fit]': 'width === null', '[class.collapsed]': 'hidden', '[style.width.px]': 'width' },
})
export class ListPanelComponent implements OnDestroy {
  private static readonly widths = new Map<number, number>();

  private readonly pane = inject(DetailPaneComponent, { optional: true });
  readonly depth: number = this.pane ? this.pane.depth + 1 : 0;

  readonly hiddenLists = inject(HiddenLists);
  private readonly element: ElementRef<HTMLElement> = inject(ElementRef);
  private readonly cdr = inject(ChangeDetectorRef);

  // the dragged width, null: fitting the content
  get width(): number | null {
    return ListPanelComponent.widths.get(this.depth) ?? null;
  }

  get hidden(): boolean {
    return this.depth <= this.hiddenLists.depth();
  }

  // the deepest hidden list shows the tab taking back the last hide
  get restoreTab(): boolean {
    return this.depth === this.hiddenLists.depth();
  }

  ngOnDestroy() {
    // a list leaving the page (another file opened) takes its hides with it
    this.hiddenLists.restoreFrom(this.depth);
  }

  hide() {
    this.hiddenLists.hide(this.depth);
  }

  fitContent() {
    ListPanelComponent.widths.delete(this.depth);
    this.cdr.markForCheck();
  }

  startResize(e: PointerEvent) {
    e.preventDefault();
    const host = this.element.nativeElement;
    const startX = e.clientX;
    const startWidth = host.getBoundingClientRect().width;
    const maxWidth = (host.parentElement?.getBoundingClientRect().width || window.innerWidth) - MIN_REST_WIDTH;
    const move = (m: PointerEvent) => {
      const width = Math.round(Math.min(maxWidth, Math.max(MIN_WIDTH, startWidth + m.clientX - startX)));
      ListPanelComponent.widths.set(this.depth, width);
      this.cdr.markForCheck();
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }
}

// The button hiding the list it is in and the lists outside it (`ListPanelComponent`), for the list's title row
@Component({
  selector: 'app-list-hide-button',
  template: `<button
    mat-icon-button
    class="mat-icon-button-sm-32 list-hide-button"
    [matTooltip]="tooltip"
    [attr.aria-label]="tooltip"
    (click)="$event.stopPropagation(); panel.hide()">
    <mat-icon>keyboard_double_arrow_left</mat-icon>
  </button>`,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIconButton, MatIcon, MatTooltip],
})
export class ListHideButtonComponent {
  readonly panel = inject(ListPanelComponent);

  get tooltip(): string {
    return this.panel.depth > 0 ? 'Hide the lists, this one and the ones it is in' : 'Hide the list';
  }
}
