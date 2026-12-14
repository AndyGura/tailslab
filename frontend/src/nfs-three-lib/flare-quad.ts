import { BufferAttribute, BufferGeometry, Camera, Matrix4, PerspectiveCamera, Vector3 } from 'three';

/**
 * The square of a light's flare drawn facing the camera (a car's, `faceCamera`): corners at -1..1 in its XY plane, the
 * texture over it
 */
export function flareQuadGeometry(): BufferGeometry {
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(new Float32Array([-1, -1, 0, 1, -1, 0, 1, 1, 0, -1, 1, 0]), 3));
  geometry.setAttribute('uv', new BufferAttribute(new Float32Array([0, 0, 1, 0, 1, 1, 0, 1]), 2));
  geometry.setIndex([0, 1, 2, 0, 2, 3]);
  return geometry;
}

// scratch values, set before each use
const right = new Vector3();
const up = new Vector3();
const viewPoint = new Vector3();

/** The depth of a world point in the view of `camera` (along its forward axis) */
export const viewDepth = (camera: Camera, point: Vector3): number =>
  -viewPoint.copy(point).applyMatrix4(camera.matrixWorldInverse).z;

/** The tangent of half the horizontal field of view of `camera`, 1 for a camera without one */
export const halfWidthTan = (camera: Camera): number =>
  camera instanceof PerspectiveCamera ? Math.tan((camera.fov * Math.PI) / 360) * camera.aspect : 1;

/**
 * Sets `matrix` to draw a flareQuadGeometry `half` from its centre to its sides at `position`, facing `camera`: its
 * right and up axes, its Z `toCamera`
 */
export function faceCamera(
  matrix: Matrix4,
  camera: Camera,
  half: number,
  toCamera: Vector3,
  position: Vector3,
): Matrix4 {
  right.setFromMatrixColumn(camera.matrixWorld, 0).normalize().multiplyScalar(half);
  up.setFromMatrixColumn(camera.matrixWorld, 1).normalize().multiplyScalar(half);
  return matrix.makeBasis(right, up, toCamera).setPosition(position);
}
