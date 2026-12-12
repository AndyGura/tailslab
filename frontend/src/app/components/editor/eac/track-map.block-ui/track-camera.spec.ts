import { Qtrn } from '@gg-web-engine/core';
import { Vector3 } from 'three';
import { groundPivot, ORBIT_MAX_PIVOT_DISTANCE, TrackCameraModes } from './track-camera';

describe('TrackCameraModes', () => {
  it('should start with the free camera in the view mode', () => {
    const modes = new TrackCameraModes();
    expect(modes.mode).toBe('free');
    expect(modes.editing).toBeFalse();
  });

  it('should orbit in an edit mode and keep the camera back in the view mode', () => {
    const modes = new TrackCameraModes();
    modes.setEditing(true);
    expect(modes.mode).toBe('orbit');
    modes.setEditing(false);
    expect(modes.mode).toBe('orbit');
  });

  it('should leave the edit mode for the free camera', () => {
    const modes = new TrackCameraModes();
    modes.setEditing(true);
    modes.setMode('free');
    expect(modes.mode).toBe('free');
    expect(modes.editing).toBeFalse();
  });

  it('should orbit in the view mode when switched by hand', () => {
    const modes = new TrackCameraModes();
    modes.setMode('orbit');
    expect(modes.mode).toBe('orbit');
    expect(modes.editing).toBeFalse();
  });
});

describe('groundPivot', () => {
  const lookingAt = (eye: { x: number; y: number; z: number }, target: { x: number; y: number; z: number }) =>
    Qtrn.lookAt(eye, target, { x: 0, y: 0, z: 1 });

  it('should be where the view meets the plane Z = 0', () => {
    const eye = { x: 10, y: 0, z: 20 };
    const pivot = groundPivot(eye, lookingAt(eye, { x: 30, y: 0, z: 0 }));
    expect(pivot.x).toBeCloseTo(30);
    expect(pivot.y).toBeCloseTo(0);
    expect(pivot.z).toBeCloseTo(0);
  });

  it('should meet the plane from below it too', () => {
    const eye = { x: 0, y: 0, z: -10 };
    const pivot = groundPivot(eye, lookingAt(eye, { x: 0, y: 10, z: 0 }));
    expect(pivot.y).toBeCloseTo(10);
    expect(pivot.z).toBeCloseTo(0);
  });

  it('should be the point 50 m ahead when the view never meets the plane', () => {
    const eye = { x: 0, y: 0, z: 5 };
    const level = groundPivot(eye, lookingAt(eye, { x: 0, y: 1, z: 5 }));
    expect(level.y).toBeCloseTo(ORBIT_MAX_PIVOT_DISTANCE);
    expect(level.z).toBeCloseTo(5);
    const up = groundPivot(eye, lookingAt(eye, { x: 0, y: 1, z: 6 }));
    expect(up.distanceTo(new Vector3(0, 0, 5))).toBeCloseTo(ORBIT_MAX_PIVOT_DISTANCE);
    expect(up.z).toBeGreaterThan(5);
  });

  it('should be at most 50 m ahead when the view meets the plane farther', () => {
    const eye = { x: 0, y: 0, z: 10 };
    // the plane 200 m ahead along a view 1 in 20 down
    const pivot = groundPivot(eye, lookingAt(eye, { x: 0, y: 200, z: 0 }));
    expect(pivot.distanceTo(new Vector3(0, 0, 10))).toBeCloseTo(ORBIT_MAX_PIVOT_DISTANCE);
    expect(pivot.z).toBeGreaterThan(0);
  });
});
