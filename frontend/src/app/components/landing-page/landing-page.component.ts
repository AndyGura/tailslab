import { Component, ChangeDetectionStrategy } from '@angular/core';
import { ApiDelegateService } from '../../services/api/api-delegate.service';

import { MatDialog } from '@angular/material/dialog';
import { NewFileDialogComponent } from '../new-file.dialog/new-file.dialog.component';
import { MainService } from '../../services/main.service';

@Component({
  selector: 'app-landing-page',
  templateUrl: './landing-page.component.html',
  styleUrls: ['./landing-page.component.scss'],
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false,
})
export class LandingPageComponent {
  constructor(
    public readonly api: ApiDelegateService,
    private readonly mainService: MainService,
    private readonly dialog: MatDialog,
  ) {}

  async openFile() {
    const fileNames = await this.api.openFileDialog();
    if (fileNames.length > 0) {
      await this.mainService.openFile(fileNames[0]);
    }
  }

  async createNewFile() {
    const path = await NewFileDialogComponent.createNewFile(this.dialog, this.api);
    if (path) {
      await this.mainService.openFile(path, { forceReload: true });
    }
  }

  async openRecentFile(path: string) {
    await this.mainService.openFile(path);
  }

  async openRecentFileLocation(path: string) {
    await this.api.openFileWithSystemApp(path.substring(0, Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\'))));
  }

  getFileName(path: string): string {
    if (!path) return '';
    const lastSlash = Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\'));
    if (lastSlash === -1) return path;
    return path.substring(lastSlash + 1);
  }
}
