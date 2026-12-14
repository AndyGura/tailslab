import { MatDialog } from '@angular/material/dialog';
import { BehaviorSubject, Subject } from 'rxjs';
import { BlockData, CustomAction, Resource, ResourceError } from '../../components/editor/types';
import { ErrorDialogComponent } from '../../components/error.dialog/error.dialog.component';
import { ChangeEntry, ChangesFeUpdate, ChangesState } from '../changes.service';
import {
  ChunkExportResult,
  SpatialHandle,
  SpatialMoveRequest,
  MeshNormalRequest,
  SpatialActionResult,
  SpatialMoveResult,
  AssetRef,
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

// a file the backend asks the page to open in a tab (`open_arg_file`)
export type ArgFile = { path: string; restored: boolean };

export abstract class BaseApiDelegateService {
  private _implPromise: Promise<any> | null = null;
  protected _impl: any = null;

  // public state and events
  public readonly recentFiles$: BehaviorSubject<string[]> = new BehaviorSubject<string[]>([]);
  public readonly version$: BehaviorSubject<string> = new BehaviorSubject<string>('');

  // incoming calls handlers
  // a file the OS or another launch asks to open (the initial file too): in a new tab; `restored`: a tab of the page
  // loaded again (the backend opens the tabs again), not listed in the recent files
  public readonly openArgFile$: Subject<ArgFile> = new Subject<ArgFile>();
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
        this._impl.recentFiles$.subscribe((v: any) => {
          if (this.recentFiles$.getValue() !== v) this.recentFiles$.next(v);
        });
        this._impl.version$.subscribe((v: any) => {
          if (this.version$.getValue() !== v) this.version$.next(v);
        });
        this._impl.apiError$.subscribe((message: string) => {
          this.dialog.open(ErrorDialogComponent, {
            data: { message },
          });
        });

        // incoming calls handlers
        this._impl.openArgFile$.subscribe(([path, restored]: [string, boolean?]) =>
          this.openArgFile$.next({ path, restored: !!restored }),
        );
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
  // the data of a file opened in a tab (the one in memory, with its unsaved changes, when it is open already)
  public async openFile(
    path: string,
    forceReload: boolean = false,
    updateRecentFiles: boolean = true,
  ): Promise<Resource | ResourceError> {
    return (await this.getImpl()).openFile(path, forceReload, updateRecentFiles);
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

  // writes a file open in a tab, only it: its data read back and the size of the saved file in bytes
  public async saveFile(path: string): Promise<{ data: BlockData; size: number }> {
    return (await this.getImpl()).saveFile(path);
  }

  public async newFileFormats(): Promise<NewFileFormats> {
    return (await this.getImpl()).newFileFormats();
  }

  public async createNewFile(path: string, format: string): Promise<void> {
    return (await this.getImpl()).createNewFile(path, format);
  }

  // the file of a tab closed: its changes dropped
  public async closeFile(path: string): Promise<{ success: boolean; message: string }> {
    return (await this.getImpl()).closeFile(path);
  }

  // The file of the active tab: the backend opens it last when the page loads again (its tab active)
  public async setActiveFile(path: string | null): Promise<void> {
    return (await this.getImpl()).setActiveFile(path);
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

  // the textures the handles draw (`spatial_textures`)
  public async spatialTextures(id: string, kind: string, handleIds: string[]): Promise<AssetRef[]> {
    return (await this.getImpl()).spatialTextures(id, kind, handleIds);
  }

  // the models the handles draw (`spatial_models`)
  public async spatialModels(id: string, kind: string, handleIds: string[]): Promise<AssetRef[]> {
    return (await this.getImpl()).spatialModels(id, kind, handleIds);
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
  public async serializeChunks(id: string, chunks: number[], refresh = false): Promise<ChunkExportResult> {
    return (await this.getImpl()).serializeChunks(id, chunks, refresh);
  }

  // The resources whose changes change the textures or models a track's export draws (a Black Box world's texture and
  // geometry packs)
  public async assetSources(id: string): Promise<string[]> {
    return (await this.getImpl()).assetSources(id);
  }

  // The images of the texture ids a track viewer's area panel shows: {group: {texture id: path in the viewer's
  // textures folder, without ".png"}} (a TNFS track's 'terrain' and 'fence')
  public async areaTextures(id: string): Promise<{ [group: string]: { [textureId: string]: string } }> {
    return (await this.getImpl()).areaTextures(id);
  }

  // The game data the edits of a resource left out of date (library/edit_warnings: an add-on), null: not checked
  public async editWarnings(id: string): Promise<{ title: string; detail: string; file: string | null }[] | null> {
    return (await this.getImpl()).editWarnings(id);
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
  public async changesState(): Promise<ChangesState> {
    return (await this.getImpl()).changesState();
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
