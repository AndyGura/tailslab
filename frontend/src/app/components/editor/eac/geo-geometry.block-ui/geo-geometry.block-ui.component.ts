import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  inject,
  OnChanges,
  OnDestroy,
  SimpleChanges,
} from '@angular/core';
import { GuiComponent } from '../../gui.component';
import {
  EditorControlGroup,
  ViewFilterOpts,
  ModelEditorComponent,
} from '../../common/model-editor/model-editor.component';
import { CAR_FEATURES_TITLE, carFeatureControls } from '../../common/model-editor/car-preview-controls';
import { Object3D } from 'three';
import { geoMeshPart, Nfs2CarMeshController } from '../../../../../nfs-three-lib/nfs2-car-mesh-controller';
import { AsyncPipe } from '@angular/common';
import { ModelPreviewExport } from '../../common/model-editor/model-preview-export';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { GeoPolygonPropertiesComponent } from './geo-polygon-properties/geo-polygon-properties.component';
import { ShownModelController } from '../../common/model-editor/shown-model-controller';

// NFS2 GEO models (cars, props) in the model editor: their vertices and polygons are edited there, the polygons'
// properties in `GeoPolygonPropertiesComponent`
@Component({
  selector: 'app-geo-geometry.block-ui',
  templateUrl: './geo-geometry.block-ui.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ModelEditorComponent, GeoPolygonPropertiesComponent, AsyncPipe],
  host: { class: 'full-screen-editor' },
})
export class GeoGeometryBlockUiComponent extends GuiComponent implements OnChanges, OnDestroy {
  readonly cdr = inject(ChangeDetectorRef);
  readonly preview = new ModelPreviewExport(
    this.mainService,
    this.changes,
    () => this.resourceId,
    () => this.cdr.markForCheck(),
  );

  private readonly shown = new ShownModelController<Nfs2CarMeshController>();
  customControls: EditorControlGroup[] = [];
  // the polygons selected in the editor
  selectedPolygons: SpatialHandle[] = [];

  ngOnChanges(changes: SimpleChanges): void {
    if (changes.hasOwnProperty('resourceId')) {
      this.selectedPolygons = [];
      this.preview.load(true).then();
    } else if (changes.hasOwnProperty('resourceData')) {
      this.preview.load(false).then();
    }
  }

  onObjectLoaded(obj: Object3D) {
    const load = this.shown.start();
    try {
      // animation frames of each part's polygons by texture (the OBJ has no node extras): brake lights, tyres
      const parts: any[] = this.resourceData?.parts ?? [];
      const frames = (part: number, texture: string): number => {
        const polygon = parts[part]?.polygons?.find((p: any) => p.texture_name === texture);
        return polygon ? polygon.mapping.num_frames || 1 : 1;
      };
      const meshController = this.shown.make(
        load,
        () => new Nfs2CarMeshController(obj, this.preview.texturesPath!, { frames }),
      )!;
      if (!this.isCar) {
        this.customControls = [];
        this.cdr.markForCheck();
        return;
      }
      const setColor = (color: number) => this.shown.debounce(() => (meshController.color = color));
      const groups: EditorControlGroup[] = [
        { title: CAR_FEATURES_TITLE, controls: carFeatureControls(meshController) },
        {
          title: 'NFS2 paint',
          controls: [
            {
              label: 'Car color',
              type: 'color',
              value: 0x00ff00,
              change: c => setColor(c),
            },
          ],
        },
      ];
      this.customControls = groups.filter(group => group.controls.length > 0);
      this.cdr.markForCheck();
    } catch (err) {
      console.error(err);
    }
  }

  // a car (racers and traffic: polygons in the high or low poly parts), else a track object (LOG, BOX, CRAT...: medium
  // poly parts only)
  get isCar(): boolean {
    const parts: any[] = this.resourceData?.parts ?? [];
    return parts.some((part, i) => (i < 20 || i > 22) && part.polygons?.length);
  }

  // the part of an exported mesh as the vertex and polygon handles name it (`GeoGeometry.mesh_vertex_part`): its index
  // in `parts`. A position shared by two parts' vertices is a handle of each, moving that part's mesh only
  readonly meshPartFunc = (object: Object3D): string | null => {
    const part = geoMeshPart(object);
    return part === null ? null : `${part}`;
  };

  previewObjectGroupFunc(object: Object3D): string {
    try {
      let index = /^part_[h|m|l]p_(\d+)_/gi.exec(object.name)![1];
      return `part_${index}`;
    } catch {
      return object.name;
    }
  }

  public readonly previewViewFilter: ViewFilterOpts = {
    name: 'LOD',
    filterGroups: ['High-poly', 'Medium-poly', 'Low-poly', 'Reserved', 'Unknown'],
    checkedIndex: 0,
    pickFunction: object => {
      if (object.name.startsWith('part_hp')) {
        return 0;
      } else if (object.name.startsWith('part_mp')) {
        return 1;
      } else if (object.name.startsWith('part_lp')) {
        return 2;
      } else if (object.name.startsWith('part_res')) {
        return 3;
      } else {
        return 4;
      }
    },
  };

  ngOnDestroy(): void {
    this.shown.dispose();
    this.preview.destroy();
  }
}
