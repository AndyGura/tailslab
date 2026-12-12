import { BehaviorSubject, buffer, debounceTime, filter, Subject, takeUntil } from 'rxjs';
import { SRGBColorSpace, Texture, TextureLoader } from 'three';
import { ChangesService } from '../../../../services/changes.service';
import { MainService } from '../../../../services/main.service';
import { LinkedFile } from '../../../../services/api/api-types';
import { isSameFile, pathToId, splitId } from '../../../../utils/join-id';

// what the model editor loads: OBJ + MTL, without the other formats of the conversion settings
const MODEL_PREVIEW_SETTINGS = {
  geometry__save_obj: true,
  geometry__save_blend: false,
  geometry__export_to_gg_web_engine: false,
};

// The material names of an MTL file
export function mtlMaterialNames(mtl: string): string[] {
  return mtl
    .split('\n')
    .filter(line => line.startsWith('newmtl '))
    .map(line => line.substring('newmtl '.length).trim());
}

// A JSON file of the export (written again by each export: not taken from the browser's cache), null when it can't be
// read
export async function loadExportJson(path: string | null): Promise<any> {
  try {
    return path ? await (await fetch(`${path}?v=${Date.now()}`)).json() : null;
  } catch (err) {
    console.warn(`Cannot load ${path}`, err);
    return null;
  }
}

// A texture of the export, its texels the game's colours (sRGB), null when it can't be loaded (an export may write
// none: `glw*.png` without the game's SFX.FSH)
export async function loadExportTexture(url: string): Promise<Texture | null> {
  try {
    const texture = await new TextureLoader().loadAsync(url);
    texture.colorSpace = SRGBColorSpace;
    return texture;
  } catch {
    return null;
  }
}

/**
 * The model a model component shows in the model editor (`paths$`: OBJ, MTL), exported by the block's serializer, one
 * export at a time, after the edits made so far reached the backend. `load(true)` (another model) shows none until it
 * is exported, `load(false)` (the same model) keeps showing it while it is exported again; an edit of its file
 * exports it again, so does an edit of one of its linked files open in another tab (its textures in another file). Also the exported files, the folder of the exported textures next to the OBJ (`texturesFolder`),
 * the OBJ's extra JSON and the MTL's material names. `exporting$`: an export is running (the model editor shows its
 * spinner instead of an empty scene)
 */
export class ModelPreviewExport {
  readonly paths$ = new BehaviorSubject<[string, string] | null>(null);
  readonly exporting$ = new BehaviorSubject<boolean>(false);
  // every file of the export (the format's JSON files beside the model)
  files: string[] = [];
  texturesPath: string | null = null;
  // the export's `<obj name>_extra.json` (dummies, node extras, the format's keys), null when it wrote none
  extraPath: string | null = null;
  materialNames: string[] = [];

  private queue: Promise<void> = Promise.resolve();
  private pending = 0;
  private readonly destroyed$ = new Subject<void>();
  // the files of the resource's linked files, read after each export (a pick in the linked files exports it again),
  // null until then
  private linkedFileIds: Set<string> | null = null;

  constructor(
    private readonly mainService: MainService,
    private readonly changes: ChangesService,
    // the resource shown now: an export started for another one is dropped
    private readonly resourceId: () => string | undefined,
    // after an export: the paths and names are new
    private readonly exported: () => void,
    // the folder next to the OBJ the serializer writes the textures to
    private readonly texturesFolder = 'assets',
  ) {
    const changed$ = this.changes.change$.pipe(filter(() => !!this.resourceId()));
    changed$
      .pipe(buffer(changed$.pipe(debounceTime(150))), takeUntil(this.destroyed$))
      .subscribe(ids => this.onChanges(ids).then());
  }

  // the export may read other resources of the file (an NFS6 car's skeleton.o) and its linked files, whose tabs hold
  // their data in memory
  private async onChanges(ids: string[]) {
    const resourceId = this.resourceId();
    if (!resourceId) return;
    if (ids.some(id => isSameFile(id, resourceId))) {
      await this.load(false);
      return;
    }
    const linked = this.linkedFileIds ?? (await this.readLinkedFiles(resourceId));
    if (resourceId === this.resourceId() && ids.some(id => linked.has(splitId(id)[0]))) {
      await this.load(false);
    }
  }

  private async readLinkedFiles(resourceId: string): Promise<Set<string>> {
    let files: LinkedFile[] = [];
    try {
      files = await this.mainService.api.linkedFiles(resourceId);
    } catch {}
    const ids = new Set(files.filter(f => !!f.path).map(f => pathToId(f.path!)));
    if (resourceId === this.resourceId()) {
      this.linkedFileIds = ids;
    }
    return ids;
  }

  load(cleared: boolean): Promise<void> {
    if (cleared) {
      this.linkedFileIds = null;
      this.paths$.next(null);
      this.files = [];
      this.texturesPath = null;
      this.extraPath = null;
      this.materialNames = [];
    }
    const resourceId = this.resourceId();
    this.pending++;
    this.exporting$.next(true);
    this.queue = this.queue
      .then(async () => {
        if (!resourceId || resourceId !== this.resourceId()) {
          return;
        }
        await this.changes.settled();
        const paths = await this.mainService.api.serializeResource(resourceId, null, MODEL_PREVIEW_SETTINGS);
        if (resourceId !== this.resourceId()) {
          return;
        }
        const objPath = paths.find(x => x.endsWith('.obj'))!;
        const mtlPath = paths.find(x => x.endsWith('.mtl'))!;
        this.files = paths;
        this.texturesPath = objPath.substring(0, objPath.lastIndexOf('/')) + '/' + this.texturesFolder;
        this.extraPath = paths.find(x => x.endsWith('_extra.json')) ?? null;
        this.paths$.next([objPath, mtlPath]);
        this.readLinkedFiles(resourceId).then();
        try {
          this.materialNames = mtlMaterialNames(await (await fetch(`${mtlPath}?v=${Date.now()}`)).text());
        } catch {
          this.materialNames = [];
        }
        this.exported();
      })
      .catch(err => console.error('Could not export the model', err))
      .finally(() => {
        if (--this.pending === 0) {
          this.exporting$.next(false);
        }
      });
    return this.queue;
  }

  destroy() {
    this.destroyed$.next();
    this.destroyed$.complete();
  }
}
