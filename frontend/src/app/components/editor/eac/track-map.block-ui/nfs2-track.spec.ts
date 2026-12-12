import {
  nfs2AiLanePosition,
  nfs2AiLanesRaces,
  nfs2AreaShapes,
  nfs2BlockProps,
  nfs2HandleArea,
  nfs2HandlePanels,
  nfs2LaneOverlays,
  nfs2LanePositions,
  Nfs2Slice,
} from './nfs2-track';

// A straight track along +z: 2 blocks of 8 slices 5 m apart, the right vector +x; 1 lane each way 4 m wide, borders
// 6 m; block 1's slices 10..12 have a second right lane
function slices(): Nfs2Slice[] {
  return Array.from({ length: 16 }, (_, n) => ({
    position: { x: 0, y: 0, z: n * 5 },
    orientation: 0,
    right: { x: 0.9921875, y: 0, z: 0 },
    left_border: 6,
    right_border: 6,
    left_count: 1,
    right_count: n >= 10 && n <= 12 ? 2 : 1,
    left_lane_width: 4,
    right_lane_width: 4,
    block: Math.floor(n / 8),
    ai_lane: n >= 2 && n <= 4 ? 7 : 0,
  }));
}

// a TRK of 2 blocks in one superblock: block 1 has a static prop and a special prop with its track object
function trk() {
  const block = (first: number, extrablocks: any[] = []) => ({ first_slice: first, nv8: 2, vertices: [], extrablocks });
  return {
    superblocks: [
      {
        blocks: [
          block(0),
          block(8, [
            { type: 'polygon_map', data_records: { data: [] } },
            {
              type: 'props_18',
              data_records: {
                data: [
                  { type: 'static_prop', prop_descr_idx: 3, position: { data: { x: 0, y: 0, z: 0 } } },
                  { type: 'animated_prop', prop_descr_idx: 1, position: { data: { frames: [] } } },
                ],
              },
            },
            {
              type: 'props_7',
              data_records: {
                data: [
                  {
                    type: 'special_prop',
                    prop_descr_idx: 0,
                    position: { data: { position: { x: 0, y: 0, z: 0 }, special_idx: 0 } },
                  },
                ],
              },
            },
            { type: 'track_objects', data_records: { data: [{ position: { x: 0, y: 0, z: 0 } }] } },
          ]),
        ],
      },
    ],
  };
}

describe('NFS2 track', () => {
  it('places the lanes as nfs2sen.exe places the traffic: the middle of each lane of a side', () => {
    const lanes = nfs2LanePositions(slices()[11]);
    expect(lanes.map(l => [l.lane, Math.round(l.position.x * 100) / 100])).toEqual([
      ['l0', -2],
      ['r0', 2],
      ['r1', 6],
    ]);
  });

  it("finds the AI racers' lane by the file's numbering: 6 the nearest left, 7 the nearest right", () => {
    const slice = slices()[11];
    expect(nfs2AiLanePosition(slice, 7)!.x).toBeCloseTo(2);
    expect(nfs2AiLanePosition(slice, 8)!.x).toBeCloseTo(6);
    expect(nfs2AiLanePosition(slice, 6)!.x).toBeCloseTo(-2);
    expect(nfs2AiLanePosition(slice, 5)).toBeNull();
    expect(nfs2AiLanePosition(slice, 0)).toBeNull();
  });

  it('draws the lanes as runs of slices, a lane all around the loop closed, and the racers lane', () => {
    const [right, left, racing] = nfs2LaneOverlays(slices());
    expect(right.lines.map(l => [l.points.length, l.closed])).toEqual([
      [3, false],
      [16, true],
    ]);
    expect(left.lines.map(l => [l.points.length, l.closed])).toEqual([[16, true]]);
    expect(racing.lines.map(l => l.points.length)).toEqual([3]);
  });

  it('names the AI lanes file and the races the game reads it in', () => {
    expect(nfs2AiLanesRaces('TR02.QAL')).toBe('TR02.QAL: arcade races, forward');
    expect(nfs2AiLanesRaces('tr04b.qpl')).toBe('tr04b.qpl: simulation races, backward');
    expect(nfs2AiLanesRaces('TR02.ALN')).toBe('TR02.ALN: arcade races, forward, a raw copy the game does not read');
    expect(nfs2AiLanesRaces(null)).toBe('no AI lanes file');
    const racing = nfs2LaneOverlays(
      slices().map(slice => ({ ...slice, ai_lane: 0 })),
      'TR02.QAL',
    )[2];
    expect(racing.title).toBe('AI racers lane (TR02.QAL: arcade races, forward)');
    expect(racing.description).toContain('It names none');
    expect(racing.lines).toEqual([]);
  });

  it("outlines the slice's block between the borders and marks the borders and the lanes' edges", () => {
    const shapes = nfs2AreaShapes({}, 3, slices())!;
    // block 0's 8 slices and block 1's first, at the left border, then back at the right one, closed
    expect(shapes.outline.length).toBe(19);
    expect(shapes.outline[0].x).toBeCloseTo(-6);
    expect(shapes.outline[8].z).toBe(40);
    expect(shapes.outline[9].x).toBeCloseTo(6);
    expect(shapes.slice.map(p => Math.round(p.x))).toEqual([-6, 0, 6]);
    expect(shapes.posts.map(p => [p.kind, Math.round(p.position.x)])).toEqual([
      ['barrier', -6],
      ['barrier', 6],
      ['verge', -4],
      ['verge', 4],
    ]);
  });

  it("gives the area of a handle: a slice's own, its block's first slice for vertices and props", () => {
    expect(nfs2HandleArea(trk(), 'road_point', '12')).toBe(12);
    expect(nfs2HandleArea(trk(), 'terrain_vertex', '1/5')).toBe(8);
    expect(nfs2HandleArea(trk(), 'prop', '1/1/0')).toBe(8);
    expect(nfs2HandleArea(trk(), 'col_prop', '2/0')).toBeNull();
  });

  it('lists the placed props of the block, a special one with its track object', () => {
    expect(nfs2BlockProps(trk(), 9)).toEqual([
      { id: '1/1/0', label: '#0 static prop, model 3' },
      { id: '1/2/0', label: '#0 special prop, model 0' },
    ]);
    expect(nfs2HandlePanels(trk(), 'prop', '1/2/0')).toEqual([
      { title: 'Prop 0 of block 1', path: 'superblocks/0/blocks/1/extrablocks/2/data_records/data/0' },
      { title: 'Track object 0', path: 'superblocks/0/blocks/1/extrablocks/3/data_records/data/0' },
    ]);
    expect(nfs2HandlePanels(trk(), 'road_point', '3')).toEqual([]);
  });
});
