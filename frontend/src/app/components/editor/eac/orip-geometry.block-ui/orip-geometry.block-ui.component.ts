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
import { BufferAttribute, Mesh, MeshBasicMaterial, Object3D, Texture } from 'three';
import {
  EditorControl,
  EditorControlGroup,
  ModelEditorComponent,
} from '../../common/model-editor/model-editor.component';
import { setupNfs1Texture } from '../../../../../nfs-three-lib/nfs1-model-utils';
import { CAR_FEATURES_TITLE, carFeatureControls } from '../../common/model-editor/car-preview-controls';
import {
  TnfsCarColors,
  TnfsCarMeshController,
  TnfsLightBarMode,
} from '../../../../../nfs-three-lib/tnfs-car-mesh-controller';
import {
  createTnfsCarMeshController,
  PSX_GOURAUD_ATTRIBUTE,
} from '../../../../../nfs-three-lib/tnfs-skyline-memorial-car-mesh-controller';
import { AsyncPipe } from '@angular/common';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { OripPolygonPropertiesComponent } from './orip-polygon-properties/orip-polygon-properties.component';
import { ModelPreviewExport } from '../../common/model-editor/model-preview-export';
import { ShownModelController } from '../../common/model-editor/shown-model-controller';

// exported material names which are no FSH bitmap names (`orip_material_names` in serializers/geometries.py)
const FLAT_MATERIAL_PREFIX = 'flat_';
const COLOR_KEY_SUFFIXES = ['__cutout', '__opaque'];

// The FSH bitmap names of an ORIP export: the MTL has a material for every bitmap
function bitmapNames(materialNames: string[]): string[] {
  return materialNames.filter(
    name => !name.startsWith(FLAT_MATERIAL_PREFIX) && !COLOR_KEY_SUFFIXES.some(s => name.endsWith(s)),
  );
}

// how the preview draws palette indices 250..253: as the game does on a car, on a cop (idle, in a chase), or as the PNGs
const LIGHT_BAR_OPTIONS: Record<string, [TnfsLightBarMode, boolean]> = {
  'Black (car)': ['black', false],
  'Siren (cop)': ['siren', false],
  'Siren flashing': ['siren', true],
  Texture: ['texture', false],
};

/**
 * The Gouraud colours of a Japanese PSX car model (Over Drivin' Skyline Memorial), which an OBJ cannot hold: the
 * converter writes them by mesh to `geometry_extra.json` (`psx_gouraud`: hex, 4 bytes per corner of the triangles
 * OBJLoader makes, in their order), the GLB has them as the vertex attribute `_PSX_GOURAUD`
 */
export async function addPsxGouraudColors(obj: Object3D, extraPath: string): Promise<void> {
  let colors: Record<string, string> | undefined;
  try {
    const response = await fetch(extraPath);
    colors = response.ok ? (await response.json())['psx_gouraud'] : undefined;
  } catch {
    colors = undefined;
  }
  if (!colors) {
    return;
  }
  obj.traverse(o => {
    const hex = o instanceof Mesh ? colors![o.name] : undefined;
    if (!hex || !(o instanceof Mesh) || hex.length / 8 !== o.geometry.getAttribute('position')?.count) {
      return;
    }
    const bytes = new Uint8Array(hex.length / 2);
    for (let i = 0; i < bytes.length; i++) {
      bytes[i] = parseInt(hex.substring(2 * i, 2 * i + 2), 16);
    }
    o.geometry.setAttribute(PSX_GOURAUD_ATTRIBUTE, new BufferAttribute(bytes, 4, true));
  });
}

// TNFS models (ORIP: PC cars and props; ORIX: PSX, Skyline Memorial, Saturn) in the model editor: their vertices and
// polygons are edited there, the polygons' properties in `OripPolygonPropertiesComponent` (ORIP and PSX ORIX; the
// selected polygon of a Saturn model shows its fields)
@Component({
  selector: 'app-orip-geometry-block-ui',
  templateUrl: './orip-geometry.block-ui.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ModelEditorComponent, OripPolygonPropertiesComponent, AsyncPipe],
  host: { class: 'full-screen-editor' },
})
export class OripGeometryBlockUiComponent extends GuiComponent implements OnChanges, OnDestroy {
  readonly cdr = inject(ChangeDetectorRef);
  readonly preview = new ModelPreviewExport(
    this.mainService,
    this.changes,
    () => this.resourceId,
    () => {
      this.textureNames = bitmapNames(this.preview.materialNames);
      this.cdr.markForCheck();
    },
  );

  customControls: EditorControlGroup[] = [];
  // the polygons selected in the editor, the FSH bitmap names of the export for their properties
  selectedPolygons: SpatialHandle[] = [];
  textureNames: string[] = [];

