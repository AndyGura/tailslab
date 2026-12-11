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
import { Object3D } from 'three';
import {
  EditorControlGroup,
  HandlesPreview,
  ViewFilterOpts,
  ModelEditorComponent,
} from '../../common/model-editor/model-editor.component';
import { CAR_FEATURES_TITLE, carFeatureControls } from '../../common/model-editor/car-preview-controls';
import { ModelPreviewExport } from '../../common/model-editor/model-preview-export';
import { ShownModelController } from '../../common/model-editor/shown-model-controller';
import {
  Nfs6Ps2CarInfo,
  Nfs6Ps2CarMeshController,
  Nfs6Ps2CarSkin,
} from '../../../../../nfs-three-lib/nfs6-ps2-car-mesh-controller';
import { nfs6Ps2ShadingControls } from '../nfs6-ps2-shading-controls';
import { CompoundBlockUiComponent } from '../../library/compound.block-ui/compound.block-ui.component';
import { AsyncPipe } from '@angular/common';
import { ProceduralSky3dOpts } from '@gg-web-engine/core';
import { proceduralSkySun } from '../../../../../nfs-three-lib/scene-sky';
import { VIEWER_SKY } from '../../common/model-editor/viewer-sky';

// NFS Hot Pursuit 2 PS2 car model (CARS/<car>/GEOMETRY.LZC): 3D preview of the serialized OBJ (`ModelPreviewExport`)
// with LOD filter, paint switcher, wheel controls and the lights ("NFS6 PS2 lights": the light textures and flares of
// `Nfs6Ps2CarMeshController`), lit as in the front end or by the viewer's sky; the position markers moved in the
// "Dummies" edit mode, the flares following the drag
@Component({
  selector: 'app-nfs6-ps2-car-block-ui',
  templateUrl: './nfs6-ps2-car.block-ui.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ModelEditorComponent, CompoundBlockUiComponent, AsyncPipe],
})
export class Nfs6Ps2CarBlockUiComponent extends GuiComponent implements OnChanges, OnDestroy {
  readonly cdr = inject(ChangeDetectorRef);
  readonly preview = new ModelPreviewExport(
    this.mainService,
    this.changes,
    () => this.resourceId,
    () => this.cdr.markForCheck(),
    'textures',
  );

  customControls: EditorControlGroup[] = [];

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

  // the export's file ending with `suffix`, null without
  private exported(suffix: string): string | null {
    return this.preview.files.find(x => x.endsWith(suffix)) ?? null;
  }

  async onObjectLoaded(obj: Object3D) {
    const load = this.shown.start();
    this.customControls = [];
    const carPath = this.exported('/car.json');
    if (!carPath) {
      this.cdr.markForCheck();
      return;
    }
    try {
      // written again by each export
      const loadJson = async (path: string | null) => {
        try {
          return path ? await (await fetch(`${path}?v=${Date.now()}`)).json() : null;
        } catch (err) {
          console.warn(`Cannot load ${path}`, err);
          return null;
        }
      };
      const info: Nfs6Ps2CarInfo = await loadJson(carPath);
      const skins: Nfs6Ps2CarSkin[] = (await loadJson(this.exported('/skins.json'))) || [];
      const baseUrl = carPath.substring(0, carPath.lastIndexOf('/') + 1);
      // OBJLoader reads the vertex colours as sRGB
      const meshController = this.shown.make(
        load,
        () => new Nfs6Ps2CarMeshController(obj, info, skins, baseUrl, { srgbVertexColors: true }),
      );
      if (!meshController) {
        return;
      }
      const controls: EditorControlGroup['controls'] = [];
      if (meshController.skin && skins.length > 1) {
        const label = (skin: Nfs6Ps2CarSkin) => `${skin.label} (${skin.name})`;
        controls.push({
          label: 'Paint',
          type: 'radio',
          options: skins.map(label),
          value: label(skins[0]),
          change: v => (meshController.skin = skins.find(x => label(x) === v)?.name || null),
        });
      }
      if (meshController.hasGameShading) {
        controls.push(...nfs6Ps2ShadingControls(meshController, () => this.sky));
      }
      // the siren's modes are the PS2 game's own
      const features = carFeatureControls(meshController, ['siren']);
      const lights = this.lightControls(meshController);
      this.customControls = [
        ...(features.length > 0 ? [{ title: CAR_FEATURES_TITLE, controls: features }] : []),
        ...(controls.length > 0 ? [{ title: 'NFS6 PS2 car', controls }] : []),
        ...(lights.length > 0 ? [{ title: 'NFS6 PS2 lights', controls: lights }] : []),
      ];
    } catch (err) {
      console.error(err);
    }
    this.cdr.markForCheck();
  }

  /**
   * The car's state the game draws the lights by (CarModel_Draw: the flares, UpdateLightStateTextures: the "on"
   * textures) that is the PS2 game's own: a night race, a traffic car (tail lights on), the siren's modes of a police
   * car (a car with siren flares); the headlights, braking and reverse gear are the car features (`carFeatureControls`)
   */
  private lightControls(c: Nfs6Ps2CarMeshController): EditorControlGroup['controls'] {
    const checkbox = (label: string, key: 'night' | 'traffic') => ({
      label,
      type: 'checkbox' as const,
      value: c.lights[key],
      change: (v: boolean) => c.setLights({ [key]: v }),
    });
    const controls: EditorControlGroup['controls'] = [];
    if (c.hasHeadlights) {
      controls.push(checkbox('Night race (headlights at 0.75)', 'night'));
    }
    if (c.hasBrakeLights) {
      controls.push(checkbox('Traffic car (tail lights at 0.7)', 'traffic'));
    }
    if (c.hasSiren) {
      const modes = ['Off', 'Pursuit', "Player's police car"];
      controls.push({
        label: 'Siren',
        type: 'radio',
        options: modes,
        value: modes[c.lights.siren],
        change: v => c.setLights({ siren: Math.max(0, modes.indexOf(v)) }),
      });
    }
    return controls;
  }

  // object name: <lod>_<part>__<material>. The wheel blur discs (drawn at speed instead of the tyres) and the scuffs
  // (drawn on a damaged car) are groups of their own
  readonly previewViewFilters: ViewFilterOpts[] = [
    {
      name: 'LOD',
      filterGroups: ['High-poly', 'Medium-poly', 'Low-poly', 'Lowest-poly', 'Wheel blur', 'Scuffs'],
      checkedIndex: 0,
      pickFunction: object => {
        if (object.name.includes('_wheel_blur_')) {
          return 4;
        }
        if (object.name.includes('_scuffs__')) {
          return 5;
        }
        const index = ['hp_', 'mp_', 'lp_', 'vlp_'].findIndex(x => object.name.startsWith(x));
        return index >= 0 ? index : 0;
      },
    },
  ];

  /** A dragged position marker (the spatial edit kind `dummy`) takes its light flare along until the model is loaded
   * again */
  onHandlesPreview(preview: HandlesPreview) {
    if (preview.kind === 'dummy') {
      preview.moves.forEach(({ id, position }) => this.meshController?.moveDummy(id, position));
    }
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
