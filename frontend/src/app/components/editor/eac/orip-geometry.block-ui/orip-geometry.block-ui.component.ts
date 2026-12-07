import {
  AfterViewInit,
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  inject,
  OnChanges,
  OnDestroy,
  SimpleChanges,
} from '@angular/core';
import { GuiComponent } from '../../gui.component';
import { BehaviorSubject, debounceTime, filter, Subject, takeUntil } from 'rxjs';
import { BufferAttribute, Mesh, MeshBasicMaterial, Object3D, Texture } from 'three';
import {
  EditorControl,
  EditorControlGroup,
  ModelEditorComponent,
} from '../../common/model-editor/model-editor.component';
import { setupNfs1Texture } from '../../../../../nfs-three-lib/nfs1-model-utils';
import { steeringControl, wheelSpeedControl } from '../../common/model-editor/car-preview-controls';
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

// exported material names which are no FSH bitmap names (`orip_material_names` in serializers/geometries.py)
const FLAT_MATERIAL_PREFIX = 'flat_';
const COLOR_KEY_SUFFIXES = ['__cutout', '__opaque'];

// The FSH bitmap names of an ORIP export: the MTL has a material for every bitmap
export function mtlBitmapNames(mtl: string): string[] {
  return mtl
    .split('\n')
    .filter(line => line.startsWith('newmtl '))
    .map(line => line.substring('newmtl '.length).trim())
    .filter(name => !name.startsWith(FLAT_MATERIAL_PREFIX) && !COLOR_KEY_SUFFIXES.some(s => name.endsWith(s)));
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
export class OripGeometryBlockUiComponent extends GuiComponent implements AfterViewInit, OnChanges, OnDestroy {
  previewPaths$: BehaviorSubject<[string, string] | null> = new BehaviorSubject<[string, string] | null>(null);

  customControls: EditorControlGroup[] = [];
  // the polygons selected in the editor, the bitmaps of the export (folder, FSH names) for their properties
  selectedPolygons: SpatialHandle[] = [];
  texturesPath: string | null = null;
  textureNames: string[] = [];

  readonly cdr = inject(ChangeDetectorRef);
  private meshController: TnfsCarMeshController | null = null;
  private tyresTimer: number | undefined = undefined;
  destroyed$: Subject<void> = new Subject<void>();

  // the polygons of an ORIP and of a PSX ORIX have the properties panel
  get hasPolygonProperties(): boolean {
    const mro = this.resourceSchema?.block_class_mro;
    return !!mro && (mro.startsWith('OripGeometry') || mro.startsWith('OrixGeometry'));
  }

  ngAfterViewInit(): void {
    this.changes.change$
      .pipe(
        takeUntil(this.destroyed$),
        filter(x => !!(this.resourceId && x.startsWith(this.resourceId))),
        debounceTime(150),
      )
      .subscribe(async () => {
        await this.loadPreview(false);
      });
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes.hasOwnProperty('resourceId')) {
      this.selectedPolygons = [];
      this.loadPreview(true).then();
    } else if (changes.hasOwnProperty('resourceData')) {
      this.loadPreview(false).then();
    }
  }

  ngOnDestroy(): void {
    this.disposeMeshController();
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  async onObjectLoaded(obj: Object3D) {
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
    // a PSX car model (ORIX of a VSM / WSM car archive): no palette, the game writes over CLUT entries
    const isPsxCar = !!this.resourceId && /\.(VSM|WSM)__/i.test(this.resourceId);
    if (this.resourceId && (this.resourceId.includes('.CFM__') || isPsxCar)) {
      try {
        const objPath = this.previewPaths$.value![0];
        const assetsPath = objPath.substring(0, objPath.lastIndexOf('/')) + `/assets`;
        // written by the converter next to the textures, as nfs-web gets it
        let carColors: TnfsCarColors | null = null;
        try {
          const response = await fetch(`${assetsPath}/car_colors.json`);
          carColors = response.ok ? await response.json() : null;
        } catch {
          carColors = null;
        }
        if (isPsxCar) {
          await addPsxGouraudColors(obj, objPath.substring(0, objPath.lastIndexOf('/')) + '/geometry_extra.json');
        }
        this.disposeMeshController();
        // the preview shows indices 250..253 black, as the game draws them on cars (PSX: as in the textures)
        const meshController = createTnfsCarMeshController(obj, carColors, assetsPath, !isPsxCar);
        this.meshController = meshController;
        // the tyre textures animate as if the car drove along x at the wheel speed, as nfs-web's /car-tex-debug
        let speed = 0;
        let x = 0;
        const dt = 1000 / 30;
        this.tyresTimer = setInterval(() => {
          x += (speed * 1.25 * dt) / 1000;
          meshController.updateTyres(dt, speed, 0, 0, { x, y: 0, z: 0 });
          meshController.updateLights(dt);
        }, dt) as any as number;
        this.customControls = [
          {
            title: 'TNFS car features',
            controls: [
              // PSX: only the models with such CLUT entries have the lights
              ...(!isPsxCar || carColors?.tail_lights
                ? [
                    {
                      label: 'Brake lights on',
                      type: 'checkbox',
                      value: false,
                      change: (v: boolean) => {
                        meshController.tailLightsOn = v;
                      },
                    } as EditorControl,
                  ]
                : []),
              ...(isPsxCar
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
                      } as EditorControl,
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
                    } as EditorControl,
                  ]),
              ...(meshController.hasWheels
                ? [wheelSpeedControl(v => (speed = v)), steeringControl(v => (meshController.steeringAngle = v))]
                : []),
            ],
          },
        ];
        this.cdr.markForCheck();
      } catch (err) {
        // pass
      }
    }
  }

  private disposeMeshController() {
    clearInterval(this.tyresTimer);
    this.tyresTimer = undefined;
    this.meshController?.dispose();
    this.meshController = null;
  }

  private serializerSettings = {
    geometry__save_obj: true,
    geometry__save_blend: false,
    geometry__export_to_gg_web_engine: false,
  };

  private previewLoad: Promise<void> = Promise.resolve();

  // The model exported again, one export at a time: `cleared` (another model) shows none until it is loaded, an edit
  // of this one keeps showing it while it is exported
  protected loadPreview(cleared: boolean): Promise<void> {
    if (cleared) {
      this.previewPaths$.next(null);
      this.texturesPath = null;
      this.textureNames = [];
    }
    const resourceId = this.resourceId;
    this.previewLoad = this.previewLoad
      .then(async () => {
        if (!resourceId || resourceId !== this.resourceId) {
          return;
        }
        // the backend has the edits made so far
        await this.changes.settled();
        const paths = await this.mainService.api.serializeResource(resourceId, null, this.serializerSettings);
        if (resourceId !== this.resourceId) {
          return;
        }
        const objPath = paths.find(x => x.endsWith('.obj'))!;
        const mtlPath = paths.find(x => x.endsWith('.mtl'))!;
        this.previewPaths$.next([objPath, mtlPath]);
        this.texturesPath = objPath.substring(0, objPath.lastIndexOf('/')) + '/assets';
        try {
          this.textureNames = mtlBitmapNames(await (await fetch(`${mtlPath}?v=${Date.now()}`)).text());
        } catch {
          this.textureNames = [];
        }
        this.cdr.markForCheck();
      })
      .catch(err => console.error('Could not export the model', err));
    return this.previewLoad;
  }
}
