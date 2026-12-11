import {
  AdditiveBlending,
  CanvasTexture,
  Color,
  Object3D,
  Sprite,
  SpriteMaterial,
  SRGBColorSpace,
  Texture,
  Vector3,
} from 'three';
import { Entity3d, GgDummy, MapGraph, Pnt3, Point3 } from '@gg-web-engine/core';
import { ThreeDisplayObjectComponent } from '@gg-web-engine/three';
import { takeUntil } from 'rxjs';
import { EacTrackMapEntity } from './eac-track-map-entity';
import { TextureAnimation } from './texture-animation';
import { TrackMapEntityOptions } from './track-map-entity';
import { TrackProp, TrackPropEntity, TrackPropsAssets, TrackPropsController } from './track-props-controller';

// nfs3.exe's sim ticks per second: the light blinking
const NFS3_SIM_TICKS_PER_SECOND = 64;
// The glow sprite's half diagonal is 0.025 x the light's size of the focal length (0x491190: 0x53bcb0)
const NFS3_GLOW_SCALE = 0.025;
// Lights are drawn from 1 to 256 m away, their colour times (256 - depth) / 256
const NFS3_GLOW_FAR = 256;

/**
 * The glow nfs3.exe draws a track light source with (0x41c9f0 -> 0x491190): a sprite of `SFX.FSH` image `glw0`,
 * additive, of the light's colour and of a fixed size on the screen (a square of half diagonal 0.025 x `size` x the
 * focal length), turned by (x / z + 1) / 4 turns as it moves across the screen, its colour times (256 - z) / 256 (z the
 * depth, drawn from 1 to 256 m); a blinking light is lit while bit `blink_bit` of the sim tick + `blink_phase` is 0.
 * `dummy`: a light dummy of the converter's export (`nfs3_light_dummy`: `color`, `alpha`, `size`, `blink_bit`,
 * `blink_phase`); `time()`: the time in seconds
 */
export function nfs3LightGlow(dummy: GgDummy, texture: Texture, time: () => number): Sprite {
  const color = new Color(dummy['color'] ?? '#ffffff').multiplyScalar(dummy['alpha'] ?? 1);
  const material = new SpriteMaterial({
    map: texture,
    color: color.clone(),
    blending: AdditiveBlending,
    transparent: true,
    depthWrite: false,
    sizeAttenuation: false,
  });
  const sprite = new Sprite(material);
  // the sprite is a square of side scale x depth (sizeAttenuation off), turned 1/8 turn: corners up, right...
  const side = Math.SQRT2 * NFS3_GLOW_SCALE * (dummy['size'] ?? 5);
  sprite.scale.set(side, side, 1);
  const blinkBit: number = dummy['blink_bit'] ?? -1;
  const blinkPhase: number = dummy['blink_phase'] ?? 0;
  const view = new Vector3();
  sprite.onBeforeRender = (_renderer, _scene, camera) => {
    view.setFromMatrixPosition(sprite.matrixWorld).applyMatrix4(camera.matrixWorldInverse);
    const depth = -view.z;
    const tick = Math.trunc(time() * NFS3_SIM_TICKS_PER_SECOND);
    const lit = blinkBit < 0 || ((tick + blinkPhase) >> blinkBit) % 2 === 0;
    const fade = depth > 1 && depth <= NFS3_GLOW_FAR && lit ? (NFS3_GLOW_FAR - depth) / NFS3_GLOW_FAR : 0;
    material.color.copy(color).multiplyScalar(fade);
    material.rotation = Math.PI / 4 - (Math.PI / 2) * (view.x / Math.max(depth, 1) + 1);
  };
  return sprite;
}

// A soft round glow standing in for `glw0` when the export has none
function generatedGlowTexture(): Texture {
  const size = 64;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const context = canvas.getContext('2d')!;
  const gradient = context.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  gradient.addColorStop(0, 'rgba(255,255,255,1)');
  gradient.addColorStop(0.25, 'rgba(255,255,255,0.6)');
  gradient.addColorStop(1, 'rgba(255,255,255,0)');
  context.fillStyle = gradient;
  context.fillRect(0, 0, size, size);
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  return texture;
}

/**
 * The props of an NFS3 track: the models of the extra objects (`TrackPropsController`) and the light sources' glows
 * (dummies of type "light": `nfs3LightGlow`), with the glow texture `glowTexturePath` (the export's `glw0.png`)
 */
export class Nfs3TrackPropsController extends TrackPropsController {
  private glowTexture: Promise<Texture> | null = null;

  constructor(
    assets: TrackPropsAssets,
    propsPath: string,
    private readonly glowTexturePath: string,
  ) {
    super(assets, propsPath);
  }

  protected override async spawnProp(dummy: GgDummy, chunkPosition: Point3): Promise<TrackProp | null> {
    if (dummy['type'] !== 'light') {
      return super.spawnProp(dummy, chunkPosition);
    }
    this.glowTexture ??= this.assets.loadTexture(this.glowTexturePath).then(texture => {
      if (!texture) {
        return generatedGlowTexture();
      }
      texture.colorSpace = SRGBColorSpace;
      return texture;
    });
    // nfs3.exe blinks the lights at the sim tick, from the race start: the race time
    let elapsedTime = 0;
    const time = () => (this.assets.animationTime ? this.assets.animationTime() : elapsedTime);
    const object: Object3D = nfs3LightGlow(dummy, await this.glowTexture, time);
    const entity: TrackPropEntity = new Entity3d({ object3D: new ThreeDisplayObjectComponent(object) });
    entity.position = Pnt3.add(chunkPosition, dummy.position);
    entity.tick$.pipe(takeUntil(entity.onRemoved$)).subscribe(([elapsed]) => (elapsedTime = elapsed / 1000));
    return { dummy, entity, isUnknown: false };
  }
}

/**
 * An NFS3 Hot Pursuit track (`GameData/Tracks/TRK<nnn>/TR<nn>.FRD`) as the converter exports it: a chunk per FRD block
 * (its terrain and block objects, POLYOBJ), the extra objects (XOBJ) as props of "<export>/props/" and the light
 * sources as glows (`Nfs3TrackPropsController`, the glow texture "<export>/glw0.png"). Terrain, block objects and extra
 * objects draw their vertex shading as nfs3.exe (texel x colour, the block render 0x41cdc0, D3DTBLEND_MODULATEALPHA:
 * `vertexShading`); textures with alpha masks (trees, fences) are alpha tested. The animated textures
 * (`textureAnimations`, by default "<export>/texture_animations.json") change frame as nfs3.exe shows them: the
 * `texture_blocks` item of the first frame + (sim tick / ticks per frame) % frames (0x41b300, 0x41b640)
 */
export class Nfs3TrackMapEntity extends EacTrackMapEntity {
  constructor(mapGraph: MapGraph, track: TrackMapEntityOptions) {
    super(mapGraph, {
      ...track,
      alphaTest: track.alphaTest ?? 0.5,
      vertexShading: track.vertexShading ?? true,
      textureAnimations:
        track.textureAnimations ??
        fetch(`${track.exportPath ?? ''}texture_animations.json`, { cache: 'no-store' }).then(
          response => response.json() as Promise<{ [texture: string]: TextureAnimation }>,
        ),
    });
  }

  protected override createPropsController(): TrackPropsController | null {
    const exportPath = this.track.exportPath ?? '';
    return new Nfs3TrackPropsController(this, `${exportPath}props`, `${exportPath}glw0.png`);
  }
}
