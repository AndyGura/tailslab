import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  inject,
  OnChanges,
  OnDestroy,
  SimpleChanges,
} from '@angular/core';
import { AsyncPipe } from '@angular/common';
import { Object3D } from 'three';
import { GuiComponent } from '../../gui.component';
import { EditorControlGroup, ModelEditorComponent } from '../../common/model-editor/model-editor.component';
import { ModelPreviewExport } from '../../common/model-editor/model-preview-export';
import { Nfs6Ps2CarInfo, Nfs6Ps2CarMeshController } from '../../../../../nfs-three-lib/nfs6-ps2-car-mesh-controller';
import { nfs6Ps2ShadingControls } from '../nfs6-ps2-shading-controls';

// NFS Hot Pursuit 2 PS2 mesh (a chunk of a mesh pack, listed by `ChunkBundleBlockUiComponent`: GLOBAL/INGAMEB's race
// props and drivers, FRONTEND/FRONTB, the dashboards) in the model editor, drawn with the game's shading
// (`Nfs6Ps2CarMeshController` with the export's "model.json": the props' vertex colours, the drivers lit as in the
// front end or by the viewer's sky), textured from the texture packs of its bundle and the linked ones
@Component({
  selector: 'app-nfs6-ps2-mesh-block-ui',
  templateUrl: './nfs6-ps2-mesh.block-ui.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ModelEditorComponent, AsyncPipe],
  host: { class: 'full-screen-editor' },
})
export class Nfs6Ps2MeshBlockUiComponent extends GuiComponent implements OnChanges, OnDestroy {
  readonly cdr = inject(ChangeDetectorRef);
  readonly preview = new ModelPreviewExport(
    this.mainService,
    this.changes,
    () => this.resourceId,
    () => this.cdr.markForCheck(),
    'textures',
  );

  customControls: EditorControlGroup[] = [];

  private meshController: Nfs6Ps2CarMeshController | null = null;

  ngOnChanges(changes: SimpleChanges): void {
    if (changes.hasOwnProperty('resourceId')) {
      this.preview.load(true).then();
    } else if (changes.hasOwnProperty('resourceData')) {
      this.preview.load(false).then();
    }
  }

  async onObjectLoaded(obj: Object3D) {
    this.meshController?.dispose();
    this.meshController = null;
    const infoPath = this.preview.files.find(x => x.endsWith('/model.json'));
    if (!infoPath) {
      return;
    }
    try {
      // written again by each export
      const info: Nfs6Ps2CarInfo = await (await fetch(`${infoPath}?v=${Date.now()}`)).json();
      const baseUrl = infoPath.substring(0, infoPath.lastIndexOf('/') + 1);
      // OBJLoader reads the vertex colours as sRGB
      const controller = new Nfs6Ps2CarMeshController(obj, info, [], baseUrl, { srgbVertexColors: true });
      this.meshController = controller;
      this.customControls = controller.hasGameShading
        ? [{ title: 'NFS HP2 PS2 shading', controls: nfs6Ps2ShadingControls(controller) }]
        : [];
    } catch (err) {
      console.error(err);
    }
    this.cdr.markForCheck();
  }

  ngOnDestroy(): void {
    this.preview.destroy();
    this.meshController?.dispose();
  }
}
