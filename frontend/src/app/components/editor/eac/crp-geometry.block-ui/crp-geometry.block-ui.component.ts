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
  EditorControl,
  EditorControlGroup,
  EditorControlTabs,
  HandlesPreview,
  MeshDrawRule,
  ModelEditorComponent,
} from '../../common/model-editor/model-editor.component';
import { CAR_FEATURES_TITLE, carFeatureControls } from '../../common/model-editor/car-preview-controls';
import { Object3D, SRGBColorSpace, Texture, TextureLoader, Vector3 } from 'three';
import {
  NFS5_ANIMATIONS,
  NFS5_ZONE_NAMES,
  NFS5_ZONES,
  Nfs5CarData,
  Nfs5CarMeshController,
  nfs5RaceLodRange,
} from '../../../../../nfs-three-lib/nfs5-car-mesh-controller';
import { TrackMapBlockUiComponent } from '../track-map.block-ui/track-map.block-ui.component';
import { AsyncPipe } from '@angular/common';
import { ModelPreviewExport } from '../../common/model-editor/model-preview-export';
import { ShownModelController } from '../../common/model-editor/shown-model-controller';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { BlockSchema } from '../../types';
import { idToPath } from '../../../../utils/join-id';
import { CrpPolygonPropertiesComponent } from './crp-polygon-properties/crp-polygon-properties.component';

const checkbox = (label: string, value: boolean, change: (v: boolean) => void): EditorControl => ({
  label,
  type: 'checkbox',
  value,
  change,
});

const slider = (
  label: string,
  minValue: number,
  maxValue: number,
  valueStep: number,
  value: number,
  change: (v: number) => void,
  format?: (v: number) => string,
): EditorControl => ({ label, type: 'slider', minValue, maxValue, valueStep, value, change, format });

// hits along the car's axes: the push on the car, model axes (x left, y backward, z up)
const HITS: [string, Vector3][] = [
  ['Hit front', new Vector3(0, 1, 0)],
  ['Hit rear', new Vector3(0, -1, 0)],
  ['Hit left', new Vector3(-1, 0, 0)],
  ['Hit right', new Vector3(1, 0, 0)],
  ['Hit front left', new Vector3(-1, 1, 0).normalize()],
  ['Hit front right', new Vector3(1, 1, 0).normalize()],
  ['Hit rear left', new Vector3(-1, -1, 0).normalize()],
  ['Hit rear right', new Vector3(1, -1, 0).normalize()],
  ['Hit roof', new Vector3(0, 0, -1)],
];

const DETAILS = ['Low', 'Medium', 'High'];

// the folder beside a CRP model's OBJ its textures are exported to (serializers/misc/nfs5_car_model.py
// NFS5_MODEL_TEXTURES_FOLDER)
export const NFS5_MODEL_TEXTURES_FOLDER = 'assets';

// the sidebar's tabs: the car as the front end's showroom draws it (Nfs5CarMeshController.frontEnd), or in a race
const TAB_SHOWROOM = 'Showroom';
const TAB_RACE = 'Race';
// the animations of the driver (right arm, left arm, body): the showroom has none
const DRIVER_ANIMATIONS = [4, 5, 6];

// the game's car chrome option (CARCHROME, Nfs5CarMeshController.carChrome)
const CAR_CHROME = ['0 (windows only)', '1', '2'];

// the specular pass's source: the game's textures (the export's copies of carcmn.fsh) or the viewer's sky
const REFLECTIONS_OFF = 'Off';
const REFLECTIONS_RACE = "Game's (race: SPC1..3)";
const REFLECTIONS_FRONT_END = "Game's (front end: FEDU, FE, FESH)";
const REFLECTIONS_SKY = 'Sky (dimmed to the game)';

// the edit kinds of a CRP model (`CrpMeshSpatialEditable`); the others are a track's (`Nfs5TrackSpatialEditable`)
const MODEL_EDIT_KINDS = ['vertex', 'polygon', 'dummy'];

