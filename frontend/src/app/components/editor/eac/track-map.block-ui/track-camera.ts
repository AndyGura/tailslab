import { Point3, Point4 } from '@gg-web-engine/core';
import { Quaternion, Vector3 } from 'three';

// The track viewer's cameras: the free camera flies (a click locks the pointer, the mouse looks around, WASD flies, Esc
// or a right click releases it) and selects nothing; the orbit camera turns around the selection, or around the ground plane in the
// middle of the view
export type TrackCameraMode = 'free' | 'orbit';

// The farthest the orbit's pivot is from the camera with nothing selected (m): where the view's centre meets the plane
// Z = 0 farther away (a view near the horizon) or not at all (at or above it), the pivot is the point this far ahead
export const ORBIT_MAX_PIVOT_DISTANCE = 50;

// The camera mode with the edit mode: an edit mode (any mode selecting something) orbits, the free camera is the view
// mode's (switched to, it leaves the edit mode); back in the view mode the camera stays as it was
export class TrackCameraModes {
  mode: TrackCameraMode = 'free';
  editing = false;

  setEditing(on: boolean) {
    this.editing = on;
    if (on) {
      this.mode = 'orbit';
    }
  }

  setMode(mode: TrackCameraMode) {
    this.mode = mode;
    if (mode === 'free') {
      this.editing = false;
    }
  }
}

// The orbit's pivot with nothing selected: where the view's centre (the camera's forward ray) meets the plane Z = 0,
// at most `ORBIT_MAX_PIVOT_DISTANCE` ahead
export function groundPivot(position: Point3, rotation: Point4): Vector3 {
  const eye = new Vector3(position.x, position.y, position.z);
  const forward = new Vector3(0, 0, -1).applyQuaternion(new Quaternion(rotation.x, rotation.y, rotation.z, rotation.w));
  // a level view meets the plane nowhere
  const t = Math.abs(forward.z) > 1e-6 ? -eye.z / forward.z : -1;
  return eye.addScaledVector(forward, t > 0 && t < ORBIT_MAX_PIVOT_DISTANCE ? t : ORBIT_MAX_PIVOT_DISTANCE);
}
