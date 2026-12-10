import { GgDummy, MapGraph, Point3 } from '@gg-web-engine/core';
import { Camera, Matrix4, Mesh, Object3D, Quaternion, Vector3 } from 'three';
import { BehaviorSubject } from 'rxjs';
import { EacTrackMapEntity } from './eac-track-map-entity';
import { TrackMapEntityOptions } from './track-map-entity';
import { TrackProp, TrackPropEntity, TrackPropsAssets, TrackPropsController } from './track-props-controller';
import { spawnTrackLightGlows } from './track-light-glows';

// The tracks are 1 / 1.3 of their real size in the files: the export is in metres, the files' units x this
const NFS4_TRACK_SCALE = 1.3;

// nfs4.exe draws a light's glow for view depths 1 < z <= 256 file units, its colour x (256 - z) / 256 (0x4e1f10)
const GLOW_NEAR = NFS4_TRACK_SCALE;
const GLOW_FADE = 256 * NFS4_TRACK_SCALE;

export interface Nfs4TrackMapEntityOptions extends TrackMapEntityOptions {
  // the start light stage (nfs4.exe 0x5aebf0: 3, 2, 1 the last three seconds before the start, 0 from the start): the
  // glows of the start lights (`start_stage` n) are lit in stage n - 1. Default 0, the race
  startStage$?: BehaviorSubject<number>;
}

// The turn around the vertical axis (Z, viewer coordinates) that faces a billboard at `position` to the camera at
// `camera`: nfs4.exe turns the quad by atan2(dx, dz) of the game's camera -> object direction (Math_RotY, rows: v' =
// v R), so that the model's +z (the viewer's +y) points from the camera to it
export function nfs4BillboardTurn(position: Point3, camera: Point3): number {
  return Math.atan2(-(position.x - camera.x), position.y - camera.y);
}

const AXIS_Z = new Vector3(0, 0, 1);
const cameraPosition = new Vector3();
const rootPosition = new Vector3();
const turn = new Quaternion();
const local = new Matrix4();

// Turns a billboard prop's object to the camera it is drawn for, right before each of its meshes is drawn (any camera:
// the viewport's, a minimap's): the object keeps the turn, so that a pick between frames hits what was drawn
function faceCamera(root: Object3D) {
  const before = (mesh: Mesh) => (_renderer: unknown, _scene: unknown, camera: Camera) => {
    camera.getWorldPosition(cameraPosition);
    root.getWorldPosition(rootPosition);
    turn.setFromAxisAngle(AXIS_Z, nfs4BillboardTurn(rootPosition, cameraPosition));
    if (!root.quaternion.equals(turn)) {
      root.quaternion.copy(turn);
      root.updateMatrixWorld(true);
    }
    // the mesh's world matrix after the turn, without waiting for the next frame
    local.identity();
    for (let o: Object3D | null = mesh; o && o !== root; o = o.parent) {
      local.premultiply(o.matrix);
    }
    mesh.matrixWorld.multiplyMatrices(root.matrixWorld, local);
  };
  root.traverse(o => {
    if (o instanceof Mesh) {
      o.onBeforeRender = before(o) as any;
    }
  });
}

/**
 * The props of an NFS4 track: the extra objects as `TrackPropsController` spawns them, the billboards (type 2) facing
 * the camera around the vertical axis as nfs4.exe turns them (Render_XobjChunk 0x436a20), and the glows of the light
 * sources (`spawnTrackLightGlows`, nfs4.exe 0x4e1f10) with the texture "<export>/glw0.png"
 */
export class Nfs4TrackPropsController extends TrackPropsController {
  constructor(
    assets: TrackPropsAssets,
    propsPath: string,
    private readonly glowTexturePath: string,
    private readonly startStage$?: BehaviorSubject<number>,
  ) {
    super(assets, propsPath);
  }

  override async spawnChunkProps(dummies: GgDummy[], chunkPosition: Point3): Promise<TrackProp[]> {
    const props = await super.spawnChunkProps(dummies, chunkPosition);
    const lights = dummies.filter(d => d.type === 'light');
    const glows = spawnTrackLightGlows(lights, chunkPosition, this.assets.loadTexture(this.glowTexturePath), {
      ticksPerSecond: 64,
      fadeDistance: GLOW_FADE,
      nearDistance: GLOW_NEAR,
      startStage: () => this.startStage$?.value ?? 0,
    });
    if (glows) {
      props.push({ dummy: { name: 'light_glows', type: 'light_glows' } as GgDummy, entity: glows, isUnknown: false });
    }
    return props;
  }

  protected override createEntity(object: Object3D, dummy: GgDummy, chunkPosition: Point3): TrackPropEntity {
    const entity = super.createEntity(object, dummy, chunkPosition);
    if (dummy.billboard) {
      faceCamera(object);
    }
    return entity;
  }
}

/**
 * An NFS4 High Stakes track (`Data/Tracks/<track>/Tr.frd`) as the converter exports it, in metres (the files' units x
 * 1.3): a chunk per block (its terrain and block objects), the extra objects as props of "<export>/props/"
 * (`Nfs4TrackPropsController`: billboards facing the camera, the light sources' glows). The terrain, block objects and
 * props draw their vertex shading as nfs4.exe (texel x colour, Render_TrackBlocks 0x437770, Render_XobjChunk 0x436a20:
 * `vertexShading`); textures with alpha masks (trees, fences) are alpha tested
 */
export class Nfs4TrackMapEntity extends EacTrackMapEntity {
  constructor(mapGraph: MapGraph, track: Nfs4TrackMapEntityOptions) {
    super(mapGraph, { ...track, alphaTest: track.alphaTest ?? 0.5, vertexShading: track.vertexShading ?? true });
  }

  protected override createPropsController(): TrackPropsController | null {
    const exportPath = this.track.exportPath ?? '';
    return new Nfs4TrackPropsController(
      this,
      `${exportPath}props`,
      `${exportPath}glw0.png`,
      (this.track as Nfs4TrackMapEntityOptions).startStage$,
    );
  }
}
