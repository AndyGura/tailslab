import { keyedSliceRuns, roadOutline, sliceAcross, sliceAreaShapes, sliceRuns } from './track-slices';

describe('track slices', () => {
  const p = (x: number) => ({ x, y: 0, z: 0 });

  it('makes lines of the runs of slices having a point, a run all around a circuit closed', () => {
    const at = (s: number) => (s === 2 ? null : p(s));
    // around a circuit, one line across the start / finish seam
    expect(sliceRuns(6, true, at).map(l => [l.points.map(q => q.x), l.closed])).toEqual([[[3, 4, 5, 0, 1], false]]);
    expect(sliceRuns(6, false, at).map(l => [l.points.map(q => q.x), l.closed])).toEqual([
      [[0, 1], false],
      [[3, 4, 5], false],
    ]);
    // a single point at slice 0 joined across the seam
    expect(sliceRuns(4, true, s => (s === 0 || s === 3 ? p(s) : null)).map(l => l.points.map(q => q.x))).toEqual([
      [3, 0],
    ]);
    expect(sliceRuns(3, true, p).map(l => l.closed)).toEqual([true]);
    expect(sliceRuns(3, false, p).map(l => l.closed)).toEqual([false]);
    // a single slice is no line
    expect(sliceRuns(3, false, s => (s === 1 ? p(s) : null))).toEqual([]);
  });

  it('makes the runs of several lines in the order of their keys', () => {
    const lanes: { [key: string]: number[] } = { a: [0, 1, 2, 3], b: [0, 1, 3] };
    const runs = keyedSliceRuns(4, ['a', 'b'], true, (s, key) => (lanes[key].includes(s) ? p(s) : null));
    expect(runs.map(r => [r.key, r.road.points.length, r.road.closed])).toEqual([
      ['b', 3, false],
      ['a', 4, true],
    ]);
  });

  it('outlines a road along one edge and back along the other, closed', () => {
    expect(roadOutline([p(1), p(2)], [p(-1), p(-2)]).map(q => q.x)).toEqual([1, 2, -2, -1, 1]);
  });

  it("places the area's posts at the lanes' outer edges and at the road's edges", () => {
    const slice = { position: p(0), right: { x: 2, y: 0, z: 0 } };
    const shapes = sliceAreaShapes(
      [slice],
      slice,
      slice.position,
      (s, d) => sliceAcross(s.position, s.right, d),
      () => ({ left: 6, right: 7, leftLanes: 4, rightLanes: 5 }),
    );
    expect(shapes.slice.map(q => q.x)).toEqual([-6, 0, 7]);
    expect(shapes.posts.map(post => [post.kind, post.position.x])).toEqual([
      ['verge', -4],
      ['verge', 5],
      ['barrier', -6],
      ['barrier', 7],
    ]);
    expect(sliceAcross(p(3), null, 10)).toEqual(p(3));
  });
});
