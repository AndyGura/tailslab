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
import { Object3D, SRGBColorSpace, Texture, TextureLoader } from 'three';
import {
  EditorControlGroup,
  HandlesPreview,
  ViewFilterOpts,
  ModelEditorComponent,
} from '../../common/model-editor/model-editor.component';
import { CAR_FEATURES_TITLE, carFeatureControls } from '../../common/model-editor/car-preview-controls';
import {
  Nfs6CarDummy,
  Nfs6CarLighting,
  Nfs6CarMeshController,
  Nfs6CarMeshProperties,
  Nfs6CarSkin,
} from '../../../../../nfs-three-lib/nfs6-car-mesh-controller';
import { proceduralSkySun } from '../../../../../nfs-three-lib/scene-sky';
import { VIEWER_SKY } from '../../common/model-editor/viewer-sky';
import { ModelPreviewExport } from '../../common/model-editor/model-preview-export';
import { ShownModelController } from '../../common/model-editor/shown-model-controller';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { EaglPolygonPropertiesComponent } from './eagl-polygon-properties/eagl-polygon-properties.component';
import { AsyncPipe } from '@angular/common';
import { ProceduralSky3dOpts } from '@gg-web-engine/core';

// the environment map of the car: the location's staticenvmap.fsh (a race), Cars/common.fsh "refl" (the frontend)
const ENVIRONMENT_TRACK = 'Track';
const ENVIRONMENT_SHOWROOM = 'Showroom';
// lighting / environment map of the viewer's sky
const ENVIRONMENT_SCENE = 'Scene';

// NFS6 EAGL model (".o" file) in the model editor: the serialized OBJ, textured from the FSH file the model uses; its
// vertices, normals and triangles edited there (`EaglMeshSpatialEditable`), the triangles' properties in
// `EaglPolygonPropertiesComponent`. Car models (car.o in car.viv) are exported with "skins.json" and "lighting.json":
// they get LOD filter, skin switcher, wheel controls, the light glows of vehicle.ini by the light groups ("NFS6
// lights") and the game's shading (Nfs6CarMeshController), lit by a track location (Parkland by default) or the
// viewer's sky; the other models (actors, track compartments, sky) none
@Component({
  selector: 'app-eagl-model-block-ui',
  templateUrl: './eagl-model.block-ui.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ModelEditorComponent, EaglPolygonPropertiesComponent, AsyncPipe],
  host: { class: 'full-screen-editor' },
})
export class EaglModelBlockUiComponent extends GuiComponent implements OnChanges, OnDestroy {
  readonly cdr = inject(ChangeDetectorRef);
  readonly preview = new ModelPreviewExport(
    this.mainService,
    this.changes,
    () => this.resourceId,
    () => this.onExported(),
    'textures',
  );

  customControls: EditorControlGroup[] = [];
  previewViewFilters: ViewFilterOpts[] = [];
  // the polygons selected in the editor
  selectedPolygons: SpatialHandle[] = [];

  // the viewer's sky now (the editor's day / night toggle): its sun lights the model with the scene's lighting
  private sky: ProceduralSky3dOpts = VIEWER_SKY;

  private readonly shown = new ShownModelController<Nfs6CarMeshController>();

  // the controller of the model shown
  private get meshController(): Nfs6CarMeshController | null {
    return this.shown.value;
  }
  // the environment maps and glow images of the model shown by URL, owned by the component: the export writes them
  // again under the same names (Cars/common.fsh, the locations' staticenvmap.fsh picked), so each model loaded has its
  // own, fetched past the browser's copy (`textureVersion`), the ones before disposed with its controller
  private environmentMaps = new Map<string, Texture>();
  private textureVersion = '';
  private textureLoads = 0;

