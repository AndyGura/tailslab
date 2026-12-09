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
import {
  EditorControl,
  EditorControlGroup,
  HandlesPreview,
  MeshDrawRule,
  ModelEditorComponent,
  ViewFilterOpts,
} from '../../common/model-editor/model-editor.component';
import { ModelPreviewExport } from '../../common/model-editor/model-preview-export';
import { steeringControl, wheelSpeedControl } from '../../common/model-editor/car-preview-controls';
import { ViewerSkyTime } from '../../common/model-editor/viewer-sky';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { NfsuPolygonPropertiesComponent } from '../nfsu-solid.block-ui/nfsu-polygon-properties/nfsu-polygon-properties.component';
import {
  NfsuCarInfo,
  NfsuCarMeshController,
  NfsuCarPaint,
  NfsuCarSlot,
  NfsuCarVinyl,
  nfsuMeshName,
} from '../../../../../nfs-three-lib/nfsu-car-mesh-controller';

// the vinyl layers of the car skin (VINYL_LAYER0..3) and the colours a vinyl takes
const VINYL_LAYERS = 4;
const VINYL_COLORS = 3;
// the colours the garage gives a vinyl picked (Speed1.exe 0x4d9fa0 / 0x4e6390)
const DEFAULT_VINYL_COLORS = ['VINYL_L1_COLOR02', 'VINYL_L1_COLOR01', 'VINYL_L1_COLOR03'];
const NONE = 'None';

// "FRONT_BUMPER" -> "Front bumper"
const slotLabel = (slot: string) => slot.charAt(0) + slot.substring(1).toLowerCase().replace(/_/g, ' ');

// object name is "<mesh name>__<texture name>", mesh name is "<CAR>_<part>_<LOD letter>", e.g.
// "SUPRA_KIT00_FRONT_BUMPER_A"; NFSU2 / NFSMW names are cut to 27 characters, so the LOD letter can be missing
const LOD_FILTER: ViewFilterOpts = {
  name: 'LOD',
  filterGroups: ['A', 'B', 'C', 'D', 'E', '?'],
  checkedIndex: 0,
  pickFunction: object => {
    const name = nfsuMeshName(object);
    const index = ['_A', '_B', '_C', '_D', '_E'].indexOf(name.substring(name.length - 2));
    return index >= 0 ? index : 5;
  },
};

// the kinds of parts of a car without car.json (NFSU2, NFSMW)
const PARTS_FILTER: ViewFilterOpts = {
  name: 'Parts',
  filterGroups: ['Stock', 'Body kits', 'Widebody kits', 'Aftermarket', 'Decals', 'Damage'],
  checkedIndex: 0,
  pickFunction: object => {
    const name = nfsuMeshName(object);
    // NFSMW: decal slots and damaged panels of a kit, e.g. "BMWM3GTR_KIT00_DECAL_LEFT_DOOR_RECT_MEDIUM_A",
    // "BMWM3GTR_KIT00_DAMAGE0_FRONT_A"
    if (name.includes('_DECAL_')) {
      return 4;
    }
    if (name.includes('_DAMAGE')) {
      return 5;
    }
    const part = name.split('_')[1] || '';
    if (part === 'BASE' || part === 'KIT00') {
      return 0;
    }
    if (/^KIT\d+$/.test(part)) {
      return 1;
    }
    if (/^KITW\d+$/.test(part)) {
      return 2;
    }
    return /^STYLE\d+$/.test(part) ? 3 : 4;
  },
};