// a model of the front end's 3D rooms (`FEData/Models/*.crp`: dealerships, factory, garage, victory room, track), as
// the export tells them (`is_nfs5_front_end_model`)
const isFrontEndModelPath = (path: string): boolean => /(^|[\\/])fedata[\\/]models[\\/][^\\/]*$/i.test(path);

// NFS5 CRP geometry: cars and the front end's models open in the model editor (their vertices, normals and triangles
// edited there, the triangles' properties in `CrpPolygonPropertiesComponent`), tracks ("karT") in the shared track
// viewer
@Component({
  selector: 'app-crp-geometry-block-ui',
  templateUrl: './crp-geometry.block-ui.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TrackMapBlockUiComponent, ModelEditorComponent, CrpPolygonPropertiesComponent, AsyncPipe],
  host: { '[class.full-screen-editor]': '!isTrack' },
})
export class CrpGeometryBlockUiComponent extends GuiComponent implements OnChanges, OnDestroy {
  readonly cdr = inject(ChangeDetectorRef);
  // a track is no model: it is exported by the track viewer
  readonly preview = new ModelPreviewExport(
    this.mainService,
    this.changes,
    () => (this.isTrack ? undefined : this.resourceId),
    () => this.cdr.markForCheck(),
    NFS5_MODEL_TEXTURES_FOLDER,
  );

  isTrack = false;
  // the schemas the track viewer and the model editor get, each with its edit kinds: a track's (props, terrain, road,
  // lights, sounds, AI lines) and a model's (vertices, polygons, dummies)
  trackSchema: BlockSchema | undefined;
  modelSchema: BlockSchema | undefined;

  customControls: EditorControlGroup[] = [];
  customControlTabs: EditorControlTabs | null = null;
  // the car's articles drawn by the controller's rules: the outliner lists them
  meshDrawRule: MeshDrawRule | null = null;
  // the Showroom tab picked (kept for the next models)
  private showroom = false;
  // the Race tab's replay (kept for the next models)
  private replay = false;
  // the polygons selected in the editor
  selectedPolygons: SpatialHandle[] = [];
  // the texture of each material (`nfs5MaterialTextures` of the export's extra JSON)
  materialTextures: { [material: string]: string | null } = {};

  private readonly shown = new ShownModelController<Nfs5CarMeshController>();

  // the controller of the model shown
  private get meshController(): Nfs5CarMeshController | null {
    return this.shown.value;
  }

  // the export's specular textures (`nfs5SpecularTextures`), by level
  private specularTextures: { race: (Texture | null)[]; frontEnd: (Texture | null)[] } | null = null;

  private reflections = REFLECTIONS_RACE;

  ngOnChanges(changes: SimpleChanges): void {
    if (changes.hasOwnProperty('resourceSchema')) {
      const kinds: any[] = this.resourceSchema?.['spatial_edit'] || [];
      // a car's or front-end model's export imports back, a track's does not (CrpGeometrySerializer.deserialize): a
      // track is exported with the converter's settings, not the import's patch (OBJ files)
      const serialization = this.resourceSchema?.['serialization'];
      const withKinds = (track: boolean) =>
        this.resourceSchema
          ? ({
              ...this.resourceSchema,
              spatial_edit: kinds.filter(k => MODEL_EDIT_KINDS.includes(k.kind) !== track),
              ...(track && serialization
                ? { serialization: { ...serialization, reversible: false, reversible_settings_patch: {} } }
                : {}),
            } as BlockSchema)
          : undefined;
      this.trackSchema = withKinds(true);
      this.modelSchema = withKinds(false);
    }
    if (changes.hasOwnProperty('resourceId') || changes.hasOwnProperty('resourceData')) {
      this.isTrack = this.resourceData?.resource_id === 'karT';
    }
    if (changes.hasOwnProperty('resourceId')) {
      this.selectedPolygons = [];
      this.preview.load(true).then();
    } else if (changes.hasOwnProperty('resourceData')) {
      this.preview.load(false).then();
    }
  }

