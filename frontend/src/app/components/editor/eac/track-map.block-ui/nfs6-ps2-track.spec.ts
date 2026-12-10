import { findTrackMapAdapter, NFSU_ROUTE_TEXTS } from './track-map-adapters';
import { NFS6_PS2_ROUTE_TEXTS, NFS6_PS2_TRACK_ADAPTER, Nfs6Ps2RouteFile, nfs6Ps2LoadLayout } from './nfs6-ps2-track';
import { blackBoxRouteInfo } from './blackbox-world';

// The files of an NFS Hot Pursuit 2 PS2 track's chunked export (`Nfs6Ps2TrackBundleSerializer.serialize_chunks`)
const ROUTE: Nfs6Ps2RouteFile = {
  race: 11,
  closed: true,
  length: 400,
  points: [
    [0, 0, 5],
    [100, 0, 5],
    [100, 100, 5],
  ],
  spline: [
    [0, 0, 5],
    [50, -5, 5],
    [100, 0, 5],
  ],
  markers: [
    { name: 'ForwardStartLine', index: 0, position: [12, 0, 5], heading: -Math.PI / 2 },
    { name: 'BackwardStartLine', index: 0, position: [-60, 0, 5], heading: Math.PI / 2 },
  ],
  off_ground: [2],
  lanes: [
    {
      number: 1,
      traffic: false,
      points: [
        [0, 2, 5],
        [100, 2, 5],
      ],
    },
    {
      number: 50,
      traffic: true,
      points: [
        [0, 6, 5],
        [100, 6, 5],
      ],
    },
  ],
};

const FILES: { [name: string]: any } = {
  'terrain_chunks.json': [{ x: 50, y: 5, z: 0 }],
  'track_route.json': {
    closed: true,
    points: [{ position: { x: 0, y: 5, z: 0 }, orientation: 0 }],
    roads: [{ closed: false, points: [{ x: 0, y: 5, z: 50 }] }],
  },
  'race_route.json': ROUTE,
  'race_ground.json': { edges: [[0, 0, 2, 10, 0, 2]] },
};

describe('NFS Hot Pursuit 2 PS2 track', () => {
  beforeEach(() => {
    spyOn(window, 'fetch').and.callFake(async (path: any) => {
      const name = String(path).split('/').pop()!;
      return new Response(JSON.stringify(FILES[name]), { status: FILES[name] ? 200 : 404 });
    });
  });

  it('is edited with the chunked export, its route in the route panel', () => {
    const adapter = findTrackMapAdapter('Nfs6Ps2TrackBundle__Nfs6Ps2ChunkBundle__DeclarativeCompoundBlock');
    expect(adapter).toBe(NFS6_PS2_TRACK_ADAPTER);
    expect(adapter?.chunkExport).toBeTrue();
  });

  it("reads the layout, the race route, the track's ground and the AI and traffic routes to snap to", async () => {
    const files = Object.keys(FILES).map(name => `resources/TRACKB11.LZC__data/${name}`);
    const layout = await nfs6Ps2LoadLayout(files);
    expect(layout.chunkPositions).toEqual([{ x: 50, y: 5, z: 0 }]);
    expect(layout.isClosed).toBeTrue();
    expect(layout.roads?.length).toBe(1);
    // the racing line, then the traffic lane, y up
    expect(layout.snapRoads?.map(r => r.points[1])).toEqual([
      { x: 100, y: 5, z: 2 },
      { x: 100, y: 5, z: 6 },
    ]);
    const overlays = await NFS6_PS2_TRACK_ADAPTER.overlays!({}, files, layout);
    expect(overlays.map(o => [o.key, !!o.hidden])).toEqual([
      ['roads', false],
      ['racing_lines', true],
      ['traffic_lanes', true],
      ['route', false],
      ['route_markers', false],
      ['route_markers_backward', true],
      ['off_ground', false],
      ['ground', true],
    ]);
    // the ground's edge, y up
    expect(overlays[7].lines[0].points[1]).toEqual({ x: 10, y: 2, z: 0 });
    const info = NFS6_PS2_TRACK_ADAPTER.route!(layout);
    expect([info?.race, info?.closed, info?.offGround]).toEqual([11, true, [2]]);
    expect(info?.texts).toBe(NFS6_PS2_ROUTE_TEXTS);
  });

  it('speaks of tracks, an NFSU race of races', () => {
    expect(NFS6_PS2_ROUTE_TEXTS.noun).toBe('track');
    expect(NFS6_PS2_ROUTE_TEXTS.saveHint).toContain('{kind}');
    expect(blackBoxRouteInfo(null)).toBeNull();
    expect(NFSU_ROUTE_TEXTS.noun).toBe('race');
  });
});
