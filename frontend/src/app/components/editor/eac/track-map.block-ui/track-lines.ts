import { Material, Object3D, Vector2 } from 'three';
import { LineMaterial } from 'three/examples/jsm/lines/LineMaterial.js';
import { LineSegments2 } from 'three/examples/jsm/lines/LineSegments2.js';
import { LineSegmentsGeometry } from 'three/examples/jsm/lines/LineSegmentsGeometry.js';
import { OVERLAY_RENDER_ORDER } from '../../common/spatial-edit/overlay-render-order';

// The width (px) of the track viewer's area lines and overlays. WebGL draws 1 px lines only: they are three.js'
// screen-space line segments, whose materials are told the canvas size (`setTrackLineResolution`)
export const TRACK_LINE_WIDTH = 2.5;
// The track lines draw over everything (no depth test): after every track's own draw orders, under the handles and
// outlines shown through and the gizmo
export const TRACK_LINE_RENDER_ORDER = OVERLAY_RENDER_ORDER;

export interface TrackLineOptions {
  // one colour, or one per segment end (r, g, b each, as `positions`)
  color?: number;
  colors?: number[];
  opacity?: number;
}

// Line segments between pairs of points (`positions`: x, y, z of each end), drawn `TRACK_LINE_WIDTH` px wide for a
// canvas of `resolution` px over everything; null without segments
export function trackLineSegments(
  positions: number[],
  options: TrackLineOptions,
  resolution: Vector2,
): LineSegments2 | null {
  if (positions.length < 6) {
    return null;
  }
  const geometry = new LineSegmentsGeometry().setPositions(positions);
  if (options.colors) {
    geometry.setColors(options.colors);
  }
  const material = new LineMaterial({
    color: options.colors ? 0xffffff : (options.color ?? 0xffffff),
    vertexColors: !!options.colors,
    linewidth: TRACK_LINE_WIDTH,
    worldUnits: false,
    transparent: true,
    opacity: options.opacity ?? 0.9,
    depthTest: false,
    depthWrite: false,
  });
  material.resolution.copy(resolution);
  const lines = new LineSegments2(geometry, material);
  lines.renderOrder = TRACK_LINE_RENDER_ORDER;
  return lines;
}

// The segments of a polyline (point i to point i + 1), as `trackLineSegments` takes them
export function polylinePositions(points: { x: number; y: number; z: number }[]): number[] {
  const positions: number[] = [];
  for (let i = 1; i < points.length; i++) {
    positions.push(points[i - 1].x, points[i - 1].y, points[i - 1].z, points[i].x, points[i].y, points[i].z);
  }
  return positions;
}

// Every track line under `root` drawn for a canvas of `size` px (after the canvas changed its size)
export function setTrackLineResolution(root: Object3D, size: Vector2) {
  root.traverse(object => {
    const material = (object as LineSegments2).material;
    if (material instanceof LineMaterial) {
      material.resolution.copy(size);
    }
  });
}

// Removes the track lines under `root` and frees their geometries and materials
export function clearTrackLines(root: Object3D) {
  for (const child of [...root.children]) {
    root.remove(child);
    (child as LineSegments2).geometry.dispose();
    ((child as LineSegments2).material as Material).dispose();
  }
}
