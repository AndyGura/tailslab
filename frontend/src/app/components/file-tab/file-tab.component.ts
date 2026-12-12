import { ChangeDetectionStrategy, Component, inject, Input, OnChanges } from '@angular/core';
import { FileTab } from '../../services/open-files.service';
import { FileTabContext } from '../../services/file-tab-context';
import { HiddenLists } from '../editor/common/list-panel/list-panel.component';

// The editor of a file open in a tab, kept while another tab shows (hidden then: `active` false), with the lists its
// editors hid (`HiddenLists`) of its own
@Component({
  selector: 'app-file-tab',
  template: `
    <div class="scroll-bounds-snapper"></div>
    @if (tab.resource || tab.error) {
      <app-editor [resourceOrError]="tab.resource || tab.error" [hideName]="true"></app-editor>
    } @else {
      <div class="loading">Loading {{ tab.path }}…</div>
    }
    <div class="scroll-bounds-snapper"></div>
  `,
  styles: [
    `
      :host {
        display: contents;
      }
      .loading {
        padding: 16px;
        opacity: 0.7;
      }
    `,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  providers: [FileTabContext, HiddenLists],
  standalone: false,
})
export class FileTabComponent implements OnChanges {
  @Input({ required: true }) tab!: FileTab;
  @Input() active = true;

  private readonly context = inject(FileTabContext);

  ngOnChanges() {
    if (this.context.active$.value !== this.active) {
      this.context.active$.next(this.active);
    }
  }
}