  // a car model (exported with skins.json: `is_eagl_car_model`), else an actor, a track compartment or a sky
  get isCar(): boolean {
    return !!this.exported('/skins.json');
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes.hasOwnProperty('resourceId')) {
      this.selectedPolygons = [];
      this.preview.load(true).then();
    } else if (changes.hasOwnProperty('resourceData')) {
      this.preview.load(false).then();
    }
  }

  // the part of a mesh, as the handles of `EaglMeshSpatialEditable` name it: the mesh index of "mesh_<i>_<texture>", a
  // car's "<lod>_<i>_<geometry>"
  meshPartFunc(object: Object3D): string | null {
    return /^[^_]+_(\d+)_/.exec(object.name)?.[1] ?? null;
  }

  // the export's file ending with `suffix`, null without
  private exported(suffix: string): string | null {
    return this.preview.files.find(x => x.endsWith(suffix)) ?? null;
  }

  // a car model is exported with skins.json: its levels of detail
  private onExported() {
    const viewFilters = this.exported('/skins.json') ? [this.lodViewFilter] : [];
    if (viewFilters.length !== this.previewViewFilters.length) {
      this.previewViewFilters = viewFilters;
    }
    this.cdr.markForCheck();
  }

  async onObjectLoaded(obj: Object3D) {
    const load = this.shown.start();
    this.customControls = [];
    const skinsPath = this.exported('/skins.json');
    const lightingPath = this.exported('/lighting.json');
    if (!skinsPath) {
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
      const extra = await loadJson(this.preview.extraPath);
      const dummies: Nfs6CarDummy[] = extra?.dummies || [];
      const objects: { [name: string]: Nfs6CarMeshProperties } | null = extra?.objects || null;
      const skins: Nfs6CarSkin[] = (await loadJson(skinsPath)) || [];
      const lighting: Nfs6CarLighting | null = await loadJson(lightingPath);
      const meshController = this.shown.make(
        load,
        () => new Nfs6CarMeshController(obj, dummies, skins, lighting, objects),
      );
      if (!meshController) {
        return;
      }
      this.disposeTextures();
      this.textureVersion = `?v=${Date.now()}.${++this.textureLoads}`;
      // relative to lighting.json
      const lightingDir = (lightingPath || '').replace(/[^/]*$/, '');
      let environment = ENVIRONMENT_TRACK;
      const updateEnvironmentMap = () => {
        const path =
          environment === ENVIRONMENT_SHOWROOM ? lighting?.environment_map : meshController.location.environment_map;
        meshController.sceneReflection = environment === ENVIRONMENT_SCENE;
        meshController.environmentMap = path ? this.environmentMap(lightingDir + path) : null;
      };
      updateEnvironmentMap();
      const controls: EditorControlGroup['controls'] = [];
      const locations = lighting?.locations || [];
      if (meshController.hasGameShading) {
        controls.push({
          label: 'Lighting',
          type: 'radio',
          // a car without lighting.json: NFS6_DEFAULT_LOCATION
          options: [...(locations.length ? locations : [meshController.location]).map(x => x.name), ENVIRONMENT_SCENE],
          value: meshController.location.name,
          change: v => {
            meshController.sceneLighting = v === ENVIRONMENT_SCENE ? proceduralSkySun(this.sky) : null;
            meshController.location = locations.find(x => x.name === v) || meshController.location;
            updateEnvironmentMap();
          },
        });
        controls.push({
          label: 'Reflection',
          type: 'radio',
          options: [ENVIRONMENT_TRACK, ...(lighting?.environment_map ? [ENVIRONMENT_SHOWROOM] : []), ENVIRONMENT_SCENE],
          value: environment,
          change: v => {
            environment = v;
            updateEnvironmentMap();
          },
        });
        controls.push({
          label: 'Road light level',
          type: 'slider',
          value: meshController.lightLevel,
          minValue: 0,
          maxValue: 1,
          valueStep: 0.05,
          format: v => v.toFixed(2),
          change: v => (meshController.lightLevel = v),
        });
      }
      if (meshController.skin && skins.length > 1) {
        const label = (skin: Nfs6CarSkin) => `${skin.label} (${skin.name})`;
        controls.push({
          label: 'Skin',
          type: 'radio',
          options: skins.map(label),
          value: label(skins[0]),
          change: v => (meshController.skin = skins.find(x => label(x) === v)?.name || null),
        });
      }
      if (meshController.hasLights) {
        controls.push({
          label: 'Show light bones',
          type: 'checkbox',
          value: meshController.showLights,
          change: v => (meshController.showLights = v),
        });
      }
      const glowTextures: { [path: string]: Texture } = {};
      for (const glow of lighting?.light_glows ?? []) {
        if (glow.texture && !glowTextures[glow.texture]) {
          glowTextures[glow.texture] = this.glowTexture(lightingDir + glow.texture);
        }
      }
      meshController.glowTextures = glowTextures;
      // the head light group's glows are the car's, which the game never switches on
      const features = carFeatureControls(meshController, ['headlights']);
      const lights: EditorControlGroup['controls'] = meshController.hasHeadlights
        ? [
            {
              label: 'Headlights (never on in NFSHP2.exe)',
              type: 'checkbox',
              value: meshController.headlightsOn,
              change: v => (meshController.headlightsOn = v),
            },
          ]
        : [];
      this.customControls = [
        ...(features.length > 0 ? [{ title: CAR_FEATURES_TITLE, controls: features }] : []),
        ...(controls.length > 0 ? [{ title: 'NFS6 car', controls }] : []),
        ...(lights.length > 0 ? [{ title: 'NFS6 lights', controls: lights }] : []),
      ];
    } catch (err) {
      console.error(err);
    }
    this.cdr.markForCheck();
  }

  // car mesh name: <lod>_<geometry index>_<geometry name>
  private readonly lodViewFilter: ViewFilterOpts = {
    name: 'LOD',
    filterGroups: ['High-poly', 'Medium-poly', 'Low-poly', 'Other'],
    checkedIndex: 0,
    pickFunction: object => {
      const index = ['hp_', 'mp_', 'lp_'].findIndex(x => object.name.startsWith(x));
      return index >= 0 ? index : 3;
    },
  };

  private environmentMap(url: string): Texture {
    let texture = this.environmentMaps.get(url);
    if (!texture) {
      // texels as stored: the shader reads them as the game does
      texture = new TextureLoader().load(url + this.textureVersion);
      this.environmentMaps.set(url, texture);
    }
    return texture;
  }

  // a light glow's image (Cars/common.fsh "0001"..), drawn by a MeshBasicMaterial: sRGB
  private glowTexture(url: string): Texture {
    const key = `glow:${url}`;
    let texture = this.environmentMaps.get(key);
    if (!texture) {
      texture = new TextureLoader().load(url + this.textureVersion);
      texture.colorSpace = SRGBColorSpace;
      this.environmentMaps.set(key, texture);
    }
    return texture;
  }

  /** A dragged bone (the spatial edit kind `dummy`, skeleton.o's) takes its light bone and glows along until the model
   * is loaded again */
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
    this.disposeTextures();
  }

  private disposeTextures() {
    for (const texture of this.environmentMaps.values()) {
      texture.dispose();
    }
    this.environmentMaps = new Map();
  }
}
