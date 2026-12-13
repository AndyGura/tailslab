import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  forwardRef,
  inject,
  Input,
  OnChanges,
  OnDestroy,
} from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { Subject, takeUntil } from 'rxjs';
import { MatTooltip } from '@angular/material/tooltip';
import { ChangesService } from '../../../../services/changes.service';
import { MainService } from '../../../../services/main.service';
import { isIdWithin, joinId } from '../../../../utils/join-id';
import { clampToRange, numberRange } from '../../value-validators';
import { Resource } from '../../types';
import { EditorComponent } from '../../editor.component';
import { CompactField, compactResourceFields } from './compact-fields';

const TWO_PI = Math.PI * 2;
const DEGREES = 180 / Math.PI;
// decimals of the numbers shown (typed ones are kept as typed until the next change)
const DECIMALS = 4;

/**
 * The fields of a block in a 3D editor's sidebar, compact and dark as its other panels: a row per field (a dim key with
 * the field's description as tooltip, its value), points as X / Y / Z side by side, angles in degrees, enums as selects,
 * flags as checkboxes, compounds and delegates as groups. A field it cannot show compactly (an array, bytes...) gets
 * the block's own UI. A value typed is one change; the "hide hidden fields" setting hides what the generic UIs hide
 */
@Component({
  selector: 'app-compact-fields',
  templateUrl: './compact-fields.component.html',
  styleUrls: ['./compact-fields.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, NgTemplateOutlet, forwardRef(() => EditorComponent)],
})
export class CompactFieldsComponent implements OnChanges, OnDestroy {
  @Input() resource: Resource | null = null;
  // the fields shown, all without
  @Input() fieldNames: string[] | null = null;
  @Input() disabled?: boolean;

  fields: CompactField[] = [];

  private readonly cdr = inject(ChangeDetectorRef);
  private readonly changes = inject(ChangesService);
  private readonly main = inject(MainService);
  private readonly destroyed$ = new Subject<void>();
  private hideHidden = false;

  constructor() {
    this.main.hideHiddenFields$.pipe(takeUntil(this.destroyed$)).subscribe(hide => {
      this.hideHidden = hide;
      this.update();
    });
    // undo / redo, an edit elsewhere: a delegate may hold another block now
    this.changes.change$.pipe(takeUntil(this.destroyed$)).subscribe(id => {
      if (this.resource?.id && (isIdWithin(id, this.resource.id) || isIdWithin(this.resource.id, id))) {
        this.update();
      }
    });
  }

  ngOnChanges(): void {
    this.update();
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  private update() {
    const fields = this.resource?.schema
      ? compactResourceFields(this.resource.schema, this.resource.data, this.hideHidden)
      : [];
    this.fields = this.fieldNames ? fields.filter(f => this.fieldNames!.includes(f.key)) : fields;
    this.cdr.markForCheck();
  }

  valueAt(path: string[]): any {
    return path.reduce((d: any, key) => d?.[key], this.resource?.data);
  }

  shownNumber(path: string[]): number {
    const value = this.valueAt(path) ?? 0;
    return Math.round(value * 10 ** DECIMALS) / 10 ** DECIMALS;
  }

  shownDegrees(f: CompactField): number {
    const value = this.valueAt(f.path) ?? 0;
    const radians = f.fullTurn ? (value * TWO_PI) / f.fullTurn : value;
    return Math.round(radians * DEGREES * 100) / 100;
  }

  // the block's own UI of a field shown otherwise
  otherResource(f: CompactField): Resource {
    return { id: joinId(this.resource!.id, ...f.path), name: f.key, schema: f.schema, data: this.valueAt(f.path) };
  }

  // The value at `path` set, one undoable change
  set(path: string[], newValue: any) {
    const oldValue = this.valueAt(path);
    if (oldValue === newValue || this.disabled || !this.resource?.id) {
      return;
    }
    this.changes
      .appendChanges({
        op: 'set',
        id: joinId(this.resource.id, ...path),
        timestamp: Date.now(),
        oldValue,
        newValue,
      })
      .then(() => this.cdr.markForCheck());
  }

  // a value the field can store: on its steps (`value_interval`), within its range and validators
  private storable(f: CompactField, value: number): number {
    const step = f.schema?.value_interval;
    if (typeof step === 'number' && step > 0) {
      value = Math.round(value / step) * step;
    }
    return clampToRange(value, numberRange(f.schema));
  }

  setNumber(f: CompactField, input: HTMLInputElement) {
    const value = parseFloat(input.value);
    if (Number.isFinite(value)) {
      const stored = this.storable(f, value);
      this.set(f.path, stored);
      // the value set shown, not the one typed
      input.value = String(stored);
    }
    this.cdr.markForCheck();
  }

  // degrees typed: radians in [0, 2pi), or the game's integer of a full turn, in [-half, half) for a signed one
  setDegrees(f: CompactField, input: HTMLInputElement) {
    const value = parseFloat(input.value);
    if (Number.isFinite(value)) {
      const radians = (((value / DEGREES) % TWO_PI) + TWO_PI) % TWO_PI;
      if (f.fullTurn) {
        let turn = Math.round((radians * f.fullTurn) / TWO_PI) % f.fullTurn;
        if (typeof f.schema?.min_value === 'number' && f.schema.min_value < 0 && turn >= f.fullTurn / 2) {
          turn -= f.fullTurn;
        }
        this.set(f.path, this.storable(f, turn));
      } else {
        this.set(f.path, radians);
      }
    }
    this.cdr.markForCheck();
  }
}