// NFS Underground / NFSU2 / NFSMW car model (CARS/<car>/GEOMETRY.BIN) in the model editor. An NFSU car (car.json of the
// export, `NfsuCarMeshController`): one part per slot as the game's tuning shop picks them (the stock car first), the
// paint and up to 4 vinyl layers with their colours on the car skin (composited by the backend from VINYLS.BIN,
// `serializePreviewAsset` "skin"), the brake lights, the car effect's shading; NFSU2 / NFSMW: the meshes by levels of
// detail and kinds of parts. The vertices, triangles and normals of the meshes drawn are edited
// (`NfsuCarSpatialEditable`: the editor loads the handles of their pack chunks, `handleChunks`), the triangles' materials
// and texture coordinates in `NfsuPolygonPropertiesComponent`. The markers of the parts are moved in the "Dummies" edit
// mode, shown with their part, the flares and exhausts following the drag. NFSU and NFSU2 cars are shown at night at first (their races), NFSMW's by day
@Component({
  selector: 'app-nfsu-bin-geometry-block-ui',
  templateUrl: './nfsu-bin-geometry.block-ui.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ModelEditorComponent, AsyncPipe, NfsuPolygonPropertiesComponent],
  host: { class: 'full-screen-editor' },
})
export class NfsuBinGeometryBlockUiComponent extends GuiComponent implements OnChanges, OnDestroy {
  readonly cdr = inject(ChangeDetectorRef);
  readonly preview = new ModelPreviewExport(
    this.mainService,
    this.changes,
    () => this.resourceId,
    () => this.cdr.markForCheck(),
    'textures',
  );

  customControls: EditorControlGroup[] = [];
  meshDrawRule: MeshDrawRule | null = null;
  previewViewFilters: ViewFilterOpts[] = [LOD_FILTER, PARTS_FILTER];
  // the sky the car is shown under first: night for NFSU and NFSU2 (their races), day for NFSMW
  defaultSky: ViewerSkyTime = 'night';
  // the triangles selected in the editor, texture names by name hash (car.json `texture_names`)
  selectedPolygons: SpatialHandle[] = [];
  textureNames: { [hash: string]: string } = {};

  private meshController: NfsuCarMeshController | null = null;
  // the loaded model and the pack chunk of each of its meshes (car.json `mesh_chunks`)
  private model: Object3D | null = null;
  private meshChunks: { [mesh: string]: number } | null = null;
  // the vinyl of each layer (part hash) and its colours (paint part hashes)
  private vinyls: (string | null)[] = new Array(VINYL_LAYERS).fill(null);
  private vinylColors: (string | null)[][] = [];
  // the last skin asked for: a later answer replaces an earlier one only
  private skinRequest = 0;

  ngOnChanges(changes: SimpleChanges): void {
    if (changes.hasOwnProperty('resourceId')) {
      this.vinyls = new Array(VINYL_LAYERS).fill(null);
      this.preview.load(true).then();
    } else if (changes.hasOwnProperty('resourceData')) {
      this.preview.load(false).then();
    }
  }

  // one list entry per mesh, whatever amount of textures it has
  readonly previewObjectGroupFunc = (object: { name: string }) => nfsuMeshName(object);

  // a marker (dummy) is of its mesh
  readonly meshPartFunc = (object: Object3D) => nfsuMeshName(object);

  // the edit modes' handles of the meshes drawn (a car's every mesh is too much at once): their pack chunks
  readonly handleChunks = (): number[] | null => {
    const meshChunks = this.meshChunks;
    if (!this.model || !meshChunks) {
      return null;
    }
    const chunks = new Set<number>();
    for (const object of this.model.children) {
      const chunk = meshChunks[nfsuMeshName(object)];
      if (object.visible && chunk !== undefined) {
        chunks.add(chunk);
      }
    }
    return [...chunks].sort((a, b) => a - b);
  };

