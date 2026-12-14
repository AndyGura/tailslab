import { Entity3d, Point3 } from '@gg-web-engine/core';
import { ThreeDisplayObjectComponent, ThreeTypeDoc } from '@gg-web-engine/three';
import { takeUntil } from 'rxjs';
import { BufferAttribute, Group } from 'three';

// The squares a game draws its track lights with, made on the screen by a vertex shader: the parts shared by the
// NFS3 / NFS4 light glows (`track-light-glows.ts`) and NFS5's flares (`nfs5-track-flares.ts`)

/** The texture corners of a square's corners v0..v3, in three.js' (the loaded images are flipped: v up) */
export const LIGHT_SQUARE_UVS = [
  [0, 1],
  [1, 1],
  [1, 0],
  [0, 0],
];

/** The squares' fragment shader: the texel x the colour (vColor), added to the frame as the games blend them */
export const LIGHT_SQUARE_FRAGMENT_SHADER = `
uniform sampler2D map;
varying vec2 vUv;
varying vec4 vColor;
void main() {
  gl_FragColor = texture2D(map, vUv) * vColor;
}
`;

/** Sets the squares' lit attribute (a value per corner, 4 per square) by `lit(square)`, uploaded when it changed */
export function setSquaresLit(attribute: BufferAttribute, lit: (square: number) => boolean) {
  const array = attribute.array as Float32Array;
  let changed = false;
  for (let q = 0; q < array.length / 4; q++) {
    const value = lit(q) ? 1 : 0;
    if (array[q * 4] !== value) {
      array.fill(value, q * 4, q * 4 + 4);
      changed = true;
    }
  }
  if (changed) {
    attribute.needsUpdate = true;
  }
}

/**
 * The squares of a chunk's lights (`group`) as one entity at the chunk's position, `update` called at once and at every
 * tick of its world (with the milliseconds elapsed)
 */
export function lightSquaresEntity(
  group: Group,
  chunkPosition: Point3,
  update: (elapsed: number) => void,
): Entity3d<ThreeTypeDoc> {
  const entity = new Entity3d<ThreeTypeDoc>({ object3D: new ThreeDisplayObjectComponent(group) });
  entity.position = chunkPosition;
  update(0);
  entity.tick$.pipe(takeUntil(entity.onRemoved$)).subscribe(([elapsed]) => update(elapsed));
  return entity;
}
