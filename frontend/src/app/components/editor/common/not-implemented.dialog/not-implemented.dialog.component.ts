import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import {
  MAT_DIALOG_DATA,
  MatDialogActions,
  MatDialogContent,
  MatDialogRef,
  MatDialogTitle,
} from '@angular/material/dialog';
import { MatButton } from '@angular/material/button';
import { MatIcon } from '@angular/material/icon';
import { MainService } from '../../../../services/main.service';
import { newGithubIssueUrl } from '../../../../utils/github';

export interface NotImplementedDialogData {
  // what the user tried, e.g. "Import from 3D files directory"
  title: string;
  // the GitHub issue asking for it
  issueTitle: string;
  issueBody: string;
}

// A feature the GUI shows but which does not exist yet: the user can ask for it in a GitHub issue
@Component({
  selector: 'app-not-implemented-dialog',
  template: `
    <h2 mat-dialog-title>{{ data.title }}</h2>
    <mat-dialog-content>Not implemented. Let me know if you need this</mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button (click)="dialogRef.close()">Close</button>
      <button mat-flat-button (click)="createIssue()" cdkFocusInitial>
        <mat-icon>open_in_new</mat-icon>Create issue on GitHub
      </button>
    </mat-dialog-actions>
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatDialogTitle, MatDialogContent, MatDialogActions, MatButton, MatIcon],
})
export class NotImplementedDialogComponent {
  readonly dialogRef = inject(MatDialogRef<NotImplementedDialogComponent>);
  readonly data: NotImplementedDialogData = inject(MAT_DIALOG_DATA);
  private readonly mainService = inject(MainService);

  createIssue() {
    this.mainService.api.openUrl(newGithubIssueUrl('enhancement', this.data.issueTitle, this.data.issueBody)).then();
    this.dialogRef.close();
  }
}
