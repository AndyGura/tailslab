import { GgDummy, MapGraphNodeType, Qtrn } from '@gg-web-engine/core';
import { Euler, Object3D, Quaternion } from 'three';
import { OBJLoader } from 'three/examples/jsm/loaders/OBJLoader.js';
import { MTLLoader } from 'three/examples/jsm/loaders/MTLLoader.js';
import { textureQueryManager, TrackChunk, TrackChunkSource } from './track-map-entity';
import { loadMtlSidecar, setupMtlMaterials } from './obj-materials';

// Files of a terrain chunk: "<name>.obj" and its "_extra.json" (props), null when it has none; `files`: every file
// written for it (a chunk of other files than an OBJ: an NFSMW world's section). `version` changes when the files are
// written again (a part of the URL, so that the browser does not serve the old ones)
export interface TrackChunkFiles {
  obj: string | null;
  extra: string | null;
  version: string;
  files?: string[];
}

// A dummy of "<scene>_extra.json" written by the converter next to an OBJ, in the format of gg-web-engine meta
// dummies (what the game gets from the ".meta" of the same scene exported to gg-web-engine)
export function extraJsonDummyToGgDummy(dummy: any): GgDummy {
  const [x, y, z] = dummy.position || [0, 0, 0];
  let rotation;
  if (dummy.quaternion) {
    const [qw, qx, qy, qz] = dummy.quaternion;
    rotation = { x: qx, y: qy, z: qz, w: qw };
  } else if (dummy.rotation) {
    // Blender "XYZ" Euler angles, which is three.js "ZYX" order
    const q = new Quaternion().setFromEuler(new Euler(dummy.rotation[0], dummy.rotation[1], dummy.rotation[2], 'ZYX'));
    rotation = { x: q.x, y: q.y, z: q.z, w: q.w };
  } else {
    rotation = Qtrn.O;
  }
  return { ...(dummy.properties || {}), name: dummy.name, position: { x, y, z }, rotation };
}

/**
 * Chunks of the converter's OBJ export (`maps__save_as_chunked`, or its partial export for TailsLab's track editor,
 * serializers/common/chunk_export.py): "<chunk>.obj" with its dummies in "<chunk>_extra.json"; prop models
 * "<dir>/geometry.obj" + "material.mtl" (its materials as written, `setupMtlMaterials`); scenes "<path>.obj". `files`
 * gives a chunk's files (written as the map asks for them), else they are "<node path>.obj" and its "_extra.json" when
 * `files` lists it
 */
export class ObjTrackChunkSource implements TrackChunkSource {
  private readonly objLoader = new OBJLoader();
  private readonly models = new Map<string, Promise<Object3D | null>>();

  constructor(
    private readonly files: ((node: MapGraphNodeType) => Promise<TrackChunkFiles>) | null,
    private readonly exportedFiles: string[] = [],
    // added to the URLs of the models' files and textures (`TrackMapEntityOptions.assetQuery`)
    private readonly assetQuery: string = '',
  ) {}

  private async chunkFiles(node: MapGraphNodeType): Promise<TrackChunkFiles> {
    if (this.files) {
      return this.files(node);
    }
    const extra = `${node.path}_extra.json`;
    return { obj: `${node.path}.obj`, extra: this.exportedFiles.includes(extra) ? extra : null, version: '' };
  }

  async loadChunk(node: MapGraphNodeType): Promise<TrackChunk> {
    const files = await this.chunkFiles(node);
    if (!files.obj) {
      throw new Error(`Chunk ${node.path} has no OBJ`);
    }
    const query = files.version ? `?v=${files.version}` : '';
    const object = await this.objLoader.loadAsync(files.obj + query);
    let dummies: GgDummy[] = [];
    if (files.extra) {
      try {
        dummies = ((await (await fetch(files.extra + query)).json()).dummies || []).map(extraJsonDummyToGgDummy);
      } catch (err) {
        console.warn(`Could not load the dummies of ${node.path}`, err);
      }
    }
    return { object, dummies, version: files.version };
  }

  loadModel(dir: string, withMaterials: boolean): Promise<Object3D | null> {
    const key = `${dir}|${withMaterials}`;
    if (!this.models.has(key)) {
      this.models.set(
        key,
        (async () => {
          const loader = new OBJLoader();
          if (withMaterials) {
            try {
              const mtl = `${dir}/material.mtl${this.assetQuery}`;
              const [materials, sidecar] = await Promise.all([
                new MTLLoader(this.assetQuery ? textureQueryManager(this.assetQuery) : undefined).loadAsync(mtl),
                loadMtlSidecar(mtl),
              ]);
              materials.preload();
              setupMtlMaterials(materials, sidecar);
              loader.setMaterials(materials);
            } catch (err) {
              // a model without materials
            }
          }
          return loader.loadAsync(`${dir}/geometry.obj${this.assetQuery}`);
        })().catch(err => {
          console.warn(`Could not load model ${dir}`, err);
          return null;
        }),
      );
    }
    return this.models.get(key)!.then(model => (model ? model.clone() : null));
  }

  loadScene(path: string, version?: string): Promise<Object3D> {
    return this.objLoader.loadAsync(`${path}.obj${version ? `?v=${version}` : ''}`);
  }
}
