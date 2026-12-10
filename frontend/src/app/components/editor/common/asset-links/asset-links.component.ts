import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  EventEmitter,
  inject,
  Input,
  OnChanges,
  OnDestroy,
  Output,
  SimpleChanges,
} from '@angular/core';
import { debounceTime, merge, Subject, switchMap, takeUntil } from 'rxjs';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';
import { SpatialEditController } from '../spatial-edit/spatial-edit.controller';
import { AssetRef, SpatialEditKind } from '../spatial-edit/spatial-edit.types';

// what the section lists: its title, the button and the lookup of the selection's assets
const ASSETS = {
  texture: { title: 'Textures', noun: 'texture' },
  model: { title: 'Models', noun: 'model' },
};

/**
 * A 3D editor's section "Textures" or "Models" of the selection (`asset`): the textures the selected handles draw (the
 * track viewer's props and terrain vertices, the model editor's polygons and vertices: `spatialTextures`) or the models
 * (the track viewer's props: `spatialModels`; library/texture_refs.py), each with "Edit texture" / "Edit model": its
 * file opened in a tab (or its tab shown) and the asset selected there (`MainService.revealResource`); one not found has
 * the button disabled, the reason in its tooltip. `revealed`: an asset shown for editing (the host draws it again when
 * it changes). Nothing is shown for a selection drawing none
 */
@Component({
  selector: 'app-asset-links',
  templateUrl: './asset-links.component.html',
  styleUrls: ['./asset-links.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIcon, MatTooltip],
})
export class AssetLinksComponent implements OnChanges, OnDestroy {
  @Input() asset: 'texture' | 'model' = 'texture';
  @Input() resourceId?: string | null;
  @Input() kind: SpatialEditKind | null = null;
  @Input() controller: SpatialEditController | null = null;
  @Output() revealed = new EventEmitter<AssetRef>();

  assets: AssetRef[] = [];

  private readonly mainService = inject(MainService);
  private readonly changes = inject(ChangesService);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly inputsChanged$ = new Subject<void>();
  private readonly destroyed$ = new Subject<void>();

  get title(): string {
    return ASSETS[this.asset].title;
  }

  get noun(): string {
    return ASSETS[this.asset].noun;
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['controller'] || changes['kind'] || changes['resourceId'] || changes['asset']) {
      this.inputsChanged$.next();
      const controller = this.controller;
      if (!controller) {
        this.assets = [];
        return;
      }
      // the selection, and the data it draws (a prop given another description)
      merge(controller.selection$, controller.polygonSelection$, this.changes.change$)
        .pipe(
          takeUntil(this.inputsChanged$),
          takeUntil(this.destroyed$),
          debounceTime(150),
          switchMap(() => this.load()),
        )
        .subscribe(assets => {
          this.assets = assets;
          this.cdr.markForCheck();
        });
    }
  }

  ngOnDestroy(): void {
    this.inputsChanged$.next();
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  // the assets of the selection: of the selected polygons while a kind of polygons is active
  private async load(): Promise<AssetRef[]> {
    const controller = this.controller;
    const kind = this.kind;
    if (!controller || !kind || !this.resourceId) {
      return [];
    }
    const handles = kind.polygons_of ? controller.polygonSelection$.value : controller.selection$.value;
    if (!handles.length) {
      return [];
    }
    const ids = handles.map(h => h.id);
    try {
      return this.asset === 'model'
        ? await this.mainService.api.spatialModels(this.resourceId, kind.kind, ids)
        : await this.mainService.api.spatialTextures(this.resourceId, kind.kind, ids);
    } catch (err) {
      console.warn(`Could not find the ${this.noun}s of the selection`, err);
      return [];
    }
  }

  async edit(asset: AssetRef) {
    if (!asset.resource_id) {
      return;
    }
    this.revealed.emit(asset);
    await this.mainService.revealResource(asset.resource_id);
  }
}
