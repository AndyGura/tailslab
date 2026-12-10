import { findTrackMapAdapter } from './track-map-adapters';
import { NFS6_ROUTE_TEXTS, NFS6_TRACK_ADAPTER, Nfs6RouteFile, nfs6LoadLayout } from './nfs6-track';

// The files of an NFS Hot Pursuit 2 PC level's chunked export (`Nfs6AiPathsSerializer.serialize_chunks`)
const ROUTE: Nfs6RouteFile = {
  race: 0,
  closed: true,
  length: 400,
  points: [
    [0, 0, 5],
    [100, 0, 5],
    [100, 100, 6],
  ],
  spline: [
    [0, 0, 5],
    [100, 0, 5],
    [100, 100, 6],
    [0, 0, 5],
  ],
  markers: [
    { name: 'ForwardStartLine', index: 1, position: [12, 0, 5], heading: -Math.PI / 2 },
    { name: 'ForwardStartingPosition', index: 0, position: [4, 3, 5], heading: 0 },
  ],
  off_ground: [2],
  roads: [
    [
      [0, 0, 5],
      [0, 50, 5],
    ],
  ],
  helicopter: [
    [
      [0, 0, 80],
      [50, 0, 80],
    ],
  ],
  compartments: [1, 2, 3],
};

const FILES: { [name: string]: any } = {
  'terrain_chunks.json': [{ x: 50, y: 5, z: 0 }],
  'race_route.json': ROUTE,
  'race_ground.json': { edges: [[0, 0, 2, 10, 0, 2]] },
};

describe('NFS Hot Pursuit 2 PC level', () => {
  beforeEach(() => {
    spyOn(window, 'fetch').and.callFake(async (path: any) => {
      const name = String(path).split('/').pop()!;
      return new Response(JSON.stringify(FILES[name]), { status: FILES[name] ? 200 : 404 });
    });
  });

  it('is edited with the chunked export, its route in the route panel', () => {
    const adapter = findTrackMapAdapter('Nfs6AiPaths__RouteSpatialEditable__SpatialEditable__DeclarativeCompoundBlock');
    expect(adapter).toBe(NFS6_TRACK_ADAPTER);
    expect(adapter?.chunkExport).toBeTrue();
  });

  it('reads the layout, the race route, the other road paths to snap to and the race compartments', async () => {
    const files = Object.keys(FILES).map(name => `resources/aipaths.dat/${name}`);
    const layout = await nfs6LoadLayout(files);
    expect(layout.chunkPositions).toEqual([{ x: 50, y: 5, z: 0 }]);
    expect(layout.isClosed).toBeTrue();
    // the route's points, y up, heading along it
    expect(layout.splinePoints.map(p => p.position)).toEqual([
      { x: 0, y: 5, z: 0 },
      { x: 100, y: 5, z: 0 },
      { x: 100, y: 6, z: 100 },
    ]);
    expect(layout.splinePoints[0].orientation).toBeCloseTo(Math.PI / 2);
    // the route itself, then the other road paths
    expect(layout.snapRoads?.map(r => r.points.length)).toEqual([3, 2]);
    expect(layout.roads?.[0].points[1]).toEqual({ x: 0, y: 5, z: 50 });
    const overlays = await NFS6_TRACK_ADAPTER.overlays!({}, files, layout);
    expect(overlays.map(o => [o.key, !!o.hidden])).toEqual([
      ['roads', false],
      ['helicopter', true],
      ['route', false],
      ['route_markers', false],
      ['route_markers_backward', true],
      ['off_ground', false],
      ['ground', true],
    ]);
    // a grid place and the line
    expect(overlays[3].lines.length).toBe(2);
    expect(overlays[6].lines[0].points[1]).toEqual({ x: 10, y: 2, z: 0 });
    const info = NFS6_TRACK_ADAPTER.route!(layout);
    expect([info?.race, info?.closed, info?.offGround]).toEqual([0, true, [2]]);
    expect(info?.texts).toBe(NFS6_ROUTE_TEXTS);
  });

  it('shows the chunk centres without a route', async () => {
    const layout = await nfs6LoadLayout(['resources/aipaths.dat/terrain_chunks.json']);
    expect(layout.pointsOnly).toBeTrue();
    expect(layout.splinePoints.length).toBe(1);
    expect(NFS6_TRACK_ADAPTER.route!(layout)).toBeNull();
  });
});
