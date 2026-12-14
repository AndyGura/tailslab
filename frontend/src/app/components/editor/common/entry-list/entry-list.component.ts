import {
  AfterViewInit,
  booleanAttribute,
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  ElementRef,
  EventEmitter,
  inject,
  Input,
  OnChanges,
  OnDestroy,
  Output,
  SimpleChanges,
  ViewChild,
} from '@angular/core';
import { CdkFixedSizeVirtualScroll, CdkVirtualForOf, CdkVirtualScrollViewport } from '@angular/cdk/scrolling';
import { NgTemplateOutlet } from '@angular/common';
import { MatIcon } from '@angular/material/icon';
import { MatIconButton } from '@angular/material/button';
import { MatTooltip } from '@angular/material/tooltip';

// A row of the list: an entry, or the header of a group of them (not selectable)
export type EntryListItem = {
  // what `select` and `action` emit, what `selectedKey` is compared with; unique in the list
  key: unknown;
  label: string;
  // smaller text after the label
  detail?: string | null;
  // smaller second line
  sub?: string | null;
  // a Material icon at the left, dimmed (e.g. an entry not loaded yet) with a tooltip
  icon?: string;
  iconDimmed?: boolean;
  iconTooltip?: string;
  // the label dimmed (an entry without a name of its own, a record the game does not use)
  muted?: boolean;
  // short tag at the right (an id, a duplicate's index) with a tooltip
  badge?: string | null;
  badgeTooltip?: string;
  // a group header
  header?: boolean;
  // ids of `EntryListAction`s disabled for this row (e.g. "move up" on the first one)
  disabledActions?: string[];
};

// A button shown on every row (move, remove...)
export type EntryListAction = {
  id: string;
  icon: string;
  tooltip: string;
  color?: 'primary' | 'warn';
  className?: string;
};

export type EntryListActionEvent = { action: string; key: unknown };

// how many rows are laid out to measure the list's width
const MEASURED_ROWS = 30;

// the items with the longest texts: the widest ones, but for the letters' widths (`MEASURED_ROWS` of them make up for
// that); smaller texts count less
export function longestItems(items: EntryListItem[], count: number): EntryListItem[] {
  if (items.length <= count) {
    return items;
  }
  const length = (x: EntryListItem) =>
    Math.max(x.label.length + 0.7 * (x.detail?.length || 0), 0.7 * (x.sub?.length || 0)) + 0.7 * (x.badge?.length || 0);
  return items
    .map(item => ({ item, length: length(item) }))
    .sort((a, b) => b.length - a.length)
    .slice(0, count)
    .map(x => x.item);
}

/**
 * The list of a container's entries next to the selected one's editor: an archive's items (`ArchiveBlockUiComponent`:
 * WWWW, SHPI, BIGF, C0FB, a chunk bundle's chunks), a texture pack's textures, a sound bank's sounds, a database's
 * records (`RecordListComponent`). Only the rows in view are in the page (CDK virtual scrolling, rows of `itemSize`
 * pixels): an NFSMW stream file's 4735 chunks scroll as fast as a car's 4 parts. The items are made once by the parent
 * (labels, icons: no method calls per row and check). Up / down, page up / down, home / end move the selection over
 * the selectable rows, the selected row is scrolled into view. `maxHeight`: none, the list fills its parent's height;
 * else it is as high as its rows, up to this CSS length. Its width fits its names (`contentWidth`: its rows with the
 * longest texts laid out out of view), for a `ListPanelComponent` as wide as its content
 */
@Component({
  selector: 'app-entry-list',
  templateUrl: './entry-list.component.html',
  styleUrls: ['./entry-list.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.dense]': 'dense' },
  imports: [
    CdkVirtualScrollViewport,
    CdkFixedSizeVirtualScroll,
    CdkVirtualForOf,
    NgTemplateOutlet,
    MatIcon,
    MatIconButton,
    MatTooltip,
  ],
})
export class EntryListComponent implements OnChanges, AfterViewInit, OnDestroy {
  @Input() items: EntryListItem[] = [];
  @Input() selectedKey: unknown = null;
  @Input() actions: EntryListAction[] = [];
  @Input() itemSize = 48;
  @Input() maxHeight: string | null = null;
  // smaller text (lists of many short records)
  @Input({ transform: booleanAttribute }) dense = false;

