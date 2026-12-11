import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  inject,
  Input,
  OnChanges,
  OnDestroy,
  OnInit,
} from '@angular/core';
import { debounceTime, merge, Subject, switchMap, takeUntil } from 'rxjs';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';

export interface EditWarning {
  title: string;
  detail: string;
  // the file holding the data out of date
  file: string | null;
}

/**
 * The track viewer's section "Game data": the data the game reads that the edits left out of date (the backend's
 * `library/edit_warnings`), checked again a moment after every change. An add-on: nothing depends on it, see the
 * backend package's docstring for removing it. Nothing is shown for a resource without a checker
 */
@Component({
  selector: 'app-edit-warnings',
  templateUrl: './edit-warnings.component.html',
  styleUrls: ['./edit-warnings.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIcon, MatTooltip],
})
export class EditWarningsComponent implements OnInit, OnChanges, OnDestroy {
  @Input() resourceId?: string | null;

  // null: no checker of the resource
  warnings: EditWarning[] | null = null;

  private readonly mainService = inject(MainService);
  private readonly changes = inject(ChangesService);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly inputsChanged$ = new Subject<void>();
  private readonly destroyed$ = new Subject<void>();

  ngOnInit() {
    merge(this.inputsChanged$, this.changes.change$.pipe(debounceTime(1000)))
      .pipe(
        switchMap(() => this.load()),
        takeUntil(this.destroyed$),
      )
      .subscribe(warnings => {
        this.warnings = warnings;
        this.cdr.markForCheck();
      });
    this.inputsChanged$.next();
  }

  ngOnChanges() {
    this.inputsChanged$.next();
  }

  ngOnDestroy() {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  private async load(): Promise<EditWarning[] | null> {
    if (!this.resourceId) {
      return null;
    }
    try {
      return await this.mainService.api.editWarnings(this.resourceId);
    } catch (err) {
      console.warn('Could not check the game data', err);
      return null;
    }
  }
}
