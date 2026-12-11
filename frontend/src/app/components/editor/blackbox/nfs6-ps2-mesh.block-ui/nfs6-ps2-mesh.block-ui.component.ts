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
import { ShownModelController } from '../../common/model-editor/shown-model-controller';
import { Nfs6Ps2CarInfo, Nfs6Ps2CarMeshController } from '../../../../../nfs-three-lib/nfs6-ps2-car-mesh-controller';
import { nfs6Ps2ShadingControls } from '../nfs6-ps2-shading-controls';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { Nfs6Ps2PolygonPropertiesComponent } from './nfs6-ps2-polygon-properties/nfs6-ps2-polygon-properties.component';
import { ProceduralSky3dOpts } from '@gg-web-engine/core';
import { proceduralSkySun } from '../../../../../nfs-three-lib/scene-sky';
import { VIEWER_SKY } from '../../common/model-editor/viewer-sky';

// the names model.json gives the name hashes of the draw groups, for the polygon properties
type Nfs6Ps2MeshNames = {
  texture_names?: { [hash: string]: string };
  lighting_material_names?: { [hash: string]: string };
};

// NFS Hot Pursuit 2 PS2 mesh (a chunk of a mesh pack, listed by `ChunkBundleBlockUiComponent`: GLOBAL/INGAMEB's race
// props and drivers, FRONTEND/FRONTB, the dashboards) in the model editor, drawn with the game's shading
// (`Nfs6Ps2CarMeshController` with the export's "model.json": the props' vertex colours, the drivers lit as in the
// front end or by the viewer's sky), textured from the texture packs of its bundle and the linked ones; its vertices,
// triangles and normals edited (`Nfs6Ps2MeshSpatialEditable`), the triangles' draw groups and texture coordinates in
// `Nfs6Ps2PolygonPropertiesComponent`
@Component({
  selector: 'app-nfs6-ps2-mesh-block-ui',
  templateUrl: './nfs6-ps2-mesh.block-ui.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ModelEditorComponent, AsyncPipe, Nfs6Ps2PolygonPropertiesComponent],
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
  selectedPolygons: SpatialHandle[] = [];
  names: Nfs6Ps2MeshNames = {};

  // the viewer's sky now (the editor's day / night toggle): its sun lights the model with the scene's lighting
  private sky: ProceduralSky3dOpts = VIEWER_SKY;

  private readonly shown = new ShownModelController<Nfs6Ps2CarMeshController>();

  // the controller of the model shown
  private get meshController(): Nfs6Ps2CarMeshController | null {
    return this.shown.value;
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes.hasOwnProperty('resourceId')) {
      this.preview.load(true).then();
    } else if (changes.hasOwnProperty('resourceData')) {
      this.preview.load(false).then();
    }
  }

  async onObjectLoaded(obj: Object3D) {
    const load = this.shown.start();
    const infoPath = this.preview.files.find(x => x.endsWith('/model.json'));
    if (!infoPath) {
      return;
    }
    try {
      // written again by each export
      const info: Nfs6Ps2CarInfo & Nfs6Ps2MeshNames = await (await fetch(`${infoPath}?v=${Date.now()}`)).json();
      const baseUrl = infoPath.substring(0, infoPath.lastIndexOf('/') + 1);
      // OBJLoader reads the vertex colours as sRGB
      const controller = this.shown.make(
        load,
        () => new Nfs6Ps2CarMeshController(obj, info, [], baseUrl, { srgbVertexColors: true }),
      );
      if (!controller) {
        return;
      }
      this.names = info;
      this.customControls = controller.hasGameShading
        ? [{ title: 'NFS HP2 PS2 shading', controls: nfs6Ps2ShadingControls(controller, () => this.sky) }]
        : [];
    } catch (err) {
      console.error(err);
    }
    this.cdr.markForCheck();
  }

  onSkyChange(sky: ProceduralSky3dOpts) {
    this.sky = sky;
    if (this.meshController?.sceneLighting) {
      this.meshController.sceneLighting = proceduralSkySun(sky);
    }
  }

  ngOnDestroy(): void {
    this.preview.destroy();
    this.shown.dispose();
  }
}
