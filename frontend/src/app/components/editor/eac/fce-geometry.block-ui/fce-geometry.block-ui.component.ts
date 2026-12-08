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
  HandlesPreview,
  ViewFilterOpts,
  ModelEditorComponent,
} from '../../common/model-editor/model-editor.component';
import { steeringControl, wheelSpeedControl } from '../../common/model-editor/car-preview-controls';
import { Box3, BufferAttribute, Mesh, Object3D, SRGBColorSpace, Texture, TextureLoader, Vector3 } from 'three';
import {
  FceCarMeshController,
  FceColor,
  fce3HsbToRgb,
  FceDummy,
  FceVersion,
  FceWheelPosition,
  rgbToFceColor,
} from '../../../../../nfs-three-lib/fce-car-mesh-controller';
import { Fce4CarParts } from '../../../../../nfs-three-lib/fce4-car-parts';
import { FceCarLights, FceHeadlights } from '../../../../../nfs-three-lib/fce-car-lights';
import { AsyncPipe } from '@angular/common';
import { ModelPreviewExport } from '../../common/model-editor/model-preview-export';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { FcePolygonPropertiesComponent } from './fce-polygon-properties/fce-polygon-properties.component';

const rgbOf = ([r, g, b]: [number, number, number]): number => (r << 16) | (g << 8) | b;

const DEGREES = Math.PI / 180;

// the headlights' states (nfs3.exe car+0x660, nfs4.exe car+0x5f4)
const HEADLIGHTS: [string, FceHeadlights][] = [
  ['Off', 0],
  ['Low beams', 1],
  ['High beams', 2],
];

/** A texture of the export's `assets/`, null when the export has none (`glw*.png` without the game's SFX.FSH) */
async function loadAsset(url: string): Promise<Texture | null> {
  try {
    const texture = await new TextureLoader().loadAsync(url);
    texture.colorSpace = SRGBColorSpace;
    return texture;
  } catch {
    return null;
  }
}

const WHEELS: [string, FceWheelPosition | null][] = [
  ['None', null],
  ['Front left', 'frontLeft'],
  ['Front right', 'frontRight'],
  ['Rear left', 'rearLeft'],
  ['Rear right', 'rearRight'],
];

/** A slider of an angle in degrees, `change` gets radians */
const angleControl = (label: string, min: number, max: number, change: (radians: number) => void): EditorControl => ({
  label,
  type: 'slider',
  minValue: min,
  maxValue: max,
  valueStep: 1,
  value: 0,
  format: v => `${v}°`,
  change: v => change(v * DEGREES),
});

// NFS3 / NFS4 FCE models (cars, props) in the model editor: their vertices, normals and triangles are edited there, the
// triangles' properties in `FcePolygonPropertiesComponent`
@Component({
  selector: 'app-fce-geometry-block-ui',
  templateUrl: './fce-geometry.block-ui.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ModelEditorComponent, FcePolygonPropertiesComponent, AsyncPipe],
  host: { class: 'full-screen-editor' },
})
export class FceGeometryBlockUiComponent extends GuiComponent implements OnChanges, OnDestroy {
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
  // the image of each texture page and where V starts on them (`fceTexturePages`, `fceTextureVFromBottom` of the
  // export's extra JSON)
  texturePages: (string | null)[] = [];
  textureVFromBottom = true;

