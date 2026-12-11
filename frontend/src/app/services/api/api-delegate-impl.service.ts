import { Injectable, NgZone } from '@angular/core';
import { BehaviorSubject, Subject } from 'rxjs';
import { BlockData, BlockSchema, CustomAction, Resource, ResourceError } from '../../components/editor/types';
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
import { findNestedObjects } from '../../utils/find-nested-object';

declare const eel: { expose: (func: Function, alias: string) => void } & { [key: string]: Function; _websocket: any };

@Injectable()
export class ApiDelegateImplService {
  // public state and events
  public readonly recentFiles$: BehaviorSubject<string[]> = new BehaviorSubject<string[]>([]);
  public readonly version$: BehaviorSubject<string> = new BehaviorSubject<string>('');
  public readonly apiError$: Subject<string> = new Subject<string>();

  // incoming calls handlers
  public readonly openArgFile$: Subject<[string, boolean?]> = new Subject<[string, boolean?]>();
  public readonly onAppendChanges$: Subject<[ChangeEntry[]]> = new Subject<[ChangeEntry[]]>();
  public readonly conversionProgress$: BehaviorSubject<[number, number]> = new BehaviorSubject<[number, number]>([
    0, 0,
  ]);

  constructor(private readonly ngZone: NgZone) {
    eel.expose(this.wrapHandler(this.openArgFile$), 'open_arg_file');
    eel.expose(this.wrapHandler(this.conversionProgress$), 'update_conversion_progress');
    eel.expose(this.wrapHandler(this.onAppendChanges$), 'on_append_changes');

    this.wrapCall('on_angular_ready').then();
    this.syncRecentFiles().then();
    this.syncVersion().then();

    // wait while eel websocket connection establishes and add a handler to close window when main python script stopped
    setTimeout(async () => {
      while (true) {
        if (eel._websocket) {
          eel._websocket.onclose = () => window.close();
          break;
        }
        await new Promise(r => setTimeout(r, 0));
      }
    }, 0);
  }

  // File API
  public async openFile(
    path: string,
    forceReload: boolean = false,
    updateRecentFiles: boolean = true,
  ): Promise<Resource | ResourceError> {
    const res: Omit<Resource, 'id'> | Omit<ResourceError, 'id'> = await this.wrapCall(
      'open_file',
      path,
      forceReload,
      updateRecentFiles,
    );
    if (res.schema) {
      this.fixRecursiveSchema(res.schema);
    }
    if (updateRecentFiles) {
      await this.syncRecentFiles();
    }
    return { ...res, id: res['name'] } as Resource | ResourceError;
  }

  public async openFileWithSystemApp(path: string) {
    return this.wrapCall('open_file_with_system_app', path);
  }

  public async openUrl(url: string): Promise<void> {
    return this.wrapCall('open_url', url);
  }

  public async findFiles(patterns: string[]): Promise<string[]> {
    return this.wrapCall('find_files', patterns);
  }

  public async saveFile(path: string): Promise<{ data: BlockData; size: number }> {
    return this.wrapCall('save_file', path);
  }

  public async newFileFormats(): Promise<NewFileFormats> {
    return this.wrapCall('new_file_formats');
  }

  public async createNewFile(path: string, format: string): Promise<void> {
    await this.wrapCall('create_new_file', path, format);
  }

  public async closeFile(path: string): Promise<{ success: boolean; message: string }> {
    return this.wrapCall('close_file', path);
  }

  public async setActiveFile(path: string | null): Promise<void> {
    return this.wrapCall('set_active_file', path);
  }

  // Resource API
  public async retrieveValue<T = any>(id: string): Promise<T> {
    return this.wrapCall('retrieve_value', id);
  }

  public async loadLazyPart<T = any>(id: string): Promise<T> {
    return this.wrapCall('load_lazy_part', id);
  }

  public async runCustomAction(id: string, action: CustomAction, args: { [key: string]: any }) {
    return this.wrapCall('run_custom_action', id, action, args);
  }

  public async getNewItemData(id: string, patch: any = {}): Promise<any> {
    return this.wrapCall('get_new_item_data', id, patch);
  }

  public async spatialHandles(id: string, kind: string, chunks: number[] | null): Promise<SpatialHandle[]> {
    return this.wrapCall('spatial_handles', id, kind, chunks);
  }

  public async spatialMove(id: string, kind: string, moves: SpatialMoveRequest[]): Promise<SpatialMoveResult> {
    return this.wrapCall('spatial_move', id, kind, moves);
  }