  private readonly shown = new ShownModelController<TnfsCarMeshController>();

  // the controller of the model shown
  private get meshController(): TnfsCarMeshController | null {
    return this.shown.value;
  }

  // the polygons of an ORIP and of a PSX ORIX have the properties panel
  // a PSX car model (ORIX of a VSM / WSM car archive): no palette, the game writes over CLUT entries
  get isPsxCar(): boolean {
    return !!this.resourceId && /\.(VSM|WSM)__/i.test(this.resourceId);
  }

  // a Saturn model (`MODELS/<car>/high.orix` / `low.orix`, every one a car's): no palette, the game writes over colour
  // 0 of a texture
  get isSaturnCar(): boolean {
    return !!this.resourceSchema?.block_class_mro?.startsWith('TnfsSaturnOrixGeometry');
  }

  // a car (an ORIP of a CFM, a console car), else a prop (an ORIP of a FAM)
  get isCar(): boolean {
    return !!this.resourceId && (this.resourceId.includes('.CFM__') || this.isPsxCar || this.isSaturnCar);
  }

  get hasPolygonProperties(): boolean {
    const mro = this.resourceSchema?.block_class_mro;
    return !!mro && (mro.startsWith('OripGeometry') || mro.startsWith('OrixGeometry'));
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes.hasOwnProperty('resourceId')) {
      this.selectedPolygons = [];
      this.textureNames = [];
      this.preview.load(true).then();
    } else if (changes.hasOwnProperty('resourceData')) {
      this.preview.load(false).then();
    }
  }

  ngOnDestroy(): void {
    this.shown.dispose();
    this.preview.destroy();
  }

  async onObjectLoaded(obj: Object3D) {
    const load = this.shown.start();
    // TNFS draws texels unfiltered (PC and PSX), and the car colors are replaced by exact texel color
    obj.traverse(o => {
      if (o instanceof Mesh) {
        for (const material of Array.isArray(o.material) ? o.material : [o.material]) {
          const map: Texture | null = (material as MeshBasicMaterial).map;
          if (map) {
            setupNfs1Texture(map);
            map.generateMipmaps = false;
            map.needsUpdate = true;
          }
        }
      }
    });
    const isConsoleCar = this.isPsxCar || this.isSaturnCar;
    if (this.isCar) {
      try {
        const objPath = this.preview.paths$.value![0];
        const assetsPath = objPath.substring(0, objPath.lastIndexOf('/')) + `/assets`;
        // written by the converter next to the textures, as nfs-web gets it
        let carColors: TnfsCarColors | null = null;
        try {
          const response = await fetch(`${assetsPath}/car_colors.json`);
          carColors = response.ok ? await response.json() : null;
        } catch {
          carColors = null;
        }
        if (this.isPsxCar) {
          await addPsxGouraudColors(obj, objPath.substring(0, objPath.lastIndexOf('/')) + '/geometry_extra.json');
        }
        // the preview shows indices 250..253 black, as the game draws them on cars (PSX, Saturn: as in the textures)
        const meshController = this.shown.make(load, () =>
          createTnfsCarMeshController(obj, carColors, assetsPath, !isConsoleCar),
        );
        if (!meshController) {
          return;
        }
        // the tyre textures and the siren by the controller's update (the tyres as if the car drove at the wheel speed)
        const dt = 1000 / 30;
        this.shown.every(() => meshController.update(dt), dt);
        // the light bar's modes are TNFS's own: not the shared siren switch
        const lightBar: EditorControl[] = isConsoleCar
          ? carColors?.light_bar
            ? [
                {
                  label: 'Siren flashing (cop)',
                  type: 'checkbox',
                  value: false,
                  change: (v: boolean) => {
                    meshController.lightBar = v ? 'siren' : 'black';
                    meshController.sirenActive = v;
                  },
                },
              ]
            : []
          : [
              {
                label: 'Colors 250-253 (light bar)',
                type: 'radio',
                options: Object.keys(LIGHT_BAR_OPTIONS),
                value: 'Black (car)',
                change: (v: string) => {
                  const [mode, sirenActive] = LIGHT_BAR_OPTIONS[v];
                  meshController.lightBar = mode;
                  meshController.sirenActive = sirenActive;
                },
              },
            ];
        this.customControls = [
          { title: CAR_FEATURES_TITLE, controls: carFeatureControls(meshController, ['siren']) },
          { title: 'TNFS light bar', controls: lightBar },
        ].filter(group => group.controls.length > 0);
        this.cdr.markForCheck();
      } catch (err) {
        // pass
      }
    }
  }
}
