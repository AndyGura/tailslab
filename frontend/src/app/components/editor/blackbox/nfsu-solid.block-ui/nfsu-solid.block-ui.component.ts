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
import { ModelEditorComponent } from '../../common/model-editor/model-editor.component';
import { ModelPreviewExport } from '../../common/model-editor/model-preview-export';
import { ShownModelController } from '../../common/model-editor/shown-model-controller';
import { NfsuMeshController, NfsuModelInfo } from '../../../../../nfs-three-lib/nfsu-mesh-controller';
import { proceduralSkySun } from '../../../../../nfs-three-lib/scene-sky';
import { ProceduralSky3dOpts } from '@gg-web-engine/core';
import { VIEWER_NIGHT_SKY, ViewerSkyTime } from '../../common/model-editor/viewer-sky';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { NfsuPolygonPropertiesComponent } from './nfsu-polygon-properties/nfsu-polygon-properties.component';

// NFS Underground / NFSU2 / NFSMW mesh descriptor ("solid": a chunk of a geometry pack, listed by
// `ChunkBundleBlockUiComponent`: the props of the in-game bundles, the scenery objects of the stream files' sections) in
// the model editor, drawn with the game's effects (`NfsuMeshController` with the export's "model.json"; NFSMW's sun
// from the viewer's sky; NFSU and NFSU2 meshes shown at night at first, as their races, NFSMW's by day), textured from the texture packs of its bundle
// and the linked ones; its vertices, triangles and normals edited (`NfsuSolidSpatialEditable`), the triangles'
// materials and texture coordinates in `NfsuPolygonPropertiesComponent`
@Component({
  selector: 'app-nfsu-solid-block-ui',
  templateUrl: './nfsu-solid.block-ui.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ModelEditorComponent, AsyncPipe, NfsuPolygonPropertiesComponent],
  host: { class: 'full-screen-editor' },
})
export class NfsuSolidBlockUiComponent extends GuiComponent implements OnChanges, OnDestroy {
  readonly cdr = inject(ChangeDetectorRef);
  readonly preview = new ModelPreviewExport(
    this.mainService,
    this.changes,
    () => this.resourceId,
    () => this.cdr.markForCheck(),
    'textures',
  );

  selectedPolygons: SpatialHandle[] = [];
  textureNames: { [hash: string]: string } = {};
  // the sky the mesh is shown under first: night for NFSU and NFSU2 (their races), day for NFSMW
  defaultSky: ViewerSkyTime = 'night';
  // the viewer's sky now (the editor's day / night toggle): NFSMW's sun is its
  private sky: ProceduralSky3dOpts = VIEWER_NIGHT_SKY;

  private readonly shown = new ShownModelController<NfsuMeshController>();

  // the controller of the model shown
  private get meshController(): NfsuMeshController | null {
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
      const info: NfsuModelInfo = await (await fetch(`${infoPath}?v=${Date.now()}`)).json();
      const baseUrl = infoPath.substring(0, infoPath.lastIndexOf('/') + 1);
      // OBJLoader reads the vertex colours as sRGB; NFSMW's sun lights from the viewer sky's sun
      const controller = this.shown.make(
        load,
        () =>
          new NfsuMeshController(obj, info, baseUrl, {
            srgbVertexColors: true,
            sunDirection: proceduralSkySun(this.sky).direction,
          }),
      );
      if (!controller) {
        return;
      }
      this.textureNames = info.texture_names ?? {};
      this.defaultSky = info.game === 'nfsmw' ? 'day' : 'night';
    } catch (err) {
      console.error(err);
    }
    this.cdr.markForCheck();
  }

  onSkyChange(sky: ProceduralSky3dOpts) {
    this.sky = sky;
    if (this.meshController) {
      this.meshController.sunDirection = proceduralSkySun(sky).direction;
    }
  }

  ngOnDestroy(): void {
    this.preview.destroy();
    this.shown.dispose();
  }
}