  public async spatialAction(
    id: string,
    kind: string,
    action: string,
    args: { [key: string]: any },
  ): Promise<SpatialActionResult> {
    return this.wrapCall('spatial_action', id, kind, action, args);
  }

  public async spatialTextures(id: string, kind: string, handleIds: string[]): Promise<AssetRef[]> {
    return this.wrapCall('spatial_textures', id, kind, handleIds);
  }

  public async spatialModels(id: string, kind: string, handleIds: string[]): Promise<AssetRef[]> {
    return this.wrapCall('spatial_models', id, kind, handleIds);
  }

  public async trackSlots(id: string): Promise<TrackSlot[]> {
    return this.wrapCall('track_slots', id);
  }

  public async saveTrack(id: string, race: number): Promise<{ files: string[] }> {
    return this.wrapCall('save_track', id, race);
  }

  public async meshNormals(id: string, normals: MeshNormalRequest[]): Promise<{ changed: boolean }> {
    return this.wrapCall('mesh_normals', id, normals);
  }

  public async meshAutoNormals(id: string, vertices: string[] | null): Promise<{ changed: boolean }> {
    return this.wrapCall('mesh_auto_normals', id, vertices);
  }

  public async serializePreviewAsset(id: string, asset: string, options: { [key: string]: any }): Promise<string[]> {
    return this.wrapCall('serialize_preview_asset', id, asset, options);
  }

  public async serializeChunks(id: string, chunks: number[], refresh = false): Promise<ChunkExportResult> {
    return this.wrapCall('serialize_chunks', id, chunks, refresh);
  }

  public async assetSources(id: string): Promise<string[]> {
    return this.wrapCall('asset_sources', id);
  }

  public async areaTextures(id: string): Promise<{ [group: string]: { [textureId: string]: string } }> {
    return this.wrapCall('area_textures', id);
  }

  public async editWarnings(id: string): Promise<{ title: string; detail: string; file: string | null }[] | null> {
    return this.wrapCall('edit_warnings', id);
  }

  public async paletteUsage(paletteId: string): Promise<number[]> {
    return this.wrapCall('palette_usage', paletteId);
  }

  public async archiveImageStats(
    imageId: string,
  ): Promise<{ images: number; color_models: { [model: string]: number }; with_mipmaps: number }> {
    return this.wrapCall('archive_image_stats', imageId);
  }

  public async texturePackTextures(packId: string): Promise<PackTextureEntry[]> {
    return this.wrapCall('texture_pack_textures', packId);
  }

  public async getTrailingOptionalFieldData(id: string): Promise<any> {
    return this.wrapCall('get_trailing_optional_field_data', id);
  }

  public async linkedFiles(id: string): Promise<LinkedFile[]> {
    return this.wrapCall('linked_files', id);
  }

  public async pickLinkedFile(id: string, key: string, path: string | null): Promise<LinkedFile[]> {
    return this.wrapCall('pick_linked_file', id, key, path);
  }

  // Serialization API
  public async serializeResource(
    blockId: string,
    path: string | null = null,
    settingsPatch: any = {},
  ): Promise<string[]> {
    return this.wrapCall('serialize_resource', blockId, path, settingsPatch);
  }

  public async serializeResourceSilent(
    blockId: string,
    path: string | null = null,
    settingsPatch: any = {},
  ): Promise<string[]> {
    return this.wrapCallSilent('serialize_resource', blockId, path, settingsPatch);
  }

  public async deserializeResource(
    id: string,
    filePaths: string[],
    extraOpts: any = {},
  ): Promise<{ report: string | null }> {
    return this.wrapCall('deserialize_resource', id, filePaths, extraOpts);
  }

  public async newImagesFromFiles(
    id: string,
    filePaths: string[],
  ): Promise<{ items: BlockData[]; skipped: [string, string][] }> {
    return this.wrapCall('new_images_from_files', id, filePaths);
  }

  // Conversion API
  public async convertFiles(
    inputPath: string,
    outputPath: string,
    settings?: any,
  ): Promise<{ success: boolean; error?: string; output_path?: string }> {
    return this.wrapCall('convert_files', inputPath, outputPath, settings);
  }

  public async getGeneralConfig(): Promise<GeneralConfig> {
    return this.wrapCall('get_general_config');
  }

  public async getConversionConfig(preset: string | null = null): Promise<ConversionConfig> {
    return this.wrapCall('get_conversion_config', preset);
  }

