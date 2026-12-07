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
import { steeringControl, wheelSpeedControl } from '../../common/model-editor/car-preview-controls';
import { Object3D } from 'three';
import { Nfs2CarMeshController } from '../../../../../nfs-three-lib/nfs2-car-mesh-controller';
import { AsyncPipe } from '@angular/common';
import { ModelPreviewExport } from '../../common/model-editor/model-preview-export';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { GeoPolygonPropertiesComponent } from './geo-polygon-properties/geo-polygon-properties.component';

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

  async onObjectLoaded(obj: Object3D) {
    try {
      // animation frames of each part's polygons by texture (the OBJ has no node extras): brake lights, tyres
      const parts: any[] = this.resourceData?.parts ?? [];
      const frames = (part: number, texture: string): number => {
        const polygon = parts[part]?.polygons?.find((p: any) => p.texture_name === texture);
        return polygon ? polygon.mapping.num_frames || 1 : 1;
      };
      const meshController = new Nfs2CarMeshController(obj, this.preview.texturesPath!, { frames });
      if (!this.isCar) {
        this.customControls = [];
        this.cdr.markForCheck();
        return;
      }
      let timeout: number | null = null;
      const setColor = (color: number) => {
        if (timeout) {
          clearTimeout(timeout);
        }
        timeout = setTimeout(() => (meshController.color = color), 50) as any as number;
      };
      this.customControls = [
        {
          title: 'NFS2 car features',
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
      if (meshController.hasBrakeLights) {
        this.customControls[0].controls.push({
          label: 'Brake lights on',
          type: 'checkbox',
          value: false,
          change: v => (meshController.brakeLightsOn = v),
        });
      }
      if (meshController.hasWheels) {
        this.customControls[0].controls.push(
          wheelSpeedControl(v => (meshController.speed = v)),
          steeringControl(v => (meshController.steeringAngle = v)),
        );
      }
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
    this.preview.destroy();
  }
}