  // the part of a mesh, as the handles of `CrpMeshSpatialEditable` name it: "<article>/<level>/<frame>"; a damaged copy
  // holds no handle
  meshPartFunc(object: Object3D): string | null {
    const info = Nfs5CarMeshController.parseMeshName(object.name);
    return info && !info.isDamaged && info.articleIndex !== null
      ? `${info.articleIndex}/${info.lod}/${info.animationFrame}`
      : null;
  }

  get isFrontEndModel(): boolean {
    return !!this.resourceId && isFrontEndModelPath(idToPath(this.resourceId));
  }

  // mesh name: <article name>_a<article index>_LOD<lod>_ai<animation frame>[_<texture>][_damaged]
  previewObjectGroupFunc(object: Object3D): string {
    const info = Nfs5CarMeshController.parseMeshName(object.name);
    return info
      ? `${info.article}${info.articleIndex !== null ? ` #${info.articleIndex}` : ''} LOD${info.lod}` +
          (info.isDamaged ? ' damaged' : '')
      : object.name;
  }

  async onObjectLoaded(obj: Object3D) {
    const load = this.shown.start();
    try {
      let extra: any = {};
      if (this.preview.extraPath) {
        try {
          extra = await (await fetch(`${this.preview.extraPath}?v=${Date.now()}`)).json();
        } catch (err) {
          console.warn('Cannot load the NFS5 car data', err);
        }
      }
      const car: Nfs5CarData | null = extra.nfs5Car ?? null;
      const controller = this.shown.make(
        load,
        () =>
          new Nfs5CarMeshController(obj, {
            car,
            damageZones: extra.nfs5DamageZones ?? null,
            faceMaterials: extra.nfs5Materials ?? null,
          }),
      );
      if (!controller) {
        return;
      }
      this.materialTextures = extra.nfs5MaterialTextures ?? {};
      this.meshDrawRule = controller.hasModelData
        ? { drawn: mesh => controller.isShown(mesh), hide: hidden => controller.setHiddenMeshes(hidden) }
        : null;
      this.disposeGlareTextures();
      const [glareTextures, pageTexels] = await Promise.all([
        this.loadGlareTextures(extra.nfs5GlareTextures),
        this.loadPageTexels(car),
      ]);
      if (this.meshController !== controller) {
        // another model loaded meanwhile
        Object.values(glareTextures).forEach(t => t?.dispose());
        return;
      }
      this.glareTextures = glareTextures;
      controller.glareTextures = glareTextures;
      if (this.isFrontEndModel) {
        // the front end draws its rooms with the car model code, every light on, no paint, no driver (FUN_004d1160
        // kind 2), its images (the .tpg's frontend=1), the most detailed level only (0x439f90): the glares to look at
        controller.setAllLightsOn();
        controller.frontEnd = true;
        controller.lod = 0;
        controller.setPageTexels(pageTexels);
        this.disposeSpecularTextures();
        this.customControlTabs = null;
        this.customControls = this.frontEndControls(controller);
        this.cdr.markForCheck();
        return;
      }
      controller.frontEnd = this.showroom && controller.hasModelData;
      if (!controller.frontEnd) {
        this.fitRaceLod(controller);
      }
      controller.setPageTexels(pageTexels);
      this.disposeSpecularTextures();
      const specularTextures = await this.loadSpecularTextures(extra.nfs5SpecularTextures);
      if (this.meshController !== controller) {
        // another model loaded meanwhile
        [...(specularTextures?.race ?? []), ...(specularTextures?.frontEnd ?? [])].forEach(t => t?.dispose());
        return;
      }
      this.specularTextures = specularTextures;
      if (this.reflections !== REFLECTIONS_OFF && !specularTextures) {
        this.reflections = REFLECTIONS_SKY;
      }
      this.applyReflections(controller);
      this.state = { tach: 0, speedo: 0, lateral: 0, longitudinal: 0, reverse: false, hitSpeed: 100 };
      this.customControlTabs = controller.hasModelData ? this.controlTabs(controller) : null;
      this.customControls = this.controls(controller);
      this.cdr.markForCheck();
    } catch (err) {
      console.error(err);
    }
  }