  public async patchGeneralConfig(data: Partial<GeneralConfig>): Promise<GeneralConfig> {
    return this.wrapCall('patch_general_config', data);
  }

  public async patchConversionConfig(
    data: Partial<ConversionConfig>,
    preset: string | null = null,
  ): Promise<ConversionConfig> {
    return this.wrapCall('patch_conversion_config', data, preset);
  }

  public async getConversionPresets(): Promise<ConversionPresets> {
    return this.wrapCall('get_conversion_presets');
  }

  public async selectConversionPreset(preset: string | null): Promise<ConversionPresets> {
    return this.wrapCall('select_conversion_preset', preset);
  }

  public async createConversionPreset(name: string, copyFrom: string | null): Promise<ConversionPresets> {
    return this.wrapCall('create_conversion_preset', name, copyFrom);
  }

  public async deleteConversionPreset(name: string): Promise<ConversionPresets> {
    return this.wrapCall('delete_conversion_preset', name);
  }

  public async testExecutable(executablePath: string): Promise<any> {
    return this.wrapCall('test_executable', executablePath);
  }

  public async detectExecutablePath(kind: ExecutableKind): Promise<ExecutableDetectionResult> {
    return this.wrapCall('detect_executable_path', kind);
  }

  public async isFirstRun(): Promise<boolean> {
    return this.wrapCall('is_first_run');
  }

  // Changes API
  public async changesState(): Promise<ChangesState> {
    return this.wrapCall('changes_state');
  }

  public async getChanges(): Promise<ChangeEntry[]> {
    return this.wrapCall('get_changes');
  }

  public async onFeUpdate(updateDict: ChangesFeUpdate): Promise<void> {
    return this.wrapCall('on_fe_update', updateDict);
  }

  // File dialog API
  public async openFileDialog(
    multiple: boolean = false,
    fileTypes: string[] = [],
    directory: string | null = null,
  ): Promise<string[]> {
    return this.wrapCall('open_file_dialog', multiple, fileTypes, directory);
  }

  public async saveFileDialog(fileName?: string): Promise<string | null> {
    return this.wrapCall('save_file_dialog', fileName || null);
  }

  public async selectDirectoryDialog(directory: string | null = null): Promise<string | null> {
    return this.wrapCall('select_directory_dialog', directory);
  }

  // shortcuts
  public async syncRecentFiles() {
    const cfg = await this.getGeneralConfig();
    return this.recentFiles$.next(cfg.recent_files || []);
  }

  public async syncVersion() {
    const version = await this.wrapCall('get_version');
    this.version$.next(version);
  }

  // internal
  private fixRecursiveSchema(schema: BlockSchema) {
    const recursiveSchemas = findNestedObjects(schema, 'is_recursive_ref', true);
    for (const [val, path] of recursiveSchemas) {
      const blockClass = val.block_class_mro;
      let entry = schema;
      let valueToSet = entry.block_class_mro === blockClass ? entry : undefined;
      for (const key of path.slice(0, path.length - 1)) {
        if (!valueToSet && entry[key]?.['block_class_mro'] === blockClass) {
          valueToSet = entry[key];
        }
        entry = entry[key];
      }
      entry[path[path.length - 1]] = valueToSet;
    }
  }

  private callQueue: Promise<any> = Promise.resolve();

  private queuedEelCall(funcName: string, ...args: any[]): Promise<any> {
    const previous = this.callQueue;
    const current = (async () => {
      try {
        await previous;
      } catch (e) {
        // ignore
      }
      return await eel[funcName](...args)();
    })();
    this.callQueue = current;
    return current;
  }

  private async wrapCall(funcName: string, ...args: any[]): Promise<any> {
    try {
      return await this.queuedEelCall(funcName, ...args);
    } catch (err: any) {
      this.apiError$.next(err.message || err.errorText || err.toString());
      throw err;
    }
  }

  // Like `wrapCall`, but doesn't surface a failure through the global `apiError$` dialog - for
  // callers that treat a rejection as an expected, silently-handled outcome (e.g. probing which
  // of several candidate resource paths actually exists) rather than a real error to report.
  private async wrapCallSilent(funcName: string, ...args: any[]): Promise<any> {
    return this.queuedEelCall(funcName, ...args);
  }

  private wrapHandler(subj: Subject<any>): (...args: any[]) => void {
    return (...args: any[]) => {
      try {
        NgZone.assertInAngularZone();
        subj.next(args);
      } catch (err) {
        this.ngZone.run(() => subj.next(args));
      }
    };
  }
}
