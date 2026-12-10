import { MatDialog } from '@angular/material/dialog';
import { BehaviorSubject, Subject } from 'rxjs';
import { BlockData, CustomAction, Resource, ResourceError } from '../../components/editor/types';
import { ErrorDialogComponent } from '../../components/error.dialog/error.dialog.component';
import { ChangeEntry, ChangesFeUpdate } from '../changes.service';
import {
  ChunkExportResult,
  SpatialHandle,
  SpatialMoveRequest,
  MeshNormalRequest,
  SpatialActionResult,
  SpatialMoveResult,
  TrackSlot,
} from '../../components/editor/common/spatial-edit/spatial-edit.types';
import {
  ConversionConfig,
  ConversionPresets,
  ExecutableDetectionResult,
  ExecutableKind,
  GeneralConfig,
  LinkedFile,
  NewFileFormats,
  PackTextureEntry,
} from './api-types';

export abstract class BaseApiDelegateService {
  private _implPromise: Promise<any> | null = null;
  protected _impl: any = null;

  // public state and events
  public readonly openedResource$: BehaviorSubject<Resource | ResourceError | null> = new BehaviorSubject<
    Resource | ResourceError | null
  >(null);
  public readonly openedResourcePath$: BehaviorSubject<string | null> = new BehaviorSubject<string | null>(null);
  public readonly recentFiles$: BehaviorSubject<string[]> = new BehaviorSubject<string[]>([]);
  public readonly version$: BehaviorSubject<string> = new BehaviorSubject<string>('');
  public readonly onFileOpened$: Subject<void> = new Subject<void>();

  // incoming calls handlers
  public readonly onAppendChanges$: Subject<[ChangeEntry[]]> = new Subject<[ChangeEntry[]]>();
  public readonly conversionProgress$: BehaviorSubject<[number, number]> = new BehaviorSubject<[number, number]>([
    0, 0,
  ]);

  protected constructor(protected readonly dialog: MatDialog) {}

  protected abstract initImpl(): Promise<any>;

  private async getImpl() {
    if (this._impl) return this._impl;
    if (!this._implPromise) {
      this._implPromise = this.initImpl();
      this._implPromise.then(impl => {
        this._impl = impl;
        this._implPromise = null;
        // public state and events
        this._impl.openedResource$.subscribe((v: any) => {
          if (this.openedResource$.getValue() !== v) this.openedResource$.next(v);
        });
        this._impl.openedResourcePath$.subscribe((v: any) => {
          if (this.openedResourcePath$.getValue() !== v) this.openedResourcePath$.next(v);
        });
        this._impl.recentFiles$.subscribe((v: any) => {
          if (this.recentFiles$.getValue() !== v) this.recentFiles$.next(v);
        });
        this._impl.version$.subscribe((v: any) => {
          if (this.version$.getValue() !== v) this.version$.next(v);
        });
        this._impl.onFileOpened$.subscribe(() => {
          this.onFileOpened$.next();
        });
        this._impl.apiError$.subscribe((message: string) => {
          this.dialog.open(ErrorDialogComponent, {
            data: { message },
          });
        });

        // incoming calls handlers
        this._impl.onAppendChanges$.subscribe((v: any) => {
          this.onAppendChanges$.next(v);
        });
        this._impl.conversionProgress$.subscribe((v: any) => {
          if (this.conversionProgress$.getValue() !== v) this.conversionProgress$.next(v);
        });
      });
    }
    return this._implPromise;
  }

  // File API
  public async openFile(path: string, forceReload: boolean = false) {
    return (await this.getImpl()).openFile(path, forceReload);
  }

  public async openFileWithSystemApp(path: string) {
    return (await this.getImpl()).openFileWithSystemApp(path);
  }

  public async openUrl(url: string): Promise<void> {
    return (await this.getImpl()).openUrl(url);
  }

  public async findFiles(patterns: string[]): Promise<string[]> {
    return (await this.getImpl()).findFiles(patterns);
  }

  public async saveFile(): Promise<number | null> {
    return (await this.getImpl()).saveFile();
  }

  public async newFileFormats(): Promise<NewFileFormats> {
    return (await this.getImpl()).newFileFormats();
  }

  public async createNewFile(path: string, format: string): Promise<Resource | ResourceError> {
    return (await this.getImpl()).createNewFile(path, format);
  }