  private state = { tach: 0, speedo: 0, lateral: 0, longitudinal: 0, reverse: false, hitSpeed: 100 };

  /**
   * The controls of a front-end model: its glares. The front end draws the most detailed level only, which the car
   * detail changes nothing of (no wheels, driver nor damage)
   */
  private frontEndControls(c: Nfs5CarMeshController): EditorControlGroup[] {
    return c.hasGlares
      ? [{ title: 'NFS5 front-end model', controls: [checkbox('Show glares', c.showGlares, v => (c.showGlares = v))] }]
      : [];
  }

  /** A texture of the export (a path relative to the `_extra.json`), null without */
  private async loadTexture(path: string | null | undefined): Promise<Texture | null> {
    if (!path || !this.preview.extraPath) {
      return null;
    }
    try {
      const texture = await new TextureLoader().loadAsync(
        new URL(path, new URL(this.preview.extraPath, location.href)).href,
      );
      texture.colorSpace = SRGBColorSpace;
      return texture;
    } catch (err) {
      console.warn('Cannot load the NFS5 texture', path, err);
      return null;
    }
  }

  /** The export's copies of the game's specular textures (paths relative to the `_extra.json`), null without */
  private async loadSpecularTextures(paths: { race?: (string | null)[]; frontEnd?: (string | null)[] } | undefined) {
    if (!paths) {
      return null;
    }
    const race = await Promise.all([0, 1, 2].map(i => this.loadTexture(paths.race?.[i])));
    const frontEnd = await Promise.all([0, 1, 2].map(i => this.loadTexture(paths.frontEnd?.[i])));
    return race.some(t => t) || frontEnd.some(t => t) ? { race, frontEnd } : null;
  }

  /** The export's copies of the game's glare textures (`nfs5GlareTextures`: name -> path relative to the `_extra.json`) */
  private async loadGlareTextures(paths: { [name: string]: string } | undefined): Promise<{ [name: string]: Texture }> {
    const result: { [name: string]: Texture } = {};
    for (const [name, path] of Object.entries(paths ?? {})) {
      const texture = await this.loadTexture(path);
      if (texture) {
        result[name] = texture;
      }
    }
    return result;
  }

  /** The images of the texture pages (`nfs5Car.pageLayers.file`, gzip-compressed, relative to the `_extra.json`) */
  private async loadPageTexels(car: Nfs5CarData | null): Promise<Uint8Array | null> {
    const file = car?.pageLayers?.file;
    if (!file || !this.preview.extraPath) {
      return null;
    }
    try {
      const response = await fetch(new URL(`${file}?v=${Date.now()}`, new URL(this.preview.extraPath, location.href)));
      if (!response.ok || !response.body) {
        return null;
      }
      return new Uint8Array(
        await new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer(),
      );
    } catch (err) {
      console.warn('Cannot load the NFS5 texture pages', file, err);
      return null;
    }
  }

  private glareTextures: { [name: string]: Texture } = {};

  private disposeGlareTextures() {
    Object.values(this.glareTextures).forEach(t => t.dispose());
    this.glareTextures = {};
  }

  private disposeSpecularTextures() {
    for (const texture of [...(this.specularTextures?.race ?? []), ...(this.specularTextures?.frontEnd ?? [])]) {
      texture?.dispose();
    }
    this.specularTextures = null;
  }

