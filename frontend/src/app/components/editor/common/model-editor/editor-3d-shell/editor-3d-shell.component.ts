import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  EventEmitter,
  inject,
  Input,
  Output,
} from '@angular/core';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { DetailPaneComponent } from '../../detail-pane/detail-pane.component';
import { HiddenLists } from '../../list-panel/list-panel.component';

export type Editor3dView = '3d' | 'data';

const MIN_SIDEBAR_WIDTH = 200;
const MAX_SIDEBAR_WIDTH = 640;

/**
 * The layout of a 3D editor, as Blender's: a header for the block (the "3D" / "Data" tabs, its actions: import, export,
 * custom actions, and maximize), under it in the 3D view a header for the view (the editing tools on the left, the view
 * options and the sidebar toggle on the right), the viewport filling the rest, a sidebar on the right (resizable, its
 * width and whether it is open kept for the next editor), a status bar. "Data" shows the block's fields instead
 * (`hasData`). With `fill` it fills its parent's height (an editor taking a whole editor area: `full-screen-editor`
 * hosts), else it has a fixed height with the page scrolling under it. In a list editor (`DetailPaneComponent`) its
 * maximize button hides the list next to it and the lists outside it, as the list's hide button (`ListPanelComponent`),
 * and shows them again; the editor of a whole file has the window already. The editor projects its parts:
 * `[shellActions]`, `[shellHeader]`, `[shellHeaderEnd]`, `[shellViewport]`, `[shellSidebar]`, `[shellStatus]`,
 * `[shellData]`; the 3D parts stay in the DOM while "Data" is shown (the viewport keeps its canvas)
 */
@Component({
  selector: 'app-editor-3d-shell',
  templateUrl: './editor-3d-shell.component.html',
  styleUrls: ['./editor-3d-shell.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIcon, MatTooltip],
  host: { '[class.fill]': 'fill' },
})
export class Editor3dShellComponent {
  private static sidebarOpen = true;
  private static sidebarWidth = 300;

  @Input() view: Editor3dView = '3d';
  @Output() viewChange = new EventEmitter<Editor3dView>();
  @Input() hasData = false;
  @Input() fill = false;

  // the list editor's pane it is in: the lists the maximize button hides
  readonly pane = inject(DetailPaneComponent, { optional: true });
  private readonly hiddenLists = inject(HiddenLists);

  private readonly cdr = inject(ChangeDetectorRef);

  get sidebarOpen(): boolean {
    return Editor3dShellComponent.sidebarOpen;
  }

  get sidebarWidth(): number {
    return Editor3dShellComponent.sidebarWidth;
  }

  get maximized(): boolean {
    return !!this.pane && this.hiddenLists.depth() >= this.pane.depth;
  }

  toggleMaximized() {
    if (this.pane) {
      if (this.maximized) {
        this.hiddenLists.restoreFrom(this.pane.depth);
      } else {
        this.hiddenLists.hide(this.pane.depth);
      }
    }
  }

  setView(view: Editor3dView) {
    if (view !== this.view) {
      this.view = view;
      this.viewChange.emit(view);
    }
  }

  toggleSidebar() {
    Editor3dShellComponent.sidebarOpen = !Editor3dShellComponent.sidebarOpen;
    this.cdr.markForCheck();
  }

  // Drags the sidebar's left edge
  startResize(e: PointerEvent) {
    e.preventDefault();
    const startX = e.clientX;
    const startWidth = this.sidebarWidth;
    const move = (m: PointerEvent) => {
      Editor3dShellComponent.sidebarWidth = Math.min(
        MAX_SIDEBAR_WIDTH,
        Math.max(MIN_SIDEBAR_WIDTH, startWidth - (m.clientX - startX)),
      );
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