  async onObjectLoaded(obj: Object3D) {
    this.meshController?.dispose();
    this.meshController = null;
    this.meshDrawRule = null;
    this.customControls = [];
    this.model = obj;
    this.meshChunks = null;
    const carPath = this.preview.files.find(x => x.endsWith('/car.json'));
    if (!carPath) {
      this.previewViewFilters = [LOD_FILTER, PARTS_FILTER];
      const modelPath = this.preview.files.find(x => x.endsWith('/model.json'));
      try {
        const game = modelPath ? (await (await fetch(`${modelPath}?v=${Date.now()}`)).json()).game : null;
        this.defaultSky = game === 'nfsmw' ? 'day' : 'night';
      } catch (err) {
        console.warn(`Cannot load ${modelPath}`, err);
      }
      this.cdr.markForCheck();
      return;
    }
    try {
      // written again by each export
      const info: NfsuCarInfo = await (await fetch(`${carPath}?v=${Date.now()}`)).json();
      const baseUrl = carPath.substring(0, carPath.lastIndexOf('/') + 1);
      const controller = new NfsuCarMeshController(obj, info, baseUrl, { srgbVertexColors: true });
      this.meshController = controller;
      this.meshChunks = info.mesh_chunks ?? null;
      this.textureNames = info.texture_names ?? {};
      this.previewViewFilters = [LOD_FILTER];
      this.meshDrawRule = {
        drawn: mesh => controller.isShown(mesh),
        hide: hidden => controller.setHiddenMeshes(hidden),
      };
      this.buildControls();
      this.updateSkin();
    } catch (err) {
      console.error(err);
    }
    this.cdr.markForCheck();
  }

  private buildControls() {
    const controller = this.meshController;
    if (!controller) {
      return;
    }
    const info = controller.info;
    const parts = controller.slots
      .filter(slot => slot.parts.length > 1 || slot.stock === null)
      .map(slot => this.partControl(controller, slot));
    const vinylColors = info.paints.filter(x => x.category === 'VINYL');
    const bodyPaints = info.paints.filter(x => ['GLOSS', 'METAL', 'PEARL'].includes(x.category));
    const paintLabel = (paint: NfsuCarPaint) => `${paint.name} (${paint.color.join(', ')})`;
    const paint: EditorControl = {
      label: 'Paint',
      type: 'select',
      options: bodyPaints.map(paintLabel),
      sections: ['GLOSS', 'METAL', 'PEARL'].map(category => ({
        title: category,
        options: bodyPaints.filter(x => x.category === category).map(paintLabel),
      })),
      value: controller.paint ? paintLabel(controller.paint) : '',
      change: v => {
        controller.setPaint(bodyPaints.find(x => paintLabel(x) === v) ?? null);
        this.updateSkin();
      },
    };
    // a name of several vinyls with their group (TRIBAL 1 of the body and of the hood), else their part hash
    const vinylLabel = (vinyl: NfsuCarVinyl) => {
      const same = info.vinyls.filter(x => x !== vinyl && x.name === vinyl.name);
      if (!same.length) {
        return vinyl.name;
      }
      return same.some(x => x.group === vinyl.group)
        ? `${vinyl.name} (${vinyl.part})`
        : `${vinyl.name} (${vinyl.group})`;
    };
    const groups = [...new Set(info.vinyls.map(x => x.group ?? ''))];
    const skin: EditorControl[] = [paint];
    for (let layer = 0; layer < VINYL_LAYERS; layer++) {
      const chosen = info.vinyls.find(x => x.part === this.vinyls[layer]) ?? null;
      skin.push({
        label: `Vinyl ${layer + 1}`,
        type: 'select',
        options: [NONE, ...info.vinyls.map(vinylLabel)],
        sections: [
          { title: NONE, options: [NONE] },
          ...groups.map(group => ({
            title: group || 'Other',
            options: info.vinyls.filter(x => (x.group ?? '') === group).map(vinylLabel),
          })),
        ],
        value: chosen ? vinylLabel(chosen) : NONE,
        change: v => {
          const vinyl = info.vinyls.find(x => vinylLabel(x) === v) ?? null;
          this.vinyls[layer] = vinyl?.part ?? null;
          this.vinylColors[layer] = DEFAULT_VINYL_COLORS.map(
            name => vinylColors.find(x => x.name === name)?.part ?? null,
          );
          this.buildControls();
          this.updateSkin();
        },
      });
      if (chosen?.remap) {
        this.vinylColors[layer] ??= DEFAULT_VINYL_COLORS.map(
          name => vinylColors.find(x => x.name === name)?.part ?? null,
        );
        for (let c = 0; c < Math.min(chosen.colors, VINYL_COLORS); c++) {
          const color = vinylColors.find(x => x.part === this.vinylColors[layer][c]);
          skin.push({
            label: `Vinyl ${layer + 1} colour ${c + 1}`,
            type: 'select',
            options: vinylColors.map(paintLabel),
            value: color ? paintLabel(color) : '',
            change: v => {
              this.vinylColors[layer][c] = vinylColors.find(x => paintLabel(x) === v)?.part ?? null;
              this.updateSkin();
            },
          });
        }
      }
    }
    this.customControls = [
      ...(controller.hasWheels
        ? [
            {
              title: 'Car features',
              controls: [
                wheelSpeedControl(v => (controller.speed = v)),
                steeringControl(v => (controller.steeringAngle = v)),
              ],
            },
          ]
        : []),
      ...(parts.length ? [{ title: 'NFSU car parts', controls: parts }] : []),
      ...(info.composited_skin ? [{ title: 'NFSU paint and vinyls', controls: skin }] : []),
      {
        title: 'NFSU lights',
        controls: [
          { label: 'Braking', type: 'checkbox', value: controller.braking, change: v => controller.setBraking(v) },
        ],
      },
    ];
    this.cdr.markForCheck();
  }