  /** The specular pass's source picked in `reflections` */
  private applyReflections(c: Nfs5CarMeshController) {
    c.reflectionsEnabled = this.reflections !== REFLECTIONS_OFF;
    c.reflectionTextures =
      this.reflections === REFLECTIONS_RACE
        ? (this.specularTextures?.race ?? [null, null, null])
        : this.reflections === REFLECTIONS_FRONT_END
          ? (this.specularTextures?.frontEnd ?? [null, null, null])
          : [null, null, null];
  }

  private controlTabs(c: Nfs5CarMeshController): EditorControlTabs {
    return {
      options: [TAB_SHOWROOM, TAB_RACE],
      value: this.showroom ? TAB_SHOWROOM : TAB_RACE,
      change: v => this.pickTab(c, v === TAB_SHOWROOM),
    };
  }

  /**
   * The car drawn as the showroom or a race draws it; what the other tab has no controls for goes back to the car at
   * rest: in the showroom no speed, lights, driver motion nor in-car view and the most detailed level, in a race the doors, hood, trunk and spoiler
   * closed and the top up. The editor gives the controls of the tab the values set in them before
   */
  private pickTab(c: Nfs5CarMeshController, showroom: boolean) {
    this.showroom = showroom;
    if (showroom) {
      this.state = { ...this.state, tach: 0, speedo: 0, lateral: 0, longitudinal: 0, reverse: false };
      c.speed = 0;
      c.steeringAngle = 0;
      c.setNeedles(0, 0);
      c.setDriverMotion(0, 0, false);
      c.horn = false;
      c.wing = 0;
      c.view = 'outside';
      c.lod = 0;
      c.setLights({
        headlights: false,
        brake: false,
        reverse: false,
        left: false,
        right: false,
        hazard: false,
        blink: false,
        popUp: 0,
      });
    } else {
      c.hoodOpen = 0;
      c.trunkOpen = 0;
      c.setDoorOpen('left', 0);
      c.setDoorOpen('right', 0);
      c.moveSpoiler = 0;
      c.cabrioAnimation = 0;
      this.fitRaceLod(c);
    }
    c.frontEnd = showroom;
    this.refreshControls(c);
  }

  /** The levels of detail a race draws the car at (`nfs5RaceLodRange`), its `lod` put in them */
  private fitRaceLod(c: Nfs5CarMeshController): [number, number] {
    const range = nfs5RaceLodRange(c.detail, this.replay);
    c.lod = Math.min(Math.max(c.lod, range[0]), range[1]);
    return range;
  }

  private refreshControls(c: Nfs5CarMeshController) {
    this.customControls = this.controls(c);
    this.cdr.markForCheck();
  }

