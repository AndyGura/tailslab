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
import { NfsuMeshController, NfsuModelInfo } from '../../../../../nfs-three-lib/nfsu-mesh-controller';
import { proceduralSkySun } from '../../../../../nfs-three-lib/scene-sky';
import { VIEWER_SKY } from '../../common/model-editor/viewer-sky';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { NfsuPolygonPropertiesComponent } from './nfsu-polygon-properties/nfsu-polygon-properties.component';

// NFS Underground / NFSU2 / NFSMW mesh descriptor ("solid": a chunk of a geometry pack, listed by
// `ChunkBundleBlockUiComponent`: the props of the in-game bundles, the scenery objects of the stream files' sections) in
// the model editor, drawn with the game's effects (`NfsuMeshController` with the export's "model.json"; NFSMW's sun
// from the viewer's sky), textured from the texture packs of its bundle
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

  private meshController: NfsuMeshController | null = null;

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
      const info: NfsuModelInfo = await (await fetch(`${infoPath}?v=${Date.now()}`)).json();
      this.textureNames = info.texture_names ?? {};
      const baseUrl = infoPath.substring(0, infoPath.lastIndexOf('/') + 1);
      // OBJLoader reads the vertex colours as sRGB; NFSMW's sun lights from the viewer sky's sun
      this.meshController = new NfsuMeshController(obj, info, baseUrl, {
        srgbVertexColors: true,
        sunDirection: proceduralSkySun(VIEWER_SKY).direction,
      });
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
