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
  ModelEditorComponent,
} from '../../common/model-editor/model-editor.component';
import { steeringControl, wheelSpeedControl } from '../../common/model-editor/car-preview-controls';
import { Object3D, SRGBColorSpace, Texture, TextureLoader, Vector3 } from 'three';
import {
  NFS5_ANIMATIONS,
  NFS5_ZONE_NAMES,
  NFS5_ZONES,
  Nfs5CarData,
  Nfs5CarMeshController,
} from '../../../../../nfs-three-lib/nfs5-car-mesh-controller';
import { TrackMapBlockUiComponent } from '../track-map.block-ui/track-map.block-ui.component';
import { AsyncPipe } from '@angular/common';
import { ModelPreviewExport } from '../../common/model-editor/model-preview-export';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { BlockSchema } from '../../types';
import { idToPath } from '../../../../utils/join-id';
import { CrpPolygonPropertiesComponent } from './crp-polygon-properties/crp-polygon-properties.component';

const DEGREES = Math.PI / 180;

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

// the game's car chrome option (CARCHROME, Nfs5CarMeshController.carChrome)
const CAR_CHROME = ['0 (windows only)', '1', '2'];

// the specular pass's source: the game's textures (the export's copies of carcmn.fsh) or the viewer's sky
const REFLECTIONS_OFF = 'Off';
const REFLECTIONS_RACE = "Game's (race: SPC1..3)";
const REFLECTIONS_FRONT_END = "Game's (front end: FEDU, FE, FESH)";
const REFLECTIONS_SKY = 'Sky (dimmed to the game)';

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
    'textures',
  );

  isTrack = false;
  // the schema the track viewer gets: without the model's edit kinds (its vertices and triangles are no track handles)
  trackSchema: BlockSchema | undefined;

  customControls: EditorControlGroup[] = [];
  // the polygons selected in the editor
  selectedPolygons: SpatialHandle[] = [];
  // the texture of each material (`nfs5MaterialTextures` of the export's extra JSON)
  materialTextures: { [material: string]: string | null } = {};

  private meshController: Nfs5CarMeshController | null = null;

  // the export's specular textures (`nfs5SpecularTextures`), by level
  private specularTextures: { race: (Texture | null)[]; frontEnd: (Texture | null)[] } | null = null;

  private reflections = REFLECTIONS_RACE;

  ngOnChanges(changes: SimpleChanges): void {
    if (changes.hasOwnProperty('resourceSchema')) {
      this.trackSchema = this.resourceSchema
        ? ({ ...this.resourceSchema, spatial_edit: undefined } as BlockSchema)
        : undefined;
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
    try {
      this.meshController?.dispose();
      let extra: any = {};
      if (this.preview.extraPath) {
        try {
          extra = await (await fetch(`${this.preview.extraPath}?v=${Date.now()}`)).json();
        } catch (err) {
          console.warn('Cannot load the NFS5 car data', err);
        }
      }
      this.materialTextures = extra.nfs5MaterialTextures ?? {};
      const car: Nfs5CarData | null = extra.nfs5Car ?? null;
      const controller = new Nfs5CarMeshController(obj, {
        car,
        damageZones: extra.nfs5DamageZones ?? null,
        faceMaterials: extra.nfs5Materials ?? null,
      });
      this.meshController = controller;
      if (this.isFrontEndModel) {
        // the front end draws its rooms with the car model code, every light on, no paint, no driver (FUN_004d1160
        // kind 2): only the level of detail and the glares to look at
        controller.setAllLightsOn();
        this.disposeSpecularTextures();
        this.customControls = this.frontEndControls(controller);
        this.cdr.markForCheck();
        return;
      }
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
      this.customControls = this.controls(controller);
      this.cdr.markForCheck();
    } catch (err) {
      console.error(err);
    }
  }

  private state = { tach: 0, speedo: 0, lateral: 0, longitudinal: 0, reverse: false, hitSpeed: 100 };

  /** The controls of a front-end model: what the car model code draws differently for it */
  private frontEndControls(c: Nfs5CarMeshController): EditorControlGroup[] {
    const controls: EditorControl[] = [
      slider('Level of detail (by distance)', 0, 6, 1, c.lod, v => (c.lod = v)),
      {
        label: 'Car detail (game option)',
        type: 'radio',
        options: DETAILS,
        value: DETAILS[c.detail],
        change: v => (c.detail = DETAILS.indexOf(v)),
      },
    ];
    if (c.hasGlares) {
      controls.push(checkbox('Show glares', c.showGlares, v => (c.showGlares = v)));
    }
    return [{ title: 'NFS5 front-end model', controls }];
  }

  /** The export's copies of the game's specular textures (paths relative to the `_extra.json`), null without */
  private async loadSpecularTextures(paths: { race?: (string | null)[]; frontEnd?: (string | null)[] } | undefined) {
    if (!paths || !this.preview.extraPath) {
      return null;
    }
    const base = new URL(this.preview.extraPath, location.href);
    const loader = new TextureLoader();
    const load = async (path: string | null | undefined): Promise<Texture | null> => {
      if (!path) {
        return null;
      }
      try {
        const texture = await loader.loadAsync(new URL(path, base).href);
        texture.colorSpace = SRGBColorSpace;
        return texture;
      } catch (err) {
        console.warn('Cannot load the NFS5 specular texture', path, err);
        return null;
      }
    };
    const race = await Promise.all([0, 1, 2].map(i => load(paths.race?.[i])));
    const frontEnd = await Promise.all([0, 1, 2].map(i => load(paths.frontEnd?.[i])));
    return race.some(t => t) || frontEnd.some(t => t) ? { race, frontEnd } : null;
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

  private refreshControls(c: Nfs5CarMeshController) {
    this.customControls = this.controls(c);
    this.cdr.markForCheck();
  }

  /** The controls of every state Porsche.exe changes on a car (Nfs5CarMeshController) */
  private controls(c: Nfs5CarMeshController): EditorControlGroup[] {
    if (!c.hasModelData) {
      return c.hasWheels
        ? [
            {
              title: 'NFS5 car features',
              controls: [wheelSpeedControl(v => (c.speed = v)), steeringControl(v => (c.steeringAngle = v))],
            },
          ]
        : [];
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
      slider('Level of detail (by distance)', 0, 6, 1, c.lod, v => (c.lod = v)),
      {
        label: 'Car detail (game option)',
        type: 'radio',
        options: DETAILS,
        value: DETAILS[c.detail],
        change: v => (c.detail = DETAILS.indexOf(v)),
      },
    );
    if (c.hasCabrio) {
      car.push(checkbox('Convertible top down', c.cabrioDown, v => (c.cabrioDown = v)));
    }
    car.push(
      checkbox('Race number (decals)', c.raceNumber, v => (c.raceNumber = v)),
      checkbox('Tiny car cheat (antenna)', c.tinyCar, v => (c.tinyCar = v)),
    );

    const motion = () => c.setDriverMotion(s.lateral, s.longitudinal, s.reverse);
    const driving: EditorControl[] = [
      wheelSpeedControl(v => (c.speed = v)),
      steeringControl(v => (c.steeringAngle = v)),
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
      slider(
        'Left door',
        0,
        90,
        1,
        0,
        v => c.setDoorOpen('left', (v * DEGREES) / (2 * Math.PI)),
        v => `${v}°`,
      ),
      slider(
        'Right door',
        0,
        90,
        1,
        0,
        v => c.setDoorOpen('right', (v * DEGREES) / (2 * Math.PI)),
        v => `${v}°`,
      ),
      slider('Moving spoiler raised', 0, 1, 0.05, c.moveSpoiler, v => (c.moveSpoiler = v)),
    ];
    if (c.animationFrames(1)) {
      parts.push(
        slider('Convertible top animation (front end)', 0, 1, 0.05, c.cabrioAnimation, v => (c.cabrioAnimation = v)),
      );
    }
    // the parts' geometry switches (the record's GEOMCONFIG) over the race's slots
    for (const choice of c.slotChoices) {
      if (choice.values.length < 2) {
        continue;
      }
      const options = ['Race', ...choice.values.map(String)];
      const config = c.getGeometryConfig();
      const articles = choice.articles.slice(0, 4).join(', ') + (choice.articles.length > 4 ? '...' : '');
      parts.push({
        label: `Slot ${choice.slot} (${articles})`,
        type: 'radio',
        options,
        value: config[choice.slot] >= 0 ? String(config[choice.slot]) : 'Race',
        change: v => {
          const next = c.getGeometryConfig();
          next[choice.slot] = v === 'Race' ? -1 : +v;
          c.setGeometryConfig(next);
        },
      });
    }

    const lights: EditorControl[] = [
      checkbox('Headlights', false, v => c.setLights({ headlights: v })),
      checkbox('Braking', false, v => c.setLights({ brake: v })),
      checkbox('Reverse gear', false, v => c.setLights({ reverse: v })),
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

    const result: EditorControlGroup[] = [
      { title: 'NFS5 car', controls: car },
      { title: 'NFS5 driving', controls: driving },
      { title: 'NFS5 parts', controls: parts },
      { title: 'NFS5 lights', controls: lights },
    ];
    if (c.hasReflections) {
      result.push({ title: 'NFS5 reflections', controls: reflections });
    }
    if (c.isPaintable) {
      // the record's _COLORCONFIG: body, accent 1, accent 2, interior
      const colors = [0xb00000, 0xffffff, 0x202020, 0x505050];
      let stripePackage = 0;
      const paint = () => this.debounced(() => c.setPaint(colors, stripePackage));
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
    if (c.hasDamage) {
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
    const animations = NFS5_ANIMATIONS.map((name, i) => ({ name, i, frames: c.animationFrames(i) })).filter(
      a => a.i > 0 && a.frames > 1,
    );
    if (animations.length) {
      result.push({
        title: 'NFS5 animation frames',
        controls: animations.map(a =>
          slider(`${a.name} (animation ${a.i})`, 0, a.frames - 1, 0.1, 0, v => c.setAnimation(a.i, v)),
        ),
      });
    }
    return result;
  }

  private debounceTimer: any = null;

  private debounced(func: () => void) {
    if (this.debounceTimer) {
      clearTimeout(this.debounceTimer);
    }
    this.debounceTimer = setTimeout(func, 50);
  }

  ngOnDestroy(): void {
    this.meshController?.dispose();
    this.disposeSpecularTextures();
    this.preview.destroy();
  }
}