  /** The controls of every state Porsche.exe changes on a car (Nfs5CarMeshController) */
  private controls(c: Nfs5CarMeshController): EditorControlGroup[] {
    if (!c.hasModelData) {
      const features = carFeatureControls(c);
      return features.length ? [{ title: CAR_FEATURES_TITLE, controls: features }] : [];
    }
    const s = this.state;
    const drivers = ['None', ...Array.from({ length: 8 }, (_, i) => `Driver ${i}`)];
    const car: EditorControl[] = [];
    if (c.styleNames.length) {
      car.push({
        label: 'Body style',
        type: 'radio',
        options: c.styleNames,
        value: c.styleNames[c.bodyStyle] ?? c.styleNames[0],
        change: v => {
          c.bodyStyle = Math.max(0, c.styleNames.indexOf(v));
          // the convertible top depends on the style
          this.refreshControls(c);
        },
      });
    }
    if (!this.showroom) {
      const [nearest, farthest] = this.fitRaceLod(c);
      car.push(
        {
          label: 'Driver (the front end draws 0..7)',
          type: 'radio',
          options: drivers,
          value: c.driver === null ? 'None' : `Driver ${c.driver}`,
          change: v => (c.driver = v === 'None' ? null : drivers.indexOf(v) - 1),
        },
        {
          label: 'View',
          type: 'radio',
          options: ['Outside', 'In-car'],
          value: c.view === 'cockpit' ? 'In-car' : 'Outside',
          change: v => (c.view = v === 'In-car' ? 'cockpit' : 'outside'),
        },
        // the race's levels by the car detail; the most detailed one is the showroom's only (0x439f90)
        slider('Level of detail (by distance)', nearest, farthest, 1, c.lod, v => (c.lod = v)),
        checkbox('Replay (one level more detailed at medium / high detail)', this.replay, v => {
          this.replay = v;
          this.refreshControls(c);
        }),
      );
    }
    car.push({
      label: 'Car detail (game option)',
      type: 'radio',
      options: DETAILS,
      value: DETAILS[c.detail],
      change: v => {
        c.detail = DETAILS.indexOf(v);
        if (!this.showroom) {
          // the race's levels of detail change with it
          this.refreshControls(c);
        }
      },
    });
    if (this.showroom) {
      if (c.hasCabrio && c.animationFrames(1)) {
        car.push({
          label: 'Convertible top (up .. down)',
          type: 'slider',
          minValue: 0,
          maxValue: 1,
          valueStep: 0.05,
          value: c.cabrioAnimation,
          playStep: 0.05,
          change: v => (c.cabrioAnimation = v),
        });
      }
    } else {
      if (c.hasCabrio) {
        car.push(checkbox('Convertible top down', c.cabrioDown, v => (c.cabrioDown = v)));
      }
      car.push(
        checkbox('Race number (decals)', c.raceNumber, v => (c.raceNumber = v)),
        checkbox('Tiny car cheat (antenna)', c.tinyCar, v => (c.tinyCar = v)),
      );
      if (c.hasNightTextures) {
        car.push(checkbox('Night track textures (lit gauges)', c.night > 0, v => (c.night = v ? 1 : 0)));
      }
    }

    const motion = () => c.setDriverMotion(s.lateral, s.longitudinal, s.reverse);
    const driving: EditorControl[] = [
      slider(
        'Rev counter needle',
        -0.5,
        0.5,
        0.01,
        s.tach,
        v => c.setNeedles((s.tach = v), s.speedo),
        v => `${v} turn`,
      ),
      slider(
        'Speedometer needle',
        -0.5,
        0.5,
        0.01,
        s.speedo,
        v => c.setNeedles(s.tach, (s.speedo = v)),
        v => `${v} turn`,
      ),
      slider(
        'Lateral acceleration (driver)',
        -20,
        20,
        0.5,
        s.lateral,
        v => {
          s.lateral = v;
          motion();
        },
        v => `${v} m/s²`,
      ),
      slider(
        'Longitudinal acceleration (driver)',
        -20,
        20,
        0.5,
        s.longitudinal,
        v => {
          s.longitudinal = v;
          motion();
        },
        v => `${v} m/s²`,
      ),
      checkbox('Reversing (the driver looks back)', s.reverse, v => {
        s.reverse = v;
        motion();
      }),
      checkbox('Horn (right arm)', c.horn, v => (c.horn = v)),
    ];
    if (c.animationFrames(2)) {
      driving.push(slider('Speed wing raised', 0, 1, 0.05, c.wing, v => (c.wing = v)));
    }

    const parts: EditorControl[] = [
      slider('Hood open', 0, 1, 0.05, c.hoodOpen, v => (c.hoodOpen = v)),
      slider('Trunk open', 0, 1, 0.05, c.trunkOpen, v => (c.trunkOpen = v)),
      slider('Left door open', 0, 1, 0.05, c.doorOpen('left'), v => c.setDoorOpen('left', v)),
      slider('Right door open', 0, 1, 0.05, c.doorOpen('right'), v => c.setDoorOpen('right', v)),
      slider('Moving spoiler raised', 0, 1, 0.05, c.moveSpoiler, v => (c.moveSpoiler = v)),
    ];

    // the headlights, braking and reverse gear are the car features (`carFeatureControls`)
    const lights: EditorControl[] = [
      checkbox('Left indicator', false, v => c.setLights({ left: v })),
      checkbox('Right indicator', false, v => c.setLights({ right: v })),
      checkbox('Hazard lights (out of the race)', false, v => c.setLights({ hazard: v })),
      checkbox('Blink phase', false, v => c.setLights({ blink: v })),
    ];
    if (c.hasPopUpHeadlights) {
      lights.push(slider('Pop-up headlights raised', 0, 1, 0.05, 0, v => c.setLights({ popUp: v })));
    }
    if (c.hasGlares) {
      lights.push(checkbox('Show glares', c.showGlares, v => (c.showGlares = v)));
    }

    // the specular pass (Porsche.exe R3DSpecularTextureLayer): the game's textures when the export has them, else
    // the viewer's sky
    const sources = [
      REFLECTIONS_OFF,
      ...(this.specularTextures ? [REFLECTIONS_RACE, REFLECTIONS_FRONT_END] : []),
      REFLECTIONS_SKY,
    ];
    const reflections: EditorControl[] = [
      {
        label: 'Reflections',
        type: 'radio',
        options: sources,
        value: sources.includes(this.reflections) ? this.reflections : REFLECTIONS_SKY,
        change: v => {
          this.reflections = v;
          this.applyReflections(c);
        },
      },
      {
        label: 'Car chrome (game option)',
        type: 'radio',
        options: CAR_CHROME,
        value: CAR_CHROME[c.carChrome],
        change: v => (c.carChrome = Math.max(0, CAR_CHROME.indexOf(v))),
      },
    ];

    const features = carFeatureControls(c);
    const result: EditorControlGroup[] = [
      ...(!this.showroom && features.length ? [{ title: CAR_FEATURES_TITLE, controls: features }] : []),
      { title: 'NFS5 car', controls: car },
      this.showroom
        ? { title: 'NFS5 doors, hood, trunk, spoiler', controls: parts }
        : { title: 'NFS5 driving', controls: driving },
    ];
    const variants = this.variantControls(c);
    if (variants.length) {
      result.push({ title: 'NFS5 part variants (geometry slots)', controls: variants });
    }
    if (!this.showroom) {
      result.push({ title: 'NFS5 lights', controls: lights });
    }
    if (c.hasReflections) {
      result.push({ title: 'NFS5 reflections', controls: reflections });
    }
    if (c.isPaintable) {
      // the record's _COLORCONFIG: body, accent 1, accent 2, interior
      const colors = [0xb00000, 0xffffff, 0x202020, 0x505050];
      let stripePackage = 0;
      const paint = () => this.shown.debounce(() => c.setPaint(colors, stripePackage));
      const paintControls: EditorControl[] = [
        checkbox('Paint (tinted as the game draws it)', c.paintEnabled, v => {
          if (v) {
            c.setPaint(colors, stripePackage);
          } else {
            c.paintEnabled = false;
          }
        }),
        ...['Body colour', 'Accent colour 1', 'Accent colour 2', 'Interior colour'].map((label, i): EditorControl => ({
          label,
          type: 'color',
          value: colors[i],
          change: v => {
            colors[i] = v;
            paint();
          },
        })),
      ];
      if (c.stripePackages > 1) {
        paintControls.push(
          slider('Stripe package', 0, c.stripePackages - 1, 1, 0, v => {
            stripePackage = v;
            paint();
          }),
        );
      }
      result.push({ title: 'NFS5 paint', controls: paintControls });
    }
    if (c.hasDamage && !this.showroom) {
      result.push({
        title: 'NFS5 damage',
        controls: [
          slider(
            'Hit speed',
            10,
            200,
            5,
            s.hitSpeed,
            v => (s.hitSpeed = v),
            v => `${v} m/s`,
          ),
          ...HITS.map(([label, normal]): EditorControl => ({
            label,
            type: 'button',
            click: () => {
              c.hit(normal, s.hitSpeed);
              this.refreshControls(c);
            },
          })),
          ...Array.from({ length: NFS5_ZONES }, (_, z) =>
            slider(`Zone ${z} (${NFS5_ZONE_NAMES[z]})`, 0, 100, 1, c.getZoneDamage(z), v => c.setZoneDamage(z, v)),
          ),
          {
            label: 'Repair',
            type: 'button',
            click: () => {
              c.repair();
              this.refreshControls(c);
            },
          },
        ],
      });
    }
    // the race draws no convertible top animation, the showroom no driver
    const animations = NFS5_ANIMATIONS.map((name, i) => ({ name, i, frames: c.animationFrames(i) })).filter(
      a => a.i > 0 && a.frames > 1 && (this.showroom ? !DRIVER_ANIMATIONS.includes(a.i) : a.i !== 1),
    );
    if (animations.length) {
      result.push({
        title: 'NFS5 animation frames',
        controls: animations.map(a => ({
          ...slider(`${a.name} (animation ${a.i})`, 0, a.frames - 1, 0.1, 0, v => c.setAnimation(a.i, v)),
          // a frame per tick, as the outliner plays the frames of a group
          playStep: 1,
        })),
      });
    }
    return result;
  }

