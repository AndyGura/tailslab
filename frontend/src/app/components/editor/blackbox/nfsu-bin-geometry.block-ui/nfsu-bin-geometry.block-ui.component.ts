import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  inject,
  OnChanges,
  OnDestroy,
  SimpleChanges,
  ViewChild,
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
  NfsuCarNosPurge,
  NfsuCarPaint,
  NfsuCarPart,
  NfsuCarPartInfo,
  NfsuCarSlot,
  NfsuCarVinyl,
  nfsuMeshName,
} from '../../../../../nfs-three-lib/nfsu-car-mesh-controller';

// the vinyl layers of the car skin (VINYL_LAYER0..3; NFSMW one, car.json `vinyl_layers`) and the colours a vinyl takes
const VINYL_LAYERS = 4;
const VINYL_COLORS = 3;
// the colours the garage gives a vinyl picked (Speed1.exe 0x4d9fa0 / 0x4e6390; NFSU2: car.json `default_vinyl_colors`)
const DEFAULT_VINYL_COLORS = ['VINYL_L1_COLOR02', 'VINYL_L1_COLOR01', 'VINYL_L1_COLOR03'];
const NONE = 'None';
// the swatch paints NFSU2 offers (car.json `swatch_paints`), by label
const SWATCH_LABELS: { [slot: string]: string } = {
  PAINT_SPOILER: 'Spoiler paint',
  PAINT_ROOF: 'Roof scoop paint',
  PAINT_MIRROR: 'Mirror paint',
  PAINT_EXHAUST: 'Exhaust paint',
  PAINT_BRAKE: 'Brake paint',
  PAINT_ENGINE: 'Engine paint',
};
// the label of a game in the controls' titles
const GAME_LABELS: { [game: string]: string } = { nfsu: 'NFSU', nfsu2: 'NFSU2', nfsmw: 'NFSMW' };

