import { Material, Mesh, Object3D, Texture } from 'three';
import { Entity3d, GgDummy, Pnt3, Point3, Point4, Qtrn } from '@gg-web-engine/core';
import { ThreeDisplayObjectComponent, ThreeTypeDoc } from '@gg-web-engine/three';
import { takeUntil } from 'rxjs';

// Track props controllers spawn and animate the props of a track exported by nfs-resources-converter without
// "Add props to obj": every prop is a dummy (empty object) in the meta of a terrain chunk ("terrain_chunk_<i>.meta"
// of the gg-web-engine export, "terrain_chunk_<i>_extra.json" next to the OBJ), its position is relative to the
// chunk. The controllers only depend on three.js and gg-web-engine: files are loaded by the app through
// `TrackPropsAssets`, so the same controllers render tracks in the converter GUI and in nfs-web.

// Files exported by the converter, loaded by the app that renders the track
export interface TrackPropsAssets {
  // A model exported by the converter into a folder: "body.glb" (gg-web-engine export) or "geometry.obj" +
  // "material.mtl". Returns a new object (it may share geometry and materials with other copies), null if the model
  // cannot be loaded. Without `withMaterials` the controller replaces the materials, so they may be skipped
  loadModel(dir: string, withMaterials: boolean): Promise<Object3D | null>;
  // An image, e.g. a PNG texture exported by the converter. Null if it cannot be loaded
  loadTexture(path: string): Promise<Texture | null>;
  // Material of the track texture `textureName`: meshes of terrain chunks and props are named "<name>_<texture>"
  getTerrainMaterial(textureName: string): Material;
  // Stands in for a model or a texture which cannot be loaded (the prop is then reported as unknown). Without them
  // such a prop is not spawned
  placeholderModel?(): Object3D;
  placeholderTexture?(): Promise<Texture>;
  // Seconds since the race started (`TrackController.raceTime`): the props' animations are drawn at it, as the games
  // draw them at their sim tick. Without it, each prop's time since it was spawned
  animationTime?(): number;
}

export type TrackPropEntity = Entity3d<ThreeTypeDoc>;

export interface TrackProp {
  dummy: GgDummy;
  entity: TrackPropEntity;
  // A file of the prop could not be loaded, or the converter is not sure the prop looks like this in the game
  isUnknown: boolean;
}

// One keyframe of a prop animation, absolute position
export interface TrackPropKeyframe {
  position: Point3;
  rotation: Point4;
}

/**
 * The pose of an animated prop at `time` seconds, as NFS2 SE (Anim_Play 0x42f700), NFS3 (0x40f4b0) and NFS4 (0x41ec50)
 * play their keyframes: keyframe k = (t / per) % (n - 1) blended with k + 1 by the rest of the interval, every
 * component of the positions and quaternions lerped (the quaternion normalised here: the games turn by the unnormalised
 * one). The last keyframe only ends the last interval: the animation then jumps to the first (a windmill's last
 * keyframe is a turn of its blades on, a lap of a ship back where it starts)
 */
export function trackPropPose(frames: TrackPropKeyframe[], frameDuration: number, time: number): TrackPropKeyframe {
  if (frames.length < 2) {
    return frames[0];
  }
  const t = Math.max(0, time) / frameDuration;
  const k = Math.floor(t) % (frames.length - 1);
  const f = t - Math.floor(t);
  const [a, b] = [frames[k].rotation, frames[k + 1].rotation];
  const q = {
    x: a.x + (b.x - a.x) * f,
    y: a.y + (b.y - a.y) * f,
    z: a.z + (b.z - a.z) * f,
    w: a.w + (b.w - a.w) * f,
  };
  const length = Math.hypot(q.x, q.y, q.z, q.w) || 1;
  return {
    position: Pnt3.lerp(frames[k].position, frames[k + 1].position, f),
    rotation: { x: q.x / length, y: q.y / length, z: q.z / length, w: q.w / length },
  };
}

// Meshes of the exported chunks and props are named "<name>__<texture name>" (NFS2-NFS4 chunks, prop models: a texture
// name may hold "_", NFS2 SE's "B_GU", "FUT_0") or "<name>_<texture name>" (TNFS, NFS5, NFS6, NFS HP2 PS2: none
// does); a ".001" Blender adds to a repeated name left out
export function meshTextureName(mesh: Object3D): string {
  const name: string = mesh.userData['name'] || mesh.name;
  const separator = name.lastIndexOf('__');
  return (separator >= 0 ? name.substring(separator + 2) : name.substring(name.lastIndexOf('_') + 1)).split('.')[0];
}

// [w, x, y, z], as the converter writes quaternions in JSON (Blender order)
function quaternionFromWxyz(q: number[] | undefined): Point4 {
  return q ? { x: q[1], y: q[2], z: q[3], w: q[0] } : Qtrn.O;
}