  /**
   * The slots of the geometry configuration (the record's GEOMCONFIG) the model has variants of, over the values the
   * body style and the race give them: each value named by the articles and images it draws (a texture slot 60..119
   * by its images only)
   */
  private variantControls(c: Nfs5CarMeshController): EditorControl[] {
    const STYLE = 'As the body style sets it';
    // an article's or image's name without its variant number: "Interior3" -> "Interior", "Wiper1a" -> "Wiper"
    const stem = (name: string) => name.replace(/\d+[a-z]?$/i, '') || name;
    const list = (names: string[], count = 3) =>
      [...new Set(names)].slice(0, count).join(', ') + (new Set(names).size > count ? ', ...' : '');
    const controls: EditorControl[] = [];
    for (const choice of c.slotChoices) {
      if (choice.values.length < 2) {
        continue;
      }
      const isTexture = choice.slot >= 60;
      const names = choice.values.map((_, i) => [
        ...choice.articles[i],
        ...choice.images[i].map(alias => `image ${alias}`),
      ]);
      const options = [STYLE, ...choice.values.map((v, i) => `${v}: ${list(names[i], 4) || 'nothing'}`)];
      const config = c.getGeometryConfig();
      const set = config[choice.slot] >= 0 ? choice.values.indexOf(config[choice.slot]) : -1;
      const stems = list(
        choice.articles.flat().length ? choice.articles.flat().map(stem) : choice.images.flat().map(stem),
      );
      controls.push({
        label: isTexture ? `Images ${stems} (texture slot ${choice.slot - 60})` : `${stems} (slot ${choice.slot})`,
        type: 'radio',
        options,
        value: set >= 0 ? options[set + 1] : STYLE,
        change: v => {
          const next = c.getGeometryConfig();
          const index = options.indexOf(v) - 1;
          next[choice.slot] = index >= 0 ? choice.values[index] : -1;
          c.setGeometryConfig(next);
        },
      });
    }
    return controls;
  }

  /** A dragged light glare (the spatial edit kind `dummy`) takes its sprites along until the model is loaded again */
  onHandlesPreview(preview: HandlesPreview) {
    if (preview.kind === 'dummy') {
      preview.moves.forEach(({ id, position }) => this.meshController?.moveDummy(id, position));
    }
  }

  ngOnDestroy(): void {
    this.shown.dispose();
    this.disposeSpecularTextures();
    this.disposeGlareTextures();
    this.preview.destroy();
  }
}