  public async closeFile(): Promise<{ success: boolean; message: string }> {
    return (await this.getImpl()).closeFile();
  }

  // Resource API
  public async retrieveValue<T = any>(id: string): Promise<T> {
    return (await this.getImpl()).retrieveValue(id);
  }

  public async loadLazyPart<T = any>(id: string): Promise<T> {
    return (await this.getImpl()).loadLazyPart(id);
  }

  public async runCustomAction(id: string, action: CustomAction, args: { [key: string]: any }) {
    return (await this.getImpl()).runCustomAction(id, action, args);
  }

  public async getNewItemData(id: string, patch: any = {}): Promise<any> {
    return (await this.getImpl()).getNewItemData(id, patch);
  }

  // spatial edits (library/spatial_edit.py)
  public async spatialHandles(id: string, kind: string, chunks: number[] | null): Promise<SpatialHandle[]> {
    return (await this.getImpl()).spatialHandles(id, kind, chunks);
  }

  // moves of several handles, one change
  public async spatialMove(id: string, kind: string, moves: SpatialMoveRequest[]): Promise<SpatialMoveResult> {
    return (await this.getImpl()).spatialMove(id, kind, moves);
  }

  // an edit of a kind's handles other than a move (a route's point added, deleted...), one change
  public async spatialAction(
    id: string,
    kind: string,
    action: string,
    args: { [key: string]: any },
  ): Promise<SpatialActionResult> {
    return (await this.getImpl()).spatialAction(id, kind, action, args);
  }

  // the races a world's race can be saved as, and saving it as one of them
  public async trackSlots(id: string): Promise<TrackSlot[]> {
    return (await this.getImpl()).trackSlots(id);
  }

  public async saveTrack(id: string, race: number): Promise<{ files: string[] }> {
    return (await this.getImpl()).saveTrack(id, race);
  }

  // vertex normals of a model, one change: set (export space) / recalculated from the polygons (null: every vertex)
  public async meshNormals(id: string, normals: MeshNormalRequest[]): Promise<{ changed: boolean }> {
    return (await this.getImpl()).meshNormals(id, normals);
  }

  public async meshAutoNormals(id: string, vertices: string[] | null): Promise<{ changed: boolean }> {
    return (await this.getImpl()).meshAutoNormals(id, vertices);
  }

  // a file the preview asks the resource's serializer for besides the export (an NFSU car's skin for the paint and
  // vinyls picked), paths relative to the static folder
  public async serializePreviewAsset(id: string, asset: string, options: { [key: string]: any }): Promise<string[]> {
    return (await this.getImpl()).serializePreviewAsset(id, asset, options);
  }

  // the track viewer's partial export (serializers/common/chunk_export.py)
  public async serializeChunks(id: string, chunks: number[]): Promise<ChunkExportResult> {
    return (await this.getImpl()).serializeChunks(id, chunks);
  }

  // palette indices the images using the palette hold
  public async paletteUsage(paletteId: string): Promise<number[]> {
    return (await this.getImpl()).paletteUsage(paletteId);
  }

  // color models and mipmaps of the other images of the SHPI holding the image
  public async archiveImageStats(
    imageId: string,
  ): Promise<{ images: number; color_models: { [model: string]: number }; with_mipmaps: number }> {
    return (await this.getImpl()).archiveImageStats(imageId);
  }

  // the textures of a Black Box texture pack
  public async texturePackTextures(packId: string): Promise<PackTextureEntry[]> {
    return (await this.getImpl()).texturePackTextures(packId);
  }

  public async getTrailingOptionalFieldData(id: string): Promise<any> {
    return (await this.getImpl()).getTrailingOptionalFieldData(id);
  }

  // the files besides its own one the resource's export and editor read (library/linked_files.py)
  public async linkedFiles(id: string): Promise<LinkedFile[]> {
    return (await this.getImpl()).linkedFiles(id);
  }

  // picks the file read as the linked file `key` of every resource of the file of `id` ('' none, null: automatic)
  public async pickLinkedFile(id: string, key: string, path: string | null): Promise<LinkedFile[]> {
    return (await this.getImpl()).pickLinkedFile(id, key, path);
  }