// NFSU2's car slots of names other than their parts' (FRONT_WHEEL: the rims of all four wheels)
const SLOT_LABELS: { [slot: string]: string } = {
  FRONT_WHEEL: 'Rims',
  FRONT_BRAKE: 'Brakes',
  WING_MIRROR: 'Mirrors',
};
// "FRONT_BUMPER" -> "Front bumper"
const slotLabel = (slot: string) =>
  SLOT_LABELS[slot] ?? slot.charAt(0) + slot.substring(1).toLowerCase().replace(/_/g, ' ');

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
  @ViewChild(ModelEditorComponent) editor?: ModelEditorComponent;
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
  // NFSU2: the shared parts loaded into the model shown (by file and meshes), those being loaded
  private sharedParts = new Map<string, Promise<void>>();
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
    this.sharedParts = new Map();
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
      // NFSMW's cars by day (its races), NFSU's and NFSU2's at night
      this.defaultSky = info.game === 'nfsmw' ? 'day' : 'night';
      this.meshChunks = info.mesh_chunks ?? null;
      this.textureNames = info.texture_names ?? {};
      this.previewViewFilters = [LOD_FILTER];
      this.meshDrawRule = {
        drawn: mesh => controller.isShown(mesh),
        hide: hidden => controller.setHiddenMeshes(hidden),
      };
      this.buildControls();
      this.updateSkin();
      this.loadSharedParts();
    } catch (err) {
      console.error(err);
    }
    this.cdr.markForCheck();
  }

  // the meshes of the shared parts chosen (NFSU2: spoilers, rims... of other files), exported by the backend
  // (`serializePreviewAsset` "part") and added to the model once
  private loadSharedParts() {
    const controller = this.meshController;
    if (!controller || !this.resourceId) {
      return;
    }
    for (const part of controller.sharedParts) {
      const meshes = part.meshes.filter((x): x is string => !!x);
      const key = `${part.file}/${meshes.join(',')}`;
      if (!this.sharedParts.has(key)) {
        this.sharedParts.set(key, this.loadSharedPart(controller, part, meshes));
      }
    }
  }

  private async loadSharedPart(controller: NfsuCarMeshController, part: NfsuCarPart, meshes: string[]) {
    try {
      const paths = await this.mainService.api.serializePreviewAsset(this.resourceId!, 'part', {
        file: part.file,
        meshes,
      });
      const obj = paths.find(x => x.endsWith('.obj'));
      const mtl = paths.find(x => x.endsWith('.mtl'));
      const json = paths.find(x => x.endsWith('/part.json'));
      if (!obj || !mtl || !json || controller !== this.meshController) {
        return;
      }
      const info: NfsuCarPartInfo = await (await fetch(`${json}?v=${Date.now()}`)).json();
      await this.editor?.addModelFile(obj, mtl, objects => {
        if (controller === this.meshController) {
          controller.addSharedPart(objects, info);
        }
      });
    } catch (err) {
      console.error(`Could not load the part ${part.name} of ${part.file}`, err);
    }
  }

  private buildControls() {
    const controller = this.meshController;
    if (!controller) {
      return;
    }
    const info = controller.info;
    const game = GAME_LABELS[info.game] ?? info.game;
    const parts = controller.slots
      .filter(slot => slot.parts.length > 1 || slot.stock === null)
      .map(slot => this.partControl(controller, slot));
    // NFSU2: the NOS purge part, the smoke the nitrous blows standing (none: no purge)
    const purges = info.nos_purges ?? [];
    if (purges.length) {
      const purgeLabel = (purge: NfsuCarNosPurge) =>
        purges.filter(x => x.name === purge.name).length > 1 ? `${purge.name} (${purge.part})` : purge.name;
      parts.push({
        label: 'NOS purge',
        type: 'select',
        options: [NONE, ...purges.map(purgeLabel)],
        sections: [
          { title: NONE, options: [NONE] },
          ...[...new Set(purges.map(x => x.level))].map(level => ({
            title: level === 0 ? 'Level 0' : `Level ${level}`,
            options: purges.filter(x => x.level === level).map(purgeLabel),
          })),
        ],
        value: controller.nosPurge ? purgeLabel(controller.nosPurge) : NONE,
        change: v => (controller.nosPurge = purges.find(x => purgeLabel(x) === v) ?? null),
      });
    }
    const vinylColors = info.paints.filter(x => x.category === 'VINYL');
    const defaultVinylColors = (): (string | null)[] =>
      info.default_vinyl_colors ??
      DEFAULT_VINYL_COLORS.map(name => vinylColors.find(x => x.name === name)?.part ?? null);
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
    for (let layer = 0; layer < (info.vinyl_layers ?? VINYL_LAYERS); layer++) {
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
          this.vinylColors[layer] = defaultVinylColors();
          this.buildControls();
          this.updateSkin();
        },
      });
      if (chosen?.remap) {
        this.vinylColors[layer] ??= defaultVinylColors();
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
    // NFSU2: the paints of the spoiler, roof scoop, mirrors... (the skin's swatches and the parts' light materials)
    for (const [slot, categories] of Object.entries(info.swatch_paints ?? {})) {
      const options = info.paints.filter(x => categories.includes(x.category));
      if (!options.length) {
        continue;
      }
      const chosen = controller.swatchPaint(slot);
      skin.push({
        label: SWATCH_LABELS[slot] ?? slotLabel(slot),
        type: 'select',
        options: [NONE, ...options.map(paintLabel)],
        sections: [
          { title: NONE, options: [NONE] },
          ...categories.map(category => ({
            title: category,
            options: options.filter(x => x.category === category).map(paintLabel),
          })),
        ],
        value: chosen ? paintLabel(chosen) : NONE,
        change: v => {
          controller.setSwatchPaint(slot, options.find(x => paintLabel(x) === v) ?? null);
          this.updateSkin();
        },
      });
    }
    const tints = info.window_tints ?? [];
    if (tints.length > 1) {
      skin.push({
        label: 'Window tint',
        type: 'select',
        options: tints.map(x => x.name),
        value: controller.windowTint?.name ?? '',
        change: v => controller.setWindowTint(tints.find(x => x.name === v) ?? null),
      });
    }
    const bulbs = info.bulbs ?? [];
    this.customControls = [
      ...(controller.hasWheels
        ? [
            {
              title: 'Car features',
              controls: [
                wheelSpeedControl(v => (controller.speed = v)),
                steeringControl(v => (controller.steeringAngle = v)),
                // the nitrous effects (NFSU2: flames from 5 mph on, the purge standing) and the damage looks
                ...(controller.hasNitrous
                  ? [
                      {
                        label: 'Nitrous',
                        type: 'checkbox' as const,
                        value: controller.nitrous,
                        change: (v: boolean) => (controller.nitrous = v),
                      },
                    ]
                  : []),
                ...(info.damage_zones?.length
                  ? [
                      {
                        label: 'Damage',
                        type: 'slider' as const,
                        minValue: 0,
                        maxValue: 1,
                        valueStep: 0.05,
                        value: controller.damage,
                        format: (v: number) => `${Math.round(v * 100)} %`,
                        change: (v: number) => controller.setDamage(v),
                      },
                    ]
                  : []),
                // NFSU2: the engine shop's view, the hood off (the game opens it by PARTS_ANIMATIONS.BIN, not read)
                ...(info.game === 'nfsu2' && controller.hasEngine
                  ? [
                      {
                        label: 'Hood open',
                        type: 'checkbox' as const,
                        value: controller.hoodOpen,
                        change: (v: boolean) => (controller.hoodOpen = v),
                      },
                    ]
                  : []),
              ],
            },
          ]
        : []),
      ...(parts.length ? [{ title: `${game} car parts`, controls: parts }] : []),
      ...(info.composited_skin ? [{ title: `${game} paint and vinyls`, controls: skin }] : []),
      {
        title: `${game} lights`,
        controls: [
          { label: 'Braking', type: 'checkbox', value: controller.braking, change: v => controller.setBraking(v) },
          // NFSMW: the reverse lights, a cop car's sirens (flares only)
          ...(controller.hasReverseLights
            ? [
                {
                  label: 'Reversing',
                  type: 'checkbox' as const,
                  value: controller.reversing,
                  change: (v: boolean) => (controller.reversing = v),
                },
              ]
            : []),
          ...(controller.hasSirens
            ? [
                {
                  label: 'Sirens',
                  type: 'checkbox' as const,
                  value: controller.sirens,
                  change: (v: boolean) => (controller.sirens = v),
                },
              ]
            : []),
          ...(bulbs.length > 1
            ? [
                {
                  label: 'Headlight bulb',
                  type: 'select' as const,
                  options: bulbs.map(x => x.name),
                  value: controller.bulb?.name ?? '',
                  change: (v: string) => controller.setBulb(bulbs.find(x => x.name === v) ?? null),
                },
              ]
            : []),
        ],
      },
    ];
    this.cdr.markForCheck();
  }

  // the parts of a slot by upgrade level ("None" first for a slot the stock car leaves empty); NFSU2's rims by brand,
  // named with their size
  private partControl(controller: NfsuCarMeshController, slot: NfsuCarSlot): EditorControl {
    const name = (part: NfsuCarPart) =>
      part.size ? `${part.name} ${part.size[0]}"` : part.carbon ? `${part.name} (carbon)` : part.name;
    const labels = slot.parts.map((part, i) =>
      slot.parts.some((other, j) => j !== i && name(other) === name(part))
        ? `${name(part)} (${part.part})`
        : name(part),
    );
    const levels = [...new Set(slot.parts.map(x => x.level))].sort((a, b) => a - b);
    const brands = [...new Set(slot.parts.filter(x => x.brand).map(x => x.brand!))];
    const chosen = controller.part(slot.slot);
    const levelTitle = (level: number) => (level === 0 ? 'Stock' : level === 4 ? 'Unique' : `Level ${level}`);
    return {
      label: slotLabel(slot.slot),
      type: 'select',
      options: [...(slot.stock === null ? [NONE] : []), ...labels],
      sections: [
        ...(slot.stock === null ? [{ title: NONE, options: [NONE] }] : []),
        ...(brands.length
          ? [
              { title: 'Stock', options: labels.filter((_, i) => !slot.parts[i].brand) },
              ...brands.map(brand => ({
                title: brand,
                options: labels.filter((_, i) => slot.parts[i].brand === brand),
              })),
            ]
          : levels.map(level => ({
              title: controller.info.game === 'nfsu2' ? levelTitle(level) : level === 0 ? 'Stock' : `Level ${level}`,
              options: labels.filter((_, i) => slot.parts[i].level === level),
            }))),
      ],
      value: chosen === null ? NONE : labels[chosen],
      change: v => {
        const index = labels.indexOf(v);
        controller.setPart(slot.slot, index >= 0 ? index : null);
        this.updateSkin();
        this.loadSharedParts();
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
    const swatches = Object.fromEntries(
      Object.keys(controller.info.swatch_paints ?? {})
        .map(slot => [slot, controller.swatchPaint(slot)?.part ?? null])
        .filter(([, part]) => part),
    );
    const options = { paint: controller.paint?.part ?? null, layers, door_line: controller.doorLine, swatches };
    if (
      !layers.length &&
      !options.door_line &&
      !Object.keys(swatches).length &&
      options.paint === controller.info.default_paint
    ) {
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
