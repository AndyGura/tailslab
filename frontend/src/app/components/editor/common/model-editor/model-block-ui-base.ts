import { ChangeDetectorRef, Directive, inject, OnChanges, OnDestroy, SimpleChanges } from '@angular/core';
import { GuiComponent } from '../../gui.component';
import { SpatialHandle } from '../spatial-edit/spatial-edit.types';
import { HandlesPreview } from './model-editor.types';
import { ModelPreviewExport } from './model-preview-export';
import { ShownModelController } from './shown-model-controller';

// What a model component makes for the model shown: a car mesh controller (its lights follow a dragged dummy), a mesh
// controller
type ModelController = { dispose(): void; moveDummy?(id: string, position: [number, number, number]): void };

/**
 * The base of a model component, the block UI of a format's model in the model editor: its export (`preview`: the
 * model exported again after a change of the block, none shown until another resource's is exported), the controller
 * it makes for the model shown (`shown`, disposed with the next model and the component), the polygons selected in the
 * editor (for its polygon properties) and the preview of a dragged dummy (`onHandlesPreview`: the car's lights follow
 * it). `resourceChanged` forgets what the component kept of the resource shown before
 */
@Directive()
export abstract class ModelBlockUiBase<C extends ModelController> extends GuiComponent implements OnChanges, OnDestroy {
  readonly cdr = inject(ChangeDetectorRef);
  abstract readonly preview: ModelPreviewExport;
  // the polygons selected in the editor
  selectedPolygons: SpatialHandle[] = [];

  protected readonly shown = new ShownModelController<C>();

  // the controller of the model shown, null while it loads
  protected get meshController(): C | null {
    return this.shown.value;
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes.hasOwnProperty('resourceId')) {
      this.selectedPolygons = [];
      this.resourceChanged();
      this.preview.load(true).then();
    } else if (changes.hasOwnProperty('resourceData')) {
      this.preview.load(false).then();
    }
  }

  ngOnDestroy(): void {
    this.shown.dispose();
    this.preview.destroy();
  }

  // a dummy dragged in the editor: the controller draws what it places there (a car's lights)
  onHandlesPreview(preview: HandlesPreview) {
    if (preview.kind === 'dummy') {
      preview.moves.forEach(({ id, position }) => this.meshController?.moveDummy?.(id, position));
    }
  }

  // another resource shown: what the component kept of the last one forgotten
  protected resourceChanged(): void {}
}