  // Serialization API
  public async serializeResource(
    blockId: string,
    path: string | null = null,
    settingsPatch: any = {},
  ): Promise<string[]> {
    return (await this.getImpl()).serializeResource(blockId, path, settingsPatch);
  }

  public async serializeResourceSilent(
    blockId: string,
    path: string | null = null,
    settingsPatch: any = {},
  ): Promise<string[]> {
    return (await this.getImpl()).serializeResourceSilent(blockId, path, settingsPatch);
  }

  public async deserializeResource(
    id: string,
    filePaths: string[],
    extraOpts: any = {},
  ): Promise<{ report: string | null }> {
    return (await this.getImpl()).deserializeResource(id, filePaths, extraOpts);
  }

  // new entries of the archive `id` with the image files as 32-bit images, the archive itself is not changed
  public async newImagesFromFiles(
    id: string,
    filePaths: string[],
  ): Promise<{ items: BlockData[]; skipped: [string, string][] }> {
    return (await this.getImpl()).newImagesFromFiles(id, filePaths);
  }

  // Conversion API
  public async convertFiles(
    inputPath: string,
    outputPath: string,
    settings?: any,
  ): Promise<{ success: boolean; error?: string; output_path?: string }> {
    return (await this.getImpl()).convertFiles(inputPath, outputPath, settings);
  }

  public async getGeneralConfig(): Promise<GeneralConfig> {
    return (await this.getImpl()).getGeneralConfig();
  }

  public async getConversionConfig(preset: string | null = null): Promise<ConversionConfig> {
    return (await this.getImpl()).getConversionConfig(preset);
  }

  public async patchGeneralConfig(data: Partial<GeneralConfig>): Promise<GeneralConfig> {
    return (await this.getImpl()).patchGeneralConfig(data);
  }

  public async patchConversionConfig(
    data: Partial<ConversionConfig>,
    preset: string | null = null,
  ): Promise<ConversionConfig> {
    return (await this.getImpl()).patchConversionConfig(data, preset);
  }

  public async getConversionPresets(): Promise<ConversionPresets> {
    return (await this.getImpl()).getConversionPresets();
  }

  public async selectConversionPreset(preset: string | null): Promise<ConversionPresets> {
    return (await this.getImpl()).selectConversionPreset(preset);
  }

  public async createConversionPreset(name: string, copyFrom: string | null): Promise<ConversionPresets> {
    return (await this.getImpl()).createConversionPreset(name, copyFrom);
  }

  public async deleteConversionPreset(name: string): Promise<ConversionPresets> {
    return (await this.getImpl()).deleteConversionPreset(name);
  }

  public async testExecutable(executablePath: string): Promise<any> {
    return (await this.getImpl()).testExecutable(executablePath);
  }

  public async detectExecutablePath(kind: ExecutableKind): Promise<ExecutableDetectionResult> {
    return (await this.getImpl()).detectExecutablePath(kind);
  }

  public async isFirstRun(): Promise<boolean> {
    return (await this.getImpl()).isFirstRun();
  }

  // Changes API
  public async getRevisions(): Promise<[number, number]> {
    return (await this.getImpl()).getRevisions();
  }

  public async getChanges(): Promise<ChangeEntry[]> {
    return (await this.getImpl()).getChanges();
  }

  public async onFeUpdate(updateDict: ChangesFeUpdate): Promise<void> {
    return (await this.getImpl()).onFeUpdate(updateDict);
  }

  // File dialog API
  // fileTypes: e.g. ['Images (*.png;*.jpg)', 'All files (*.*)']
  public async openFileDialog(
    multiple: boolean = false,
    fileTypes: string[] = [],
    directory: string | null = null,
  ): Promise<string[]> {
    return (await this.getImpl()).openFileDialog(multiple, fileTypes, directory);
  }

  public async saveFileDialog(fileName?: string): Promise<string | null> {
    return (await this.getImpl()).saveFileDialog(fileName);
  }

  public async selectDirectoryDialog(directory: string | null = null): Promise<string | null> {
    return (await this.getImpl()).selectDirectoryDialog(directory);
  }

  // shortcuts
  public async syncRecentFiles() {
    return (await this.getImpl()).syncRecentFiles();
  }

  public async syncVersion() {
    return (await this.getImpl()).syncVersion();
  }
}