/**
 * Props of NFS2 (TRK), NFS3 and NFS4 (FRD) tracks. A prop dummy has fields:
 * - `is_prop`: true
 * - `type`: "model"
 * - `model_ref_id`: the model, exported once to folder `<propsPath>/<model_ref_id>` (shared by all props using it).
 *   It has no materials of its own: its meshes are named "<model>__<texture>" and get the track textures
 * - `animation` (optional): JSON `{"frame_duration": <seconds>, "frames": [{"position": [x, y, z],
 *   "quaternion": [w, x, y, z]}, ...]}`, positions in the same coordinates as the dummy position. The prop loops
 *   through the keyframes as the games do (`trackPropPose`) at the race time (`TrackPropsAssets.animationTime`), the
 *   first one is where the dummy is
 * - `is_unknown` (optional): the converter is not sure the prop looks like this in the game
 */
export class TrackPropsController {
  // the images of `texture` by path
  private readonly textures = new Map<string, Promise<Texture | null>>();

  constructor(
    protected readonly assets: TrackPropsAssets,
    // folder with prop models: "<track export>/props"
    protected readonly propsPath: string,
  ) {}

  // An image the props draw (`TrackPropsAssets.loadTexture`: a light glow's), loaded once for every chunk
  protected texture(path: string): Promise<Texture | null> {
    let texture = this.textures.get(path);
    if (!texture) {
      texture = this.assets.loadTexture(path);
      this.textures.set(path, texture);
    }
    return texture;
  }

  // Disposes the images of `texture` (one still loading once it is loaded): the track's entity calls it when it is
  // disposed
  dispose() {
    for (const texture of this.textures.values()) {
      texture.then(t => t?.dispose()).catch(() => {});
    }
    this.textures.clear();
  }

  // Spawns props of a terrain chunk: entities are positioned in the world, the caller adds them to it (e.g. as
  // children of the map entity, so they are removed with the chunk)
  async spawnChunkProps(dummies: GgDummy[], chunkPosition: Point3): Promise<TrackProp[]> {
    const props = await Promise.all(
      dummies.filter(d => d.is_prop).map(d => this.spawnProp(d, chunkPosition).catch(() => null)),
    );
    return props.filter(p => !!p) as TrackProp[];
  }

  protected async spawnProp(dummy: GgDummy, chunkPosition: Point3): Promise<TrackProp | null> {
    if ((dummy.type || 'model') !== 'model' || dummy.model_ref_id === undefined) {
      return null;
    }
    let isUnknown = !!dummy.is_unknown;
    let object = await this.assets.loadModel(`${this.propsPath}/${dummy.model_ref_id}`, false);
    if (object) {
      this.applyTerrainMaterials(object);
    } else if (this.assets.placeholderModel) {
      object = this.assets.placeholderModel();
      isUnknown = true;
    } else {
      return null;
    }
    const entity = this.createEntity(object, dummy, chunkPosition);
    if (dummy.animation) {
      this.animateKeyframes(entity, chunkPosition, JSON.parse(dummy.animation));
    }
    return { dummy, entity, isUnknown };
  }

  protected applyTerrainMaterials(object: Object3D) {
    object.traverse(o => {
      if (o instanceof Mesh) {
        o.material = this.assets.getTerrainMaterial(meshTextureName(o));
      }
    });
  }

  protected createEntity(object: Object3D, dummy: GgDummy, chunkPosition: Point3): TrackPropEntity {
    const entity: TrackPropEntity = new Entity3d({ object3D: new ThreeDisplayObjectComponent(object) });
    entity.position = Pnt3.add(chunkPosition, dummy.position);
    entity.rotation = dummy.rotation;
    return entity;
  }

  // Loops through the keyframes as the games do (`trackPropPose`), at the race time
  protected animateKeyframes(entity: TrackPropEntity, chunkPosition: Point3, animation: any) {
    const frames: TrackPropKeyframe[] = (animation.frames || []).map((f: any) => ({
      position: Pnt3.add(chunkPosition, { x: f.position[0], y: f.position[1], z: f.position[2] }),
      rotation: quaternionFromWxyz(f.quaternion),
    }));
    if (frames.length < 2) {
      return;
    }
    const frameDuration = animation.frame_duration || 6 / 64;
    entity.tick$.pipe(takeUntil(entity.onRemoved$)).subscribe(([elapsed]) => {
      const pose = trackPropPose(frames, frameDuration, this.animationTime(elapsed));
      entity.position = pose.position;
      entity.rotation = pose.rotation;
    });
  }

  // The time animations are drawn at: the race time, else the prop's time since it was spawned (`elapsed` ms)
  protected animationTime(elapsed: number): number {
    return this.assets.animationTime ? this.assets.animationTime() : elapsed / 1000;
  }
}
