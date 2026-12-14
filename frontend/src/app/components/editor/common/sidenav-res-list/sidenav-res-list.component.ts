import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import { Resource, ResourceError } from '../../types';
import { fileFormatIcon } from '../../../../utils/file-format-icon';
import { EditorComponent } from '../../editor.component';
import { EntryListComponent, EntryListItem } from '../entry-list/entry-list.component';
import { ListHideButtonComponent, ListPanelComponent } from '../list-panel/list-panel.component';
import { DetailPaneComponent } from '../detail-pane/detail-pane.component';

// Resources by name (a sound bank's sounds) in `EntryListComponent`, the selected one in its editor next to it
// (`ListPanelComponent`, `DetailPaneComponent`)
@Component({
  selector: 'app-sidenav-res-list',
  templateUrl: './sidenav-res-list.component.html',
  styleUrls: ['./sidenav-res-list.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [EntryListComponent, ListPanelComponent, ListHideButtonComponent, DetailPaneComponent, EditorComponent],
})
export class SidenavResListComponent {
  // what the resources are, the list's title
  @Input() label = 'Resources';

  _resources: { [key: string]: Resource | ResourceError } = {};
  get resources(): { [key: string]: Resource | ResourceError } {
    return this._resources;
  }

  // the resources' rows: their name and the icon of their block
  rows: EntryListItem[] = [];

  @Input() set resources(value: { [key: string]: Resource | ResourceError }) {
    this._resources = value;
    this.rows = Object.entries(value).map(([key, resource]) => ({
      key,
      label: key,
      icon: resource.schema ? fileFormatIcon(resource.schema.block_class_mro) : 'error',
    }));
    if (!this.selectedValue || !Object.keys(value).includes(this.selectedValue)) {
      this.selectedValue = Object.keys(value).length > 0 ? Object.keys(value)[0] : null;
    }
  }

  private _selectedValue: string | null = null;
  public set selectedValue(value: string | null) {
    this._selectedValue = value;
  }

  public get selectedValue(): string | null {
    return this._selectedValue;
  }
}