  // the parts of a slot by upgrade level ("None" first for a slot the stock car leaves empty)
  private partControl(controller: NfsuCarMeshController, slot: NfsuCarSlot): EditorControl {
    const labels = slot.parts.map((part, i) =>
      slot.parts.some((other, j) => j !== i && other.name === part.name) ? `${part.name} (${part.part})` : part.name,
    );
    const levels = [...new Set(slot.parts.map(x => x.level))].sort((a, b) => a - b);
    const chosen = controller.part(slot.slot);
    return {
      label: slotLabel(slot.slot),
      type: 'select',
      options: [...(slot.stock === null ? [NONE] : []), ...labels],
      sections: [
        ...(slot.stock === null ? [{ title: NONE, options: [NONE] }] : []),
        ...levels.map(level => ({
          title: level === 0 ? 'Stock' : `Level ${level}`,
          options: labels.filter((_, i) => slot.parts[i].level === level),
        })),
      ],
      value: chosen === null ? NONE : labels[chosen],
      change: v => {
        const index = labels.indexOf(v);
        controller.setPart(slot.slot, index >= 0 ? index : null);
        this.updateSkin();
      },
    };
  }

  // the car skin of the paint, vinyls and door lines picked: the export's for the default paint without vinyls and door
  // lines of the stock body, else composited by the backend
  private async updateSkin() {
    const controller = this.meshController;
    if (!controller || !this.resourceId || !controller.info.composited_skin) {
      return;
    }
    const request = ++this.skinRequest;
    const layers = this.vinyls
      .map((vinyl, layer) => ({ vinyl, colors: this.vinylColors[layer] ?? [] }))
      .filter(x => x.vinyl);
    const options = { paint: controller.paint?.part ?? null, layers, door_line: controller.doorLine };
    if (!layers.length && !options.door_line && options.paint === controller.info.default_paint) {
      controller.setSkin(null);
      return;
    }
    try {
      const [path] = await this.mainService.api.serializePreviewAsset(this.resourceId, 'skin', options);
      if (request === this.skinRequest && controller === this.meshController && path) {
        controller.setSkin(`${path}?v=${Date.now()}`);
      }
    } catch (err) {
      console.error('Could not make the car skin', err);
    }
  }

  /** A dragged marker (the spatial edit kind `dummy`) takes its flares and exhaust along until the model is loaded
   * again */
  onHandlesPreview(preview: HandlesPreview) {
    if (preview.kind === 'dummy') {
      preview.moves.forEach(({ id, position }) => this.meshController?.moveDummy(+id, position));
    }
  }

  ngOnDestroy(): void {
    this.preview.destroy();
    this.meshController?.dispose();
  }
}
