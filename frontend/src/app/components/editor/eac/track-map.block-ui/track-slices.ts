import { Pnt3, Point3 } from '@gg-web-engine/core';
import type { TrackAreaShapes, TrackRoad } from './track-map-adapters';

// The tracks whose road is a row of slices (a centre with a right vector, the road's edges and lanes across it): TNFS,
// NFS2, NFS3, NFS4, NFS5

// The point `distance` along the slice's right vector (made a unit one) from its centre; without one, the centre
export function sliceAcross(position: Point3, right: Point3 | null | undefined, distance: number): Point3 {
  return Pnt3.add(position, Pnt3.scalarMult(right ? Pnt3.norm(right) : { x: 0, y: 0, z: 0 }, distance));
}

// Runs of consecutive slices 0..count - 1 having a point (`at` null: none there) as lines; a run all around a circuit
// (`closed`) is closed
export function sliceRuns(count: number, closed: boolean, at: (s: number) => Point3 | null): TrackRoad[] {
  return keyedSliceRuns(count, [0], closed, s => at(s)).map(run => run.road);
}

// `sliceRuns` of several lines along the slices (the lanes), by key: the runs that end at a slice in the order of
// `keys`, then the ones reaching the last slice. Around a circuit, a run reaching the last slice goes on into the run
// of its key starting at slice 0 (one line across the start / finish seam)
export function keyedSliceRuns<K>(
  count: number,
  keys: K[],
  closed: boolean,
  at: (s: number, key: K) => Point3 | null,
): { key: K; road: TrackRoad }[] {
  const lines: { key: K; road: TrackRoad }[] = [];
  const runs = new Map<K, Point3[]>();
  // the run of each key starting at slice 0, and its line once ended
  const firstRuns = new Map<K, Point3[]>();
  const firstLines = new Map<K, { key: K; road: TrackRoad }>();
  const end = (key: K) => {
    const run = runs.get(key);
    if (run && (run.length > 1 || (closed && firstRuns.get(key) === run))) {
      const line = { key, road: { points: run, closed: false } };
      lines.push(line);
      if (firstRuns.get(key) === run) {
        firstLines.set(key, line);
      }
    }
    runs.delete(key);
  };
  for (let s = 0; s < count; s++) {
    for (const key of keys) {
      const p = at(s, key);
      const run = runs.get(key);
      if (p && run) {
        run.push(p);
      } else if (p) {
        runs.set(key, [p]);
        if (s === 0) {
          firstRuns.set(key, runs.get(key)!);
        }
      } else {
        end(key);
      }
    }
  }
  for (const key of keys) {
    const run = runs.get(key);
    const first = firstLines.get(key);
    if (closed && run && run.length === count) {
      lines.push({ key, road: { points: run, closed: true } });
      runs.delete(key);
    } else if (closed && run && first) {
      first.road.points = [...run, ...first.road.points];
      runs.delete(key);
    } else {
      end(key);
    }
  }
  // a single point at slice 0 not joined to a run across the seam is no line
  return lines.filter(line => line.road.points.length > 1);
}

// The outline of a road between two edges: along one, back along the other, closed
export function roadOutline(along: Point3[], back: Point3[]): Point3[] {
  return [...along, ...[...back].reverse(), along[0]];
}

// A slice's edges and lanes, in the units of its `across`: how far left / right of its centre
export interface SliceEdges {
  left: number;
  right: number;
  leftLanes: number;
  rightLanes: number;
}

// The area of a slice: the road of its slices `run` between its edges (along the right one, back along the left one),
// the slice across from edge to edge, posts at the outer edges of its lanes (verge) and at its edges (barrier)
export function sliceAreaShapes<S>(
  run: S[],
  slice: S,
  centre: Point3,
  across: (s: S, distance: number) => Point3,
  edges: (s: S) => SliceEdges,
): TrackAreaShapes {
  const e = edges(slice);
  return {
    outline: roadOutline(
      run.map(s => across(s, edges(s).right)),
      run.map(s => across(s, -edges(s).left)),
    ),
    slice: [across(slice, -e.left), centre, across(slice, e.right)],
    posts: [
      { position: across(slice, -e.leftLanes), kind: 'verge' },
      { position: across(slice, e.rightLanes), kind: 'verge' },
      { position: across(slice, -e.left), kind: 'barrier' },
      { position: across(slice, e.right), kind: 'barrier' },
    ],
  };
}