  private meshController: FceCarMeshController | null = null;
  // the lights' textures of the loaded model (glow, beam)
  private lightTextures: (Texture | null)[] = [];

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
      this.disposeMeshController();
      let extra: any = {};
      if (this.preview.extraPath) {
        try {
          extra = await (await fetch(`${this.preview.extraPath}?v=${Date.now()}`)).json();
        } catch (err) {
          console.warn('Cannot load FCE dummies', err);
        }
      }
      this.texturePages = extra.fceTexturePages || [];
      this.textureVFromBottom = extra.fceTextureVFromBottom ?? true;
      if (!this.isCar) {
        // a prop (the cones, the police officers, NFS4's hay bale, median, flare): no car controls, no paint (the games
        // paint the texture pages of an .art with the model's colours, which none of the props has) nor chrome
        // (nfs3.exe draws CONE.FCE without, 0x494170)
        this.meshController = null;
        this.customControls = [];
        this.cdr.markForCheck();
        return;
      }
      const dummies: FceDummy[] = extra.dummies || [];
      if (this.version === 4) {
        this.setTurningVertices(obj, extra.fceTurns || {});
      }
      // default paint is the first color of the car
      const paints = this.paints;
      const meshController = new FceCarMeshController(
        obj,
        this.version,
        dummies,
        paints.map(x => x.color),
        undefined,
        {
          partPositions: extra.fcePartPositions,
          halfSize: this.resourceData?.half_size ?? null,
          // the broken glass texture is in another file (Data/FeArt/3dobj.fsh shat): cracked windows look as before
          brokenGlassTexture: null,
        },
      );
      this.meshController = meshController;
      const controls: EditorControlGroup['controls'] = [];
      if (meshController.isPaintable) {
        paints.forEach(({ label, color }, i) =>
          controls.push({
            label,
            type: 'color',
            value: rgbOf(fce3HsbToRgb(color)),
            // the picked color keeps the transparency of the car's color: it shades the paint (nfs3.exe)
            change: c => this.debounced(() => meshController.setColor(i, rgbToFceColor(c, color.transparency))),
          }),
        );
      }
      if (meshController.hasChrome) {
        // reflects the viewer's sky (no chromeTexture)
        controls.push({
          label: 'Chrome',
          type: 'checkbox',
          value: meshController.chromeEnabled,
          change: v => (meshController.chromeEnabled = v),
        });
      }
      if (meshController.hasWheels) {
        controls.push(
          wheelSpeedControl(v => (meshController.speed = v)),
          steeringControl(v => (meshController.steeringAngle = v)),
          {
            label: 'Handbrake',
            type: 'checkbox',
            value: meshController.handbrake,
            change: v => (meshController.handbrake = v),
          },
        );
      }
      this.customControls = controls.length > 0 ? [{ title: `NFS${this.version} car features`, controls }] : [];
      if (meshController.parts) {
        this.customControls.push(...this.fce4Controls(meshController, meshController.parts, obj));
      }
      const lights = meshController.lights;
      if (lights) {
        this.customControls.push(this.lightControls(lights));
        // the game's textures, `assets/glw3.png` and `assets/glw1.png` of the export (Fce3GeometrySerializer)
        const objPath = this.preview.paths$.value?.[0] ?? '';
        const assets = `${objPath.substring(0, objPath.lastIndexOf('/'))}/assets`;
        const [glow, beam] = await Promise.all([loadAsset(`${assets}/glw3.png`), loadAsset(`${assets}/glw1.png`)]);
        if (this.meshController === meshController) {
          lights.glowTexture = glow;
          lights.beamTexture = beam;
          this.lightTextures = [glow, beam];
        } else {
          glow?.dispose();
          beam?.dispose();
        }
      }
      this.cdr.markForCheck();
    } catch (err) {
      console.error(err);
    }
  }

  /** A dragged dummy (the spatial edit kind `dummy`) takes its light along until the model is loaded again */
  onHandlesPreview(preview: HandlesPreview) {
    if (preview.kind === 'dummy') {
      preview.moves.forEach(({ id, position }) => this.meshController?.moveDummy(+id, position));
    }
  }

  /** The car's state the game draws the lights by (CarDraw_Lights), and the parts they show */
  private lightControls(lights: FceCarLights): EditorControlGroup {
    const controls: EditorControl[] = [
      {
        label: 'Headlights',
        type: 'radio',
        options: HEADLIGHTS.map(([label]) => label),
        value: HEADLIGHTS.find(([, value]) => value === lights.headlights)![0],
        change: v => (lights.headlights = HEADLIGHTS.find(([label]) => label === v)?.[1] ?? 0),
      },
      { label: 'Braking', type: 'checkbox', value: lights.braking, change: v => (lights.braking = v) },
    ];
    if (lights.hasReverse) {
      controls.push({
        label: 'Reverse gear',
        type: 'checkbox',
        value: lights.reversing,
        change: v => (lights.reversing = v),
      });
    }
    if (lights.hasSiren) {
      controls.push({ label: 'Siren (cop)', type: 'checkbox', value: lights.siren, change: v => (lights.siren = v) });
    }
    controls.push({
      // NFS3: the track's HRZ fogDensity, the night tracks 50..80, the day tracks 20 at most
      label: 'Fog density (beams above 30)',
      type: 'slider',
      minValue: 0,
      maxValue: 80,
      valueStep: 1,
      value: lights.fogDensity,
      change: v => (lights.fogDensity = v),
    });
    return { title: `NFS${this.version} lights`, controls };
  }

  /** NFS4 controls: the parts nfs4.exe draws by the car's state, the wheels and the damage of hits */
  private fce4Controls(controller: FceCarMeshController, parts: Fce4CarParts, obj: Object3D): EditorControlGroup[] {
    const partControls: EditorControl[] = [];
    const checkbox = (label: string, value: boolean, change: (v: boolean) => void): EditorControl => ({
      label,
      type: 'checkbox',
      value,
      change,
    });
    // with lights, their headlights state shows them
    if (!controller.lights && (parts.has('OL') || parts.has('ODL'))) {
      partControls.push(checkbox('Headlights (pop-ups, lit dashboard)', parts.headlights, v => (parts.headlights = v)));
    }
    if (parts.has('OT')) {
      partControls.push(checkbox('Roof closed', parts.roofClosed, v => (parts.roofClosed = v)));
    }
    if (parts.has('OD') || parts.has('OND')) {
      partControls.push(checkbox('Driver in the car', parts.driverInCar, v => (parts.driverInCar = v)));
    }
    if (parts.has('OH')) {
      // the game's limit: 0.2 turn
      partControls.push(angleControl('Driver head turn', -72, 72, v => (parts.driverHeadYaw = v)));
    }
    if (parts.has('OS')) {
      // the air brake's angle braking: 0.25 turn
      partControls.push(angleControl('Spoiler angle', 0, 90, v => (parts.spoilerAngle = v)));
    }
    partControls.push(
      angleControl('Body pitch (nose down)', -10, 10, v => (parts.bodyPitch = v)),
      angleControl('Body roll (right side up)', -10, 10, v => (parts.bodyRoll = v)),
    );
    const wheelControls: EditorControl[] = [];
    if (controller.hasWheels) {
      const damage = (label: string, positions: FceWheelPosition[]): EditorControl => ({
        label,
        type: 'slider',
        minValue: 0,
        maxValue: 1,
        valueStep: 0.05,
        value: 0,
        change: v => positions.forEach(p => controller.setWheelDamage(p, v)),
      });
      let hidden: FceWheelPosition | null = null;
      wheelControls.push(
        damage('Front wheels damage', ['frontLeft', 'frontRight']),
        damage('Rear wheels damage', ['rearLeft', 'rearRight']),
        checkbox('Front wheels slide', false, v => (controller.frontSliding = v)),
        checkbox('Rear wheels slide', false, v => (controller.rearSliding = v)),
        {
          label: 'Hidden wheel (spike strips)',
          type: 'radio',
          options: WHEELS.map(([label]) => label),
          value: WHEELS[0][0],
          change: v => {
            if (hidden) {
              controller.setWheelHidden(hidden, false);
            }
            hidden = WHEELS.find(([label]) => label === v)?.[1] ?? null;
            if (hidden) {
              controller.setWheelHidden(hidden, true);
            }
          },
        },
      );
    }
    const result: EditorControlGroup[] = [
      { title: 'NFS4 parts', controls: partControls },
      ...(wheelControls.length ? [{ title: 'NFS4 wheels', controls: wheelControls }] : []),
    ];
    if (parts.hasDamage) {
      // hits on the middle of the high poly body's sides
      const box = new Box3();
      obj.traverse(o => {
        if (o instanceof Mesh && /^hp_\d+_HB(?=__|$)/.test(o.name)) {
          o.geometry.computeBoundingBox();
          box.union(o.geometry.boundingBox!);
        }
      });
      const c = box.getCenter(new Vector3());
      const hit = { amount: 1, radius: 1 };
      const hitButton = (label: string, point: Vector3): EditorControl => ({
        label,
        type: 'button',
        click: () => parts.hit(point, hit.amount, hit.radius),
      });
      result.push({
        title: 'NFS4 damage',
        controls: [
          {
            label: 'Hit amount',
            type: 'slider',
            minValue: 0,
            maxValue: 1,
            valueStep: 0.05,
            value: hit.amount,
            change: v => (hit.amount = v),
          },
          {
            label: 'Hit radius',
            type: 'slider',
            minValue: 0.1,
            maxValue: 3,
            valueStep: 0.1,
            value: hit.radius,
            format: v => `${v.toFixed(1)} m`,
            change: v => (hit.radius = v),
          },
          hitButton('Hit front', new Vector3(c.x, box.max.y, c.z)),
          hitButton('Hit rear', new Vector3(c.x, box.min.y, c.z)),
          hitButton('Hit left', new Vector3(box.min.x, c.y, c.z)),
          hitButton('Hit right', new Vector3(box.max.x, c.y, c.z)),
          hitButton('Hit top', new Vector3(c.x, c.y, box.max.z)),
          { label: 'Repair', type: 'button', click: () => parts.repair() },
        ],
      });
    }
    return result;
  }

  /**
   * The vertices of :OD and :OH that turn, from the OBJ's extra JSON (`fceTurns`: 1 or 0 per face corner, the OBJ
   * loader's vertex order), as the geometry attribute FceCarMeshController reads (the GLB's `_FCE_TURNS`)
   */
  private setTurningVertices(obj: Object3D, turns: { [mesh: string]: number[] }) {
    obj.traverse(o => {
      const values = turns[o.name];
      if (o instanceof Mesh && values && values.length === o.geometry.getAttribute('position').count) {
        o.geometry.setAttribute('_fce_turns', new BufferAttribute(Float32Array.from(values), 1));
      }
    });
  }

  // a car model (car.fce, NFS4's upgrade levels car1.fce..car3.fce, as the export tells them: `is_fce_car_file`), else
  // a prop
  get isCar(): boolean {
    return /(^|[\\/])car\d*\.fce$/i.test(this.resourceName ?? '');
  }

  get version(): FceVersion {
    return this.resourceSchema?.block_class_mro?.startsWith('Fce4Geometry') ? 4 : 3;
  }

  /** Colors of car paint: the first color set of the model */
  private get paints(): { label: string; color: FceColor }[] {
    const data = this.resourceData;
    const paint = (label: string, colorsKey: string, numColors: number, fallback: number) => ({
      label,
      // fallback: transparency 127, texel blue 128 shows the brightness
      color: numColors > 0 ? { ...data[colorsKey][0] } : rgbToFceColor(fallback, 127),
    });
    if (this.version === 4) {
      return [
        paint('Primary color', 'primary_colors', data?.num_colors, 0xff0000),
        paint('Interior color', 'interior_colors', data?.num_colors, 0x404040),
        paint('Secondary color', 'secondary_colors', data?.num_colors, 0x808080),
        paint('Driver hair color', 'driver_hair_colors', data?.num_colors, 0x302010),
      ];
    }
    return [
      paint('Primary color', 'primary_colors', data?.num_primary_colors, 0xff0000),
      paint('Secondary color', 'secondary_colors', data?.num_secondary_colors, 0x808080),
    ];
  }

  private debounceTimer: any = null;

  private debounced(func: () => void) {
    if (this.debounceTimer) {
      clearTimeout(this.debounceTimer);
    }
    this.debounceTimer = setTimeout(func, 50);
  }

  // the part index of a mesh, as the handles of `FceMeshSpatialEditable` name their part
  meshPartFunc(object: Object3D): string | null {
    return /^(?:hp|mp|lp|tp|part)_(\d+)(?=_|$)/.exec(object.name)?.[1] ?? null;
  }

  // mesh name: <lod>_<part index>[_<part name>][__<texture>][_damaged]
  previewObjectGroupFunc(object: Object3D): string {
    const match = /^(?:hp|mp|lp|tp|part)_\d+(?:_.*?)?(?=__|_damaged$|$)/.exec(object.name);
    return match ? match[0] : object.name;
  }

  readonly previewViewFilter: ViewFilterOpts = {
    name: 'LOD',
    filterGroups: ['High-poly', 'Medium-poly', 'Low-poly', 'Tiny', 'Other'],
    checkedIndex: 0,
    pickFunction: object => {
      const index = ['hp_', 'mp_', 'lp_', 'tp_'].findIndex(x => object.name.startsWith(x));
      return index >= 0 ? index : 4;
    },
  };

  private disposeMeshController() {
    this.meshController?.dispose();
    this.meshController = null;
    this.lightTextures.forEach(t => t?.dispose());
    this.lightTextures = [];
  }

  ngOnDestroy(): void {
    this.disposeMeshController();
    this.preview.destroy();
  }
}
