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
import { SpatialEditKind, TextureRef } from '../spatial-edit/spatial-edit.types';

/**
 * A 3D editor's section "Textures" of the selection (the track viewer's props and terrain vertices, the model editor's
 * polygons and vertices): the textures the selected handles draw (`spatialTextures`, library/texture_refs.py), each
 * with "Edit texture": its file opened in a tab (or its tab shown) and the texture selected there
 * (`MainService.revealResource`); a texture not found has the button disabled, the reason in its tooltip. `revealed`:
 * a texture shown for editing (the host draws it again when it changes). Nothing is shown for a selection drawing no
 * texture
 */
@Component({
  selector: 'app-texture-links',
  templateUrl: './texture-links.component.html',
  styleUrls: ['./texture-links.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIcon, MatTooltip],
})
export class TextureLinksComponent implements OnChanges, OnDestroy {
  @Input() resourceId?: string | null;
  @Input() kind: SpatialEditKind | null = null;
  @Input() controller: SpatialEditController | null = null;
  @Output() revealed = new EventEmitter<TextureRef>();

  textures: TextureRef[] = [];

  private readonly mainService = inject(MainService);
  private readonly changes = inject(ChangesService);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly inputsChanged$ = new Subject<void>();
  private readonly destroyed$ = new Subject<void>();

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['controller'] || changes['kind'] || changes['resourceId']) {
      this.inputsChanged$.next();
      const controller = this.controller;
      if (!controller) {
        this.textures = [];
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
        .subscribe(textures => {
          this.textures = textures;
          this.cdr.markForCheck();
        });
    }
  }

  ngOnDestroy(): void {
    this.inputsChanged$.next();
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  // the textures of the selection: of the selected polygons while a kind of polygons is active
  private async load(): Promise<TextureRef[]> {
    const controller = this.controller;
    const kind = this.kind;
    if (!controller || !kind || !this.resourceId) {
      return [];
    }
    const handles = kind.polygons_of ? controller.polygonSelection$.value : controller.selection$.value;
    if (!handles.length) {
      return [];
    }
    try {
      return await this.mainService.api.spatialTextures(
        this.resourceId,
        kind.kind,
        handles.map(h => h.id),
      );
    } catch (err) {
      console.warn('Could not find the textures of the selection', err);
      return [];
    }
  }

  async edit(texture: TextureRef) {
    if (!texture.resource_id) {
      return;
    }
    this.revealed.emit(texture);
    await this.mainService.revealResource(texture.resource_id);
  }
}