  @Output() select = new EventEmitter<any>();
  @Output() action = new EventEmitter<EntryListActionEvent>();

  @ViewChild(CdkVirtualScrollViewport) private viewport?: CdkVirtualScrollViewport;
  @ViewChild(CdkVirtualScrollViewport, { read: ElementRef }) private viewportElement?: ElementRef<HTMLElement>;
  @ViewChild('measure') private measureElement?: ElementRef<HTMLElement>;

  private readonly cdr = inject(ChangeDetectorRef);
  private resizeObserver?: ResizeObserver;

  // the rows laid out to measure the list's width (`MEASURED_ROWS`), and that width: the widest one's with the scroll
  // bar's
  longestItems: EntryListItem[] = [];
  contentWidth: number | null = null;

  // the list's height with `maxHeight`: its rows', up to that
  get height(): string | null {
    return this.maxHeight ? `min(${this.items.length * this.itemSize}px, ${this.maxHeight})` : null;
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['items']) {
      this.longestItems = longestItems(this.items, MEASURED_ROWS);
    }
    if (changes['items'] || changes['selectedKey']) {
      // after the page is laid out with the new rows
      requestAnimationFrame(() => {
        this.viewport?.checkViewportSize();
        this.reveal();
        this.measureWidth();
      });
    }
  }

  ngAfterViewInit(): void {
    // the viewport measures its size once: a list shown in a panel laid out later (or resized) measures again
    if (this.viewportElement && typeof ResizeObserver !== 'undefined') {
      this.resizeObserver = new ResizeObserver(() => {
        this.viewport?.checkViewportSize();
        this.measureWidth();
      });
      this.resizeObserver.observe(this.viewportElement.nativeElement);
    }
    // the names in the web font, once it is loaded
    document.fonts?.ready.then(() => this.measureWidth());
  }

  ngOnDestroy(): void {
    this.resizeObserver?.disconnect();
  }

  trackItem(_: number, item: EntryListItem): unknown {
    return item.key;
  }

  isSelected(item: EntryListItem): boolean {
    return !item.header && item.key === this.selectedKey;
  }

  onAction(event: MouseEvent, action: EntryListAction, item: EntryListItem) {
    event.stopPropagation();
    this.action.emit({ action: action.id, key: item.key });
  }

  // the keys move the selection over the selectable rows
  onKey(event: KeyboardEvent) {
    const page = Math.max(1, Math.floor((this.viewport?.getViewportSize() || 0) / this.itemSize) - 1);
    const step: { [key: string]: number } = {
      ArrowDown: 1,
      ArrowUp: -1,
      PageDown: page,
      PageUp: -page,
      Home: -Infinity,
      End: Infinity,
    };
    if (!(event.key in step)) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    const selectable = this.items.filter(x => !x.header);
    if (!selectable.length) {
      return;
    }
    const at = selectable.findIndex(x => x.key === this.selectedKey);
    const next = Math.max(0, Math.min(selectable.length - 1, at < 0 ? 0 : at + step[event.key]));
    if (selectable[next].key !== this.selectedKey) {
      this.select.emit(selectable[next].key);
    }
  }

  private measureWidth() {
    const measure = this.measureElement?.nativeElement;
    const viewport = this.viewportElement?.nativeElement;
    if (!measure || !viewport) {
      return;
    }
    const width = Math.ceil(measure.getBoundingClientRect().width) + viewport.offsetWidth - viewport.clientWidth;
    if (width !== this.contentWidth) {
      this.contentWidth = width;
      this.cdr.markForCheck();
    }
  }

  // the selected row scrolled into view (when it is out of it)
  private reveal() {
    if (!this.viewport) {
      return;
    }
    const index = this.items.findIndex(x => this.isSelected(x));
    if (index < 0) {
      return;
    }
    const offset = this.viewport.measureScrollOffset('top');
    const size = this.viewport.getViewportSize();
    const top = index * this.itemSize;
    if (top < offset) {
      this.viewport.scrollToOffset(top);
    } else if (size > 0 && top + this.itemSize > offset + size) {
      this.viewport.scrollToOffset(top + this.itemSize - size);
    }
  }
}
